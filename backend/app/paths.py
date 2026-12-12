import sys
from pathlib import Path


def get_runtime_dir() -> Path:
    """Directory for .env, data/, and other writable runtime files."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_web_dir() -> Path | None:
    """Frontend build folder served by the backend (SPA)."""
    runtime = get_runtime_dir()
    candidates = [
        runtime.parent / "web",
        runtime / "web",
        runtime.parent / "frontend" / "dist",
    ]
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None
