<#
.SYNOPSIS
  Instalador de amaru_fo PDF Tool para Windows. No necesita administrador.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install.ps1
.EXAMPLE
  irm https://raw.githubusercontent.com/amarufo/amaru_fo_pdf_tool/main/install.ps1 | iex
#>
# Este archivo usa solo ASCII: Windows PowerShell 5.1 lee mal las tildes sin BOM.
param(
    [switch]$Yes,             # No preguntar: base + Markdown + OCR en espanol
    [switch]$Minimal,         # Solo la base
    [switch]$Docling,         # Incluir Docling (varios GB)
    [switch]$Marker,          # Incluir Marker (GPL-3, varios GB)
    [string[]]$Lang = @('spa'),
    [switch]$NoShortcut,      # No crear acceso directo en el Escritorio
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$ArchiveUrl = 'https://github.com/amarufo/amaru_fo_pdf_tool/archive/refs/heads/main.zip'
$AppDir = Join-Path $env:LOCALAPPDATA 'amaru-pdftool'
$Venv = Join-Path $AppDir 'venv'
$BinDir = Join-Path $AppDir 'bin'
$VenvPython = Join-Path $Venv 'Scripts\python.exe'
$VenvTool = Join-Path $Venv 'Scripts\pdftool.exe'
$Shortcut = Join-Path ([Environment]::GetFolderPath('Desktop')) 'amaru_fo PDF Tool.lnk'

function Write-Step([string]$Message) {
    Write-Host ''
    Write-Host "==> $Message" -ForegroundColor Cyan
}

# Los programas externos no lanzan excepciones: hay que revisar su codigo de salida.
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Fallo: $Program $($Arguments -join ' ') (codigo $LASTEXITCODE)"
    }
}

function Confirm-Choice([string]$Question, [bool]$Default) {
    if ($Yes -or $Minimal) { return $Default }
    $hint = if ($Default) { 'S/n' } else { 's/N' }
    $answer = (Read-Host "$Question [$hint]").Trim()
    if (-not $answer) { return $Default }
    return $answer -match '^[sSyY]'
}

function Find-Python {
    $ErrorActionPreference = 'Continue'
    $check = 'import sys; print(sys.executable) if sys.version_info >= (3, 10) else sys.exit(1)'
    $candidates = @(
        @('py', '-3'), @('python'), @('python3')
    )
    foreach ($candidate in $candidates) {
        if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
        $arguments = @($candidate | Select-Object -Skip 1) + @('-c', $check)
        try {
            $found = & $candidate[0] @arguments 2>$null | Select-Object -First 1
            if ($LASTEXITCODE -eq 0 -and $found) { return "$found".Trim() }
        } catch {
            continue
        }
    }
    return $null
}

# Se edita el registro sin expandir variables para no alterar las demas entradas del PATH.
function Set-UserPath([bool]$Add) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    try {
        $current = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
        $entries = @($current -split ';' | Where-Object { $_ -and $_ -ne $BinDir })
        if ($Add) { $entries += $BinDir }
        $updated = $entries -join ';'
        if ($updated -ne $current) { $key.SetValue('Path', $updated, 'ExpandString') }
    } finally {
        $key.Close()
    }
    # Cambiar una variable por esta via avisa a Windows de que el entorno cambio.
    $homeValue = if ($Add) { $AppDir } else { $null }
    [Environment]::SetEnvironmentVariable('AMARU_PDFTOOL_HOME', $homeValue, 'User')
}

if ($Uninstall) {
    if (Test-Path $AppDir) { Remove-Item $AppDir -Recurse -Force }
    if (Test-Path $Shortcut) { Remove-Item $Shortcut -Force }
    Set-UserPath $false
    Write-Step "Desinstalado. Tus preferencias siguen en $env:APPDATA\amaru-pdftool"
    return
}

$Workspace = Join-Path ([IO.Path]::GetTempPath()) ('pdftool_' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Workspace | Out-Null
try {
    Write-Step 'Buscando Python 3.10 o superior'
    $Python = Find-Python
    if (-not $Python -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        if (Confirm-Choice 'No se encontro Python. Instalarlo ahora con winget?' $true) {
            & winget install --id Python.Python.3.13 -e --scope user --accept-package-agreements --accept-source-agreements
            $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
            $Python = Find-Python
        }
    }
    if (-not $Python) {
        throw 'Instala Python 3.10 o superior desde https://www.python.org/downloads/ y vuelve a ejecutar el instalador.'
    }
    Write-Host $Python

    $Source = Join-Path $Workspace 'app'
    if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'src\amaru_pdftool\cli.py'))) {
        New-Item -ItemType Directory -Path $Source | Out-Null
        foreach ($item in 'pyproject.toml', 'README.md', 'src') {
            Copy-Item (Join-Path $PSScriptRoot $item) $Source -Recurse
        }
    } else {
        Write-Step 'Descargando la ultima version'
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
        $zip = Join-Path $Workspace 'app.zip'
        Invoke-WebRequest $ArchiveUrl -OutFile $zip -UseBasicParsing
        Expand-Archive $zip (Join-Path $Workspace 'zip')
        $Source = (Get-ChildItem (Join-Path $Workspace 'zip') -Directory | Select-Object -First 1).FullName
    }

    $extras = @()
    if (-not $Minimal -and (Confirm-Choice 'Incluir conversion a Markdown para IA (recomendado)?' $true)) { $extras += 'ai' }
    if ($Docling -or (Confirm-Choice 'Incluir Docling para escaneos complejos y Office (varios GB)?' $false)) { $extras += 'docling' }
    if ($Marker -or (Confirm-Choice 'Incluir Marker (licencia GPL-3, varios GB)?' $false)) { $extras += 'marker' }
    $package = if ($extras) { "$Source[$($extras -join ',')]" } else { $Source }

    Write-Step "Instalando en $AppDir"
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
    if (-not (Test-Path $VenvPython)) {
        Invoke-Checked $Python @('-m', 'venv', '--clear', $Venv)
    }
    Invoke-Checked $VenvPython @('-m', 'pip', 'install', '--quiet', '--upgrade', 'pip')
    Invoke-Checked $VenvPython @('-m', 'pip', 'install', '--upgrade', $package)
    Set-Content -Path (Join-Path $BinDir 'pdftool.cmd') -Encoding ASCII -Value '@"%~dp0..\venv\Scripts\pdftool.exe" %*'
    Set-UserPath $true

    if (-not $Minimal -and $Lang) {
        Write-Step "Descargando idiomas OCR: $($Lang -join ' ')"
        & $VenvTool ocr-lang @Lang
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Puedes repetirlo despues con: pdftool ocr-lang $($Lang -join ' ')"
        }
    }

    if (-not $NoShortcut) {
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($Shortcut)
        $link.TargetPath = $VenvTool
        $link.WorkingDirectory = [Environment]::GetFolderPath('MyDocuments')
        $link.Description = 'Herramientas para PDF en la terminal'
        $link.Save()
    }

    Write-Step 'Comprobando la instalacion'
    Invoke-Checked $VenvTool @('doctor')

    $old = Join-Path $env:LOCALAPPDATA 'AmaruFoPdfTool'
    if (Test-Path $old) { Write-Warning "La version anterior sigue en $old. Ya puedes borrar esa carpeta." }
    Write-Step 'Listo. Abre una terminal nueva y escribe: pdftool'
} finally {
    Remove-Item $Workspace -Recurse -Force -ErrorAction SilentlyContinue
}
