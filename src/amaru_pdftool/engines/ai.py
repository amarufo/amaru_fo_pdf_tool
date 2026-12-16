"""Conversión a Markdown/JSON con pymupdf4llm, Docling o Marker."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from ..core.documents import has_text_layer, open_pdf, write_text
from ..core.errors import PdfToolError
from . import ocr, render

BACKENDS = ("auto", "pymupdf4llm", "docling", "marker")
EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".md",
    ".png", ".jpg", ".jpeg", ".tiff", ".tif", ".webp",
}  # fmt: skip
EXTRAS = {"pymupdf4llm": "ai", "docling": "docling", "marker": "marker"}


def available(backend: str) -> bool:
    return importlib.util.find_spec(backend) is not None


def choose(backend: str, source: Path, use_ocr: str) -> str:
    """Motor por archivo. Docling es mejor con escaneos y Office; pymupdf4llm, con PDF digital."""
    if backend != "auto":
        if not available(backend):
            raise PdfToolError(
                f"Falta el motor '{backend}'. Ejecuta de nuevo el instalador con la opción --{EXTRAS[backend]}"
            )
        return backend
    is_digital = source.suffix.lower() == ".pdf" and use_ocr != "on" and has_text_layer(source)
    order = ("pymupdf4llm", "docling", "marker") if is_digital else ("docling", "pymupdf4llm", "marker")
    for name in order:
        if available(name):
            return name
    raise PdfToolError("No hay motores de conversión IA. Ejecuta de nuevo el instalador con la opción --ai")


def convert(
    source: Path, targets: dict[str, Path], backend: str, use_ocr: str, lang: str, use_llm: bool
) -> None:
    """targets: {'.md': ruta, '.json': ruta}."""
    functions = {"pymupdf4llm": _pymupdf4llm, "docling": _docling, "marker": _marker}
    noise = io.StringIO()  # algunos motores escriben avisos en la salida estándar
    with contextlib.redirect_stdout(noise):
        content = functions[backend](source, set(targets), use_ocr, lang, use_llm)
    for extension, path in targets.items():
        write_text(path, content[extension])


def _pymupdf4llm(source: Path, formats: set[str], use_ocr: str, lang: str, use_llm: bool) -> dict[str, str]:
    import pymupdf4llm

    with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
        document = source
        if source.suffix.lower() != ".pdf":
            document = Path(folder) / "documento.pdf"
            render.to_pdf(source, document)
        if use_ocr == "on" or (use_ocr == "auto" and not has_text_layer(document)):
            searchable = Path(folder) / "ocr.pdf"
            ocr.make_searchable(document, searchable, lang, force=use_ocr == "on")
            document = searchable
        chunks: Any = pymupdf4llm.to_markdown(str(document), page_chunks=True)
        for chunk in chunks:
            chunk.get("metadata", {})["file_path"] = source.name
        return {
            ".md": "\n\n".join(chunk["text"].strip() for chunk in chunks) + "\n",
            ".json": json.dumps(chunks, ensure_ascii=False, indent=2, default=str),
        }


def _has_images(source: Path, sample: int = 8) -> bool:
    with open_pdf(source) as doc:
        return any(doc[index].get_images() for index in range(min(sample, len(doc))))


def _docling(source: Path, formats: set[str], use_ocr: str, lang: str, use_llm: bool) -> dict[str, str]:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    is_pdf = source.suffix.lower() == ".pdf"
    scanned = is_pdf and not has_text_layer(source)
    full_page = use_ocr == "on" or (use_ocr == "auto" and scanned)
    enabled = full_page or (use_ocr == "auto" and is_pdf and _has_images(source))
    with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
        document = source
        options = PdfPipelineOptions(do_ocr=False)
        if enabled and shutil.which("tesseract"):
            options = PdfPipelineOptions(
                do_ocr=True,
                ocr_options=TesseractCliOcrOptions(lang=ocr.languages(lang), force_full_page_ocr=full_page),
            )
        elif full_page:
            # Sin el programa Tesseract, el OCR integrado prepara el texto y Docling la estructura.
            if not is_pdf:
                document = Path(folder) / "documento.pdf"
                render.to_pdf(source, document)
            searchable = Path(folder) / f"{source.stem}.pdf"
            ocr.make_searchable(document, searchable, lang, force=use_ocr == "on")
            document = searchable
        formats_map = {
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
        }
        result = DocumentConverter(format_options=formats_map).convert(str(document)).document
        content = {}
        if ".md" in formats:
            content[".md"] = _diagram_text(result, result.export_to_markdown())
        if ".json" in formats:
            content[".json"] = json.dumps(result.export_to_dict(), ensure_ascii=False, indent=2)
        return content


PLACEHOLDER = "<!-- image -->"


def _diagram_text(document: Any, markdown: str) -> str:
    """Docling descarta el texto que cae dentro de figuras; aquí se recupera junto a cada una."""
    pictures = list(getattr(document, "pictures", None) or [])
    if PLACEHOLDER not in markdown or not pictures:
        return markdown
    texts: dict[int, list[tuple[Any, str]]] = {}
    for item in getattr(document, "texts", None) or []:
        text = (getattr(item, "text", "") or "").strip()
        for origin in (getattr(item, "prov", None) or []) if text else []:
            texts.setdefault(origin.page_no, []).append((_top_left(document, origin), text))
    blocks = []
    for picture in pictures:
        origins = getattr(picture, "prov", None) or []
        inside = []
        if origins:
            area = _top_left(document, origins[0])
            for bbox, text in texts.get(origins[0].page_no, []):
                if bbox.intersection_over_self(area) >= 0.5:
                    inside.append((bbox, text))
        blocks.append("\n".join(f"- {line}" for line in _visual_rows(inside)))
    first, *rest = markdown.split(PLACEHOLDER)
    rebuilt = [first]
    for index, segment in enumerate(rest):
        block = blocks[index] if index < len(blocks) else ""
        rebuilt.append(f"\n\n**Contenido de la figura (OCR):**\n\n{block}\n\n" if block else PLACEHOLDER)
        rebuilt.append(segment)
    return "".join(rebuilt)


def _top_left(document: Any, origin: Any) -> Any:
    return origin.bbox.to_top_left_origin(page_height=document.pages[origin.page_no].size.height)


def _visual_rows(items: list[tuple[Any, str]]) -> list[str]:
    """Agrupa fragmentos por altura y los ordena de izquierda a derecha."""
    if not items:
        return []
    items = sorted(items, key=lambda item: ((item[0].t + item[0].b) / 2, item[0].l))
    tolerance = 0.6 * sum(abs(box.b - box.t) for box, _ in items) / len(items)
    rows: list[list[tuple[Any, str]]] = []
    center = None
    for box, text in items:
        middle = (box.t + box.b) / 2
        if center is None or abs(middle - center) > tolerance:
            rows.append([])
            center = middle
        rows[-1].append((box, text))
    return [" ".join(text for _, text in sorted(row, key=lambda item: item[0].l)) for row in rows]


_marker_models: dict[str, Any] = {}


def _marker(source: Path, formats: set[str], use_ocr: str, lang: str, use_llm: bool) -> dict[str, str]:
    from marker.config.parser import ConfigParser
    from marker.converters.pdf import PdfConverter
    from marker.models import create_model_dict
    from marker.output import text_from_rendered

    if not _marker_models:
        _marker_models.update(create_model_dict())  # cargar los modelos es lento: una sola vez
    content = {}
    with tempfile.TemporaryDirectory(prefix="pdftool_") as folder:
        document = source
        if source.suffix.lower() != ".pdf":
            document = Path(folder) / "documento.pdf"
            render.to_pdf(source, document)
        for extension in formats:
            config = ConfigParser(
                {
                    "output_format": "markdown" if extension == ".md" else "json",
                    "use_llm": use_llm,
                    "force_ocr": use_ocr == "on",
                }
            )
            converter = PdfConverter(
                config=config.generate_config_dict(),
                artifact_dict=_marker_models,
                processor_list=config.get_processors(),
                renderer=config.get_renderer(),
                llm_service=config.get_llm_service() if use_llm else None,
            )
            content[extension] = text_from_rendered(converter(str(document)))[0]
    return content
