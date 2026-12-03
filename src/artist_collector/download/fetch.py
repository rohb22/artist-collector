from __future__ import annotations

import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from mutagen.id3 import APIC, ID3, TALB, TDRC, TIT2, TPE1

from ..models import CanonicalSong, FailureReason
from ..runtime import runtime_ffmpeg, runtime_ytdlp
from .search import Candidate, youtube_video_id

logger = logging.getLogger(__name__)

_COVER_URL = "https://coverartarchive.org/release-group/{rg_id}/front-500"
_TAG_UA = {"User-Agent": "ArtistCollector/0.1 ( https://github.com/artist-collector )"}
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class DownloadError(Exception):
    def __init__(self, reason: FailureReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def find_ffmpeg() -> Path | None:
    """Locate ffmpeg: env override, bundled app dir (PyInstaller), then PATH."""
    override = os.environ.get("ARTIST_COLLECTOR_FFMPEG")
    if override:
        candidate = Path(override)
        if candidate.is_file():
            return candidate
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        bundled = Path(bundle_root) / "ffmpeg.exe"
        if bundled.is_file():
            return bundled
    portable = runtime_ffmpeg()
    if portable.is_file():
        return portable
    located = shutil.which("ffmpeg")
    return Path(located) if located else None


def js_runtime_available() -> bool:
    """True when yt-dlp can solve YouTube's JS challenges (EJS module or Deno)."""
    if shutil.which("deno"):
        return True
    return importlib.util.find_spec("yt_dlp_ejs") is not None


def js_runtime_warning() -> str | None:
    """Developer-facing warning; packaged builds bundle the runtime in the helper."""
    if getattr(sys, "frozen", False) or js_runtime_available():
        return None
    return (
        "The YouTube JS challenge runtime is missing. Install the default yt-dlp extras:"
        ' pip install -U "yt-dlp[default]"'
    )


class Downloader:
    """Search + download via yt-dlp subprocesses (never in-process, always isolated)."""

    def __init__(
        self,
        python: str | None = None,
        search_timeout_s: int = 120,
        cookies_from_browser: str = "",
        cookies_file: str = "",
    ) -> None:
        self._python = python or sys.executable
        self._search_timeout = search_timeout_s
        self._cookies_from_browser = cookies_from_browser.strip()
        self._cookies_file = cookies_file.strip()

    def _cookie_args(self) -> list[str]:
        args: list[str] = []
        if self._cookies_from_browser:
            args += ["--cookies-from-browser", self._cookies_from_browser]
        if self._cookies_file:
            args += ["--cookies", self._cookies_file]
        return args

    def _ytdlp_command(self) -> list[str]:
        """Command prefix for yt-dlp: python module in dev, bundled helper when frozen."""
        if not getattr(sys, "frozen", False):
            return [self._python, "-m", "yt_dlp"]
        base = Path(sys.executable).parent
        candidates = [
            base / "ytdlp" / "yt-dlp.exe",
            base / "yt-dlp.exe",
            runtime_ytdlp(),
        ]
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "yt-dlp.exe")
        for candidate in candidates:
            if candidate.is_file():
                return [str(candidate)]
        raise DownloadError(
            FailureReason.UNAVAILABLE,
            "The bundled yt-dlp helper is missing. Reinstall Artist Collector.",
        )

    def search(self, artist: str, title: str, depth: int = 5) -> list[Candidate]:
        return self.search_text(f"{artist} {title} audio", depth)

    def search_text(self, text: str, depth: int = 5) -> list[Candidate]:
        """Free-text YouTube search (used by the manual "add song" flow)."""
        query = f"ytsearch{depth}:{text}"
        cmd = [
            *self._ytdlp_command(),
            query,
            "--flat-playlist",
            "--dump-single-json",
            "--no-warnings",
            "--ignore-errors",
            *self._cookie_args(),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._search_timeout,
                creationflags=_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DownloadError(FailureReason.NETWORK, f"search failed: {exc}") from exc

        if proc.returncode != 0 and not proc.stdout.strip():
            message = (proc.stderr or "").strip()[-500:] or "yt-dlp search failed"
            raise DownloadError(FailureReason.NETWORK, message)

        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise DownloadError(FailureReason.NETWORK, "yt-dlp returned invalid JSON") from exc

        candidates: list[Candidate] = []
        for entry in payload.get("entries") or []:
            candidate = _candidate_from_entry(entry)
            if candidate is not None:
                candidates.append(candidate)
        return candidates

    def video_info(self, reference: str) -> Candidate:
        """Resolve a YouTube URL/id to metadata (manual add-to-cart flow)."""
        video_id = youtube_video_id(reference)
        if video_id is None:
            raise DownloadError(
                FailureReason.UNAVAILABLE, f"Not a YouTube video reference: {reference}"
            )
        url = f"https://www.youtube.com/watch?v={video_id}"
        cmd = [
            *self._ytdlp_command(),
            "--no-playlist",
            "--skip-download",
            "--dump-single-json",
            "--no-warnings",
            *self._cookie_args(),
            url,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._search_timeout,
                creationflags=_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DownloadError(FailureReason.NETWORK, f"video lookup failed: {exc}") from exc
        if proc.returncode != 0:
            raise DownloadError(_classify_error(proc.stderr), _tail(proc.stderr))
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise DownloadError(
                FailureReason.NETWORK, "yt-dlp returned invalid JSON"
            ) from exc
        candidate = _candidate_from_entry(payload)
        if candidate is None:
            raise DownloadError(FailureReason.UNAVAILABLE, "No video information found")
        return candidate

    def download(
        self,
        candidate: Candidate,
        destination: Path,
        artist_name: str,
        song: CanonicalSong,
    ) -> Path:
        ffmpeg = find_ffmpeg()
        if ffmpeg is None:
            raise DownloadError(
                FailureReason.CONVERT_ERROR, "ffmpeg is not installed or not on PATH"
            )

        destination.parent.mkdir(parents=True, exist_ok=True)
        template = str(destination.parent / f"{destination.stem}.%(ext)s")
        url = f"https://www.youtube.com/watch?v={candidate.video_id}"
        cmd = [
            *self._ytdlp_command(),
            "--no-playlist",
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "--ffmpeg-location",
            str(ffmpeg),
            "--embed-metadata",
            "--embed-thumbnail",
            "--no-warnings",
            "-o",
            template,
            *self._cookie_args(),
            url,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                creationflags=_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DownloadError(FailureReason.NETWORK, f"download failed: {exc}") from exc

        if proc.returncode != 0:
            reason = _classify_error(proc.stderr)
            if reason is FailureReason.BOT_CHECK:
                warning = js_runtime_warning()
                hint = (
                    warning
                    if warning
                    else "Retry with --cookies-from-browser edge (or chrome/firefox),"
                    " or pass a cookies.txt file with --cookies."
                )
                raise DownloadError(
                    reason, f"YouTube asked to verify this client (bot check). {hint}"
                )
            raise DownloadError(reason, _tail(proc.stderr))

        target = destination.with_suffix(".mp3")
        if not target.exists():
            raise DownloadError(
                FailureReason.CONVERT_ERROR, "downloaded file is missing after conversion"
            )
        if target.stat().st_size < 100_000:
            raise DownloadError(
                FailureReason.CONVERT_ERROR, "downloaded file is suspiciously small"
            )

        try:
            _apply_tags(target, artist_name, song)
        except Exception as exc:  # tagging issues must not lose a good download
            logger.warning("Could not tag %s: %s", target.name, exc)
        return target


def _tail(text: str, limit: int = 800) -> str:
    return (text or "").strip()[-limit:]


def _candidate_from_entry(entry: Any) -> Candidate | None:
    if not isinstance(entry, dict):
        return None
    video_id = entry.get("id")
    if not video_id:
        return None
    duration = entry.get("duration")
    return Candidate(
        video_id=str(video_id),
        title=str(entry.get("title") or ""),
        duration_s=round(float(duration)) if duration else None,
        channel=str(entry.get("channel") or entry.get("uploader") or ""),
        view_count=int(entry["view_count"]) if entry.get("view_count") else None,
    )


def _classify_error(stderr: str) -> FailureReason:
    text = (stderr or "").lower()
    if "sign in to confirm" in text or "not a bot" in text:
        return FailureReason.BOT_CHECK
    if "ffmpeg" in text or "postprocessing" in text or "conversion" in text:
        return FailureReason.CONVERT_ERROR
    if "age" in text and ("restrict" in text or "confirm" in text):
        return FailureReason.AGE_RESTRICTED
    if "country" in text or "geo" in text:
        return FailureReason.GEOBLOCKED
    if any(word in text for word in ("unavailable", "private", "removed", "copyright")):
        return FailureReason.UNAVAILABLE
    return FailureReason.NETWORK


def _apply_tags(path: Path, artist_name: str, song: CanonicalSong) -> None:
    try:
        audio = ID3(path)
    except Exception:
        audio = ID3()
    audio.setall("TIT2", [TIT2(encoding=3, text=song.title)])
    audio.setall("TPE1", [TPE1(encoding=3, text=artist_name)])
    if song.album:
        audio.setall("TALB", [TALB(encoding=3, text=song.album)])
    if song.year:
        audio.setall("TDRC", [TDRC(encoding=3, text=str(song.year))])
    if not audio.getall("APIC") and song.rg_id:
        cover = _fetch_cover(song.rg_id)
        if cover is not None:
            mime, data = cover
            audio.add(APIC(encoding=0, mime=mime, type=3, desc="Cover", data=data))
    audio.save(path)


def _fetch_cover(rg_id: str) -> tuple[str, bytes] | None:
    request = urllib.request.Request(_COVER_URL.format(rg_id=rg_id), headers=_TAG_UA)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            data = response.read()
            mime = response.headers.get_content_type() or "image/jpeg"
            return mime, data
    except (urllib.error.URLError, OSError, ValueError):
        return None
