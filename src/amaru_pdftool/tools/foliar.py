"""Foliar y firmar."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from ..core import layout
from ..core.documents import new_pdf, open_pdf, save_pdf
from ..core.errors import PdfToolError
from ..core.pages import parse_pages
from ..core.paths import discover
from ..core.results import Result, TableData
from ..registry import Output, Param, corner, flag, option, pages, pdf, recursive_off, tool
from ..ui.console import track
from .organizar import collect_pdfs, merge_documents

# Las superposiciones no recomprimen imágenes: es más rápido y no altera el escaneo original.
OVERLAY = {"garbage": 1, "deflate_images": False, "deflate_fonts": False}


@dataclass(frozen=True)
class Folio:
    corner: str
    digits: int = 6
    reverse: bool = False
    start: int = 1
    size: float = 13
    color: str = "negro"
    prefix: str = ""
    suffix: str = ""
    margin: float = layout.DEFAULT_MARGIN
    x: float | None = None
    y: float | None = None

    def label(self, index: int, total: int) -> str:
        value = self.start + (total - 1 - index if self.reverse else index)
        return f"{self.prefix}{value:0{self.digits}d}{self.suffix}"

    def draw(self, page: pymupdf.Page, index: int, total: int) -> None:
        if self.size <= 0:
            raise PdfToolError("El tamaño del folio debe ser mayor que 0")
        color = layout.parse_color(self.color)
        layout.place_text(
            page, self.label(index, total), self.corner, self.size, color, self.margin, self.x, self.y
        )

    def summary(self, total: int) -> TableData:
        samples = sorted({0, total // 2, total - 1})
        return TableData(
            "Numeración", ["Página", "Folio"], [[str(i + 1), self.label(i, total)] for i in samples]
        )


class Signature:
    """Imagen de firma; se incrusta una sola vez por documento."""

    def __init__(
        self, path: Path, corner: str, width: float, height: float, scale: float,
        margin: float = layout.DEFAULT_MARGIN, x: float | None = None, y: float | None = None,
    ) -> None:  # fmt: skip
        if min(width, height, scale) <= 0:
            raise PdfToolError("El tamaño y la escala de la firma deben ser mayores que 0")
        self.data = path.read_bytes()
        try:
            pymupdf.Pixmap(self.data)
        except Exception as exc:
            raise PdfToolError(f"La firma no es una imagen válida: {path.name}") from exc
        self.corner, self.width, self.height = corner, width * scale, height * scale
        self.margin, self.x, self.y = margin, x, y
        self.xref = 0

    def draw(self, page: pymupdf.Page) -> None:
        self.xref = layout.place_image(
            page, self.data, self.xref, self.corner, self.width, self.height, self.margin, self.x, self.y
        )


def apply(
    doc: pymupdf.Document, folio: Folio | None, signature: Signature | None, spec: str | None, label: str
) -> int:
    """Dibuja folio y firma; devuelve cuantas páginas se firmaron."""
    total = len(doc)
    signed = set(parse_pages(spec, total)) if signature else set()
    if signature:
        signature.xref = 0
    for index in track(range(total), label):
        if not folio and index not in signed:
            continue
        page = layout.prepare(doc[index])
        if folio:
            folio.draw(page, index, total)
        if signature and index in signed:
            signature.draw(page)
    return len(signed)


def render_preview(
    source: Path, output: Path, folio: Folio | None, signature: Signature | None, page_number: int = 1
) -> Path:
    with open_pdf(source) as doc, new_pdf() as sample:
        total = len(doc)
        if not 1 <= page_number <= total:
            raise PdfToolError(f"Página fuera de rango: {page_number} (tiene {total} páginas)")
        sample.insert_pdf(doc, from_page=page_number - 1, to_page=page_number - 1)
        page = layout.prepare(sample[0])
        if folio:
            folio.draw(page, page_number - 1, total)
        if signature:
            signature.xref = 0
            signature.draw(page)
        output.parent.mkdir(parents=True, exist_ok=True)
        page.get_pixmap(dpi=130).save(output)
    return output


# --- Parámetros compartidos -----------------------------------------------------------------

SIGNATURE = option("signature", "--signature", "image", None, "Imagen de firma (mejor PNG transparente)", required=True)
FOLIO_PARAMS: tuple[Param, ...] = (
    option("digits", "--digits", "int", 6, "Cantidad de dígitos", ask=True, minimum=1),
    flag("reverse", "--reverse", "Numerar de atrás hacia adelante (última página = inicial)", ask=True, menu_default=True),
    option("start", "--start", "int", 1, "Número inicial", ask=True, minimum=0),
    option("font_size", "--font-size", "float", 13, "Tamaño base del folio en puntos"),
    option("number_color", ("--number-color", "--color"), "color", "negro", "Color del folio: negro, rojo, azul, #RRGGBB"),
    option("number_scale", "--number-scale", "float", 1.0, "Escala del folio (2 = doble)"),
    option("prefix", "--prefix", "str", "", "Texto antes del número"),
    option("suffix", "--suffix", "str", "", "Texto después del número"),
)  # fmt: skip
SIGN_SIZE: tuple[Param, ...] = (
    option("width", ("--signature-width", "--width"), "float", 100.0, "Ancho base de la firma en puntos"),
    option("height", ("--signature-height", "--height"), "float", 40.0, "Alto base de la firma en puntos"),
    option("scale", ("--signature-scale", "--scale"), "float", 1.0, "Escala de la firma", ask=True),
)
MARGIN = option("margin", "--margin", "float", layout.DEFAULT_MARGIN, "Margen al borde en puntos", minimum=0)
EXACT: tuple[Param, ...] = (
    option("x", "--x", "float", None, "Posición X exacta en puntos"),
    option("y", "--y", "float", None, "Posición Y exacta en puntos"),
)
NUMBER_CORNER = corner("number_corner", "--number-corner", "tr", "Posición del folio")
SIGN_CORNER = corner("signature_corner", "--signature-corner", "br", "Posición de la firma")
SIGN_PAGES = option("signature_pages", "--signature-pages", "pages", None, "Páginas que llevan firma", ask=True)


def _folio(corner: str, values: dict, **extra) -> Folio:
    return Folio(
        corner, values["digits"], values["reverse"], values["start"],
        values["font_size"] * values["number_scale"], values["number_color"],
        values["prefix"], values["suffix"], values["margin"], **extra,
    )  # fmt: skip


def _signature(path: Path, corner: str, values: dict, **extra) -> Signature:
    return Signature(path, corner, values["width"], values["height"], values["scale"], values["margin"], **extra)


def _preview_stamp(output: Path, values: dict) -> Path:
    return render_preview(
        values["input"], output, _folio(values["number_corner"], values),
        _signature(values["signature"], values["signature_corner"], values),
    )  # fmt: skip


def _preview_number(output: Path, values: dict) -> Path:
    folio = _folio(values["corner"], values, x=values["x"], y=values["y"])
    return render_preview(values["input"], output, folio, None)


def _preview_sign(output: Path, values: dict) -> Path:
    signature = _signature(values["signature"], values["corner"], values, x=values["x"], y=values["y"])
    return render_preview(values["input"], output, None, signature)


# --- Herramientas ---------------------------------------------------------------------------


@tool(
    "number", "folio", "Numerar (foliar) páginas",
    pdf(), corner("corner", "--corner", "tr", "Posición del folio"), *FOLIO_PARAMS, MARGIN, *EXACT,
    output=Output("_numerado"), aliases=("foliar-pdf",), preview=_preview_number,
    example="pdftool number expediente.pdf --reverse --digits 4 --color rojo",
)  # fmt: skip
def number(input: Path, output: Path, corner: str, x: float | None, y: float | None, **values) -> Result:
    folio = _folio(corner, values, x=x, y=y)
    with open_pdf(input) as doc:
        table = folio.summary(len(doc))
        apply(doc, folio, None, None, "Numerando")
        save_pdf(doc, output, **OVERLAY)
    return Result(f"PDF numerado: {layout.describe_corner(corner)}", [output], [table])


@tool(
    "sign", "firma", "Insertar firma o sello en un PDF",
    pdf(), SIGNATURE, corner("corner", "--corner", "br", "Posición de la firma"), pages("Páginas a firmar"),
    *SIGN_SIZE, MARGIN, *EXACT,
    output=Output("_firmado"), preview=_preview_sign,
    example="pdftool sign contrato.pdf --signature firma.png --pages fin",
)  # fmt: skip
def sign(
    input: Path, signature: Path, output: Path, corner: str, pages: str | None,
    x: float | None, y: float | None, **values,
) -> Result:  # fmt: skip
    stamp_image = _signature(signature, corner, values, x=x, y=y)
    with open_pdf(input) as doc:
        count = apply(doc, None, stamp_image, pages, "Firmando")
        save_pdf(doc, output, **OVERLAY)
    return Result(f"Páginas firmadas: {count}", [output])


@tool(
    "sign-folder", "firma", "Firmar todos los PDFs de una carpeta",
    Param("input_dir", "Carpeta con PDFs", "dir", required=True), SIGNATURE,
    corner("corner", "--corner", "br", "Posición de la firma"), pages("Páginas a firmar en cada PDF"),
    *SIGN_SIZE, MARGIN, recursive_off(),
    output=Output("_firmados", ext=""),
    example="pdftool sign-folder contratos/ --signature firma.png --pages fin",
)  # fmt: skip
def sign_folder(
    input_dir: Path, signature: Path, output: Path, corner: str, pages: str | None, recursive: bool, **values
) -> Result:
    if output.resolve() == input_dir.resolve():
        raise PdfToolError("La carpeta de salida debe ser distinta de la de entrada")
    files = discover(input_dir, recursive=recursive, exclude=[output])
    if not files:
        raise PdfToolError(f"No se encontraron PDFs en {input_dir}")
    stamp_image = _signature(signature, corner, values)
    result = Result("")
    for file in track(files, "Firmando PDFs"):
        target = output / file.relative_to(input_dir)
        try:
            with open_pdf(file) as doc:
                apply(doc, None, stamp_image, pages, "")
                save_pdf(doc, target, **OVERLAY)
            result.outputs.append(target)
        except Exception as exc:
            result.failures.append((file, str(exc)))
    result.message = f"PDFs firmados: {len(result.outputs)} de {len(files)}"
    return result


@tool(
    "stamp", "expediente", "Numerar y firmar en una sola acción",
    pdf(), SIGNATURE, NUMBER_CORNER, SIGN_CORNER, *FOLIO_PARAMS, *SIGN_SIZE, SIGN_PAGES, MARGIN,
    option("preview", "--preview", "str", None, "Guardar también una muestra PNG de la primera página"),
    output=Output("_numerado_firmado"), preview=_preview_stamp,
    example="pdftool stamp expediente.pdf --signature firma.png --reverse --preview muestra.png",
)  # fmt: skip
def stamp(
    input: Path, signature: Path, output: Path, number_corner: str, signature_corner: str,
    signature_pages: str | None, preview: str | None, **values,
) -> Result:  # fmt: skip
    folio = _folio(number_corner, values)
    stamp_image = _signature(signature, signature_corner, values)
    outputs = [output]
    if preview:
        outputs.append(render_preview(input, Path(preview).expanduser(), folio, stamp_image))
    with open_pdf(input) as doc:
        table = folio.summary(len(doc))
        count = apply(doc, folio, stamp_image, signature_pages, "Numerando y firmando")
        save_pdf(doc, output, **OVERLAY)
    return Result(f"PDF numerado; páginas firmadas: {count}", outputs, [table])


@tool(
    "folder-stamp", "expediente", "Unir una carpeta, foliar y firmar",
    Param("input_dir", "Carpeta con PDFs", "dir", required=True), SIGNATURE, NUMBER_CORNER, SIGN_CORNER,
    *FOLIO_PARAMS, *SIGN_SIZE, SIGN_PAGES, MARGIN, recursive_off(),
    option("collect_dir", "--collect-dir", "str", None, "Copiar además los PDFs con prefijo a esta carpeta"),
    option("collect_start", "--collect-start", "int", 1, "Número inicial del prefijo", minimum=0),
    output=Output("_foliado_firmado"),
    example="pdftool folder-stamp expediente/ --signature firma.png --reverse",
)  # fmt: skip
def folder_stamp(
    input_dir: Path, signature: Path, output: Path, number_corner: str, signature_corner: str,
    signature_pages: str | None, recursive: bool, collect_dir: str | None, collect_start: int, **values,
) -> Result:  # fmt: skip
    folio = _folio(number_corner, values)
    stamp_image = _signature(signature, signature_corner, values)
    collected = Path(collect_dir).expanduser() if collect_dir else None
    files = discover(input_dir, recursive=recursive, exclude=[output, collected])
    if not files:
        raise PdfToolError(f"No se encontraron PDFs en {input_dir}")
    outputs = [output]
    if collected:
        outputs += collect_pdfs(input_dir, collected, collect_start, recursive).outputs
    with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
        merged = merge_documents(files, Path(folder) / "unido.pdf")
        with open_pdf(merged) as doc:
            table = folio.summary(len(doc))
            apply(doc, folio, stamp_image, signature_pages, "Numerando y firmando")
            save_pdf(doc, output, **OVERLAY)
    return Result(f"Expediente creado con {len(files)} PDFs", outputs, [table])


@tool(
    "preview", "expediente", "Muestra PNG de cómo quedarán folio y firma",
    pdf(), option("signature", "--signature", "image", None, "Imagen de firma (opcional)", ask=True),
    NUMBER_CORNER, SIGN_CORNER, *FOLIO_PARAMS, *SIGN_SIZE, MARGIN,
    option("page", "--page", "int", 1, "Página de muestra", ask=True, minimum=1),
    output=Output("_muestra", ".png"),
    example="pdftool preview expediente.pdf --signature firma.png --page 3",
)  # fmt: skip
def preview(
    input: Path, signature: Path | None, output: Path, number_corner: str, signature_corner: str,
    page: int, **values,
) -> Result:  # fmt: skip
    stamp_image = _signature(signature, signature_corner, values) if signature else None
    render_preview(input, output, _folio(number_corner, values), stamp_image, page)
    return Result(f"Muestra de la página {page}", [output])
