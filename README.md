# amaru_fo PDF Tool

Herramientas para trabajar con PDFs desde la terminal, en español, para Linux y Windows: foliar y firmar expedientes,
unir, dividir, censurar datos, reconocer texto (OCR) y convertir documentos a Markdown para IA.

Todo se procesa en tu equipo; tus documentos no se suben a ningún servicio.

![Menú de pdftool](docs/menu.svg)

## Instalación

No hace falta ser administrador. Necesitas Python 3.10 o superior (en Windows, el instalador puede instalarlo).

**Linux**

```bash
curl -fsSL https://raw.githubusercontent.com/amarufo/amaru_fo_pdf_tool/main/install.sh | bash
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/amarufo/amaru_fo_pdf_tool/main/install.ps1 | iex
```

Si ya descargaste el repositorio:

```bash
./install.sh                                              # Linux
powershell -ExecutionPolicy Bypass -File install.ps1      # Windows
```

| Linux              | Windows         | Efecto                                        |
| ------------------ | --------------- | --------------------------------------------- |
| `--yes`            | `-Yes`          | No preguntar: base, Markdown y OCR en español |
| `--minimal`        | `-Minimal`      | Solo la base                                  |
| `--docling`        | `-Docling`      | Agregar Docling (varios GB)                   |
| `--marker`         | `-Marker`       | Agregar Marker (GPL-3, varios GB)             |
| `--lang "spa eng"` | `-Lang spa,eng` | Idiomas OCR                                   |
| `--uninstall`      | `-Uninstall`    | Desinstalar                                   |

Repite la instalación para actualizar. Para revisar el estado: `pdftool doctor`.

## Uso

```bash
pdftool                                   # menú interactivo
pdftool merge caratula.pdf anexos/        # una herramienta directa
pdftool merge --help                      # opciones y ejemplo
pdftool organizar unir                    # ver una rama del catálogo
pdftool list firma                        # buscar herramientas
```

En el menú puedes escribir un número, el nombre de la herramienta o una palabra para buscarla. Al pedir un archivo
muestra los de tu carpeta de trabajo; también puedes arrastrarlo a la terminal. `<` vuelve atrás.

### Ejemplos

```bash
# Expediente completo: unir una carpeta, foliar de atrás hacia adelante y firmar
pdftool folder-stamp expediente/ --signature firma.png --reverse -o final.pdf

# Censurar DNI y correos de forma definitiva
pdftool redact acta.pdf --preset dni,email

# Escaneo a PDF buscable, y documentos a Markdown
pdftool ocr-pdf escaneo.pdf
pdftool convert-ai documentos/ --recursive --formats md

# Aplicar una herramienta a todos los PDFs de una carpeta
pdftool batch compress escaneos/ -o livianos/ --level media

# Para scripts
pdftool --json info documento.pdf
```

### Páginas y posiciones

- **Páginas**: `1,3,5` · `2-7` · `-5` · `10-` · `5-1` (inverso) · `pares` · `impares` · `fin` · `todas`
- **Posiciones**: cuadrícula de `r1c1` (arriba izquierda) a `r5c5` (abajo derecha), o `tl tc tr c bl bc br`

### Carpetas de trabajo

Sin `-o`, el resultado se guarda junto al original con un nombre nuevo, sin sobrescribir nada. Si indicas `-o`, ese
archivo sí se reemplaza. `convert-ai`, `files-to-txt` y `office-to-pdf` usan el nombre del original y actualizan el
resultado anterior.

```bash
pdftool config set workdir ~/Expedientes         # dónde buscar los archivos
pdftool config set output_dir ~/PDFs-listos      # dónde guardar los resultados
pdftool config                                   # ver la configuración
```

También con `PDFTOOL_WORKDIR`, `PDFTOOL_OUTPUT_DIR` y `PDFTOOL_LANG`. Para no escribir la clave de `protect` en el
comando, omítela (la pide oculta) o usa `PDFTOOL_PASSWORD`.

## Herramientas

El catálogo tiene tres niveles: categoría, grupo y herramienta.

### Foliar y firmar (`foliar`)

| Grupo         | Herramienta    | Para qué sirve                             |
| ------------- | -------------- | ------------------------------------------ |
| Numeración    | `number`       | Numerar (foliar) páginas                   |
| Firma         | `sign`         | Insertar firma o sello en un PDF           |
|               | `sign-folder`  | Firmar todos los PDFs de una carpeta       |
| Folio + firma | `stamp`        | Numerar y firmar en una sola acción        |
|               | `folder-stamp` | Unir una carpeta, foliar y firmar          |
|               | `preview`      | Muestra PNG de cómo quedarán folio y firma |

### Organizar páginas (`organizar`)

| Grupo             | Herramienta       | Para qué sirve                                             |
| ----------------- | ----------------- | ---------------------------------------------------------- |
| Unir              | `merge`           | Unir varios PDFs o una carpeta completa                    |
|                   | `interleave`      | Intercalar dos PDFs (anversos y reversos escaneados)       |
|                   | `insert`          | Insertar un PDF dentro de otro                             |
|                   | `collect-pdfs`    | Copiar los PDFs de una carpeta con prefijo numérico        |
| Dividir           | `split`           | Dividir cada N páginas o por rangos                        |
|                   | `split-bookmarks` | Dividir por marcadores (capítulos)                         |
|                   | `split-size`      | Dividir en partes con peso máximo (correo, mesa de partes) |
|                   | `extract`         | Extraer o reordenar páginas de uno o varios PDFs           |
| Ordenar y depurar | `reverse`         | Invertir el orden de las páginas                           |
|                   | `delete-pages`    | Eliminar páginas                                           |
|                   | `remove-blank`    | Detectar y eliminar páginas en blanco                      |
|                   | `insert-blank`    | Insertar páginas en blanco                                 |

### Editar y maquetar (`editar`)

| Grupo      | Herramienta     | Para qué sirve                                       |
| ---------- | --------------- | ---------------------------------------------------- |
| Página     | `rotate`        | Rotar páginas                                        |
|            | `crop`          | Recortar márgenes (en mm o automático)               |
|            | `resize`        | Normalizar el tamaño de papel (A4, carta, oficio...) |
|            | `nup`           | Varias páginas por hoja (2, 4, 6, 8, 9 o 16)         |
|            | `booklet`       | Folleto para imprimir a doble cara y doblar          |
| Marcas     | `watermark`     | Marca de agua de texto a cualquier ángulo            |
|            | `stamp-image`   | Colocar un logo o sello en las páginas               |
|            | `header-footer` | Encabezado o pie con número, total, fecha o archivo  |
|            | `highlight`     | Resaltar todas las apariciones de un texto           |
| Estructura | `metadata`      | Editar título, autor, asunto y palabras clave        |
|            | `toc`           | Ver o exportar los marcadores (índice)               |
|            | `toc-set`       | Crear marcadores desde un archivo de texto           |
|            | `flatten`       | Aplanar formularios y anotaciones (quedan fijos)     |

### Convertir (`convertir`)

| Grupo     | Herramienta      | Para qué sirve                                        |
| --------- | ---------------- | ----------------------------------------------------- |
| Desde PDF | `totxt`          | PDF a texto, con OCR automático en páginas escaneadas |
|           | `files-to-txt`   | Word y PDF a texto, por archivos o carpetas           |
|           | `pdf-to-images`  | Páginas a imágenes PNG, JPG o SVG                     |
|           | `extract-images` | Extraer las imágenes incrustadas                      |
|           | `extract-tables` | Tablas a CSV (compatible con Excel)                   |
| Hacia PDF | `images-to-pdf`  | Crear un PDF desde imágenes                           |
|           | `text-to-pdf`    | TXT, Markdown o HTML a PDF                            |
|           | `office-to-pdf`  | Word, Excel, PowerPoint u ODF a PDF (usa LibreOffice) |
| OCR e IA  | `ocr-pdf`        | Volver buscable un PDF escaneado                      |
|           | `convert-ai`     | Documentos a Markdown/JSON para IA                    |

### Seguridad y privacidad (`seguridad`)

| Grupo      | Herramienta           | Para qué sirve                                                |
| ---------- | --------------------- | ------------------------------------------------------------- |
| Acceso     | `protect`             | Proteger con contraseña (AES-256)                             |
|            | `unlock`              | Quitar contraseña o reconstruir un PDF restringido            |
| Privacidad | `redact`              | Censurar texto de forma definitiva (DNI, correos, nombres...) |
|            | `sanitize`            | Eliminar metadatos, scripts, adjuntos y datos ocultos         |
| Adjuntos   | `attach`              | Adjuntar archivos dentro del PDF                              |
|            | `extract-attachments` | Extraer los archivos adjuntos                                 |

### Optimizar y reparar (`optimizar`)

| Grupo        | Herramienta | Para qué sirve                                            |
| ------------ | ----------- | --------------------------------------------------------- |
| Peso y color | `compress`  | Reducir el peso del PDF                                   |
|              | `grayscale` | Convertir a escala de grises                              |
|              | `rasterize` | Convertir cada página en imagen (no editable ni copiable) |
| Reparación   | `repair`    | Reparar un PDF dañado                                     |

### Analizar (`analizar`)

| Grupo       | Herramienta | Para qué sirve                        |
| ----------- | ----------- | ------------------------------------- |
| Inspección  | `info`      | Resumen completo del PDF              |
|             | `fonts`     | Fuentes usadas y si están incrustadas |
|             | `links`     | Listar enlaces web e internos         |
| Búsqueda    | `search`    | Buscar texto y ver el contexto        |
|             | `compare`   | Comparar dos versiones de un PDF      |
| Formularios | `form-list` | Ver los campos de un formulario       |
|             | `form-fill` | Rellenar un formulario                |

## Límites que conviene conocer

- **`redact`** elimina el texto y los píxeles de la zona censurada. En escaneos depende del OCR, que puede leer mal un
  dato y dejarlo visible: revisa siempre el resultado.
- **`crop`** solo oculta los márgenes; no borra su contenido.
- **`sign`** inserta la imagen de una firma. No es una firma digital con certificado.
- **`unlock`** necesita la contraseña si el PDF la pide para abrirse.
- **`office-to-pdf`** requiere [LibreOffice](https://www.libreoffice.org).

## Motores de `convert-ai`

| Motor         | Cuándo conviene                     | Peso      |
| ------------- | ----------------------------------- | --------- |
| `pymupdf4llm` | PDFs digitales; rápido              | Ligero    |
| `docling`     | Escaneos, tablas complejas y Office | Varios GB |
| `marker`      | PDFs científicos; licencia GPL-3    | Varios GB |

`auto` elige por archivo entre los instalados.

## Desarrollo

```bash
python -m venv .venv && .venv/bin/pip install -e ".[ai,dev]"
.venv/bin/pytest
.venv/bin/ruff check .
```

```text
src/amaru_pdftool/
  registry.py     catálogo declarativo: categorías, grupos y parámetros
  cli.py          línea de comandos generada desde el catálogo
  menu.py         menú interactivo generado desde el catálogo
  runner.py       valida entradas y calcula salidas
  core/           documentos, páginas, posiciones y rutas
  engines/        OCR, LibreOffice y motores IA
  tools/          una función por herramienta, un archivo por categoría
  ui/             consola, preguntas y vistas
```

Para agregar una herramienta basta una función con `@tool(...)` en `tools/`: aparece sola en la CLI, el menú y la ayuda.

## Cambios en la versión 3

- Los comandos y opciones de la versión 2 siguen funcionando, incluido `python pdftool.py ...`.
- 33 herramientas nuevas, `-o` opcional, proceso por lotes y salida JSON.
- El OCR ya no necesita instalar Tesseract, `pytesseract` ni `pikepdf`.
- Se conservan el título y el autor de tus PDFs; antes se reemplazaban por la URL del proyecto.

## Licencias de terceros

PyMuPDF y pymupdf4llm: AGPL-3 o comercial. Docling: MIT. Marker: GPL-3. Rich y markdown-it-py: MIT.

---

Creado por [amaru_fo](https://amarufo.github.io/PAGE-AIP/) · [GitHub](https://github.com/amarufo) · amaruf9523@gmail.com
