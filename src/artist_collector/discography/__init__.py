from __future__ import annotations

import logging
from collections.abc import Callable

from ..http import MBClient
from ..models import Artist, RawTrack

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int, str], None]


def fetch_raw_tracks(
    artist: Artist,
    client: MBClient,
    progress: ProgressCallback | None = None,
) -> list[RawTrack]:
    """Fetch every track the artist appears on, one chosen release per release group."""
    groups = client.list_release_groups(artist.mbid)
    total = len(groups)
    tracks: list[RawTrack] = []
    for index, group in enumerate(groups, start=1):
        try:
            release = client.pick_release(group.id)
            if release is not None:
                tracks.extend(client.list_tracks(group, release))
        except Exception as exc:  # network/API hiccup on one release must not kill the run
            logger.warning("Skipping %s (%s): %s", group.title, group.type.value, exc)
        if progress is not None:
            progress(index, total, group.title)
    return tracks
