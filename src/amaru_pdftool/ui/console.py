"""Consola, progreso y presentación de resultados."""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator, Sized
from pathlib import Path
from typing import TypeVar

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from ..core.results import Result, TableData

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

T = TypeVar("T")
console = Console(highlight=False)
errors = Console(stderr=True, highlight=False)
_active = False


def track(items: Iterable[T], description: str) -> Iterator[T]:
    """Barra de progreso; si ya hay una activa (o la salida no es terminal) solo itera."""
    global _active
    if _active or console.quiet or not console.is_terminal:
        yield from items
        return
    total = len(items) if isinstance(items, Sized) else None
    _active = True
    try:
        with Progress(
            SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
            MofNCompleteColumn(), TimeElapsedColumn(), console=console, transient=True,
        ) as progress:  # fmt: skip
            task = progress.add_task(description, total=total)
            for item in items:
                yield item
                progress.advance(task)
    finally:
        _active = False


def warn(message: str) -> None:
    errors.print(f"[bold yellow]![/] {escape(message)}")


def fail(message: str) -> None:
    errors.print(f"[bold red]x[/] {escape(message)}")


def render_table(data: TableData, color: str = "cyan") -> Table:
    table = Table(title=escape(data.title), box=box.ROUNDED, border_style=color, title_style="bold")
    for index, column in enumerate(data.columns):
        table.add_column(column, style="bold" if index == 0 else "", overflow="fold")
    for row in data.rows:
        table.add_row(*(escape(str(cell)) for cell in row))
    return table


def show_result(result: Result, elapsed: float | None = None) -> None:
    for table in result.tables:
        console.print(render_table(table))
    for message in result.warnings:
        warn(message)
    for path, error in result.failures:
        fail(f"{path}: {error}")
    lines = [f"[bold]{escape(result.message)}[/]"]
    shown = result.outputs[:8]
    folders = {Path(path).resolve().parent for path in result.outputs}
    if len(folders) == 1:
        lines.append(f"[dim]Carpeta[/]  [magenta]{escape(str(folders.pop()))}[/]")
        lines += [f"[dim]Archivo[/]  [cyan]{escape(Path(path).name)}[/]" for path in shown]
    else:
        lines += [f"[dim]Archivo[/]  [cyan]{escape(str(Path(path).resolve()))}[/]" for path in shown]
    if len(result.outputs) > len(shown):
        lines.append(f"[dim]... y {len(result.outputs) - len(shown)} más[/]")
    if elapsed is not None:
        lines.append(f"[dim]Tiempo   {elapsed:.1f} s[/]")
    style, title = ("green", "Listo") if result.ok else ("red", "Terminado con errores")
    console.print(Panel("\n".join(lines), title=title, title_align="left", border_style=style, expand=False))
