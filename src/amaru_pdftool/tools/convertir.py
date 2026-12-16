"""Convertir desde y hacia PDF, OCR y salida para IA."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from ..core import layout
from ..core.documents import open_pdf, write_text
from ..core.errors import PdfToolError
from ..core.pages import describe_pages, parse_pages
from ..core.paths import IMAGE_EXTENSIONS, gather, parse_extensions, plan_targets
from ..core.results import Result, TableData
from ..engines import ai, ocr, render
from ..registry import Output, Param, flag, option, pages, pdf, tool
from ..ui.console import track

LANG = option("lang", "--lang", "str", None, "Idioma OCR: spa, eng, spa+eng (por defecto, el configurado)")
RECURSIVE = flag("recursive", "--recursive", "Buscar también en subcarpetas", ask=True)
SOURCES = Param("sources", "Archivos o carpetas", "source", many=True, required=True)
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TXT_EXTENSIONS = {".docx", ".pdf"}


def pdf_text(source: Path, force_ocr: bool, lang: str) -> tuple[str, list[str]]:
    """Texto por página; solo aplica OCR donde no hay texto, salvo que se fuerce."""
    parts, scanned, warnings = [], [], []
    with open_pdf(source) as doc:
        pending = [i for i in range(len(doc)) if force_ocr or ocr.needs_ocr(doc[i])]
        tessdata = None
        if pending:
            if force_ocr or len(pending) == len(doc):
                tessdata = ocr.require_tessdata(lang)
            else:
                tessdata = ocr.find_tessdata(lang)
        for index in track(range(len(doc)), "Extrayendo texto"):
            page = doc[index]
            if index in pending and tessdata:
                text = page.get_text(textpage=ocr.text_page(page, lang, tessdata))
                scanned.append(index)
            else:
                text = page.get_text()
            parts.append(f"===== Página {index + 1} =====\n{text.strip()}\n")
    if scanned:
        warnings.append(f"{source.name}: OCR aplicado en las páginas {describe_pages(scanned)}")
    elif pending:
        warnings.append(
            f"{source.name}: páginas escaneadas sin texto ({describe_pages(pending)}). "
            f"Activa el OCR con: pdftool ocr-lang {' '.join(ocr.languages(lang))}"
        )
    return "\n".join(parts), warnings


def docx_text(source: Path) -> str:
    try:
        with zipfile.ZipFile(source) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise PdfToolError(f"No es un DOCX válido: {source.name}") from exc
    lines = []
    for paragraph in root.iter(f"{WORD}p"):
        line = ""
        for node in paragraph.iter():
            if node.tag == f"{WORD}t":
                line += node.text or ""
            elif node.tag == f"{WORD}tab":
                line += "\t"
            elif node.tag in (f"{WORD}br", f"{WORD}cr"):
                line += "\n"
        lines.append(line.rstrip())
    return "\n".join(lines).strip() + "\n"


@tool(
    "totxt", "desde-pdf", "PDF a texto, con OCR automático en páginas escaneadas",
    pdf(), flag("ocr", "--ocr", "Forzar OCR en todas las páginas", ask=True), LANG,
    output=Output("", ".txt"), aliases=("pdf-to-txt",), example="pdftool totxt escaneo.pdf --ocr --lang spa",
)  # fmt: skip
def totxt(input: Path, output: Path, ocr: bool, lang: str) -> Result:
    text, warnings = pdf_text(input, ocr, lang)
    return Result("Texto extraído", [write_text(output, text)], warnings=warnings)


@tool(
    "files-to-txt", "desde-pdf", "Word y PDF a texto, por archivos o carpetas",
    SOURCES, option("extensions", "--extensions", "str", None, "Extensiones a procesar: .docx,.pdf"), RECURSIVE,
    flag("ocr", "--ocr", "Forzar OCR en los PDFs", ask=True), LANG,
    output=Output("", ".txt", beside=True), aliases=("word-to-txt",),
    example="pdftool files-to-txt documentos/ --recursive",
)  # fmt: skip
def files_to_txt(
    sources: list[Path], output: Path | None, extensions: str | None, recursive: bool, ocr: bool, lang: str
) -> Result:
    files = gather(sources, parse_extensions(extensions, TXT_EXTENSIONS), recursive)
    plan = plan_targets(files, [".txt"], output)
    result = Result("")
    for file in track(files, "Convirtiendo a texto"):
        try:
            if file.suffix.lower() == ".docx":
                text = docx_text(file)
            else:
                text, warnings = pdf_text(file, ocr, lang)
                result.warnings += warnings
            result.outputs.append(write_text(plan[file][".txt"], text))
        except Exception as exc:
            result.failures.append((file, str(exc)))
    result.message = f"Archivos convertidos: {len(result.outputs)} de {len(files)}"
    return result


@tool(
    "pdf-to-images", "desde-pdf", "Páginas a imágenes PNG, JPG o SVG",
    pdf(), pages(), option("dpi", "--dpi", "int", 200, "Resolución", ask=True, minimum=20),
    option("format", "--format", "str", "png", "Formato", choices=("png", "jpg", "jpeg", "svg"), ask=True),
    output=Output("_paginas", ext=""), example="pdftool pdf-to-images afiche.pdf --dpi 300 --format jpg",
)  # fmt: skip
def pdf_to_images(input: Path, output: Path, pages: str | None, dpi: int, format: str) -> Result:
    extension = "jpg" if format == "jpeg" else format
    output.mkdir(parents=True, exist_ok=True)
    files = []
    with open_pdf(input) as doc:
        width = max(3, len(str(len(doc))))
        for index in track(parse_pages(pages, len(doc)), "Exportando páginas"):
            target = output / f"{input.stem}_p{index + 1:0{width}d}.{extension}"
            if extension == "svg":
                target.write_text(doc[index].get_svg_image(), encoding="utf-8")
            else:
                doc[index].get_pixmap(dpi=dpi, alpha=False).save(target)
            files.append(target)
    return Result(f"Imágenes creadas: {len(files)}", files)


@tool(
    "extract-images", "desde-pdf", "Extraer las imágenes incrustadas",
    pdf(), option("min_size", "--min-size", "int", 0, "Ignorar imágenes con un lado menor a estos pixeles", minimum=0),
    output=Output("_imagenes", ext=""), example="pdftool extract-images catalogo.pdf --min-size 100",
)  # fmt: skip
def extract_images(input: Path, output: Path, min_size: int) -> Result:
    files, seen = [], set()
    with open_pdf(input) as doc:
        for number in track(range(len(doc)), "Extrayendo imágenes"):
            for position, image in enumerate(doc.get_page_images(number, full=True), 1):
                xref, mask = image[0], image[1]
                if xref in seen or min(image[2], image[3]) < min_size:
                    continue
                seen.add(xref)
                data = doc.extract_image(xref)
                if not data:
                    continue
                content, extension = data["image"], data["ext"]
                if mask:  # recupera la transparencia, que el PDF guarda aparte
                    try:
                        base = render.pymupdf.Pixmap(doc, xref)
                        if base.alpha:
                            base = render.pymupdf.Pixmap(base, 0)
                        content = render.pymupdf.Pixmap(base, render.pymupdf.Pixmap(doc, mask)).tobytes("png")
                        extension = "png"
                    except Exception:
                        pass  # máscara incompatible: se conserva la imagen original
                output.mkdir(parents=True, exist_ok=True)
                target = output / f"{input.stem}_p{number + 1:03d}_img{position:02d}.{extension}"
                target.write_bytes(content)
                files.append(target)
    return Result(f"Imágenes extraídas: {len(files)}", files)


@tool(
    "extract-tables", "desde-pdf", "Tablas a CSV (compatible con Excel)",
    pdf(), pages(),
    option("delimiter", "--delimiter", "str", ",", "Separador de columnas", choices=(",", ";", "|")),
    output=Output("_tablas", ext=""), example='pdftool extract-tables balance.pdf --delimiter ";"',
)  # fmt: skip
def extract_tables(input: Path, output: Path, pages: str | None, delimiter: str) -> Result:
    files, rows = [], []
    with open_pdf(input) as doc:
        for index in track(parse_pages(pages, len(doc)), "Buscando tablas"):
            for position, table in enumerate(doc[index].find_tables().tables, 1):
                buffer = io.StringIO(newline="")
                cells = [[(cell or "").replace("\n", " ") for cell in row] for row in table.extract()]
                csv.writer(buffer, delimiter=delimiter).writerows(cells)
                target = output / f"{input.stem}_p{index + 1:03d}_tabla{position:02d}.csv"
                output.mkdir(parents=True, exist_ok=True)
                target.write_bytes(buffer.getvalue().encode("utf-8-sig"))
                files.append(target)
                rows.append([str(index + 1), target.name, f"{table.row_count} x {table.col_count}"])
    tables = [TableData("Tablas", ["Página", "Archivo", "Filas x columnas"], rows)] if rows else []
    result = Result(f"Tablas extraídas: {len(files)}", files, tables)
    if not files:
        result.warnings.append("No se detectaron tablas. En PDFs escaneados usa 'convert-ai'.")
    return result


@tool(
    "images-to-pdf", "a-pdf", "Crear un PDF desde imágenes",
    Param("inputs", "Imágenes o carpetas, en orden", "source", many=True, required=True),
    option("paper", "--paper", "str", None, "Ajustar a un papel (si no, tamaño original)", choices=tuple(layout.PAPERS)),
    output=Output("_imagenes"), example="pdftool images-to-pdf foto1.jpg foto2.png --paper a4",
)  # fmt: skip
def images_to_pdf(inputs: list[Path], output: Path, paper: str | None) -> Result:
    count = render.images_to_pdf(gather(inputs, IMAGE_EXTENSIONS), output, paper)
    return Result(f"PDF creado: {count} páginas", [output])


@tool(
    "text-to-pdf", "a-pdf", "TXT, Markdown o HTML a PDF",
    Param("input", "Archivo .txt, .md o .html", "file", required=True),
    option("paper", "--paper", "str", "a4", "Tamaño de papel", choices=tuple(layout.PAPERS), ask=True),
    output=Output(""), aliases=("md-to-pdf", "html-to-pdf"), example="pdftool text-to-pdf informe.md",
)  # fmt: skip
def text_to_pdf(input: Path, output: Path, paper: str) -> Result:
    if input.suffix.lower() not in render.TEXT_EXTENSIONS:
        raise PdfToolError(f"Formato no admitido: {input.name}. Usa .txt, .md o .html")
    render.text_to_pdf(input, output, paper)
    return Result("PDF creado", [output])


@tool(
    "office-to-pdf", "a-pdf", "Word, Excel, PowerPoint u ODF a PDF (usa LibreOffice)",
    SOURCES, RECURSIVE, output=Output("", beside=True), aliases=("word-to-pdf",),
    example="pdftool office-to-pdf informe.docx cuadro.xlsx",
)  # fmt: skip
def office_to_pdf(sources: list[Path], output: Path | None, recursive: bool) -> Result:
    files = gather(sources, render.OFFICE_EXTENSIONS, recursive)
    plan = plan_targets(files, [".pdf"], output)
    result = Result("")
    for file in track(files, "Convirtiendo con LibreOffice"):
        try:
            render.office_to_pdf(file, plan[file][".pdf"])
            result.outputs.append(plan[file][".pdf"])
        except Exception as exc:
            result.failures.append((file, str(exc)))
    result.message = f"Documentos convertidos: {len(result.outputs)} de {len(files)}"
    return result


@tool(
    "ocr-pdf", "ocr-ia", "Volver buscable un PDF escaneado",
    pdf(), LANG, flag("force", "--force", "Aplicar también a páginas que ya tienen texto"),
    option("dpi", "--dpi", "int", ocr.OCR_DPI, "Resolución de lectura", minimum=72),
    output=Output("_ocr"), example="pdftool ocr-pdf escaneo.pdf --lang spa",
)  # fmt: skip
def ocr_pdf(input: Path, output: Path, lang: str, force: bool, dpi: int) -> Result:
    count = ocr.make_searchable(input, output, lang, force, dpi)
    result = Result(f"Páginas reconocidas: {count}", [output])
    if not count:
        result.warnings.append("Todas las páginas ya tenían texto. Usa --force para repetir el OCR.")
    return result


@tool(
    "convert-ai", "ocr-ia", "Documentos a Markdown/JSON para IA",
    SOURCES,
    option("backend", "--backend", "str", "auto", "Motor; auto elige según cada archivo", choices=ai.BACKENDS, ask=True),
    option("formats", "--formats", "str", "md,json", "Formatos de salida: md, json", ask=True),
    option("extensions", "--extensions", "str", None, "Extensiones a procesar dentro de carpetas"), RECURSIVE,
    option("ocr", "--ocr", "str", "auto", "OCR", choices=("auto", "on", "off")), LANG,
    flag("use_llm", "--use-llm", "LLM auxiliar de Marker (requiere configurarlo en Marker)"),
    output=Output("", ".md", beside=True), aliases=("to-md", "ai-convert"),
    example="pdftool convert-ai documentos/ --recursive --formats md",
)  # fmt: skip
def convert_ai(
    sources: list[Path], output: Path | None, backend: str, formats: str, extensions: str | None,
    recursive: bool, ocr: str, lang: str, use_llm: bool,
) -> Result:  # fmt: skip
    chosen = list(dict.fromkeys("." + part.lstrip(".") for part in re.split(r"[,;\s]+", formats.lower()) if part))
    if not chosen or set(chosen) - {".md", ".json"}:
        raise PdfToolError(f"Formato no admitido: '{formats}'. Usa md, json o md,json")
    files = gather(sources, parse_extensions(extensions, ai.EXTENSIONS), recursive)
    plan = plan_targets(files, chosen, output)
    result, rows = Result(""), []
    for file in track(files, "Convirtiendo para IA"):
        try:
            engine = ai.choose(backend, file, ocr)
            ai.convert(file, plan[file], engine, ocr, lang, use_llm)
            result.outputs += plan[file].values()
            rows.append([file.name, engine, ", ".join(path.name for path in plan[file].values())])
        except Exception as exc:
            result.failures.append((file, str(exc)))
    if rows:
        result.tables.append(TableData("Conversión IA", ["Archivo", "Motor", "Salidas"], rows))
    result.message = f"Documentos convertidos: {len(rows)} de {len(files)}"
    return result
