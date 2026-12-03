import pytest

from artist_collector.models import Artist
from artist_collector.resolver import ArtistNotFound, resolve


class FakeMB:
    def __init__(self, artists: list[Artist]) -> None:
        self.artists = artists

    def search_artists(self, query: str, limit: int = 10) -> list[Artist]:
        return self.artists


def test_unknown_artist_raises() -> None:
    with pytest.raises(ArtistNotFound):
        resolve("zzzz-nobody", FakeMB([]))


def test_confident_match_skips_chooser() -> None:
    candidates = [
        Artist(mbid="1", name="Pink Floyd", score=100),
        Artist(mbid="2", name="Pink Floyd Tribute", score=60),
    ]

    def chooser(_candidates: list[Artist]) -> Artist:
        raise AssertionError("chooser should not be called")

    assert resolve("pink floyd", FakeMB(candidates), chooser=chooser).mbid == "1"


def test_two_artists_with_same_exact_name_prompt_the_chooser() -> None:
    candidates = [
        Artist(mbid="1", name="Nirvana", score=100, disambiguation="US grunge band"),
        Artist(mbid="2", name="Nirvana", score=98, disambiguation="UK 60s band"),
    ]

    def chooser(items: list[Artist]) -> Artist:
        assert len(items) == 2
        return items[1]

    assert resolve("nirvana", FakeMB(candidates), chooser=chooser).mbid == "2"


def test_auto_mode_picks_top_match_even_when_ambiguous() -> None:
    candidates = [
        Artist(mbid="1", name="Nirvana", score=100),
        Artist(mbid="2", name="Nirvana", score=98),
    ]
    assert resolve("nirvana", FakeMB(candidates), auto=True).mbid == "1"
