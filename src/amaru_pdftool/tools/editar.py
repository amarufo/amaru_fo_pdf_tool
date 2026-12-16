"""Editar y maquetar: página, marcas y estructura."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pymupdf

from ..core import layout
from ..core.documents import EDITABLE_METADATA, new_pdf, open_pdf, save_pdf, write_text
from ..core.errors import PdfToolError
from ..core.pages import parse_pages
from ..core.results import Result, TableData
from ..registry import Output, corner, flag, option, pages, pdf, tool
from ..ui.console import track
from .foliar import OVERLAY, Signature

PAPER = option("paper", "--paper", "str", "a4", "Tamaño de papel", choices=tuple(layout.PAPERS), ask=True)


@tool(
    "rotate", "pagina", "Rotar páginas",
    pdf(), option("degrees", "--degrees", "int", 90, "Grados en sentido horario: 90, 180, 270 o -90", ask=True), pages(),
    output=Output("_rotado"), example="pdftool rotate escaneo.pdf --degrees 90 --pages 1,3-5",
)  # fmt: skip
def rotate(input: Path, output: Path, degrees: int, pages: str | None) -> Result:
    if degrees % 90:
        raise PdfToolError("La rotación debe ser múltiplo de 90")
    with open_pdf(input) as doc:
        chosen = set(parse_pages(pages, len(doc)))
        for index in chosen:
            doc[index].set_rotation((doc[index].rotation + degrees) % 360)
        save_pdf(doc, output)
    return Result(f"Páginas rotadas: {len(chosen)}", [output])


def content_box(page: pymupdf.Page) -> pymupdf.Rect:
    """Caja que encierra todo lo dibujado en la página."""
    content = pymupdf.Rect()
    for kind, bbox in page.get_bboxlog():
        if kind != "ignore-text":
            content |= pymupdf.Rect(bbox) & page.rect
    return content


@tool(
    "crop", "pagina", "Recortar márgenes (en mm o automático)",
    pdf(),
    option("margins", "--margins", "str", "10", "mm a quitar: uno para todos, o izq,arriba,der,abajo", ask=True),
    flag("auto", "--auto", "Ajustar al contenido y dejar --margins como borde", ask=True), pages(),
    output=Output("_recortado"), example="pdftool crop articulo.pdf --auto --margins 5",
)  # fmt: skip
def crop(input: Path, output: Path, margins: str, auto: bool, pages: str | None) -> Result:
    try:
        values = [float(part) * layout.POINTS_PER_MM for part in margins.split(",")]
    except ValueError:
        values = []
    if len(values) == 1:
        values *= 4
    if len(values) != 4 or min(values) < 0:
        raise PdfToolError("Margenes inválidos. Usa un número (10) o cuatro (10,20,10,20).")
    left, top, right, bottom = values
    result = Result("", [output])
    with open_pdf(input) as doc:
        chosen = sorted(set(parse_pages(pages, len(doc))))
        for index in track(chosen, "Recortando"):
            page = layout.upright(doc[index])
            full = page.rect
            if auto:
                content = content_box(page)
                if content.is_empty:
                    result.warnings.append(f"Página {index + 1} sin contenido; no se recortó")
                    continue
                area = content + (-left, -top, right, bottom)
            else:
                area = full + (left, top, -right, -bottom)
            area &= full
            if area.is_empty or area.width < 10 or area.height < 10:
                raise PdfToolError(f"El recorte deja sin área visible la página {index + 1}")
            shift = page.cropbox_position
            page.set_cropbox(area + (shift.x, shift.y, shift.x, shift.y))
        save_pdf(doc, output)
    result.message = f"Páginas recortadas: {len(chosen)}"
    result.warnings.append("El recorte oculta el contenido, no lo borra. Para datos sensibles usa 'redact'.")
    return result


@tool(
    "resize", "pagina", "Normalizar el tamaño de papel (A4, carta, oficio...)",
    pdf(), PAPER, output=Output("_tamano"), example="pdftool resize mixto.pdf --paper a4",
)  # fmt: skip
def resize(input: Path, output: Path, paper: str) -> Result:
    with open_pdf(input) as doc, new_pdf() as out:
        for index in track(range(len(doc)), "Ajustando papel"):
            page = layout.upright(doc[index])
            width, height = layout.paper_size(paper, page.rect.width > page.rect.height)
            out.new_page(width=width, height=height).show_pdf_page(pymupdf.Rect(0, 0, width, height), doc, index)
        out.set_metadata({k: v for k, v in doc.metadata.items() if k in EDITABLE_METADATA and v})
        out.set_toc(doc.get_toc())
        total = len(out)
        save_pdf(out, output)
    return Result(f"Páginas en {paper.upper()}: {total}", [output])


GRIDS = {2: (2, 1), 4: (2, 2), 6: (3, 2), 8: (4, 2), 9: (3, 3), 16: (4, 4)}


def impose(
    doc: pymupdf.Document, order: list[int | None], columns: int, rows: int, size: tuple[float, float],
    gap: float, border: bool = False,
) -> pymupdf.Document:  # fmt: skip
    """Coloca páginas en una grilla por hoja; None deja el hueco vacío."""
    for index in range(len(doc)):
        layout.upright(doc[index])
    out = pymupdf.open()
    width, height = size
    cell_width, cell_height = (width - gap) / columns, (height - gap) / rows
    per_sheet = columns * rows
    for start in track(range(0, len(order), per_sheet), "Componiendo hojas"):
        sheet = out.new_page(width=width, height=height)
        for slot, index in enumerate(order[start : start + per_sheet]):
            if index is None:
                continue
            row, column = divmod(slot, columns)
            x, y = gap + column * cell_width, gap + row * cell_height
            cell = pymupdf.Rect(x, y, x + cell_width - gap, y + cell_height - gap)
            sheet.show_pdf_page(cell, doc, index)
            if border:
                source = doc[index].rect
                factor = min(cell.width / source.width, cell.height / source.height)
                half_w, half_h = source.width * factor / 2, source.height * factor / 2
                cx, cy = (cell.x0 + cell.x1) / 2, (cell.y0 + cell.y1) / 2
                sheet.draw_rect((cx - half_w, cy - half_h, cx + half_w, cy + half_h), color=(0.6,) * 3, width=0.5)
    return out


@tool(
    "nup", "pagina", "Varias páginas por hoja (2, 4, 6, 8, 9 o 16)",
    pdf(), option("per_sheet", ("-n", "--per-sheet"), "int", 2, "Páginas por hoja", choices=tuple(GRIDS), ask=True), PAPER,
    flag("border", "--border", "Dibujar un marco en cada página"),
    output=Output("_por_hoja"), example="pdftool nup diapositivas.pdf -n 4 --border",
)  # fmt: skip
def nup(input: Path, output: Path, per_sheet: int, paper: str, border: bool) -> Result:
    columns, rows = GRIDS[per_sheet]
    with open_pdf(input) as doc:
        portrait = layout.upright(doc[0]).rect.height >= doc[0].rect.width
        if not portrait:
            columns, rows = rows, columns
        landscape = (columns > rows) if portrait else (columns >= rows)
        out = impose(doc, list(range(len(doc))), columns, rows, layout.paper_size(paper, landscape), 12, border)
        sheets = len(out)
        save_pdf(out, output)
    return Result(f"Hojas creadas: {sheets}", [output])


@tool(
    "booklet", "pagina", "Folleto para imprimir a doble cara y doblar",
    pdf(), PAPER, output=Output("_folleto"), example="pdftool booklet cuadernillo.pdf --paper a4",
)  # fmt: skip
def booklet(input: Path, output: Path, paper: str) -> Result:
    with open_pdf(input) as doc:
        total = len(doc)
        padded = [*range(total), *[None] * (-total % 4)]
        order: list[int | None] = []
        for index in range(len(padded) // 2):
            pair = [padded[-1 - index], padded[index]]
            order += pair if index % 2 == 0 else pair[::-1]
        out = impose(doc, order, 2, 1, layout.paper_size(paper, landscape=True), 0)
        sides = len(out)
        save_pdf(out, output)
    return Result(f"Folleto de {sides // 2} hojas. Imprime a doble cara, volteando por el borde corto", [output])


@tool(
    "watermark", "marcas", "Marca de agua de texto a cualquier ángulo",
    pdf(), option("text", "--text", "str", None, "Texto de la marca", required=True, menu_default="CONFIDENCIAL"), pages(),
    option("rotate", "--rotate", "int", 0, "Ángulo en grados (45 = diagonal)", ask=True, menu_default=45),
    option("opacity", "--opacity", "float", 0.16, "Opacidad de 0 a 1", ask=True, minimum=0),
    option("font_size", "--font-size", "float", 42, "Tamaño máximo; se reduce si no cabe", ask=True, minimum=1),
    option("color", "--color", "color", "gris", "Color del texto"),
    output=Output("_marca_agua"), example='pdftool watermark informe.pdf --text "BORRADOR" --rotate 45 --font-size 90',
)  # fmt: skip
def watermark(
    input: Path, output: Path, text: str, pages: str | None, rotate: int, opacity: float, font_size: float, color: str
) -> Result:
    if not text.strip():
        raise PdfToolError("El texto de la marca no puede estar vacío")
    if not 0 < opacity <= 1:
        raise PdfToolError("La opacidad debe ser mayor que 0 y como máximo 1")
    ink = layout.parse_color(color)
    with open_pdf(input) as doc:
        chosen = sorted(set(parse_pages(pages, len(doc))))
        for index in track(chosen, "Aplicando marca de agua"):
            layout.place_watermark(layout.prepare(doc[index]), text.strip(), font_size, ink, opacity, rotate)
        save_pdf(doc, output, **OVERLAY)
    return Result(f"Páginas marcadas: {len(chosen)}", [output])


@tool(
    "stamp-image", "marcas", "Colocar un logo o sello en las páginas",
    pdf(), option("image", "--image", "image", None, "Imagen a colocar", required=True),
    corner("corner", "--corner", "tl", "Posición"), pages(),
    option("width", "--width", "float", 90.0, "Ancho máximo en puntos", ask=True, minimum=1),
    option("height", "--height", "float", 60.0, "Alto máximo en puntos", ask=True, minimum=1),
    option("margin", "--margin", "float", layout.DEFAULT_MARGIN, "Margen en puntos", minimum=0),
    output=Output("_logo"), example="pdftool stamp-image oficio.pdf --image logo.png --corner tl",
)  # fmt: skip
def stamp_image(
    input: Path, output: Path, image: Path, corner: str, pages: str | None, width: float, height: float, margin: float
) -> Result:
    logo = Signature(image, corner, width, height, 1, margin)
    with open_pdf(input) as doc:
        chosen = sorted(set(parse_pages(pages, len(doc))))
        for index in track(chosen, "Colocando imagen"):
            logo.draw(layout.prepare(doc[index]))
        save_pdf(doc, output, **OVERLAY)
    return Result(f"Imagen colocada en {len(chosen)} páginas", [output])


@tool(
    "header-footer", "marcas", "Encabezado o pie con número, total, fecha o archivo",
    pdf(),
    option("text", "--text", "str", "Página {n} de {total}", "Texto; admite {n} {total} {fecha} {archivo}", ask=True),
    corner("corner", "--corner", "bc", "Posición"), pages(),
    option("font_size", "--font-size", "float", 9, "Tamaño en puntos", minimum=1),
    option("color", "--color", "color", "negro", "Color del texto"),
    option("margin", "--margin", "float", layout.DEFAULT_MARGIN, "Margen en puntos", minimum=0),
    output=Output("_encabezado"), example='pdftool header-footer informe.pdf --text "{archivo} - {n}/{total}" --corner br',
)  # fmt: skip
def header_footer(
    input: Path, output: Path, text: str, corner: str, pages: str | None, font_size: float, color: str, margin: float
) -> Result:
    ink = layout.parse_color(color)
    with open_pdf(input) as doc:
        total = len(doc)
        chosen = sorted(set(parse_pages(pages, total)))
        for index in track(chosen, "Escribiendo encabezados"):
            fields = {"n": index + 1, "total": total, "fecha": f"{date.today():%d/%m/%Y}", "archivo": input.stem}
            line = text
            for name, value in fields.items():
                line = line.replace(f"{{{name}}}", str(value))
            layout.place_text(layout.prepare(doc[index]), line, corner, font_size, ink, margin)
        save_pdf(doc, output, **OVERLAY)
    return Result(f"Texto agregado en {len(chosen)} páginas", [output])


@tool(
    "highlight", "marcas", "Resaltar todas las apariciones de un texto",
    pdf(), option("text", "--text", "str", None, "Texto a resaltar", required=True), pages(),
    option("color", "--color", "color", "amarillo", "Color del resaltado"),
    output=Output("_resaltado"), example='pdftool highlight contrato.pdf --text "penalidad"',
)  # fmt: skip
def highlight(input: Path, output: Path, text: str, pages: str | None, color: str) -> Result:
    ink = layout.parse_color(color)
    with open_pdf(input) as doc:
        count = 0
        for index in track(parse_pages(pages, len(doc)), "Resaltando"):
            page = doc[index]
            found = page.search_for(text, quads=True)
            if found:
                mark = page.add_highlight_annot(found)
                mark.set_colors(stroke=ink)
                mark.update()
            count += len(found)
        if not count:
            raise PdfToolError(f"No se encontró '{text}'. Si el PDF es escaneado, pasa antes 'ocr-pdf'.")
        save_pdf(doc, output)
    return Result(f"Apariciones resaltadas: {count}", [output])


@tool(
    "metadata", "estructura", "Editar título, autor, asunto y palabras clave",
    pdf(),
    option("title", "--title", "str", None, "Título", ask=True), option("author", "--author", "str", None, "Autor", ask=True),
    option("subject", "--subject", "str", None, "Asunto", ask=True),
    option("keywords", "--keywords", "str", None, "Palabras clave", ask=True),
    output=Output("_metadatos"), example='pdftool metadata doc.pdf --title "Expediente 45" --author "Mesa de partes"',
)  # fmt: skip
def metadata(input: Path, output: Path, **fields: str | None) -> Result:
    changes = {key: value for key, value in fields.items() if value is not None}
    if not changes:
        raise PdfToolError("Indica al menos un dato: --title, --author, --subject o --keywords")
    with open_pdf(input) as doc:
        doc.set_metadata({**doc.metadata, **changes})
        doc.del_xml_metadata()  # el XMP antiguo contradiría los valores nuevos
        rows = [[key, doc.metadata.get(key) or "-"] for key in EDITABLE_METADATA]
        save_pdf(doc, output)
    return Result("Metadatos actualizados", [output], [TableData("Metadatos", ["Campo", "Valor"], rows)])


@tool(
    "toc", "estructura", "Ver o exportar los marcadores (índice)",
    pdf(), option("export", "--export", "str", None, "Guardar en un archivo editable para 'toc-set'", ask=True),
    example="pdftool toc manual.pdf --export indice.txt",
)  # fmt: skip
def toc(input: Path, export: str | None) -> Result:
    with open_pdf(input) as doc:
        entries = doc.get_toc()
    if not entries:
        return Result("El PDF no tiene marcadores")
    rows = [["  " * (level - 1) + title, str(page)] for level, title, page in entries]
    outputs = []
    if export:
        lines = [f"{level}|{title.replace('|', '/')}|{page}" for level, title, page in entries]
        outputs.append(write_text(Path(export).expanduser(), "\n".join(lines) + "\n"))
    return Result(f"Marcadores: {len(entries)}", outputs, [TableData("Índice", ["Título", "Página"], rows)])


@tool(
    "toc-set", "estructura", "Crear marcadores desde un archivo de texto",
    pdf(), option("entries", "--entries", "file", None, "Archivo con líneas nivel|título|página", required=True),
    output=Output("_indice"), example="pdftool toc-set manual.pdf --entries indice.txt",
)  # fmt: skip
def toc_set(input: Path, entries: Path, output: Path) -> Result:
    items = []
    with open_pdf(input) as doc:
        for number, line in enumerate(entries.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            parts = [part.strip() for part in line.split("|")]
            if len(parts) != 3 or not parts[0].isdigit() or not parts[2].isdigit():
                raise PdfToolError(f"Línea {number} inválida: '{line}'. Formato: nivel|título|página")
            level, page = int(parts[0]), int(parts[2])
            previous = items[-1][0] if items else 0
            if not 1 <= level <= previous + 1:
                raise PdfToolError(f"Línea {number}: el nivel {level} no puede ir después del nivel {previous}")
            if not 1 <= page <= len(doc):
                raise PdfToolError(f"Línea {number}: la página {page} no existe")
            items.append([level, parts[1], page])
        if not items:
            raise PdfToolError("El archivo no contiene marcadores")
        doc.set_toc(items)
        save_pdf(doc, output)
    return Result(f"Marcadores creados: {len(items)}", [output])


@tool(
    "flatten", "estructura", "Aplanar formularios y anotaciones (quedan fijos)",
    pdf(), output=Output("_aplanado"), example="pdftool flatten formulario.pdf",
)  # fmt: skip
def flatten(input: Path, output: Path) -> Result:
    with open_pdf(input) as doc:
        doc.bake()
        save_pdf(doc, output)
    return Result("Formularios y anotaciones integrados en la página", [output])
