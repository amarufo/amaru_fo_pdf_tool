"""Registro declarativo de herramientas en tres niveles: categoría > grupo > herramienta.

Cada herramienta describe sus parámetros una sola vez; la CLI y el menu se generan de ahi.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .core.layout import CORNERS
from .core.pages import PAGES_HELP
from .core.results import Result


@dataclass(frozen=True)
class Group:
    slug: str
    title: str


@dataclass(frozen=True)
class Category:
    slug: str
    title: str
    description: str
    color: str
    groups: tuple[Group, ...]


CATEGORIES: tuple[Category, ...] = (
    Category("foliar", "Foliar y firmar", "Numeración, firmas y expedientes", "cyan", (
        Group("folio", "Numeración"),
        Group("firma", "Firma"),
        Group("expediente", "Folio + firma"),
    )),
    Category("organizar", "Organizar páginas", "Unir, dividir y reordenar", "green", (
        Group("unir", "Unir"),
        Group("dividir", "Dividir"),
        Group("ordenar", "Ordenar y depurar"),
    )),
    Category("editar", "Editar y maquetar", "Página, marcas y estructura", "yellow", (
        Group("pagina", "Página"),
        Group("marcas", "Marcas"),
        Group("estructura", "Estructura"),
    )),
    Category("convertir", "Convertir", "Texto, imágenes, Office, OCR e IA", "magenta", (
        Group("desde-pdf", "Desde PDF"),
        Group("a-pdf", "Hacia PDF"),
        Group("ocr-ia", "OCR e IA"),
    )),
    Category("seguridad", "Seguridad y privacidad", "Claves, censura y limpieza", "red", (
        Group("acceso", "Acceso"),
        Group("privacidad", "Privacidad"),
        Group("adjuntos", "Adjuntos"),
    )),
    Category("optimizar", "Optimizar y reparar", "Peso, color y reparación", "blue", (
        Group("peso", "Peso y color"),
        Group("reparacion", "Reparación"),
    )),
    Category("analizar", "Analizar", "Información, búsqueda y formularios", "bright_cyan", (
        Group("inspeccion", "Inspección"),
        Group("busqueda", "Búsqueda"),
        Group("formularios", "Formularios"),
    )),
)  # fmt: skip

INPUT_KINDS = {"pdf", "file", "image", "dir", "source"}


@dataclass(frozen=True)
class Param:
    """kind: pdf, file, image, dir, source, pages, corner, color, str, int, float, flag, password."""

    name: str
    help: str
    kind: str = "str"
    flags: tuple[str, ...] = ()  # vacío = argumento posicional
    default: Any = None
    menu_default: Any = None
    choices: tuple[str, ...] = ()
    many: bool = False
    required: bool = False
    ask: bool = False  # el menu lo pregunta siempre; el resto va en opciones avanzadas
    inverted: bool = False  # bandera que desactiva, como --no-recursive
    minimum: float | None = None

    @property
    def positional(self) -> bool:
        return not self.flags


@dataclass(frozen=True)
class Output:
    """ext vacío = carpeta. beside = sin valor, cada resultado queda junto a su origen."""

    suffix: str = ""
    ext: str = ".pdf"
    beside: bool = False


@dataclass(frozen=True)
class Tool:
    name: str
    group: str
    title: str
    func: Callable[..., Result]
    params: tuple[Param, ...]
    output: Output | None = None
    aliases: tuple[str, ...] = ()
    example: str = ""
    preview: Callable[..., Any] | None = field(default=None, compare=False)

    @property
    def category(self) -> Category:
        return next(c for c in CATEGORIES if any(g.slug == self.group for g in c.groups))

    @property
    def batchable(self) -> bool:
        """Se puede aplicar a cada PDF de una carpeta."""
        inputs = [p for p in self.params if p.kind in INPUT_KINDS and p.positional]
        return (
            len(inputs) == 1 and inputs[0].kind == "pdf" and not inputs[0].many
            and self.output is not None and not self.output.beside
        )  # fmt: skip


TOOLS: dict[str, Tool] = {}


def tool(
    name: str,
    group: str,
    title: str,
    *params: Param,
    output: Output | None = None,
    aliases: tuple[str, ...] = (),
    example: str = "",
    preview: Callable[..., Any] | None = None,
) -> Callable[[Callable[..., Result]], Callable[..., Result]]:
    if not any(g.slug == group for c in CATEGORIES for g in c.groups):
        raise ValueError(f"Grupo desconocido: {group}")

    def register(func: Callable[..., Result]) -> Callable[..., Result]:
        if name in TOOLS:
            raise ValueError(f"Herramienta duplicada: {name}")
        TOOLS[name] = Tool(name, group, title, func, params, output, aliases, example, preview)
        return func

    return register


def load_tools() -> dict[str, Tool]:
    from . import tools  # noqa: F401  (importar registra las herramientas)

    return TOOLS


def find(name: str) -> Tool | None:
    tools = load_tools()
    return tools.get(name) or next((t for t in tools.values() if name in t.aliases), None)


def in_group(slug: str) -> list[Tool]:
    return [item for item in load_tools().values() if item.group == slug]


def in_category(category: Category) -> list[Tool]:
    return [item for group in category.groups for item in in_group(group.slug)]


def plain(text: str) -> str:
    """Minúsculas y sin tildes, para que 'pagina' encuentre 'página'."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def search(text: str) -> list[Tool]:
    words = plain(text).split()
    return [
        item
        for category in CATEGORIES
        for item in in_category(category)
        if all(
            word in plain(f"{item.name} {item.title} {item.group} {item.category.title} {' '.join(item.aliases)}")
            for word in words
        )
    ]


# --- Parámetros repetidos -------------------------------------------------------------------


def pdf(name: str = "input", help: str = "PDF de entrada") -> Param:
    return Param(name, help, "pdf", required=True)


def pages(help: str = "Páginas a procesar", required: bool = False, ask: bool = True) -> Param:
    return Param("pages", f"{help}. {PAGES_HELP}", "pages", ("--pages",), required=required, ask=ask)


def corner(name: str, flag: str, default: str, help: str) -> Param:
    return Param(name, help, "corner", (flag,), default, choices=tuple(CORNERS), ask=True)


def flag(name: str, flag_name: str, help: str, **extra: Any) -> Param:
    return Param(name, help, "flag", (flag_name,), extra.pop("default", False), **extra)


def option(name: str, flags: str | tuple[str, ...], kind: str, default: Any, help: str, **extra: Any) -> Param:
    return Param(name, help, kind, (flags,) if isinstance(flags, str) else flags, default, **extra)


def recursive_off() -> Param:
    return flag("recursive", "--no-recursive", "No buscar en subcarpetas", default=True, inverted=True)
