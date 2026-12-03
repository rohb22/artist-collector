from __future__ import annotations

import logging
import sys
from collections import Counter
from logging.handlers import RotatingFileHandler
from pathlib import Path

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table

from .config import Config, logs_dir, parse_keep, state_path
from .download.fetch import find_ffmpeg, js_runtime_warning
from .filter.dedupe import CanonicalResult
from .library.browsers import installed_browsers
from .library.paths import artist_folder, plan_targets
from .library.report import write_report
from .library.state import StateDB
from .models import Artist, CanonicalSong, ExcludedTrack, FailureReason
from .pipeline import DownloadOutcome, Pipeline
from .resolver import ArtistNotFound
from .selection import parse_selection

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Type an artist; get their canonical discography as tagged MP3s.",
)
console = Console()
err_console = Console(stderr=True)


@app.callback()
def _bootstrap() -> None:
    """Artist Collector — canonical discographies, no remixes, no duplicates."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, OSError):
            pass
    try:
        logs = logs_dir()
        logs.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            logs / "artist-collector.log",
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        logging.basicConfig(
            level=logging.INFO,
            handlers=[handler],
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    except OSError:
        pass

    warning = js_runtime_warning()
    if warning:
        err_console.print(f"[yellow]{warning}[/]")


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #


@app.command()
def search(
    query: str = typer.Argument(..., help="Artist name"),
    show_excluded: bool = typer.Option(
        False, "--show-excluded", help="List every filtered-out track and why"
    ),
    yes: bool = typer.Option(False, "--yes", help="Auto-pick the best artist match"),
) -> None:
    """Resolve an artist and show the canonical song list (no downloads)."""
    pipeline, _cfg = _make_pipeline(None, None, 5, 0.55)
    try:
        artist, result = _fetch_canonical(pipeline, query, yes)
        _print_songs(result)
        _print_excluded(result.excluded, show_excluded)
    finally:
        pipeline.state.close()


@app.command()
def download(
    query: str = typer.Argument(..., help="Artist name"),
    output: str | None = typer.Option(None, "--output", "-o", help="Output root folder"),
    keep: str | None = typer.Option(
        None,
        "--keep",
        help="Comma list: remixes,live,acoustic,sessions,instrumentals,demos,interludes,rerecords",
    ),
    only: str | None = typer.Option(None, "--only", help="Song numbers, e.g. 1,3,5-8"),
    select: bool = typer.Option(
        False, "--select", help="Ask for a selection instead of defaulting to all"
    ),
    yes: bool = typer.Option(False, "--yes", help="No prompts; download everything"),
    show_excluded: bool = typer.Option(
        False, "--show-excluded", help="List every filtered-out track and why"
    ),
    depth: int = typer.Option(5, "--depth", min=1, max=25, help="YouTube candidates per song"),
    min_score: float = typer.Option(0.55, "--min-score", min=0.0, max=1.0),
    cookies_from_browser: str | None = typer.Option(
        None,
        "--cookies-from-browser",
        help="Load YouTube cookies from a browser (edge, chrome, firefox, …)",
    ),
    cookies: str | None = typer.Option(
        None, "--cookies", help="Path to a cookies.txt file for YouTube"
    ),
) -> None:
    """Download an artist's canonical discography (or a selection of it)."""
    pipeline, cfg = _make_pipeline(
        output, keep, depth, min_score, cookies_from_browser, cookies
    )
    try:
        artist, result = _fetch_canonical(pipeline, query, yes)
        _print_songs(result)
        _print_excluded(result.excluded, show_excluded)
        if not result.songs:
            err_console.print("[red]No songs found for this artist.[/]")
            raise typer.Exit(2)

        chosen = _choose_songs(result.songs, only=only, yes=yes, select=select)
        if not chosen:
            console.print("Nothing selected.")
            return

        _ensure_ffmpeg()
        targets = plan_targets(cfg.output_root, artist.name, result.songs)
        outcomes = _execute(pipeline, artist, chosen, targets)
        _finish(cfg, artist, outcomes)
    finally:
        pipeline.state.close()


@app.command("retry-failed")
def retry_failed(
    query: str = typer.Argument(..., help="Artist name"),
    output: str | None = typer.Option(None, "--output", "-o", help="Output root folder"),
    keep: str | None = typer.Option(None, "--keep", help="Comma list of categories to keep"),
    yes: bool = typer.Option(False, "--yes", help="Auto-pick the best artist match"),
    depth: int = typer.Option(5, "--depth", min=1, max=25),
    min_score: float = typer.Option(0.55, "--min-score", min=0.0, max=1.0),
    cookies_from_browser: str | None = typer.Option(
        None, "--cookies-from-browser", help="Load YouTube cookies from a browser"
    ),
    cookies: str | None = typer.Option(None, "--cookies", help="Path to a cookies.txt file"),
) -> None:
    """Retry only the songs that failed for this artist."""
    pipeline, cfg = _make_pipeline(
        output, keep, depth, min_score, cookies_from_browser, cookies
    )
    try:
        chooser = None if yes else _choose_artist
        try:
            artist = pipeline.resolve(query, chooser=chooser, auto=yes)
        except ArtistNotFound as exc:
            err_console.print(f"[red]{exc}[/]")
            raise typer.Exit(2) from exc

        failed = pipeline.state.failed_songs(artist.mbid)
        if not failed:
            console.print(f"No failed downloads recorded for [bold]{artist.name}[/].")
            return

        console.print(
            f"Retrying [bold]{len(failed)}[/] failed song(s) for [bold]{artist.name}[/]."
        )
        all_songs = pipeline.state.get_songs(artist.mbid)
        targets = plan_targets(cfg.output_root, artist.name, all_songs)
        outcomes = _execute(pipeline, artist, failed, targets)
        _finish(cfg, artist, outcomes)
    finally:
        pipeline.state.close()


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _make_pipeline(
    output: str | None,
    keep: str | None,
    depth: int,
    min_score: float,
    cookies_from_browser: str | None = None,
    cookies_file: str | None = None,
) -> tuple[Pipeline, Config]:
    cfg = Config.load()
    if output:
        cfg.output_root = Path(output).expanduser()
    if keep:
        try:
            cfg.keep = parse_keep(keep)
        except ValueError as exc:
            err_console.print(f"[red]{exc}[/]")
            raise typer.Exit(3) from exc
    cfg.search_depth = depth
    cfg.min_score = min_score
    if cookies_from_browser:
        cfg.cookies_from_browser = cookies_from_browser
    if cookies_file:
        cfg.cookies_file = cookies_file
    state = StateDB(state_path())
    return Pipeline(cfg, state), cfg


def _fetch_canonical(pipeline: Pipeline, query: str, yes: bool) -> tuple[Artist, CanonicalResult]:
    chooser = None if yes else _choose_artist
    try:
        artist = pipeline.resolve(query, chooser=chooser, auto=yes)
    except ArtistNotFound as exc:
        err_console.print(f"[red]{exc}[/]")
        raise typer.Exit(2) from exc

    console.print(f"[bold]{artist.name}[/] [dim]({artist.label()})[/]")
    with console.status(
        "Fetching discography from MusicBrainz (first run can take a minute)…"
    ) as status:

        def progress(done: int, total: int, title: str) -> None:
            status.update(f"Fetching discography {done}/{total} — {title}")

        result = pipeline.canonical(artist, progress=progress)
    return artist, result


def _choose_artist(candidates: list[Artist]) -> Artist:
    table = Table(title="Multiple artists match — choose one")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Artist")
    table.add_column("Type")
    table.add_column("Country")
    table.add_column("Years")
    table.add_column("Note", overflow="ellipsis", max_width=40)
    for index, artist in enumerate(candidates, start=1):
        years = artist.begin_year + (f"-{artist.end_year}" if artist.end_year else "")
        table.add_row(
            str(index),
            artist.name,
            artist.type or "—",
            artist.country or "—",
            years or "—",
            artist.disambiguation or "—",
        )
    console.print(table)
    while True:
        raw = typer.prompt("Artist number")
        try:
            choice = int(raw)
        except ValueError:
            err_console.print("Please enter a number.")
            continue
        if 1 <= choice <= len(candidates):
            return candidates[choice - 1]
        err_console.print(f"Please enter 1..{len(candidates)}.")


def _print_songs(result: CanonicalResult) -> None:
    table = Table(title=f"{len(result.songs)} songs", header_style="bold", pad_edge=False)
    table.add_column("#", justify="right", style="dim", width=4)
    table.add_column("Song")
    table.add_column("Album", overflow="ellipsis", max_width=40)
    table.add_column("Year", justify="right", width=6)
    table.add_column("Length", justify="right", width=7)
    for index, song in enumerate(result.songs, start=1):
        table.add_row(
            str(index),
            song.title,
            song.album or "—",
            str(song.year or "—"),
            _fmt_duration(song.duration_s),
        )
    console.print(table)


def _print_excluded(excluded: list[ExcludedTrack], show: bool) -> None:
    if not excluded:
        return
    counts = Counter(item.reason.value for item in excluded)
    summary = ", ".join(f"{count} {reason}" for reason, count in counts.most_common())
    console.print(f"[dim]{len(excluded)} tracks excluded ({summary}).[/]")
    if not show:
        console.print("[dim]Use --show-excluded to inspect them.[/]")
        return

    table = Table(title="Excluded tracks", header_style="bold", pad_edge=False)
    table.add_column("Title")
    table.add_column("Album", overflow="ellipsis", max_width=32)
    table.add_column("Reason")
    table.add_column("Detail", overflow="ellipsis", max_width=40)
    for item in excluded:
        table.add_row(item.title, item.album or "—", item.reason.value, item.detail or "—")
    console.print(table)


def _choose_songs(
    songs: list[CanonicalSong],
    only: str | None,
    yes: bool,
    select: bool,
) -> list[CanonicalSong]:
    if only:
        try:
            indices = parse_selection(only, len(songs))
        except ValueError as exc:
            err_console.print(f"[red]{exc}[/]")
            raise typer.Exit(3) from exc
        return [songs[index] for index in indices]
    if yes:
        return list(songs)

    console.print(
        "Enter song numbers/ranges (e.g. [bold]1,3,5-8[/]), [bold]all[/],"
        " or press Enter to cancel."
    )
    raw = typer.prompt("Selection", default="" if select else "all")
    text = str(raw).strip().lower()
    if text in ("", "none", "q", "quit"):
        return []
    if text == "all":
        return list(songs)
    try:
        indices = parse_selection(text, len(songs))
    except ValueError as exc:
        err_console.print(f"[red]{exc}[/]")
        raise typer.Exit(3) from exc
    return [songs[index] for index in indices]


def _ensure_ffmpeg() -> None:
    if find_ffmpeg() is None:
        err_console.print(
            "[red]ffmpeg was not found.[/] Install it"
            " (e.g. [bold]winget install Gyan.FFmpeg[/]) or set"
            " [bold]ARTIST_COLLECTOR_FFMPEG[/] to ffmpeg.exe."
        )
        raise typer.Exit(3)


def _execute(
    pipeline: Pipeline,
    artist: Artist,
    songs: list[CanonicalSong],
    targets: dict[str, Path],
) -> list[DownloadOutcome]:
    progress = Progress(
        SpinnerColumn(),
        TextColumn("[bold]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    )
    task = progress.add_task("Downloading", total=len(songs))

    def on_result(outcome: DownloadOutcome) -> None:
        progress.advance(task)
        progress.console.print(_outcome_line(outcome))

    with progress:
        return pipeline.download_songs(artist, songs, targets, on_result=on_result)


def _outcome_line(outcome: DownloadOutcome) -> str:
    title = outcome.song.title
    if outcome.skipped:
        return f"[dim]-[/] {title} — already present"
    if outcome.ok:
        return f"[green]OK[/] {title} — downloaded"
    return f"[red]FAIL[/] {title} — {outcome.error}"


def _finish(cfg: Config, artist: Artist, outcomes: list[DownloadOutcome]) -> None:
    done = [item for item in outcomes if item.ok and not item.skipped]
    skipped = [item for item in outcomes if item.skipped]
    failed = [item for item in outcomes if not item.ok]

    console.print()
    console.print(
        f"[bold]Done[/] — {len(done)} downloaded, {len(skipped)} already present,"
        f" {len(failed)} failed."
    )
    if failed:
        console.print("[red]Failures:[/]")
        for item in failed:
            console.print(f"  - {item.song.title} — {item.error}")
        bot_checks = [
            item
            for item in failed
            if FailureReason.BOT_CHECK.value in (item.error or "")
        ]
        if bot_checks and not (cfg.cookies_from_browser or cfg.cookies_file):
            browsers = installed_browsers()
            if browsers:
                console.print(
                    "[yellow]YouTube asked for verification.[/] Retry just the failed"
                    " songs with:"
                    f'\n  artist-collector retry-failed "{artist.name}"'
                    f" --cookies-from-browser {browsers[0]}"
                )

    lines = [
        f"Downloaded: {len(done)}",
        f"Already present: {len(skipped)}",
        f"Failed: {len(failed)}",
        "",
    ]
    lines += [f"FAILED {item.song.title}: {item.error}" for item in failed]
    lines += [
        f"OK {item.song.title} -> {item.path}" for item in done if item.path is not None
    ]
    report_path = write_report(
        artist_folder(cfg.output_root, artist.name), artist.name, lines
    )
    console.print(f"[dim]Report: {report_path}[/]")

    if failed:
        raise typer.Exit(1)


def _fmt_duration(seconds: int | None) -> str:
    if not seconds:
        return "—"
    return f"{seconds // 60}:{seconds % 60:02d}"


def main() -> None:
    app()


if __name__ == "__main__":
    main()
