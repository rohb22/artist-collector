from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, Field

from .models import ExclusionReason

APP_NAME = "ArtistCollector"


def _appdata_dir() -> Path:
    base = os.environ.get("APPDATA")
    return Path(base) / APP_NAME if base else Path.home() / ".config" / APP_NAME


def _localappdata_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / APP_NAME if base else Path.home() / ".local" / "share" / APP_NAME


def config_path() -> Path:
    return _appdata_dir() / "config.json"


def state_path() -> Path:
    return _localappdata_dir() / "library.db"


def logs_dir() -> Path:
    return _localappdata_dir() / "logs"


KEEP_LABELS: dict[str, ExclusionReason] = {
    "remixes": ExclusionReason.REMIX,
    "live": ExclusionReason.LIVE,
    "acoustic": ExclusionReason.ALT_RENDITION,
    "sessions": ExclusionReason.SESSION,
    "instrumentals": ExclusionReason.INSTRUMENTAL,
    "demos": ExclusionReason.DEMO,
    "interludes": ExclusionReason.NON_SONG,
    "rerecords": ExclusionReason.RE_RECORD,
}


def parse_keep(text: str | None) -> set[ExclusionReason]:
    """Parse a comma-separated --keep value like 'live,remixes'."""
    if not text:
        return set()
    keep: set[ExclusionReason] = set()
    for raw in text.split(","):
        name = raw.strip().lower()
        if not name:
            continue
        reason = KEEP_LABELS.get(name)
        if reason is None:
            valid = ", ".join(sorted(KEEP_LABELS))
            raise ValueError(f'Unknown --keep value "{raw}". Valid values: {valid}')
        keep.add(reason)
    return keep


class Config(BaseModel):
    output_root: Path = Field(
        default_factory=lambda: Path.home() / "Music" / "Artist Collector"
    )
    audio_quality: str = "0"
    search_depth: int = 5
    min_score: float = 0.55
    concurrency: int = 2
    keep: set[ExclusionReason] = Field(default_factory=set)
    prefer_rerecords: bool = False
    cookies_from_browser: str = ""
    cookies_file: str = ""

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        target = path or config_path()
        if not target.exists():
            return cls()
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        return cls(**data)

    def save(self, path: Path | None = None) -> None:
        target = path or config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.model_dump(mode="json"), indent=2)
        target.write_text(payload, encoding="utf-8")
