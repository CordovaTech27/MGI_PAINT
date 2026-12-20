"""Production entry point: runs the API and serves the built frontend, without reload.

Used by the packaged MG-Paint-Backend.exe and runnable from source with `py -3.10 backend/run_server.py`.
"""

import multiprocessing
import socket
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent

if not getattr(sys, "frozen", False):
    # The station copy must load backend/app, not another package named app.
    backend = str(BACKEND)
    sys.path = [backend] + [entry for entry in sys.path if entry != backend]


def listen_sockets(port: int) -> list[socket.socket]:
    """Bind IPv4 and IPv6 so http://localhost works without a failed ::1 attempt."""
    sockets: list[socket.socket] = []
    ipv4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ipv4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ipv4.bind(("0.0.0.0", port))
    ipv4.listen(2048)
    ipv4.set_inheritable(True)
    sockets.append(ipv4)
    try:
        ipv6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        ipv6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        ipv6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ipv6.bind(("::", port))
        ipv6.listen(2048)
        ipv6.set_inheritable(True)
        sockets.append(ipv6)
    except OSError as exc:
        print(f"IPv6 listen skipped: {exc}", flush=True)
    return sockets


def require_local_app() -> None:
    """Refuse a different package named app, which would hide app.listen."""
    import app

    loaded = Path(getattr(app, "__file__", "") or "").resolve()
    expected = (BACKEND / "app" / "__init__.py").resolve()
    if loaded != expected:
        raise SystemExit(
            "MG Paint loaded the wrong app package from "
            f"{loaded or 'an unknown location'}. Start it with Start-MG-Paint.bat."
        )


def main() -> None:
    import asyncio

    import uvicorn

    require_local_app()
    from app.browser_launcher import open_ui_when_ready
    from app.config import PORT
    from app.main import app

    open_ui_when_ready(PORT)
    config = uvicorn.Config(app, timeout_graceful_shutdown=3)
    server = uvicorn.Server(config)
    asyncio.run(server.serve(sockets=listen_sockets(PORT)))


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
