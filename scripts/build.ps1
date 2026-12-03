# Builds the desktop app with PyInstaller (onedir) including ffmpeg.
param(
    [string]$Python = ".\.venv\Scripts\python.exe",
    [switch]$Console
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not (Test-Path $Python)) { throw "Python not found at $Python" }

    Write-Host "Installing PyInstaller..."
    & $Python -m pip install --quiet "pyinstaller>=6.6"

    $ffmpeg = Join-Path $root "vendor\ffmpeg\bin\ffmpeg.exe"
    if (-not (Test-Path $ffmpeg)) {
        throw "ffmpeg.exe not found at $ffmpeg. Run scripts\fetch-ffmpeg.ps1 first."
    }

    $mode = if ($Console) { @() } else { @("--windowed") }

    & $Python -m PyInstaller --noconfirm --clean --onedir --name ArtistCollector `
        --paths "src" --add-binary "$ffmpeg;." --collect-all yt_dlp `
        --hidden-import "PySide6.QtCore" --hidden-import "PySide6.QtGui" `
        --hidden-import "PySide6.QtWidgets" @mode "scripts\gui_entry.py"

    Write-Host ""
    Write-Host "Built: dist\ArtistCollector\ArtistCollector.exe"
} finally {
    Pop-Location
}
