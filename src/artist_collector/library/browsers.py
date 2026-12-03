from __future__ import annotations

import os
from pathlib import Path

# yt-dlp browser names -> common Windows install locations.
_BROWSER_PATHS: dict[str, tuple[str, ...]] = {
    "edge": (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ),
    "chrome": (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
    ),
    "brave": (
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe",
    ),
    "firefox": (
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
        r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
    ),
    "chromium": (
        r"C:\Program Files\Chromium\Application\chrome.exe",
        r"%LOCALAPPDATA%\Chromium\Application\chrome.exe",
    ),
    "vivaldi": (
        r"C:\Program Files\Vivaldi\Application\vivaldi.exe",
        r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe",
    ),
    "opera": (
        r"C:\Program Files\Opera\launcher.exe",
        r"%LOCALAPPDATA%\Programs\Opera\launcher.exe",
    ),
}


def installed_browsers() -> list[str]:
    """Return yt-dlp browser names whose executables were found, most common first."""
    found: list[str] = []
    for name, paths in _BROWSER_PATHS.items():
        for raw in paths:
            if Path(os.path.expandvars(raw)).is_file():
                found.append(name)
                break
    return found
