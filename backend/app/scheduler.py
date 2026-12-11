"""Background scheduler for periodic sync jobs.

- Gmail sync on an interval when enabled and connected.
- Job-source polling (watched orgs' career sites) on a longer interval.
"""

import logging
import os

from apscheduler.schedulers.background import BackgroundScheduler
from sqlmodel import Session

from app.db import engine
from app.services.gmail import sync as gmail_sync
from app.services.gmail import tokens
from app.services.jobsources.poller import poll_all

log = logging.getLogger(__name__)

_GMAIL_INTERVAL_MINUTES = int(os.environ.get("GMAIL_SYNC_INTERVAL_MINUTES", "15"))
_GMAIL_ENABLED = os.environ.get("GMAIL_SYNC_ENABLED", "true").lower() not in {"0", "false", "no"}
_JOB_SOURCES_INTERVAL_HOURS = float(os.environ.get("JOB_SOURCES_INTERVAL_HOURS", "6"))
_JOB_SOURCES_ENABLED = os.environ.get("JOB_SOURCES_ENABLED", "true").lower() not in {
    "0",
    "false",
    "no",
}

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


def _run_job_source_poll() -> None:
    try:
        with Session(engine) as session:
            stats = poll_all(session)
        log.info("scheduled job-source poll: %s", stats.as_dict())
    except Exception:
        log.exception("scheduled job-source poll failed")


def start_scheduler() -> None:
    global _scheduler
    gmail_on = _GMAIL_ENABLED and tokens.is_configured()
    if not gmail_on and not _JOB_SOURCES_ENABLED:
        log.info("scheduler disabled: gmail=%s job-sources=%s", gmail_on, _JOB_SOURCES_ENABLED)
        return
    _scheduler = BackgroundScheduler(timezone="UTC")
    if gmail_on:
        _scheduler.add_job(
            _run_gmail_sync,
            "interval",
            minutes=_GMAIL_INTERVAL_MINUTES,
            id="gmail-sync",
            max_instances=1,
            coalesce=True,
        )
    if _JOB_SOURCES_ENABLED:
        _scheduler.add_job(
            _run_job_source_poll,
            "interval",
            hours=_JOB_SOURCES_INTERVAL_HOURS,
            id="job-source-poll",
            max_instances=1,
            coalesce=True,
        )
    _scheduler.start()
    log.info(
        "scheduler started: gmail=%s job-sources=every %sh",
        gmail_on,
        _JOB_SOURCES_INTERVAL_HOURS,
    )


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
