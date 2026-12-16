"""Analizar: información, búsqueda, comparación y formularios."""

from __future__ import annotations

import difflib
import json
from collections import Counter
from pathlib import Path

import pymupdf

from ..core.documents import EDITABLE_METADATA, open_pdf, save_pdf, write_text
from ..core.errors import PdfToolError
from ..core.pages import describe_pages, parse_pages
from ..core.paths import human_size
from ..core.results import Result, TableData
from ..registry import Output, flag, option, pages, pdf, tool
from ..ui.console import track


@tool("info", "inspeccion", "Resumen completo del PDF", pdf(), example="pdftool info documento.pdf")
def info(input: Path) -> Result:
    rows = [["Archivo", input.name], ["Peso", human_size(input.stat().st_size)]]
    try:
        doc = pymupdf.open(input)
    except Exception as exc:
        raise PdfToolError(f"No se pudo abrir {input.name}: {exc}") from exc
    with doc:
        if doc.needs_pass:
            rows.append(["Protegido", "si, pide contraseña para abrir"])
            return Result("Información limitada: el PDF está protegido", tables=[TableData("PDF", ["Dato", "Valor"], rows)])
        sizes = Counter(f"{p.rect.width / 72 * 25.4:.0f} x {p.rect.height / 72 * 25.4:.0f} mm" for p in doc)
        texts = [len(page.get_text().split()) for page in doc]
        scanned = [index for index, words in enumerate(texts) if not words and doc[index].get_images()]
        images = {image[0] for index in range(len(doc)) for image in doc.get_page_images(index)}
        restricted = not doc.permissions & pymupdf.PDF_PERM_MODIFY
        rows += [
            ["Páginas", str(len(doc))],
            ["Tamaños", ", ".join(f"{size} ({count})" for size, count in sizes.most_common(4))],
            ["Palabras", f"{sum(texts):,}".replace(",", " ")],
            ["Imágenes", str(len(images))],
            ["Páginas escaneadas sin texto", describe_pages(scanned) if scanned else "ninguna"],
            ["Formulario", f"{doc.is_form_pdf} campos" if doc.is_form_pdf else "no"],
            ["Firma digital", "si" if doc.get_sigflags() > 0 else "no"],
            ["Marcadores", str(len(doc.get_toc()))],
            ["Adjuntos", str(doc.embfile_count())],
            ["Restricciones de edición", "si" if restricted else "no"],
            ["Formato", doc.metadata.get("format") or "-"],
        ]
        rows += [[key, doc.metadata[key]] for key in (*EDITABLE_METADATA, "creator", "producer") if doc.metadata.get(key)]
    return Result("Análisis terminado", tables=[TableData("PDF", ["Dato", "Valor"], rows)])


@tool("fonts", "inspeccion", "Fuentes usadas y si están incrustadas", pdf(), example="pdftool fonts folleto.pdf")
def fonts(input: Path) -> Result:
    found: dict[str, list] = {}
    with open_pdf(input) as doc:
        for index in range(len(doc)):
            for _, extension, kind, name, *_ in doc.get_page_fonts(index):
                found.setdefault(name, [kind, "no" if extension == "n/a" else "si", []])[2].append(index)
    rows = [[name, kind, embedded, describe_pages(used, 4)] for name, (kind, embedded, used) in sorted(found.items())]
    return Result(
        f"Fuentes: {len(rows)}", tables=[TableData("Fuentes", ["Fuente", "Tipo", "Incrustada", "Páginas"], rows)] if rows else []
    )


@tool("links", "inspeccion", "Listar enlaces web e internos", pdf(), example="pdftool links boletin.pdf")
def links(input: Path) -> Result:
    rows = []
    with open_pdf(input) as doc:
        for page in doc:
            for link in page.get_links():
                target = link.get("uri") or link.get("file")
                if not target and link.get("page", -1) >= 0:
                    target = f"página {link['page'] + 1}"
                text = " ".join(page.get_textbox(link["from"]).split())
                rows.append([str(page.number + 1), text[:60] or "-", target or "-"])
    return Result(f"Enlaces: {len(rows)}", tables=[TableData("Enlaces", ["Página", "Texto", "Destino"], rows)] if rows else [])


@tool(
    "search", "busqueda", "Buscar texto y ver el contexto",
    pdf(), option("text", "--text", "str", None, "Texto a buscar", required=True), pages(),
    example='pdftool search contrato.pdf --text "plazo de entrega"',
)  # fmt: skip
def search(input: Path, text: str, pages: str | None) -> Result:
    rows, unread = [], []
    with open_pdf(input) as doc:
        for index in track(parse_pages(pages, len(doc)), "Buscando"):
            content = " ".join(doc[index].get_text().split())
            if not content:
                unread.append(index)
            lowered, needle = content.lower(), " ".join(text.lower().split())
            position = lowered.find(needle)
            while position >= 0:
                start, end = max(0, position - 40), position + len(needle) + 40
                rows.append([str(index + 1), f"...{content[start:end]}..."])
                position = lowered.find(needle, position + len(needle))
    result = Result(f"Coincidencias: {len(rows)}", tables=[TableData(text, ["Página", "Contexto"], rows)] if rows else [])
    if unread:
        result.warnings.append(f"Páginas sin texto: {describe_pages(unread)}. Usa antes 'ocr-pdf'.")
    return result


@tool(
    "compare", "busqueda", "Comparar dos versiones de un PDF",
    pdf("first", "Versión original"), pdf("second", "Versión nueva"),
    output=Output("_diferencias", ".txt"), example="pdftool compare contrato_v1.pdf contrato_v2.pdf",
)  # fmt: skip
def compare(first: Path, second: Path, output: Path) -> Result:
    rows, report = [], []
    with open_pdf(first) as old, open_pdf(second) as new:
        for index in track(range(max(len(old), len(new))), "Comparando"):
            if index >= len(old) or index >= len(new):
                status = "agregada" if index >= len(old) else "eliminada"
                rows.append([str(index + 1), status, "-"])
                report.append(f"=== Página {index + 1}: {status} ===\n")
                continue
            before, after = old[index].get_text().splitlines(), new[index].get_text().splitlines()
            same_look = old[index].get_pixmap(dpi=60).digest == new[index].get_pixmap(dpi=60).digest
            if before == after and same_look:
                continue
            if before == after:
                rows.append([str(index + 1), "cambio visual", "100 %"])
                report.append(f"=== Página {index + 1}: mismo texto, aspecto distinto ===\n")
                continue
            ratio = difflib.SequenceMatcher(None, "\n".join(before), "\n".join(after)).ratio()
            rows.append([str(index + 1), "texto modificado", f"{ratio * 100:.1f} %"])
            changes = list(difflib.unified_diff(before, after, lineterm="", n=1))[2:]
            report += [f"=== Página {index + 1} ===", *changes, ""]
    if not rows:
        return Result("Los PDFs son iguales en texto y aspecto")
    write_text(output, "\n".join(report) + "\n")
    return Result(
        f"Páginas con diferencias: {len(rows)}", [output],
        [TableData("Diferencias", ["Página", "Cambio", "Similitud"], rows)],
    )  # fmt: skip


@tool(
    "form-list", "formularios", "Ver los campos de un formulario",
    pdf(), option("export", "--export", "str", None, "Guardar los valores en JSON para 'form-fill'", ask=True),
    example="pdftool form-list solicitud.pdf --export datos.json",
)  # fmt: skip
def form_list(input: Path, export: str | None) -> Result:
    rows, values = [], {}
    with open_pdf(input) as doc:
        for page in doc:
            for widget in page.widgets():
                value = str(widget.field_value or "")
                rows.append([str(page.number + 1), widget.field_name or "-", widget.field_type_string, value])
                if widget.field_name:
                    values[widget.field_name] = widget.field_value or ""
    if not rows:
        return Result("El PDF no tiene campos de formulario")
    outputs = []
    if export:
        outputs.append(write_text(Path(export).expanduser(), json.dumps(values, ensure_ascii=False, indent=2)))
    return Result(f"Campos: {len(rows)}", outputs, [TableData("Formulario", ["Página", "Campo", "Tipo", "Valor"], rows)])


TRUE_WORDS = {"si", "sí", "true", "1", "x", "yes", "on"}


@tool(
    "form-fill", "formularios", "Rellenar un formulario",
    pdf(), option("data", "--data", "file", None, "Archivo JSON con {campo: valor}", ask=True),
    option("values", "--set", "str", None, "campo=valor; se puede repetir", many=True),
    flag("flatten", "--flatten", "Dejar el resultado fijo, sin campos editables", ask=True),
    output=Output("_relleno"), example='pdftool form-fill solicitud.pdf --set "nombre=Ana" --set "acepto=si"',
)  # fmt: skip
def form_fill(input: Path, output: Path, data: Path | None, values: list[str] | None, flatten: bool) -> Result:
    wanted: dict[str, object] = {}
    if data:
        try:
            loaded = json.loads(data.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise PdfToolError(f"JSON inválido en {data.name}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise PdfToolError("El JSON debe tener la forma {\"campo\": \"valor\"}")
        wanted.update(loaded)
    for item in values or []:
        name, separator, value = item.partition("=")
        if not separator:
            raise PdfToolError(f"Valor inválido: '{item}'. Usa campo=valor")
        wanted[name.strip()] = value
    if not wanted:
        raise PdfToolError("Indica los valores con --data o --set")
    filled = set()
    with open_pdf(input) as doc:
        for page in doc:
            for widget in page.widgets():
                if widget.field_name not in wanted:
                    continue
                value = wanted[widget.field_name]
                if widget.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
                    accepted = TRUE_WORDS | {str(widget.on_state()).lower()}
                    widget.field_value = value is True or str(value).strip().lower() in accepted
                else:
                    widget.field_value = str(value)
                widget.update()
                filled.add(widget.field_name)
        if not filled:
            raise PdfToolError("Ningún campo coincide. Revisa los nombres con 'form-list'.")
        if flatten:
            doc.bake()
        save_pdf(doc, output)
    result = Result(f"Campos rellenados: {len(filled)}", [output])
    missing = [name for name in wanted if name not in filled]
    if missing:
        result.warnings.append(f"Campos que no existen: {', '.join(missing)}")
    return result
