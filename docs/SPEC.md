# Artist Collector — Product Specification

| | |
|---|---|
| **Status** | Draft v1.0 — specification stage, no code yet |
| **Platform** | Windows 10/11 (CLI first, GUI in Phase 3) |
| **Source of truth** | This document. Conflicts between code and this doc are resolved in favor of this doc. |
| **Related** | `AGENT.md` (agent rules) · `docs/ARCHITECTURE.md` (technical design) · `docs/ROADMAP.md` (build order) |

---

## 1. Summary

The user types a name — an artist or a songwriter. Artist Collector:

1. Resolves the name to a real artist entity (with disambiguation when multiple artists share a name).
2. Fetches the artist's full discography from open music metadata (MusicBrainz).
3. Builds a **canonical tracklist**: every original studio song, exactly once, in its original form — filtering out remixes, live versions, karaoke/instrumentals, demos, remasters, re-recordings and meme variants, and deduplicating songs that appear on multiple releases.
4. Shows the list; the user downloads everything or picks individual songs.
5. Downloads each song from YouTube as an MP3 (via `yt-dlp`), picking the best-matching official upload, tagging it (ID3 + cover art).
6. Writes everything to `<output root>\<Artist Name>\Artist - Song.mp3` and remembers what it has already downloaded.

### "Via ytmp3" — interpretation

The product goal is *YouTube → MP3*. The engine that implements it is **`yt-dlp`** (the industry-standard, scriptable, CAPTCHA-free downloader) rather than third-party `ytmp3.eu`-style converter websites. Rationale: those sites are CAPTCHA-gated, rate-limited, change their DOM constantly, and die without notice; yt-dlp is maintained at scale and does the identical job locally. See ARCHITECTURE §11 for the formal rejection record. If a site-based adapter is ever demanded, it must not displace yt-dlp as the default engine.

---

## 2. Goals & non-goals

### Goals

- G1 — One command (or one click) from artist name to a folder of clean, tagged MP3s.
- G2 — Exactly one copy of each original song; the "right" (original studio) version of it.
- G3 — Transparent filtering: every exclusion is recorded and inspectable.
- G4 — Resumable, idempotent runs; safe to cancel and re-run any time.
- G5 — Good failure behavior: no download is silently lost; failures are listed with reasons and retryable in bulk.
- G6 — Windows-native UX: legal filenames, sensible default folders, works out of the box.

### Non-goals (v1)

- Video downloads, lyrics, streaming, playlist creation.
- Spotify/Apple Music/DRM'd sources.
- Full-album ripping ("just the songs" — albums are a *source* of song lists, not an output format).
- Background monitoring/scheduling of new releases.
- Sharing, uploading, or P2P features (banned permanently).

---

## 3. User stories

- **U1 — Complete collection:** "I type `Adele`, press enter, confirm, and ten minutes later every Adele song is in my Music folder as MP3s. No `Live at the Royal Albert Hall` tracks, no remixes, one `Someone Like You`, not three."
- **U2 — Cherry-pick:** "I type `Gorillaz`, uncheck the songs I don't care about, download the rest."
- **U3 — songwriter mode (stretch):** "I type `Diane Warren` in songwriter mode and get the songs she *wrote*, performed by their original artists, each named `Performer - Song.mp3`."
- **U4 — Re-run:** "The download died at song 40 of 120. I run the same command again; it finishes the remaining 80 without redownloading anything."

---

## 4. Terminology

- **Release Group (RG):** MusicBrainz' concept of "one album" across all its physical/digital/reissue variants.
- **Qualifier:** parenthetical/bracketed or trailing decoration in a track title, e.g. `(Live at Wembley)`, `- Remastered 2011`, `feat. X`.
- **Canonical song:** the single representative version of a song we keep — original studio recording, earliest release.
- **Duplicate group:** set of raw tracks that normalize to the same key.
- **Exclusion reason:** machine-readable enum attached to every filtered-out track (`REMIX`, `LIVE`, `DURP`…, full list in F3.2).
- **Golden scenario:** an end-to-end acceptance test defined in §7.

---

## 5. Features

### F1 — Artist input & resolution

**Input:** free text typed by a user (messy casing/typos expected: `" pink floyd "`).

**Behavior:**

1. Fuzzy-search MusicBrainz for artist matches; score by name similarity + release count (popularity proxy).
2. Unambiguous top match → auto-select (show the choice: name, type, disambiguation note, years active).
3. Ambiguous (e.g. two bands named Nirvana) → show a numbered disambiguation list with distinguishing info (country, years, genre tags) and make the user choose. Never guess silently.
4. Resolved artists are cached (SQLite) — re-runs skip the search.

**Acceptance:** `" Nirvana "` prompts between the US grunge band and the UK 60s band (or pre-ranks by popularity and asks for confirmation with one keystroke). `"pink floyd"` auto-resolves and states which artist was picked. Unknown name → friendly error, exit code 2.

---

### F2 — Discography fetch

**Behavior:**

1. Fetch all MusicBrainz **release groups** for the artist (paginate).
2. From each RG, select **one release** (earliest official, non-remaster, non-bootleg) and take its tracks. This alone collapses remaster/deluxe/reissue noise.
3. RG types are labeled: album / EP / single / compilation / live / remix / soundtrack / mixtape / DJ-mix / other.
4. **Source-preference** (used later for canonical pick): studio album > single > EP > soundtrack > mixtape > compilation. Live/remix/DJ-mix RGs are never canonical sources, but are still scanned so an original song buried on a live reissue can be found. Any track whose *only* known appearance is a live/remix release is excluded with an explanatory note (e.g. `only known appearance is live/remix`) — never silently dropped. The user can opt in later with `--keep live` / `--keep remixes`.
5. Raw tracks carry: title, RG title, RG type, release date, track position, duration (when present).

**Acceptance:** an artist with 20 RGs and 60 release variants yields one clean list of raw tracks, one per RG track, no remaster duplicates. MusicBrainz rate limit (1 req/s + jitter) respected; responses cached 7 days.

---

### F3 — Canonical tracklist builder (the core)

**This is the product's brain. Input: raw tracks from F2. Output: `CanonicalSong[]` + `ExcludedTrack[]` (with reasons).**

#### F3.1 Title normalization (grouping key)

Applied in order:

1. Unicode NFKC normalize; strip diacritics (`é` → `e`).
2. Extract bracketed/parenthetical segments and trailing qualifiers (`- Remastered 2011`) into a `qualifiers` list (they are classified in F3.2; they do not affect the key).
3. Strip leading track numbers (`07.`, `7 -`, `A1.`).
4. Strip feature parts (`feat.`, `ft.`, `featuring`, `with`, `+` + following words) → stored as `feature` field.
5. Strip punctuation, collapse whitespace, lowercase.
6. Key = result. (Articles like "the" are **kept** — stripping them is over-aggressive.)

#### F3.2 Qualifier classification

Case-insensitive detection over title + qualifiers:

| Category | Trigger examples | Default action | Config toggle |
|---|---|---|---|
| `REMIX` | remix, mix, edit, radio edit, extended, club/dub/vocal mix, VIP, bootleg, rework, flip, mashup | exclude | `--keep remixes` |
| `LIVE` | live, live at/in/from, unplugged, tour version, concert | exclude | `--keep live` |
| `ALT_RENDITION` | acoustic version, piano version, strings version, quarantine version | exclude | `--keep acoustic` |
| `SESSION` | Peel Session, BBC Session, Spotify Sessions, Live Lounge | exclude | `--keep sessions` |
| `INSTRUMENTAL` | instrumental, karaoke, backing track, in the style of, minus one | exclude | `--keep instrumentals` |
| `DEMO` | demo, rough mix, alternate take, outtake, early version, work tape, unreleased | exclude | `--keep demos` |
| `REMASTER` | remaster(ed), YYYY remaster, deluxe, reissue, expanded | **not excluded** — dedupe hint: prefer the original release | — |
| `RE_RECORD` | Taylor's Version, re-recorded, "(2023 version)" by the same artist | exclude — keep earliest recording | `--prefer rerecords` |
| `MEME` | slowed, sped up, nightcore, 8D, 1 hour, loop, 10 hours | exclude, no toggle (never want these) | — |
| `NON_SONG` | intro, outro, interlude, skit, segue, commentary, interview — only if duration < 120s or missing | exclude | `--keep interludes` |
| `FEATURE` | feat., ft., featuring, with | keep (handled in grouping/canonical pick) | — |
| `HOLIDAY` | (none — holiday albums are legit studio material) | keep | — |

Rules of application:

- A track may carry multiple categories; the most severe wins (`MEME` > `LIVE` > `REMIX` > …). One `REMASTER` tag alone never excludes a track — it just marks the release as non-preferred.
- `SESSION` is excluded by default even though some sessions are studio-clean: false positives lose nothing (the studio original exists elsewhere); false negatives (a live cut presented as an original) are the exact bug this product exists to prevent.
- Two distinct songs that merely share a title are **not** duplicates: same normalized key but durations differing by > 45s **and** both appearing on studio albums → keep both, flag `SAME_NAME_DISTINCT`.

#### F3.3 Duplicate grouping & canonical pick

1. Group raw tracks by normalized key.
2. Within a group, pick the canonical appearance, in order:
   a. RG type source-preference (F2.4);
   b. earliest release date;
   c. non-remaster/non-reissue release;
   d. the release that is *not* a various-artists compilation;
   e. deterministic tie-break (lexicographically first MusicBrainz track ID).
3. Everything else in the group becomes `ExcludedTrack` with reason `DUPLICATE` and a pointer to the canonical track.
4. Feature variants: `Song` and `Song (feat. X)` form one group; canonical = whichever version is on the higher-preference release (usually the album version). The feature credit survives in metadata.
5. Re-recordings (`RE_RECORD`) group with the original and lose; canonical = earliest recording. (Exception: song *only* exists as a re-recording → it's canonical, reason: only appearance.)

#### F3.4 Output of F3

- `CanonicalSong`: id, artist, title (canonical spelling from the canonical release), album, year, duration (optional), feature credit, flags.
- `ExcludedTrack`: title, album, reason enum, canonical pointer (for duplicates).
- **Nothing is discarded silently** — exclusions are first-class data, shown by `--show-excluded` in the CLI and via a filter toggle in the GUI.

**Acceptance (unit-testable):** a fixture discography containing `Thinking Out Loud` (×), `Thinking Out Loud (Live)` , `Thinking Out Loud (Acoustic)`, and the × deluxe edition remaster yields exactly one canonical `Thinking Out Loud` from ×, with three exclusions carrying reasons `LIVE`, `ALT_RENDITION`, `DUPLICATE`.

---

### F4 — Song selection

- **CLI:** after the canonical list is shown (numbered, with album/year/duration), the user gets: download all / interactive checkbox selection / `--only 1,3,5-8` row numbers / abort.
- Selection state is just a set of song ids; downloads proceed for the selected set only.
- `--yes` skips all prompts for scripting.
- **GUI (Phase 3):** table with per-row checkboxes, select all/none/invert, then a Download button.

---

### F5 — Download engine

**Per song, pipeline:**

1. **Query construction:** `"{artist} {song title}"` (+ ` audio` appended).
2. **Candidate fetch:** `yt-dlp` `ytsearchN:` with N = `--search-depth` (default 5, retry ladder bumps to 10, then 15).
3. **Hard rejects** (never downloadable, any score): title matches full album / playlist / mixtape video / compilation / 1 hour / loop / slowed / sped / nightcore / 8D; video is a full-album rip; channel looks like a re-upload farm.
4. **Scoring** of surviving candidates (0–1):
   - `0.35` × title similarity (normalized song key vs cleaned video title)
   - `0.25` × duration closeness to metadata duration (if known; weight redistributed if unknown)
   - `0.20` × channel officialness (artist name/VEVO/"- Topic" auto-channel/verified badge)
   - `0.10` × engagement (log-normalized views × like ratio)
   - `0.10` × format bonus ("Official Audio" / Topic channel; music video allowed but no bonus)
   - **Duration guardrail:** if metadata duration is known and the candidate differs by > 30s → hard reject (this is what keeps out the secret live/remix versions).
5. Pick the highest scorer if ≥ `--min-score` (default 0.55); else widen the search; else record failure reason `NO_MATCH`.
6. **Download:** `yt-dlp -x --audio-format mp3 --audio-quality 0 --no-playlist --embed-metadata --embed-thumbnail -o "<our own sanitized path>.%(ext)s" <url>`. Filename is generated by *our* code, never by yt-dlp's template.
7. **Post-processing:** verify file exists and is > 100 KB; set ID3 title/artist/album/year; embed front cover (from Cover Art Archive RG art, falling back to the YouTube thumbnail).
8. Record the attempt (song, YouTube ID, path, ok/error) in the state DB.

**Concurrency:** 2 parallel downloads max (configurable up to 4). Searches are serial. Be a polite crawler.

**Failure taxonomy (recorded, never crashes the run):** `NO_MATCH`, `GEOBLOCKED`, `UNAVAILABLE`, `AGE_RESTRICTED` (known limitation, documented), `BOT_CHECK` (YouTube sign-in verification; fix with cookies), `NETWORK`, `CONVERT_ERROR`. One song failing never stops the others.

**Bot checks:** yt-dlp needs its JavaScript challenge runtime to pass YouTube's client verification. The project depends on `yt-dlp[default]` (which pulls `yt-dlp-ejs`) and the packaged build bundles it in the helper executable. Without it, yt-dlp falls back to a minimal client set and YouTube answers with "sign in to confirm you're not a bot". If a `BOT_CHECK` still occurs (e.g. unusual IP), the failure is recorded with that reason, the GUI offers a one-click retry using auto-detected browser cookies, and the CLI prints the exact `--cookies-from-browser` retry command. Cookies are only ever used for YouTube requests.

**Acceptance:** For `Daft Punk – Around the World` (metadata duration ~7:07), a 10-minute live upload is rejected by the duration guardrail even if it ranks first on title. For any song, no playlist video is ever downloaded.

---

### F6 — Output layout & metadata

```
<output root>\                default: %USERPROFILE%\Music\Artist Collector
  <Artist Name>\              sanitized: Windows-illegal chars stripped, reserved names escaped
    Artist - Song.mp3         ID3: title, artist, album, year, embedded cover art
    Artist - Song (Album Name).mp3   ← only if a filename collision occurs
```

- Collisions after the first fallback get `(2)`, `(3)`…
- Songwriter mode (F12) names files `Performer - Song.mp3`.
- No subfolders per album, no track-number prefixes, no album rips — by design ("just the songs").
- A `_<artist> - download report.txt` is written at the end of each run (downloaded / skipped / failed + reasons).

---

### F7 — State & resume

SQLite DB at `%LOCALAPPDATA%\ArtistCollector\library.db`:

- `artists` — resolved MusicBrainz entities (id, name, resolved_at).
- `songs` — canonical songs seen so far (key, title, album, year, duration).
- `attempts` — every download attempt (song, youtube id, ok, error, path, ts).
- `cache` — MusicBrainz API responses (TTL 7 days).

**Re-run semantics:** a song is skipped if (a) state says downloaded successfully **and** (b) the file still exists on disk. Missing-but-recorded files re-download. Cache makes warm runs take seconds.

---

### F8 — Failure handling & exit codes

- End-of-run summary printed: N downloaded, M skipped (already had), K failed (with reasons).
- `artist-collector retry-failed "<artist>"` re-attempts only failures (fresh search, wider depth).
- Exit codes: `0` all requested songs done; `1` partial failures; `2` artist not found; `3` fatal (network/ffmpeg/config); `130` user cancelled (partial state preserved).

---

### F9 — Configuration

Config file: `%APPDATA%\ArtistCollector\config.json`, overridable by CLI flags. Defaults:

| Setting | Default | Notes |
|---|---|---|
| `output_root` | `%USERPROFILE%\Music\Artist Collector` | |
| `audio_quality` | `best` (VBR ~V0) | 320 CBR flag considered in open decisions (D3) |
| `search_depth` | `5` | |
| `min_score` | `0.55` | |
| `concurrency` | `2` | max 4 |
| `keep` | `{}` | any of: remixes, live, acoustic, sessions, instrumentals, demos, interludes |
| `prefer_rerecords` | `false` | off = keep earliest recording |
| `cookies_from_browser` | `""` | e.g. `edge`, `chrome`, `firefox` — for YouTube bot checks |
| `cookies_file` | `""` | path to a `cookies.txt` alternative |

---

### F10 — CLI interface (Phase 1–2)

```
artist-collector search "pink floyd"               # resolve + show canonical list (no download)
artist-collector download "pink floyd"             # list → confirm → download all
artist-collector download "pink floyd" --select    # interactive checkboxes
artist-collector download "pink floyd" --only 1,4,9-12 --yes
artist-collector download "pink floyd" --keep live,remixes
artist-collector download "pink floyd" --cookies-from-browser edge   # if YouTube asks for verification
artist-collector retry-failed "pink floyd"
artist-collector config get / set …
```

Output via Rich: numbered table (Song / Album / Year / Duration), live progress bar per download, colored status per row. All state changes printed as plain-readable lines too (a11y: never color-only signal).

---

### F11 — GUI (Phase 3, spec-light until then)

Single-window app: search bar → artist card (name, years, stats) → song table with columns `[✓] / # / Song / Album / Year / Duration / Status`, where Status ∈ {Queued, Downloading, Done, Failed, Skipped}. View menu: *Show excluded tracks* (grayed, with reason). Buttons: Download selected / Download all / Retry failed. Global progress + per-song progress bar. Settings dialog mirrors F9. Dark theme default. No tray, no background service — app runs only when opened.

---

### F12 — Songwriter mode (Phase 4, stretch)

`--songwriter` (or GUI toggle) switches the query meaning from *performer* to *writer*.

- Source: MusicBrainz work relationships (artist credited as lyricist/composer/writer → works → recordings → performing artists). Co-writes included with primary credit; "traditional" credits excluded.
- Output list rows: `Song — made famous by <Performer>`.
- Files: `Performer - Song.mp3` (songwriter's folder).
- Duplicates across performers (many artists covering one song) collapse to the **original/first-released performer**, others excluded `COVER` (toggle `--keep covers`).
- Known limitation documented: MusicBrainz writer credit coverage is incomplete for pre-1990 pop; results may be partial and the UI must say so.

---

### F13 — Artist picker (disambiguation)

- When a search returns more than one plausible match (same exact name, or confidence gap < 15), the GUI shows a picker: name, type, country, years active, disambiguation note, top tags.
- “Preview releases” fetches that candidate’s release groups (cached via MusicBrainz) so the user can recognise the artist before loading the full discography.
- The chosen MusicBrainz artist becomes the session artist; same-name artists never merge.

### F14 — Cart

- A persistent cart (SQLite `cart` table) collects songs across artists: from canonical lists, cherry-picked excluded tracks, and manual entries. It survives restarts.
- **Songs tab:** “Add checked to cart”. **Excluded tab:** per-row checkboxes + “Add checked to cart” — no need to flip global `--keep` settings to grab one live B-side.
- **Cart tab:** artist · song · album · source · status; remove selected, clear, download cart. Successful/skipped items leave the cart; failures stay for retry.
- Downloads keep the established layout: one folder per artist, `Artist - Song.mp3`. Two distinct artists with the same display name get the artist note (country/years/disambiguation) appended to their folder names so they never mix.

### F15 — Manual songs

- “Add song…” accepts a free-text YouTube search (same yt-dlp helper) or a pasted video URL/id.
- Pick a result, edit Artist/Title, then add to cart. Manual items are tagged with those values and stored under that artist’s folder; no album/cover metadata.

### F16 — App identity

- A generated multi-size icon (`assets/icon.ico`) is used in the window/taskbar and both executables.
- Windows version metadata (`ProductName: Artist Collector`, version 0.1.0, FileDescription) is embedded via PyInstaller.

---

## 6. Non-functional requirements

| Area | Requirement |
|---|---|
| Performance | Cold full run for a typical artist (≤ 150 songs): dominated by downloads; resolve+list ≤ 20s. Warm re-run: ≤ 3s to the list. |
| Memory | < 300 MB RSS during GUI use. |
| Offline | Lists and reports work from cache; downloads obviously require network; the tool detects offline and says so (exit 3). |
| Robustness | Network errors and bad API responses never crash a run; they degrade to failure records. |
| Windows hygiene | Sanitized names (reserved chars/names, trailing dots), full paths ≤ 180 chars, no registry writes, config/db/log in known AppData locations. |
| Accessibility | No color-only status signals; keyboard-complete CLI; GUI respects system font scaling. |
| Privacy | No telemetry, no analytics, no data leaving the machine except queries to the listed services. |

---

## 7. Golden scenarios (acceptance suite)

Each scenario is an end-to-end test with mocked externals (MusicBrainz fixtures + recorded YouTube candidate sets).

| # | Input / situation | Expected outcome |
|---|---|---|
| G1 | `" nirvana "` | Disambiguation prompt listing the US grunge band and UK 60s band (or ranked choice). No silent guess. |
| G2 | Nirvana (US) full run | `Smells Like Teen Spirit` present exactly once (from *Nevermind*). Zero tracks from any `live` RG. Zero `REMIX`/`MEME`/`INSTRUMENTAL` tracks. |
| G3 | Ed Sheeran | `Thinking Out Loud` once (from ×), not from ÷/deluxe editions; `Thinking Out Loud (Acoustic)` excluded `ALT_RENDITION`. |
| G4 | Queen | `Bohemian Rhapsody` once; *Live at Wembley '86* contributes nothing. |
| G5 | Any artist, second run | Completes in seconds; every file skipped as already-present; no duplicate downloads. |
| G6 | Download of a song whose only good upload is unreachable | Song listed under Failed with reason; other songs unaffected; exit code 1; `retry-failed` retries just it. |
| G7 | After G5, delete one MP3 file, re-run | Exactly that song re-downloads. |
| G8 | Output check | `%USERPROFILE%\Music\Artist Collector\Nirvana\Nirvana - Smells Like Teen Spirit.mp3` exists with ID3 title/artist/album and embedded cover art. |
| G9 | YouTube candidate set with a rank-1 result titled `Song (1 Hour Mix)` | Hard-rejected; the official 3:24 Topic upload is chosen instead. |
| G10 | Song with known duration 7:07; top candidate is a 10:05 live cut | Duration guardrail rejects it; picks the ~7:09 audio. |
| G11 | `--keep live` run | Live tracks appear as canonical *additions* with the studio originals still intact. |
| G12 | Songwriter mode `Diane Warren` (Phase 4) | Multi-performer set, files named `Performer - Song.mp3`; covers collapsed to the original performer. |

G1–G11 must pass before Phase 2 is considered done (G12 gates Phase 4).

---

## 8. Legal & ethics

- The tool downloads YouTube audio for personal use. This may conflict with YouTube ToS and copyright law depending on jurisdiction/content. The README ships with this disclaimer.
- Hard product boundaries (never implemented): sharing, uploading, seeding, streaming server, DRM circumvention for paid services.
- Only open, keyless metadata sources are used for discography; no scraping of paywalled APIs.

---

## 9. Open decisions

| # | Question | Lean / recommendation |
|---|---|---|
| D1 | GUI framework | **PySide6** (stays in Python ecosystem, native enough, easy packaging). Tauri only if team wants web UI. |
| D2 | Prefer audio-only uploads over music videos? | Yes, mild score bonus (already in F5); videos allowed as fallback — sometimes the MV upload is the only official source. |
| D3 | Default audio quality | VBR best (`--audio-quality 0`). Add `--quality 320` CBR flag only if requested. |
| D4 | Default output root | `%USERPROFILE%\Music\Artist Collector` (kept separate from the user's hand-curated Music folder). |
| D5 | Do EPs count as canonical studio sources? | Yes. |
| D6 | Songwriter mode scope | In, but Phase 4, and results must carry a coverage caveat. |
| D7 | Age-restricted audio | Document as limitation in v1; cookie support maybe later. |
