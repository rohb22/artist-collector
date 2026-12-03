from artist_collector.filter.dedupe import build_canonical
from artist_collector.models import ExclusionReason, RawTrack, ReleaseGroupType


def _track(
    title: str,
    album: str,
    rg_type: ReleaseGroupType = ReleaseGroupType.ALBUM,
    date: str = "2010-01-01",
    duration: int = 240,
    track_id: str | None = None,
) -> RawTrack:
    return RawTrack(
        title=title,
        album=album,
        rg_type=rg_type,
        release_date=date,
        duration_s=duration,
        track_id=track_id or f"{album}|{title}",
        rg_id=f"rg-{album}",
    )


def _songs(tracks: list[RawTrack], keep: set[ExclusionReason] | None = None):
    return build_canonical("Artist", "mbid-1", tracks, keep=frozenset(keep or set()))


def test_same_song_on_three_albums_yields_one_song() -> None:
    tracks = [
        _track("Song", "Original Album", date="2005-05-01"),
        _track("Song", "Greatest Hits", ReleaseGroupType.COMPILATION, "2010"),
        _track("Song", "Original Album (Deluxe Edition)", date="2011"),
    ]
    result = _songs(tracks)
    assert len(result.songs) == 1
    assert result.songs[0].album == "Original Album"
    assert [item.reason for item in result.excluded] == [ExclusionReason.DUPLICATE] * 2


def test_live_and_remix_titles_are_excluded() -> None:
    tracks = [
        _track("Song", "Album"),
        _track("Song (Live)", "Live Album", ReleaseGroupType.LIVE, "2012"),
        _track("Song (Remix)", "Remixes", ReleaseGroupType.REMIX, "2013"),
    ]
    result = _songs(tracks)
    assert [song.title for song in result.songs] == ["Song"]
    reasons = {item.reason for item in result.excluded}
    assert reasons == {ExclusionReason.LIVE, ExclusionReason.REMIX}


def test_track_without_qualifier_on_live_release_is_excluded() -> None:
    tracks = [
        _track("Song", "Live Album", ReleaseGroupType.LIVE, "2012"),
        _track("Song", "Studio Album", date="2005"),
    ]
    result = _songs(tracks)
    assert [song.album for song in result.songs] == ["Studio Album"]
    assert result.excluded[0].reason == ExclusionReason.LIVE


def test_song_only_on_live_release_is_excluded_with_note() -> None:
    result = _songs([_track("Deep Cut (Live)", "Live at the BBC", ReleaseGroupType.LIVE, "1995")])
    assert result.songs == []
    assert result.excluded[0].reason == ExclusionReason.LIVE
    assert "only known appearance" in result.excluded[0].detail


def test_untagged_live_album_title_is_detected() -> None:
    tracks = [
        _track("Song", "Studio Album", date="2005"),
        _track("Song Two", "Forever Live Sessions", ReleaseGroupType.ALBUM, "2020"),
    ]
    result = _songs(tracks)
    assert [song.title for song in result.songs] == ["Song"]
    assert any(item.reason == ExclusionReason.LIVE for item in result.excluded)


def test_same_title_with_very_different_durations_is_two_songs() -> None:
    tracks = [
        _track("Untitled", "Album A", date="2001", duration=120),
        _track("Untitled", "Album B", date="2005", duration=300),
    ]
    result = _songs(tracks)
    assert len(result.songs) == 2
    assert result.excluded == []


def test_keep_live_keeps_both_versions() -> None:
    tracks = [
        _track("Song", "Album A", duration=200),
        _track("Song (Live)", "Live Album", ReleaseGroupType.LIVE, "2015", 205),
    ]
    result = _songs(tracks, keep={ExclusionReason.LIVE})
    assert len(result.songs) == 2
    assert {song.album for song in result.songs} == {"Album A", "Live Album"}


def test_duplicate_points_at_canonical_song() -> None:
    result = _songs([_track("Song", "A"), _track("Song", "B")])
    duplicate = next(
        item for item in result.excluded if item.reason == ExclusionReason.DUPLICATE
    )
    assert duplicate.canonical_id == result.songs[0].id
