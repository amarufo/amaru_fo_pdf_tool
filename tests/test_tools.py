import csv
import json
import zipfile

import pymupdf
import pytest
from conftest import ink, texts

from amaru_pdftool.registry import TOOLS, load_tools

load_tools()


# --- Foliar y firmar ---


def test_number_reverse_and_prefix(make_pdf, run, work):
    run("number", make_pdf(), "-o", "n.pdf", "--reverse", "--digits", 4, "--prefix", "F-")
    assert ["F-0003", "F-0002", "F-0001"] == [t.split("\n")[-1] for t in texts(work / "n.pdf")]


def test_number_on_rotated_page_is_visible(make_pdf, run, work):
    run("number", make_pdf(rotation=90), "-o", "n.pdf")
    with pymupdf.open(work / "n.pdf") as doc:
        assert doc[0].rect.width > doc[0].rect.height
        word = next(w for w in doc[0].get_text("words") if w[4] == "000001")
        assert doc[0].rect.contains(word[:4])


def test_in_place_output(make_pdf, run):
    path = make_pdf()
    run("number", path, "-o", path)
    assert "000001" in texts(path)[0]
    assert not list(path.parent.glob(".pdftool_*"))


def test_sign_selected_pages(make_pdf, signature, run, work):
    run("sign", make_pdf(), "--signature", signature, "--pages", "fin", "-o", "f.pdf")
    with pymupdf.open(work / "f.pdf") as doc:
        assert [bool(page.get_images()) for page in doc] == [False, False, True]


def test_sign_rejects_invalid_image(make_pdf, run, work):
    (work / "mala.png").write_text("no")
    run("sign", make_pdf(), "--signature", "mala.png", code=1)


def test_sign_folder_twice_does_not_sign_outputs(make_pdf, signature, run, work):
    make_pdf("c/a.pdf"), make_pdf("c/sub/b.pdf")
    for _ in range(2):
        run("sign-folder", "c", "--signature", signature, "-o", "c/firmados")
    found = sorted(p.relative_to(work / "c").as_posix() for p in (work / "c/firmados").rglob("*.pdf"))
    assert found == ["firmados/a.pdf", "firmados/sub/b.pdf"]


def test_stamp_with_preview(make_pdf, signature, run, work):
    run("stamp", make_pdf(), "--signature", signature, "-o", "s.pdf", "--preview", "m.png", "--reverse")
    assert "000003" in texts(work / "s.pdf")[0]
    assert (work / "m.png").stat().st_size > 0


def test_folder_stamp(make_pdf, signature, run, work):
    make_pdf("c/a.pdf", 2), make_pdf("c/b.pdf", 1)
    run("folder-stamp", "c", "--signature", signature, "--collect-dir", "copias", "-o", "e.pdf")
    assert [t.split("\n")[-1] for t in texts(work / "e.pdf")] == ["000001", "000002", "000003"]
    assert sorted(p.name for p in (work / "copias").iterdir()) == ["1_a.pdf", "2_b.pdf"]


def test_preview_without_signature(make_pdf, run, work):
    run("preview", make_pdf(), "-o", "m.png", "--page", 2)
    assert (work / "m.png").exists()


# --- Organizar ---


def test_merge_creates_bookmarks(make_pdf, run, work):
    a, b = make_pdf("a.pdf", 2, toc=[[1, "Uno", 2]]), make_pdf("b.pdf", 1)
    run("merge", a, b, "-o", "m.pdf")
    with pymupdf.open(work / "m.pdf") as doc:
        assert len(doc) == 3
        assert doc.get_toc() == [[1, "a", 1], [2, "Uno", 2], [1, "b", 3]]


def test_merge_folder_excludes_own_output(make_pdf, run, work):
    make_pdf("c/a.pdf", 1), make_pdf("c/b.pdf", 1)
    for _ in range(2):
        run("merge", "--folder", "c", "-o", "c/todo.pdf")
    assert len(texts(work / "c/todo.pdf")) == 2


def test_interleave_reversed(make_pdf, run, work):
    run("interleave", make_pdf("a.pdf", 2), make_pdf("b.pdf", 2), "--reverse-second", "-o", "i.pdf")
    assert texts(work / "i.pdf") == ["a hoja 1", "b hoja 2", "a hoja 2", "b hoja 1"]


def test_insert(make_pdf, run, work):
    run("insert", "--host", make_pdf("a.pdf", 2), "--guest", make_pdf("b.pdf", 3), "--after", 1, "--pages", "3", "-o", "i.pdf")
    assert texts(work / "i.pdf") == ["a hoja 1", "b hoja 3", "a hoja 2"]


def test_split_every_and_ranges(make_pdf, run, work):
    path = make_pdf(pages=5)
    run("split", path, "-n", 2, "-o", "p")
    assert [len(texts(p)) for p in sorted((work / "p").iterdir())] == [2, 2, 1]
    run("split", path, "--ranges", "1;4-", "-o", "r")
    assert [len(texts(p)) for p in sorted((work / "r").iterdir())] == [1, 2]


def test_split_bookmarks(make_pdf, run, work):
    run("split-bookmarks", make_pdf(pages=4, toc=[[1, "Cap/1", 2], [1, "Cap 2", 4]]), "-o", "c")
    assert [len(texts(p)) for p in sorted((work / "c").iterdir())] == [1, 2, 1]


def test_split_size_respects_limit(work, run):
    import os

    with pymupdf.open() as doc:
        for _ in range(6):
            page = doc.new_page(width=200, height=200)
            page.insert_image(page.rect, pixmap=pymupdf.Pixmap(pymupdf.csRGB, 200, 200, os.urandom(120000), False))
        doc.save(work / "g.pdf")
    run("split-size", "g.pdf", "--max-mb", 0.3, "-o", "p")
    parts = sorted((work / "p").iterdir())
    assert [len(texts(p)) for p in parts] == [2, 2, 2]
    assert all(p.stat().st_size <= 0.3 * 1024 * 1024 for p in parts)


def test_extract_reorders(make_pdf, run, work):
    run("extract", f"{make_pdf()}:3,1", make_pdf("b.pdf", 1), "-o", "e.pdf")
    assert texts(work / "e.pdf") == ["doc hoja 3", "doc hoja 1", "b hoja 1"]


def test_reverse_delete_and_blank(make_pdf, run, work):
    path = make_pdf()
    run("reverse", path, "-o", "r.pdf")
    assert texts(work / "r.pdf")[0] == "doc hoja 3"
    run("delete-pages", path, "--pages", "1-2", "-o", "d.pdf")
    assert texts(work / "d.pdf") == ["doc hoja 3"]
    run("delete-pages", path, "--pages", "todas", code=1)
    run("insert-blank", path, "--pages", "1,3", "-o", "b.pdf")
    assert texts(work / "b.pdf") == ["doc hoja 1", "", "doc hoja 2", "doc hoja 3", ""]
    run("remove-blank", "b.pdf", "-o", "l.pdf")
    assert texts(work / "l.pdf") == ["doc hoja 1", "doc hoja 2", "doc hoja 3"]


def test_collect(make_pdf, run, work):
    for index in range(10):
        make_pdf(f"c/{index + 1}.pdf", 1)
    run("collect-pdfs", "c", "-o", "k")
    assert sorted(p.name for p in (work / "k").iterdir())[1:3] == ["02_2.pdf", "03_3.pdf"]


# --- Editar ---


def test_rotate(make_pdf, run, work):
    run("rotate", make_pdf(), "--degrees", -90, "--pages", 2, "-o", "r.pdf")
    with pymupdf.open(work / "r.pdf") as doc:
        assert [page.rotation for page in doc] == [0, 270, 0]


@pytest.mark.parametrize("rotation", [0, 90])
def test_crop_auto(make_pdf, run, work, rotation):
    run("crop", make_pdf(pages=1, rotation=rotation), "--auto", "--margins", 5, "-o", "c.pdf")
    with pymupdf.open(work / "c.pdf") as doc:
        assert "doc hoja 1" in doc[0].get_text()
        x0, y0, x1, y1 = ink(doc[0])
        assert 10 <= x0 <= 20 and 10 <= y0 <= 22
        assert doc[0].rect.width - x1 <= 20 and doc[0].rect.height - y1 <= 22


def test_crop_margins_on_cropped_page(make_pdf, run, work):
    run("crop", make_pdf(pages=1, crop=(60, 70, 560, 800)), "--margins", "10,0,0,0", "-o", "c.pdf")
    with pymupdf.open(work / "c.pdf") as doc:
        assert abs(doc[0].rect.width - (500 - 28.35)) < 1 and abs(doc[0].rect.height - 730) < 1


@pytest.mark.parametrize("rotation", [0, 90, 180])
def test_resize_keeps_content_and_orientation(make_pdf, run, work, rotation):
    run("resize", make_pdf(size=(842, 1191), rotation=rotation), "--paper", "a4", "-o", "r.pdf")
    with pymupdf.open(work / "r.pdf") as doc:
        expected = (842, 595) if rotation == 90 else (595, 842)
        assert doc[0].rect.br == expected
        assert ink(doc[0])


def test_nup_and_booklet(make_pdf, run, work):
    path = make_pdf(pages=5, rotation=90)
    run("nup", path, "-n", 4, "-o", "n.pdf")
    sheets = texts(work / "n.pdf")
    assert len(sheets) == 2 and "doc hoja 4" in sheets[0] and "doc hoja 5" in sheets[1]
    run("booklet", make_pdf("b.pdf", 8), "-o", "b2.pdf")
    sides = [[line.split()[-1] for line in side.splitlines()] for side in texts(work / "b2.pdf")]
    assert [sorted(side) for side in sides] == [["1", "8"], ["2", "7"], ["3", "6"], ["4", "5"]]


@pytest.mark.parametrize("rotate", [0, 45, 90])
@pytest.mark.parametrize("rotation", [0, 90])
def test_long_watermark_is_always_drawn(make_pdf, run, work, rotate, rotation):
    """El error original: si el texto no cabia no se dibujaba nada y se informaba exito."""
    path = make_pdf(pages=1, rotation=rotation, texts=[" "])
    text = "DOCUMENTO CONFIDENCIAL DE USO INTERNO EXCLUSIVO NO DISTRIBUIR"
    run("watermark", path, "--text", text, "--font-size", 90, "--rotate", rotate, "--opacity", 1, "-o", "w.pdf")
    with pymupdf.open(work / "w.pdf") as doc:
        x0, y0, x1, y1 = ink(doc[0], 160)
        rect = doc[0].rect
        assert x0 > 3 and y0 > 3 and x1 < rect.width - 3 and y1 < rect.height - 3
        assert abs((x0 + x1) / 2 - rect.width / 2) < 12 and abs((y0 + y1) / 2 - rect.height / 2) < 12


def test_stamp_image_header_and_highlight(make_pdf, signature, run, work):
    path = make_pdf()
    run("stamp-image", path, "--image", signature, "-o", "l.pdf")
    with pymupdf.open(work / "l.pdf") as doc:
        assert len({page.get_images()[0][0] for page in doc}) == 1  # la imagen se guarda una sola vez
    run("header-footer", path, "--text", "{archivo} {n}/{total} {otro}", "-o", "h.pdf")
    assert "doc 2/3 {otro}" in texts(work / "h.pdf")[1]
    run("highlight", path, "--text", "HOJA", "-o", "r.pdf")
    with pymupdf.open(work / "r.pdf") as doc:
        assert all(len(list(page.annots())) == 1 for page in doc)
    run("highlight", path, "--text", "inexistente", code=1)


def test_metadata_is_applied_and_preserved(make_pdf, run, work):
    """El error original: toda operacion reemplazaba titulo y autor por la URL del programa."""
    path = make_pdf(metadata={"title": "Expediente", "author": "Ana"})
    run("metadata", path, "--title", "Nuevo", "-o", "m.pdf")
    run("rotate", "m.pdf", "--degrees", 90, "-o", "r.pdf")
    with pymupdf.open(work / "r.pdf") as doc:
        assert (doc.metadata["title"], doc.metadata["author"]) == ("Nuevo", "Ana")


def test_toc_roundtrip(make_pdf, run, work):
    run("toc", make_pdf(toc=[[1, "Uno", 1], [2, "Dos", 2]]), "--export", "i.txt")
    run("toc-set", make_pdf("b.pdf"), "--entries", "i.txt", "-o", "t.pdf")
    with pymupdf.open(work / "t.pdf") as doc:
        assert doc.get_toc() == [[1, "Uno", 1], [2, "Dos", 2]]
    (work / "malo.txt").write_text("2|x|1")
    run("toc-set", "b.pdf", "--entries", "malo.txt", code=1)


# --- Convertir ---


def test_text_outputs(make_pdf, run, work):
    make_pdf("a.pdf")
    with zipfile.ZipFile(work / "a.docx", "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            "<w:p><w:r><w:t>Hola Word</w:t></w:r></w:p></w:body></w:document>",
        )
    run("files-to-txt", "a.pdf", "a.docx")
    assert "a hoja 1" in (work / "a.txt").read_text(encoding="utf-8")
    assert "Hola Word" in (work / "a_docx.txt").read_text(encoding="utf-8")


def test_images_roundtrip(make_pdf, run, work):
    run("pdf-to-images", make_pdf(), "--dpi", 50, "--format", "jpg", "-o", "i")
    run("images-to-pdf", "i", "--paper", "a4", "-o", "j.pdf")
    assert len(texts(work / "j.pdf")) == 3
    run("extract-images", "j.pdf", "-o", "x")
    assert len(list((work / "x").iterdir())) == 3
    run("pdf-to-images", "doc.pdf", "--format", "svg", "--pages", 1, "-o", "s")
    assert "<svg" in next((work / "s").iterdir()).read_text(encoding="utf-8")


def test_tables(work, run):
    run("text-to-pdf", _write(work / "t.md", "| Nombre | Monto |\n|---|---|\n| Ana | 10 |\n| Luis | 20 |\n"))
    run("extract-tables", "t.pdf", "-o", "t")
    (found,) = (work / "t").iterdir()
    assert list(csv.reader(found.open(encoding="utf-8-sig"))) == [["Nombre", "Monto"], ["Ana", "10"], ["Luis", "20"]]


@pytest.mark.parametrize("name", ["a.txt", "a.md", "a.html"])
def test_text_to_pdf_paginates(work, run, name):
    body = "\n\n".join(f"Línea ñandú <{i}>" if name == "a.txt" else f"Línea ñandú {i}" for i in range(200))
    run("text-to-pdf", _write(work / name, f"<p>{body}</p>" * 8 if name == "a.html" else body))
    content = texts(work / "a.pdf")
    assert len(content) > 1 and "Línea ñandú" in content[0]


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_convert_ai(make_pdf, run, work):
    pytest.importorskip("pymupdf4llm")
    path = make_pdf(texts=[f"Texto digital suficientemente largo numero {i}" for i in range(3)])
    run("convert-ai", path, "--backend", "pymupdf4llm", "--output-dir", "ia")
    assert "numero 2" in (work / "ia/doc.md").read_text(encoding="utf-8")
    data = json.loads((work / "ia/doc.json").read_text(encoding="utf-8"))
    assert len(data) == 3 and data[0]["metadata"]["file_path"] == "doc.pdf"


@pytest.mark.parametrize("crop", [None, (40, 40, 560, 800)])
@pytest.mark.parametrize("rotation", [0, 90])
def test_ocr_layer_matches_the_scan(make_pdf, run, work, rotation, crop):
    from amaru_pdftool.engines import ocr

    if not ocr.find_tessdata("spa"):
        pytest.skip("sin modelo OCR; descarga con: pdftool ocr-lang spa")
    phrase = "Resolución de alcaldía número 45"
    with pymupdf.open(make_pdf(pages=1, texts=[phrase])) as doc, pymupdf.open() as scan:
        page = scan.new_page(width=842, height=595) if rotation else scan.new_page()
        # con /Rotate 90 el escaneo se guarda acostado y se ve derecho
        page.insert_image(page.rect, pixmap=doc[0].get_pixmap(dpi=200), rotate=rotation)
        page.set_rotation(rotation)
        if crop and not rotation:
            page.set_cropbox(pymupdf.Rect(crop))
        scan.save(work / "e.pdf")
    run("ocr-pdf", "e.pdf", "-o", "o.pdf")
    run("totxt", "e.pdf", "-o", "o.txt")
    assert phrase in (work / "o.txt").read_text(encoding="utf-8")
    with pymupdf.open(work / "o.pdf") as doc:
        assert phrase in doc[0].get_text()
        (found,) = doc[0].search_for(phrase)
        x0, y0, x1, y1 = ink(doc[0])
        assert abs(found.x0 - x0) < 4 and abs(found.x1 - x1) < 4 and found.y0 < y0 + 4 and found.y1 > y1 - 4


# --- Seguridad ---


def test_protect_and_unlock(make_pdf, run, work):
    run("protect", make_pdf(), "--password", "clave", "--owner-password", "otra", "-o", "p.pdf")
    with pymupdf.open(work / "p.pdf") as doc:
        assert doc.needs_pass and doc.authenticate("clave") and not doc.permissions & pymupdf.PDF_PERM_MODIFY
    run("merge", "p.pdf", "doc.pdf", code=1)
    run("info", "p.pdf")
    run("unlock", "p.pdf", "--password", "mala", code=1)
    run("unlock", "p.pdf", "--password", "clave", "-o", "u.pdf")
    run("unlock", "p.pdf", "--password", "clave", "--rebuild", "-o", "v.pdf")
    for name in ("u.pdf", "v.pdf"):
        with pymupdf.open(work / name) as doc:
            assert not doc.is_encrypted and "doc hoja 1" in doc[0].get_text()


def test_password_from_environment(make_pdf, run, work, monkeypatch):
    monkeypatch.setenv("PDFTOOL_PASSWORD", "clave")
    run("protect", make_pdf(), "-o", "p.pdf")
    with pymupdf.open(work / "p.pdf") as doc:
        assert doc.authenticate("clave")


def test_redact_removes_text_from_file(make_pdf, run, work):
    path = make_pdf(pages=2, texts=["Ana Ruiz DNI 45678912 ana@correo.pe", "monto 123456789012"])
    run("redact", path, "--preset", "dni,email", "--text", "ana ruiz", "-o", "c.pdf")
    content = texts(work / "c.pdf")
    assert "45678912" not in content[0] and "@" not in content[0] and "Ruiz" not in content[0] and "DNI" in content[0]
    assert "123456789012" in content[1]
    run("redact", path, "--text", "inexistente", code=1)


def test_redact_warns_about_unread_pages(work, make_pdf, capsys):
    from amaru_pdftool.cli import main

    make_pdf(pages=2, texts=["DNI 45678912", " "])
    assert main(["redact", "doc.pdf", "--preset", "dni"]) == 0
    assert "NO se revisaron" in " ".join(capsys.readouterr().err.split())


def test_redact_warns_about_scans(work, make_pdf, capsys):
    """El OCR puede leer mal un correo o DNI: no se debe dar por censurado sin avisar."""
    from amaru_pdftool.cli import main

    with pymupdf.open(make_pdf(pages=1, texts=["DNI 45678912"])) as doc:
        doc[0].insert_image(doc[0].rect, pixmap=doc[0].get_pixmap(), overlay=False)
        doc.save(work / "e.pdf")
    assert main(["redact", "e.pdf", "--preset", "dni"]) == 0
    assert "Páginas escaneadas: 1" in " ".join(capsys.readouterr().err.split())


def test_sanitize_and_attachments(make_pdf, run, work):
    path = make_pdf(metadata={"title": "Secreto"})
    (work / "datos.csv").write_text("a,b")
    run("attach", path, "--files", "datos.csv", "-o", "a.pdf")
    run("extract-attachments", "a.pdf", "-o", "x")
    assert (work / "x/datos.csv").read_text() == "a,b"
    run("sanitize", "a.pdf", "-o", "s.pdf")
    with pymupdf.open(work / "s.pdf") as doc:
        assert not doc.metadata["title"] and doc.embfile_count() == 0


def test_attachment_names_cannot_escape_folder(make_pdf, run, work):
    with pymupdf.open(make_pdf()) as doc:
        doc.embfile_add("x", b"mal", filename="../../fuera.txt", ufilename="../../fuera.txt")
        doc.save(work / "m.pdf")
    run("extract-attachments", "m.pdf", "-o", "x")
    assert [p.name for p in (work / "x").iterdir()] == ["fuera.txt"]
    assert not (work.parent / "fuera.txt").exists()


# --- Optimizar ---


def test_compress_levels(work, run):
    import os

    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=200)
        page.insert_image(page.rect, pixmap=pymupdf.Pixmap(pymupdf.csRGB, 800, 800, os.urandom(1920000), False))
        doc.save(work / "g.pdf")
    sizes = []
    for level in ("suave", "media", "fuerte"):
        run("compress", "g.pdf", "--level", level, "-o", f"{level}.pdf")
        sizes.append((work / f"{level}.pdf").stat().st_size)
    assert (work / "g.pdf").stat().st_size >= sizes[0] > sizes[1] > sizes[2]


def test_compress_never_grows(make_pdf, run, work):
    run("compress", make_pdf(), "-o", "a.pdf")
    run("compress", "a.pdf", "-o", "b.pdf")
    run("compress", "b.pdf", "-o", "b.pdf")
    assert (work / "b.pdf").stat().st_size <= (work / "a.pdf").stat().st_size
    assert texts(work / "b.pdf")[0] == "doc hoja 1"


def test_grayscale_and_rasterize(work, run):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.draw_rect((50, 50, 200, 200), fill=(1, 0, 0))
        color = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 10, 10))
        color.clear_with(0)
        color.set_rect(color.irect, (0, 0, 255))
        page.insert_image((250, 250, 400, 400), pixmap=color)
        doc.save(work / "c.pdf")
    run("grayscale", "c.pdf", "-o", "g.pdf")
    run("rasterize", "c.pdf", "--gray", "-o", "r.pdf")
    for name in ("g.pdf", "r.pdf"):
        with pymupdf.open(work / name) as doc:
            pix = doc[0].get_pixmap(dpi=40)
            for point in ((60, 60), (170, 170)):
                red, green, blue = pix.pixel(*(value * 40 // 72 for value in (point[0] + 40, point[1] + 40)))
                assert max(red, green, blue) - min(red, green, blue) <= 6, name


def test_repair(make_pdf, run, work):
    data = make_pdf().read_bytes()
    (work / "roto.pdf").write_bytes(data[: data.rfind(b"xref")])
    run("repair", "roto.pdf", "-o", "ok.pdf")
    assert texts(work / "ok.pdf") == ["doc hoja 1", "doc hoja 2", "doc hoja 3"]


# --- Analizar ---


def test_search_compare_and_lists(make_pdf, run, work):
    a, b = make_pdf("a.pdf", texts=["uno", "dos", "tres"]), make_pdf("b.pdf", texts=["uno", "DOS", "tres"])
    run("search", a, "--text", "DOS")
    run("fonts", a), run("links", a), run("info", a)
    run("compare", a, b, "-o", "d.txt")
    assert "+DOS" in (work / "d.txt").read_text(encoding="utf-8")
    run("compare", a, a, "-o", "igual.txt")
    assert not (work / "igual.txt").exists()


def test_forms(work, run):
    with pymupdf.open() as doc:
        page = doc.new_page()
        for name, kind, top in (("nombre", pymupdf.PDF_WIDGET_TYPE_TEXT, 50), ("acepto", pymupdf.PDF_WIDGET_TYPE_CHECKBOX, 100)):
            widget = pymupdf.Widget()
            widget.field_name, widget.field_type, widget.rect = name, kind, pymupdf.Rect(50, top, 250, top + 20)
            page.add_widget(widget)
        doc.save(work / "f.pdf")
    run("form-fill", "f.pdf", "--set", "nombre=Ana", "--set", "acepto=si", "-o", "r.pdf")
    run("form-list", "r.pdf", "--export", "v.json")
    assert json.loads((work / "v.json").read_text(encoding="utf-8"))["nombre"] == "Ana"
    with pymupdf.open(work / "r.pdf") as doc:
        assert {w.field_name: w.field_value for w in doc[0].widgets()}["acepto"] not in ("Off", False, "")
    run("form-fill", "f.pdf", "--data", "v.json", "--flatten", "-o", "p.pdf")
    with pymupdf.open(work / "p.pdf") as doc:
        assert not doc.is_form_pdf and "Ana" in doc[0].get_text()


def test_every_tool_is_documented():
    for tool in TOOLS.values():
        assert tool.example.startswith(f"pdftool {tool.name}"), tool.name
