import zipfile
from pathlib import Path

import pytest

from artist_collector import runtime


def test_data_dir_honours_env_override(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(tmp_path / "custom"))
    assert runtime.data_dir() == tmp_path / "custom"
    assert runtime.runtime_dir() == tmp_path / "custom" / "runtime"


def test_runtime_ready_requires_both_binaries(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(tmp_path))
    (tmp_path / "runtime").mkdir(parents=True)
    assert runtime.runtime_ready() is False
    (tmp_path / "runtime" / "yt-dlp.exe").write_bytes(b"")
    assert runtime.runtime_ready() is False
    (tmp_path / "runtime" / "ffmpeg.exe").write_bytes(b"")
    assert runtime.runtime_ready() is True


def test_ensure_runtime_skips_existing_files(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(tmp_path))
    (tmp_path / "runtime").mkdir(parents=True)
    (tmp_path / "runtime" / "yt-dlp.exe").write_bytes(b"")
    (tmp_path / "runtime" / "ffmpeg.exe").write_bytes(b"")

    def boom(*_args, **_kwargs):
        raise AssertionError("should not download when runtime exists")

    monkeypatch.setattr(runtime, "_download_file", boom)
    monkeypatch.setattr(runtime, "_install_ffmpeg", boom)
    runtime.ensure_runtime()


def test_ensure_runtime_downloads_missing_pieces(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ARTIST_COLLECTOR_DATA", str(tmp_path))
    calls: list[str] = []

    def fake_download(url: str, destination: Path, label: str, progress=None) -> None:
        calls.append(label)
        destination.write_bytes(b"")

    def fake_ffmpeg(progress=None) -> None:
        calls.append("ffmpeg")
        runtime.runtime_ffmpeg().write_bytes(b"")

    monkeypatch.setattr(runtime, "_download_file", fake_download)
    monkeypatch.setattr(runtime, "_install_ffmpeg", fake_ffmpeg)
    runtime.ensure_runtime()
    assert calls == ["yt-dlp", "ffmpeg"]


def test_extract_ffmpeg_from_archive(tmp_path: Path) -> None:
    archive = tmp_path / "ffmpeg.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("ffmpeg-9.1-essentials_build/bin/ffmpeg.exe", b"ffmpeg-bytes")
        bundle.writestr("ffmpeg-9.1-essentials_build/bin/ffprobe.exe", b"ffprobe-bytes")
        bundle.writestr("ffmpeg-9.1-essentials_build/doc/readme.txt", b"nope")

    destination = tmp_path / "runtime"
    destination.mkdir()
    runtime._extract_ffmpeg(archive, destination)

    assert (destination / "ffmpeg.exe").read_bytes() == b"ffmpeg-bytes"
    assert (destination / "ffprobe.exe").read_bytes() == b"ffprobe-bytes"
    assert not (destination / "readme.txt").exists()


def test_extract_ffmpeg_rejects_archive_without_binary(tmp_path: Path) -> None:
    archive = tmp_path / "ffmpeg.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("readme.txt", b"nothing here")

    destination = tmp_path / "runtime"
    destination.mkdir()
    with pytest.raises(RuntimeError):
        runtime._extract_ffmpeg(archive, destination)
