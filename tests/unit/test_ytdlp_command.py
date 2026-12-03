from pathlib import Path

from artist_collector.download import fetch
from artist_collector.download.fetch import Downloader


def test_dev_mode_uses_python_module(monkeypatch) -> None:
    monkeypatch.delattr(fetch.sys, "frozen", raising=False)
    command = Downloader()._ytdlp_command()
    assert command == [fetch.sys.executable, "-m", "yt_dlp"]


def test_frozen_mode_uses_bundled_helper(tmp_path: Path, monkeypatch) -> None:
    helper = tmp_path / "ytdlp" / "yt-dlp.exe"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"")
    monkeypatch.setattr(fetch.sys, "frozen", True, raising=False)
    monkeypatch.setattr(fetch.sys, "executable", str(tmp_path / "ArtistCollector.exe"))
    assert Downloader()._ytdlp_command() == [str(helper)]


def test_frozen_mode_falls_back_to_portable_runtime(tmp_path: Path, monkeypatch) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    data = tmp_path / "data"
    runtime_dir = data / "runtime"
    runtime_dir.mkdir(parents=True)
    helper = runtime_dir / "yt-dlp.exe"
    helper.write_bytes(b"")

    monkeypatch.setattr(fetch.sys, "frozen", True, raising=False)
    monkeypatch.setattr(fetch.sys, "executable", str(app_dir / "ArtistCollector.exe"))
    monkeypatch.setattr(fetch.sys, "_MEIPASS", str(tmp_path / "meipass"), raising=False)
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(data))
    assert Downloader()._ytdlp_command() == [str(helper)]
