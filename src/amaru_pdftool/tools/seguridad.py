"""Seguridad y privacidad: claves, censura, limpieza y adjuntos."""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from ..core import layout
from ..core.documents import is_scan, new_pdf, open_pdf, save_pdf
from ..core.errors import PdfToolError
from ..core.pages import describe_pages, parse_pages
from ..core.paths import human_size, safe_name, unique_path
from ..core.results import Result, TableData
from ..registry import Output, flag, option, pages, pdf, tool
from ..ui.console import track


@tool(
    "protect", "acceso", "Proteger con contraseña (AES-256)",
    pdf(), option("password", "--password", "password", None, "Contraseña de apertura", required=True),
    option("owner_password", "--owner-password", "password", None, "Contraseña de propietario (para limitar permisos)", ask=True),
    flag("allow_print", "--allow-print", "Permitir imprimir a quien solo tiene la clave de apertura"),
    output=Output("_protegido"), example="pdftool protect planilla.pdf    (pide la clave sin mostrarla)",
)  # fmt: skip
def protect(input: Path, output: Path, password: str, owner_password: str | None, allow_print: bool) -> Result:
    permissions = pymupdf.PDF_PERM_ACCESSIBILITY
    if allow_print:
        permissions |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    with open_pdf(input) as doc:
        save_pdf(
            doc, output, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password,
            owner_pw=owner_password or password, permissions=permissions,
        )  # fmt: skip
    result = Result("PDF protegido con AES-256", [output])
    if not owner_password or owner_password == password:
        result.warnings.append(
            "Quien tenga la clave podrá también editar y copiar. Usa --owner-password para limitar permisos."
        )
    return result


@tool(
    "unlock", "acceso", "Quitar contraseña o reconstruir un PDF restringido",
    pdf(), option("password", "--password", "password", None, "Contraseña, si el PDF la pide", ask=True),
    flag("rebuild", "--rebuild", "Reconstruir páginas: elimina firmas digitales y formularios", ask=True),
    output=Output("_desbloqueado"), example="pdftool unlock protegido.pdf --password clave",
)  # fmt: skip
def unlock(input: Path, output: Path, password: str | None, rebuild: bool) -> Result:
    result = Result("PDF sin contraseña ni restricciones", [output])
    with open_pdf(input, password) as doc:
        if not rebuild:
            save_pdf(doc, output, encryption=pymupdf.PDF_ENCRYPT_NONE)
            return result
        doc.bake()  # conserva lo que se ve en formularios y anotaciones
        with new_pdf() as out:
            for index in track(range(len(doc)), "Reconstruyendo páginas"):
                rect = layout.upright(doc[index]).rect
                out.new_page(width=rect.width, height=rect.height).show_pdf_page(out[-1].rect, doc, index)
            out.set_metadata({k: v for k, v in doc.metadata.items() if k not in ("format", "encryption")})
            out.set_toc(doc.get_toc())
            save_pdf(out, output)
    result.warnings.append("Se eliminaron firmas digitales, formularios interactivos y enlaces.")
    return result


PATTERNS = {
    "dni": r"(?<!\d)\d{8}(?!\d)",
    "ruc": r"(?<!\d)(?:10|15|16|17|20)\d{9}(?!\d)",
    "celular": r"(?<!\d)9\d{2}[ -]?\d{3}[ -]?\d{3}(?!\d)",
    "email": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    "tarjeta": r"(?<!\d)(?:\d{4}[ -]?){3}\d{4}(?!\d)",
}


def _targets(page: pymupdf.Page, texts: list[str], patterns: list[re.Pattern[str]]) -> list[pymupdf.Rect]:
    content = page.get_text()
    wanted = {text for text in texts if text}
    for pattern in patterns:
        wanted |= {match.group().strip() for match in pattern.finditer(content) if match.group().strip()}
    return [rect for text in wanted for rect in page.search_for(text)]


@tool(
    "redact", "privacidad", "Censurar texto de forma definitiva (DNI, correos, nombres...)",
    pdf(), option("text", "--text", "str", None, "Textos a censurar, separados por ';'", ask=True),
    option("preset", "--preset", "str", None, f"Datos conocidos separados por coma: {', '.join(PATTERNS)}", ask=True),
    option("regex", "--regex", "str", None, "Expresión regular propia"), pages(),
    option("color", "--color", "color", "negro", "Color del recuadro"),
    output=Output("_censurado"), example='pdftool redact acta.pdf --preset dni,email --text "Nombre Apellido"',
)  # fmt: skip
def redact(
    input: Path, output: Path, text: str | None, preset: str | None, regex: str | None, pages: str | None, color: str
) -> Result:
    texts = [item.strip() for item in (text or "").split(";") if item.strip()]
    names = [item for item in re.split(r"[,;\s]+", (preset or "").lower()) if item]
    if set(names) - set(PATTERNS):
        raise PdfToolError(f"Dato desconocido en --preset. Disponibles: {', '.join(PATTERNS)}")
    try:
        patterns = [re.compile(PATTERNS[name]) for name in names] + ([re.compile(regex)] if regex else [])
    except re.error as exc:
        raise PdfToolError(f"Expresión regular inválida: {exc}") from exc
    if not texts and not patterns:
        raise PdfToolError("Indica qué censurar con --text, --preset o --regex")
    ink, count = layout.parse_color(color), 0
    unread, remaining, scans, rows = [], [], [], []
    with open_pdf(input) as doc:
        chosen = sorted(set(parse_pages(pages, len(doc))))
        doc.bake()  # el valor de un campo o comentario también puede contener el dato
        for index in track(chosen, "Censurando"):
            page = doc[index]
            if not page.get_text().strip():
                unread.append(index)
                continue
            areas = _targets(page, texts, patterns)
            rows.append([str(index + 1), str(len(areas))])
            if is_scan(page):
                scans.append(index)
            for area in areas:
                page.add_redact_annot(area, fill=ink)
            if areas:
                page.apply_redactions()
                count += len(areas)
            if _targets(doc[index], texts, patterns):
                remaining.append(index)
        if remaining:
            raise PdfToolError(f"No se pudo censurar todo en las páginas {describe_pages(remaining)}; no se guardó nada")
        if not count:
            hint = " Es un PDF escaneado: pasa antes 'ocr-pdf'." if unread else ""
            raise PdfToolError(f"No se encontró nada que censurar.{hint}")
        save_pdf(doc, output, garbage=4)
    result = Result(f"Zonas censuradas: {count}", [output], [TableData("Censura", ["Página", "Zonas"], rows)])
    if scans:
        result.warnings.append(
            f"Páginas escaneadas: {describe_pages(scans)}. El OCR puede leer mal un dato y dejarlo visible: "
            "compruébalas una por una."
        )
    if unread:
        result.warnings.append(f"Páginas sin texto que NO se revisaron: {describe_pages(unread)}. Usa antes 'ocr-pdf'.")
    result.warnings.append("Revisa el resultado. Para borrar metadatos y adjuntos usa 'sanitize'.")
    return result


@tool(
    "sanitize", "privacidad", "Eliminar metadatos, scripts, adjuntos y datos ocultos",
    pdf(), flag("keep_links", "--keep-links", "Conservar los enlaces", ask=True),
    output=Output("_limpio"), example="pdftool sanitize informe.pdf --keep-links",
)  # fmt: skip
def sanitize(input: Path, output: Path, keep_links: bool) -> Result:
    with open_pdf(input) as doc:
        # hidden_text=False: borrarlo eliminaría la capa OCR de los PDFs escaneados.
        doc.scrub(
            attached_files=True, embedded_files=True, hidden_text=False, javascript=True, metadata=True,
            redactions=True, remove_links=not keep_links, reset_fields=False, reset_responses=True,
            thumbnails=True, xml_metadata=True, clean_pages=True,
        )  # fmt: skip
        save_pdf(doc, output, garbage=4)
    return Result("Metadatos, scripts, adjuntos y respuestas eliminados", [output])


@tool(
    "attach", "adjuntos", "Adjuntar archivos dentro del PDF",
    pdf(), option("files", "--files", "file", None, "Archivos a adjuntar", many=True, required=True),
    output=Output("_con_adjuntos"), example="pdftool attach informe.pdf --files datos.xlsx plano.dwg",
)  # fmt: skip
def attach(input: Path, output: Path, files: list[Path]) -> Result:
    with open_pdf(input) as doc:
        existing = set(doc.embfile_names())
        for file in files:
            if file.name in existing:
                raise PdfToolError(f"El PDF ya tiene un adjunto llamado {file.name}")
            doc.embfile_add(file.name, file.read_bytes(), filename=file.name, ufilename=file.name)
            existing.add(file.name)
        save_pdf(doc, output)
    return Result(f"Archivos adjuntados: {len(files)}", [output])


@tool(
    "extract-attachments", "adjuntos", "Extraer los archivos adjuntos",
    pdf(), output=Output("_adjuntos", ext=""), example="pdftool extract-attachments informe.pdf",
)  # fmt: skip
def extract_attachments(input: Path, output: Path) -> Result:
    files, rows = [], []
    with open_pdf(input) as doc:
        for index in range(doc.embfile_count()):
            info = doc.embfile_info(index)
            data = doc.embfile_get(index)
            output.mkdir(parents=True, exist_ok=True)
            target = unique_path(output / safe_name(info.get("ufilename") or info.get("filename") or info["name"]))
            target.write_bytes(data)
            files.append(target)
            rows.append([target.name, human_size(len(data))])
    tables = [TableData("Adjuntos", ["Archivo", "Peso"], rows)] if rows else []
    return Result(f"Adjuntos extraídos: {len(files)}", files, tables)
