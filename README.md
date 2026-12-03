# Artist Collector

**Type an artist. Get their songs — the real ones. No remixes, no live versions, no duplicates. Just the songs, as MP3s, in one folder.**

Artist Collector is a Windows tool (CLI first, GUI later) that:

1. Resolves an artist (or songwriter) name against open music metadata.
2. Builds the **canonical tracklist** — every original studio song, deduplicated across albums, singles, EPs, compilations and reissues.
3. Lets you download everything, or cherry-pick songs.
4. Downloads each song as a tagged MP3 (with cover art) from YouTube via `yt-dlp`.
5. Drops everything into `<Music>\Artist Collector\<Artist Name>\`, files named `Artist - Song.mp3`.
6. Remembers what it already downloaded — re-runs are instant.

> **Status: specification stage.** No code yet. These documents are the source of truth for what gets built.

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

# Include categories that are excluded by default
artist-collector download "Nirvana" --keep live,remixes

# Retry just the songs that failed last time
artist-collector retry-failed "Pink Floyd"
```

**Requirements:** Python 3.11+ and `ffmpeg` on `PATH` (e.g. `winget install Gyan.FFmpeg`). Output goes to `%USERPROFILE%\Music\Artist Collector\<Artist>\` by default (`--output` to change it).

## Development

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m mypy
```

## Legal note

This tool converts YouTube audio to local MP3s for personal use. That may conflict with YouTube's Terms of Service and with copyright law depending on your jurisdiction and the content involved. Use responsibly. This project includes no sharing/streaming/torrent features and never will — it is a personal library tool.
