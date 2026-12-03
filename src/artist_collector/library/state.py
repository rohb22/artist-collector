from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..models import Artist, CanonicalSong, CartSong

_SCHEMA = """
CREATE TABLE IF NOT EXISTS artists (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    disambiguation TEXT DEFAULT '',
    resolved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS songs (
    id TEXT PRIMARY KEY,
    artist_id TEXT NOT NULL,
    norm_key TEXT NOT NULL,
    title TEXT NOT NULL,
    album TEXT DEFAULT '',
    year INTEGER,
    duration_s INTEGER,
    feature TEXT,
    rg_id TEXT DEFAULT '',
    flags TEXT DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_songs_artist ON songs (artist_id);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    song_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    ok INTEGER NOT NULL,
    youtube_id TEXT,
    reason TEXT,
    error TEXT,
    path TEXT
);
CREATE INDEX IF NOT EXISTS idx_attempts_song ON attempts (song_id);
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cart (
    id TEXT PRIMARY KEY,
    artist_id TEXT DEFAULT '',
    artist_name TEXT NOT NULL,
    artist_note TEXT DEFAULT '',
    norm_key TEXT NOT NULL,
    title TEXT NOT NULL,
    album TEXT DEFAULT '',
    year INTEGER,
    duration_s INTEGER,
    rg_id TEXT DEFAULT '',
    source TEXT DEFAULT 'discography',
    youtube_id TEXT DEFAULT '',
    added_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


class StateDB:
    """SQLite persistence: resolved artists, songs, attempts and the API cache."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- artists -----------------------------------------------------------

    def save_artist(self, artist: Artist) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO artists (id, name, disambiguation, resolved_at)"
                " VALUES (?, ?, ?, ?)",
                (artist.mbid, artist.name, artist.disambiguation, _now()),
            )
            self._conn.commit()

    # -- songs -------------------------------------------------------------

    def upsert_songs(self, songs: list[CanonicalSong]) -> None:
        rows = [
            (
                song.id,
                song.artist_mbid,
                song.norm_key,
                song.title,
                song.album,
                song.year,
                song.duration_s,
                song.feature,
                song.rg_id,
                json.dumps(song.flags),
            )
            for song in songs
        ]
        with self._lock:
            self._conn.executemany(
                "INSERT OR REPLACE INTO songs"
                " (id, artist_id, norm_key, title, album, year, duration_s, feature, rg_id, flags)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            self._conn.commit()

    def get_songs(self, artist_id: str) -> list[CanonicalSong]:
        with self._lock:
            cursor = self._conn.execute(
                "SELECT * FROM songs WHERE artist_id = ? ORDER BY title COLLATE NOCASE",
                (artist_id,),
            )
            rows = cursor.fetchall()
        return [_song_from_row(row) for row in rows]

    # -- attempts ----------------------------------------------------------

    def record_attempt(
        self,
        song_id: str,
        ok: bool,
        youtube_id: str | None = None,
        reason: str | None = None,
        error: str | None = None,
        path: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO attempts (song_id, ts, ok, youtube_id, reason, error, path)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (song_id, _now(), 1 if ok else 0, youtube_id, reason, error, path),
            )
            self._conn.commit()

    def last_success(self, song_id: str) -> Path | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT path FROM attempts WHERE song_id = ? AND ok = 1"
                " ORDER BY ts DESC, id DESC LIMIT 1",
                (song_id,),
            ).fetchone()
        if row is None or not row["path"]:
            return None
        return Path(row["path"])

    def failed_songs(self, artist_id: str) -> list[CanonicalSong]:
        with self._lock:
            cursor = self._conn.execute(
                "SELECT * FROM songs s WHERE s.artist_id = ?"
                " AND EXISTS (SELECT 1 FROM attempts a WHERE a.song_id = s.id AND a.ok = 0)"
                " AND NOT EXISTS (SELECT 1 FROM attempts a WHERE a.song_id = s.id AND a.ok = 1)"
                " ORDER BY s.title COLLATE NOCASE",
                (artist_id,),
            )
            rows = cursor.fetchall()
        return [_song_from_row(row) for row in rows]

    # -- cache -------------------------------------------------------------

    def cache_get(self, key: str, ttl_s: int) -> Any | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload, fetched_at FROM cache WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        try:
            fetched_at = datetime.fromisoformat(row["fetched_at"])
        except ValueError:
            return None
        age = (datetime.now(UTC) - fetched_at).total_seconds()
        if age > ttl_s:
            return None
        try:
            return json.loads(row["payload"])
        except json.JSONDecodeError:
            return None

    def cache_set(self, key: str, payload: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO cache (key, payload, fetched_at) VALUES (?, ?, ?)",
                (key, payload, _now()),
            )
            self._conn.commit()

    # -- cart --------------------------------------------------------------

    def add_cart(self, item: CartSong) -> bool:
        """Add to the cart; returns False when the song is already present."""
        with self._lock:
            existing = self._conn.execute(
                "SELECT 1 FROM cart WHERE lower(artist_name) = lower(?)"
                " AND norm_key = ? LIMIT 1",
                (item.artist_name, item.norm_key),
            ).fetchone()
            if existing:
                return False
            self._conn.execute(
                "INSERT INTO cart (id, artist_id, artist_name, artist_note, norm_key, title,"
                " album, year, duration_s, rg_id, source, youtube_id, added_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    item.artist_mbid,
                    item.artist_name,
                    item.artist_note,
                    item.norm_key,
                    item.title,
                    item.album,
                    item.year,
                    item.duration_s,
                    item.rg_id,
                    item.source,
                    item.youtube_id,
                    _now(),
                ),
            )
            self._conn.commit()
        return True

    def list_cart(self) -> list[CartSong]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM cart ORDER BY added_at, rowid"
            ).fetchall()
        return [_cart_from_row(row) for row in rows]

    def remove_cart(self, ids: list[str]) -> None:
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        with self._lock:
            self._conn.execute(
                f"DELETE FROM cart WHERE id IN ({placeholders})",  # noqa: S608 - placeholders only
                ids,
            )
            self._conn.commit()

    def clear_cart(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM cart")
            self._conn.commit()


def _song_from_row(row: sqlite3.Row) -> CanonicalSong:
    try:
        flags = json.loads(row["flags"] or "[]")
    except json.JSONDecodeError:
        flags = []
    return CanonicalSong(
        id=row["id"],
        artist_mbid=row["artist_id"],
        norm_key=row["norm_key"],
        title=row["title"],
        album=row["album"] or "",
        year=row["year"],
        duration_s=row["duration_s"],
        feature=row["feature"],
        rg_id=row["rg_id"] or "",
        flags=flags,
    )


def _cart_from_row(row: sqlite3.Row) -> CartSong:
    return CartSong(
        id=row["id"],
        artist_mbid=row["artist_id"] or "",
        artist_name=row["artist_name"],
        artist_note=row["artist_note"] or "",
        norm_key=row["norm_key"],
        title=row["title"],
        album=row["album"] or "",
        year=row["year"],
        duration_s=row["duration_s"],
        rg_id=row["rg_id"] or "",
        source=row["source"] or "discography",
        youtube_id=row["youtube_id"] or "",
    )
