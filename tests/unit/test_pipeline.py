"""End-to-end pipeline behaviour with fake MusicBrainz and downloader backends.

Covers golden scenarios G5 (warm run uses cache), G6 (failure isolation) and
G7 (only missing files are re-downloaded).
"""

from pathlib import Path

from artist_collector.config import Config
from artist_collector.download.search import Candidate
from artist_collector.http import ReleaseRef
from artist_collector.library.paths import plan_targets
from artist_collector.library.state import StateDB
from artist_collector.models import Artist, RawTrack, ReleaseGroup, ReleaseGroupType
from artist_collector.pipeline import Pipeline


class FakeClient:
    def __init__(self, tracks: list[RawTrack]) -> None:
        self.tracks = tracks
        self.calls = 0

    def search_artists(self, query: str, limit: int = 10) -> list[Artist]:
        return [Artist(mbid="mb-1", name="Test Artist", score=100)]

    def list_release_groups(self, artist_mbid: str) -> list[ReleaseGroup]:
        self.calls += 1
        groups: dict[str, ReleaseGroup] = {}
        for track in self.tracks:
            groups.setdefault(
                track.rg_id,
                ReleaseGroup(
                    id=track.rg_id,
                    title=track.album,
                    type=track.rg_type,
                    first_release_date=track.release_date,
                ),
            )
        return list(groups.values())

    def pick_release(self, release_group_id: str) -> ReleaseRef:
        return ReleaseRef(release_id=f"rel-{release_group_id}", date="2020-01-01")

    def list_tracks(self, group: ReleaseGroup, release: ReleaseRef) -> list[RawTrack]:
        return [track for track in self.tracks if track.rg_id == group.id]


class FakeDownloader:
    def __init__(self) -> None:
        self.downloads: list[Path] = []
        self.fail_titles: set[str] = set()

    def search(self, artist: str, title: str, depth: int = 5) -> list[Candidate]:
        if title in self.fail_titles:
            return []
        return [
            Candidate(
                video_id=f"vid-{title}",
                title=f"{artist} - {title} (Official Audio)",
                duration_s=240,
                channel=f"{artist} - Topic",
                view_count=1000,
            )
        ]

    def download(self, candidate: Candidate, destination: Path, artist_name: str, song) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"x" * 200_000)
        self.downloads.append(destination)
        return destination


def _setup(tmp_path: Path) -> tuple[Pipeline, Config, StateDB, FakeClient, FakeDownloader]:
    tracks = [
        RawTrack(
            title="Song A",
            album="Album",
            rg_type=ReleaseGroupType.ALBUM,
            release_date="2020-01-01",
            duration_s=240,
            track_id="t1",
            rg_id="rg1",
        ),
        RawTrack(
            title="Song B",
            album="Album",
            rg_type=ReleaseGroupType.ALBUM,
            release_date="2020-01-01",
            duration_s=240,
            track_id="t2",
            rg_id="rg1",
        ),
    ]
    cfg = Config(output_root=tmp_path / "out", concurrency=1)
    state = StateDB(tmp_path / "lib.db")
    client = FakeClient(tracks)
    downloader = FakeDownloader()
    pipeline = Pipeline(cfg, state, client=client, downloader=downloader)  # type: ignore[arg-type]
    return pipeline, cfg, state, client, downloader


def test_warm_run_uses_cache(tmp_path: Path) -> None:
    pipeline, _cfg, state, client, _downloader = _setup(tmp_path)
    artist = Artist(mbid="mb-1", name="Test Artist", score=100)

    first = pipeline.canonical(artist)
    calls_after_first = client.calls
    second = pipeline.canonical(artist)

    assert client.calls == calls_after_first == 1
    assert [song.id for song in first.songs] == [song.id for song in second.songs]
    state.close()


def test_only_missing_files_are_redownloaded(tmp_path: Path) -> None:
    pipeline, cfg, state, _client, downloader = _setup(tmp_path)
    artist = Artist(mbid="mb-1", name="Test Artist", score=100)
    result = pipeline.canonical(artist)
    targets = plan_targets(cfg.output_root, artist.name, result.songs)

    first = pipeline.download_songs(artist, result.songs, targets)
    assert all(outcome.ok and not outcome.skipped for outcome in first)
    assert len(downloader.downloads) == 2

    second = pipeline.download_songs(artist, result.songs, targets)
    assert all(outcome.skipped for outcome in second)
    assert len(downloader.downloads) == 2

    missing_song = result.songs[0]
    targets[missing_song.id].unlink()
    third = pipeline.download_songs(artist, result.songs, targets)
    redownloaded = [outcome for outcome in third if not outcome.skipped]
    assert len(redownloaded) == 1
    assert redownloaded[0].song.id == missing_song.id
    assert len(downloader.downloads) == 3
    state.close()


def test_failure_is_isolated_and_retryable(tmp_path: Path) -> None:
    pipeline, cfg, state, _client, downloader = _setup(tmp_path)
    artist = Artist(mbid="mb-1", name="Test Artist", score=100)
    result = pipeline.canonical(artist)
    downloader.fail_titles.add("Song B")
    targets = plan_targets(cfg.output_root, artist.name, result.songs)

    outcomes = pipeline.download_songs(artist, result.songs, targets)
    by_title = {outcome.song.title: outcome for outcome in outcomes}
    assert by_title["Song A"].ok
    assert not by_title["Song B"].ok
    assert "NO_MATCH" in (by_title["Song B"].error or "")
    assert [song.title for song in state.failed_songs(artist.mbid)] == ["Song B"]

    downloader.fail_titles.clear()
    retried = pipeline.download_songs(artist, state.failed_songs(artist.mbid), targets)
    assert retried[0].ok
    state.close()
