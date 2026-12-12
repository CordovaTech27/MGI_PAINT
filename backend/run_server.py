"""Production entry point: runs the API and serves the built frontend, without reload.

Used by the packaged MG-Paint-Backend.exe and runnable from source with `py -3.10 backend/run_server.py`.
"""

import multiprocessing
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> None:
    import uvicorn

    from app.browser_launcher import open_ui_when_ready
    from app.config import PORT
    from app.main import app

    open_ui_when_ready(PORT)
    uvicorn.run(app, host="0.0.0.0", port=PORT, timeout_graceful_shutdown=3)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
