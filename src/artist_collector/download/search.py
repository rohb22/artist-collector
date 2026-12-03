from __future__ import annotations

import difflib
import logging
import math
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from ..filter.normalize import normalize

logger = logging.getLogger(__name__)

DURATION_GUARDRAIL_S = 30

_HARD_REJECT: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bfull album\b", re.IGNORECASE), "full album"),
    (re.compile(r"\bplaylist\b", re.IGNORECASE), "playlist"),
    (re.compile(r"\bcompilation\b", re.IGNORECASE), "compilation"),
    (re.compile(r"\b(1|10)\s*hours?\b", re.IGNORECASE), "long loop"),
    (re.compile(r"\bloop\b", re.IGNORECASE), "loop"),
    (re.compile(r"\bnightcore\b", re.IGNORECASE), "nightcore"),
    (re.compile(r"\bslowed\b", re.IGNORECASE), "slowed"),
    (re.compile(r"\bsped\s?up\b", re.IGNORECASE), "sped up"),
    (re.compile(r"\b8\s?d\b", re.IGNORECASE), "8d audio"),
    (re.compile(r"\balbum stream\b", re.IGNORECASE), "album stream"),
    (re.compile(r"\ball songs\b", re.IGNORECASE), "all songs"),
]

_UNEXPECTED_VARIANTS = (
    "remix",
    "live",
    "karaoke",
    "instrumental",
    "demo",
    "acoustic",
    "nightcore",
    "slowed",
    "sped up",
)

_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def youtube_video_id(text: str) -> str | None:
    """Extract a YouTube video id from a URL, or accept a bare 11-character id."""
    stripped = (text or "").strip()
    if _VIDEO_ID.fullmatch(stripped):
        return stripped

    parsed = urlparse(stripped if "://" in stripped else f"https://{stripped}")
    host = (parsed.hostname or "").lower()
    candidate = ""
    if host in {"youtu.be", "www.youtu.be"}:
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
        if parsed.path == "/watch":
            candidate = (parse_qs(parsed.query).get("v") or [""])[0]
        else:
            parts = [part for part in parsed.path.split("/") if part]
            if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live"}:
                candidate = parts[1]
    return candidate if _VIDEO_ID.fullmatch(candidate) else None


@dataclass(frozen=True)
class Candidate:
    video_id: str
    title: str
    duration_s: int | None
    channel: str
    view_count: int | None = None


@dataclass(frozen=True)
class Pick:
    candidate: Candidate | None
    score: float
    rejected: tuple[tuple[str, str], ...] = ()


def reject_reason(candidate: Candidate, song_title: str) -> str | None:
    """Hard rejects that should never be downloaded regardless of score."""
    text = candidate.title.lower()
    for pattern, label in _HARD_REJECT:
        if pattern.search(text):
            return label
    expected = song_title.lower()
    for word in _UNEXPECTED_VARIANTS:
        if word in text and word not in expected:
            return f"unexpected {word!r} in title"
    return None


def _title_similarity(candidate_title: str, song_title: str) -> float:
    wanted = normalize(song_title).key
    got = normalize(candidate_title).key
    if not wanted or not got:
        return 0.0
    ratio = difflib.SequenceMatcher(None, wanted, got).ratio()
    if wanted in got:
        ratio = max(ratio, 0.9)
    return ratio


def _channel_officialness(artist: str, channel: str) -> float:
    channel_lower = channel.lower()
    if " - topic" in channel_lower or "vevo" in channel_lower:
        return 1.0
    artist_key = normalize(artist).key
    if artist_key and artist_key in normalize(channel).key:
        return 0.9
    return 0.25


def _engagement(view_count: int | None) -> float:
    if not view_count:
        return 0.2
    return min(1.0, math.log10(1 + view_count) / 8.0)


def _audio_bonus(candidate: Candidate) -> float:
    text = candidate.title.lower()
    channel = candidate.channel.lower()
    if "official audio" in text or " - topic" in channel:
        return 1.0
    if "lyric" in text or "audio" in text:
        return 0.6
    return 0.2


def score_candidate(
    candidate: Candidate,
    artist: str,
    song_title: str,
    expected_duration_s: int | None,
) -> float:
    """Score in [0, 1]; -1 means hard-rejected by the duration guardrail."""
    if (
        expected_duration_s
        and candidate.duration_s
        and abs(candidate.duration_s - expected_duration_s) > DURATION_GUARDRAIL_S
    ):
        return -1.0

    title_score = _title_similarity(candidate.title, song_title)
    channel_score = _channel_officialness(artist, candidate.channel)
    engagement = _engagement(candidate.view_count)
    audio = _audio_bonus(candidate)

    if expected_duration_s and candidate.duration_s:
        closeness = max(
            0.0,
            1.0 - abs(candidate.duration_s - expected_duration_s) / DURATION_GUARDRAIL_S,
        )
        return (
            0.35 * title_score
            + 0.25 * closeness
            + 0.20 * channel_score
            + 0.10 * engagement
            + 0.10 * audio
        )
    # Unknown duration: redistribute the duration weight onto the title.
    return 0.60 * title_score + 0.20 * channel_score + 0.10 * engagement + 0.10 * audio


def pick_best(
    candidates: list[Candidate],
    artist: str,
    song_title: str,
    expected_duration_s: int | None,
    min_score: float,
) -> Pick:
    scored: list[tuple[float, Candidate]] = []
    rejected: list[tuple[str, str]] = []
    for candidate in candidates:
        reason = reject_reason(candidate, song_title)
        if reason is not None:
            rejected.append((candidate.title, reason))
            continue
        score = score_candidate(candidate, artist, song_title, expected_duration_s)
        if score < 0:
            rejected.append((candidate.title, "duration mismatch"))
            continue
        scored.append((score, candidate))

    if not scored:
        return Pick(candidate=None, score=0.0, rejected=tuple(rejected))

    best_score, best = max(scored, key=lambda item: item[0])
    if best_score < min_score:
        return Pick(candidate=None, score=best_score, rejected=tuple(rejected))
    return Pick(candidate=best, score=best_score, rejected=tuple(rejected))
