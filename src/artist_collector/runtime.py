from __future__ import annotations

import os
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

APP_NAME = "ArtistCollector"
YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
USER_AGENT = "ArtistCollector/0.1 ( https://github.com/artist-collector )"

# label, bytes downloaded, total bytes (0 when unknown)
ProgressCallback = Callable[[str, int, int], None]


def data_dir() -> Path:
    override = os.environ.get("ARTIST_COLLECTOR_DATA")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / APP_NAME if base else Path.home() / ".local" / "share" / APP_NAME


def runtime_dir() -> Path:
    return data_dir() / "runtime"


def runtime_ytdlp() -> Path:
    return runtime_dir() / "yt-dlp.exe"


def runtime_ffmpeg() -> Path:
    return runtime_dir() / "ffmpeg.exe"


def runtime_ready() -> bool:
    return runtime_ytdlp().is_file() and runtime_ffmpeg().is_file()


def ensure_runtime(progress: ProgressCallback | None = None, force: bool = False) -> None:
    """Download the one-time runtime (yt-dlp + ffmpeg) into the user data dir."""
    target = runtime_dir()
    target.mkdir(parents=True, exist_ok=True)
    if force or not runtime_ytdlp().is_file():
        _download_file(YTDLP_URL, runtime_ytdlp(), "yt-dlp", progress)
    if force or not runtime_ffmpeg().is_file():
        _install_ffmpeg(progress)


def _download_file(
    url: str,
    destination: Path,
    label: str,
    progress: ProgressCallback | None = None,
) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    partial = destination.with_name(destination.name + ".part")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            with partial.open("wb") as handle:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if progress is not None:
                        progress(label, done, total)
        partial.replace(destination)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RuntimeError(f"Could not download {label}: {exc}") from exc
    finally:
        partial.unlink(missing_ok=True)


def _install_ffmpeg(progress: ProgressCallback | None = None) -> None:
    target = runtime_dir()
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="artist-collector-") as tmpdir:
        archive = Path(tmpdir) / "ffmpeg.zip"
        _download_file(FFMPEG_URL, archive, "ffmpeg", progress)
        _extract_ffmpeg(archive, target)


def _extract_ffmpeg(archive: Path, destination: Path) -> None:
    extracted = 0
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.namelist():
            name = member.replace("\\", "/")
            if name.endswith("/bin/ffmpeg.exe") or name == "bin/ffmpeg.exe":
                _extract_member(bundle, member, destination / "ffmpeg.exe")
                extracted += 1
            elif name.endswith("/bin/ffprobe.exe") or name == "bin/ffprobe.exe":
                _extract_member(bundle, member, destination / "ffprobe.exe")
    if extracted == 0 or not (destination / "ffmpeg.exe").is_file():
        raise RuntimeError("The downloaded ffmpeg archive did not contain ffmpeg.exe")


def _extract_member(bundle: zipfile.ZipFile, member: str, target: Path) -> None:
    with bundle.open(member) as source, target.open("wb") as output:
        shutil.copyfileobj(source, output)
