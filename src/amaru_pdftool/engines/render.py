"""Crea PDFs desde imágenes, texto, Markdown, HTML y documentos de Office."""

from __future__ import annotations

import html
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

from ..core import layout
from ..core.documents import atomic_output, new_pdf, open_pdf, save_pdf
from ..core.errors import PdfToolError
from ..core.paths import IMAGE_EXTENSIONS
from ..ui.console import track

TEXT_EXTENSIONS = {".txt", ".md", ".html", ".htm"}
OFFICE_EXTENSIONS = {
    ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp",
}  # fmt: skip
STYLE = """
body { font-family: sans-serif; font-size: 11pt; line-height: 1.35; }
h1 { font-size: 20pt; } h2 { font-size: 16pt; } h3 { font-size: 13pt; }
pre, code { font-family: monospace; font-size: 9.5pt; }
table { border-collapse: collapse; } td, th { border: 1px solid #999; padding: 3pt; }
"""


def images_to_pdf(images: list[Path], output: Path, paper: str | None = None) -> int:
    with new_pdf() as out:
        for path in track(images, "Convirtiendo imágenes"):
            try:
                with pymupdf.open(path) as image:
                    data = image.convert_to_pdf()
            except Exception as exc:
                raise PdfToolError(f"No es una imagen válida: {path.name}") from exc
            with pymupdf.open("pdf", data) as pages:
                if not paper:
                    out.insert_pdf(pages)
                    continue
                for page in pages:
                    width, height = layout.paper_size(paper, page.rect.width > page.rect.height)
                    area = pymupdf.Rect(0, 0, width, height) + (20, 20, -20, -20)
                    out.new_page(width=width, height=height).show_pdf_page(area, pages, page.number)
        count = len(out)
        save_pdf(out, output)
    return count


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def text_to_pdf(source: Path, output: Path, paper: str = "a4") -> None:
    text = read_text(source)
    extension = source.suffix.lower()
    if extension == ".md":
        from markdown_it import MarkdownIt

        text = MarkdownIt("commonmark").enable("table").render(text)
    elif extension not in (".html", ".htm"):
        lines = (html.escape(line).replace("  ", "&#160; ") or "&#160;" for line in text.expandtabs(4).splitlines())
        text = "".join(f'<p style="margin:0">{line}</p>' for line in lines)
    if not text.strip():
        raise PdfToolError(f"{source.name} está vacío")
    width, height = layout.paper_size(paper)
    page, area = pymupdf.Rect(0, 0, width, height), pymupdf.Rect(57, 57, width - 57, height - 57)
    story = pymupdf.Story(html=text, user_css=STYLE, archive=pymupdf.Archive(str(source.resolve().parent)))
    with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
        draft = Path(folder) / "borrador.pdf"
        writer = pymupdf.DocumentWriter(str(draft))
        more, count = 1, 0
        while more:
            count += 1
            if count > 5000:
                raise PdfToolError("El contenido no cabe en la página")
            device = writer.begin_page(page)
            more, _ = story.place(area)
            story.draw(device)
            writer.end_page()
        writer.close()
        with open_pdf(draft) as doc:
            save_pdf(doc, output)


def find_office() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LibreOffice/program/soffice.exe",
        Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
    ]
    return next((str(path) for path in candidates if path.is_file()), None)


def office_to_pdf(source: Path, output: Path) -> None:
    binary = find_office()
    if not binary:
        raise PdfToolError("Para convertir documentos de Office instala LibreOffice: https://www.libreoffice.org")
    with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
        root = Path(folder)
        # Perfil propio: funciona aunque LibreOffice este abierto.
        command = [
            binary, f"-env:UserInstallation={(root / 'perfil').as_uri()}", "--headless",
            "--convert-to", "pdf", "--outdir", str(root / "salida"), str(source.resolve()),
        ]  # fmt: skip
        try:
            process = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300)
        except subprocess.TimeoutExpired as exc:
            raise PdfToolError(f"LibreOffice tardó demasiado con {source.name}") from exc
        produced = list((root / "salida").glob("*.pdf"))
        if not produced:
            detail = (process.stderr or process.stdout).strip()[-300:]
            raise PdfToolError(f"LibreOffice no pudo convertir {source.name}. {detail}")
        with atomic_output(output) as temporary:
            shutil.copyfile(produced[0], temporary)


def to_pdf(source: Path, output: Path) -> None:
    extension = source.suffix.lower()
    if extension in IMAGE_EXTENSIONS:
        images_to_pdf([source], output)
    elif extension in TEXT_EXTENSIONS:
        text_to_pdf(source, output)
    elif extension in OFFICE_EXTENSIONS:
        office_to_pdf(source, output)
    else:
        raise PdfToolError(f"Formato no admitido: {source.name}")
