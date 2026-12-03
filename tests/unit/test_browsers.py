from pathlib import Path

from artist_collector.library import browsers


def test_detects_an_installed_browser(tmp_path: Path, monkeypatch) -> None:
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(browsers, "_BROWSER_PATHS", {"edge": (str(exe),)})
    assert browsers.installed_browsers() == ["edge"]


def test_returns_empty_when_none_found(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        browsers, "_BROWSER_PATHS", {"edge": (str(tmp_path / "missing.exe"),)}
    )
    assert browsers.installed_browsers() == []
