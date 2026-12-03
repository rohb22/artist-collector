from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import ExclusionReason
from .normalize import Normalized

# Ordered by severity: the first hit wins.
_MEME = re.compile(
    r"\b(nightcore|slowed|sped\s?up|8\s?d|1\s?hour|10\s?hours?|loop|reverb)\b", re.IGNORECASE
)
_LIVE_QUALIFIER = re.compile(r"\b(live|unplugged|in concert)\b", re.IGNORECASE)
_LIVE_TITLE = re.compile(
    r"\blive\s+(at|from|in)\b|\bunplugged\b|\blive\s+version\b|\blive\s+session\b",
    re.IGNORECASE,
)
_REMIX = re.compile(
    r"\b(remix(?:ed)?|mix|edit|extended|club|dub|vip|bootleg|rework|flip|mashup)\b",
    re.IGNORECASE,
)
_SESSION = re.compile(r"\b(session|live lounge)\b", re.IGNORECASE)
_INSTRUMENTAL = re.compile(
    r"\b(instrumental|karaoke|backing track|in the style of|minus one)\b", re.IGNORECASE
)
_DEMO = re.compile(
    r"\b(demo|rough mix|alternate take|outtake|early version|work tape|unreleased)\b",
    re.IGNORECASE,
)
_RE_RECORD = re.compile(r"\btaylor'?s version\b|\bre-?recorded\b", re.IGNORECASE)
_ALT_RENDITION = re.compile(
    r"\b(acoustic|piano version|strings version|a\s?cappella|quarantine)\b", re.IGNORECASE
)
_NON_SONG = re.compile(
    r"\b(intro|outro|interlude|skit|segue|commentary|interview)\b", re.IGNORECASE
)
_REMASTER = re.compile(
    r"\b(remaster(?:ed)?|deluxe|reissue|expanded|bonus track|\d{4}\s+remaster)\b", re.IGNORECASE
)
_VERSION = re.compile(r"\bversion\b", re.IGNORECASE)

_ALLOWED_VERSION_PHRASES = (
    "album version",
    "original version",
    "single version",
    "original mix",
    "album mix",
)


@dataclass(frozen=True)
class Classification:
    """Detected category plus whether it should be excluded given the keep set."""

    category: ExclusionReason | None = None
    excluded: bool = False
    matched: str | None = None
    is_remaster: bool = False


def _result(
    category: ExclusionReason | None,
    matched: str | None,
    is_remaster: bool,
    keep: frozenset[ExclusionReason],
) -> Classification:
    if category is None:
        return Classification(is_remaster=is_remaster)
    return Classification(
        category=category,
        excluded=category not in keep,
        matched=matched,
        is_remaster=is_remaster,
    )


def classify(
    norm: Normalized,
    duration_s: int | None,
    keep: frozenset[ExclusionReason] = frozenset(),
) -> Classification:
    qualifiers = " ".join(norm.qualifiers)
    title = norm.title
    everything = f"{qualifiers} || {title}"
    is_remaster = bool(_REMASTER.search(qualifiers) or _REMASTER.search(title))

    def first(pattern: re.Pattern[str], text: str) -> str | None:
        match = pattern.search(text)
        return match.group(0) if match else None

    matched = first(_MEME, everything)
    if matched:
        return _result(ExclusionReason.MEME, matched, is_remaster, keep)

    matched = first(_LIVE_QUALIFIER, qualifiers) or first(_LIVE_TITLE, title)
    if matched:
        return _result(ExclusionReason.LIVE, matched, is_remaster, keep)

    matched = first(_REMIX, qualifiers)
    if matched:
        return _result(ExclusionReason.REMIX, matched, is_remaster, keep)

    matched = first(_SESSION, everything)
    if matched:
        return _result(ExclusionReason.SESSION, matched, is_remaster, keep)

    matched = first(_INSTRUMENTAL, everything)
    if matched:
        return _result(ExclusionReason.INSTRUMENTAL, matched, is_remaster, keep)

    matched = first(_DEMO, everything)
    if matched:
        return _result(ExclusionReason.DEMO, matched, is_remaster, keep)

    matched = first(_RE_RECORD, everything)
    if matched:
        return _result(ExclusionReason.RE_RECORD, matched, is_remaster, keep)

    if duration_s is None or duration_s < 120:
        matched = first(_NON_SONG, everything)
        if matched:
            return _result(ExclusionReason.NON_SONG, matched, is_remaster, keep)

    matched = first(_ALT_RENDITION, everything)
    if matched:
        return _result(ExclusionReason.ALT_RENDITION, matched, is_remaster, keep)

    for qualifier in norm.qualifiers:
        matched = first(_VERSION, qualifier)
        if not matched:
            continue
        lowered = qualifier.lower()
        if any(phrase in lowered for phrase in _ALLOWED_VERSION_PHRASES):
            continue
        return _result(ExclusionReason.ALT_RENDITION, qualifier, is_remaster, keep)

    return Classification(is_remaster=is_remaster)
