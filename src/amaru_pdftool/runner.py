"""Ejecuta una herramienta: válida entradas, calcula la salida y llama a la funcion."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import settings
from .core import paths
from .core.errors import PdfToolError
from .core.results import Result
from .registry import INPUT_KINDS, Param, Tool


def check_input(param: Param, raw: str | Path, workdir: Path | None) -> Path:
    path = paths.resolve_input(raw, workdir)
    if param.kind == "dir" and not path.is_dir():
        raise PdfToolError(f"No es una carpeta: {path}")
    if param.kind in ("pdf", "file", "image") and not path.is_file():
        raise PdfToolError(f"No es un archivo: {path}")
    return path


def check_value(param: Param, value: Any) -> Any:
    if param.minimum is not None and value is not None and value < param.minimum:
        raise PdfToolError(f"{param.flags[0] if param.flags else param.name} debe ser {param.minimum:g} o mayor")
    return value


def prepare(tool: Tool, values: dict[str, Any]) -> dict[str, Any]:
    """Completa valores por defecto y resuelve rutas de entrada y salida."""
    config = settings.load()
    ready: dict[str, Any] = {}
    primary: Path | None = None
    for param in tool.params:
        value = values.get(param.name)
        if value is None:
            value = config.lang if param.name == "lang" else param.default
        if param.required and value in (None, "", []):
            raise PdfToolError(f"Falta un dato: {param.help}")
        if param.kind in INPUT_KINDS and value not in (None, []):
            if param.many:
                value = [check_input(param, item, config.workdir_path) for item in value]
            else:
                value = check_input(param, value, config.workdir_path)
            primary = primary or (value[0] if param.many else value)
        ready[param.name] = check_value(param, value)
    if tool.output:
        given = values.get("output")
        if tool.output.beside:
            ready["output"] = paths.clean_path(given) if given else config.output_path
        else:
            ready["output"] = paths.resolve_output(
                given, primary or Path("resultado"), tool.output.suffix, tool.output.ext, config.output_path
            )
    return ready


def execute(tool: Tool, values: dict[str, Any]) -> Result:
    return tool.func(**prepare(tool, values))
