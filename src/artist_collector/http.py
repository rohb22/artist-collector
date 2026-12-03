from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import musicbrainzngs as mb

from .models import Artist, RawTrack, ReleaseGroup, ReleaseGroupType

logger = logging.getLogger(__name__)

USER_AGENT = ("ArtistCollector", "0.1", "https://github.com/artist-collector/artist-collector")
CACHE_TTL_S = 7 * 24 * 3600

mb.set_useragent(*USER_AGENT)


class CacheLike(Protocol):
    def cache_get(self, key: str, ttl_s: int) -> Any | None: ...

    def cache_set(self, key: str, payload: str) -> None: ...


@dataclass(frozen=True)
class ReleaseRef:
    release_id: str
    date: str | None


def map_release_group_type(primary: str | None, secondaries: list[str] | None) -> ReleaseGroupType:
    """Collapse MusicBrainz primary/secondary types into our source ranking."""
    secs = {(s or "").strip().lower() for s in (secondaries or [])}
    if "live" in secs:
        return ReleaseGroupType.LIVE
    if "remix" in secs:
        return ReleaseGroupType.REMIX
    if "dj-mix" in secs:
        return ReleaseGroupType.DJ_MIX
    if "mixtape/street" in secs or "mixtape" in secs:
        return ReleaseGroupType.MIXTAPE
    if "compilation" in secs:
        return ReleaseGroupType.COMPILATION
    if "soundtrack" in secs:
        return ReleaseGroupType.SOUNDTRACK
    primary_normalized = (primary or "").strip().lower()
    return {
        "album": ReleaseGroupType.ALBUM,
        "single": ReleaseGroupType.SINGLE,
        "ep": ReleaseGroupType.EP,
    }.get(primary_normalized, ReleaseGroupType.OTHER)


def _artist_from_entry(entry: dict[str, Any]) -> Artist:
    life = entry.get("life-span") or {}
    tags_sorted = sorted(
        entry.get("tag-list") or [],
        key=lambda tag: int(tag.get("count") or 0),
        reverse=True,
    )
    tags = [str(tag.get("name")) for tag in tags_sorted[:5] if tag.get("name")]
    return Artist(
        mbid=str(entry.get("id", "")),
        name=str(entry.get("name") or ""),
        score=float(entry.get("score") or 0),
        disambiguation=str(entry.get("disambiguation") or ""),
        type=str(entry.get("type") or ""),
        country=str(entry.get("country") or ""),
        begin_year=str(life.get("begin") or "")[:4],
        end_year=str(life.get("end") or "")[:4],
        tags=tags,
    )


def _release_group_from_entry(entry: dict[str, Any]) -> ReleaseGroup | None:
    rg_id = entry.get("id")
    if not rg_id:
        return None
    return ReleaseGroup(
        id=str(rg_id),
        title=str(entry.get("title") or ""),
        type=map_release_group_type(
            entry.get("primary-type"), list(entry.get("secondary-type-list") or [])
        ),
        first_release_date=str(entry.get("first-release-date") or "") or None,
    )


class MBClient:
    """Thin MusicBrainz wrapper with rate limiting (via musicbrainzngs) and a cache."""

    def __init__(self, cache: CacheLike | None = None) -> None:
        self._cache = cache

    # -- internals ---------------------------------------------------------

    def _cached(self, key: str, fetch: Callable[[], Any]) -> Any:
        if self._cache is not None:
            hit = self._cache.cache_get(key, CACHE_TTL_S)
            if hit is not None:
                return hit
        data = fetch()
        if self._cache is not None:
            self._cache.cache_set(key, json.dumps(data))
        return data

    def _fetch_release_groups(self, artist_mbid: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        offset = 0
        while True:
            result = mb.browse_release_groups(artist=artist_mbid, limit=100, offset=offset)
            batch = list(result.get("release-group-list") or [])
            out.extend(batch)
            if len(batch) < 100:
                break
            offset += 100
        return out

    def _fetch_releases(self, release_group_id: str) -> list[dict[str, Any]]:
        result = mb.browse_releases(release_group=release_group_id, limit=100)
        return list(result.get("release-list") or [])

    # -- public API --------------------------------------------------------

    def search_artists(self, query: str, limit: int = 10) -> list[Artist]:
        def fetch() -> list[dict[str, Any]]:
            result = mb.search_artists(query, limit=limit)
            return list(result.get("artist-list") or [])

        entries = self._cached(f"search:{query.lower()}:{limit}", fetch)
        artists = [_artist_from_entry(entry) for entry in entries]
        return [artist for artist in artists if artist.mbid]

    def list_release_groups(self, artist_mbid: str) -> list[ReleaseGroup]:
        entries = self._cached(
            f"rglist:{artist_mbid}", lambda: self._fetch_release_groups(artist_mbid)
        )
        groups: list[ReleaseGroup] = []
        for entry in entries:
            group = _release_group_from_entry(entry)
            if group is not None:
                groups.append(group)
        return groups

    def pick_release(self, release_group_id: str) -> ReleaseRef | None:
        entries = self._cached(
            f"rel:{release_group_id}", lambda: self._fetch_releases(release_group_id)
        )
        if not entries:
            return None
        official = [e for e in entries if (e.get("status") or "Official") == "Official"]
        candidates = official or entries

        def sort_key(entry: dict[str, Any]) -> tuple[str, int]:
            date = str(entry.get("date") or "9999-99-99")
            text = f"{entry.get('title') or ''} {entry.get('disambiguation') or ''}"
            remaster = 1 if re.search(r"remaster|deluxe|reissue|expanded", text, re.I) else 0
            return (date, remaster)

        best = sorted(candidates, key=sort_key)[0]
        release_id = best.get("id")
        if not release_id:
            return None
        return ReleaseRef(release_id=str(release_id), date=str(best.get("date") or "") or None)

    def list_tracks(self, group: ReleaseGroup, release: ReleaseRef) -> list[RawTrack]:
        def fetch() -> dict[str, Any]:
            result = mb.get_release_by_id(release.release_id, includes=["recordings"])
            return dict(result.get("release") or {})

        payload = self._cached(f"tracks:{release.release_id}", fetch)
        date = str(payload.get("date") or release.date or "") or None
        tracks: list[RawTrack] = []
        for medium in payload.get("medium-list") or []:
            fmt = str(medium.get("format") or "").lower()
            if any(marker in fmt for marker in ("video", "dvd", "blu-ray", "vhs")):
                continue
            for track in medium.get("track-list") or []:
                recording = track.get("recording") or {}
                title = str(recording.get("title") or track.get("title") or "").strip()
                if not title:
                    continue
                length = recording.get("length") or track.get("length")
                duration = round(int(length) / 1000) if length else None
                position = track.get("position")
                track_id = recording.get("id") or (
                    f"{release.release_id}:{medium.get('position')}:{track.get('position')}"
                )
                tracks.append(
                    RawTrack(
                        title=title,
                        album=group.title,
                        rg_type=group.type,
                        release_date=date,
                        duration_s=duration,
                        position=int(position) if position else None,
                        track_id=str(track_id),
                        rg_id=group.id,
                    )
                )
        return tracks
