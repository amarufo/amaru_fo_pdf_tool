"""Arte ASCII y guías visuales."""

from __future__ import annotations

from ..core.layout import parse_corner

MASCOT = r"""
    ██████████████
   ██▓▓▓▓▓▓▓▓▓ M ▓███
 ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
 ██████░░░░██░░█████
█░░░████░░██░░░░░░░██
█░░░████░░░░██░░░░░██
 ████░░░░░░█████████
 ██░░░░░░░░░░░░░██
   ██░░░░░░░░░██
   ██▓▓████▓▓▓█
██▓▓▓▓▓▓████▓▓█
▓▓▓▓▓▓███░░███░
 ██░░░░░░███████
     ██████████
    ██▓▓▓▓▓▓▓▓▓██
    █████████████
""".strip("\n")


def position_grid(marks: dict[str, str]) -> str:
    """Grilla 5x5 con etiquetas, por ejemplo {'r1c5': 'FOLIO', 'r5c5': 'FIRMA'}."""
    cells = {}
    for corner, label in marks.items():
        cells[parse_corner(corner)] = label
    line = "+" + "+".join(["---------"] * 5) + "+"
    rows = [line]
    for row in range(1, 6):
        content = []
        for column in range(1, 6):
            label = cells.get((row, column))
            content.append(f"[bold green]{label:^9}[/]" if label else f"[dim]{f'r{row}c{column}':^9}[/]")
        rows += ["|" + "|".join(content) + "|", line]
    rows.append("[dim]Atajos: tl tc tr (arriba)  c (centro)  bl bc br (abajo)[/]")
    return "\n".join(rows)
