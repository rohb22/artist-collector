from pathlib import Path

from artist_collector.library.paths import plan_cart_targets
from artist_collector.library.state import StateDB
from artist_collector.models import CartSong


def _item(
    item_id: str = "1",
    artist: str = "Artist",
    title: str = "Song",
    norm: str = "song",
    **kwargs,
) -> CartSong:
    return CartSong(
        id=item_id,
        artist_name=artist,
        norm_key=norm,
        title=title,
        **kwargs,
    )


def test_cart_add_dedupe_remove(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "lib.db")
    assert db.add_cart(_item("1")) is True
    assert db.add_cart(_item("2")) is False  # same artist + normalized title
    assert [entry.id for entry in db.list_cart()] == ["1"]
    db.remove_cart(["1"])
    assert db.list_cart() == []
    db.close()


def test_cart_survives_reopen(tmp_path: Path) -> None:
    path = tmp_path / "lib.db"
    db = StateDB(path)
    db.add_cart(_item("1", artist="A", title="One", norm="one"))
    db.add_cart(_item("2", artist="B", title="Two", norm="two"))
    db.close()

    db = StateDB(path)
    assert [entry.title for entry in db.list_cart()] == ["One", "Two"]
    db.clear_cart()
    assert db.list_cart() == []
    db.close()


def test_cart_dedupe_is_per_artist(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "lib.db")
    assert db.add_cart(_item("1", artist="A", title="Song", norm="song")) is True
    assert db.add_cart(_item("2", artist="B", title="Song", norm="song")) is True
    assert len(db.list_cart()) == 2
    db.close()


def test_cart_targets_same_name_artists_use_separate_folders(tmp_path: Path) -> None:
    items = [
        _item("a", artist="Nirvana", norm="song", artist_mbid="mbid-1", artist_note="US"),
        _item("b", artist="Nirvana", norm="song", artist_mbid="mbid-2", artist_note="UK"),
    ]
    targets = plan_cart_targets(tmp_path, items)
    assert targets["a"].parent != targets["b"].parent
    assert "US" in str(targets["a"])
    assert "UK" in str(targets["b"])


def test_cart_targets_single_artist_keeps_plain_folder(tmp_path: Path) -> None:
    items = [_item("a", artist="Nirvana", artist_mbid="mbid-1", artist_note="US")]
    targets = plan_cart_targets(tmp_path, items)
    assert targets["a"].parent.name == "Nirvana"


def test_cart_targets_duplicate_titles_get_album_suffix(tmp_path: Path) -> None:
    items = [
        _item("a", artist="Artist", title="Song", norm="song", album="Album A"),
        _item("b", artist="Artist", title="Song", norm="song", album="Album B"),
    ]
    targets = plan_cart_targets(tmp_path, items)
    assert targets["a"] != targets["b"]
    assert "Album A" in targets["a"].name
    assert "Album B" in targets["b"].name
