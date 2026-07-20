"""Application entry point.

Wires the whole system together and runs it as one process:

  * builds the storage backend (from config),
  * constructs the MeetingManager (multi-session controller),
  * constructs the MeetingScheduler and seeds it from meetings.json (if any),
  * builds the FastAPI dashboard,
  * starts the scheduler inside the FastAPI lifespan and stops everything
    cleanly on shutdown.

Run with:   python main.py
"""

from __future__ import annotations

import atexit
import json
import os
import sys
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from urllib import request as urllib_request

import uvicorn

from app.infrastructure.config import get_settings
from app.api.dashboard_api import create_app
from app.core.manager.meeting_manager import MeetingManager
from app.core.scheduler.meeting_scheduler import MeetingScheduler
from app.infrastructure.utils.logger import get_logger, setup_logging
from app.infrastructure.utils.models import ScheduledMeeting

BACKEND_DIR = Path(__file__).resolve().parent
SEED_FILE = BACKEND_DIR / "data/meetings.json"


def _dbg_report(event: str, data: dict) -> None:
    root = BACKEND_DIR.parent
    env_path = root / ".dbg" / "backend-stops-session.env"
    url = "http://127.0.0.1:7777/event"
    session_id = "backend-stops-session"
    try:
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("DEBUG_SERVER_URL="):
                    url = line.split("=", 1)[1].strip()
                elif line.startswith("DEBUG_SESSION_ID="):
                    session_id = line.split("=", 1)[1].strip()
    except Exception:
        return

    payload = {
        "sessionId": session_id,
        "runId": "pre",
        "hypothesisId": "E",
        "location": "backend/main.py",
        "msg": event,
        "data": data,
    }
    try:
        req = urllib_request.Request(
            url=url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib_request.urlopen(req, timeout=2).read()
    except Exception:
        return


def _install_debug_hooks() -> None:
    root = BACKEND_DIR.parent
    dbg_dir = root / ".dbg"
    try:
        dbg_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    try:
        import faulthandler

        fh_path = dbg_dir / "faulthandler-backend-stops-session.log"
        fh_file = fh_path.open("a", encoding="utf-8")
        faulthandler.enable(file=fh_file, all_threads=True)
    except Exception:
        pass

    def _atexit() -> None:
        _dbg_report(
            "atexit",
            {
                "pid": os.getpid(),
                "python": sys.version,
            },
        )

    atexit.register(_atexit)

    def _excepthook(exc_type, exc, tb) -> None:
        _dbg_report(
            "sys.excepthook",
            {
                "pid": os.getpid(),
                "exc_type": getattr(exc_type, "__name__", str(exc_type)),
                "exc": str(exc),
                "traceback": "".join(traceback.format_tb(tb)),
            },
        )
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _excepthook


def _load_seed_meetings() -> list[ScheduledMeeting]:
    """Optionally load scheduled meetings from a meetings.json file."""
    if not SEED_FILE.exists():
        return []
    raw = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    return [ScheduledMeeting(**item) for item in raw]


def build_application():
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    log = get_logger("main")

    manager = MeetingManager()
    scheduler = MeetingScheduler(manager)
    scheduler.add_meetings(_load_seed_meetings())

    @asynccontextmanager
    async def lifespan(app):
        log.info(
            "Starting Meeting AI (env=%s, storage=%s, max_sessions=%d)",
            settings.environment, settings.storage_backend,
            settings.max_concurrent_sessions,
        )
        scheduler.start()
        try:
            yield
        finally:
            log.info("Stopping Meeting AI...")
            await scheduler.stop()
            await manager.shutdown()

    app = create_app(manager, scheduler)
    app.router.lifespan_context = lifespan
    return app, settings


app, _settings = build_application()


def main() -> None:
    _install_debug_hooks()
    started_at = time.time()
    _dbg_report(
        "uvicorn.run start",
        {
            "pid": os.getpid(),
            "host": _settings.api_host,
            "port": _settings.api_port,
            "storage_backend": _settings.storage_backend,
        },
    )
    uvicorn.run(
        app,
        host=_settings.api_host,
        port=_settings.api_port,
        log_level=_settings.log_level.lower(),
    )
    _dbg_report(
        "uvicorn.run end",
        {
            "pid": os.getpid(),
            "elapsed_sec": time.time() - started_at,
        },
    )


if __name__ == "__main__":
    main()
