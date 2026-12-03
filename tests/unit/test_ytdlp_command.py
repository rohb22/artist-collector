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
