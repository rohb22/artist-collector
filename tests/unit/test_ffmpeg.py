from pathlib import Path

from artist_collector.download import fetch


def test_env_override_wins(tmp_path: Path, monkeypatch) -> None:
    exe = tmp_path / "ffmpeg.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("ARTIST_COLLECTOR_FFMPEG", str(exe))
    assert fetch.find_ffmpeg() == exe


def test_bundled_binary_is_found(tmp_path: Path, monkeypatch) -> None:
    exe = tmp_path / "ffmpeg.exe"
    exe.write_bytes(b"")
    monkeypatch.delenv("ARTIST_COLLECTOR_FFMPEG", raising=False)
    monkeypatch.setattr(fetch.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    assert fetch.find_ffmpeg() == exe


def test_missing_everywhere_returns_none(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("ARTIST_COLLECTOR_FFMPEG", raising=False)
    monkeypatch.setattr(fetch.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(tmp_path / "empty"))
    assert fetch.find_ffmpeg() is None


def test_portable_runtime_ffmpeg_is_found(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("ARTIST_COLLECTOR_FFMPEG", raising=False)
    monkeypatch.setattr(fetch.sys, "_MEIPASS", str(tmp_path / "meipass"), raising=False)
    runtime_dir = tmp_path / "data" / "runtime"
    runtime_dir.mkdir(parents=True)
    exe = runtime_dir / "ffmpeg.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    assert fetch.find_ffmpeg() == exe
