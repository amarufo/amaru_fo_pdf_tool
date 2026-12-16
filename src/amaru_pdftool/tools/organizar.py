"""Organizar páginas: unir, dividir, ordenar y depurar."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pymupdf

from ..core.documents import copy_pages, new_pdf, open_pdf, save_pdf
from ..core.errors import PdfToolError
from ..core.pages import describe_pages, parse_pages
from ..core.paths import clean_path, discover, resolve_input, safe_name
from ..core.results import Result, TableData
from ..registry import Output, Param, flag, option, pages, pdf, recursive_off, tool
from ..settings import load
from ..ui.console import track


def merge_documents(files: list[Path], output: Path, bookmarks: bool = True) -> Path:
    """Une PDFs y crea un marcador por archivo, conservando los marcadores internos."""
    toc: list[list] = []
    with new_pdf() as merged:
        for file in track(files, "Uniendo PDFs"):
            offset = len(merged)
            with open_pdf(file) as doc:
                inner = doc.get_toc()
                merged.insert_pdf(doc)
            toc.append([1, file.stem, offset + 1])
            toc += [[level + 1, title, page + offset] for level, title, page in inner if page > 0]
        if bookmarks:
            merged.set_toc(_valid_levels(toc))
        return save_pdf(merged, output)


def _valid_levels(toc: list[list]) -> list[list]:
    """Cada nivel solo puede bajar de uno en uno."""
    previous = 0
    for entry in toc:
        entry[0] = max(1, min(entry[0], previous + 1))
        previous = entry[0]
    return toc


@tool(
    "merge", "unir", "Unir varios PDFs o una carpeta completa",
    Param("inputs", "PDFs o carpetas, en orden", "source", many=True),
    option("folder", "--folder", "dir", None, "Unir todos los PDFs de esta carpeta"),
    recursive_off(),
    flag("bookmarks", "--no-bookmarks", "No crear un marcador por archivo", default=True, inverted=True),
    output=Output("_unido"), aliases=("join",),
    example="pdftool merge caratula.pdf anexos/ -o expediente.pdf",
)  # fmt: skip
def merge(inputs: list[Path] | None, folder: Path | None, output: Path, recursive: bool, bookmarks: bool) -> Result:
    selected: list[Path] = []
    for source in [*(inputs or []), *([folder] if folder else [])]:
        if source.is_dir():
            selected += discover(source, recursive=recursive, exclude=[output])
        else:
            selected.append(source)
    if not selected:
        raise PdfToolError("Indica PDFs o una carpeta que contenga PDFs")
    merge_documents(selected, output, bookmarks)
    return Result(f"PDFs unidos: {len(selected)}", [output])


@tool(
    "interleave", "unir", "Intercalar dos PDFs (anversos y reversos escaneados)",
    pdf("first", "PDF con anversos"), pdf("second", "PDF con reversos"),
    flag("reverse_second", "--reverse-second", "El segundo está en orden inverso (escáner sin dúplex)", ask=True),
    output=Output("_intercalado"),
    example="pdftool interleave anversos.pdf reversos.pdf --reverse-second",
)  # fmt: skip
def interleave(first: Path, second: Path, output: Path, reverse_second: bool) -> Result:
    with open_pdf(first) as front, open_pdf(second) as back, new_pdf() as out:
        counts = len(front), len(back)
        order = list(range(len(back)))
        if reverse_second:
            order.reverse()
        for index in range(max(counts)):
            if index < counts[0]:
                copy_pages(out, front, [index])
            if index < counts[1]:
                copy_pages(out, back, [order[index]])
        total = len(out)
        save_pdf(out, output)
    result = Result(f"PDF intercalado: {total} páginas", [output])
    if counts[0] != counts[1]:
        result.warnings.append(f"Cantidad distinta de páginas: {counts[0]} y {counts[1]}")
    return result


@tool(
    "insert", "unir", "Insertar un PDF dentro de otro",
    option("host", "--host", "pdf", None, "PDF principal", required=True),
    option("guest", "--guest", "pdf", None, "PDF que se inserta", required=True),
    option("after", "--after", "int", 0, "Insertar después de esta página (0 = inicio)", ask=True, minimum=0),
    pages("Páginas del PDF insertado"),
    output=Output("_con_inserto"),
    example="pdftool insert --host base.pdf --guest anexo.pdf --after 5",
)  # fmt: skip
def insert(host: Path, guest: Path, after: int, pages: str | None, output: Path) -> Result:
    with open_pdf(host) as doc, open_pdf(guest) as source, new_pdf() as selection:
        if after > len(doc):
            raise PdfToolError(f"--after fuera de rango: {host.name} tiene {len(doc)} páginas")
        copy_pages(selection, source, parse_pages(pages, len(source)))
        count = len(selection)
        doc.insert_pdf(selection, start_at=after)
        save_pdf(doc, output)
    return Result(f"Páginas insertadas: {count}", [output])


@tool(
    "collect-pdfs", "unir", "Copiar los PDFs de una carpeta con prefijo numérico",
    Param("input_dir", "Carpeta de origen", "dir", required=True),
    option("start", "--start", "int", 1, "Número inicial del prefijo", ask=True, minimum=0), recursive_off(),
    output=Output("_pdfs", ext=""),
    example="pdftool collect-pdfs expediente/ -o ordenados/",
)  # fmt: skip
def collect_pdfs(input_dir: Path, output: Path, start: int = 1, recursive: bool = True) -> Result:
    files = discover(input_dir, recursive=recursive, exclude=[output])
    if not files:
        raise PdfToolError(f"No se encontraron PDFs en {input_dir}")
    output.mkdir(parents=True, exist_ok=True)
    width = len(str(start + len(files) - 1))
    copied = []
    for index, file in enumerate(track(files, "Copiando PDFs"), start):
        target = output / f"{index:0{width}d}_{file.name}"
        shutil.copy2(file, target)
        copied.append(target)
    return Result(f"PDFs copiados: {len(copied)}", copied)


def _write_parts(doc: pymupdf.Document, source: Path, parts: list[tuple[str, list[int]]], output: Path) -> list[Path]:
    files = []
    for label, selection in track(parts, "Dividiendo"):
        with new_pdf() as part:
            copy_pages(part, doc, selection)
            files.append(save_pdf(part, output / f"{source.stem}_{label}.pdf"))
    return files


@tool(
    "split", "dividir", "Dividir cada N páginas o por rangos",
    pdf(), option("every", ("-n", "--every"), "int", 1, "Páginas por parte", ask=True, minimum=1),
    option("ranges", "--ranges", "str", None, "Rangos separados por ';', por ejemplo 1-5;6-10;11-"),
    output=Output("_partes", ext=""),
    example='pdftool split libro.pdf --ranges "1-5;6-20;21-"',
)  # fmt: skip
def split(input: Path, output: Path, every: int, ranges: str | None) -> Result:
    with open_pdf(input) as doc:
        total = len(doc)
        if ranges:
            groups = [parse_pages(item, total) for item in ranges.split(";") if item.strip()]
        else:
            groups = [list(range(i, min(i + every, total))) for i in range(0, total, every)]
        parts = [
            (f"parte{index:03d}_p{group[0] + 1}-{group[-1] + 1}", group) for index, group in enumerate(groups, 1)
        ]
        files = _write_parts(doc, input, parts, output)
    return Result(f"Partes creadas: {len(files)}", files)


@tool(
    "split-bookmarks", "dividir", "Dividir por marcadores (capítulos)",
    pdf(), option("level", "--level", "int", 1, "Nivel de marcador que inicia cada parte", ask=True, minimum=1),
    output=Output("_capitulos", ext=""),
    example="pdftool split-bookmarks manual.pdf --level 1",
)  # fmt: skip
def split_bookmarks(input: Path, output: Path, level: int) -> Result:
    with open_pdf(input) as doc:
        marks = [(page - 1, title) for depth, title, page in doc.get_toc() if depth <= level and page > 0]
        starts = dict(reversed(marks))  # si dos marcadores comparten página, queda el primero
        if not starts:
            raise PdfToolError("El PDF no tiene marcadores. Usa 'split' o crea un índice con 'toc-set'.")
        if 0 not in starts:
            starts[0] = "inicio"
        ordered = sorted(starts)
        parts = []
        for index, (first, last) in enumerate(zip(ordered, [*ordered[1:], len(doc)]), 1):
            parts.append((f"{index:02d}_{safe_name(starts[first], 'parte')[:60]}", list(range(first, last))))
        files = _write_parts(doc, input, parts, output)
    return Result(f"Capítulos creados: {len(files)}", files)


@tool(
    "split-size", "dividir", "Dividir en partes con peso máximo (correo, mesa de partes)",
    pdf(), option("max_mb", "--max-mb", "float", 10.0, "Peso máximo por parte en MB", ask=True, minimum=0.01),
    output=Output("_partes", ext=""),
    example="pdftool split-size escaneo.pdf --max-mb 5",
)  # fmt: skip
def split_size(input: Path, output: Path, max_mb: float) -> Result:
    limit = int(max_mb * 1024 * 1024)
    result = Result("")
    with open_pdf(input) as doc:
        total, first = len(doc), 0
        parts: list[tuple[str, list[int]]] = []

        def weight(last: int) -> int:
            with new_pdf() as part:
                copy_pages(part, doc, list(range(first, last + 1)))
                return len(part.tobytes(garbage=3, deflate=True)) + 1024  # margen para metadatos

        while first < total:
            low, high = first, total - 1
            if weight(low) > limit:
                result.warnings.append(f"La página {first + 1} sola supera {max_mb:g} MB; comprímela antes")
                high = low
            while low < high:
                middle = (low + high + 1) // 2
                if weight(middle) <= limit:
                    low = middle
                else:
                    high = middle - 1
            parts.append((f"parte{len(parts) + 1:03d}_p{first + 1}-{low + 1}", list(range(first, low + 1))))
            first = low + 1
        result.outputs = _write_parts(doc, input, parts, output)
    result.message = f"Partes creadas: {len(parts)}"
    return result


def parse_spec(spec: str) -> tuple[Path, str | None]:
    """Separa 'archivo.pdf:1,3-5' sin confundir la unidad de Windows ('C:\\...')."""
    path = clean_path(spec)
    if not path.exists():
        match = re.fullmatch(r"(.+):([\w\s,;*-]*)", spec)
        if match:
            return resolve_input(match[1], load().workdir_path), match[2]
    return resolve_input(path, load().workdir_path), None


@tool(
    "extract", "dividir", "Extraer o reordenar páginas de uno o varios PDFs",
    Param("specs", "archivo.pdf:páginas, por ejemplo doc.pdf:1,3-5", "spec", many=True, required=True),
    output=Output("_extraido"),
    example="pdftool extract informe.pdf:3-5 anexo.pdf:1 -o seleccion.pdf",
)  # fmt: skip
def extract(specs: list[str], output: Path) -> Result:
    rows = []
    with new_pdf() as out:
        for path, selection in map(parse_spec, specs):
            with open_pdf(path) as doc:
                chosen = parse_pages(selection, len(doc))
                copy_pages(out, doc, chosen)
            rows.append([path.name, describe_pages(chosen), str(len(chosen))])
        total = len(out)
        save_pdf(out, output)
    return Result(
        f"Páginas extraídas: {total}", [output], [TableData("Selección", ["Archivo", "Páginas", "Cantidad"], rows)]
    )


@tool(
    "reverse", "ordenar", "Invertir el orden de las páginas", pdf(), output=Output("_invertido"),
    example="pdftool reverse escaneo.pdf",
)  # fmt: skip
def reverse(input: Path, output: Path) -> Result:
    with open_pdf(input) as doc:
        total = len(doc)
        doc.select(list(range(total - 1, -1, -1)))
        save_pdf(doc, output)
    return Result(f"Orden invertido: {total} páginas", [output])


@tool(
    "delete-pages", "ordenar", "Eliminar páginas",
    pdf(), pages("Páginas a eliminar", required=True), output=Output("_sin_paginas"), aliases=("delete",),
    example="pdftool delete-pages documento.pdf --pages 2,5-7",
)  # fmt: skip
def delete_pages(input: Path, pages: str, output: Path) -> Result:
    with open_pdf(input) as doc:
        removed = sorted(set(parse_pages(pages, len(doc))))
        if len(removed) == len(doc):
            raise PdfToolError("No se pueden eliminar todas las páginas")
        doc.delete_pages(removed)
        save_pdf(doc, output)
    return Result(f"Páginas eliminadas: {describe_pages(removed)}", [output])


def is_blank(page: pymupdf.Page, threshold: float) -> bool:
    if page.get_text().strip():
        return False
    samples = page.get_pixmap(dpi=50, colorspace=pymupdf.csGRAY, alpha=False).samples
    white = len(samples.translate(None, bytes(range(235))))
    return white / max(len(samples), 1) >= threshold


@tool(
    "remove-blank", "ordenar", "Detectar y eliminar páginas en blanco",
    pdf(),
    option("threshold", "--threshold", "float", 0.997, "Proporción de blanco para considerarla vacía (0-1)", minimum=0),
    output=Output("_sin_blancos"),
    example="pdftool remove-blank escaneo.pdf --threshold 0.99",
)  # fmt: skip
def remove_blank(input: Path, output: Path, threshold: float) -> Result:
    with open_pdf(input) as doc:
        blank = [i for i in track(range(len(doc)), "Buscando páginas en blanco") if is_blank(doc[i], threshold)]
        if len(blank) == len(doc):
            raise PdfToolError("Todas las páginas parecen en blanco; no se eliminó nada")
        if not blank:
            return Result("No se encontraron páginas en blanco; no se creó ningún archivo")
        doc.delete_pages(blank)
        save_pdf(doc, output)
    return Result(f"Páginas en blanco eliminadas: {describe_pages(blank)}", [output])


@tool(
    "insert-blank", "ordenar", "Insertar páginas en blanco",
    pdf(), pages("Insertar después de estas páginas"),
    option("count", "--count", "int", 1, "Cuantas páginas en blanco en cada lugar", ask=True, minimum=1),
    output=Output("_con_blancos"),
    example="pdftool insert-blank documento.pdf --pages 1,4",
)  # fmt: skip
def insert_blank(input: Path, pages: str | None, count: int, output: Path) -> Result:
    with open_pdf(input) as doc:
        targets = sorted(set(parse_pages(pages, len(doc))), reverse=True)
        for index in targets:
            rect = doc[index].rect
            for _ in range(count):
                # pno=-1 agrega al final; cualquier otro valor inserta antes de esa página
                doc.new_page(index + 1 if index + 1 < len(doc) else -1, width=rect.width, height=rect.height)
        save_pdf(doc, output)
    return Result(f"Páginas en blanco insertadas: {len(targets) * count}", [output])
