"""Development API: uvicorn reload on IPv4, plus IPv6 so http://localhost:3001 connects immediately."""

from __future__ import annotations

import socket
import subprocess
import sys
import threading
from pathlib import Path

PORT = 3001
BACKEND = Path(__file__).resolve().parent


def _pipe(source: socket.socket, target: socket.socket) -> None:
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            target.sendall(data)
    except OSError:
        pass
    finally:
        for sock, how in ((source, socket.SHUT_RD), (target, socket.SHUT_WR)):
            try:
                sock.shutdown(how)
            except OSError:
                pass


def _forward(client: socket.socket) -> None:
    upstream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        upstream.connect(("127.0.0.1", PORT))
    except OSError:
        client.close()
        upstream.close()
        return
    threading.Thread(target=_pipe, args=(client, upstream), daemon=True).start()
    threading.Thread(target=_pipe, args=(upstream, client), daemon=True).start()


def _serve_ipv6() -> None:
    listener = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("::", PORT))
        listener.listen(128)
    except OSError as exc:
        print(f"IPv6 listen skipped: {exc}", flush=True)
        listener.close()
        return
    while True:
        try:
            client, _addr = listener.accept()
        except OSError:
            return
        threading.Thread(target=_forward, args=(client,), daemon=True).start()


def main() -> int:
    threading.Thread(target=_serve_ipv6, daemon=True).start()
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        str(BACKEND),
        "--reload",
        "--reload-dir",
        str(BACKEND / "app"),
        "--reload-delay",
        "2",
        "--host",
        "0.0.0.0",
        "--port",
        str(PORT),
        "--timeout-graceful-shutdown",
        "3",
    ]
    return subprocess.call(command)


if __name__ == "__main__":
    raise SystemExit(main())
