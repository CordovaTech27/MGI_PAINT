"""Opens the UI in Edge (or Chrome) once the production server answers.

OPEN_BROWSER in .env:
    fullscreen  app window without browser bars, full screen; F11 leaves full screen (default)
    kiosk       locked full screen; only Alt+F4 closes it
    off         do not open a browser

The browser uses its own profile under <runtime>/browser-profile so it always starts as a
new window in the requested mode, even when Edge is already open on the desktop.
"""

import os
import shutil
import subprocess
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from app.paths import get_runtime_dir

WAIT_SECONDS = 60

_CANDIDATES = [
    ("msedge", r"Microsoft\Edge\Application\msedge.exe"),
    ("chrome", r"Google\Chrome\Application\chrome.exe"),
]


def _find_browser() -> str | None:
    for command, relative in _CANDIDATES:
        found = shutil.which(command)
        if found:
            return found
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base and (Path(base) / relative).is_file():
                return str(Path(base) / relative)
    return None


def _wait_until_up(port: int) -> bool:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def _launch(port: int, mode: str) -> None:
    if not _wait_until_up(port):
        print("Browser not opened: the server did not start", flush=True)
        return
    url = f"http://localhost:{port}/"
    browser = _find_browser()
    if browser is None:
        print(f"Edge/Chrome not found; opening {url} in the default browser", flush=True)
        webbrowser.open(url)
        return

    profile = get_runtime_dir() / "browser-profile"
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        browser,
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
    ]
    if mode == "kiosk":
        args += ["--kiosk", url, "--edge-kiosk-type=fullscreen"]
    else:
        # App window + fullscreen. Avoid attaching to an already-running Edge profile
        # that can make the window open and instantly quit.
        args += [f"--app={url}", "--start-fullscreen"]
    try:
        subprocess.Popen(args, close_fds=True)
        print(f"Opened {url} in {Path(browser).stem} ({mode})", flush=True)
        print("The black console window is the server — keep it open.", flush=True)
    except OSError as exc:
        print(f"Could not open the browser: {exc}; trying the default browser", flush=True)
        webbrowser.open(url)


def open_ui_when_ready(port: int) -> None:
    mode = os.getenv("OPEN_BROWSER", "fullscreen").strip().lower()
    if mode in ("off", "0", "false", "no", ""):
        return
    threading.Thread(target=_launch, args=(port, mode), name="open-browser", daemon=True).start()
