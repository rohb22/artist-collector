# AGENT.md — Operating Manual for AI Coding Agents

You are an AI coding agent working on **Artist Collector**. Read this file before writing any code. It tells you what the project is, what the rules are, and where the deeper documentation lives.

## 1. Project snapshot

- **What:** A Windows tool where the user types an artist (or songwriter) name and gets that artist's complete set of *original studio songs* downloaded as tagged MP3s into a folder named after the artist. No remixes, no live versions, no karaoke, no duplicates, no playlist rips.
- **Status:** Specification stage. No code exists yet. The documents are the source of truth — do not invent behavior that contradicts them.
- **Stack (decided):** Python 3.11+, `yt-dlp` (YouTube search + audio download), MusicBrainz API for discography, SQLite for state, Typer + Rich for the CLI, PySide6 for the GUI (Phase 3), PyInstaller for packaging.
- **Platform:** Windows 10/11 first. Use `pathlib` everywhere; never assume POSIX paths or permissions.

## 2. Read order

1. This file.
2. `docs/SPEC.md` — the product behavior. The filtering/dedup rules in F3 are the heart of the product.
3. `docs/ARCHITECTURE.md` — module boundaries, data flow, external services.
4. `docs/ROADMAP.md` — pick tasks only from the current phase's checklist. Check tasks off as you complete them.

If code and docs disagree, **the SPEC wins**. If you must change behavior, update the SPEC in the same commit.

## 3. The ten commandments (do not break these)

1. **One canonical copy per song.** The tool never outputs the same song twice, no matter how many albums/singles/compilations it appears on.
2. **Studio originals only, by default.** Remixes, live, karaoke/instrumental, demo, remaster, re-recording, meme variants ("slowed", "sped up", "nightcore", "1 hour") are excluded — but every rule has a `--keep` toggle where sensible.
3. **Never silently drop a track.** Every excluded track is recorded with a machine-readable `reason` enum and surfaced when the user asks.
4. **No playlists, ever.** YouTube candidates with playlist/mix/compilation/full-album patterns are hard-rejected, and `--no-playlist` is always passed to yt-dlp.
5. **Duration is truth.** If the metadata duration for a song is known, reject any YouTube candidate whose duration differs by more than 30 seconds.
6. **The download engine is `yt-dlp`. Period.** Do not implement third-party "ytmp3" website scraping — it is fragile, CAPTCHA-ridden, and explicitly rejected in ARCHITECTURE §11. If asked to switch, stop and discuss with the user first.
7. **Runs are idempotent.** State lives in SQLite; a re-run skips already-downloaded songs and finishes in seconds.
8. **Filenames must be Windows-legal.** Sanitize `< > : " / \ | ? *`, control chars, trailing dots/spaces, and reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1–9`, `LPT1–9`). Keep full paths under 180 chars.
9. **No network call without rate limiting and caching.** MusicBrainz: max 1 req/sec with jitter, cache responses in the state DB (TTL 7 days).
10. **No new third-party service, dependency, or API key without updating `docs/ARCHITECTURE.md` first.**

## 4. Filtering cheat sheet (full normative rules live in SPEC §F3)

| Title qualifier examples | Category | Default |
|---|---|---|
| remix, mix, edit, extended, club/dub mix, VIP, bootleg, mashup, rework, acoustic version | `REMIX` / `ALT_RENDITION` | exclude |
| live, live at/from, unplugged, tour version | `LIVE` | exclude |
| session (Peel Session, Live Lounge, Spotify Sessions) | `SESSION` | exclude |
| instrumental, karaoke, backing track, in the style of | `INSTRUMENTAL` | exclude |
| demo, rough mix, alternate take, outtake, early version, unreleased | `DEMO` | exclude |
| remaster(ed), deluxe, reissue, expanded | `REMASTER` | dedupe — prefer original |
| Taylor's Version, re-recorded, (YYYY version) | `RE_RECORD` | exclude — prefer earliest recording |
| slowed, sped up, nightcore, 8D, 1 hour, loop | `MEME` | exclude |
| intro, outro, interlude, skit, segue, commentary — **and** duration < 120s | `NON_SONG` | exclude |
| feat. / ft. / with / & | `FEATURE` | keep on canonical version only |
| holiday albums | **not excluded** — they are legit studio material | keep |

Duplicate grouping key = normalized title (NFKC → lowercase → strip diacritics → strip bracketed qualifiers → strip feat. parts → strip punctuation → collapse whitespace). Canonical pick: studio album > single > EP > soundtrack > compilation; then earliest release date; then non-remastered release.

## 5. Environment & commands

- Python 3.11+ in a venv. Install for dev: `pip install -e ".[dev]"` (dev extras: `ruff`, `mypy`, `pytest`).
- **yt-dlp must be installed with its `default` extra** (`yt-dlp[default]`, which pulls `yt-dlp-ejs`). Bare `yt-dlp` lacks the JS challenge runtime and triggers YouTube bot checks. The dependency is declared correctly in `pyproject.toml`; never install bare yt-dlp over it.
- GUI (optional): `pip install -e ".[dev,gui]"`, then `artist-collector-gui`. The GUI reuses `Pipeline` unchanged — keep business logic out of `gui/`.
- CLI entry point (planned): `artist-collector` (Typer). Run via `python -m artist_collector` during development.
- `ffmpeg` must be on PATH (yt-dlp needs it for MP3 conversion + embedding). In dev, document this; for packaging, bundle it.
- Tests: `pytest`. Golden scenarios from SPEC §7 live in `tests/golden/` as mocked end-to-end pipelines — any change to filtering or scoring must keep them green.
- Lint/type gate: `ruff check .` and `mypy src/` must be clean before committing.
- Commits: Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`). Small commits. Update the ROADMAP checkbox in the same commit that lands the task.

## 6. Conventions

- `pathlib.Path` for all filesystem work. UTF-8 everywhere. No string-concatenated paths.
- Domain models are typed dataclasses/pydantic models in `models.py` (`Artist`, `ReleaseGroup`, `RawTrack`, `CanonicalSong`). Changing the `Song`/`CanonicalSong` schema requires a SPEC update.
- Typed exceptions per module. No bare `except:` — download failures are *expected* and must be captured as reasons, not crashes.
- Logging (stdlib `logging`, rotating file in `%LOCALAPPDATA%\ArtistCollector\logs`) — never `print()` from library code. Only the CLI/GUI layer talks to the user.
- Secrets only via `.env` / config — never committed. (MVP needs no keys: MusicBrainz and Cover Art Archive are keyless. Keep it that way as long as possible.)
- Every MusicBrainz request carries a descriptive User-Agent like `ArtistCollector/0.1 ( https://github.com/you/artist-collector )`.

## 7. Planned repository layout

```
src/artist_collector/
  __init__.py
  models.py          # typed domain models
  config.py          # config file + CLI flag mapping
  runtime.py         # portable runtime bootstrap (yt-dlp + ffmpeg) for the onefile build
  resolver/          # artist name -> MusicBrainz artist (disambiguation)
  discography/       # MusicBrainz release-groups -> releases -> raw tracks
  filter/            # title normalizer, qualifier classifier, deduper
  selection/         # which songs the user chose
  download/          # yt-dlp wrapper: search, score, download, tag
  library/           # output folder, naming, state DB, skip-existing
  cli.py             # Typer app
  gui/               # PySide6 (Phase 3)
tests/
  unit/
  golden/            # SPEC §7 acceptance scenarios, mocked externals
scripts/             # build.ps1 (folder), build-portable.ps1 (onefile), fetch-ffmpeg.ps1, entry points
assets/              # icon.png/icon.ico + Windows version metadata
docs/
```

## 8. Guardrails — hard nos

- **No scraping of ytmp3-style converter websites.** Use yt-dlp only (see Commandment 6).
- **No P2P, torrent, upload, or sharing features — ever.** Personal-use tool.
- **Do not commit** secrets, `output/`, `*.db`, `*.mp3`, or vendored binaries (the `.gitignore` already blocks these).
- **Don't re-architect unilaterally.** Bigger changes (new service, new schema, new phase) get raised with the user first.
- **No telemetry or analytics of any kind.**

## 9. Definition of done (every task)

1. Feature/fix implemented per SPEC, with unit tests for new logic.
2. All golden scenarios pass (`pytest tests/golden/`).
3. `ruff check .` and `mypy src/` clean.
4. `docs/SPEC.md` updated if behavior changed; ROADMAP checkbox ticked.
5. Manual smoke run on Windows of the affected CLI path, documented in the PR/commit message.
