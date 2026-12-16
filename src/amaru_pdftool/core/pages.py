"""Interpretación de selecciones de páginas como '1,3-5,10-'."""

from __future__ import annotations

import re

from .errors import PdfToolError

ALL_WORDS = {"", "all", "todas", "todo", "*"}
FIRST_WORDS = {"", "first", "inicio"}
LAST_WORDS = {"", "end", "last", "fin"}

PAGES_HELP = "Páginas: 1,3,5 | 2-7 | -5 | 10- | 5-1 (inverso) | pares | impares | todas"


def _number(text: str, token: str) -> int:
    if not text.isdigit():
        raise PdfToolError(f"Selección de páginas inválida: '{token}'. {PAGES_HELP}")
    return int(text)


def parse_pages(spec: str | None, total: int) -> list[int]:
    """Convierte la selección en indices base 0, respetando orden y repeticiones."""
    text = re.sub(r"\s*-\s*", "-", (spec or "").strip().lower())
    if text in ALL_WORDS:
        return list(range(total))
    pages: list[int] = []
    for token in filter(None, re.split(r"[,;\s]+", text)):
        if token in ALL_WORDS:
            pages.extend(range(total))
        elif token in ("pares", "even"):
            pages.extend(range(1, total, 2))
        elif token in ("impares", "odd"):
            pages.extend(range(0, total, 2))
        elif token in ("fin", "last", "end"):
            pages.append(total - 1)
        elif "-" in token:
            left, right = token.split("-", 1)
            start = 1 if left in FIRST_WORDS else _number(left, token)
            end = total if right in LAST_WORDS else _number(right, token)
            if not (1 <= start <= total and 1 <= end <= total):
                raise PdfToolError(f"Rango fuera del documento: '{token}' (tiene {total} páginas)")
            step = 1 if start <= end else -1
            pages.extend(range(start - 1, end - 1 + step, step))
        else:
            page = _number(token, token)
            if not 1 <= page <= total:
                raise PdfToolError(f"Página fuera de rango: {page} (tiene {total} páginas)")
            pages.append(page - 1)
    if not pages:
        raise PdfToolError(f"La selección '{spec}' no contiene páginas")
    return pages


def contiguous_runs(pages: list[int]) -> list[tuple[int, int]]:
    """Agrupa indices consecutivos para copiarlos en bloque."""
    runs: list[tuple[int, int]] = []
    for page in pages:
        if runs and page == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], page)
        else:
            runs.append((page, page))
    return runs


def describe_pages(pages: list[int], limit: int = 12) -> str:
    """Texto compacto base 1: [0,1,2,5] -> '1-3, 6'."""
    parts = [str(a + 1) if a == b else f"{a + 1}-{b + 1}" for a, b in contiguous_runs(pages)]
    if len(parts) > limit:
        return ", ".join(parts[:limit]) + f" ... (+{len(parts) - limit})"
    return ", ".join(parts) or "-"
