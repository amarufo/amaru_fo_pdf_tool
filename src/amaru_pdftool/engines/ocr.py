"""OCR con el motor Tesseract incluido en PyMuPDF: solo necesita los modelos de idioma."""

from __future__ import annotations

import os
import re
import shutil
import urllib.request
from pathlib import Path

import pymupdf

from ..core import layout
from ..core.documents import atomic_output, open_pdf, save_pdf
from ..core.errors import PdfToolError
from ..settings import data_dir
from ..ui.console import track

MODEL_URL = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/{language}.traineddata"
OCR_DPI = 300


def languages(spec: str) -> list[str]:
    found = [part for part in re.split(r"[+,;\s]+", spec.strip()) if part]
    if not found or any(not re.fullmatch(r"[A-Za-z_]+", part) for part in found):
        raise PdfToolError(f"Idioma OCR inválido: '{spec}'. Ejemplos: spa, eng, spa+eng")
    return found


def model_dir() -> Path:
    return data_dir() / "tessdata"


def _candidates() -> list[Path]:
    paths = [model_dir(), Path.home() / "tessdata"]
    if os.environ.get("TESSDATA_PREFIX"):
        paths.insert(0, Path(os.environ["TESSDATA_PREFIX"]))
    if os.name == "nt":
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(variable)
            if base:
                paths += [Path(base) / "Tesseract-OCR/tessdata", Path(base) / "Programs/Tesseract-OCR/tessdata"]
    else:
        paths += sorted(Path("/usr/share/tesseract-ocr").glob("*/tessdata"), reverse=True)
        paths += [Path("/usr/share/tessdata"), Path("/usr/local/share/tessdata"), Path("/opt/homebrew/share/tessdata")]
    return [path for path in paths if path.is_dir()]


def installed_languages() -> list[str]:
    return sorted({item.stem for path in _candidates() for item in path.glob("*.traineddata") if item.stem != "osd"})


def find_tessdata(spec: str) -> Path | None:
    """Carpeta que contiene todos los idiomas pedidos."""
    wanted = languages(spec)
    for folder in _candidates():
        if all((folder / f"{item}.traineddata").is_file() for item in wanted):
            return folder
    return None


def require_tessdata(spec: str) -> Path:
    folder = find_tessdata(spec)
    if folder is None:
        wanted = languages(spec)
        raise PdfToolError(f"Falta el modelo OCR '{spec}'. Descárgalo con: pdftool ocr-lang {' '.join(wanted)}")
    return folder


def download(language: str) -> Path:
    """Descarga un modelo oficial de Tesseract a la carpeta de datos del usuario."""
    (name,) = languages(language)
    target = model_dir() / f"{name}.traineddata"
    if target.is_file():
        return target
    request = urllib.request.Request(MODEL_URL.format(language=name), headers={"User-Agent": "pdftool"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, atomic_output(target) as temporary:
            with temporary.open("wb") as handle:
                shutil.copyfileobj(response, handle)
            if temporary.stat().st_size < 10_000:
                raise PdfToolError(f"La descarga de '{name}' llegó incompleta")
    except OSError as exc:
        raise PdfToolError(f"No se pudo descargar el idioma '{name}': {exc}") from exc
    return target


def text_page(page: pymupdf.Page, lang: str, tessdata: Path, dpi: int = OCR_DPI) -> pymupdf.TextPage:
    return page.get_textpage_ocr(language="+".join(languages(lang)), dpi=dpi, full=True, tessdata=str(tessdata))


def needs_ocr(page: pymupdf.Page) -> bool:
    """Sin texto propio pero con algo dibujado."""
    return not page.get_text().strip() and bool(page.get_bboxlog())


def _write_invisible(page: pymupdf.Page, line: list) -> None:
    """Escribe una línea con base común; si no, los lectores la parten en varias."""
    top, bottom = min(word[1] for word in line), max(word[3] for word in line)
    size, baseline = max((bottom - top) * 0.8, 1), bottom - (bottom - top) * 0.2
    for x0, _, x1, _, text, *_ in line:
        natural = layout.text_width(text, size)
        if natural <= 0 or x1 <= x0:
            continue
        origin = pymupdf.Point(x0, baseline)
        page.insert_text(  # el espacio final evita que los lectores peguen las palabras
            origin, f"{text} ", fontname="helv", fontsize=size, render_mode=3,
            morph=(origin, pymupdf.Matrix((x1 - x0) / natural, 1)),
        )  # fmt: skip


def make_searchable(source: Path, output: Path, lang: str, force: bool = False, dpi: int = OCR_DPI) -> int:
    """Agrega texto invisible sobre la página original, sin recomprimir el escaneo."""
    tessdata = require_tessdata(lang)
    with open_pdf(source) as doc:
        chosen = [index for index in range(len(doc)) if force or needs_ocr(doc[index])]
        for index in track(chosen, "Reconociendo texto"):
            page = layout.prepare(doc[index])
            words = text_page(page, lang, tessdata, dpi).extractWORDS()
            lines: dict[tuple[int, int], list] = {}
            for word in words:
                lines.setdefault((word[5], word[6]), []).append(word)
            for line in lines.values():
                _write_invisible(page, line)
            page.clean_contents(sanitize=False)  # cada palabra crea un bloque aparte: se unen en uno
        save_pdf(doc, output, deflate_images=False)
    return len(chosen)
