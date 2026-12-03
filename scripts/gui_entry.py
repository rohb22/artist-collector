from __future__ import annotations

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
    return 0 if helper.is_file() else 1


if "--selftest" in sys.argv:
    sys.exit(_selftest())

from artist_collector.gui import launch  # noqa: E402

launch()
