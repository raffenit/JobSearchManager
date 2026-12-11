"""Background scheduler for periodic sync jobs.

Runs Gmail sync on an interval when enabled and connected. Disabled via
GMAIL_SYNC_ENABLED=false or when OAuth credentials aren't configured.
"""

import logging
import os

from apscheduler.schedulers.background import BackgroundScheduler
from sqlmodel import Session

from app.db import engine
from app.services.gmail import sync as gmail_sync
from app.services.gmail import tokens

log = logging.getLogger(__name__)

_INTERVAL_MINUTES = int(os.environ.get("GMAIL_SYNC_INTERVAL_MINUTES", "15"))
_ENABLED = os.environ.get("GMAIL_SYNC_ENABLED", "true").lower() not in {"0", "false", "no"}

_scheduler: BackgroundScheduler | None = None


def _run_gmail_sync() -> None:
    if not tokens.is_connected():
        return
    try:
        with Session(engine) as session:
            stats = gmail_sync.run_sync(session)
        log.info("scheduled gmail sync: %s", stats.as_dict())
    except Exception:
        log.exception("scheduled gmail sync failed")


def start_scheduler() -> None:
    global _scheduler
    if not _ENABLED or not tokens.is_configured():
        log.info("gmail scheduler disabled (enabled=%s, configured=%s)", _ENABLED, tokens.is_configured())
        return
    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(
        _run_gmail_sync,
        "interval",
        minutes=_INTERVAL_MINUTES,
        id="gmail-sync",
        max_instances=1,
        coalesce=True,
    )
    _scheduler.start()
    log.info("gmail scheduler started: every %s min", _INTERVAL_MINUTES)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
