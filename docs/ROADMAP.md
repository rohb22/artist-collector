# Artist Collector — Roadmap

Phased build order. Each phase has a goal, a task checklist, and acceptance gates referencing the golden scenarios in `docs/SPEC.md` §7. Check tasks off (`- [x]`) in the same commit that lands them.

**Current status:** Phases 0–3c complete: CLI, GUI, folder build, portable exe, artist picker, cross-artist cart, manual song add, and app icon/version metadata are all verified end-to-end. Remaining: Phase 4 (songwriter mode) and optional polish.

---

## Phase 0 — Scaffolding

**Goal:** a runnable, lint-clean Python project with a stub CLI.

- [x] `pyproject.toml` (Python 3.11+, deps: yt-dlp, musicbrainzngs, mutagen, typer, rich, pydantic; dev: ruff, mypy, pytest)
- [x] `src/` layout per AGENT.md §7; `models.py` stubs with the types from ARCHITECTURE §4
- [x] `artist-collector --help` works (Typer stub)
- [x] `ruff check .`, `mypy src/`, `pytest` wired and green (empty)
- [x] `tests/golden/` directory + fixture conventions documented in a short `tests/README.md`
- [ ] CI later; not a Phase 0 blocker

**Done when:** `pip install -e ".[dev]"` + `artist-collector --help` succeed on a clean Windows machine. ✅

---

## Phase 1 — MVP happy path (CLI)

**Goal:** `artist-collector download "Some Artist" --yes` produces a folder of canonical, tagged MP3s.

- [x] `config.py` — defaults from SPEC F9 + config file round-trip
- [x] `http.py` — rate-limited + cached MusicBrainz client (User-Agent, 1 req/s + jitter)
- [x] `resolver/` — fuzzy search, auto-pick or disambiguation menu, MBID cache
- [x] `discography/` — release-group fetch, one release per RG, raw track harvest with source-preference labels
- [x] `filter/normalize.py` + exhaustive unit tests (SPEC F3.1: NFKC, qualifiers, feat. stripping, punctuation)
- [x] `filter/classify.py` + parametrized unit tests over the full qualifier table (SPEC F3.2)
- [x] `filter/dedupe.py` + unit tests for canonical pick order + same-name-distinct (SPEC F3.3)
- [x] `selection/` — numbered list + interactive number/range selection prompt, `--only`, `--yes`
- [x] `download/search.py` — query builder, `ytsearchN` candidate fetch, hard rejects, scorer, duration guardrail (unit-tested with recorded candidate fixtures)
- [x] `download/fetch.py` — yt-dlp subprocess wrapper, sanitized output path, tag + cover embed, verify file > 100 KB
- [x] `library/` — state DB schema (ARCHITECTURE §4), skip-existing, end-of-run report
- [x] `cli.py` — `search` + `download` commands, Rich table, live progress, exit codes (SPEC F8)
- [x] Golden scenarios G2, G3, G4 pass on mocked fixtures
- [x] G8 verified end-to-end on Windows (real download, ID3 + cover art, re-run skip)

**Done when:** G2–G4 + G8 pass and a real ~30-song artist downloads end-to-end on Windows. ✅

---

## Phase 2 — Robustness & honesty

**Goal:** the tool never loses a failure, and re-runs are instant.

- [x] Failure taxonomy implemented end-to-end (SPEC F5): per-song isolation, reasons recorded
- [x] `retry-failed` command + retry ladder (depth 5 → 10 → 15)
- [x] Warm-run speed: MBZ cache hit path (G5 ≤ 3s to list)
- [x] Deleted-file re-download (G7)
- [x] `--show-excluded` listing with reasons + `--keep` flags wired through the classifier
- [x] Disambiguation UX (G1) incl. messy input, typos
- [x] Golden scenarios G1, G5–G7, G9–G11 automated with fixtures
- [x] Report file written per SPEC F6; exit codes per F8

**Done when:** G1–G11 all green in CI-runnable form. ✅

---

## Phase 3 — GUI + packaging

**Goal:** double-clickable Windows app.

- [x] PySide6 shell: search bar → artist card → song table (SPEC F11)
- [x] Per-row checkboxes + Download all / Download selected; live per-song progress
- [x] Retry failed button + Excluded tab with reasons
- [x] Settings dialog bound to `config.py`
- [x] PyInstaller onedir build bundling ffmpeg + a `yt-dlp` helper; self-test and offscreen launch verified
- [x] Release zip (`dist\ArtistCollector-win64.zip`) + install notes in README

**Done when:** a non-technical user can install it and complete U1 and U2 without the CLI. ✅ *(packaged build launches, self-test passes, helper + ffmpeg bundled)*

---

## Phase 3b — Single portable exe

**Goal:** one copy-anywhere `.exe` with no installer and no first-run folder setup.

- [x] `runtime.py` — resolved data dir, bootstrap download of official `yt-dlp.exe` + portable ffmpeg with progress callbacks
- [x] GUI first-run setup dialog with live progress; downloads land in `%LOCALAPPDATA%\ArtistCollector\runtime\`
- [x] `download/fetch.py` discovers runtime ffmpeg/yt-dlp (bundled → runtime → PATH)
- [x] `scripts/build-portable.ps1` — PyInstaller **onefile, windowed**
- [x] Verified: lone exe copied to an empty folder, fresh data dir, bootstrap + real download, GUI launch
- [ ] Optional: code signing to remove SmartScreen warnings

---

## Phase 3c — Artist picker, cart, manual songs, icon

**Goal:** browse several artists before downloading, like a shopping cart.

- [x] Artist disambiguation dialog with metadata + release preview (same-name artists)
- [x] Persistent cart (SQLite) with add/remove/clear and dedupe
- [x] Add checked songs and cherry-picked excluded tracks to the cart
- [x] Manual song add (YouTube search or pasted URL) into the cart
- [x] Cart downloads grouped per artist folder; same-name artists get disambiguated folders
- [x] App icon + Windows version metadata embedded in both builds
- [x] Verified on the packaged exe (cart smoke, self-test, version metadata, GUI launch)

---

## Phase 4 — songwriter mode & stretch

**Goal:** `--songwriter` (U3) plus quality-of-life wins.

- [ ] MusicBrainz work-relationship fetch (writer credits → works → recordings/performers)
- [ ] Performer-based naming `Performer - Song.mp3`; cover collapsing (`COVER` exclusion + `--keep covers`)
- [ ] Coverage caveat surfaced in UI (writer credits are incomplete for pre-1990 pop)
- [ ] Golden G12
- [ ] Nice-to-haves (each optional, one PR each): `--quality 320`, age-restricted cookie support, Last.fm coverage fallback, `--prefer rerecords` toggle in GUI
