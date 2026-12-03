from __future__ import annotations

from collections.abc import Callable

from ..filter.normalize import normalize_key
from ..http import MBClient
from ..models import Artist


class ArtistNotFound(Exception):
    pass


def rank_candidates(query: str, candidates: list[Artist]) -> list[Artist]:
    """Exact-name matches first, then MusicBrainz confidence score."""
    wanted = normalize_key(query)

    def sort_key(artist: Artist) -> tuple[int, float, str]:
        exact = 1 if normalize_key(artist.name) == wanted else 0
        return (exact, artist.score, artist.name.casefold())

    return sorted(candidates, key=sort_key, reverse=True)


def resolve(
    query: str,
    client: MBClient,
    chooser: Callable[[list[Artist]], Artist] | None = None,
    auto: bool = False,
) -> Artist:
    cleaned = query.strip()
    if not cleaned:
        raise ArtistNotFound("Please enter an artist name.")

    results = client.search_artists(cleaned)
    if not results:
        raise ArtistNotFound(f'No artist found for "{cleaned}".')

    ranked = rank_candidates(cleaned, results)
    top = ranked[0]
    if auto or len(ranked) == 1:
        return top

    exact = [artist for artist in ranked if normalize_key(artist.name) == normalize_key(cleaned)]
    confident = (
        top.score >= 85
        and len(exact) <= 1
        and top.score - ranked[1].score >= 15
    )
    if confident or chooser is None:
        return top
    return chooser(ranked)
