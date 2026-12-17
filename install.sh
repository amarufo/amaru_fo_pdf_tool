#!/usr/bin/env bash
# Instalador de amaru_fo PDF Tool para Linux (y macOS). No usa sudo.
#   ./install.sh
#   curl -fsSL https://raw.githubusercontent.com/amarufo/amaru_fo_pdf_tool/main/install.sh | bash
# Con 'source' el script corre dentro de tu terminal y sus 'exit' la cierran: se avisa y se sale sin cerrarla.
if (return 0 2>/dev/null); then
    printf '\033[1;31mx\033[0m No uses "source install.sh". Ejecútalo con: ./install.sh\n' >&2
    return 1
fi
set -euo pipefail

ARCHIVE_URL="https://github.com/amarufo/amaru_fo_pdf_tool/archive/refs/heads/main.tar.gz"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/amaru-pdftool"
VENV="$APP_DIR/venv"
BIN_DIR="$HOME/.local/bin"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/amaru-pdftool.desktop"

ai=""
docling=""
marker=""
languages="spa"
assume_yes=0

usage() {
    cat <<'TEXT'
Uso: ./install.sh [opciones]

  -y, --yes          no preguntar: instala base + Markdown + OCR en español
      --minimal      solo la base, sin Markdown ni OCR
      --ai           incluir Markdown para IA (pymupdf4llm)
      --docling      incluir Docling (pesado: varios GB)
      --marker       incluir Marker (GPL-3, pesado: varios GB)
      --lang "L..."  idiomas OCR, por ejemplo "spa eng"
      --uninstall    desinstalar
  -h, --help         esta ayuda
TEXT
}

say() { printf '\n\033[1;36m==>\033[0m %s\n' "$1"; }
warn() { printf '\033[1;33m!\033[0m %s\n' "$1" >&2; }
die() {
    printf '\033[1;31mx\033[0m %s\n' "$1" >&2
    exit 1
}

# Pregunta en la terminal incluso con 'curl | bash'; sin terminal usa el valor por defecto.
confirm() {
    local question="$1" default="$2" answer="" hint="s/N"
    [[ "$default" == "s" ]] && hint="S/n"
    if [[ "$assume_yes" == 0 ]] && { : </dev/tty; } 2>/dev/null; then
        printf '%s [%s] ' "$question" "$hint" >/dev/tty
        read -r answer </dev/tty || answer=""
    fi
    answer="${answer:-$default}"
    [[ "$answer" == [sSyY]* ]]
}

uninstall() {
    rm -rf -- "$APP_DIR"
    if [[ -L "$BIN_DIR/pdftool" && "$(readlink "$BIN_DIR/pdftool")" == "$VENV/"* ]]; then
        rm -f -- "$BIN_DIR/pdftool"
    fi
    rm -f -- "$DESKTOP_FILE"
    say "Desinstalado. Tus preferencias siguen en ${XDG_CONFIG_HOME:-$HOME/.config}/amaru-pdftool"
}

while (($#)); do
    case "$1" in
        -y | --yes) assume_yes=1 ;;
        --minimal) ai=0 docling=0 marker=0 languages="" assume_yes=1 ;;
        --ai) ai=1 ;;
        --docling) docling=1 ;;
        --marker) marker=1 ;;
        --lang)
            [[ $# -ge 2 ]] || die "Falta el idioma después de --lang"
            languages="$2"
            shift
            ;;
        --uninstall)
            uninstall
            exit 0
            ;;
        -h | --help)
            usage
            exit 0
            ;;
        *) die "Opción desconocida: $1 (mira --help)" ;;
    esac
    shift
done

say "Buscando Python 3.10 o superior"
python=""
for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        python="$(command -v "$candidate")"
        break
    fi
done
[[ -n "$python" ]] || die "Instala Python 3.10 o superior. Debian/Ubuntu: sudo apt install python3 python3-venv"
"$python" -c 'import ensurepip, venv' 2>/dev/null ||
    die "A Python le falta el módulo venv. Debian/Ubuntu: sudo apt install python3-venv"
echo "$python"

workspace="$(mktemp -d)"
trap 'rm -rf -- "$workspace"' EXIT
source_dir=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
    source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
mkdir "$workspace/app"
if [[ -n "$source_dir" && -f "$source_dir/src/amaru_pdftool/cli.py" ]]; then
    # Se compila desde una copia para no dejar archivos temporales en el repositorio.
    cp -R "$source_dir/pyproject.toml" "$source_dir/README.md" "$source_dir/src" "$workspace/app/"
else
    say "Descargando la última versión"
    command -v curl >/dev/null 2>&1 || die "Hace falta curl para descargar"
    curl -fsSL "$ARCHIVE_URL" -o "$workspace/app.tar.gz" || die "No se pudo descargar $ARCHIVE_URL"
    tar -xzf "$workspace/app.tar.gz" -C "$workspace/app" --strip-components=1
fi

if [[ -z "$ai" ]]; then
    confirm "¿Incluir conversión a Markdown para IA (recomendado)?" s && ai=1 || ai=0
fi
if [[ -z "$docling" ]]; then
    confirm "¿Incluir Docling para escaneos complejos y Office (varios GB)?" n && docling=1 || docling=0
fi
if [[ -z "$marker" ]]; then
    confirm "¿Incluir Marker (licencia GPL-3, varios GB)?" n && marker=1 || marker=0
fi
extras=()
[[ "$ai" == 1 ]] && extras+=(ai)
[[ "$docling" == 1 ]] && extras+=(docling)
[[ "$marker" == 1 ]] && extras+=(marker)
joined="$(IFS=,; echo "${extras[*]-}")"

say "Instalando en $APP_DIR"
mkdir -p "$APP_DIR" "$BIN_DIR"
# Si se actualizó el Python del sistema, el entorno anterior deja de funcionar: se recrea.
if ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
    "$python" -m venv --clear "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --upgrade "$workspace/app${joined:+[$joined]}"

if [[ -e "$BIN_DIR/pdftool" && ! -L "$BIN_DIR/pdftool" ]]; then
    warn "Ya existe otro programa en $BIN_DIR/pdftool; no se reemplazó. Usa $VENV/bin/pdftool"
else
    ln -sfn "$VENV/bin/pdftool" "$BIN_DIR/pdftool"
fi

if [[ -n "$languages" ]]; then
    say "Descargando idiomas OCR: $languages"
    # shellcheck disable=SC2086  # varios idiomas separados por espacios
    "$VENV/bin/pdftool" ocr-lang $languages || warn "Puedes repetirlo después con: pdftool ocr-lang $languages"
fi

if [[ "$(uname -s)" == "Linux" ]]; then
    mkdir -p "$(dirname "$DESKTOP_FILE")"
    cat >"$DESKTOP_FILE" <<DESKTOP
[Desktop Entry]
Type=Application
Name=amaru_fo PDF Tool
Comment=Herramientas para PDF en la terminal
Exec="$VENV/bin/pdftool"
Terminal=true
Categories=Office;
DESKTOP
fi

say "Comprobando la instalación"
"$VENV/bin/pdftool" doctor

if [[ ":$PATH:" == *":$BIN_DIR:"* ]]; then
    say "Listo. Escribe: pdftool"
else
    say "Listo. Agrega esta línea a tu ~/.bashrc o ~/.zshrc y abre otra terminal:"
    # shellcheck disable=SC2016  # $PATH debe quedar literal
    printf '  export PATH="%s:$PATH"\n' "$BIN_DIR"
fi
