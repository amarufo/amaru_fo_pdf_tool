"""Resultado común que devuelven todas las herramientas."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TableData:
    title: str
    columns: list[str]
    rows: list[list[str]]


@dataclass
class Result:
    message: str
    outputs: list[Path] = field(default_factory=list)
    tables: list[TableData] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "outputs": [str(Path(path).resolve()) for path in self.outputs],
            "tables": [
                {"title": t.title, "rows": [dict(zip(t.columns, row)) for row in t.rows]}
                for t in self.tables
            ],
            "warnings": self.warnings,
            "failures": [{"file": str(path), "error": error} for path, error in self.failures],
        }
