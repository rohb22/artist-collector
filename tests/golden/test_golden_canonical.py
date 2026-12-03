"""Golden acceptance scenarios from docs/SPEC.md §7, run on fixture discographies.

These exercise the canonicalization engine end-to-end without touching the network.
"""

from artist_collector.filter.dedupe import build_canonical
from artist_collector.models import ExclusionReason, RawTrack, ReleaseGroupType


def _track(
    title: str,
    album: str,
    rg_type: ReleaseGroupType = ReleaseGroupType.ALBUM,
    date: str = "2010-01-01",
    duration: int = 240,
) -> RawTrack:
    return RawTrack(
        title=title,
        album=album,
        rg_type=rg_type,
        release_date=date,
        duration_s=duration,
        track_id=f"{album}|{title}",
        rg_id=f"rg-{album}",
    )


def _canonical(tracks: list[RawTrack], keep: set[ExclusionReason] | None = None):
    return build_canonical("Artist", "mbid-1", tracks, keep=frozenset(keep or set()))


def test_g2_nevermind_song_appears_once_and_no_live_or_remix() -> None:
    tracks = [
        _track("Smells Like Teen Spirit", "Nevermind", date="1991-09-24", duration=301),
        _track("Smells Like Teen Spirit", "Nevermind (Remastered)", date="2011", duration=301),
        _track(
            "Smells Like Teen Spirit (Live at Reading)",
            "Live at Reading",
            ReleaseGroupType.LIVE,
            "1992",
            280,
        ),
        _track("Smells Like Teen Spirit (Remix)", "Remix EP", ReleaseGroupType.REMIX, "1992", 300),
    ]
    result = _canonical(tracks)
    assert [song.title for song in result.songs] == ["Smells Like Teen Spirit"]
    assert result.songs[0].album == "Nevermind"
    reasons = {item.reason for item in result.excluded}
    assert ExclusionReason.LIVE in reasons
    assert ExclusionReason.REMIX in reasons
    assert ExclusionReason.DUPLICATE in reasons


def test_g3_thinking_out_loud_once_from_studio_album() -> None:
    tracks = [
        _track("Thinking Out Loud", "x", date="2014-06-20", duration=281),
        _track("Thinking Out Loud", "x (Deluxe Edition)", date="2014-06-20", duration=281),
        _track(
            "Thinking Out Loud (Live)", "Live at Wembley", ReleaseGroupType.LIVE, "2016", 285
        ),
        _track("Thinking Out Loud (Acoustic)", "x (Deluxe Edition)", date="2014", duration=280),
    ]
    result = _canonical(tracks)
    assert [song.title for song in result.songs] == ["Thinking Out Loud"]
    assert result.songs[0].album == "x"
    reasons = {item.reason for item in result.excluded}
    assert reasons == {
        ExclusionReason.DUPLICATE,
        ExclusionReason.LIVE,
        ExclusionReason.ALT_RENDITION,
    }


def test_g4_bohemian_rhapsody_from_studio_album_not_compilation_or_live() -> None:
    tracks = [
        _track("Bohemian Rhapsody", "A Night at the Opera", date="1975-11-21", duration=354),
        _track("Bohemian Rhapsody", "Greatest Hits", ReleaseGroupType.COMPILATION, "1981", 354),
        _track(
            "Bohemian Rhapsody (Live at Wembley '86)",
            "Live at Wembley '86",
            ReleaseGroupType.LIVE,
            "1992",
            360,
        ),
    ]
    result = _canonical(tracks)
    assert len(result.songs) == 1
    assert result.songs[0].album == "A Night at the Opera"
    assert ExclusionReason.LIVE in {item.reason for item in result.excluded}


def test_g11_keep_live_keeps_studio_and_live_versions() -> None:
    tracks = [
        _track("Song", "Studio Album", duration=200),
        _track("Song (Live)", "Live Album", ReleaseGroupType.LIVE, "2015", 205),
    ]
    result = _canonical(tracks, keep={ExclusionReason.LIVE})
    assert len(result.songs) == 2
    assert {song.album for song in result.songs} == {"Studio Album", "Live Album"}
