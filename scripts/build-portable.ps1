# Builds the single-file portable GUI executable (PyInstaller onefile).
# The runtime (yt-dlp + ffmpeg) is downloaded on first launch, so this exe
# stays small and can be copied anywhere on its own.
param(
    [string]$Python = ".\.venv\Scripts\python.exe"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not (Test-Path $Python)) { throw "Python not found at $Python" }

    Write-Host "Installing PyInstaller..."
    & $Python -m pip install --quiet "pyinstaller>=6.6"
    if ($LASTEXITCODE -ne 0) { throw "Could not install PyInstaller" }

    New-Item -ItemType Directory -Force "dist\portable" | Out-Null
    New-Item -ItemType Directory -Force "build\portable" | Out-Null

    $src = Join-Path $root "src"
    $icon = Join-Path $root "assets\icon.ico"
    $versionFile = Join-Path $root "assets\version_info.txt"
    $entry = Join-Path $root "scripts\gui_entry.py"

    $arguments = @(
        "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "ArtistCollector",
        "--paths", $src,
        "--icon", $icon,
        "--add-data", "$icon;.",
        "--version-file", $versionFile,
        "--hidden-import", "PySide6.QtCore",
        "--hidden-import", "PySide6.QtGui",
        "--hidden-import", "PySide6.QtWidgets",
        "--distpath", "dist\portable",
        "--workpath", "build\portable",
        "--specpath", "build\portable",
        $entry
    )
    & $Python @arguments
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

    $exe = Join-Path $root "dist\portable\ArtistCollector.exe"
    if (-not (Test-Path $exe)) { throw "Portable exe was not produced" }
    $size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host ""
    Write-Host "Built: dist\portable\ArtistCollector.exe ($size MB)"
} finally {
    Pop-Location
}
