# Artist Collector

**Type an artist. Get their songs — the real ones. No remixes, no live versions, no duplicates. Just the songs, as MP3s, in one folder.**

Artist Collector is a Windows tool (CLI first, GUI later) that:

1. Resolves an artist (or songwriter) name against open music metadata.
2. Builds the **canonical tracklist** — every original studio song, deduplicated across albums, singles, EPs, compilations and reissues.
3. Lets you download everything, or cherry-pick songs.
4. Downloads each song as a tagged MP3 (with cover art) from YouTube via `yt-dlp`.
5. Drops everything into `<Music>\Artist Collector\<Artist Name>\`, files named `Artist - Song.mp3`.
6. Remembers what it already downloaded — re-runs are instant.

> **Status: MVP + portable exe.** CLI, desktop GUI, folder build, and a single-file portable `ArtistCollector.exe` are verified end-to-end: lone-file launch → one-time runtime bootstrap → real download with ID3 tags, cover art, and re-run skipping.

| Document | What's inside |
|---|---|
| [docs/SPEC.md](docs/SPEC.md) | The **what** — features, filtering & dedup rules, acceptance scenarios |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The **how** — modules, pipeline, external services, data model |
| [docs/ROADMAP.md](docs/ROADMAP.md) | The **when** — build phases and task checklist |
| [AGENT.md](AGENT.md) | Operating manual for AI coding agents working in this repo |

## TL;DR of the core rules

- **One copy of each song.** Same song on 3 albums? You get it once, from the original studio album.
- **Studio originals only (default).** Remixes, live versions, karaoke/instrumentals, demos, remasters, re-recordings, "slowed & reverb" junk — all excluded. Toggles exist for people who want them.
- **Nothing silently dropped.** Every excluded track carries a machine-readable reason and can be shown in the UI.
- **No playlists, no full-album rips.** YouTube results containing playlist/mix/compilation/1-hour junk are hard-rejected; the downloader never grabs a playlist.
- **Resumable.** A local state database means interrupted runs pick up where they left off.

## Usage

```powershell
# Preview an artist's canonical list (no downloads)
artist-collector search "Pink Floyd" --show-excluded

# Download everything into the artist folder
artist-collector download "Pink Floyd" --yes

# Pick songs interactively (number/range prompt), or only specific ones
artist-collector download "Gorillaz" --select
artist-collector download "Gorillaz" --only 1,3,5-8 --yes

# GUI: search → choose the right artist (when names collide) → tick songs or
# excluded tracks → "Add checked to cart" → browse the next artist → Cart tab →
# "Download cart". "Add song…" adds any YouTube search result or URL manually.

# Include categories that are excluded by default
artist-collector download "Nirvana" --keep live,remixes

# Retry just the songs that failed last time
artist-collector retry-failed "Pink Floyd"
```

### Desktop app

```powershell
.venv\Scripts\python -m pip install -e ".[gui]"
.venv\Scripts\artist-collector-gui.exe
```

Same engine as the CLI, with a checkbox song table, an **Excluded** tab showing why each track was filtered, live per-song progress, **Retry failed**, and a settings dialog for the output folder and `--keep`-style rules.

**Requirements:** Python 3.11+ and `ffmpeg` on `PATH` (e.g. `winget install Gyan.FFmpeg`), plus PySide6 for the GUI (`.[gui]` extra). Output goes to `%USERPROFILE%\Music\Artist Collector\<Artist>\` by default (`--output` to change it).

## Development

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m mypy
```

## Troubleshooting

- **"Failed to load Python DLL" / "can't find python314.dll"** — you're running the *folder* build without its files: don't run the exe from inside the zip, and don't copy just `ArtistCollector.exe`. Extract the whole folder, or use `dist\portable\ArtistCollector.exe` (the single-file build).
- **First run is downloading ~110 MB** — that's the one-time portable runtime (yt-dlp + ffmpeg). It's stored in `%LOCALAPPDATA%\ArtistCollector\runtime\` and only happens once.
- **`BOT_CHECK` / "Sign in to confirm you're not a bot"** — current yt-dlp needs its JavaScript challenge runtime (the `yt-dlp[default]` extra, which this project depends on and both builds bundle). If verification still appears, retry with browser cookies: the GUI offers one click ("Retry using cookies from Edge"), or run `--cookies-from-browser edge` / pass `--cookies path\to\cookies.txt`.
- **ffmpeg not found** — install ffmpeg (`winget install Gyan.FFmpeg`) or point `ARTIST_COLLECTOR_FFMPEG` at `ffmpeg.exe`. The packaged build bundles its own copy.
- **Age-restricted videos** — not supported in v1; they are recorded as `AGE_RESTRICTED` failures.
- **A song matched but the wrong version downloaded** — run `retry-failed` after lowering `--min-score`, or inspect the excluded report; the duration guardrail rejects mismatched lengths.

## Portable app

### Single portable exe (easiest)

`dist\portable\ArtistCollector.exe` — **one file, no installer, no Python**. Copy it anywhere and double-click it.

On first launch it downloads a one-time runtime (about 110 MB: yt-dlp + ffmpeg) into `%LOCALAPPDATA%\ArtistCollector\runtime\` and reuses it on every later launch. That's the only setup step; nothing is installed system-wide.

### Portable folder (fully offline bundle)

`dist\ArtistCollector-win64.zip` — extract the whole folder and run `ArtistCollector.exe`. ffmpeg and yt-dlp are already inside, so there is no first-run download.

> Don't run the exe from inside the zip and don't copy it out of its folder — this build needs the files next to it, and Windows will otherwise report a missing Python DLL. Use the single portable exe if you want a copy-anywhere file.

### Building them

```powershell
.\scripts\build-portable.ps1   # dist\portable\ArtistCollector.exe (single file)
.\scripts\fetch-ffmpeg.ps1     # one-time, for the folder build
.\scripts\build.ps1            # dist\ArtistCollector\ (folder build)
```

## Legal note

This tool converts YouTube audio to local MP3s for personal use. That may conflict with YouTube's Terms of Service and with copyright law depending on your jurisdiction and the content involved. Use responsibly. This project includes no sharing/streaming/torrent features and never will — it is a personal library tool.
