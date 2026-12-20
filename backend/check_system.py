"""Checks that this machine can run MG Paint from source with its OWN Python packages (nothing is bundled).

    py -3.10 check_system.py

Standard library only, so it runs even when every package is missing. Reads `requirements.txt` next to it.
Exit code 0 = ready (warnings are fine), 1 = something required is missing or broken.
"""

import importlib
import importlib.metadata as metadata
import os
import re
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
REQUIRED_PYTHON = (3, 10)
REQUIRED_FILES = (
    "run_server.py",
    "app/__init__.py",
    "app/main.py",
    "app/listen.py",
)

# Needed only with the hardware attached: the app starts without them (camera / PLC show as unavailable).
OPTIONAL = {"pypylon": "Basler camera", "pylogix": "Allen-Bradley PLC"}

# Several OpenCV wheels share the module name `cv2`: whichever was installed last silently wins.
OPENCV_WHEELS = ("opencv-python", "opencv-python-headless", "opencv-contrib-python", "opencv-contrib-python-headless")

# distribution name -> module that must really import (catches half-broken installs)
MODULES = {
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "pydantic": "pydantic",
    "pymongo": "pymongo",
    "PyJWT": "jwt",
    "bcrypt": "bcrypt",
    "python-dotenv": "dotenv",
    "numpy": "numpy",
    "opencv-python": "cv2",
    "email-validator": "email_validator",
}


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirements() -> list[tuple[str, str]]:
    """[(distribution, pinned version or '')] from requirements.txt."""
    path = HERE / "requirements.txt"
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        match = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*(?:==\s*([^\s;]+))?", line)
        if match:
            rows.append((match.group(1), match.group(2) or ""))
    return rows


def installed(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def mongo_reachable() -> tuple[str, bool] | None:
    uri = os.environ.get("MONGODB_URI", "")
    env = HERE / ".env"
    if not uri and env.is_file():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MONGODB_URI="):
                uri = line.split("=", 1)[1].strip()
    if not uri:
        return None
    parsed = urlparse(uri)
    host, port = parsed.hostname or "127.0.0.1", parsed.port or 27017
    if uri.startswith("mongodb+srv"):
        return f"{host} (Atlas / SRV)", True  # cannot be probed with a plain socket
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return f"{host}:{port}", True
    except OSError:
        return f"{host}:{port}", False


def main() -> int:
    problems: list[str] = []
    warnings: list[str] = []
    print(f"Python {sys.version.split()[0]} at {sys.executable}")
    major_minor = sys.version_info[:2]
    if major_minor == REQUIRED_PYTHON:
        pass
    elif major_minor == (3, 11):
        # Build PCs may only have 3.11; station Start-MG-Paint.bat still calls py -3.10.
        warnings.append(
            f"Python 3.11 is OK for packaging; stations should use "
            f"{REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]} (py -{REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]})"
        )
    else:
        problems.append(
            f"Python {REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]} is required "
            f"(this is {sys.version_info[0]}.{sys.version_info[1]})"
        )

    for relative in REQUIRED_FILES:
        if not (HERE / relative).is_file():
            problems.append(f"{relative} is missing from this MG Paint copy")
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    try:
        import app
        import app.listen  # noqa: F401

        loaded = Path(getattr(app, "__file__", "") or "").resolve()
        expected = (HERE / "app" / "__init__.py").resolve()
        if loaded != expected:
            problems.append(f"Python loaded the wrong app package from {loaded}")
    except Exception as exc:
        problems.append(f"import app.listen failed: {exc}")

    rows = requirements()
    if not rows:
        warnings.append("requirements.txt not found next to check_system.py: versions were not compared")
    print()
    print(f"{'package':28} {'needed':14} {'installed':14} status")
    for name, wanted in rows:
        have = installed(name)
        if have is None:
            if normal(name) in OPTIONAL:
                status = f"missing (optional: {OPTIONAL[normal(name)]} will be unavailable)"
                warnings.append(f"{name} is not installed - {OPTIONAL[normal(name)]} will be unavailable")
            else:
                status = "MISSING"
                problems.append(f"{name} is not installed (py -3.10 -m pip install {name}{'==' + wanted if wanted else ''})")
        elif wanted and have != wanted:
            status = "different version"
            warnings.append(f"{name} {have} is installed, {wanted} was tested")
        else:
            status = "ok"
        print(f"{name:28} {wanted or '-':14} {have or '-':14} {status}")

    print()
    for dist, module in MODULES.items():
        if installed(dist) is None and module != "cv2":
            continue  # already reported as missing above
        try:
            importlib.import_module(module)
        except Exception as exc:  # a broken install can fail with any error
            problems.append(f"import {module} failed: {exc}")
    cv2_wheels = [wheel for wheel in OPENCV_WHEELS if installed(wheel)]
    if len(cv2_wheels) > 1:
        warnings.append("several OpenCV wheels are installed (" + ", ".join(f"{w} {installed(w)}" for w in cv2_wheels) +
                        "); they overwrite each other's cv2 - keep only one")
    if not cv2_wheels:
        problems.append("no OpenCV wheel is installed (opencv-python)")

    mongo = mongo_reachable()
    if mongo is not None and not mongo[1]:
        warnings.append(f"MongoDB is not reachable at {mongo[0]} - start the MongoDB service before MG Paint")
    elif mongo is not None:
        print(f"MongoDB reachable at {mongo[0]}")

    for text in warnings:
        print(f"WARNING: {text}")
    for text in problems:
        print(f"PROBLEM: {text}")
    print()
    print("NOT READY" if problems else "READY" + (" (with warnings)" if warnings else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
