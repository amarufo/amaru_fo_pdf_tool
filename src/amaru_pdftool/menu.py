"""Menú interactivo: categoría > herramienta (agrupada) > preguntas."""

from __future__ import annotations

import time
from typing import Any

from rich.markup import escape
from rich.rule import Rule

from . import settings
from .core.errors import PdfToolError
from .core.paths import clean_path, default_output
from .registry import CATEGORIES, Category, Tool, find, in_category, search
from .runner import execute, prepare
from .ui import views
from .ui.console import console, fail, show_result, warn
from .ui.prompts import BACK, Back, ask, ask_param, confirm

HELP = "[dim]número = elegir   texto = buscar   g = guía   c = carpetas   d = diagnóstico   0 = salir[/]"


def run() -> int:
    from .doctor import engines

    views.header(settings.load(), engines())
    while True:
        try:
            views.categories()
            console.print(HELP)
            answer = ask("¿Qué necesitas hacer?").lower()
            if answer in ("0", "salir", "q"):
                break
            if answer:
                _main_choice(answer)
        except Back:
            continue
        except (EOFError, KeyboardInterrupt):
            console.print()
            break
    console.print("[cyan]Hasta luego.[/]")
    return 0


def _main_choice(answer: str) -> None:
    if answer == "g":
        views.guide()
    elif answer == "d":
        from .doctor import run as diagnose

        show_result(diagnose())
    elif answer == "c":
        _configure()
    elif answer.isdigit():
        if not 1 <= int(answer) <= len(CATEGORIES):
            fail(f"Elige un número del 1 al {len(CATEGORIES)}")
            return
        _browse(CATEGORIES[int(answer) - 1])
    elif find(answer):
        _launch(find(answer))
    elif len(answer) < 3:
        warn("Escribe un número o al menos 3 letras para buscar")
    else:
        found = search(answer)
        if found:
            _pick(found, f"Resultados: {escape(answer)}", "cyan")
        else:
            warn(f"Ninguna herramienta coincide con '{answer}'")


def _browse(category: Category) -> None:
    _pick(in_category(category), category.title, category.color)


def _pick(tools: list[Tool], title: str, color: str) -> None:
    while True:
        views.tool_table(tools, title, color)
        try:
            answer = ask(f"Herramienta [1-{len(tools)}, {BACK} = volver]").lower()
        except Back:
            return
        if answer in ("", "0"):
            return
        tool = tools[int(answer) - 1] if answer.isdigit() and 1 <= int(answer) <= len(tools) else find(answer)
        if tool:
            _launch(tool)
        else:
            fail("Opción no válida")


def _launch(tool: Tool) -> None:
    """Pregunta los datos y ejecuta. Los errores vuelven al menu sin cerrarlo."""
    console.print(Rule(f"[bold {tool.category.color}]{tool.title}[/]", style=tool.category.color))
    console.print(f"[dim]{BACK} = volver    Enter = aceptar el valor entre paréntesis[/]")
    try:
        values = _collect(tool)
        if tool.preview and confirm("¿Ver antes una muestra PNG de la primera página?"):
            _preview(tool, values)
            if not confirm("¿Aplicar al documento completo?"):
                return
        started = time.perf_counter()
        result = execute(tool, values)
        show_result(result, time.perf_counter() - started)
        ask("Enter para continuar")
    except Back:
        return
    except KeyboardInterrupt:
        warn("Operación cancelada")
    except EOFError:
        raise
    except PdfToolError as exc:
        fail(str(exc))
    except Exception as exc:
        fail(f"{type(exc).__name__}: {exc}")


def _collect(tool: Tool) -> dict[str, Any]:
    config = settings.load()
    main = [param for param in tool.params if param.required or param.ask or param.positional]
    extra = [param for param in tool.params if param not in main and param.name != "preview"]
    values = {param.name: ask_param(param, config.workdir_path) for param in main}
    if extra and confirm(f"¿Ajustar opciones avanzadas ({len(extra)})?", default=False):
        values.update({param.name: ask_param(param, config.workdir_path) for param in extra})
    if tool.output:
        suggested = prepare(tool, values)["output"]
        answer = ask("Guardar en", str(suggested) if suggested else "junto a cada original")
        values["output"] = clean_path(answer) if answer != "junto a cada original" else None
    return values


def _preview(tool: Tool, values: dict[str, Any]) -> None:
    ready = prepare(tool, values)
    target = default_output(ready["input"], "_muestra", ".png", settings.load().output_path)
    tool.preview(target, ready)
    console.print(f"[green]Muestra creada:[/] [cyan]{escape(str(target))}[/]")


def _configure() -> None:
    current = settings.load()
    console.print("[dim]Enter conserva el valor actual; - lo borra; < vuelve[/]")
    for key, text in settings.KEYS.items():
        while True:
            answer = ask(text, getattr(current, key) or None)
            try:
                if answer and answer != getattr(current, key):
                    settings.update(key, "" if answer == "-" else answer)
                break
            except PdfToolError as exc:
                fail(str(exc))
    from .cli import config_result

    show_result(config_result())
