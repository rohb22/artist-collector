from __future__ import annotations

import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .discography import ProgressCallback, fetch_raw_tracks
from .download.fetch import Downloader, DownloadError
from .download.search import Candidate, pick_best
from .filter.dedupe import CanonicalResult, build_canonical
from .http import CACHE_TTL_S, MBClient
from .library.state import StateDB
from .models import Artist, CanonicalSong, CartSong, FailureReason, RawTrack
from .resolver import resolve, search_candidates

logger = logging.getLogger(__name__)

ResultCallback = Callable[["DownloadOutcome"], None]


@dataclass
class DownloadOutcome:
    song: CanonicalSong
    ok: bool
    skipped: bool = False
    path: Path | None = None
    youtube_id: str | None = None
    error: str | None = None
    score: float = 0.0


class Pipeline:
    """Composes resolution, discography fetching, canonicalization and downloads."""

    def __init__(
        self,
        cfg: Config,
        state: StateDB,
        client: MBClient | None = None,
        downloader: Downloader | None = None,
    ) -> None:
        self.cfg = cfg
        self.state = state
        self.client = client or MBClient(cache=state)
        self.downloader = downloader or Downloader(
            cookies_from_browser=cfg.cookies_from_browser,
            cookies_file=cfg.cookies_file,
        )

    # -- resolution & canonical tracklist ---------------------------------

    def resolve(
        self,
        query: str,
        chooser: Callable[[list[Artist]], Artist] | None = None,
        auto: bool = False,
    ) -> Artist:
        artist = resolve(query, self.client, chooser=chooser, auto=auto)
        self.state.save_artist(artist)
        return artist

    def candidates(self, query: str) -> list[Artist]:
        return search_candidates(query, self.client)

    def canonical(
        self,
        artist: Artist,
        progress: ProgressCallback | None = None,
    ) -> CanonicalResult:
        cache_key = f"raw_tracks:{artist.mbid}"
        cached = self.state.cache_get(cache_key, CACHE_TTL_S)
        if cached:
            raw_tracks = [RawTrack(**entry) for entry in cached]
        else:
            raw_tracks = fetch_raw_tracks(artist, self.client, progress=progress)
            payload = json.dumps([track.model_dump(mode="json") for track in raw_tracks])
            self.state.cache_set(cache_key, payload)

        result = build_canonical(
            artist.name,
            artist.mbid,
            raw_tracks,
            keep=frozenset(self.cfg.keep),
        )
        self.state.upsert_songs(result.songs)
        return result

    # -- downloads ---------------------------------------------------------

    def download_songs(
        self,
        artist: Artist,
        songs: list[CanonicalSong],
        targets: dict[str, Path],
        on_result: ResultCallback | None = None,
    ) -> list[DownloadOutcome]:
        workers = max(1, min(self.cfg.concurrency, 4))
        outcomes: list[DownloadOutcome] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(self._download_one, artist.name, song, targets[song.id]): song
                for song in songs
            }
            for future in as_completed(futures):
                outcome = future.result()
                outcomes.append(outcome)
                if on_result is not None:
                    on_result(outcome)
        return outcomes

    def _download_one(
        self,
        artist_name: str,
        song: CanonicalSong,
        target: Path,
        youtube_id: str | None = None,
    ) -> DownloadOutcome:
        if target.exists() and target.stat().st_size > 100_000:
            return DownloadOutcome(song=song, ok=True, skipped=True, path=target)
        existing = self.state.last_success(song.id)
        if existing is not None and existing.exists():
            return DownloadOutcome(song=song, ok=True, skipped=True, path=existing)

        try:
            if youtube_id:
                candidate = Candidate(
                    video_id=youtube_id,
                    title=song.title,
                    duration_s=song.duration_s,
                    channel="",
                )
                score = 1.0
            else:
                best = self._search_with_ladder(artist_name, song)
                if best is None:
                    message = "no YouTube candidate above the minimum score"
                    self.state.record_attempt(
                        song.id, False, None, FailureReason.NO_MATCH.value, message, None
                    )
                    return DownloadOutcome(
                        song=song,
                        ok=False,
                        error=f"{FailureReason.NO_MATCH.value}: {message}",
                    )
                candidate, score = best

            path = self.downloader.download(candidate, target, artist_name, song)
            self.state.record_attempt(song.id, True, candidate.video_id, None, None, str(path))
            return DownloadOutcome(
                song=song,
                ok=True,
                path=path,
                youtube_id=candidate.video_id,
                score=score,
            )
        except DownloadError as exc:
            self.state.record_attempt(
                song.id, False, None, exc.reason.value, str(exc), None
            )
            return DownloadOutcome(song=song, ok=False, error=f"{exc.reason.value}: {exc}")
        except Exception as exc:  # unexpected failures must not kill the run
            logger.exception("Unexpected failure downloading %s", song.title)
            self.state.record_attempt(
                song.id, False, None, FailureReason.NETWORK.value, str(exc), None
            )
            return DownloadOutcome(song=song, ok=False, error=str(exc))

    def _search_with_ladder(
        self, artist_name: str, song: CanonicalSong
    ) -> tuple[Candidate, float] | None:
        depths = sorted({self.cfg.search_depth, 10, 15})
        for depth in depths:
            candidates = self.downloader.search(artist_name, song.title, depth)
            pick = pick_best(
                candidates,
                artist_name,
                song.title,
                song.duration_s,
                self.cfg.min_score,
            )
            if pick.candidate is not None:
                return pick.candidate, pick.score
        return None

    def download_cart(
        self,
        items: list[CartSong],
        targets: dict[str, Path],
        on_result: ResultCallback | None = None,
    ) -> list[DownloadOutcome]:
        """Download mixed-artist cart items; each keeps its own artist folder/tags."""
        workers = max(1, min(self.cfg.concurrency, 4))
        outcomes: list[DownloadOutcome] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(
                    self._download_one,
                    item.artist_name,
                    self._as_song(item),
                    targets[item.id],
                    item.youtube_id or None,
                ): item
                for item in items
            }
            for future in as_completed(futures):
                outcome = future.result()
                outcomes.append(outcome)
                if on_result is not None:
                    on_result(outcome)
        return outcomes

    @staticmethod
    def _as_song(item: CartSong) -> CanonicalSong:
        return CanonicalSong(
            id=item.id,
            artist_mbid=item.artist_mbid or "manual",
            norm_key=item.norm_key,
            title=item.title,
            album=item.album,
            year=item.year,
            duration_s=item.duration_s,
            rg_id=item.rg_id,
        )
