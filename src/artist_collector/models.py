from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class ReleaseGroupType(StrEnum):
    """MusicBrainz release-group type, normalized to what the filter cares about."""

    ALBUM = "album"
    SINGLE = "single"
    EP = "ep"
    COMPILATION = "compilation"
    LIVE = "live"
    REMIX = "remix"
    SOUNDTRACK = "soundtrack"
    MIXTAPE = "mixtape"
    DJ_MIX = "dj_mix"
    OTHER = "other"

    @property
    def source_rank(self) -> int:
        """Lower is a better canonical source (studio album beats compilation etc.)."""
        return _SOURCE_RANK[self]


_SOURCE_RANK: dict[ReleaseGroupType, int] = {
    ReleaseGroupType.ALBUM: 0,
    ReleaseGroupType.SINGLE: 1,
    ReleaseGroupType.EP: 2,
    ReleaseGroupType.SOUNDTRACK: 3,
    ReleaseGroupType.MIXTAPE: 4,
    ReleaseGroupType.COMPILATION: 5,
    ReleaseGroupType.OTHER: 6,
    ReleaseGroupType.LIVE: 7,
    ReleaseGroupType.REMIX: 8,
    ReleaseGroupType.DJ_MIX: 9,
}


class Artist(BaseModel):
    mbid: str
    name: str
    score: float = 0.0
    disambiguation: str = ""
    type: str = ""
    country: str = ""
    begin_year: str = ""
    end_year: str = ""
    tags: list[str] = Field(default_factory=list)

    def label(self) -> str:
        bits = [self.name]
        if self.type:
            bits.append(self.type)
        if self.country:
            bits.append(self.country)
        years = f"{self.begin_year}-{self.end_year}" if self.end_year else self.begin_year
        if years.strip("-"):
            bits.append(years)
        if self.disambiguation:
            bits.append(self.disambiguation)
        return " · ".join(bits)


class ReleaseGroup(BaseModel):
    id: str
    title: str
    type: ReleaseGroupType = ReleaseGroupType.OTHER
    first_release_date: str | None = None


class RawTrack(BaseModel):
    """A track as it appears on a specific release, before filtering."""

    title: str
    album: str
    rg_type: ReleaseGroupType = ReleaseGroupType.OTHER
    release_date: str | None = None
    duration_s: int | None = None
    position: int | None = None
    track_id: str = ""
    rg_id: str = ""


class ExclusionReason(StrEnum):
    REMIX = "remix"
    LIVE = "live"
    ALT_RENDITION = "alt_rendition"
    SESSION = "session"
    INSTRUMENTAL = "instrumental"
    DEMO = "demo"
    RE_RECORD = "re_record"
    MEME = "meme"
    NON_SONG = "non_song"
    DUPLICATE = "duplicate"
    COVER = "cover"


class FailureReason(StrEnum):
    NO_MATCH = "NO_MATCH"
    GEOBLOCKED = "GEOBLOCKED"
    UNAVAILABLE = "UNAVAILABLE"
    AGE_RESTRICTED = "AGE_RESTRICTED"
    BOT_CHECK = "BOT_CHECK"
    NETWORK = "NETWORK"
    CONVERT_ERROR = "CONVERT_ERROR"


class CanonicalSong(BaseModel):
    """The one representative version of a song that ends up in the library."""

    id: str
    artist_mbid: str
    norm_key: str
    title: str
    album: str = ""
    year: int | None = None
    duration_s: int | None = None
    feature: str | None = None
    rg_id: str = ""
    flags: list[str] = Field(default_factory=list)


class ExcludedTrack(BaseModel):
    title: str
    album: str = ""
    reason: ExclusionReason
    detail: str = ""
    canonical_id: str | None = None
    duration_s: int | None = None
    rg_id: str = ""


class CartSong(BaseModel):
    """A song picked for the download cart, across any number of artists."""

    id: str
    artist_mbid: str = ""
    artist_name: str
    artist_note: str = ""
    norm_key: str
    title: str
    album: str = ""
    year: int | None = None
    duration_s: int | None = None
    rg_id: str = ""
    source: str = "discography"
    youtube_id: str = ""
