import json
from pathlib import Path

import pytest
from conftest import texts

from amaru_pdftool import settings
from amaru_pdftool.cli import SYSTEM, build_parser, main
from amaru_pdftool.registry import CATEGORIES, TOOLS, find, in_category, load_tools, search

load_tools()


def test_catalog_has_three_consistent_levels():
    assert sum(len(in_category(category)) for category in CATEGORIES) == len(TOOLS)
    names = [*TOOLS, *(alias for tool in TOOLS.values() for alias in tool.aliases), *SYSTEM]
    assert len(names) == len(set(names))
    assert not set(names) & {category.slug for category in CATEGORIES}


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_help_for_every_tool(name, capsys):
    with pytest.raises(SystemExit) as stop:
        build_parser(TOOLS[name]).parse_args(["--help"])
    assert stop.value.code == 0
    assert "Ejemplo" in capsys.readouterr().out


OLD_COMMANDS = """
stamp d.pdf --signature f.png -o x.pdf --reverse --preview m.png --signature-scale 1.5 --signature-pages 1 --number-corner r1c5
number d.pdf -o x.pdf --corner tr --reverse --color rojo --number-scale 2 --x 10 --y 10
sign d.pdf --signature f.png -o x.pdf --corner br --width 80 --height 30 --scale 2 --pages 1
merge a.pdf b.pdf -o x.pdf
merge --folder c --no-recursive -o x.pdf
collect-pdfs c --output-dir k --start 3
folder-stamp c --signature f.png -o x.pdf --collect-dir k --collect-start 2 --no-recursive
split d.pdf -o p -n 10
extract d.pdf:1,3-5 -o x.pdf
insert --host a.pdf --guest b.pdf --after 5 -o x.pdf
rotate d.pdf -o x.pdf --degrees 90 --pages 1,3-5
delete-pages d.pdf --pages 2,5-7 -o x.pdf
compress d.pdf -o x.pdf
watermark d.pdf --text T -o x.pdf --font-size 40 --opacity 0.2 --rotate 90
pdf-to-images d.pdf -o p --pages 1-3 --dpi 200 --format jpeg
extract-images d.pdf --output-dir p
images-to-pdf a.png b.jpg -o x.pdf
totxt d.pdf -o x.txt --ocr --lang spa
files-to-txt c --extensions .docx,.pdf --recursive
word-to-txt c --ocr
convert-ai d.pdf --backend docling --ocr on --lang spa --formats md,json --output-dir s --use-llm
to-md d.pdf
unlock d.pdf -o x.pdf --password c --rebuild
protect d.pdf -o x.pdf --password c --owner-password o
metadata d.pdf -o x.pdf --title T --author A --subject S --keywords K
preview d.pdf --signature f.png -o m.png --page 2
info d.pdf
""".strip().splitlines()


@pytest.mark.parametrize("line", OLD_COMMANDS)
def test_commands_from_version_2_still_parse(line):
    name, *arguments = line.split()
    build_parser(find(name)).parse_args(arguments)


def test_hierarchical_route_and_automatic_output(make_pdf, run, work):
    make_pdf()
    run("organizar", "ordenar", "reverse", "doc.pdf")
    run("organizar", "reverse", "doc.pdf")
    assert (work / "doc_invertido.pdf").exists() and (work / "doc_invertido_2.pdf").exists()
    run("editar", "reverse", "doc.pdf", code=1)
    run("organizar", "unir")


def test_settings_folders(make_pdf, run, work, tmp_path):
    make_pdf("entradas/a.pdf")
    run("config", "set", "workdir", work / "entradas")
    run("config", "set", "output_dir", tmp_path / "salidas")
    run("reverse", "a.pdf")
    assert (tmp_path / "salidas/a_invertido.pdf").exists()
    run("config", "unset", "output_dir")
    assert settings.load().output_dir == ""
    run("config", "set", "workdir", "no-existe", code=1)


def test_batch(make_pdf, run, work):
    make_pdf("c/a.pdf"), make_pdf("c/sub/b.pdf")
    (work / "c/malo.pdf").write_text("no es pdf")
    run("batch", "delete-pages", "c", "-o", "s", "--pages", 1, code=1)
    assert len(texts(work / "s/a.pdf")) == 2 and len(texts(work / "s/sub/b.pdf")) == 2
    run("batch", "merge", "c", code=1)


def test_json_output_is_clean(make_pdf, capsys):
    path = make_pdf()
    assert main(["--json", "reverse", str(path)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] and Path(data["outputs"][0]).exists()
    assert main(["--json", "reverse", "nada.pdf"]) == 1
    assert "nada.pdf" in json.loads(capsys.readouterr().out)["error"]


def test_search_ignores_accents_and_follows_catalog():
    names = [tool.name for tool in search("pagina")]
    assert "rotate" in names
    assert names == [tool.name for category in CATEGORIES for tool in in_category(category) if tool.name in names]


def test_friendly_errors(run, capsys):
    run("mergee", code=1)
    assert "merge" in capsys.readouterr().err
    run("reverse", "nada.pdf", code=1)
    run("doctor")
    run("list", "firma")


def answer_with(monkeypatch, *answers):
    queue = iter(answers)

    def fake(*args, default="", **kwargs):
        try:
            return next(queue) or default
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("amaru_pdftool.ui.prompts.Prompt.ask", fake)


def test_menu_runs_a_tool(make_pdf, monkeypatch, work):
    make_pdf()
    # Organizar > reverse (novena) > primer PDF de la lista > salida sugerida
    position = [tool.name for tool in in_category(CATEGORIES[1])].index("reverse") + 1
    answer_with(monkeypatch, "2", str(position), "1", "", "", "<", "0")
    assert main([]) == 0
    assert texts(work / "doc_invertido.pdf")[0] == "doc hoja 3"


def test_menu_stamp_with_preview(make_pdf, signature, monkeypatch, work):
    make_pdf()
    answers = ["stamp", "1", "1", "", "", "", "", "", "", "", "n", "", "s", "s", ""]
    answer_with(monkeypatch, *answers, "0")
    assert main(["menu"]) == 0
    assert "000003" in texts(work / "doc_numerado_firmado.pdf")[0]
    assert (work / "doc_muestra.png").exists()


def test_menu_survives_errors_and_back(work, monkeypatch):
    answer_with(monkeypatch, "99", "zzz", "reverse", "nada.pdf", "<", "g", "d", "0")
    assert main([]) == 0
