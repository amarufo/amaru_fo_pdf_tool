"""Preguntas del menu, generadas a partir de los parámetros de cada herramienta."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.markup import escape
from rich.prompt import Prompt

from ..core.errors import PdfToolError
from ..core.layout import describe_corner, parse_color, parse_corner
from ..core.pages import PAGES_HELP
from ..core.paths import IMAGE_EXTENSIONS, human_size, natural_key
from ..registry import INPUT_KINDS, Param
from ..runner import check_input, check_value
from .art import position_grid
from .console import console, fail

BACK = "<"


class Back(Exception):
    """El usuario quiere volver atrás."""


def ask(message: str, default: str | None = None, password: bool = False) -> str:
    shown = f" [dim]({escape(default)})[/]" if default else ""
    answer = Prompt.ask(f"[bold]{escape(message)}[/]{shown}", default=default or "", show_default=False, password=password)
    if answer.strip() == BACK:
        raise Back
    return answer.strip()


def confirm(message: str, default: bool = True) -> bool:
    while True:
        answer = ask(message, "S/n" if default else "s/N").lower()
        if answer in ("s/n", ""):
            return default
        if answer in ("s", "si", "sí", "y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        fail("Responde s o n")


def _nearby(kind: str, folder: Path) -> list[Path]:
    """Archivos de la carpeta de trabajo que sirven para la pregunta."""
    try:
        entries = [item for item in folder.iterdir() if not item.name.startswith(".")]
    except OSError:
        return []
    if kind == "dir":
        matches = [item for item in entries if item.is_dir()]
    else:
        wanted = {"pdf": {".pdf"}, "spec": {".pdf"}, "image": IMAGE_EXTENSIONS}.get(kind)
        matches = [item for item in entries if item.is_file() and (wanted is None or item.suffix.lower() in wanted)]
    return sorted(matches, key=natural_key)[:15]


def ask_path(param: Param, workdir: Path | None) -> Any:
    """Permite elegir por número, escribir, pegar o arrastrar una ruta."""
    folder = workdir or Path.cwd()
    options = _nearby(param.kind, folder)
    if options:
        console.print(f"[dim]En {escape(str(folder))}:[/]")
        for index, item in enumerate(options, 1):
            size = f" [dim]{human_size(item.stat().st_size)}[/]" if item.is_file() else "/"
            console.print(f"  [yellow]{index:>2}[/] {escape(item.name)}{size}")
    hint = "números o rutas separadas por ';'" if param.many else "número o ruta"
    while True:
        answer = ask(f"{param.help} [{hint}]")
        if not answer:
            if not param.required:
                return None
            fail("Este dato es necesario. Escribe < para volver")
            continue
        try:
            if param.many:
                items = [part.strip() for part in answer.split(";") if part.strip()]
                if all(part.isdigit() for part in answer.replace(",", " ").split()):
                    items = answer.replace(",", " ").split()
            else:
                items = [answer]
            chosen = [
                str(options[int(item) - 1]) if item.isdigit() and 0 < int(item) <= len(options) else item for item in items
            ]
            if param.kind != "spec":
                chosen = [check_input(param, item, workdir) for item in chosen]
            return chosen if param.many else chosen[0]
        except PdfToolError as exc:
            fail(str(exc))


def ask_param(param: Param, workdir: Path | None = None) -> Any:
    if param.kind in INPUT_KINDS or param.kind == "spec":
        if param.kind == "spec":
            console.print("[dim]Agrega :páginas a cada ruta, por ejemplo informe.pdf:1,3-5[/]")
        return ask_path(param, workdir)
    default = param.default if param.menu_default is None else param.menu_default
    if param.kind == "flag":
        # Una bandera invertida (--no-recursive) se pregunta en negativo: 'si' la desactiva.
        answer = confirm(param.help, not default if param.inverted else bool(default))
        return not answer if param.inverted else answer
    if param.kind == "corner":
        console.print(position_grid({default: "aqui"}))
    label = param.help
    if param.choices and param.kind != "corner":
        label += f" [{', '.join(str(choice) for choice in param.choices)}]"
    while True:
        answer = ask(label, "todas" if param.kind == "pages" and not param.required else _text(default), param.kind == "password")
        if not answer:
            if not param.required:
                return default
            fail("Este dato es necesario. Escribe < para volver")
            continue
        try:
            return _convert(param, answer)
        except (PdfToolError, ValueError) as exc:
            fail(str(exc))


def _text(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


def _convert(param: Param, answer: str) -> Any:
    if param.kind == "corner":
        answer = answer.lower()
        parse_corner(answer)
        console.print(f"[green]Posicion: {describe_corner(answer)}[/]")
        return answer
    if param.kind == "color":
        parse_color(answer)
        return answer
    if param.kind == "pages":
        return answer
    value: Any = answer
    if param.kind in ("int", "float"):
        try:
            value = int(answer) if param.kind == "int" else float(answer.replace(",", "."))
        except ValueError:
            raise PdfToolError("Escribe un número válido") from None
        check_value(param, value)
    if param.choices and value not in param.choices:
        raise PdfToolError(f"Opciones: {', '.join(str(choice) for choice in param.choices)}")
    return [value] if param.many else value


__all__ = ["BACK", "PAGES_HELP", "Back", "ask", "ask_param", "confirm"]
