from pathlib import Path

from artist_collector.library.state import StateDB
from artist_collector.models import CanonicalSong


def _song(song_id: str = "s1") -> CanonicalSong:
    return CanonicalSong(
        id=song_id,
        artist_mbid="mbid-1",
        norm_key="song",
        title="Song",
        album="Album",
        year=2001,
        duration_s=240,
    )


def test_attempts_mark_failed_then_done(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "lib.db")
    db.upsert_songs([_song()])

    db.record_attempt("s1", False, None, "NO_MATCH", "no match", None)
    assert [song.id for song in db.failed_songs("mbid-1")] == ["s1"]

    db.record_attempt("s1", True, "vid1", None, None, str(tmp_path / "f.mp3"))
    assert db.failed_songs("mbid-1") == []
    assert db.last_success("s1") == tmp_path / "f.mp3"
    db.close()


def test_cache_roundtrip_and_expiry(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "lib.db")
    db.cache_set("k", '{"a": 1}')
    assert db.cache_get("k", 60) == {"a": 1}
    assert db.cache_get("k", 0) is None
    db.close()


def test_songs_isolated_by_artist(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "lib.db")
    db.upsert_songs([_song("a")])
    assert db.get_songs("mbid-1")
    assert db.get_songs("mbid-2") == []
    db.close()
