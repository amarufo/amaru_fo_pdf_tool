"""
pdftool.py - Suite multifuncional para edicion de PDFs en CLI.

Herramienta estilo iLovePDF para Windows, Linux y macOS, con menu interactivo,
colores, ASCII art, acciones combinadas y salidas faciles de ubicar.

Uso rapido:
    python pdftool.py
    python pdftool.py --help
    python pdftool.py stamp documento.pdf --signature firma.png -o salida.pdf --preview muestra.png

Dependencias:
    pip install pymupdf rich
Opcionales:
    pip install pikepdf             # desbloqueo mas robusto
    pip install pytesseract pillow  # OCR para PDFs escaneados
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import sys
import tempfile
import time
import webbrowser
import zipfile
from pathlib import Path
from xml.etree import ElementTree

try:
    import fitz  # PyMuPDF
except ImportError:
    print("ERROR: falta PyMuPDF. Instala con:  pip install pymupdf")
    sys.exit(1)

try:
    from rich import box
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
    from rich.prompt import Confirm, IntPrompt, Prompt
    from rich.table import Table
    from rich.text import Text
except ImportError:
    print("ERROR: falta rich. Instala con:  pip install rich")
    sys.exit(1)

console = Console()

AUTHOR_NAME = "amaru_fo"
AUTHOR_PAGE = "https://amarufo.github.io/PAGE-AIP/"
AUTHOR_GITHUB = "https://github.com/amarufo"
AUTHOR_CONTACT = "amaruf9523@gmail.com"
DEFAULT_METADATA_VALUE = AUTHOR_PAGE
TESSERACT_URL = "github.com/UB-Mannheim/tesseract"
TESSERACT_INSTALL_HINT = (
    "Instala Tesseract OCR. Linux Debian/Ubuntu: "
    "sudo apt install tesseract-ocr tesseract-ocr-spa. "
    "Windows: https://github.com/UB-Mannheim/tesseract"
)
ASCII_ART_FILE = Path(__file__).with_name("ascci.txt")

ANIMALITO = r"""
 /\_/\\
( o.o )   amaru_fo helper
 > ^ <
"""

ANIMALITO_TRABAJO = r"""
 /\_/\\    [ trabajando ]
( -.- )  . . .
 > ^ <
"""

ANIMALITO_LISTO = r"""
 /\_/\\    [ listo ]
( ^.^ )  PDF preparado
 > ^ <
"""

TOOLBOX_ART = r"""
    .------------------------------------------------.
    |  PDF  | unir | cortar | firmar | OCR | rotar  |
    '------------------------------------------------'
                CLI visual para usuarios de oficina
"""

STEPS_ART = r"""
    [1] Elige accion  ->  [2] Escoge archivos  ->  [3] Revisa muestra  ->  [4] Listo
"""

BANNER = r"""
                                __       
  __ _ _ __ ___  __ _ _ __ _   _  / _| ___  
 / _` | '_ ` _ \/ _` | '__| | | || |_ / _ \ 
| (_| | | | | | | (_| | |  | |_| ||  _| (_) |
 \__,_|_| |_| |_|\__,_|_|   \__, (_)|_|  \___/ 
                            |___/             
          <<< amaru_fo >>>
        PDF TOOL CLI - edicion visual y guiada
"""

CORNERS_ART = r"""
 GRILLA DE POSICION 5x5  (rFcC: F=fila 1-5 arriba->abajo, C=columna 1-5 izq->der)

 +-----------+-----------+-----------+-----------+-----------+
 |   r1c1    |   r1c2    |   r1c3    |   r1c4    |   r1c5    |  <- fila 1  ARRIBA
 +-----------+-----------+-----------+-----------+-----------+
 |   r2c1    |   r2c2    |   r2c3    |   r2c4    |   r2c5    |  <- fila 2
 +-----------+-----------+-----------+-----------+-----------+
 |   r3c1    |   r3c2    |   r3c3    |   r3c4    |   r3c5    |  <- fila 3  MEDIO
 +-----------+-----------+-----------+-----------+-----------+
 |   r4c1    |   r4c2    |   r4c3    |   r4c4    |   r4c5    |  <- fila 4
 +-----------+-----------+-----------+-----------+-----------+
 |   r5c1    |   r5c2    |   r5c3    |   r5c4    |   r5c5    |  <- fila 5  ABAJO
 +-----------+-----------+-----------+-----------+-----------+
     izq       ctr-izq    centro    ctr-der       der

 Alias clasicos: tl=r1c1  tr=r1c5  bl=r5c1  br=r5c5
"""

STAMP_ART = r"""
 Modo combinado: FOLIO [N] + FIRMA [F]. Elige la posicion de cada uno en la grilla 5x5.
 Ejemplo por defecto: folio en r1c5 (arriba-der), firma en r5c5 (abajo-der).

 +-----------+-----------+-----------+-----------+-----------+
 |   r1c1    |   r1c2    |   r1c3    |   r1c4    |**FOLIO**  |  <- r1c5
 +-----------+-----------+-----------+-----------+-----------+
 |   r2c1    |   r2c2    |   r2c3    |   r2c4    |   r2c5    |
 +-----------+-----------+-----------+-----------+-----------+
 |   r3c1    |   r3c2    | (centro)  |   r3c4    |   r3c5    |  <- r3c3
 +-----------+-----------+-----------+-----------+-----------+
 |   r4c1    |   r4c2    |   r4c3    |   r4c4    |   r4c5    |
 +-----------+-----------+-----------+-----------+-----------+
 |   r5c1    |   r5c2    |   r5c3    |   r5c4    |**FIRMA**  |  <- r5c5
 +-----------+-----------+-----------+-----------+-----------+
"""

CORNER_MAP = {
    # --- Grilla 5x5: rFcC  (F = fila 1=arriba..5=abajo, C = columna 1=izq..5=der) ---
    "r1c1": "arriba-izquierda",     "r1c2": "arriba-cuarto-izq",  "r1c3": "arriba-centro",
    "r1c4": "arriba-cuarto-der",    "r1c5": "arriba-derecha",
    "r2c1": "2da-fila-izquierda",   "r2c2": "2da-fila-cuarto-izq", "r2c3": "2da-fila-centro",
    "r2c4": "2da-fila-cuarto-der",  "r2c5": "2da-fila-derecha",
    "r3c1": "medio-izquierda",      "r3c2": "medio-cuarto-izq",   "r3c3": "centro-exacto",
    "r3c4": "medio-cuarto-der",     "r3c5": "medio-derecha",
    "r4c1": "4ta-fila-izquierda",   "r4c2": "4ta-fila-cuarto-izq", "r4c3": "4ta-fila-centro",
    "r4c4": "4ta-fila-cuarto-der",  "r4c5": "4ta-fila-derecha",
    "r5c1": "abajo-izquierda",      "r5c2": "abajo-cuarto-izq",   "r5c3": "abajo-centro",
    "r5c4": "abajo-cuarto-der",     "r5c5": "abajo-derecha",
    # --- Alias clasicos (compatibilidad) ---
    "tl": "arriba-izquierda  (= r1c1)",
    "tr": "arriba-derecha    (= r1c5)",
    "bl": "abajo-izquierda   (= r5c1)",
    "br": "abajo-derecha     (= r5c5)",
}

_CORNER_ALIASES: dict[str, str] = {
    "tl": "r1c1",
    "tr": "r1c5",
    "bl": "r5c1",
    "br": "r5c5",
}

FONT_SIZE_DEFAULT = 13
DEFAULT_MARGIN = 25
DEFAULT_SIGNATURE_WIDTH = 100
DEFAULT_SIGNATURE_HEIGHT = 40
DEFAULT_NUMBER_COLOR = "black"
SUPPORTED_TO_TXT_EXTENSIONS = {".docx", ".pdf"}
SUPPORTED_AI_EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".xlsx",
    ".html", ".htm", ".md",
    ".png", ".jpg", ".jpeg", ".tiff", ".tif", ".webp",
}
SUPPORTED_AI_FORMATS = {"md", "json"}
AI_BACKENDS = ("auto", "docling", "marker", "pymupdf4llm")
DOCX_WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

COLOR_MAP = {
    "black": (0, 0, 0),
    "negro": (0, 0, 0),
    "red": (1, 0, 0),
    "rojo": (1, 0, 0),
    "blue": (0, 0.1, 0.85),
    "azul": (0, 0.1, 0.85),
    "green": (0, 0.45, 0.1),
    "verde": (0, 0.45, 0.1),
    "gray": (0.45, 0.45, 0.45),
    "gris": (0.45, 0.45, 0.45),
    "white": (1, 1, 1),
    "blanco": (1, 1, 1),
}


def load_intro_art() -> str:
    if not ASCII_ART_FILE.exists():
        return BANNER
    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            art = ASCII_ART_FILE.read_text(encoding=encoding).strip()
            if art:
                return art
        except UnicodeDecodeError:
            continue
    return ASCII_ART_FILE.read_text(encoding="utf-8", errors="replace").strip() or BANNER


def _detect_backends() -> dict[str, bool]:
    return {
        "pymupdf4llm": _pymupdf4llm_available(),
        "docling": _docling_available(),
        "marker": _marker_available(),
        "ocr": _detect_tesseract_path() is not None,
        "pikepdf": _pikepdf_available(),
    }


def _detect_tesseract_path() -> str | None:
    import os as _os
    candidates = [
        shutil.which("tesseract"),
        "/usr/bin/tesseract",
        "/usr/local/bin/tesseract",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        _os.path.join(_os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
    ]
    for path in candidates:
        if path and _os.path.exists(path):
            return path
    return None


def _pikepdf_available() -> bool:
    try:
        import importlib.util as _iu
        return _iu.find_spec("pikepdf") is not None
    except Exception:
        return False


def banner() -> None:
    intro = Text(load_intro_art(), style="bold cyan")
    console.print(Panel.fit(intro, border_style="cyan"))
    backends = _detect_backends()
    def _mark(flag: bool) -> str:
        return "[green]ON[/green]" if flag else "[dim]off[/dim]"
    info_line = (
        f"[bold]{AUTHOR_NAME}[/bold] - PDF TOOL AMARU   "
        f"[cyan]{AUTHOR_PAGE}[/cyan]\n"
        f"Motores -> pymupdf4llm: {_mark(backends['pymupdf4llm'])}  "
        f"Docling: {_mark(backends['docling'])}  "
        f"Marker: {_mark(backends['marker'])}  "
        f"OCR: {_mark(backends['ocr'])}  "
        f"pikepdf: {_mark(backends['pikepdf'])}"
    )
    console.print(Panel.fit(info_line, border_style="magenta"))


def ok(message: str) -> None:
    console.print(f"[bold green]+[/bold green] {message}")


def warn(message: str) -> None:
    console.print(f"[bold yellow]![/bold yellow] {message}")


def err(message: str) -> None:
    console.print(f"[bold red]x[/bold red] {message}")


def start_operation(title: str, detail: str | None = None) -> float:
    text = f"[bold cyan]{title}[/bold cyan]"
    if detail:
        text += f"\n{detail}"
    console.print(text)
    return time.perf_counter()


def finish_operation(title: str, started_at: float, output: Path | None = None) -> None:
    elapsed = time.perf_counter() - started_at
    lines = [f"[bold green]{title}[/bold green]", f"Tiempo: {elapsed:.1f}s"]
    if output is not None:
        resolved = Path(output).resolve()
        lines.extend([
            f"Nombre: [cyan]{resolved.name}[/cyan]",
            f"Carpeta: [magenta]{resolved.parent}[/magenta]",
            f"Ruta: [yellow]{resolved}[/yellow]",
        ])
    console.print("\n".join(lines))


def open_author_page() -> None:
    console.print(f"Abriendo pagina de amaru_fo: [blue underline]{AUTHOR_PAGE}[/blue underline]")
    webbrowser.open(AUTHOR_PAGE)


def ensure_parent(path: Path) -> None:
    Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def show_file(label: str, path: Path) -> None:
    resolved = Path(path).resolve()
    console.print(
        Panel.fit(
            f"[bold]{label}[/bold]\n"
            f"  Nombre  : [cyan]{resolved.name}[/cyan]\n"
            f"  Carpeta : [magenta]{resolved.parent}[/magenta]\n"
            f"  Ruta    : [yellow]{resolved}[/yellow]",
            border_style="green",
            box=box.ROUNDED,
        )
    )


def show_teaching_panel() -> None:
    console.print(Panel(CORNERS_ART, title="Esquinas", border_style="magenta"))
    console.print(
        Panel(
            "[bold]Seleccion de paginas[/bold]\n"
            "  1,3,5         paginas sueltas\n"
            "  2-7           rango\n"
            "  1,3-5,10-12   mezcla\n"
            "  all / todas   todas\n"
            "  -5            desde la primera hasta la 5\n"
            "  10-           desde la 10 hasta el final",
            border_style="cyan",
        )
    )


def parse_pages(spec: str | None, total: int) -> list[int]:
    if spec is None:
        return list(range(total))
    spec = spec.strip().lower()
    if spec in ("", "all", "todas", "*"):
        return list(range(total))
    pages: list[int] = []
    for token in re.split(r"[,\s]+", spec):
        if not token:
            continue
        if "-" in token:
            start_text, end_text = token.split("-", 1)
            start = 1 if start_text in ("", "first", "inicio") else int(start_text)
            end = total if end_text in ("", "end", "last", "fin") else int(end_text)
            if start < 1 or end > total or start > end:
                raise ValueError(f"Rango invalido '{token}' (total={total})")
            pages.extend(range(start - 1, end))
        else:
            page = int(token)
            if page < 1 or page > total:
                raise ValueError(f"Pagina fuera de rango: {page} (total={total})")
            pages.append(page - 1)
    return pages


def out_path(src: Path, suffix: str, ext: str = ".pdf") -> Path:
    src = Path(src)
    return src.with_name(f"{src.stem}{suffix}{ext}")


def ask_path(message: str, must_exist: bool = True, is_dir: bool = False) -> Path:
    while True:
        raw = Prompt.ask(f"[bold]{message}[/bold]")
        path = Path(raw.strip().strip('"').strip("'"))
        if must_exist and not path.exists():
            err(f"No existe: {path}")
            continue
        if must_exist and is_dir and not path.is_dir():
            err(f"No es una carpeta: {path}")
            continue
        return path


def render_position_grid(selected: str | None = None) -> str:
    """Genera una grilla ASCII 5x5 con la posicion seleccionada marcada con **."""
    sel_key = _CORNER_ALIASES.get(selected or "", selected or "")
    row_labels = {
        1: "fila 1  ARRIBA",
        2: "fila 2        ",
        3: "fila 3  MEDIO ",
        4: "fila 4        ",
        5: "fila 5  ABAJO ",
    }
    sep = " +-----------+-----------+-----------+-----------+-----------+"
    lines = [
        " Posicion en la pagina PDF  (rFcC: F=fila 1-5 top->bot, C=columna 1-5 izq->der)",
        sep,
    ]
    for row in range(1, 6):
        cells = []
        for col in range(1, 6):
            code = f"r{row}c{col}"
            if code == sel_key:
                cells.append(f"** {code} ** ")  # 11 chars visuales
            else:
                cells.append(f"   {code}    ")  # 11 chars visuales
        line = " |" + "|".join(cells) + f"|  <- {row_labels[row]}"
        lines.append(line)
        lines.append(sep)
    lines += [
        "     izq       ctr-izq    centro    ctr-der      der",
        " Alias validos: tl=r1c1  tr=r1c5  bl=r5c1  br=r5c5",
    ]
    return "\n".join(lines)


def render_stamp_art(number_corner: str | None = None, signature_corner: str | None = None) -> str:
    """Genera la grilla 5x5 mostrando donde quedaran el FOLIO [N] y la FIRMA [F]."""
    n_key = _CORNER_ALIASES.get(number_corner or "", number_corner or "")
    s_key = _CORNER_ALIASES.get(signature_corner or "", signature_corner or "")
    sep = " +-----------+-----------+-----------+-----------+-----------+"
    row_labels = {1: "ARRIBA", 2: "      ", 3: "MEDIO ", 4: "      ", 5: "ABAJO "}
    lines = [" Posicion del FOLIO [N] y la FIRMA [F] en la pagina:", sep]
    for row in range(1, 6):
        cells = []
        for col in range(1, 6):
            code = f"r{row}c{col}"
            if code == n_key and code == s_key:
                cells.append("** N+F  ** ")  # 11 chars
            elif code == n_key:
                cells.append("** FOLIO** ")  # 11 chars
            elif code == s_key:
                cells.append("** FIRMA** ")  # 11 chars
            else:
                cells.append(f"   {code}    ")  # 11 chars
        line = " |" + "|".join(cells) + f"|  {row_labels[row]}"
        lines.append(line)
        lines.append(sep)
    lines.append("     izq       ctr-izq    centro    ctr-der      der")
    return "\n".join(lines)


def ask_corner(default: str = "r1c5") -> str:
    console.print(Panel(render_position_grid(default), title="[bold]Elige la posicion[/bold]", border_style="magenta"))
    while True:
        raw = Prompt.ask("Posicion [dim](rFcC  o alias tl/tr/bl/br)[/dim]", default=default)
        raw = raw.strip().lower()
        if raw in CORNER_MAP:
            console.print(Panel(
                render_position_grid(raw),
                title=f"[bold green]Seleccionado: {raw}  —  {CORNER_MAP[raw]}[/bold green]",
                border_style="green",
            ))
            return raw
        err(f"Posicion invalida '{raw}'. Ingresa rFcC (F y C del 1 al 5) o alias: tl, tr, bl, br.")


def ask_float(message: str, default: float) -> float:
    while True:
        raw = Prompt.ask(message, default=str(default))
        try:
            return float(raw.replace(",", "."))
        except ValueError:
            err("Escribe un numero valido, por ejemplo 1.25")


def parse_pdf_color(color: str | tuple[float, float, float]) -> tuple[float, float, float]:
    if isinstance(color, tuple):
        return color
    value = color.strip().lower()
    if value in COLOR_MAP:
        return COLOR_MAP[value]
    if value.startswith("#") and len(value) == 7:
        try:
            return tuple(int(value[index:index + 2], 16) / 255 for index in (1, 3, 5))  # type: ignore[return-value]
        except ValueError as exc:
            raise ValueError(f"Color hexadecimal invalido: {color}") from exc
    if "," in value:
        parts = [float(part.strip()) for part in value.split(",")]
        if len(parts) == 3:
            if any(part > 1 for part in parts):
                parts = [part / 255 for part in parts]
            if all(0 <= part <= 1 for part in parts):
                return tuple(parts)  # type: ignore[return-value]
    raise ValueError("Color invalido. Usa negro/rojo/azul/verde/gris, #RRGGBB o R,G,B.")


def apply_default_pdf_metadata(doc: fitz.Document) -> None:
    metadata = dict(doc.metadata or {})
    for key in ("title", "author", "subject", "keywords", "creator", "producer"):
        metadata[key] = DEFAULT_METADATA_VALUE
    doc.set_metadata(metadata)


def page_count(path: Path) -> int:
    doc = fitz.open(path)
    total = len(doc)
    doc.close()
    return total


def describe_numbering(total: int, reverse: bool, start: int, digits: int) -> Table:
    table = Table(title="Como quedara la numeracion", box=box.ROUNDED, border_style="cyan")
    table.add_column("Pagina fisica", style="cyan")
    table.add_column("Numero impreso", style="bold yellow")
    samples = [1]
    if total > 2:
        samples.append((total + 1) // 2)
    if total > 1:
        samples.append(total)
    for physical in samples:
        value = start + total - physical if reverse else start + physical - 1
        table.add_row(str(physical), f"{value:0{digits}d}")
    return table


def corner_xy(
    rect: fitz.Rect,
    corner: str,
    width: float,
    height: float,
    margin: float = DEFAULT_MARGIN,
    x: float | None = None,
    y: float | None = None,
) -> tuple[float, float]:
    if x is not None and y is not None:
        return x, y
    key = _CORNER_ALIASES.get(corner, corner)
    match_obj = re.match(r"^r([1-5])c([1-5])$", key)
    if not match_obj:
        raise ValueError(f"Posicion invalida: {corner!r}. Usa rFcC (F=1-5, C=1-5) o alias tl/tr/bl/br.")
    row = int(match_obj.group(1))
    col = int(match_obj.group(2))
    x_range = max(0.0, rect.width - 2.0 * margin - width)
    y_range = max(0.0, rect.height - 2.0 * margin - height)
    px = margin + x_range * (col - 1) / 4.0
    py = margin + y_range * (row - 1) / 4.0
    return px, py


def add_number_to_page(
    page: fitz.Page,
    value: int,
    corner: str,
    digits: int,
    font_size: int,
    margin: float = DEFAULT_MARGIN,
    x: float | None = None,
    y: float | None = None,
    color: str | tuple[float, float, float] = DEFAULT_NUMBER_COLOR,
    scale: float = 1.0,
) -> None:
    if scale <= 0:
        raise ValueError("La escala del numero debe ser mayor que 0")
    final_font_size = max(1.0, font_size * scale)
    pdf_color = parse_pdf_color(color)
    text = f"{value:0{digits}d}"
    text_width = fitz.get_text_length("0" * digits, fontname="helv", fontsize=final_font_size)
    text_height = float(final_font_size)
    px, py = corner_xy(page.rect, corner, text_width, text_height, margin, x, y)
    px = max(0, min(px, max(0, page.rect.width - text_width)))
    py = max(0, min(py, max(0, page.rect.height - text_height)))
    page.insert_text(
        (px, py + text_height * 0.85),
        text,
        fontsize=final_font_size,
        fontname="helv",
        color=pdf_color,
    )


def add_signature_to_page(
    page: fitz.Page,
    signature_bytes: bytes,
    signature_xref: int,
    corner: str,
    width: float,
    height: float,
    scale: float,
    margin: float = DEFAULT_MARGIN,
    x: float | None = None,
    y: float | None = None,
) -> int:
    final_width = width * scale
    final_height = height * scale
    px, py = corner_xy(page.rect, corner, final_width, final_height, margin, x, y)
    rect = fitz.Rect(px, py, px + final_width, py + final_height)
    if signature_xref:
        page.insert_image(rect, xref=signature_xref, keep_proportion=True)
        return signature_xref
    return page.insert_image(rect, stream=signature_bytes, keep_proportion=True)


def render_stamp_preview(
    input_pdf: Path,
    output_png: Path,
    signature: Path | None,
    page_number: int,
    number_corner: str,
    signature_corner: str,
    reverse: bool,
    start: int,
    digits: int,
    font_size: int,
    signature_width: float,
    signature_height: float,
    signature_scale: float,
    number_color: str | tuple[float, float, float] = DEFAULT_NUMBER_COLOR,
    number_scale: float = 1.0,
    number_x: float | None = None,
    number_y: float | None = None,
    signature_x: float | None = None,
    signature_y: float | None = None,
) -> None:
    src = fitz.open(input_pdf)
    total = len(src)
    if page_number < 1 or page_number > total:
        src.close()
        raise ValueError(f"Pagina de vista previa fuera de rango (1-{total})")
    preview = fitz.open()
    preview.insert_pdf(src, from_page=page_number - 1, to_page=page_number - 1)
    src.close()
    page = preview[0]
    value = start + total - page_number if reverse else start + page_number - 1
    add_number_to_page(
        page, value, number_corner, digits, font_size,
        x=number_x, y=number_y, color=number_color, scale=number_scale,
    )
    if signature:
        add_signature_to_page(
            page,
            signature.read_bytes(),
            0,
            signature_corner,
            signature_width,
            signature_height,
            signature_scale,
            x=signature_x,
            y=signature_y,
        )
    pix = page.get_pixmap(dpi=160)
    ensure_parent(output_png)
    pix.save(output_png)
    preview.close()
    show_file("Vista previa PNG", output_png)


def save_pdf(doc: fitz.Document, output: Path, fast_overlay: bool = False) -> None:
    ensure_parent(output)
    apply_default_pdf_metadata(doc)
    kwargs = {"garbage": 1, "deflate": True}
    if fast_overlay:
        kwargs.update({"deflate_images": False, "deflate_fonts": False})
    doc.save(output, **kwargs)


def discover_pdfs(folder: Path, recursive: bool = True) -> list[Path]:
    if not folder.is_dir():
        raise FileNotFoundError(f"No existe la carpeta: {folder}")
    pattern = "**/*.pdf" if recursive else "*.pdf"
    return sorted(path for path in folder.glob(pattern) if path.is_file())


def cmd_collect_pdfs(input_dir: Path, output_dir: Path, start: int = 1, recursive: bool = True) -> list[Path]:
    pdfs = discover_pdfs(input_dir, recursive=recursive)
    output_resolved = output_dir.resolve()
    filtered: list[Path] = []
    for pdf in pdfs:
        try:
            pdf.resolve().relative_to(output_resolved)
            continue
        except ValueError:
            filtered.append(pdf)
    pdfs = filtered
    if not pdfs:
        raise ValueError(f"No se encontraron PDFs en: {input_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    padding = len(str(start + len(pdfs) - 1))
    copied: list[Path] = []
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Extrayendo PDFs de carpeta", total=len(pdfs))
        for counter, source in enumerate(pdfs, start=start):
            destination = output_dir / f"{counter:0{padding}d}_{source.name}"
            shutil.copy2(source, destination)
            copied.append(destination)
            progress.advance(task)
    ok(f"PDFs extraidos: {len(copied)}")
    show_file("Carpeta destino", output_dir)
    return copied


def cmd_merge(inputs: list[Path] | None, output: Path, folder: Path | None = None, recursive: bool = True) -> None:
    selected = list(inputs or [])
    if folder is not None:
        selected.extend(discover_pdfs(folder, recursive=recursive))
    if not selected:
        raise ValueError("Debes indicar PDFs por lista o una carpeta con PDFs")
    output_resolved = output.resolve()
    unique: list[Path] = []
    seen: set[Path] = set()
    for pdf in selected:
        resolved = pdf.resolve()
        if resolved == output_resolved or resolved in seen:
            continue
        seen.add(resolved)
        unique.append(pdf)
    selected = unique
    if not selected:
        raise ValueError("No hay PDFs validos para unir despues de excluir la salida")
    out = fitz.open()
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(),
                  console=console) as progress:
        task = progress.add_task("Uniendo PDFs", total=len(selected))
        for pdf in selected:
            doc = fitz.open(pdf)
            out.insert_pdf(doc)
            doc.close()
            progress.advance(task)
    save_pdf(out, output)
    out.close()
    show_file("PDF unido", output)


def cmd_folder_stamp(
    input_dir: Path,
    signature: Path,
    output: Path,
    number_corner: str = "tr",
    signature_corner: str = "br",
    digits: int = 6,
    reverse: bool = True,
    start: int = 1,
    font_size: int = FONT_SIZE_DEFAULT,
    signature_width: float = DEFAULT_SIGNATURE_WIDTH,
    signature_height: float = DEFAULT_SIGNATURE_HEIGHT,
    signature_scale: float = 1.0,
    signature_pages: str | None = None,
    number_color: str | tuple[float, float, float] = DEFAULT_NUMBER_COLOR,
    number_scale: float = 1.0,
    recursive: bool = True,
    collect_dir: Path | None = None,
    collect_start: int = 1,
) -> None:
    selected = cmd_collect_pdfs(input_dir, collect_dir, collect_start, recursive) if collect_dir else discover_pdfs(input_dir, recursive)
    if not selected:
        raise ValueError(f"No se encontraron PDFs en: {input_dir}")
    ensure_parent(output)
    temp_root = output.resolve().parent if output.parent else Path.cwd()
    with tempfile.TemporaryDirectory(prefix="pdftool_merge_", dir=str(temp_root)) as temp_dir:
        merged = Path(temp_dir) / "unido_temporal.pdf"
        cmd_merge(selected, merged)
        cmd_stamp(
            merged, signature, output, number_corner, signature_corner, digits, reverse, start,
            font_size, signature_width, signature_height, signature_scale, signature_pages, None,
            number_color, number_scale,
        )


def cmd_split(input_pdf: Path, output_dir: Path, every: int = 1) -> list[Path]:
    if every < 1:
        raise ValueError("--every debe ser 1 o mayor")
    output_dir.mkdir(parents=True, exist_ok=True)
    src = fitz.open(input_pdf)
    files: list[Path] = []
    total = len(src)
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Dividiendo", total=total)
        part = 0
        for start_page in range(0, total, every):
            end_page = min(start_page + every - 1, total - 1)
            part += 1
            new_doc = fitz.open()
            new_doc.insert_pdf(src, from_page=start_page, to_page=end_page)
            output = output_dir / f"{input_pdf.stem}_parte{part:03d}_p{start_page + 1}-{end_page + 1}.pdf"
            save_pdf(new_doc, output)
            new_doc.close()
            files.append(output)
            progress.advance(task, end_page - start_page + 1)
    src.close()
    ok(f"Generadas {len(files)} partes en {output_dir.resolve()}")
    for item in files[:12]:
        console.print(f"  - {item.name}")
    if len(files) > 12:
        console.print(f"  ... y {len(files) - 12} mas")
    return files


def cmd_extract(inputs: list[tuple[Path, str]], output: Path) -> None:
    out = fitz.open()
    summary: list[tuple[str, str, int]] = []
    for pdf, spec in inputs:
        doc = fitz.open(pdf)
        pages = parse_pages(spec, len(doc))
        for page_index in pages:
            out.insert_pdf(doc, from_page=page_index, to_page=page_index)
        summary.append((Path(pdf).name, spec, len(pages)))
        doc.close()
    save_pdf(out, output)
    out.close()
    table = Table(title="Paginas extraidas/combinadas", box=box.ROUNDED, border_style="cyan")
    table.add_column("Archivo", style="cyan")
    table.add_column("Seleccion", style="yellow")
    table.add_column("Paginas", justify="right", style="green")
    for name, spec, count in summary:
        table.add_row(name, spec, str(count))
    console.print(table)
    show_file("PDF resultante", output)


def cmd_insert(host: Path, guest: Path, after_page: int, guest_pages: str | None, output: Path) -> None:
    host_doc = fitz.open(host)
    guest_doc = fitz.open(guest)
    if after_page < 0 or after_page > len(host_doc):
        host_doc.close()
        guest_doc.close()
        raise ValueError(f"--after fuera de rango; {host.name} tiene {len(host_doc)} paginas")
    if guest_pages:
        selected = parse_pages(guest_pages, len(guest_doc))
        tmp = fitz.open()
        for page_index in selected:
            tmp.insert_pdf(guest_doc, from_page=page_index, to_page=page_index)
        guest_doc.close()
        guest_doc = tmp
    host_doc.insert_pdf(guest_doc, start_at=after_page)
    save_pdf(host_doc, output)
    host_doc.close()
    guest_doc.close()
    show_file("PDF con insercion", output)


def cmd_unlock(input_pdf: Path, output: Path, password: str | None, rebuild: bool = False) -> None:
    if rebuild:
        warn("Reconstruccion visual: elimina cifrado, restricciones, firmas digitales y formularios interactivos.")
        src = fitz.open(input_pdf)
        if src.is_encrypted and not src.authenticate(password or ""):
            src.close()
            raise RuntimeError("Con reconstruccion visual tambien se necesita la clave de apertura si el PDF la exige.")
        out = fitz.open()
        with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                      TextColumn("{task.completed}/{task.total}"), console=console) as progress:
            task = progress.add_task("Reconstruyendo paginas", total=len(src))
            for page_index in range(len(src)):
                page = src[page_index]
                new_page = out.new_page(width=page.rect.width, height=page.rect.height)
                new_page.show_pdf_page(page.rect, src, page_index)
                progress.advance(task)
        save_pdf(out, output)
        src.close()
        out.close()
        show_file("PDF reconstruido/desbloqueado", output)
        return

    try:
        pikepdf = __import__("pikepdf")
    except ImportError:
        pikepdf = None
    if pikepdf is not None:
        try:
            ensure_parent(output)
            with pikepdf.open(input_pdf, password=password or "", allow_overwriting_input=True) as pdf:
                for key in ("/Title", "/Author", "/Subject", "/Keywords", "/Creator", "/Producer"):
                    pdf.docinfo[key] = DEFAULT_METADATA_VALUE
                pdf.save(output)
            show_file("PDF desbloqueado con pikepdf", output)
            return
        except Exception as exc:
            warn(f"pikepdf no pudo desbloquearlo: {exc}")
            warn("Probando guardado sin cifrado con PyMuPDF.")

    doc = fitz.open(input_pdf)
    if doc.is_encrypted and not doc.authenticate(password or ""):
        doc.close()
        raise RuntimeError("Contrasena incorrecta o PDF protegido sin clave conocida.")
    ensure_parent(output)
    apply_default_pdf_metadata(doc)
    doc.save(output, garbage=4, deflate=True, encryption=getattr(fitz, "PDF_ENCRYPT_NONE", 1))
    doc.close()
    show_file("PDF desbloqueado", output)
    warn("Si sigue bloqueado por firma/certificacion, repite con --rebuild.")


def cmd_to_txt(input_pdf: Path, output: Path, ocr: bool, lang: str = "spa") -> None:
    doc = fitz.open(input_pdf)
    total = len(doc)
    use_ocr = ocr
    parts: list[str] = []
    if not use_ocr:
        sample = "".join(str(doc[index].get_text("text")) for index in range(min(3, total)))
        if not sample.strip():
            warn("El PDF parece escaneado; se activara OCR.")
            use_ocr = True
    if use_ocr:
        try:
            pytesseract = __import__("pytesseract")
            Image = __import__("PIL.Image", fromlist=["Image"])
        except ImportError:
            doc.close()
            raise RuntimeError(f"Para OCR instala pytesseract/pillow. {TESSERACT_INSTALL_HINT}")
        # Auto-detectar ruta de Tesseract en sistemas comunes.
        import os as _os
        _TESS_PATHS = [
            shutil.which("tesseract"),
            "/usr/bin/tesseract",
            "/usr/local/bin/tesseract",
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            _os.path.join(_os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
        ]
        _tesseract_cmd = None
        for _tp in _TESS_PATHS:
            if _tp and _os.path.exists(_tp):
                _tesseract_cmd = _tp
                pytesseract.pytesseract.tesseract_cmd = _tesseract_cmd
                break
        if _tesseract_cmd is None:
            warn(f"No encuentro Tesseract. {TESSERACT_INSTALL_HINT}")
        # Configurar TESSDATA_PREFIX: preferir una carpeta que tenga el idioma solicitado.
        _user_tessdata = _os.path.join(_os.path.expanduser("~"), "tessdata")
        _cmd_dir = _os.path.dirname(_tesseract_cmd or "")
        _tessdata_candidates = [
            _os.environ.get("TESSDATA_PREFIX"),
            _user_tessdata,
            _os.path.join(_cmd_dir, "tessdata") if _cmd_dir else None,
            "/usr/share/tesseract-ocr/5/tessdata",
            "/usr/share/tesseract-ocr/4.00/tessdata",
            "/usr/share/tessdata",
        ]
        # Elegir la carpeta que tenga el archivo del idioma solicitado
        _chosen_tessdata = None
        for _td in _tessdata_candidates:
            if not _td:
                continue
            if _os.path.exists(_os.path.join(_td, f"{lang}.traineddata")):
                _chosen_tessdata = _td
                break
        if _chosen_tessdata is None:
            # Fallback a eng si el idioma no existe
            warn(f"Modelo OCR '{lang}' no encontrado. Usando 'eng'. Descarga '{lang}.traineddata' en: {_user_tessdata}")
            lang = "eng"
            for _td in _tessdata_candidates:
                if not _td:
                    continue
                if _os.path.exists(_os.path.join(_td, "eng.traineddata")):
                    _chosen_tessdata = _td
                    break
        if _chosen_tessdata:
            _os.environ["TESSDATA_PREFIX"] = _chosen_tessdata

    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Extrayendo texto" + (" con OCR" if use_ocr else ""), total=total)
        for index in range(len(doc)):
            page = doc[index]
            if use_ocr:
                pix = page.get_pixmap(dpi=300)
                image = Image.open(io.BytesIO(pix.tobytes("png")))
                text = pytesseract.image_to_string(image, lang=lang)
            else:
                text = page.get_text()
            parts.append(f"\n===== Pagina {index + 1} =====\n{text}")
            progress.advance(task)
    doc.close()
    ensure_parent(output)
    output.write_text("".join(parts), encoding="utf-8")
    show_file("TXT generado", output)


def normalize_extensions(extensions: str | list[str] | None) -> set[str]:
    if extensions is None:
        return set(SUPPORTED_TO_TXT_EXTENSIONS)
    raw_values = [extensions] if isinstance(extensions, str) else extensions
    selected: set[str] = set()
    for raw_value in raw_values:
        for part in re.split(r"[,;\s]+", raw_value.strip().lower()):
            if not part:
                continue
            extension = part if part.startswith(".") else f".{part}"
            if extension not in SUPPORTED_TO_TXT_EXTENSIONS:
                allowed = ", ".join(sorted(SUPPORTED_TO_TXT_EXTENSIONS))
                raise ValueError(f"Extension no soportada: {extension}. Permitidas: {allowed}")
            selected.add(extension)
    if not selected:
        raise ValueError("Debes indicar al menos una extension valida")
    return selected


def discover_to_txt_inputs(sources: list[Path], extensions: set[str], recursive: bool = False) -> list[Path]:
    selected: list[Path] = []
    seen: set[Path] = set()
    for source in sources:
        source = Path(source)
        if source.is_dir():
            pattern = "**/*" if recursive else "*"
            candidates = sorted(path for path in source.glob(pattern) if path.is_file())
        elif source.is_file():
            candidates = [source]
        else:
            raise FileNotFoundError(f"No existe: {source}")
        for candidate in candidates:
            if candidate.suffix.lower() not in extensions:
                continue
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            selected.append(candidate)
    if not selected:
        allowed = ", ".join(sorted(extensions))
        raise ValueError(f"No se encontraron archivos con extension: {allowed}")
    return selected


def _docx_tag(name: str) -> str:
    return f"{{{DOCX_WORD_NAMESPACE}}}{name}"


def extract_docx_text(input_docx: Path) -> str:
    try:
        with zipfile.ZipFile(input_docx) as docx:
            document_xml = docx.read("word/document.xml")
    except KeyError as exc:
        raise RuntimeError(f"El archivo no parece un DOCX valido: {input_docx}") from exc
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"No se pudo leer el DOCX: {input_docx}") from exc

    root = ElementTree.fromstring(document_xml)
    paragraphs: list[str] = []
    for paragraph in root.iter(_docx_tag("p")):
        parts: list[str] = []
        for node in paragraph.iter():
            if node.tag == _docx_tag("t"):
                parts.append(node.text or "")
            elif node.tag == _docx_tag("tab"):
                parts.append("\t")
            elif node.tag in (_docx_tag("br"), _docx_tag("cr")):
                parts.append("\n")
        paragraphs.append("".join(parts).rstrip())
    text = "\n".join(paragraphs).strip()
    return f"{text}\n" if text else ""


def cmd_files_to_txt(
    sources: list[Path],
    extensions: str | list[str] | None = None,
    recursive: bool = False,
    ocr: bool = False,
    lang: str = "spa",
) -> list[Path]:
    selected_extensions = normalize_extensions(extensions)
    files = discover_to_txt_inputs(sources, selected_extensions, recursive=recursive)
    outputs: list[tuple[Path, Path]] = []
    failures: list[tuple[Path, Exception]] = []
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Convirtiendo archivos a TXT", total=len(files))
        for input_file in files:
            output = input_file.with_suffix(".txt")
            try:
                if input_file.suffix.lower() == ".docx":
                    ensure_parent(output)
                    output.write_text(extract_docx_text(input_file), encoding="utf-8")
                elif input_file.suffix.lower() == ".pdf":
                    cmd_to_txt(input_file, output, ocr=ocr, lang=lang)
                else:
                    raise ValueError(f"Extension no soportada: {input_file.suffix}")
                outputs.append((input_file, output))
            except Exception as exc:
                failures.append((input_file, exc))
            progress.advance(task)

    table = Table(title="Conversion a TXT", box=box.ROUNDED, border_style="cyan")
    table.add_column("Origen", style="cyan")
    table.add_column("TXT", style="green")
    for source, output in outputs:
        table.add_row(str(source.name), str(output.name))
    console.print(table)
    ok(f"Archivos convertidos: {len(outputs)}")
    if failures:
        for source, exc in failures:
            warn(f"No se pudo convertir {source}: {type(exc).__name__}: {exc}")
        raise RuntimeError(f"Fallaron {len(failures)} de {len(files)} conversiones")
    return [output for _, output in outputs]


def _normalize_ai_formats(formats: str | list[str] | None) -> list[str]:
    if formats is None:
        return ["md", "json"]
    raw_values = [formats] if isinstance(formats, str) else formats
    selected: list[str] = []
    for raw_value in raw_values:
        for part in re.split(r"[,;\s]+", str(raw_value).strip().lower()):
            if not part:
                continue
            value = part.lstrip(".")
            if value not in SUPPORTED_AI_FORMATS:
                allowed = ", ".join(sorted(SUPPORTED_AI_FORMATS))
                raise ValueError(f"Formato IA no soportado: {part}. Permitidos: {allowed}")
            if value not in selected:
                selected.append(value)
    if not selected:
        raise ValueError("Debes indicar al menos un formato (md, json)")
    return selected


def _normalize_ai_extensions(extensions: str | list[str] | None) -> set[str]:
    if extensions is None:
        return set(SUPPORTED_AI_EXTENSIONS)
    raw_values = [extensions] if isinstance(extensions, str) else extensions
    selected: set[str] = set()
    for raw_value in raw_values:
        for part in re.split(r"[,;\s]+", raw_value.strip().lower()):
            if not part:
                continue
            extension = part if part.startswith(".") else f".{part}"
            if extension not in SUPPORTED_AI_EXTENSIONS:
                allowed = ", ".join(sorted(SUPPORTED_AI_EXTENSIONS))
                raise ValueError(f"Extension no soportada para IA: {extension}. Permitidas: {allowed}")
            selected.add(extension)
    if not selected:
        raise ValueError("Debes indicar al menos una extension valida")
    return selected


def _docling_available() -> bool:
    try:
        import importlib.util as _iu
        return _iu.find_spec("docling") is not None
    except Exception:
        return False


def _marker_available() -> bool:
    try:
        import importlib.util as _iu
        return _iu.find_spec("marker") is not None
    except Exception:
        return False


def _pymupdf4llm_available() -> bool:
    try:
        import importlib.util as _iu
        return _iu.find_spec("pymupdf4llm") is not None
    except Exception:
        return False


def _pdf_has_text_layer(path: Path, sample_pages: int = 3) -> bool:
    """True si el PDF tiene capa de texto extraible (no es solo escaneado)."""
    if path.suffix.lower() != ".pdf":
        return True  # DOCX, PPTX, HTML etc. siempre traen texto
    try:
        doc = fitz.open(path)
        try:
            pages = min(sample_pages, len(doc))
            total = sum(len((doc[i].get_text() or "").strip()) for i in range(pages))
            return total >= 50  # umbral: al menos 50 chars en las primeras paginas
        finally:
            doc.close()
    except Exception:
        return True  # ante la duda, asumir que si tiene texto


def _pdf_has_images(path: Path, sample_pages: int = 8) -> bool:
    """True si el PDF tiene al menos una imagen rasterizada en las primeras paginas.

    Sirve para decidir si vale la pena OCR-ear las regiones de imagen (diagramas,
    graficos con texto) aun cuando la pagina ya tenga capa de texto digital.
    """
    if path.suffix.lower() != ".pdf":
        return False
    try:
        doc = fitz.open(path)
        try:
            pages = min(sample_pages, len(doc))
            for i in range(pages):
                if doc[i].get_images(full=False):
                    return True
            return False
        finally:
            doc.close()
    except Exception:
        return False


def _resolve_ai_backend(requested: str, sources_hint: list[Path] | None = None) -> str:
    backend = (requested or "auto").lower()
    if backend not in AI_BACKENDS:
        raise ValueError(f"Backend invalido: {requested}. Elige uno de: {', '.join(AI_BACKENDS)}")
    if backend == "auto":
        # Si hay al menos un PDF escaneado, preferir Docling (necesita OCR)
        scanned_hit = False
        if sources_hint:
            for source in sources_hint:
                if source.is_file() and source.suffix.lower() == ".pdf" and not _pdf_has_text_layer(source):
                    scanned_hit = True
                    break
        if scanned_hit and _docling_available():
            return "docling"
        if _pymupdf4llm_available():
            return "pymupdf4llm"
        if _docling_available():
            return "docling"
        if _marker_available():
            return "marker"
        raise RuntimeError(
            "No hay motores de conversion IA instalados. Instala uno de:\n"
            "  .venv/bin/python -m pip install pymupdf4llm   (ligero, MIT)\n"
            "  .venv/bin/python -m pip install -r requirements-ai-docling.txt\n"
            "  .venv/bin/python -m pip install -r requirements-ai-marker.txt"
        )
    if backend == "docling" and not _docling_available():
        raise RuntimeError(
            "Falta el paquete 'docling'. Instalalo con:\n"
            "  .venv/bin/python -m pip install -r requirements-ai-docling.txt"
        )
    if backend == "marker" and not _marker_available():
        raise RuntimeError(
            "Falta el paquete 'marker' (licencia GPL-3). Instalalo con:\n"
            "  .venv/bin/python -m pip install -r requirements-ai-marker.txt"
        )
    if backend == "pymupdf4llm" and not _pymupdf4llm_available():
        raise RuntimeError(
            "Falta el paquete 'pymupdf4llm'. Instalalo con:\n"
            "  .venv/bin/python -m pip install pymupdf4llm"
        )
    return backend


def _convert_with_pymupdf4llm(input_path: Path, formats: list[str], output_dir: Path | None = None) -> list[Path]:
    import pymupdf4llm  # type: ignore

    target_dir = (output_dir or input_path.parent)
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem
    written: list[Path] = []

    if "md" in formats:
        md_text = pymupdf4llm.to_markdown(str(input_path))
        md_path = target_dir / f"{stem}.md"
        md_path.write_text(md_text, encoding="utf-8")
        written.append(md_path)
    if "json" in formats:
        import json as _json
        # pymupdf4llm puede entregar metadata por pagina con page_chunks=True
        chunks = pymupdf4llm.to_markdown(str(input_path), page_chunks=True)
        json_path = target_dir / f"{stem}.json"
        json_path.write_text(
            _json.dumps(chunks, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        written.append(json_path)
    return written


def _docling_inject_image_text(document, md_text: str) -> str:
    """Sustituye los placeholders ``<!-- image -->`` por el texto OCR-eado dentro
    de cada PictureItem (cuando lo hay), respetando el orden de aparicion en el
    markdown que produce Docling.

    Docling reconoce los diagramas/graficos como ``PictureItem`` y los exporta
    como un comentario HTML vacio, perdiendo el texto que el OCR extrajo de las
    cajas. Aqui mapeamos cada picture con los ``TextItem`` cuyo bounding box
    cae dentro del bbox del picture y los inyectamos como un bloque markdown.
    """
    placeholder = "<!-- image -->"
    if placeholder not in md_text:
        return md_text
    pictures = list(getattr(document, "pictures", []) or [])
    if not pictures:
        return md_text

    # Preparar lista de textos por pagina con su bbox en origen top-left.
    text_index: dict[int, list[tuple[object, str]]] = {}
    for item in getattr(document, "texts", []) or []:
        text_value = (getattr(item, "text", "") or "").strip()
        if not text_value:
            continue
        provs = getattr(item, "prov", None) or []
        for prov in provs:
            page_no = getattr(prov, "page_no", None)
            bbox = getattr(prov, "bbox", None)
            if page_no is None or bbox is None:
                continue
            page_obj = document.pages.get(page_no) if hasattr(document, "pages") else None
            page_height = getattr(getattr(page_obj, "size", None), "height", None)
            if page_height:
                try:
                    bbox = bbox.to_top_left_origin(page_height=page_height)
                except Exception:
                    pass
            text_index.setdefault(page_no, []).append((bbox, text_value))

    blocks: list[str] = []
    for picture in pictures:
        provs = getattr(picture, "prov", None) or []
        if not provs:
            blocks.append("")
            continue
        prov = provs[0]
        page_no = getattr(prov, "page_no", None)
        pic_bbox = getattr(prov, "bbox", None)
        if page_no is None or pic_bbox is None:
            blocks.append("")
            continue
        page_obj = document.pages.get(page_no) if hasattr(document, "pages") else None
        page_height = getattr(getattr(page_obj, "size", None), "height", None)
        if page_height:
            try:
                pic_bbox = pic_bbox.to_top_left_origin(page_height=page_height)
            except Exception:
                pass
        candidates: list[tuple[float, float, float, str]] = []
        for bbox, text_value in text_index.get(page_no, []):
            try:
                ios = bbox.intersection_over_self(pic_bbox)
            except Exception:
                ios = 0.0
            if ios < 0.5:
                continue
            top = getattr(bbox, "t", 0.0)
            bottom = getattr(bbox, "b", top)
            left = getattr(bbox, "l", 0.0)
            candidates.append((top, bottom, left, text_value))
        if not candidates:
            blocks.append("")
            continue
        # Agrupar por filas visuales (palabras con centros verticales cercanos)
        # y luego unir las palabras de cada fila por espacios.
        candidates.sort(key=lambda c: (c[0], c[2]))
        heights = [abs(c[1] - c[0]) for c in candidates if abs(c[1] - c[0]) > 0]
        row_tol = (sum(heights) / len(heights) * 0.6) if heights else 5.0
        rows: list[list[tuple[float, float, str]]] = []
        current_row: list[tuple[float, float, str]] = []
        current_center = None
        for top, bottom, left, text_value in candidates:
            center = (top + bottom) / 2.0
            if current_center is None or abs(center - current_center) <= row_tol:
                current_row.append((top, left, text_value))
                if current_center is None:
                    current_center = center
                else:
                    current_center = (current_center + center) / 2.0
            else:
                rows.append(current_row)
                current_row = [(top, left, text_value)]
                current_center = center
        if current_row:
            rows.append(current_row)
        lines: list[str] = []
        for row in rows:
            row.sort(key=lambda c: c[1])
            line = " ".join(text_value for _, _, text_value in row).strip()
            if line:
                lines.append(line)
        if lines:
            blocks.append("\n".join(f"- {line}" for line in lines))
        else:
            blocks.append("")

    # Reemplazar cada placeholder por su bloque en orden.
    parts = md_text.split(placeholder)
    rebuilt = [parts[0]]
    for index, segment in enumerate(parts[1:]):
        block = blocks[index] if index < len(blocks) else ""
        if block:
            rebuilt.append("\n\n**Contenido del diagrama (OCR):**\n\n" + block + "\n\n")
        else:
            rebuilt.append(placeholder)
        rebuilt.append(segment)
    return "".join(rebuilt)


def _convert_with_docling(
    input_path: Path,
    formats: list[str],
    output_dir: Path | None = None,
    ocr: str = "auto",
    lang: str = "spa",
) -> list[Path]:
    from docling.document_converter import DocumentConverter  # type: ignore

    is_pdf = input_path.suffix.lower() == ".pdf"
    scanned = is_pdf and not _pdf_has_text_layer(input_path)
    has_images = is_pdf and _pdf_has_images(input_path)

    # Decidir modo OCR para Docling:
    #   - "off"  : sin OCR.
    #   - "on"   : OCR de pagina completa (re-OCR de todo).
    #   - "auto" : escaneado -> OCR de pagina completa.
    #              digital con imagenes (diagramas, graficos) -> OCR solo en
    #              regiones de imagen para capturar texto embebido.
    #              digital sin imagenes -> sin OCR.
    ocr_mode = (ocr or "auto").lower()
    use_ocr = False
    force_full_page = False
    if ocr_mode in ("on", "force", "true", "yes"):
        use_ocr = True
        force_full_page = True
    elif ocr_mode == "auto" and is_pdf:
        if scanned:
            use_ocr = True
            force_full_page = True
        elif has_images:
            use_ocr = True
            force_full_page = False

    converter = None
    if use_ocr:
        try:
            from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions  # type: ignore
            from docling.datamodel.base_models import InputFormat  # type: ignore
            from docling.document_converter import PdfFormatOption  # type: ignore
            lang_list = [item.strip() for item in re.split(r"[,;+\s]+", lang) if item.strip()] or ["spa"]
            ocr_options = TesseractCliOcrOptions(
                lang=lang_list,
                force_full_page_ocr=force_full_page,
            )
            pipeline_options = PdfPipelineOptions(
                do_ocr=True,
                ocr_options=ocr_options,
            )
            converter = DocumentConverter(
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
            )
        except Exception as exc:
            warn(f"No se pudo configurar Tesseract en Docling ({exc}). Usando configuracion por defecto.")
            converter = None
    if converter is None:
        converter = DocumentConverter()

    result = converter.convert(str(input_path))
    document = result.document
    target_dir = (output_dir or input_path.parent)
    target_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    stem = input_path.stem
    if "md" in formats:
        md_path = target_dir / f"{stem}.md"
        md_text = document.export_to_markdown()
        if use_ocr:
            md_text = _docling_inject_image_text(document, md_text)
        md_path.write_text(md_text, encoding="utf-8")
        written.append(md_path)
    if "json" in formats:
        import json as _json
        json_path = target_dir / f"{stem}.json"
        json_path.write_text(
            _json.dumps(document.export_to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        written.append(json_path)
    return written


def _convert_with_marker(
    input_path: Path,
    formats: list[str],
    output_dir: Path | None = None,
    use_llm: bool = False,
) -> list[Path]:
    from marker.converters.pdf import PdfConverter  # type: ignore
    from marker.models import create_model_dict  # type: ignore
    from marker.config.parser import ConfigParser as MarkerConfigParser  # type: ignore
    from marker.output import text_from_rendered  # type: ignore

    target_dir = (output_dir or input_path.parent)
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem
    written: list[Path] = []
    artifact_dict = create_model_dict()

    for fmt in formats:
        cli_options = {
            "output_format": "markdown" if fmt == "md" else "json",
            "use_llm": use_llm,
        }
        config_parser = MarkerConfigParser(cli_options)
        converter = PdfConverter(
            config=config_parser.generate_config_dict(),
            artifact_dict=artifact_dict,
            processor_list=config_parser.get_processors(),
            renderer=config_parser.get_renderer(),
            llm_service=config_parser.get_llm_service() if use_llm else None,
        )
        rendered = converter(str(input_path))
        text, ext, _images = text_from_rendered(rendered)
        suffix = ".md" if fmt == "md" else ".json"
        out = target_dir / f"{stem}{suffix}"
        out.write_text(text, encoding="utf-8")
        written.append(out)
    return written


def cmd_convert_ai(
    sources: list[Path],
    backend: str = "auto",
    formats: str | list[str] | None = None,
    extensions: str | list[str] | None = None,
    recursive: bool = False,
    use_llm: bool = False,
    output_dir: Path | None = None,
    ocr: str = "auto",
    lang: str = "spa",
) -> list[Path]:
    selected_formats = _normalize_ai_formats(formats)
    selected_extensions = _normalize_ai_extensions(extensions)
    files = discover_to_txt_inputs(sources, selected_extensions, recursive=recursive)
    resolved_backend = _resolve_ai_backend(backend, sources_hint=files)

    extra = ""
    if resolved_backend == "marker":
        extra = "\n[red]Marker requiere licencia GPL-3 y descarga modelos en la primera ejecucion.[/red]"
    elif resolved_backend == "docling":
        extra = f"\nOCR: [yellow]{ocr}[/yellow]  Idioma: [yellow]{lang}[/yellow]"

    console.print(Panel.fit(
        f"Motor: [bold cyan]{resolved_backend}[/bold cyan]\n"
        f"Formatos: [yellow]{', '.join(selected_formats)}[/yellow]\n"
        f"Archivos: [green]{len(files)}[/green]"
        + extra,
        title="Conversion IA",
        border_style="cyan",
    ))

    outputs: list[Path] = []
    failures: list[tuple[Path, Exception]] = []
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(),
                  console=console) as progress:
        task = progress.add_task(f"Convirtiendo con {resolved_backend}", total=len(files))
        for input_file in files:
            try:
                if resolved_backend == "docling":
                    produced = _convert_with_docling(input_file, selected_formats, output_dir, ocr=ocr, lang=lang)
                elif resolved_backend == "pymupdf4llm":
                    produced = _convert_with_pymupdf4llm(input_file, selected_formats, output_dir)
                else:
                    produced = _convert_with_marker(input_file, selected_formats, output_dir, use_llm)
                outputs.extend(produced)
            except Exception as exc:
                failures.append((input_file, exc))
            progress.advance(task)

    table = Table(title=f"Conversion IA ({resolved_backend})", box=box.ROUNDED, border_style="cyan")
    table.add_column("Archivo", style="cyan")
    table.add_column("Salidas", style="green")
    by_source: dict[Path, list[Path]] = {}
    for output in outputs:
        # Group by stem inside same dir as fallback
        by_source.setdefault(output.parent / output.stem, []).append(output)
    for key, group in by_source.items():
        names = ", ".join(item.name for item in group)
        table.add_row(key.name, names)
    console.print(table)

    ok(f"Archivos convertidos: {len(outputs)} (origenes: {len(files) - len(failures)}/{len(files)})")
    if failures:
        for source, exc in failures:
            warn(f"No se pudo convertir {source}: {type(exc).__name__}: {exc}")
        raise RuntimeError(f"Fallaron {len(failures)} de {len(files)} conversiones IA")
    return outputs


def cmd_number(
    input_pdf: Path,
    output: Path,
    corner: str = "tr",
    digits: int = 6,
    reverse: bool = False,
    start: int = 1,
    font_size: int = FONT_SIZE_DEFAULT,
    x: float | None = None,
    y: float | None = None,
    color: str | tuple[float, float, float] = DEFAULT_NUMBER_COLOR,
    number_scale: float = 1.0,
) -> None:
    doc = fitz.open(input_pdf)
    total = len(doc)
    console.print(describe_numbering(total, reverse, start, digits))
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task(f"Numerando en {CORNER_MAP[corner]}", total=total)
        for index in range(len(doc)):
            page = doc[index]
            value = start + total - 1 - index if reverse else start + index
            add_number_to_page(page, value, corner, digits, font_size, x=x, y=y, color=color, scale=number_scale)
            progress.advance(task)
    save_pdf(doc, output, fast_overlay=True)
    doc.close()
    show_file("PDF numerado", output)


def cmd_sign(
    input_pdf: Path,
    signature: Path,
    output: Path,
    corner: str = "br",
    width: float = DEFAULT_SIGNATURE_WIDTH,
    height: float = DEFAULT_SIGNATURE_HEIGHT,
    scale: float = 1.0,
    pages_spec: str | None = None,
    x: float | None = None,
    y: float | None = None,
) -> None:
    if not signature.exists():
        raise FileNotFoundError(f"No existe la firma: {signature}")
    signature_bytes = signature.read_bytes()
    doc = fitz.open(input_pdf)
    total = len(doc)
    target = set(parse_pages(pages_spec, total))
    signature_xref = 0
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task(f"Firmando en {CORNER_MAP[corner]}", total=total)
        for index in range(len(doc)):
            page = doc[index]
            if index in target:
                signature_xref = add_signature_to_page(
                    page, signature_bytes, signature_xref, corner, width, height, scale, x=x, y=y
                )
            progress.advance(task)
    save_pdf(doc, output, fast_overlay=True)
    doc.close()
    show_file("PDF firmado", output)


def cmd_stamp(
    input_pdf: Path,
    signature: Path,
    output: Path,
    number_corner: str = "tr",
    signature_corner: str = "br",
    digits: int = 6,
    reverse: bool = True,
    start: int = 1,
    font_size: int = FONT_SIZE_DEFAULT,
    signature_width: float = DEFAULT_SIGNATURE_WIDTH,
    signature_height: float = DEFAULT_SIGNATURE_HEIGHT,
    signature_scale: float = 1.0,
    signature_pages: str | None = None,
    preview: Path | None = None,
    number_color: str | tuple[float, float, float] = DEFAULT_NUMBER_COLOR,
    number_scale: float = 1.0,
) -> None:
    if preview:
        render_stamp_preview(
            input_pdf, preview, signature, 1, number_corner, signature_corner,
            reverse, start, digits, font_size, signature_width, signature_height, signature_scale,
            number_color, number_scale,
        )
    signature_bytes = signature.read_bytes()
    doc = fitz.open(input_pdf)
    total = len(doc)
    target = set(parse_pages(signature_pages, total))
    signature_xref = 0
    console.print(describe_numbering(total, reverse, start, digits))
    console.print(
        Panel(
            render_stamp_art(number_corner, signature_corner)
            + f"\nNumero: {CORNER_MAP[number_corner]} | Firma: {CORNER_MAP[signature_corner]} | Escala firma: {signature_scale} | Color folio: {number_color} | Escala folio: {number_scale}",
            title="Modo combinado: numerar + firmar",
            border_style="green",
        )
    )
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(),
                  console=console) as progress:
        task = progress.add_task("Aplicando numero y firma", total=total)
        for index in range(len(doc)):
            page = doc[index]
            value = start + total - 1 - index if reverse else start + index
            add_number_to_page(page, value, number_corner, digits, font_size, color=number_color, scale=number_scale)
            if index in target:
                signature_xref = add_signature_to_page(
                    page, signature_bytes, signature_xref, signature_corner,
                    signature_width, signature_height, signature_scale,
                )
            progress.advance(task)
    save_pdf(doc, output, fast_overlay=True)
    doc.close()
    show_file("PDF numerado y firmado", output)


def cmd_rotate(input_pdf: Path, output: Path, degrees: int, pages_spec: str | None = None) -> None:
    if degrees % 90 != 0:
        raise ValueError("La rotacion debe ser multiplo de 90")
    doc = fitz.open(input_pdf)
    target = set(parse_pages(pages_spec, len(doc)))
    for index in range(len(doc)):
        page = doc[index]
        if index in target:
            page.set_rotation((page.rotation + degrees) % 360)
    save_pdf(doc, output)
    doc.close()
    show_file("PDF rotado", output)


def cmd_delete(input_pdf: Path, output: Path, pages_spec: str) -> None:
    doc = fitz.open(input_pdf)
    pages = sorted(set(parse_pages(pages_spec, len(doc))), reverse=True)
    if len(pages) >= len(doc):
        doc.close()
        raise ValueError("No se pueden borrar todas las paginas del PDF")
    for page_index in pages:
        doc.delete_page(page_index)
    save_pdf(doc, output)
    doc.close()
    show_file("PDF con paginas eliminadas", output)


def cmd_compress(input_pdf: Path, output: Path) -> None:
    before = input_pdf.stat().st_size
    doc = fitz.open(input_pdf)
    ensure_parent(output)
    apply_default_pdf_metadata(doc)
    doc.save(output, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)
    doc.close()
    after = output.stat().st_size
    table = Table(title="Compresion/optimizacion", box=box.ROUNDED, border_style="cyan")
    table.add_column("Archivo", style="cyan")
    table.add_column("Tamano", justify="right", style="yellow")
    table.add_row("Original", f"{before / 1024 / 1024:.2f} MB")
    table.add_row("Salida", f"{after / 1024 / 1024:.2f} MB")
    console.print(table)
    show_file("PDF optimizado", output)


def cmd_extract_images(input_pdf: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(input_pdf)
    seen: set[int] = set()
    count = 0
    for page_number in range(len(doc)):
        for image_index, image in enumerate(doc.get_page_images(page_number, full=True), start=1):
            xref = image[0]
            if xref in seen:
                continue
            seen.add(xref)
            data = doc.extract_image(xref)
            extension = data.get("ext", "png")
            count += 1
            name = f"{input_pdf.stem}_p{page_number + 1:03d}_img{image_index:02d}.{extension}"
            (output_dir / name).write_bytes(data["image"])
    doc.close()
    ok(f"Imagenes extraidas: {count}")
    show_file("Carpeta de imagenes", output_dir)


def cmd_pdf_to_images(input_pdf: Path, output_dir: Path, pages_spec: str | None = None, dpi: int = 200, image_format: str = "png") -> list[Path]:
    if dpi < 72:
        raise ValueError("--dpi debe ser 72 o mayor")
    image_format = image_format.lower().lstrip(".")
    if image_format not in ("png", "jpg", "jpeg"):
        raise ValueError("Formato de imagen permitido: png, jpg o jpeg")
    output_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(input_pdf)
    pages = parse_pages(pages_spec, len(doc))
    files: list[Path] = []
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Exportando paginas a imagen", total=len(pages))
        for page_index in pages:
            page = doc[page_index]
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            extension = "jpg" if image_format == "jpeg" else image_format
            output = output_dir / f"{input_pdf.stem}_p{page_index + 1:03d}.{extension}"
            pix.save(output)
            files.append(output)
            progress.advance(task)
    doc.close()
    ok(f"Paginas exportadas: {len(files)}")
    show_file("Carpeta de imagenes renderizadas", output_dir)
    return files


def cmd_images_to_pdf(inputs: list[Path], output: Path) -> None:
    if not inputs:
        raise ValueError("Debes indicar al menos una imagen")
    out = fitz.open()
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Convirtiendo imagenes a PDF", total=len(inputs))
        for image_path in inputs:
            if not image_path.exists():
                raise FileNotFoundError(f"No existe la imagen: {image_path}")
            image_doc = fitz.open(image_path)
            pdf_bytes = image_doc.convert_to_pdf()
            image_doc.close()
            pdf_doc = fitz.open("pdf", pdf_bytes)
            out.insert_pdf(pdf_doc)
            pdf_doc.close()
            progress.advance(task)
    save_pdf(out, output)
    out.close()
    show_file("PDF creado desde imagenes", output)


def cmd_watermark(
    input_pdf: Path,
    output: Path,
    text: str,
    pages_spec: str | None = None,
    font_size: int = 42,
    opacity: float = 0.16,
    rotate: int = 0,
) -> None:
    if not text.strip():
        raise ValueError("El texto de marca de agua no puede estar vacio")
    if rotate not in (0, 90, 180, 270):
        raise ValueError("La rotacion de texto debe ser 0, 90, 180 o 270")
    if opacity < 0 or opacity > 1:
        raise ValueError("La opacidad debe estar entre 0 y 1")
    doc = fitz.open(input_pdf)
    target = set(parse_pages(pages_spec, len(doc)))
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), console=console) as progress:
        task = progress.add_task("Aplicando marca de agua", total=len(doc))
        for index in range(len(doc)):
            page = doc[index]
            if index in target:
                rect = page.rect
                box_height = max(font_size * 2, 80)
                box = fitz.Rect(0, rect.height / 2 - box_height / 2, rect.width, rect.height / 2 + box_height / 2)
                kwargs = {
                    "fontsize": font_size,
                    "fontname": "helv",
                    "color": (0.45, 0.45, 0.45),
                    "align": fitz.TEXT_ALIGN_CENTER,
                    "rotate": rotate,
                    "overlay": True,
                }
                try:
                    page.insert_textbox(box, text, fill_opacity=opacity, **kwargs)
                except TypeError:
                    page.insert_textbox(box, text, **kwargs)
            progress.advance(task)
    save_pdf(doc, output, fast_overlay=True)
    doc.close()
    show_file("PDF con marca de agua", output)


def cmd_protect(input_pdf: Path, output: Path, user_password: str, owner_password: str | None = None) -> None:
    if not user_password:
        raise ValueError("Debes indicar una contrasena de apertura")
    doc = fitz.open(input_pdf)
    ensure_parent(output)
    apply_default_pdf_metadata(doc)
    doc.save(
        output,
        garbage=4,
        deflate=True,
        encryption=getattr(fitz, "PDF_ENCRYPT_AES_256", 5),
        owner_pw=owner_password or user_password,
        user_pw=user_password,
        permissions=0,
    )
    doc.close()
    show_file("PDF protegido con contrasena", output)


def cmd_metadata(
    input_pdf: Path,
    output: Path,
    title: str | None = None,
    author: str | None = None,
    subject: str | None = None,
    keywords: str | None = None,
) -> None:
    doc = fitz.open(input_pdf)
    metadata = dict(doc.metadata or {})
    updates = {
        "title": title,
        "author": author,
        "subject": subject,
        "keywords": keywords,
    }
    for key, value in updates.items():
        if value is not None:
            metadata[key] = value
    doc.set_metadata(metadata)
    save_pdf(doc, output)
    doc.close()
    show_file("PDF con metadatos actualizados", output)


def cmd_info(input_pdf: Path) -> None:
    doc = fitz.open(input_pdf)
    table = Table(title=f"Informacion de {input_pdf.name}", box=box.ROUNDED, border_style="cyan")
    table.add_column("Dato", style="cyan")
    table.add_column("Valor", style="yellow")
    table.add_row("Ruta", str(input_pdf.resolve()))
    table.add_row("Paginas", str(len(doc)))
    table.add_row("Encriptado", "si" if doc.is_encrypted else "no")
    table.add_row("Tamano", f"{input_pdf.stat().st_size / 1024 / 1024:.2f} MB")
    metadata = doc.metadata or {}
    for key in ("title", "author", "subject", "creator", "producer"):
        if metadata.get(key):
            table.add_row(key, metadata[key])
    doc.close()
    console.print(table)


MENU = [
    ("Trabajo frecuente", "1", "stamp", "Numerar + firmar en una sola accion, con vista previa"),
    ("Trabajo frecuente", "2", "preview", "Generar muestra PNG de numero/firma"),
    ("Trabajo frecuente", "3", "number", "Solo numerar paginas"),
    ("Trabajo frecuente", "4", "sign", "Solo insertar firma"),
    ("Trabajo frecuente", "21", "folder-stamp", "Extraer carpeta, unir, foliar y firmar"),
    ("Armar documentos", "5", "merge", "Unir PDFs"),
    ("Armar documentos", "22", "collect-pdfs", "Extraer PDFs de carpeta con prefijo"),
    ("Armar documentos", "6", "split", "Dividir PDF"),
    ("Armar documentos", "7", "extract", "Extraer o reordenar paginas"),
    ("Armar documentos", "8", "insert", "Insertar PDF dentro de otro"),
    ("Reparar y convertir", "9", "unlock", "Desbloquear o reconstruir PDF bloqueado"),
    ("Reparar y convertir", "10", "totxt", "Convertir PDF a TXT / OCR"),
    ("Editar y optimizar", "11", "rotate", "Rotar paginas"),
    ("Editar y optimizar", "12", "delete", "Eliminar paginas"),
    ("Editar y optimizar", "13", "compress", "Optimizar/comprimir PDF"),
    ("Editar y optimizar", "14", "images", "Extraer imagenes"),
    ("Editar y optimizar", "15", "watermark", "Agregar marca de agua de texto"),
    ("Convertir", "16", "pdf-images", "Convertir paginas de PDF a imagenes"),
    ("Convertir", "17", "images-pdf", "Crear PDF desde imagenes"),
    ("Convertir", "23", "files-to-txt", "Convertir Word/PDF a TXT (basico, por archivo/lista/carpeta)"),
    ("Conversion IA", "24", "convert-ai", "Convertir a MD/JSON con auto, pymupdf4llm, Docling o Marker"),
    ("Seguridad", "18", "protect", "Proteger PDF con contrasena"),
    ("Seguridad", "19", "metadata", "Editar metadatos del PDF"),
    ("Ayuda", "20", "info", "Ver informacion del PDF"),
    ("Ayuda", "w", "web", "Abrir pagina de amaru_fo"),
    ("Ayuda", "h", "ayuda", "Ver guia visual"),
    ("Ayuda", "0", "salir", "Salir"),
]


def show_menu() -> None:
    table = Table(title="Menu principal por categorias", box=box.ROUNDED, border_style="cyan")
    table.add_column("Categoria", style="magenta")
    table.add_column("Opcion", justify="center", style="bold yellow")
    table.add_column("Accion", style="bold green")
    table.add_column("Para que sirve", style="white")
    last_category = None
    for category, key, command, description in MENU:
        table.add_row(category if category != last_category else "", key, command, description)
        last_category = category
    console.print(table)


def ask_numbering_options(total: int) -> tuple[bool, int, int]:
    digits = IntPrompt.ask("Digitos del numero", default=6)
    direction = Prompt.ask("Orden de numeracion", choices=["inicio-fin", "fin-inicio"], default="fin-inicio")
    reverse = direction == "fin-inicio"
    start = IntPrompt.ask("Numero inicial (si es fin-inicio, este va en la ultima pagina)" if reverse else "Numero inicial", default=1)
    console.print(describe_numbering(total, reverse, start, digits))
    return reverse, start, digits


def interactive_stamp() -> None:
    console.print(Panel(STAMP_ART, title="Asistente recomendado: numerar + firmar", border_style="green"))
    src = ask_path("PDF a trabajar")
    signature = ask_path("Imagen de firma (PNG transparente recomendado)")
    total = page_count(src)
    reverse, start, digits = ask_numbering_options(total)
    number_corner = ask_corner("tr")
    signature_corner = ask_corner("br")
    number_color = Prompt.ask("Color del folio", default=DEFAULT_NUMBER_COLOR)
    number_scale = ask_float("Escala del folio (1.0 normal, 2.0 doble)", 1.0)
    scale = ask_float("Escala de firma (1.0 = tamano base 100x40 pt)", 1.0)
    signature_pages = Prompt.ask("Paginas donde va la firma", default="all")
    signature_pages = None if signature_pages.lower() in ("all", "todas", "*") else signature_pages
    preview = out_path(src, "_muestra", ".png")
    if Confirm.ask("Generar vista previa PNG antes de aplicar", default=True):
        render_stamp_preview(
            src, preview, signature, 1, number_corner, signature_corner, reverse,
            start, digits, FONT_SIZE_DEFAULT, DEFAULT_SIGNATURE_WIDTH,
            DEFAULT_SIGNATURE_HEIGHT, scale, number_color, number_scale,
        )
    output = Path(Prompt.ask("Archivo PDF final", default=str(out_path(src, "_numerado_firmado"))))
    console.print(
        Panel(
            f"PDF: [cyan]{src.name}[/cyan]\n"
            f"Numero: [yellow]{CORNER_MAP[number_corner]}[/yellow] | orden: {'fin-inicio' if reverse else 'inicio-fin'}\n"
            f"Folio: color {number_color} | escala {number_scale}\n"
            f"Firma: [yellow]{CORNER_MAP[signature_corner]}[/yellow] | escala: {scale}\n"
            f"Salida: [green]{output}[/green]",
            title="Revisar antes de ejecutar",
            border_style="yellow",
        )
    )
    if Confirm.ask("Aplicar ahora", default=True):
        cmd_stamp(src, signature, output, number_corner, signature_corner, digits, reverse, start, signature_scale=scale, signature_pages=signature_pages, number_color=number_color, number_scale=number_scale)


def interactive_number() -> None:
    src = ask_path("PDF a numerar")
    total = page_count(src)
    reverse, start, digits = ask_numbering_options(total)
    corner = ask_corner("tr")
    number_color = Prompt.ask("Color del folio", default=DEFAULT_NUMBER_COLOR)
    number_scale = ask_float("Escala del folio (1.0 normal, 2.0 doble)", 1.0)
    output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_numerado"))))
    cmd_number(src, output, corner=corner, digits=digits, reverse=reverse, start=start, color=number_color, number_scale=number_scale)


def cmd_sign_folder(
    input_dir: Path,
    signature: Path,
    output_dir: Path | None = None,
    corner: str = "br",
    width: float = DEFAULT_SIGNATURE_WIDTH,
    height: float = DEFAULT_SIGNATURE_HEIGHT,
    scale: float = 1.0,
    pages_spec: str | None = None,
    recursive: bool = True,
) -> list[Path]:
    pdfs = discover_pdfs(input_dir, recursive=recursive)
    if not pdfs:
        raise ValueError(f"No se encontraron PDFs en: {input_dir}")
    if not signature.exists():
        raise FileNotFoundError(f"No existe la firma: {signature}")
    signature_bytes = signature.read_bytes()
    out_root = output_dir or input_dir
    out_root.mkdir(parents=True, exist_ok=True)
    produced: list[Path] = []
    failures: list[tuple[Path, Exception]] = []
    with Progress(
        SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
        TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Firmando PDFs", total=len(pdfs))
        for pdf in pdfs:
            try:
                if output_dir is not None:
                    rel = pdf.relative_to(input_dir)
                    dest = output_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                else:
                    dest = out_path(pdf, "_firmado")
                doc = fitz.open(pdf)
                total = len(doc)
                target = set(parse_pages(pages_spec, total))
                xref = 0
                for index in range(total):
                    if index in target:
                        xref = add_signature_to_page(
                            doc[index], signature_bytes, xref, corner, width, height, scale
                        )
                save_pdf(doc, dest, fast_overlay=True)
                doc.close()
                produced.append(dest)
            except Exception as exc:
                failures.append((pdf, exc))
            progress.advance(task)
    table = Table(title="Firma en carpeta", box=box.ROUNDED, border_style="cyan")
    table.add_column("Archivo origen", style="cyan")
    table.add_column("Salida", style="green")
    for src_pdf, dest_pdf in zip(pdfs, produced):
        table.add_row(src_pdf.name, str(dest_pdf))
    console.print(table)
    ok(f"PDFs firmados: {len(produced)}")
    if output_dir:
        show_file("Carpeta de salida", output_dir)
    if failures:
        for failed_pdf, exc in failures:
            warn(f"No se pudo firmar {failed_pdf.name}: {type(exc).__name__}: {exc}")
        raise RuntimeError(f"Fallaron {len(failures)} de {len(pdfs)} firmas")
    return produced


def interactive_sign() -> None:
    mode = Prompt.ask(
        "Modo de firma",
        choices=["archivo", "carpeta"],
        default="archivo",
    )
    if mode == "carpeta":
        input_dir = ask_path("Carpeta con PDFs", is_dir=True)
        signature = ask_path("Imagen de firma")
        recursive = Confirm.ask("Buscar tambien en subcarpetas", default=True)
        corner = ask_corner("br")
        scale = ask_float("Escala de firma", 1.0)
        pages = Prompt.ask("Paginas a firmar", default="all")
        pages_spec = None if pages.lower() in ("all", "todas", "*") else pages
        use_output_dir = Confirm.ask("Guardar firmados en una carpeta destino separada", default=True)
        output_dir = (
            Path(Prompt.ask("Carpeta de salida", default=str(input_dir / "firmados")))
            if use_output_dir
            else None
        )
        console.print(
            Panel(
                f"Carpeta: [cyan]{input_dir}[/cyan]\n"
                f"Firma: [yellow]{CORNER_MAP[corner]}[/yellow] | escala: {scale}\n"
                f"Paginas: {pages}\n"
                f"Subcarpetas: {'si' if recursive else 'no'}\n"
                f"Salida: [green]{output_dir or 'junto a cada PDF (_firmado)'}[/green]",
                title="Revisar antes de ejecutar",
                border_style="yellow",
            )
        )
        if Confirm.ask("Aplicar ahora", default=True):
            cmd_sign_folder(input_dir, signature, output_dir, corner=corner, scale=scale, pages_spec=pages_spec, recursive=recursive)
        return
    src = ask_path("PDF a firmar")
    signature = ask_path("Imagen de firma")
    corner = ask_corner("br")
    scale = ask_float("Escala de firma", 1.0)
    pages = Prompt.ask("Paginas a firmar", default="all")
    pages = None if pages.lower() in ("all", "todas", "*") else pages
    preview = out_path(src, "_muestra_firma", ".png")
    if Confirm.ask("Generar vista previa PNG", default=True):
        render_stamp_preview(src, preview, signature, 1, "tr", corner, False, 1, 6, FONT_SIZE_DEFAULT, DEFAULT_SIGNATURE_WIDTH, DEFAULT_SIGNATURE_HEIGHT, scale)
    output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_firmado"))))
    cmd_sign(src, signature, output, corner=corner, scale=scale, pages_spec=pages)


def interactive() -> None:
    banner()
    while True:
        show_menu()
        try:
            choice = Prompt.ask("[bold cyan]Elige opcion[/bold cyan]", choices=[item[1] for item in MENU], default="1")
        except EOFError:
            warn("No se recibio una opcion. Se cierra el menu de forma segura.")
            return
        try:
            if choice == "0":
                console.print("[bold cyan]Listo. Hasta luego.[/bold cyan]")
                return
            if choice == "h":
                show_teaching_panel()
            elif choice == "w":
                open_author_page()
            elif choice == "1":
                interactive_stamp()
            elif choice == "2":
                src = ask_path("PDF para la vista previa")
                signature = ask_path("Firma para la vista previa")
                total = page_count(src)
                reverse, start, digits = ask_numbering_options(total)
                number_corner = ask_corner("tr")
                signature_corner = ask_corner("br")
                number_color = Prompt.ask("Color del folio", default=DEFAULT_NUMBER_COLOR)
                number_scale = ask_float("Escala del folio (1.0 normal, 2.0 doble)", 1.0)
                scale = ask_float("Escala de firma", 1.0)
                output = Path(Prompt.ask("PNG de salida", default=str(out_path(src, "_muestra", ".png"))))
                render_stamp_preview(src, output, signature, 1, number_corner, signature_corner, reverse, start, digits, FONT_SIZE_DEFAULT, DEFAULT_SIGNATURE_WIDTH, DEFAULT_SIGNATURE_HEIGHT, scale, number_color, number_scale)
            elif choice == "3":
                interactive_number()
            elif choice == "4":
                interactive_sign()
            elif choice == "5":
                mode = Prompt.ask("Modo de union", choices=["lista", "carpeta"], default="carpeta")
                if mode == "carpeta":
                    folder = ask_path("Carpeta con PDFs", is_dir=True)
                    recursive = Confirm.ask("Buscar tambien en subcarpetas", default=True)
                    output = Path(Prompt.ask("Archivo de salida", default=str(folder / "pdfs_unidos.pdf")))
                    cmd_merge([], output, folder=folder, recursive=recursive)
                else:
                    count = IntPrompt.ask("Cuantos PDFs quieres unir")
                    inputs = [ask_path(f"PDF {index + 1}") for index in range(count)]
                    output = Path(Prompt.ask("Archivo de salida", default=str(out_path(inputs[0], "_unido"))))
                    cmd_merge(inputs, output)
            elif choice == "6":
                src = ask_path("PDF a dividir")
                every = IntPrompt.ask("Cada cuantas paginas", default=1)
                outdir = Path(Prompt.ask("Carpeta de salida", default=str(src.parent / f"{src.stem}_partes")))
                cmd_split(src, outdir, every)
            elif choice == "7":
                show_teaching_panel()
                count = IntPrompt.ask("Cuantos PDFs origen", default=1)
                specs = []
                for index in range(count):
                    pdf = ask_path(f"PDF {index + 1}")
                    pages = Prompt.ask(f"Paginas de {pdf.name}", default="all")
                    specs.append((pdf, pages))
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(specs[0][0], "_extraido"))))
                cmd_extract(specs, output)
            elif choice == "8":
                show_teaching_panel()
                host = ask_path("PDF anfitrion")
                guest = ask_path("PDF a insertar")
                after = IntPrompt.ask("Insertar despues de la pagina (0 = inicio)", default=0)
                pages = Prompt.ask("Paginas del PDF insertado", default="all")
                pages = None if pages.lower() in ("all", "todas", "*") else pages
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(host, "_con_inserto"))))
                cmd_insert(host, guest, after, pages, output)
            elif choice == "9":
                src = ask_path("PDF bloqueado")
                password = Prompt.ask("Contrasena (vacio si no aplica)", default="", password=True)
                rebuild = Confirm.ask("Usar reconstruccion visual para PDFs firmados/certificados", default=True)
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_desbloqueado"))))
                cmd_unlock(src, output, password or None, rebuild=rebuild)
            elif choice == "10":
                src = ask_path("PDF a convertir")
                ocr = Confirm.ask("Forzar OCR", default=False)
                lang = Prompt.ask("Idioma OCR", default="spa") if ocr else "spa"
                output = Path(Prompt.ask("TXT de salida", default=str(out_path(src, "", ".txt"))))
                cmd_to_txt(src, output, ocr=ocr, lang=lang)
            elif choice == "11":
                src = ask_path("PDF a rotar")
                degrees = IntPrompt.ask("Grados (90, 180, 270, -90)", default=90)
                pages = Prompt.ask("Paginas", default="all")
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_rotado"))))
                cmd_rotate(src, output, degrees, None if pages.lower() in ("all", "todas", "*") else pages)
            elif choice == "12":
                src = ask_path("PDF a recortar/eliminar paginas")
                show_teaching_panel()
                pages = Prompt.ask("Paginas a eliminar")
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_sin_paginas"))))
                cmd_delete(src, output, pages)
            elif choice == "13":
                src = ask_path("PDF a optimizar")
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_optimizado"))))
                cmd_compress(src, output)
            elif choice == "14":
                src = ask_path("PDF origen")
                outdir = Path(Prompt.ask("Carpeta de imagenes", default=str(src.parent / f"{src.stem}_imagenes")))
                cmd_extract_images(src, outdir)
            elif choice == "15":
                src = ask_path("PDF a marcar")
                text = Prompt.ask("Texto de marca de agua", default="CONFIDENCIAL")
                pages = Prompt.ask("Paginas", default="all")
                size = IntPrompt.ask("Tamano del texto", default=42)
                opacity = ask_float("Opacidad (0.10 suave, 0.35 visible)", 0.16)
                rotate = IntPrompt.ask("Rotacion (0, 90, 180, 270)", default=0)
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_marca_agua"))))
                cmd_watermark(src, output, text, None if pages.lower() in ("all", "todas", "*") else pages, size, opacity, rotate)
            elif choice == "16":
                src = ask_path("PDF a convertir en imagenes")
                pages = Prompt.ask("Paginas", default="all")
                dpi = IntPrompt.ask("Calidad DPI", default=200)
                fmt = Prompt.ask("Formato", choices=["png", "jpg", "jpeg"], default="png")
                outdir = Path(Prompt.ask("Carpeta de salida", default=str(src.parent / f"{src.stem}_paginas")))
                cmd_pdf_to_images(src, outdir, None if pages.lower() in ("all", "todas", "*") else pages, dpi, fmt)
            elif choice == "17":
                count = IntPrompt.ask("Cuantas imagenes quieres convertir", default=1)
                inputs = [ask_path(f"Imagen {index + 1}") for index in range(count)]
                output = Path(Prompt.ask("PDF de salida", default=str(inputs[0].with_name(f"{inputs[0].stem}_imagenes.pdf"))))
                cmd_images_to_pdf(inputs, output)
            elif choice == "23":
                mode = Prompt.ask("Origen", choices=["archivo", "lista", "carpeta"], default="carpeta")
                if mode == "archivo":
                    sources = [ask_path("Archivo .docx o .pdf")]
                elif mode == "lista":
                    count = IntPrompt.ask("Cuantos archivos quieres convertir", default=1)
                    sources = [ask_path(f"Archivo {index + 1}") for index in range(count)]
                else:
                    sources = [ask_path("Carpeta con documentos", is_dir=True)]
                extensions = Prompt.ask("Extensiones a convertir", default=".docx,.pdf")
                recursive = Confirm.ask("Buscar tambien en subcarpetas", default=False) if mode == "carpeta" else False
                ocr = Confirm.ask("Usar OCR para PDFs escaneados", default=False)
                lang = Prompt.ask("Idioma OCR", default="spa") if ocr else "spa"
                cmd_files_to_txt(sources, extensions=extensions, recursive=recursive, ocr=ocr, lang=lang)
            elif choice == "24":
                console.print(Panel.fit(
                    "Conversion de alta calidad a Markdown / JSON.\n"
                    "Preserva columnas, tablas y orden de lectura para agentes IA.\n"
                    "[bold]Docling[/bold] (MIT, por defecto) + Tesseract - mejor calidad general,\n"
                    "  extrae texto dentro de diagramas e imagenes con OCR.\n"
                    "[bold]pymupdf4llm[/bold] (MIT, ligero) - rapido para PDFs digitales simples.\n"
                    "[bold]Marker[/bold] (GPL-3) - maxima calidad en PDFs muy complejos.",
                    title="Conversion IA (docling / pymupdf4llm / Marker / auto)",
                    border_style="cyan",
                ))
                mode = Prompt.ask("Origen", choices=["archivo", "lista", "carpeta"], default="archivo")
                if mode == "archivo":
                    sources = [ask_path("Archivo a convertir")]
                elif mode == "lista":
                    count = IntPrompt.ask("Cuantos archivos quieres convertir", default=1)
                    sources = [ask_path(f"Archivo {index + 1}") for index in range(count)]
                else:
                    sources = [ask_path("Carpeta con documentos", is_dir=True)]
                backends_state = _detect_backends()
                # Mostrar sugerencia segun primer archivo
                first_pdf = next((s for s in sources if s.is_file() and s.suffix.lower() == ".pdf"), None)
                if first_pdf and not _pdf_has_text_layer(first_pdf):
                    console.print("[yellow]Detectado PDF escaneado.[/yellow] Docling + OCR Tesseract capturara el texto.")
                elif first_pdf and _pdf_has_images(first_pdf):
                    console.print("[yellow]El PDF contiene imagenes/diagramas con posible texto.[/yellow] Docling + OCR sobre imagenes lo extraera.")
                # Docling es el motor por defecto (mejor calidad para PDFs reales).
                default_backend = "docling" if backends_state["docling"] else (
                    "pymupdf4llm" if backends_state["pymupdf4llm"] else "auto"
                )
                backend = Prompt.ask("Motor", choices=list(AI_BACKENDS), default=default_backend)
                formats = Prompt.ask("Formatos de salida (md, json o md,json)", default="md,json")
                recursive = Confirm.ask("Buscar tambien en subcarpetas", default=False) if mode == "carpeta" else False
                ocr_mode = "auto"
                lang_value = "spa"
                if backend in ("auto", "docling"):
                    ocr_mode = Prompt.ask("OCR (auto / on / off)", choices=["auto", "on", "off"], default="auto")
                    if ocr_mode != "off":
                        lang_value = Prompt.ask("Idioma OCR (spa, eng, spa+eng)", default="spa")
                use_llm = False
                if backend in ("marker",) and backends_state["marker"]:
                    use_llm = Confirm.ask("Usar LLM auxiliar para Marker (requiere clave API configurada)", default=False)
                cmd_convert_ai(sources, backend=backend, formats=formats, recursive=recursive,
                               use_llm=use_llm, ocr=ocr_mode, lang=lang_value)
            elif choice == "18":
                src = ask_path("PDF a proteger")
                password = Prompt.ask("Contrasena para abrir", password=True)
                owner = Prompt.ask("Contrasena de propietario (opcional)", default="", password=True)
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_protegido"))))
                cmd_protect(src, output, password, owner or None)
            elif choice == "19":
                src = ask_path("PDF para editar metadatos")
                title = Prompt.ask("Titulo", default="")
                author = Prompt.ask("Autor", default=AUTHOR_NAME)
                subject = Prompt.ask("Asunto", default="")
                keywords = Prompt.ask("Palabras clave", default="")
                output = Path(Prompt.ask("Archivo de salida", default=str(out_path(src, "_metadatos"))))
                cmd_metadata(src, output, title or None, author or None, subject or None, keywords or None)
            elif choice == "20":
                cmd_info(ask_path("PDF a inspeccionar"))
            elif choice == "21":
                folder = ask_path("Carpeta origen", is_dir=True)
                signature = ask_path("Imagen de firma")
                recursive = Confirm.ask("Buscar PDFs en subcarpetas", default=True)
                pdfs = discover_pdfs(folder, recursive=recursive)
                if not pdfs:
                    raise ValueError(f"No se encontraron PDFs en: {folder}")
                total = sum(page_count(pdf) for pdf in pdfs)
                reverse, start, digits = ask_numbering_options(total)
                number_corner = ask_corner("tr")
                signature_corner = ask_corner("br")
                number_color = Prompt.ask("Color del folio", default=DEFAULT_NUMBER_COLOR)
                number_scale = ask_float("Escala del folio (1.0 normal, 2.0 doble)", 1.0)
                signature_scale = ask_float("Escala de firma", 1.0)
                collect = Confirm.ask("Copiar PDFs extraidos con prefijo a una carpeta", default=True)
                collect_dir = Path(Prompt.ask("Carpeta de PDFs extraidos", default=str(folder / "pdfs_extraidos"))) if collect else None
                output = Path(Prompt.ask("PDF final", default=str(folder / "carpeta_foliada_firmada.pdf")))
                cmd_folder_stamp(folder, signature, output, number_corner, signature_corner, digits, reverse, start, FONT_SIZE_DEFAULT, DEFAULT_SIGNATURE_WIDTH, DEFAULT_SIGNATURE_HEIGHT, signature_scale, None, number_color, number_scale, recursive, collect_dir)
            elif choice == "22":
                folder = ask_path("Carpeta origen", is_dir=True)
                output_dir = Path(Prompt.ask("Carpeta destino", default=str(folder / "pdfs_extraidos")))
                start = IntPrompt.ask("Numero inicial del prefijo", default=1)
                recursive = Confirm.ask("Buscar PDFs en subcarpetas", default=True)
                cmd_collect_pdfs(folder, output_dir, start, recursive)
        except KeyboardInterrupt:
            warn("Operacion cancelada.")
        except Exception as exc:
            err(f"{type(exc).__name__}: {exc}")
        console.print()


def parse_extract_specs(specs: list[str]) -> list[tuple[Path, str]]:
    parsed: list[tuple[Path, str]] = []
    for spec in specs:
        if ":" not in spec:
            raise SystemExit(f"Formato invalido '{spec}'. Usa archivo.pdf:1,3-5")
        path_part, pages = spec.rsplit(":", 1)
        parsed.append((Path(path_part), pages))
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdftool",
        description="Suite CLI amaru_fo para editar PDFs.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Sin argumentos abre el menu interactivo guiado.",
    )
    sub = parser.add_subparsers(dest="cmd")

    stamp = sub.add_parser("stamp", help="Numerar y firmar en una sola accion.")
    stamp.add_argument("input", type=Path)
    stamp.add_argument("--signature", type=Path, required=True)
    stamp.add_argument("-o", "--output", type=Path, required=True)
    stamp.add_argument("--number-corner", choices=list(CORNER_MAP), default="tr")
    stamp.add_argument("--signature-corner", choices=list(CORNER_MAP), default="br")
    stamp.add_argument("--digits", type=int, default=6)
    stamp.add_argument("--reverse", action="store_true", default=False, help="Ultima pagina = 000001.")
    stamp.add_argument("--start", type=int, default=1)
    stamp.add_argument("--font-size", type=int, default=FONT_SIZE_DEFAULT)
    stamp.add_argument("--number-color", default=DEFAULT_NUMBER_COLOR, help="Color del folio: negro, rojo, azul, verde, #RRGGBB o R,G,B.")
    stamp.add_argument("--number-scale", type=float, default=1.0, help="Escala del folio: 1 normal, 2 doble, 3 triple.")
    stamp.add_argument("--signature-width", type=float, default=DEFAULT_SIGNATURE_WIDTH)
    stamp.add_argument("--signature-height", type=float, default=DEFAULT_SIGNATURE_HEIGHT)
    stamp.add_argument("--signature-scale", type=float, default=1.0)
    stamp.add_argument("--signature-pages", default=None)
    stamp.add_argument("--preview", type=Path, default=None, help="Genera PNG de muestra antes de guardar el PDF.")

    preview = sub.add_parser("preview", help="Crear vista previa PNG de numero/firma.")
    preview.add_argument("input", type=Path)
    preview.add_argument("--signature", type=Path, required=True)
    preview.add_argument("-o", "--output", type=Path, required=True)
    preview.add_argument("--page", type=int, default=1)
    preview.add_argument("--number-corner", choices=list(CORNER_MAP), default="tr")
    preview.add_argument("--signature-corner", choices=list(CORNER_MAP), default="br")
    preview.add_argument("--reverse", action="store_true")
    preview.add_argument("--start", type=int, default=1)
    preview.add_argument("--digits", type=int, default=6)
    preview.add_argument("--font-size", type=int, default=FONT_SIZE_DEFAULT)
    preview.add_argument("--number-color", default=DEFAULT_NUMBER_COLOR)
    preview.add_argument("--number-scale", type=float, default=1.0)
    preview.add_argument("--signature-width", type=float, default=DEFAULT_SIGNATURE_WIDTH)
    preview.add_argument("--signature-height", type=float, default=DEFAULT_SIGNATURE_HEIGHT)
    preview.add_argument("--signature-scale", type=float, default=1.0)

    merge = sub.add_parser("merge", help="Unir varios PDFs.")
    merge.add_argument("inputs", nargs="*", type=Path)
    merge.add_argument("--folder", type=Path, default=None, help="Unir todos los PDFs de una carpeta.")
    merge.add_argument("--no-recursive", action="store_true", help="Con --folder, no buscar en subcarpetas.")
    merge.add_argument("-o", "--output", type=Path, required=True)

    collect = sub.add_parser("collect-pdfs", help="Copiar PDFs de una carpeta a otra con prefijo numerico.")
    collect.add_argument("input_dir", type=Path)
    collect.add_argument("-o", "--output-dir", type=Path, required=True)
    collect.add_argument("--start", type=int, default=1)
    collect.add_argument("--no-recursive", action="store_true")

    folder_stamp = sub.add_parser("folder-stamp", help="Extraer PDFs de carpeta, unirlos, foliarlos y firmarlos.")
    folder_stamp.add_argument("input_dir", type=Path)
    folder_stamp.add_argument("--signature", type=Path, required=True)
    folder_stamp.add_argument("-o", "--output", type=Path, required=True)
    folder_stamp.add_argument("--number-corner", choices=list(CORNER_MAP), default="tr")
    folder_stamp.add_argument("--signature-corner", choices=list(CORNER_MAP), default="br")
    folder_stamp.add_argument("--digits", type=int, default=6)
    folder_stamp.add_argument("--reverse", action="store_true", default=False)
    folder_stamp.add_argument("--start", type=int, default=1)
    folder_stamp.add_argument("--font-size", type=int, default=FONT_SIZE_DEFAULT)
    folder_stamp.add_argument("--number-color", default=DEFAULT_NUMBER_COLOR)
    folder_stamp.add_argument("--number-scale", type=float, default=1.0)
    folder_stamp.add_argument("--signature-width", type=float, default=DEFAULT_SIGNATURE_WIDTH)
    folder_stamp.add_argument("--signature-height", type=float, default=DEFAULT_SIGNATURE_HEIGHT)
    folder_stamp.add_argument("--signature-scale", type=float, default=1.0)
    folder_stamp.add_argument("--signature-pages", default=None)
    folder_stamp.add_argument("--collect-dir", type=Path, default=None, help="Carpeta donde copiar PDFs extraidos con prefijo.")
    folder_stamp.add_argument("--collect-start", type=int, default=1)
    folder_stamp.add_argument("--no-recursive", action="store_true")

    split = sub.add_parser("split", help="Dividir PDF cada N paginas.")
    split.add_argument("input", type=Path)
    split.add_argument("-o", "--output-dir", type=Path, required=True)
    split.add_argument("-n", "--every", type=int, default=1)

    extract = sub.add_parser("extract", help='Extraer paginas: "archivo.pdf:1,3-5".')
    extract.add_argument("specs", nargs="+")
    extract.add_argument("-o", "--output", type=Path, required=True)

    insert = sub.add_parser("insert", help="Insertar PDF dentro de otro.")
    insert.add_argument("--host", type=Path, required=True)
    insert.add_argument("--guest", type=Path, required=True)
    insert.add_argument("--after", type=int, default=0)
    insert.add_argument("--pages", default=None)
    insert.add_argument("-o", "--output", type=Path, required=True)

    number = sub.add_parser("number", help="Numerar paginas.")
    number.add_argument("input", type=Path)
    number.add_argument("-o", "--output", type=Path, required=True)
    number.add_argument("--corner", choices=list(CORNER_MAP), default="tr")
    number.add_argument("--digits", type=int, default=6)
    number.add_argument("--reverse", action="store_true")
    number.add_argument("--start", type=int, default=1)
    number.add_argument("--font-size", type=int, default=FONT_SIZE_DEFAULT)
    number.add_argument("--number-color", "--color", dest="color", default=DEFAULT_NUMBER_COLOR)
    number.add_argument("--number-scale", type=float, default=1.0)
    number.add_argument("--x", type=float, default=None)
    number.add_argument("--y", type=float, default=None)

    sign = sub.add_parser("sign", help="Insertar firma/imagen.")
    sign.add_argument("input", type=Path)
    sign.add_argument("--signature", type=Path, required=True)
    sign.add_argument("-o", "--output", type=Path, required=True)
    sign.add_argument("--corner", choices=list(CORNER_MAP), default="br")
    sign.add_argument("--width", type=float, default=DEFAULT_SIGNATURE_WIDTH)
    sign.add_argument("--height", type=float, default=DEFAULT_SIGNATURE_HEIGHT)
    sign.add_argument("--scale", type=float, default=1.0)
    sign.add_argument("--pages", default=None)
    sign.add_argument("--x", type=float, default=None)
    sign.add_argument("--y", type=float, default=None)

    unlock = sub.add_parser("unlock", help="Desbloquear PDF; usa --rebuild para firmados/certificados.")
    unlock.add_argument("input", type=Path)
    unlock.add_argument("-o", "--output", type=Path, required=True)
    unlock.add_argument("--password", default=None)
    unlock.add_argument("--rebuild", action="store_true")

    totxt = sub.add_parser("totxt", help="Convertir PDF a TXT, con OCR opcional.")
    totxt.add_argument("input", type=Path)
    totxt.add_argument("-o", "--output", type=Path, required=True)
    totxt.add_argument("--ocr", action="store_true")
    totxt.add_argument("--lang", default="spa")

    rotate = sub.add_parser("rotate", help="Rotar paginas.")
    rotate.add_argument("input", type=Path)
    rotate.add_argument("-o", "--output", type=Path, required=True)
    rotate.add_argument("--degrees", type=int, required=True)
    rotate.add_argument("--pages", default=None)

    delete = sub.add_parser("delete-pages", help="Eliminar paginas.")
    delete.add_argument("input", type=Path)
    delete.add_argument("--pages", required=True)
    delete.add_argument("-o", "--output", type=Path, required=True)

    compress = sub.add_parser("compress", help="Optimizar/comprimir PDF.")
    compress.add_argument("input", type=Path)
    compress.add_argument("-o", "--output", type=Path, required=True)

    images = sub.add_parser("extract-images", help="Extraer imagenes embebidas.")
    images.add_argument("input", type=Path)
    images.add_argument("-o", "--output-dir", type=Path, required=True)

    pdf_images = sub.add_parser("pdf-to-images", help="Renderizar paginas del PDF como PNG/JPG.")
    pdf_images.add_argument("input", type=Path)
    pdf_images.add_argument("-o", "--output-dir", type=Path, required=True)
    pdf_images.add_argument("--pages", default=None)
    pdf_images.add_argument("--dpi", type=int, default=200)
    pdf_images.add_argument("--format", choices=["png", "jpg", "jpeg"], default="png")

    images_pdf = sub.add_parser("images-to-pdf", help="Crear un PDF desde imagenes.")
    images_pdf.add_argument("inputs", nargs="+", type=Path)
    images_pdf.add_argument("-o", "--output", type=Path, required=True)

    files_txt = sub.add_parser(
        "files-to-txt",
        aliases=["word-to-txt"],
        help="Convertir DOCX/PDF a TXT desde un archivo, una lista o una carpeta.",
    )
    files_txt.add_argument("sources", nargs="+", type=Path, help="Archivos o carpetas de entrada.")
    files_txt.add_argument(
        "--extensions",
        default=".docx,.pdf",
        help="Extensiones a convertir separadas por coma o espacio. Permitidas: .docx,.pdf",
    )
    files_txt.add_argument("--recursive", action="store_true", help="Buscar en subcarpetas cuando la entrada sea una carpeta.")
    files_txt.add_argument("--ocr", action="store_true", help="Usar OCR al convertir PDFs escaneados.")
    files_txt.add_argument("--lang", default="spa", help="Idioma OCR para PDFs escaneados.")

    convert_ai = sub.add_parser(
        "convert-ai",
        aliases=["to-md", "ai-convert"],
        help="Convertir documentos a Markdown/JSON con Docling (MIT) o Marker (GPL-3).",
    )
    convert_ai.add_argument("sources", nargs="+", type=Path, help="Archivos o carpetas de entrada.")
    convert_ai.add_argument(
        "--backend",
        choices=list(AI_BACKENDS),
        default="docling",
        help="Motor de conversion IA (por defecto: docling).",
    )
    convert_ai.add_argument("--formats", default="md,json", help="Formatos de salida (md, json o md,json).")
    convert_ai.add_argument(
        "--extensions",
        default=None,
        help="Extensiones a procesar al pasar carpetas. Por defecto: todas las soportadas.",
    )
    convert_ai.add_argument("--recursive", action="store_true", help="Buscar en subcarpetas.")
    convert_ai.add_argument("--use-llm", action="store_true", help="Activar LLM auxiliar de Marker (requiere config).")
    convert_ai.add_argument("--output-dir", type=Path, default=None, help="Carpeta de salida (por defecto, junto al original).")
    convert_ai.add_argument(
        "--ocr",
        choices=["auto", "on", "off"],
        default="auto",
        help="OCR para Docling: auto (detecta PDFs escaneados), on (forzar Tesseract), off.",
    )
    convert_ai.add_argument("--lang", default="spa", help="Idioma OCR para Docling (ej: spa, eng, spa+eng).")

    watermark = sub.add_parser("watermark", help="Agregar marca de agua de texto.")
    watermark.add_argument("input", type=Path)
    watermark.add_argument("--text", required=True)
    watermark.add_argument("-o", "--output", type=Path, required=True)
    watermark.add_argument("--pages", default=None)
    watermark.add_argument("--font-size", type=int, default=42)
    watermark.add_argument("--opacity", type=float, default=0.16)
    watermark.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0)

    protect = sub.add_parser("protect", help="Proteger PDF con AES-256 y bloquear permisos de edicion/copia/impresion.")
    protect.add_argument("input", type=Path)
    protect.add_argument("-o", "--output", type=Path, required=True)
    protect.add_argument("--password", required=True)
    protect.add_argument("--owner-password", default=None)

    metadata = sub.add_parser("metadata", help="Actualizar metadatos del PDF.")
    metadata.add_argument("input", type=Path)
    metadata.add_argument("-o", "--output", type=Path, required=True)
    metadata.add_argument("--title", default=None)
    metadata.add_argument("--author", default=None)
    metadata.add_argument("--subject", default=None)
    metadata.add_argument("--keywords", default=None)

    info_cmd = sub.add_parser("info", help="Ver informacion de un PDF.")
    info_cmd.add_argument("input", type=Path)

    sub.add_parser("menu", help="Abrir menu interactivo.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd or args.cmd == "menu":
        interactive()
        return 0

    banner()
    started_at = start_operation(f"Ejecutando accion: {args.cmd}", "El programa esta modificando o revisando tu PDF.")
    try:
        if args.cmd == "stamp":
            cmd_stamp(
                args.input, args.signature, args.output, args.number_corner,
                args.signature_corner, args.digits, args.reverse, args.start,
                args.font_size, args.signature_width, args.signature_height,
                args.signature_scale, args.signature_pages, args.preview,
                args.number_color, args.number_scale,
            )
        elif args.cmd == "preview":
            render_stamp_preview(
                args.input, args.output, args.signature, args.page, args.number_corner,
                args.signature_corner, args.reverse, args.start, args.digits,
                args.font_size, args.signature_width, args.signature_height,
                args.signature_scale, args.number_color, args.number_scale,
            )
        elif args.cmd == "merge":
            cmd_merge(args.inputs, args.output, args.folder, not args.no_recursive)
        elif args.cmd == "collect-pdfs":
            cmd_collect_pdfs(args.input_dir, args.output_dir, args.start, not args.no_recursive)
        elif args.cmd == "folder-stamp":
            cmd_folder_stamp(
                args.input_dir, args.signature, args.output, args.number_corner,
                args.signature_corner, args.digits, args.reverse, args.start,
                args.font_size, args.signature_width, args.signature_height,
                args.signature_scale, args.signature_pages, args.number_color,
                args.number_scale, not args.no_recursive, args.collect_dir,
                args.collect_start,
            )
        elif args.cmd == "split":
            cmd_split(args.input, args.output_dir, args.every)
        elif args.cmd == "extract":
            cmd_extract(parse_extract_specs(args.specs), args.output)
        elif args.cmd == "insert":
            cmd_insert(args.host, args.guest, args.after, args.pages, args.output)
        elif args.cmd == "number":
            cmd_number(args.input, args.output, args.corner, args.digits, args.reverse, args.start, args.font_size, args.x, args.y, args.color, args.number_scale)
        elif args.cmd == "sign":
            cmd_sign(args.input, args.signature, args.output, args.corner, args.width, args.height, args.scale, args.pages, args.x, args.y)
        elif args.cmd == "unlock":
            cmd_unlock(args.input, args.output, args.password, args.rebuild)
        elif args.cmd == "totxt":
            cmd_to_txt(args.input, args.output, args.ocr, args.lang)
        elif args.cmd == "rotate":
            cmd_rotate(args.input, args.output, args.degrees, args.pages)
        elif args.cmd == "delete-pages":
            cmd_delete(args.input, args.output, args.pages)
        elif args.cmd == "compress":
            cmd_compress(args.input, args.output)
        elif args.cmd == "extract-images":
            cmd_extract_images(args.input, args.output_dir)
        elif args.cmd == "pdf-to-images":
            cmd_pdf_to_images(args.input, args.output_dir, args.pages, args.dpi, args.format)
        elif args.cmd == "images-to-pdf":
            cmd_images_to_pdf(args.inputs, args.output)
        elif args.cmd in ("files-to-txt", "word-to-txt"):
            cmd_files_to_txt(args.sources, args.extensions, args.recursive, args.ocr, args.lang)
        elif args.cmd in ("convert-ai", "to-md", "ai-convert"):
            cmd_convert_ai(
                args.sources,
                backend=args.backend,
                formats=args.formats,
                extensions=args.extensions,
                recursive=args.recursive,
                use_llm=args.use_llm,
                output_dir=args.output_dir,
                ocr=args.ocr,
                lang=args.lang,
            )
        elif args.cmd == "watermark":
            cmd_watermark(args.input, args.output, args.text, args.pages, args.font_size, args.opacity, args.rotate)
        elif args.cmd == "protect":
            cmd_protect(args.input, args.output, args.password, args.owner_password)
        elif args.cmd == "metadata":
            cmd_metadata(args.input, args.output, args.title, args.author, args.subject, args.keywords)
        elif args.cmd == "info":
            cmd_info(args.input)
        finish_operation("Peticion terminada correctamente", started_at)
    except KeyboardInterrupt:
        warn("Cancelado.")
        return 130
    except Exception as exc:
        err(f"{type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
