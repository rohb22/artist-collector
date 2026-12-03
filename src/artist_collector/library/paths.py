from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from ..models import CanonicalSong, CartSong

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


def plan_cart_targets(root: Path, items: list[CartSong]) -> dict[str, Path]:
    """Plan paths for a multi-artist cart, keeping one folder per artist.

    Two distinct artists with the same display name get the artist note (country,
    years, or MusicBrainz disambiguation) appended so their folders never merge.
    """
    groups: dict[str, list[CartSong]] = defaultdict(list)
    for item in items:
        key = item.artist_mbid or f"name:{item.artist_name.casefold()}"
        groups[key].append(item)

    base_names = {
        key: sanitize_component(group[0].artist_name) for key, group in groups.items()
    }
    collisions = Counter(base_names.values())

    targets: dict[str, Path] = {}
    for key, group in groups.items():
        folder_name = base_names[key]
        if collisions[folder_name] > 1:
            note = group[0].artist_note or (
                group[0].artist_mbid[-6:] if group[0].artist_mbid else ""
            )
            if note:
                folder_name = f"{folder_name} ({sanitize_component(note, 24)})"
        title_counts = Counter(sanitize_component(item.title) for item in group)
        for item in group:
            album = item.album if title_counts[sanitize_component(item.title)] > 1 else None
            targets[item.id] = build_song_path(root, folder_name, item.title, album)
    return targets
