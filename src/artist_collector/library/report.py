from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .paths import sanitize_component


def write_report(directory: Path, artist_name: str, lines: list[str]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"_{sanitize_component(artist_name)} - download report.txt"
    header = [
        f"Artist Collector report — {artist_name}",
        f"Generated: {datetime.now():%Y-%m-%d %H:%M}",
        "",
    ]
    path.write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    return path
