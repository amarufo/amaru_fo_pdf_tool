"""Optimizar y reparar."""

from __future__ import annotations

import shutil
from pathlib import Path

import pymupdf

from ..core.documents import atomic_output, new_pdf, open_pdf, save_pdf
from ..core.errors import PdfToolError
from ..core.paths import human_size
from ..core.results import Result, TableData
from ..registry import Output, flag, option, pdf, tool
from ..ui.console import track

LEVELS = {"suave": None, "media": (150, 75), "fuerte": (96, 55)}


def _size_table(before: int, after: int) -> TableData:
    saved = f"{(1 - after / before) * 100:.1f} %" if before else "-"
    return TableData("Peso", ["Antes", "Después", "Ahorro"], [[human_size(before), human_size(after), saved]])


@tool(
    "compress", "peso", "Reducir el peso del PDF",
    pdf(),
    option("level", "--level", "str", "suave", "suave = sin perdida; media y fuerte recomprimen imágenes",
           choices=tuple(LEVELS), ask=True, menu_default="media"),
    output=Output("_optimizado"), example="pdftool compress escaneo.pdf --level media",
)  # fmt: skip
def compress(input: Path, output: Path, level: str) -> Result:
    before = input.stat().st_size
    original = input.read_bytes() if input.resolve() == output.resolve() else None
    with open_pdf(input) as doc:
        if LEVELS[level]:
            dpi, quality = LEVELS[level]
            doc.rewrite_images(dpi_threshold=dpi + 10, dpi_target=dpi, quality=quality)
            doc.subset_fonts()
        save_pdf(doc, output, garbage=4, deflate_images=True, deflate_fonts=True, use_objstms=1)
    result = Result("PDF optimizado", [output])
    if output.stat().st_size >= before:
        with atomic_output(output) as temporary:
            temporary.write_bytes(original) if original is not None else shutil.copyfile(input, temporary)
        result.message = "El PDF ya estaba optimizado; se conservó el original"
        if level != "fuerte":
            result.warnings.append("Prueba un nivel mayor con --level media o --level fuerte.")
    result.tables.append(_size_table(before, output.stat().st_size))
    return result


@tool(
    "grayscale", "peso", "Convertir a escala de grises",
    pdf(), output=Output("_grises"), example="pdftool grayscale folleto.pdf",
)  # fmt: skip
def grayscale(input: Path, output: Path) -> Result:
    before = input.stat().st_size
    with open_pdf(input) as doc:
        for index in track(range(len(doc)), "Convirtiendo a grises"):
            doc[index].recolor(1)
        save_pdf(doc, output)
    return Result("PDF en escala de grises", [output], [_size_table(before, output.stat().st_size)])


@tool(
    "rasterize", "peso", "Convertir cada página en imagen (no editable ni copiable)",
    pdf(), option("dpi", "--dpi", "int", 150, "Resolución", ask=True, minimum=50),
    option("quality", "--quality", "int", 80, "Calidad JPG de 1 a 100", minimum=1),
    flag("gray", "--gray", "En escala de grises", ask=True),
    output=Output("_imagen"), example="pdftool rasterize contrato.pdf --dpi 200",
)  # fmt: skip
def rasterize(input: Path, output: Path, dpi: int, quality: int, gray: bool) -> Result:
    if quality > 100:
        raise PdfToolError("La calidad va de 1 a 100")
    colors = pymupdf.csGRAY if gray else pymupdf.csRGB
    with open_pdf(input) as doc, new_pdf() as out:
        for index in track(range(len(doc)), "Creando imágenes"):
            page = doc[index]
            data = page.get_pixmap(dpi=dpi, colorspace=colors, alpha=False).tobytes("jpg", jpg_quality=quality)
            target = out.new_page(width=page.rect.width, height=page.rect.height)
            target.insert_image(target.rect, stream=data)
        total = len(out)
        save_pdf(out, output)
    return Result(f"Páginas convertidas en imagen: {total}", [output])


@tool(
    "repair", "reparacion", "Reparar un PDF dañado",
    pdf(), output=Output("_reparado"), example="pdftool repair roto.pdf",
)  # fmt: skip
def repair(input: Path, output: Path) -> Result:
    result = Result("", [output])
    rows = []
    with open_pdf(input) as doc, new_pdf() as out:
        damaged = doc.is_repaired
        lost = 0
        for index in track(range(len(doc)), "Recuperando páginas"):
            try:
                doc[index].get_displaylist()
                out.insert_pdf(doc, from_page=index, to_page=index)
            except Exception as exc:
                lost += 1
                rows.append([str(index + 1), str(exc)])
        if not len(out):
            raise PdfToolError("No se pudo recuperar ninguna página")
        out.set_metadata({k: v for k, v in doc.metadata.items() if k not in ("format", "encryption")})
        if not lost:
            out.set_toc(doc.get_toc())
        recovered = len(out)
        save_pdf(out, output, garbage=4, clean=True)
    result.message = f"Páginas recuperadas: {recovered}"
    if rows:
        result.tables.append(TableData("Páginas perdidas", ["Página", "Motivo"], rows))
    if not damaged and not rows:
        result.warnings.append("El PDF no tenía daños de estructura; se reescribió limpio.")
    return result
