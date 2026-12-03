from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_BRACKET_RE = re.compile(r"[\(\[]([^\(\)\[\]]*)[\)\]]")
_TRAILING_QUALIFIER_HINT = re.compile(
    r"\b(remix|mix|edit|remaster(?:ed)?|live|version|demo|session|acoustic|instrumental|karaoke|"
    r"deluxe|reissue|mono|stereo|extended|radio|club|dub|vip|bootleg|unplugged|bonus|"
    r"feat\.?|ft\.?|featuring|with)\b",
    re.IGNORECASE,
)
_TRACK_NUMBER_RE = re.compile(r"^\s*(?:\d{1,3}|[A-D]\d{1,2})[\.\)\-]\s+")
_FEATURE_RE = re.compile(r"(?:^|\s)(?:feat\.?|ft\.?|featuring)\s+(.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Normalized:
    key: str
    title: str
    qualifiers: tuple[str, ...] = ()
    feature: str | None = None


def _key(text: str) -> str:
    lowered = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(char for char in lowered if not unicodedata.combining(char))
    stripped = re.sub(r"['’]", "", stripped)
    stripped = re.sub(r"[^\w\s]", " ", stripped)
    return re.sub(r"\s+", " ", stripped).strip()


def normalize_key(text: str) -> str:
    return _key(text)


def normalize(title: str) -> Normalized:
    """Split a raw song title into a grouping key, display title and qualifiers."""
    text = unicodedata.normalize("NFKC", title or "")
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')

    qualifiers: list[str] = []
    while True:
        match = _BRACKET_RE.search(text)
        if match is None:
            break
        qualifiers.append(match.group(1).strip())
        text = (text[: match.start()] + " " + text[match.end() :]).strip()

    main = re.sub(r"\s+", " ", text).strip()

    # "Song - Remastered 2011" / "Song - Live at Wembley"
    segments = re.split(r"\s+-\s+", main)
    while len(segments) > 1 and _TRAILING_QUALIFIER_HINT.search(segments[-1]):
        qualifiers.append(segments.pop().strip())
    main = " - ".join(segments)

    feature: str | None = None
    feature_match = _FEATURE_RE.search(main)
    if feature_match is not None:
        feature = feature_match.group(1).strip(" .")
        main = main[: feature_match.start()].strip(" -")

    if feature is None:
        for qualifier in qualifiers:
            qualifier_match = _FEATURE_RE.search(qualifier)
            if qualifier_match is not None:
                feature = qualifier_match.group(1).strip(" .")
                break

    main = _TRACK_NUMBER_RE.sub("", main).strip(" -")
    main = re.sub(r"\s+", " ", main).strip()
    display = main or title.strip()

    return Normalized(
        key=_key(display),
        title=display,
        qualifiers=tuple(qualifier for qualifier in qualifiers if qualifier),
        feature=feature,
    )
