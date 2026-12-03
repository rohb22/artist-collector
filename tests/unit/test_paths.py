from pathlib import Path

import pytest

from artist_collector.library.paths import build_song_path, plan_targets, sanitize_component
from artist_collector.models import CanonicalSong


def _song(song_id: str, title: str, album: str = "") -> CanonicalSong:
    return CanonicalSong(
        id=song_id,
        artist_mbid="mbid-1",
        norm_key=title.lower(),
        title=title,
        album=album,
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("AC/DC", "ACDC"),
        ("What?", "What"),
        ("Song...", "Song"),
        ("CON", "_CON"),
        ("", "Unknown"),
    ],
)
def test_sanitize_component(raw: str, expected: str) -> None:
    assert sanitize_component(raw) == expected


def test_build_path_uses_artist_folder(tmp_path: Path) -> None:
    path = build_song_path(tmp_path, "Pink Floyd", "Comfortably Numb")
    assert path.parent.name == "Pink Floyd"
    assert path.name == "Pink Floyd - Comfortably Numb.mp3"


def test_long_title_stays_under_path_limit(tmp_path: Path) -> None:
    path = build_song_path(tmp_path, "Artist", "x" * 200)
    assert len(str(path)) <= 180
    assert path.suffix == ".mp3"


def test_same_title_collision_uses_album(tmp_path: Path) -> None:
    songs = [_song("1", "Song", "Album A"), _song("2", "Song", "Album B")]
    targets = plan_targets(tmp_path, "Artist", songs)
    assert targets["1"] != targets["2"]
    assert "Album A" in targets["1"].name
    assert "Album B" in targets["2"].name


def test_unique_titles_have_no_album_suffix(tmp_path: Path) -> None:
    songs = [_song("1", "One", "Album A"), _song("2", "Two", "Album A")]
    targets = plan_targets(tmp_path, "Artist", songs)
    assert targets["1"].name == "Artist - One.mp3"
