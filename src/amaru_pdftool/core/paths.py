"""Rutas: limpieza, búsqueda, nombres de salida y protección contra sobrescrituras."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from .errors import PdfToolError

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


def clean_path(raw: str | Path) -> Path:
    """Acepta rutas pegadas o arrastradas: comillas, ~, file:// y espacios escapados."""
    if isinstance(raw, Path):
        return raw.expanduser()
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    if text.startswith("file://"):
        text = url2pathname(unquote(urlparse(text).path))
    path = Path(text).expanduser()
    if os.name != "nt" and "\\" in text and not path.exists():
        unescaped = Path(re.sub(r"\\(.)", r"\1", text)).expanduser()
        if unescaped.exists():
            return unescaped
    return path


def resolve_input(raw: str | Path, workdir: Path | None = None) -> Path:
    """Busca primero en la carpeta actual y luego en la carpeta de trabajo configurada."""
    path = clean_path(raw)
    if not path.exists() and workdir and not path.is_absolute() and (workdir / path).exists():
        return workdir / path
    if not path.exists():
        raise PdfToolError(f"No existe: {path}")
    return path


def natural_key(path: Path) -> list[tuple[int, int, str]]:
    """Orden humano: 'doc2' va antes que 'doc10'."""
    return [
        (0, int(part), "") if part.isdigit() else (1, 0, part)
        for part in re.split(r"([0-9]+)", str(path).lower())
        if part
    ]


def is_inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


def discover(
    folder: Path,
    extensions: Iterable[str] = (".pdf",),
    recursive: bool = True,
    exclude: Iterable[Path | None] = (),
) -> list[Path]:
    """Lista archivos por extensión (sin distinguir mayúsculas), omitiendo salidas previas."""
    if not folder.is_dir():
        raise PdfToolError(f"No es una carpeta: {folder}")
    wanted = {extension.lower() for extension in extensions}
    skipped = [item for item in exclude if item is not None]
    candidates = folder.rglob("*") if recursive else folder.glob("*")
    found = [
        path
        for path in candidates
        if path.is_file()
        and path.suffix.lower() in wanted
        and not path.name.startswith(("~$", "."))
        and not any(is_inside(path, item) for item in skipped)
    ]
    return sorted(found, key=natural_key)


def gather(sources: list[Path], extensions: Iterable[str], recursive: bool = False) -> list[Path]:
    """Combina archivos sueltos y carpetas, sin duplicados."""
    wanted = {extension.lower() for extension in extensions}
    selected: dict[Path, Path] = {}
    for source in sources:
        if source.is_dir():
            candidates = discover(source, wanted, recursive)
        elif source.suffix.lower() in wanted:
            candidates = [source]
        else:
            raise PdfToolError(
                f"Extensión no admitida: {source.name}. Permitidas: {', '.join(sorted(wanted))}"
            )
        for candidate in candidates:
            selected.setdefault(candidate.resolve(), candidate)
    if not selected:
        raise PdfToolError(f"No se encontraron archivos {', '.join(sorted(wanted))}")
    return list(selected.values())


def parse_extensions(raw: str | None, allowed: set[str]) -> set[str]:
    if not raw:
        return set(allowed)
    chosen = {"." + part.lstrip(".") for part in re.split(r"[,;\s]+", raw.lower()) if part}
    invalid = chosen - allowed
    if invalid or not chosen:
        raise PdfToolError(
            f"Extensión no admitida: {', '.join(sorted(invalid)) or raw}. "
            f"Permitidas: {', '.join(sorted(allowed))}"
        )
    return chosen


def unique_path(path: Path) -> Path:
    """Devuelve la ruta, o 'nombre_2', 'nombre_3'... si ya existe."""
    candidate, index = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        index += 1
    return candidate


def default_output(source: Path, suffix: str, ext: str, output_dir: Path | None = None) -> Path:
    """Salida automática junto al origen (o en la carpeta configurada), sin pisar nada."""
    source = source.resolve()
    stem = source.name if source.is_dir() else source.stem
    return unique_path((output_dir or source.parent) / f"{stem}{suffix}{ext}")


def resolve_output(
    given: Path | None, source: Path, suffix: str, ext: str, output_dir: Path | None = None
) -> Path:
    """Una ruta explícita se respeta; si es carpeta, se completa el nombre."""
    if given is None:
        return default_output(source, suffix, ext, output_dir)
    given = clean_path(given)
    if not ext:
        if given.exists() and not given.is_dir():
            raise PdfToolError(f"La salida debe ser una carpeta: {given}")
        return given
    if given.is_dir():
        return default_output(source, suffix, ext, given)
    return given if given.suffix else given.with_name(given.name + ext)


def plan_targets(
    files: list[Path], extensions: list[str], output_dir: Path | None
) -> dict[Path, dict[str, Path]]:
    """Asigna salidas por archivo sin colisiones ('a.pdf' y 'a.docx') ni pisar entradas."""
    taken = {file.resolve() for file in files}
    plan: dict[Path, dict[str, Path]] = {}
    for file in files:
        folder = output_dir or file.parent
        names = [file.stem, f"{file.stem}_{file.suffix.lstrip('.').lower()}"]
        index = 2
        while True:
            name = names.pop(0) if names else f"{file.stem}_{index}"
            targets = {ext: folder / f"{name}{ext}" for ext in extensions}
            if not any(target.resolve() in taken for target in targets.values()):
                break
            index += 0 if names else 1
        taken.update(target.resolve() for target in targets.values())
        plan[file] = targets
    return plan


def safe_name(name: str, fallback: str = "archivo") -> str:
    """Nombre de archivo seguro a partir de datos contenidos en un PDF."""
    base = re.split(r"[\\/]", name)[-1]
    base = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base).strip(" .")
    if base.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}:
        base = f"_{base}"
    return base[:120] or fallback


def human_size(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.2f} GB"
