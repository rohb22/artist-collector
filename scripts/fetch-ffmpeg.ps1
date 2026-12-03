# Downloads a portable ffmpeg build into vendor\ffmpeg\bin for packaging.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "vendor\ffmpeg"
$zip = Join-Path $env:TEMP "ffmpeg-release-essentials.zip"

Write-Host "Downloading ffmpeg essentials build..."
Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $zip

Write-Host "Extracting..."
Expand-Archive -Path $zip -DestinationPath $dest -Force

$exe = Get-ChildItem $dest -Recurse -Filter ffmpeg.exe | Select-Object -First 1
if (-not $exe) { throw "ffmpeg.exe not found in the downloaded archive" }

$bin = Join-Path $dest "bin"
New-Item -ItemType Directory -Force $bin | Out-Null
Copy-Item $exe.FullName (Join-Path $bin "ffmpeg.exe") -Force

$probe = Get-ChildItem $exe.Directory -Filter ffprobe.exe | Select-Object -First 1
if ($probe) { Copy-Item $probe.FullName (Join-Path $bin "ffprobe.exe") -Force }

Write-Host "ffmpeg ready at $bin"
