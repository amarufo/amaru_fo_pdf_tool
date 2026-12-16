#!/usr/bin/env python3
"""Ejecuta la herramienta desde el repositorio, sin instalarla: python pdftool.py --help"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

try:
    from amaru_pdftool.cli import main
except ModuleNotFoundError as exc:
    sys.exit(f"Falta la dependencia '{exc.name}'. Instala la herramienta con ./install.sh o install.ps1")

if __name__ == "__main__":
    sys.exit(main())
