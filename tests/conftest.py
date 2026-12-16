from __future__ import annotations

import pymupdf
import pytest

from amaru_pdftool import settings
from amaru_pdftool.cli import main


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Cada prueba usa su propia carpeta y configuracion."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("APPDATA", str(tmp_path / ".config"))
    for name in (*settings.ENVIRONMENT.values(), "PDFTOOL_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    work = tmp_path / "trabajo"
    work.mkdir()
    monkeypatch.chdir(work)
    return work


@pytest.fixture
def work(isolated):
    return isolated


@pytest.fixture
def make_pdf(work):
    def build(
        name="doc.pdf", pages=3, *, size=(595, 842), rotation=0, crop=None, media=None,
        texts=None, metadata=None, toc=None,
    ):  # fmt: skip
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open() as doc:
            for index in range(pages):
                page = doc.new_page(width=size[0], height=size[1])
                page.insert_text((150, 300), texts[index] if texts else f"{path.stem} hoja {index + 1}", fontsize=14)
                if media:
                    page.set_mediabox(pymupdf.Rect(media))
                if crop:
                    page.set_cropbox(pymupdf.Rect(crop))
                if rotation:
                    page.set_rotation(rotation)
            if metadata:
                doc.set_metadata(metadata)
            if toc:
                doc.set_toc(toc)
            doc.save(path)
        return path

    return build


@pytest.fixture
def signature(work):
    image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 100, 40))
    image.clear_with(0)
    path = work / "firma.png"
    image.save(path)
    return path


@pytest.fixture
def run():
    def execute(*arguments, code=0):
        assert main(["--quiet", *map(str, arguments)]) == code

    return execute


def texts(path) -> list[str]:
    with pymupdf.open(path) as doc:
        return [page.get_text().strip() for page in doc]


def ink(page, threshold=100):
    """Caja (x0, y0, x1, y1) de los pixeles oscuros tal como se ve la pagina, a 72 dpi."""
    pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY, alpha=False)
    points = [divmod(i, pix.stride) for i, value in enumerate(pix.samples) if value < threshold]
    if not points:
        return None
    rows, columns = [p[0] for p in points], [p[1] for p in points]
    return min(columns), min(rows), max(columns), max(rows)
