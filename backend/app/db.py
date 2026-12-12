import os
from collections.abc import Iterator
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "jobsearch.db"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args)


def init_db() -> None:
    from app import models  # noqa: F401 — ensure tables are registered

    SQLModel.metadata.create_all(engine)
    _migrate_sqlite(engine)


def _migrate_sqlite(engine) -> None:
    """Add columns introduced after the initial schema.

    create_all won't ALTER existing tables; for the small set of additive
    columns we need, PRAGMA table_info + ALTER TABLE is enough. If a column
    ever needs a type change or backfill, replace this with Alembic.
    """
    if not str(engine.url).startswith("sqlite"):
        return
    import sqlite3

    additions = {
        "thread": {
            "match_score": "INTEGER NOT NULL DEFAULT 0",
            "needs_review": "BOOLEAN NOT NULL DEFAULT 0",
            "review_verdict": "TEXT",
            "reviewed_at": "DATETIME",
            "junk_reason": "TEXT",
            "mail_kind": "TEXT NOT NULL DEFAULT 'update'",
            "risk_flags": "TEXT",
        },
        "application": {
            "kind": "TEXT NOT NULL DEFAULT 'JOB'",
            "match_analysis": "TEXT",
        },
        "trackedorg": {
            "careers_url": "TEXT",
            "domain_aliases": "TEXT",
            "is_staffing": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "joblisting": {
            "tracked_org_id": "INTEGER REFERENCES trackedorg(id)",
            "salary_min": "REAL",
            "salary_max": "REAL",
            "salary_text": "TEXT",
            "embedding": "TEXT",
            "embedding_hash": "TEXT",
            "score_version": "INTEGER",
        },
        "userprofile": {
            "excluded_keywords": "TEXT",
            "employment_types": "TEXT",
            "full_name": "TEXT",
            "phone": "TEXT",
            "linkedin_url": "TEXT",
            "portfolio_url": "TEXT",
            "salary_expectation": "TEXT",
            "work_authorization": "TEXT",
            "resume_filename": "TEXT",
            "resume_text": "TEXT",
            "resume_uploaded_at": "DATETIME",
            "llm_providers": "TEXT",
        },
    }
    with engine.connect() as conn:
        for table, columns in additions.items():
            existing = {
                row[1]
                for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")
            }
            for name, ddl in columns.items():
                if name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
        # Staffing engagements that were auto-seeded at APPLIED move to the
        # staffing-specific ACTIVE stage (idempotent).
        conn.exec_driver_sql(
            "UPDATE application SET stage='ACTIVE' "
            "WHERE kind='STAFFING' AND stage='APPLIED'"
        )
        conn.commit()


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
