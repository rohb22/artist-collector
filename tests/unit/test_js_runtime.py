from artist_collector.download import fetch


def test_warns_when_no_js_runtime(monkeypatch) -> None:
    monkeypatch.delattr(fetch.sys, "frozen", raising=False)
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    monkeypatch.setattr(fetch.importlib.util, "find_spec", lambda _name: None)
    warning = fetch.js_runtime_warning()
    assert warning is not None
    assert "yt-dlp[default]" in warning
    assert fetch.js_runtime_available() is False


def test_no_warning_when_ejs_installed(monkeypatch) -> None:
    monkeypatch.delattr(fetch.sys, "frozen", raising=False)
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    monkeypatch.setattr(fetch.importlib.util, "find_spec", lambda _name: object())
    assert fetch.js_runtime_warning() is None
    assert fetch.js_runtime_available() is True


def test_no_warning_in_frozen_builds(monkeypatch) -> None:
    monkeypatch.setattr(fetch.sys, "frozen", True, raising=False)
    monkeypatch.setattr(fetch.importlib.util, "find_spec", lambda _name: None)
    assert fetch.js_runtime_warning() is None
