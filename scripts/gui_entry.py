from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


def _selftest() -> int:
    from artist_collector.download.fetch import Downloader, find_ffmpeg

    if find_ffmpeg() is None:
        return 1
    try:
        helper = Path(Downloader()._ytdlp_command()[0])
    except Exception:
        return 1
    if not helper.is_file():
        return 1
    try:
        proc = subprocess.run(
            [str(helper), "--version"],
            capture_output=True,
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1
    return 0 if proc.returncode == 0 else 1


def _bootstrap() -> int:
    from artist_collector.runtime import ensure_runtime

    try:
        ensure_runtime()
    except Exception:
        return 1
    return 0


def _smoke_download() -> int:
    from artist_collector.download.fetch import Downloader
    from artist_collector.download.search import pick_best
    from artist_collector.models import CanonicalSong

    try:
        downloader = Downloader()
        candidates = downloader.search("Men I Trust", "5AM Waltz", 3)
        pick = pick_best(candidates, "Men I Trust", "5AM Waltz", 108, 0.55)
        if pick.candidate is None:
            return 1
        song = CanonicalSong(
            id="smoke",
            artist_mbid="smoke",
            norm_key="5am waltz",
            title="5AM Waltz",
            year=2021,
            duration_s=108,
        )
        destination = Path(tempfile.mkdtemp(prefix="ac-smoke-")) / "smoke.mp3"
        path = downloader.download(pick.candidate, destination, "Men I Trust", song)
    except Exception:
        return 1
    return 0 if path.exists() and path.stat().st_size > 100_000 else 1


if "--bootstrap" in sys.argv:
    sys.exit(_bootstrap())
if "--smoke-download" in sys.argv:
    sys.exit(_smoke_download())
if "--selftest" in sys.argv:
    sys.exit(_selftest())

from artist_collector.gui import launch  # noqa: E402

launch()
