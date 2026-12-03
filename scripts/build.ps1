# Builds the desktop app with PyInstaller (onedir) including ffmpeg and a yt-dlp helper.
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
    if ($LASTEXITCODE -ne 0) { throw "Could not install PyInstaller" }

    $ffmpeg = Join-Path $root "vendor\ffmpeg\bin\ffmpeg.exe"
    if (-not (Test-Path $ffmpeg)) {
        throw "ffmpeg.exe not found at $ffmpeg. Run scripts\fetch-ffmpeg.ps1 first."
    }

    Write-Host "Building the yt-dlp helper executable..."
    $ytArguments = @(
        "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir", "--console",
        "--name", "yt-dlp",
        "--collect-all", "yt_dlp",
        "--hidden-import", "yt_dlp_ejs",
        "--collect-all", "curl_cffi",
        "scripts\ytdlp_entry.py"
    )
    & $Python @ytArguments
    if ($LASTEXITCODE -ne 0) { throw "yt-dlp helper build failed" }

    Write-Host "Building Artist Collector..."
    $src = Join-Path $root "src"
    $icon = Join-Path $root "assets\icon.ico"
    $versionFile = Join-Path $root "assets\version_info.txt"
    $entry = Join-Path $root "scripts\gui_entry.py"

    $arguments = @(
        "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir",
        "--name", "ArtistCollector",
        "--paths", $src,
        "--add-binary", "$ffmpeg;.",
        "--icon", $icon,
        "--add-data", "$icon;.",
        "--version-file", $versionFile,
        "--hidden-import", "PySide6.QtCore",
        "--hidden-import", "PySide6.QtGui",
        "--hidden-import", "PySide6.QtWidgets"
    )
    if (-not $Console) { $arguments += "--windowed" }
    $arguments += $entry

    & $Python @arguments
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

    $helperTarget = Join-Path $root "dist\ArtistCollector\ytdlp"
    if (Test-Path $helperTarget) { Remove-Item $helperTarget -Recurse -Force }
    Copy-Item (Join-Path $root "dist\yt-dlp") $helperTarget -Recurse

    Write-Host ""
    Write-Host "Built: dist\ArtistCollector\ArtistCollector.exe"
} finally {
    Pop-Location
}
