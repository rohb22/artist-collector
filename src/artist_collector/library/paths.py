from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

from ..models import CanonicalSong

_INVALID_CHARS = set('<>:"/\\|?*')
_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
MAX_PATH_LENGTH = 180


def sanitize_component(name: str, max_len: int = 80) -> str:
    """Make a string safe as a single Windows path component."""
    text = unicodedata.normalize("NFC", name or "")
    text = "".join(char for char in text if char.isprintable() and char not in _INVALID_CHARS)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if not text:
        text = "Unknown"
    text = text[:max_len].rstrip(" .")
    if not text:
        text = "Unknown"
    if text.split(".")[0].upper() in _RESERVED_NAMES:
        text = f"_{text}"
    return text


def artist_folder(root: Path, artist_name: str) -> Path:
    return root / sanitize_component(artist_name)


def build_song_path(
    root: Path,
    artist_name: str,
    title: str,
    album: str | None = None,
    max_total: int = MAX_PATH_LENGTH,
) -> Path:
    folder = artist_folder(root, artist_name)
    artist_part = sanitize_component(artist_name)
    album_part = f" ({sanitize_component(album, 40)})" if album else ""
    overhead = len(str(folder)) + 1 + len(artist_part) + 3 + len(album_part) + 4
    budget = max(20, max_total - overhead)
    title_part = sanitize_component(title, max_len=budget)
    return folder / f"{artist_part} - {title_part}{album_part}.mp3"


def plan_targets(root: Path, artist_name: str, songs: list[CanonicalSong]) -> dict[str, Path]:
    """Build stable per-song paths; disambiguate duplicate titles with the album name."""
    base_names = {
        song.id: f"{sanitize_component(artist_name)} - {sanitize_component(song.title)}"
        for song in songs
    }
    counts = Counter(base_names.values())
    targets: dict[str, Path] = {}
    for song in songs:
        album = song.album if counts[base_names[song.id]] > 1 else None
        targets[song.id] = build_song_path(root, artist_name, song.title, album)
    return targets
