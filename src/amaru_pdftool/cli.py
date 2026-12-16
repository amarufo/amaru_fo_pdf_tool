"""Línea de comandos generada a partir del registro de herramientas."""

from __future__ import annotations

import argparse
import difflib
import getpass
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__, settings
from .core import paths
from .core.errors import PdfToolError
from .core.results import Result
from .registry import CATEGORIES, INPUT_KINDS, Param, Tool, find, load_tools, search
from .runner import execute
from .ui import console as ui
from .ui import views

SYSTEM = ("menu", "list", "doctor", "config", "ocr-lang", "batch", "help")
TYPES = {"int": int, "float": float}


def build_parser(tool: Tool) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"pdftool {tool.name}",
        description=f"{tool.title}.",
        epilog=f"Ejemplo:\n  {tool.example}" if tool.example else None,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    for param in tool.params:
        _add(parser, param)
    if tool.output:
        names = ("-o", "--output") if tool.output.ext and not tool.output.beside else ("-o", "--output-dir")
        if tool.output.beside:
            text = "Carpeta de salida (por defecto, junto a cada original)"
        elif tool.output.ext:
            text = f"Archivo de salida (por defecto, <entrada>{tool.output.suffix}{tool.output.ext})"
        else:
            text = f"Carpeta de salida (por defecto, <entrada>{tool.output.suffix})"
        parser.add_argument(*names, dest="output", type=Path, default=None, help=text, metavar="RUTA")
    return parser


def _add(parser: argparse.ArgumentParser, param: Param) -> None:
    text = param.help.replace("%", "%%")
    if param.kind == "flag":
        action = "store_false" if param.inverted else "store_true"
        parser.add_argument(*param.flags, dest=param.name, action=action, help=text)
        return
    if param.default not in (None, ""):
        text += f" [por defecto: {param.default}]"
    options: dict[str, Any] = {"help": text, "type": TYPES.get(param.kind, str)}
    if param.choices:
        options["choices"] = param.choices
        if param.kind == "corner":
            options["metavar"] = "POS"
    if param.positional:
        options["nargs"] = ("+" if param.required else "*") if param.many else None
        options["metavar"] = param.name.upper()
        parser.add_argument(param.name, **options)
        return
    options.setdefault("metavar", None if param.choices else param.kind.upper())
    if param.many and param.kind in INPUT_KINDS:
        options["nargs"] = "+"
    elif param.many:
        options["action"] = "append"
    # La contraseña que falta se pide sin mostrarla, en lugar de fallar.
    options["required"] = param.required and param.kind != "password"
    parser.add_argument(*param.flags, dest=param.name, default=None, **options)


def _fill_passwords(tool: Tool, values: dict[str, Any]) -> None:
    for param in tool.params:
        if param.kind == "password" and param.required and not values.get(param.name):
            values[param.name] = os.environ.get("PDFTOOL_PASSWORD")
            if not values[param.name] and sys.stdin.isatty():
                values[param.name] = getpass.getpass(f"{param.help}: ")
                if values[param.name] != getpass.getpass("Repite la contraseña: "):
                    raise PdfToolError("Las contraseñas no coinciden")


def _run_tool(tool: Tool, arguments: list[str]) -> Result:
    values = vars(build_parser(tool).parse_args(arguments))
    _fill_passwords(tool, values)
    return execute(tool, values)


def _run_batch(arguments: list[str]) -> Result:
    parser = argparse.ArgumentParser(
        prog="pdftool batch",
        description="Aplica una herramienta a todos los PDFs de una carpeta.",
        epilog="Las opciones propias de la herramienta van al final.\n"
        "Ejemplo:\n  pdftool batch compress escaneos/ -o livianos/ --level media",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("tool", metavar="HERRAMIENTA")
    parser.add_argument("folder", metavar="CARPETA")
    parser.add_argument("-o", "--output-dir", type=Path, default=None, metavar="RUTA", help="Carpeta de resultados")
    parser.add_argument("--no-recursive", action="store_true", help="No buscar en subcarpetas")
    args, rest = parser.parse_known_args(arguments)
    tool = find(args.tool)
    if not tool:
        raise PdfToolError(_unknown(args.tool))
    if not tool.batchable:
        names = ", ".join(item.name for item in load_tools().values() if item.batchable)
        raise PdfToolError(f"'{tool.name}' no se puede usar por lotes. Disponibles: {names}")
    config = settings.load()
    folder = paths.resolve_input(args.folder, config.workdir_path)
    suffix = tool.output.suffix or f"_{tool.name}"
    output = paths.resolve_output(args.output_dir, folder, suffix, "", config.output_path)
    if output.resolve() == folder.resolve():
        raise PdfToolError("La carpeta de salida debe ser distinta de la de entrada")
    files = paths.discover(folder, recursive=not args.no_recursive, exclude=[output])
    if not files:
        raise PdfToolError(f"No se encontraron PDFs en {folder}")
    values = vars(build_parser(tool).parse_args([*rest, "--", str(files[0])]))
    _fill_passwords(tool, values)
    name = next(param.name for param in tool.params if param.positional)
    result = Result("")
    done = 0
    for file in ui.track(files, tool.title):
        relative = file.relative_to(folder)
        target = output / (relative.with_suffix(tool.output.ext) if tool.output.ext else relative.with_suffix(""))
        try:
            partial = execute(tool, {**values, name: file, "output": target})
            result.outputs += partial.outputs
            result.warnings += [f"{relative}: {message}" for message in partial.warnings]
            result.failures += partial.failures
            done += 1
        except Exception as exc:
            result.failures.append((file, str(exc)))
    result.warnings = result.warnings[:20]
    result.message = f"{tool.name}: {done} de {len(files)} PDFs procesados"
    return result


def _run_config(arguments: list[str]) -> Result:
    parser = argparse.ArgumentParser(
        prog="pdftool config",
        description="Ver o cambiar las preferencias.",
        epilog="Claves:\n" + "\n".join(f"  {key:<11} {text}" for key, text in settings.KEYS.items())
        + "\n\nEjemplo:\n  pdftool config set output_dir ~/Documentos/PDFs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("action", nargs="?", choices=("show", "set", "unset"), default="show")
    parser.add_argument("key", nargs="?", choices=tuple(settings.KEYS), metavar="CLAVE")
    parser.add_argument("value", nargs="?", metavar="VALOR")
    args = parser.parse_args(arguments)
    if args.action != "show":
        if not args.key or (args.action == "set" and not args.value):
            parser.error("indica la clave y el valor")
        settings.update(args.key, args.value if args.action == "set" else "")
    return config_result()


def config_result() -> Result:
    from .core.results import TableData

    current = settings.load()
    rows = [[key, getattr(current, key) or "-", text] for key, text in settings.KEYS.items()]
    return Result(
        f"Archivo: {settings.config_file()}", tables=[TableData("Configuración", ["Clave", "Valor", "Uso"], rows)]
    )


def _run_languages(arguments: list[str]) -> Result:
    from .engines import ocr

    parser = argparse.ArgumentParser(
        prog="pdftool ocr-lang", description="Descarga modelos de idioma para el OCR (sin permisos de administrador)."
    )
    parser.add_argument("languages", nargs="*", metavar="IDIOMA", help="spa, eng, por, fra, deu, ita, que...")
    names = parser.parse_args(arguments).languages
    if not names:
        return Result(f"Idiomas OCR instalados: {', '.join(ocr.installed_languages()) or 'ninguno'}")
    files = [ocr.download(name) for name in ui.track(names, "Descargando idiomas")]
    return Result(f"Idiomas listos: {', '.join(names)}", files)


def _run_list(arguments: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="pdftool list", description="Lista o busca herramientas.")
    parser.add_argument("text", nargs="*", metavar="TEXTO")
    text = " ".join(parser.parse_args(arguments).text)
    if not text:
        views.tree()
        return
    found = search(text)
    if not found:
        raise PdfToolError(f"Ninguna herramienta coincide con '{text}'")
    views.tool_table(found, f"Resultados: {text}", "cyan")


def _unknown(name: str) -> str:
    options = [*load_tools(), *(a for t in load_tools().values() for a in t.aliases), *SYSTEM, *(c.slug for c in CATEGORIES)]
    close = difflib.get_close_matches(name, options, 3, 0.5)
    hint = f"Quizás: {', '.join(close)}." if close else "Mira todas con: pdftool list"
    return f"No existe la herramienta '{name}'. {hint}"


def _strip_branch(arguments: list[str]) -> list[str] | None:
    """Admite 'pdftool organizar unir merge ...'. Devuelve None si solo se pidió ver la rama."""
    category = next((item for item in CATEGORIES if arguments and item.slug == arguments[0]), None)
    if not category:
        return arguments
    rest = arguments[1:]
    group = next((item for item in category.groups if rest and item.slug == rest[0]), None)
    rest = rest[1:] if group else rest
    if not rest or rest[0] in ("-h", "--help"):
        views.tree(category, group)
        return None
    tool = find(rest[0])
    if not tool or tool.category is not category or (group and tool.group != group.slug):
        raise PdfToolError(f"'{rest[0]}' no está en {category.slug}{f' {group.slug}' if group else ''}. {_unknown(rest[0])}")
    return rest


def _dispatch(arguments: list[str]) -> Result | None:
    remaining = _strip_branch(arguments)
    if remaining is None:
        return None
    name, rest = remaining[0], remaining[1:]
    if name == "help":
        if not rest:
            views.usage()
            return None
        name, rest = rest[0], ["--help"]
    if name == "list":
        _run_list(rest)
        return None
    if name == "doctor":
        from . import doctor

        return doctor.run()
    handlers = {"batch": _run_batch, "config": _run_config, "ocr-lang": _run_languages}
    if name in handlers:
        return handlers[name](rest)
    tool = find(name)
    if not tool:
        raise PdfToolError(_unknown(name))
    return _run_tool(tool, rest)


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    as_json = quiet = False
    while arguments and arguments[0].startswith("-"):
        option = arguments.pop(0)
        if option in ("-h", "--help"):
            views.usage()
            return 0
        if option in ("-V", "--version"):
            print(f"pdftool {__version__}")
            return 0
        if option == "--json":
            as_json = True
        elif option in ("-q", "--quiet"):
            quiet = True
        else:
            ui.fail(f"Opción desconocida: {option}. Mira pdftool --help")
            return 2
    if not arguments or arguments[0] == "menu":
        from .menu import run

        return run()
    previous = ui.console.quiet
    ui.console.quiet = quiet or as_json
    started = time.perf_counter()
    try:
        result = _dispatch(arguments)
    except KeyboardInterrupt:
        ui.warn("Cancelado")
        return 130
    except Exception as exc:
        # Los errores previstos traen su mensaje; en los demás ayuda conocer el tipo.
        message = str(exc) if isinstance(exc, PdfToolError) else f"{type(exc).__name__}: {exc}"
        if as_json:
            print(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
        else:
            ui.fail(message)
        return 1
    finally:
        ui.console.quiet = previous
    if result is None:
        return 0
    if as_json:
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    elif quiet:
        for path, error in result.failures:
            ui.fail(f"{path}: {error}")
    else:
        ui.show_result(result, time.perf_counter() - started)
    return 0 if result.ok else 1
