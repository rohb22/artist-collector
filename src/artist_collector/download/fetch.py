from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from mutagen.id3 import APIC, ID3, TALB, TDRC, TIT2, TPE1

from ..models import CanonicalSong, FailureReason
from .search import Candidate

logger = logging.getLogger(__name__)

_COVER_URL = "https://coverartarchive.org/release-group/{rg_id}/front-500"
_TAG_UA = {"User-Agent": "ArtistCollector/0.1 ( https://github.com/artist-collector )"}


class DownloadError(Exception):
    def __init__(self, reason: FailureReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class Downloader:
    """Search + download via yt-dlp subprocesses (never in-process, always isolated)."""

    def __init__(self, python: str | None = None, search_timeout_s: int = 120) -> None:
        self._python = python or sys.executable
        self._search_timeout = search_timeout_s

    def search(self, artist: str, title: str, depth: int = 5) -> list[Candidate]:
        query = f"ytsearch{depth}:{artist} {title} audio"
        cmd = [
            self._python,
            "-m",
            "yt_dlp",
            query,
            "--flat-playlist",
            "--dump-single-json",
            "--no-warnings",
            "--ignore-errors",
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._search_timeout,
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
            if not entry:
                continue
            video_id = entry.get("id")
            if not video_id:
                continue
            duration = entry.get("duration")
            candidates.append(
                Candidate(
                    video_id=str(video_id),
                    title=str(entry.get("title") or ""),
                    duration_s=round(float(duration)) if duration else None,
                    channel=str(entry.get("channel") or entry.get("uploader") or ""),
                    view_count=int(entry["view_count"]) if entry.get("view_count") else None,
                )
            )
        return candidates

    def download(
        self,
        candidate: Candidate,
        destination: Path,
        artist_name: str,
        song: CanonicalSong,
    ) -> Path:
        if shutil.which("ffmpeg") is None:
            raise DownloadError(
                FailureReason.CONVERT_ERROR, "ffmpeg is not installed or not on PATH"
            )

        destination.parent.mkdir(parents=True, exist_ok=True)
        template = str(destination.parent / f"{destination.stem}.%(ext)s")
        url = f"https://www.youtube.com/watch?v={candidate.video_id}"
        cmd = [
            self._python,
            "-m",
            "yt_dlp",
            "--no-playlist",
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "--embed-metadata",
            "--embed-thumbnail",
            "--no-warnings",
            "-o",
            template,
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
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DownloadError(FailureReason.NETWORK, f"download failed: {exc}") from exc

        if proc.returncode != 0:
            raise DownloadError(_classify_error(proc.stderr), _tail(proc.stderr))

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


def _classify_error(stderr: str) -> FailureReason:
    text = (stderr or "").lower()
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
