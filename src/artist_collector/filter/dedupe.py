from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ..models import (
    CanonicalSong,
    ExcludedTrack,
    ExclusionReason,
    RawTrack,
    ReleaseGroupType,
)
from .classify import Classification, classify
from .normalize import Normalized, normalize

_RG_REMASTER_HINT = re.compile(
    r"\b(remaster|deluxe|reissue|expanded|anniversary|edition)\b", re.IGNORECASE
)

# Live albums are sometimes typed as plain albums in MusicBrainz; the title still tells.
_ALBUM_LIVE_HINT = re.compile(
    r"\blive\s+(?:at|from|in)\b|\blive\s+sessions?\b|\bunplugged\b|\bin\s+concert\b",
    re.IGNORECASE,
)
_ALBUM_SESSION_HINT = re.compile(
    r"\b(?:bbc|peel|spotify|radio|live)\s+sessions?\b", re.IGNORECASE
)

_LIVE_LIKE_TYPES = (ReleaseGroupType.LIVE, ReleaseGroupType.REMIX, ReleaseGroupType.DJ_MIX)


@dataclass
class CanonicalResult:
    songs: list[CanonicalSong] = field(default_factory=list)
    excluded: list[ExcludedTrack] = field(default_factory=list)


@dataclass
class _Member:
    raw: RawTrack
    norm: Normalized
    classification: Classification
    is_remaster: bool


def _year(date: str | None) -> int | None:
    if not date:
        return None
    head = date[:4]
    return int(head) if head.isdigit() else None


def _has_studio(members: list[_Member]) -> bool:
    return any(member.raw.rg_type.source_rank <= 4 for member in members)


def _split_clusters(members: list[_Member]) -> list[list[_Member]]:
    """Split same-title tracks by duration when they are clearly different songs."""
    if len(members) <= 1:
        return [members]
    known = sorted(
        (member for member in members if member.raw.duration_s),
        key=lambda member: member.raw.duration_s or 0,
    )
    unknown = [member for member in members if not member.raw.duration_s]
    if len(known) < 2:
        return [members]

    clusters: list[list[_Member]] = [[known[0]]]
    for member in known[1:]:
        previous = clusters[-1][-1]
        if (member.raw.duration_s or 0) - (previous.raw.duration_s or 0) > 45:
            clusters.append([member])
        else:
            clusters[-1].append(member)

    if len(clusters) <= 1:
        clusters[0].extend(unknown)
        return clusters

    if not all(_has_studio(cluster) for cluster in clusters):
        merged = [member for cluster in clusters for member in cluster]
        merged.extend(unknown)
        return [merged]

    clusters[0].extend(unknown)
    return clusters


def _pick(members: list[_Member]) -> _Member:
    return min(
        members,
        key=lambda member: (
            member.raw.rg_type.source_rank,
            member.raw.release_date or "9999-99-99",
            1 if member.is_remaster else 0,
            member.raw.track_id,
        ),
    )


def build_canonical(
    artist_name: str,
    artist_mbid: str,
    raw_tracks: list[RawTrack],
    keep: frozenset[ExclusionReason] = frozenset(),
) -> CanonicalResult:
    """Turn a raw discography into one canonical entry per original studio song."""
    result = CanonicalResult()
    key_counts = Counter(normalize(track.title).key for track in raw_tracks)
    survivors: dict[str, list[_Member]] = defaultdict(list)

    for raw in raw_tracks:
        norm = normalize(raw.title)
        classification = classify(norm, raw.duration_s, keep)

        if classification.category is None:
            if raw.rg_type in _LIVE_LIKE_TYPES:
                category = (
                    ExclusionReason.LIVE
                    if raw.rg_type is ReleaseGroupType.LIVE
                    else ExclusionReason.REMIX
                )
                classification = Classification(
                    category=category,
                    excluded=category not in keep,
                    matched=f"from {raw.rg_type.value} release",
                    is_remaster=classification.is_remaster,
                )
            elif _ALBUM_LIVE_HINT.search(raw.album):
                classification = Classification(
                    category=ExclusionReason.LIVE,
                    excluded=ExclusionReason.LIVE not in keep,
                    matched="live album",
                    is_remaster=classification.is_remaster,
                )
            elif _ALBUM_SESSION_HINT.search(raw.album):
                classification = Classification(
                    category=ExclusionReason.SESSION,
                    excluded=ExclusionReason.SESSION not in keep,
                    matched="session album",
                    is_remaster=classification.is_remaster,
                )

        if classification.excluded:
            detail = classification.matched or ""
            if (
                classification.category in (ExclusionReason.LIVE, ExclusionReason.REMIX)
                and raw.rg_type in _LIVE_LIKE_TYPES
                and key_counts[norm.key] == 1
            ):
                detail = f"{detail}; only known appearance is live/remix".strip("; ")
            result.excluded.append(
                ExcludedTrack(
                    title=raw.title,
                    album=raw.album,
                    reason=classification.category or ExclusionReason.DUPLICATE,
                    detail=detail,
                    duration_s=raw.duration_s,
                    rg_id=raw.rg_id,
                )
            )
            continue

        group_key = norm.key
        if classification.category is not None:
            # Kept variants (--keep live etc.) stay separate from the studio original.
            group_key = f"{norm.key}|{classification.category.value}"
        survivors[group_key].append(
            _Member(
                raw=raw,
                norm=norm,
                classification=classification,
                is_remaster=bool(
                    classification.is_remaster or _RG_REMASTER_HINT.search(raw.album)
                ),
            )
        )

    for key, members in survivors.items():
        for cluster_index, cluster in enumerate(_split_clusters(members)):
            winner = _pick(cluster)
            song_id = hashlib.sha1(f"{artist_mbid}|{key}|{cluster_index}".encode()).hexdigest()[:12]
            song = CanonicalSong(
                id=song_id,
                artist_mbid=artist_mbid,
                norm_key=winner.norm.key,
                title=winner.norm.title or winner.raw.title,
                album=winner.raw.album,
                year=_year(winner.raw.release_date),
                duration_s=winner.raw.duration_s,
                feature=winner.norm.feature,
                rg_id=winner.raw.rg_id,
            )
            result.songs.append(song)
            for member in cluster:
                if member is winner:
                    continue
                result.excluded.append(
                    ExcludedTrack(
                        title=member.raw.title,
                        album=member.raw.album,
                        reason=ExclusionReason.DUPLICATE,
                        detail=f"also on {member.raw.album}",
                        canonical_id=song.id,
                        duration_s=member.raw.duration_s,
                        rg_id=member.raw.rg_id,
                    )
                )

    result.songs.sort(key=lambda song: (song.title.casefold(), song.album.casefold()))
    return result
