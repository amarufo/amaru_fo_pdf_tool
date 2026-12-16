"""Vistas del catálogo: cabecera, árbol de herramientas, categorías y guía."""

from __future__ import annotations

from rich import box
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.tree import Tree

from .. import APP_NAME, AUTHOR_PAGE, __version__
from ..core.pages import PAGES_HELP
from ..registry import CATEGORIES, Category, Group, Tool, in_category, in_group, load_tools
from ..settings import Settings
from .art import MASCOT, position_grid
from .console import console


def header(config: Settings, engines: dict[str, bool]) -> None:
    marks = "  ".join(f"[green]●[/] {name}" if on else f"[dim]○ {name}[/]" for name, on in engines.items())
    info = "\n".join([
        "",
        f"[bold cyan]{APP_NAME}[/]  [dim]v{__version__}[/]",
        f"[dim]{len(load_tools())} herramientas para PDF en tu terminal[/]",
        "",
        f"[dim]Entrada[/]  {escape(config.workdir or 'carpeta actual')}",
        f"[dim]Salida [/]  {escape(config.output_dir or 'junto al original')}",
        "",
        marks,
        "",
        f"[blue]{AUTHOR_PAGE}[/]",
    ])  # fmt: skip
    grid = Table.grid(padding=(0, 3))
    if console.width >= 90:
        grid.add_row(f"[cyan]{MASCOT}[/]", info)
    else:
        grid.add_row(info)
    console.print(Panel(grid, border_style="cyan", expand=False))


def categories() -> None:
    table = Table(box=box.ROUNDED, border_style="cyan", show_header=False, pad_edge=True)
    table.add_column(justify="right", style="bold yellow")
    table.add_column()
    table.add_column(style="dim")
    table.add_column(justify="right", style="dim")
    for index, category in enumerate(CATEGORIES, 1):
        table.add_row(
            str(index), f"[bold {category.color}]{category.title}[/]", category.description, str(len(in_category(category)))
        )
    console.print(table)


def tool_table(tools: list[Tool], title: str, color: str) -> None:
    """Herramientas numeradas, separadas por grupo."""
    table = Table(title=title, title_style=f"bold {color}", box=box.ROUNDED, border_style=color)
    table.add_column("#", justify="right", style="bold yellow")
    table.add_column("Grupo", style=color)
    table.add_column("Comando", style="bold")
    table.add_column("Para qué sirve")
    titles = {group.slug: group.title for category in CATEGORIES for group in category.groups}
    previous = None
    for index, item in enumerate(tools, 1):
        if previous and item.group != previous:
            table.add_section()
        table.add_row(str(index), titles[item.group] if item.group != previous else "", item.name, item.title)
        previous = item.group
    console.print(table)


def tree(category: Category | None = None, group: Group | None = None) -> None:
    root = Tree(f"[bold cyan]pdftool[/] [dim]v{__version__}[/]", guide_style="dim")
    for item in [category] if category else CATEGORIES:
        branch = root.add(f"[bold {item.color}]{item.title}[/] [dim]({item.slug})[/]")
        for sub in [group] if group else item.groups:
            leaf = branch.add(f"[{item.color}]{sub.title}[/] [dim]({sub.slug})[/]")
            for entry in in_group(sub.slug):
                leaf.add(f"[bold]{entry.name:<20}[/] {entry.title}")
    console.print(root)


def usage() -> None:
    tree()
    console.print(
        "\n[bold]Uso[/]\n"
        "  pdftool                              menú interactivo\n"
        "  pdftool HERRAMIENTA archivo.pdf      ejecuta una herramienta\n"
        "  pdftool HERRAMIENTA --help           opciones y ejemplo\n"
        "  pdftool CATEGORÍA \\[GRUPO]            muestra solo esa rama\n"
        "  pdftool batch HERRAMIENTA carpeta/   aplica a todos los PDFs de una carpeta\n"
        "\n[bold]Sistema[/]\n"
        "  list [texto]    buscar herramientas      config    carpetas e idioma\n"
        "  doctor          revisar instalación      ocr-lang  descargar idiomas OCR\n"
        "\n[bold]Opciones globales[/] (antes de la herramienta)\n"
        "  -q, --quiet     solo errores             --json    resultado en JSON\n"
        "  --version       versión instalada"
    )


def guide() -> None:
    console.print(Panel(position_grid({}), title="Posiciones en la página", border_style="magenta", expand=False))
    console.print(Panel(
        f"{PAGES_HELP}\n\n"
        "[bold]Rutas[/]: puedes arrastrar el archivo a la terminal o pegar la ruta con comillas.\n"
        "[bold]Salidas[/]: si no indicas nombre, se crea uno nuevo y nunca se sobrescribe otro archivo.",
        title="Cómo escribir páginas y rutas", border_style="cyan", expand=False,
    ))  # fmt: skip
