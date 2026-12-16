"""Apertura y guardado seguro de PDFs."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pymupdf

from .. import APP_NAME, __version__
from .errors import PdfToolError
from .pages import contiguous_runs

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)
# Los avisos internos no deben mezclarse con la salida del programa (por ejemplo, --json).
pymupdf.set_messages(stream=open(os.devnull, "w", encoding="utf-8"))

EDITABLE_METADATA = ("title", "author", "subject", "keywords")
PRODUCER = f"{APP_NAME} {__version__}"


@contextmanager
def open_pdf(path: Path, password: str | None = None) -> Iterator[pymupdf.Document]:
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise PdfToolError(f"No se pudo abrir {path.name}: {exc}") from exc
    try:
        if not doc.is_pdf:
            raise PdfToolError(f"{path.name} no es un PDF")
        if doc.needs_pass and not doc.authenticate(password or ""):
            if password:
                raise PdfToolError(f"Contraseña incorrecta para {path.name}")
            raise PdfToolError(
                f"{path.name} está protegido con contraseña. Desbloquéalo antes con 'unlock'."
            )
        if not len(doc):
            raise PdfToolError(f"{path.name} no tiene páginas")
        yield doc
    finally:
        if not doc.is_closed:
            doc.close()


@contextmanager
def new_pdf() -> Iterator[pymupdf.Document]:
    doc = pymupdf.open()
    try:
        yield doc
    finally:
        if not doc.is_closed:
            doc.close()


@contextmanager
def atomic_output(output: Path) -> Iterator[Path]:
    """Escribe en un temporal y reemplaza al final: nunca deja salidas a medias."""
    output.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".pdftool_", suffix=output.suffix, dir=output.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        yield temporary
        if os.name != "nt":
            umask = os.umask(0)
            os.umask(umask)
            temporary.chmod(0o666 & ~umask)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def save_pdf(doc: pymupdf.Document, output: Path, **options) -> Path:
    """Guarda conservando los metadatos del usuario y cierra el documento.

    Cerrar antes de reemplazar permite que la salida sea el mismo archivo de entrada.
    """
    metadata = {
        key: value
        for key, value in (doc.metadata or {}).items()
        if value and key not in ("format", "encryption")
    }
    metadata["producer"] = PRODUCER
    doc.set_metadata(metadata)
    settings = {"garbage": 3, "deflate": True, **options}
    with atomic_output(output) as temporary:
        doc.save(temporary, **settings)
        doc.close()
    return output


def write_text(output: Path, text: str, encoding: str = "utf-8") -> Path:
    with atomic_output(output) as temporary:
        temporary.write_text(text, encoding=encoding)
    return output


def copy_pages(target: pymupdf.Document, source: pymupdf.Document, pages: list[int]) -> None:
    for first, last in contiguous_runs(pages):
        target.insert_pdf(source, from_page=first, to_page=last)


def has_text_layer(path: Path, sample: int = 5, minimum: int = 20) -> bool:
    """False si el PDF parece escaneado (casi sin texto en las primeras páginas)."""
    with open_pdf(path) as doc:
        count = min(sample, len(doc))
        return sum(len(doc[i].get_text().strip()) for i in range(count)) >= minimum


def is_scan(page: pymupdf.Page, coverage: float = 0.6) -> bool:
    """True si una sola imagen cubre casi toda la página: su texto, si hay, viene de un OCR."""
    area = abs(page.rect)
    return any(abs(pymupdf.Rect(item["bbox"]) & page.rect) >= coverage * area for item in page.get_image_info())
