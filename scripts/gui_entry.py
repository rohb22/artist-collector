from __future__ import annotations

import subprocess
import sys


def _selftest() -> int:
    from pathlib import Path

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


if "--selftest" in sys.argv:
    sys.exit(_selftest())

from artist_collector.gui import launch  # noqa: E402

launch()
