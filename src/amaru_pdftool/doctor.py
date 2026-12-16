"""Diagnóstico de la instalación."""

from __future__ import annotations

import platform
import shutil
import tempfile
from importlib import metadata
from pathlib import Path

from . import __version__, settings
from .core.documents import new_pdf, open_pdf, save_pdf
from .core.results import Result, TableData
from .engines import ai, ocr, render


def engines() -> dict[str, bool]:
    """Estado rápido para la cabecera del menu."""
    return {
        "OCR": bool(ocr.installed_languages()),
        "Markdown": ai.available("pymupdf4llm"),
        "Docling": ai.available("docling"),
        "Marker": ai.available("marker"),
        "Office": render.find_office() is not None,
    }


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "-"


def _self_test() -> str | None:
    """Crea, guarda y relee un PDF; devuelve el error o None."""
    try:
        with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
            path = Path(folder) / "prueba.pdf"
            with new_pdf() as doc:
                doc.new_page().insert_text((72, 72), "prueba")
                save_pdf(doc, path)
            with open_pdf(path) as doc:
                return None if "prueba" in doc[0].get_text() else "el texto no se pudo releer"
    except Exception as exc:
        return str(exc)


def run() -> Result:
    state = engines()
    failure = _self_test()
    languages = ", ".join(ocr.installed_languages())
    rows = [
        ["pdftool", "ok", __version__],
        ["Python", "ok", platform.python_version()],
        ["PyMuPDF", "falla" if failure else "ok", failure or _version("pymupdf")],
        ["OCR integrado", "ok" if languages else "opcional", languages or "pdftool ocr-lang spa"],
        ["Markdown (pymupdf4llm)", _mark(state["Markdown"]), _version("pymupdf4llm")],
        ["Docling", _mark(state["Docling"]), _version("docling")],
        ["Marker (GPL-3)", _mark(state["Marker"]), _version("marker-pdf")],
        ["Tesseract (mejora Docling)", _mark(bool(shutil.which("tesseract"))), shutil.which("tesseract") or "-"],
        ["LibreOffice", _mark(state["Office"]), render.find_office() or "-"],
        ["Configuración", "ok" if settings.config_file().exists() else "por defecto", str(settings.config_file())],
    ]
    result = Result("Instalación correcta", tables=[TableData("Diagnóstico", ["Componente", "Estado", "Detalle"], rows)])
    if failure:
        result.message = "La instalación tiene problemas"
        result.failures.append((Path("PyMuPDF"), failure))
    return result


def _mark(present: bool) -> str:
    return "ok" if present else "opcional"
