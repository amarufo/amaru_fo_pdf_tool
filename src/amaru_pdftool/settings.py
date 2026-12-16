"""Preferencias persistentes: carpeta de trabajo, carpeta de salida e idioma OCR."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .core.errors import PdfToolError

KEYS = {
    "workdir": "Carpeta donde se buscan los archivos de entrada",
    "output_dir": "Carpeta donde se guardan los resultados (vacío = junto al original)",
    "lang": "Idioma OCR por defecto (spa, eng, spa+eng)",
}
ENVIRONMENT = {"workdir": "PDFTOOL_WORKDIR", "output_dir": "PDFTOOL_OUTPUT_DIR", "lang": "PDFTOOL_LANG"}


@dataclass
class Settings:
    workdir: str = ""
    output_dir: str = ""
    lang: str = "spa"

    @property
    def workdir_path(self) -> Path | None:
        return Path(self.workdir).expanduser() if self.workdir else None

    @property
    def output_path(self) -> Path | None:
        return Path(self.output_dir).expanduser() if self.output_dir else None


def config_file() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "amaru-pdftool" / "config.json"


def data_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "amaru-pdftool"


def _stored() -> dict[str, str]:
    try:
        data = json.loads(config_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: str(data[key]) for key in KEYS if data.get(key)} if isinstance(data, dict) else {}


def load() -> Settings:
    """Prioridad: variable de entorno, archivo de configuración, valor por defecto."""
    values = _stored()
    values.update({key: os.environ[name] for key, name in ENVIRONMENT.items() if os.environ.get(name)})
    return Settings(**values)


def update(key: str, value: str) -> Settings:
    if key not in KEYS:
        raise PdfToolError(f"Clave desconocida: {key}. Disponibles: {', '.join(KEYS)}")
    if value and key in ("workdir", "output_dir"):
        folder = Path(value).expanduser().resolve()
        if key == "workdir" and not folder.is_dir():
            raise PdfToolError(f"No existe la carpeta: {folder}")
        value = str(folder)
    current = Settings(**_stored())
    setattr(current, key, value or getattr(Settings, key))
    target = config_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(asdict(current), ensure_ascii=False, indent=2), encoding="utf-8")
    return load()
