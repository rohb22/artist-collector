# Artist Collector — Architecture

Companion to `docs/SPEC.md` (the *what*). This is the *how*. Status: design stage — code must follow these module boundaries.

---

## 1. System context

```
User
 │
 ▼
CLI (Typer/Rich) ────── GUI (PySide6, Phase 3)
 │
 ▼
Orchestrator  (runs the pipeline, retry ladder, exit codes)
 ├─► Resolver ─────────► MusicBrainz  (artist search, disambiguation)
 ├─► Discography ───────► MusicBrainz  (release-groups → releases → tracks)
 ├─► Filter ────────────► in-process   (normalize → classify → dedupe → canonical pick)
 ├─► Selection ─────────► chosen song ids
 ├─► Downloader ────────► yt-dlp (ytsearchN candidates → score → download)
 │                          └─► ffmpeg (MP3 convert + ID3 + cover embed)
 │                          └─► Cover Art Archive (album art)
 └─► Library ───────────► SQLite state + output filesystem + report writer
```

All external calls flow through a shared `http.py` client with rate limiting (1 req/s + jitter for MusicBrainz) and a 7-day response cache backed by the state DB.

---

## 2. Modules

| Module | Responsibility | Key deps |
|---|---|---|
| `models.py` | Typed domain objects: `Artist`, `ReleaseGroup`, `RawTrack`, `CanonicalSong`, `ExcludedTrack`, `ExclusionReason`, `FailureReason` | pydantic |
| `config.py` | Config file load/merge with CLI flags (SPEC F9) | — |
| `resolver/` | Name → MusicBrainz artist. Fuzzy scoring, disambiguation menu, MBID cache | `musicbrainzngs` |
| `discography/` | MBID → release groups → chosen release per group → raw tracks. Enforces RG source-preference labels | `musicbrainzngs` |
| `filter/` | The brain. `normalize.py` (grouping key), `classify.py` (qualifiers → reason enums), `dedupe.py` (group + canonical pick). Pure functions — no I/O, fully unit-testable | — |
| `selection/` | Holds the chosen song-id set; interactive checkbox renderer (CLI) | `rich` |
| `download/` | Query builder, candidate fetch via `yt-dlp ytsearchN`, hard-reject list, scorer, duration guardrail, downloader, tagger | `yt-dlp`, `ffmpeg` |
| `library/` | Sanitized paths, collision handling, skip-existing logic, state DB, end-of-run report | `sqlite3`, `mutagen` |
| `cli.py` / `gui/` | Presentation only. No business logic lives here | Typer / PySide6 |

**Dependency rule:** `filter/` is pure (no network, no filesystem). `download/` and `discography/` never import each other. Only `orchestrator` composes everything.

---

## 3. Pipeline (data flow)

```
1. resolve(name)                  → Artist (mbid)
2. fetch_release_groups(artist)   → [ReleaseGroup]          # one chosen release per RG
3. harvest(raw tracks)            → [RawTrack]               # title, album, type, date, duration
4. normalize + classify           → tracks carry reason enum
5. group by normalized key        → duplicate groups
6. pick canonical per group       → [CanonicalSong], [ExcludedTrack(reason, canonical_ptr)]
7. selection                      → chosen ids
8. per song (worker pool, N=2):
     build_query → ytsearchN → hard rejects → score → best ≥ min_score
     → yt-dlp download to our sanitized path → tag + cover → verify → record attempt
9. report + exit code             (SPEC F8)
```

Every stage writes its intermediate results into the state DB, so stages 1–6 are skippable on warm runs (cache hit) and stage 8 is resumable per song.

---

## 4. Data model

### Domain objects (pydantic, in `models.py`)

```
Artist(mbid, name, disambiguation, type_, lifespan, resolved_at)
ReleaseGroup(id, title, type_[album|single|ep|compilation|live|remix|soundtrack|mixtape|dj_mix|other],
            first_release_date, source_rank)
RawTrack(title, album_title, rg_type, release_date, duration_s?, position)
CanonicalSong(id, artist_mbid, title, album, year, duration_s?, feature?, flags)
ExcludedTrack(raw_title, album, reason: ExclusionReason, canonical_id?, duration_s?, rg_id?)
CartSong(id, artist_mbid, artist_name, artist_note, norm_key, title, album, year,
         duration_s?, rg_id?, source[discography|excluded|manual], youtube_id?)
```

`ExclusionReason` enum: `REMIX, LIVE, ALT_RENDITION, SESSION, INSTRUMENTAL, DEMO, RE_RECORD, MEME, NON_SONG, DUPLICATE, COVER(songwriter mode)`

`FailureReason` enum: `NO_MATCH, GEOBLOCKED, UNAVAILABLE, AGE_RESTRICTED, BOT_CHECK, NETWORK, CONVERT_ERROR`

### SQLite schema (`library.db`)

```sql
artists(id TEXT PK, name TEXT, disambiguation TEXT, resolved_at TEXT)
songs(id TEXT PK, artist_id TEXT, norm_key TEXT, title TEXT, album TEXT,
      year INTEGER, duration_s INTEGER, feature TEXT, flags TEXT)
attempts(song_id TEXT, ts TEXT, ok INTEGER, youtube_id TEXT, error TEXT, path TEXT)
cache(key TEXT PK, payload TEXT, fetched_at TEXT)   -- MusicBrainz responses, TTL 7d
cart(id TEXT PK, artist_id TEXT, artist_name TEXT, artist_note TEXT, norm_key TEXT,
     title TEXT, album TEXT, year INTEGER, duration_s INTEGER, rg_id TEXT,
     source TEXT, youtube_id TEXT, added_at TEXT)
```

---

## 5. External services

| Service | Used for | Auth | Notes |
|---|---|---|---|
| **MusicBrainz** | Artist resolution, full discography | none (descriptive User-Agent required) | 1 req/s + jitter; official rate limit; cache aggressively |
| **Cover Art Archive** | Album front art for ID3 embedding | none | Same infrastructure as MusicBrainz; fall back to YouTube thumbnail |
| **YouTube** (via `yt-dlp`) | Candidate search + audio download | none | `ytsearchN:` extractor; `--no-playlist`; duration guardrail does the anti-live/remix work |
| **ffmpeg** | MP3 conversion, ID3, cover embedding | — | Must be on PATH in dev; bundled in the packaged app |
| *Later, optional:* Last.fm, Discogs | Coverage fallback when MusicBrainz is sparse | API key | Only if G-scenarios expose real gaps; requires ARCHITECTURE update first |

No other network calls exist in the system. No telemetry.

---

## 6. yt-dlp integration details

1. **Candidate fetch** (no browser, no API key): `yt-dlp ytsearch{N}:{query} --flat-playlist --dump-single-json` → parsed candidates (title, duration, channel, url).
2. **Hard rejects** (SPEC F5.3) applied before scoring — playlist/album/mix/loop/meme patterns are never even scored.
3. **Download**: `yt-dlp -x --audio-format mp3 --audio-quality 0 --no-playlist --embed-metadata --embed-thumbnail -o "<sanitized_dir>/<Artist - Song>.%(ext)s" {url}` — our code supplies the full sanitized path; yt-dlp's naming templates are never trusted with artist-provided strings.
4. **Tagging**: after download, `mutagen` sets title/artist/album/year definitively (yt-dlp embeds, but our metadata is the authoritative one), and embeds the RG front cover.
5. **Retry ladder per song**: depth 5 → 10 → 15. A failed final attempt records `NO_MATCH` + reason; the run continues (never throws upward).
6. **Isolation**: each download is a subprocess — a yt-dlp crash can't take down the app; it becomes a `FailureReason`.
7. **Bot checks**: yt-dlp requires a JS challenge runtime; the app depends on `yt-dlp[default]` (EJS) so this is present in dev and bundled into the frozen `yt-dlp.exe` helper. If YouTube still answers "Sign in to confirm you're not a bot", it is recorded as `BOT_CHECK`; users pass `--cookies-from-browser <browser>` (yt-dlp extracts only YouTube cookies) or `--cookies path\to\cookies.txt`. Cookie flags are added to both search and download commands. The GUI auto-detects installed browsers and offers a one-click retry.

---

## 7. Concurrency & politeness

- Downloads: `ThreadPoolExecutor(max_workers=2, cap 4)` around the subprocess calls.
- Searches: serial (one `ytsearchN` per song is already N results deep).
- MusicBrainz: token-bucket 1 req/s with ±20% jitter, backed by the response cache.
- No parallel hammering of YouTube beyond the worker pool; the tool is deliberately patient.

---

## 8. Configuration, state & logs (Windows locations)

| Item | Path |
|---|---|
| Config | `%APPDATA%\ArtistCollector\config.json` |
| State DB | `%LOCALAPPDATA%\ArtistCollector\library.db` |
| Logs | `%LOCALAPPDATA%\ArtistCollector\logs\` (rotating, 5 × 2 MB) |
| Output | `%USERPROFILE%\Music\Artist Collector\<Artist>\` (configurable) |

All paths via `pathlib`; long-path safety by keeping generated full paths ≤ 180 chars (truncate the *song* part, never the artist folder).

---

## 9. Packaging

- **PyInstaller, onedir mode** (onedir bundles `ffmpeg.exe` cleanly and starts faster than onefile): produces `ArtistCollector/ArtistCollector.exe`.
- `--collect-all` for yt-dlp's extractor modules; verify the packaged exe can still `ytsearch`.
- No admin rights needed; no registry writes; clean uninstall = delete folder + AppData dirs.
- Python 3.11+ pinned in `pyproject.toml`.

---

## 10. Risks & mitigations

| Risk | Mitigation |
|---|---|
| MusicBrainz coverage gaps for an artist | Tracks that only exist on live/remix releases are excluded with an explanatory note; optional Last.fm/Discogs fallback (later) |
| YouTube search drift / takedowns | Retry ladder + failure reasons + `retry-failed`; nothing silent |
| A "clean-looking" remix sneaking into results | Duration guardrail (30s) + hard-reject patterns + golden scenarios G9/G10 regression-test it |
| Windows filename weirdness (reserved names, Unicode, long paths) | Central `sanitize()` unit-tested exhaustively, incl. `CON`, `AUX`, trailing dots, emoji titles |
| yt-dlp breakage after YouTube changes | Pin a known-good version range; `pip install -U yt-dlp` is the documented fix |
| YouTube bot-check ("Sign in to confirm you're not a bot") | Root fix: depend on `yt-dlp[default]` (EJS runtime) and bundle it into the frozen helper; leftover cases fall back to `BOT_CHECK` + one-click browser cookies |

---

## 11. Alternatives considered

| Alternative | Verdict |
|---|---|
| **Third-party "ytmp3" converter websites** (what the user originally referenced) | **Rejected.** CAPTCHAs, rate limits, DOM churn, popups, services die weekly; impossible to script reliably. yt-dlp performs the identical YouTube→MP3 job locally, legally distributable, and maintained at scale. Site-based adapters may be added only as non-default plugins, if ever. |
| Direct stream ripping without YouTube search | Rejected — no ranking signal, no dedup anchor; we need search to find the *best official upload*. |
| Spotify API as discography source | Rejected for v1 — OAuth friction for a local tool; MusicBrainz covers discography keylessly. |
| Electron GUI | Rejected — 200 MB runtime for a table view. PySide6 or Tauri only (decision D1). |
| Tagging via pure-Python without mutagen | Rejected — mutagen is the battle-tested ID3 path; less code to own. |
