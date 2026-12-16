"""Posiciones, colores y colocación de texto o imágenes sobre la página visible."""

from __future__ import annotations

import math
import re
from functools import lru_cache

import pymupdf

from .errors import PdfToolError

DEFAULT_MARGIN = 25.0
POINTS_PER_MM = 72 / 25.4
ALIASES = {"tl": "r1c1", "tc": "r1c3", "tr": "r1c5", "c": "r3c3", "bl": "r5c1", "bc": "r5c3", "br": "r5c5"}
GRID = [f"r{row}c{column}" for row in range(1, 6) for column in range(1, 6)]
CORNERS = [*ALIASES, *GRID]
_ROWS = ("arriba", "2da fila", "medio", "4ta fila", "abajo")
_COLUMNS = ("izquierda", "centro-izquierda", "centro", "centro-derecha", "derecha")

COLORS = {
    "negro": (0, 0, 0), "black": (0, 0, 0),
    "rojo": (1, 0, 0), "red": (1, 0, 0),
    "azul": (0, 0.1, 0.85), "blue": (0, 0.1, 0.85),
    "verde": (0, 0.45, 0.1), "green": (0, 0.45, 0.1),
    "gris": (0.45, 0.45, 0.45), "gray": (0.45, 0.45, 0.45),
    "amarillo": (1, 0.9, 0), "yellow": (1, 0.9, 0),
    "blanco": (1, 1, 1), "white": (1, 1, 1),
}  # fmt: skip


@lru_cache(maxsize=1)
def _font() -> pymupdf.Font:
    return pymupdf.Font("helv")


def text_width(text: str, size: float) -> float:
    """No usar pymupdf.get_text_length: mide de menos las palabras con tilde o eñe."""
    return _font().text_length(text, size)


def parse_corner(corner: str) -> tuple[int, int]:
    match = re.fullmatch(r"r([1-5])c([1-5])", ALIASES.get(corner, corner))
    if not match:
        raise PdfToolError(f"Posición inválida: '{corner}'. Usa r1c1..r5c5 o tl, tc, tr, c, bl, bc, br.")
    return int(match[1]), int(match[2])


def describe_corner(corner: str) -> str:
    row, column = parse_corner(corner)
    return f"{_ROWS[row - 1]} {_COLUMNS[column - 1]} (r{row}c{column})"


def parse_color(value: str) -> tuple[float, float, float]:
    text = value.strip().lower()
    if text in COLORS:
        return COLORS[text]
    if re.fullmatch(r"#[0-9a-f]{6}", text):
        red, green, blue = (int(text[i : i + 2], 16) / 255 for i in (1, 3, 5))
        return red, green, blue
    try:
        parts = [float(part) for part in text.split(",")]
    except ValueError:
        parts = []
    if any(part > 1 for part in parts):
        parts = [part / 255 for part in parts]
    if len(parts) == 3 and all(0 <= part <= 1 for part in parts):
        return parts[0], parts[1], parts[2]
    raise PdfToolError("Color inválido. Usa negro, rojo, azul, verde, gris, #RRGGBB o R,G,B.")


def upright(page: pymupdf.Page) -> pymupdf.Page:
    """Quita la rotación interna conservando el aspecto, para dibujar en coordenadas visibles.

    PyMuPDF pierde el recorte al normalizar páginas rotadas, por eso se recalcula aquí.
    """
    if not page.rotation:
        return page
    doc, number = page.parent, page.number
    media, crop = page.mediabox, page.cropbox
    is_cropped = abs(crop.width - media.width) > 0.01 or abs(crop.height - media.height) > 0.01
    target = None
    if is_cropped:
        visible = pymupdf.Rect(crop.x0 - media.x0, crop.y0, crop.x1 - media.x0, crop.y1)
        doc.xref_set_key(page.xref, "CropBox", _box(media))
        page = doc.reload_page(page)
        target = visible * page.rotation_matrix
    page.remove_rotation()
    page = doc[number]
    if target is not None:
        media = page.mediabox
        box = pymupdf.Rect(
            media.x0 + target.x0, media.y1 - target.y1, media.x0 + target.x1, media.y1 - target.y0
        )
        doc.xref_set_key(page.xref, "CropBox", _box(box))
        page = doc.reload_page(page)
    return page


def _box(rect: pymupdf.Rect) -> str:
    return f"[{rect.x0:.4f} {rect.y0:.4f} {rect.x1:.4f} {rect.y1:.4f}]"


def prepare(page: pymupdf.Page) -> pymupdf.Page:
    """Deja la página lista para superponer contenido sin heredar transformaciones."""
    page = upright(page)
    if not page.is_wrapped:
        page.wrap_contents()
    return page


def anchor(
    rect: pymupdf.Rect,
    corner: str,
    width: float,
    height: float,
    margin: float = DEFAULT_MARGIN,
    x: float | None = None,
    y: float | None = None,
) -> tuple[float, float]:
    """Esquina superior izquierda del elemento, siempre dentro de la página."""
    row, column = parse_corner(corner)
    left = margin + max(0.0, rect.width - 2 * margin - width) * (column - 1) / 4 if x is None else x
    top = margin + max(0.0, rect.height - 2 * margin - height) * (row - 1) / 4 if y is None else y
    return (
        max(0.0, min(left, rect.width - width)),
        max(0.0, min(top, rect.height - height)),
    )


def place_text(
    page: pymupdf.Page,
    text: str,
    corner: str,
    font_size: float,
    color: tuple[float, float, float],
    margin: float = DEFAULT_MARGIN,
    x: float | None = None,
    y: float | None = None,
) -> None:
    """La página debe venir de prepare()."""
    width = text_width(text, font_size)
    left, top = anchor(page.rect, corner, width, font_size, margin, x, y)
    page.insert_text((left, top + font_size * 0.85), text, fontname="helv", fontsize=font_size, color=color)


def place_image(
    page: pymupdf.Page,
    image: bytes,
    xref: int,
    corner: str,
    width: float,
    height: float,
    margin: float = DEFAULT_MARGIN,
    x: float | None = None,
    y: float | None = None,
) -> int:
    """Inserta la imagen y devuelve su xref para reutilizarla en las demás páginas."""
    left, top = anchor(page.rect, corner, width, height, margin, x, y)
    rect = pymupdf.Rect(left, top, left + width, top + height)
    if xref:
        page.insert_image(rect, xref=xref, keep_proportion=True)
        return xref
    return page.insert_image(rect, stream=image, keep_proportion=True)


def place_watermark(
    page: pymupdf.Page,
    text: str,
    font_size: float,
    color: tuple[float, float, float],
    opacity: float,
    angle: float,
) -> None:
    """Texto centrado a cualquier ángulo; reduce el tamaño hasta que quepa."""
    lines = text.replace("\\n", "\n").splitlines()
    widest = max(text_width(line, 1) for line in lines)
    cos, sin = abs(math.cos(math.radians(angle))), abs(math.sin(math.radians(angle)))
    tall = 1.2 * len(lines)
    fit = min(
        page.rect.width * 0.94 / max(widest * cos + tall * sin, 0.01),
        page.rect.height * 0.94 / max(widest * sin + tall * cos, 0.01),
    )
    size = min(font_size, fit)
    center = pymupdf.Point(page.rect.width / 2, page.rect.height / 2)
    top = center.y - size * tall / 2
    for index, line in enumerate(lines):
        width = text_width(line, size)
        page.insert_text(
            (center.x - width / 2, top + size * (1.2 * index + 0.95)),
            line,
            fontname="helv",
            fontsize=size,
            color=color,
            fill_opacity=opacity,
            stroke_opacity=opacity,
            morph=(center, pymupdf.Matrix(angle)),
        )


def paper_size(name: str, landscape: bool = False) -> tuple[float, float]:
    sizes = {"a3": (842, 1191), "a4": (595, 842), "a5": (420, 595), "carta": (612, 792), "oficio": (612, 936)}
    width, height = sizes[name.lower()]
    return (height, width) if landscape else (width, height)


PAPERS = ["a4", "a3", "a5", "carta", "oficio"]
