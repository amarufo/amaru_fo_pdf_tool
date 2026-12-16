from pathlib import Path

import pymupdf
import pytest
from conftest import ink

from amaru_pdftool.core import layout, paths
from amaru_pdftool.core.errors import PdfToolError
from amaru_pdftool.core.pages import describe_pages, parse_pages


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (None, [0, 1, 2, 3, 4]), ("todas", [0, 1, 2, 3, 4]), ("1,3-4", [0, 2, 3]), ("-2", [0, 1]), ("4-", [3, 4]),
        ("3-1", [2, 1, 0]), ("pares", [1, 3]), ("impares", [0, 2, 4]), ("fin", [4]), ("1 - 2, 5", [0, 1, 4]),
    ],
)  # fmt: skip
def test_parse_pages(spec, expected):
    assert parse_pages(spec, 5) == expected


@pytest.mark.parametrize("spec", ["0", "6", "2-9", "abc", "1-x", ",", "--3"])
def test_parse_pages_rejects(spec):
    with pytest.raises(PdfToolError):
        parse_pages(spec, 5)


def test_describe_pages():
    assert describe_pages([0, 1, 2, 5]) == "1-3, 6"


def test_natural_order_and_uppercase_extension(work):
    for name in ("doc10.pdf", "doc2.pdf", "DOC1.PDF", ".oculto.pdf", "nota.txt"):
        (work / name).touch()
    assert [p.name for p in paths.discover(work)] == ["DOC1.PDF", "doc2.pdf", "doc10.pdf"]


def test_plan_targets_avoids_collisions_and_inputs(work):
    files = [work / "a.pdf", work / "a.docx", work / "nota.md"]
    plan = paths.plan_targets(files, [".md"], None)
    targets = [plan[file][".md"] for file in files]
    assert len(set(targets)) == 3
    assert work / "nota.md" not in targets


def test_default_output_never_overwrites(work):
    source = work / "a.pdf"
    (work / "a_x.pdf").touch()
    assert paths.default_output(source, "_x", ".pdf").name == "a_x_2.pdf"


def test_clean_path_variants(work):
    target = work / "mi archivo.pdf"
    target.touch()
    assert paths.clean_path(f'"{target}"') == target
    assert paths.clean_path(target.as_uri()) == target


@pytest.mark.parametrize("name", ["../../etc/passwd", "..\\..\\x.exe", "CON.txt", "", "..", "a:b?.txt"])
def test_safe_name(name):
    result = paths.safe_name(name)
    assert result and not set(result) & set('/\\:?') and result not in (".", "..")
    assert Path(result).stem.upper() != "CON"


@pytest.mark.parametrize("value", ["morado", "#12", "1,2", "-1,0,0"])
def test_invalid_colors(value):
    with pytest.raises(PdfToolError):
        layout.parse_color(value)


@pytest.mark.parametrize("media", [None, (30, 30, 400, 600)])
@pytest.mark.parametrize("crop", [None, (60, 70, 350, 560)])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_upright_keeps_appearance(make_pdf, rotation, crop, media):
    path = make_pdf(pages=1, size=(400, 600), rotation=rotation, crop=crop, media=media)
    with pymupdf.open(path) as doc:
        before_size, before = doc[0].rect.br, ink(doc[0])
        page = layout.upright(doc[0])
        assert page.rotation == 0
        assert abs(page.rect.br - before_size) < 1
        assert before and all(abs(a - b) <= 1 for a, b in zip(before, ink(page)))


@pytest.mark.parametrize("crop", [None, (60, 70, 350, 560)])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_overlays_land_where_requested(make_pdf, signature, rotation, crop):
    """El error original: en paginas rotadas el folio y la firma quedaban fuera de la vista."""
    path = make_pdf(pages=1, size=(400, 600), rotation=rotation, crop=crop, texts=[" "])
    with pymupdf.open(path) as doc:
        page = layout.prepare(doc[0])
        layout.place_image(page, signature.read_bytes(), 0, "br", 100, 40)
        x0, y0, x1, y1 = ink(page)
        assert abs(x1 - (page.rect.width - 25)) <= 2 and abs(y1 - (page.rect.height - 25)) <= 2
        assert abs(x1 - x0 - 100) <= 2 and abs(y1 - y0 - 40) <= 2
    with pymupdf.open(path) as doc:
        page = layout.prepare(doc[0])
        layout.place_text(page, "000001", "tr", 13, (0, 0, 0))
        x0, y0, x1, y1 = ink(page)
        assert page.rect.width - 80 < x0 < x1 < page.rect.width - 20 and 20 < y0 < y1 < 42


def test_accented_text_stays_centered(make_pdf):
    """pymupdf.get_text_length mide mal las tildes y descentraba el texto."""
    with pymupdf.open(make_pdf(pages=1, texts=[" "])) as doc:
        page = layout.prepare(doc[0])
        layout.place_text(page, "Página número ñandú", "bc", 20, (0, 0, 0))
        x0, _, x1, _ = ink(page)
        assert abs((x0 + x1) / 2 - page.rect.width / 2) < 2
