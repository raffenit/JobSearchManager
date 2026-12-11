import sys
import tempfile
from pathlib import Path

# Point the app at a throwaway SQLite DB before anything imports it.
_backend_dir = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_backend_dir))

_test_db = Path(tempfile.mkdtemp()) / "test.db"
import os  # noqa: E402

os.environ["DATABASE_URL"] = f"sqlite:///{_test_db}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client() -> TestClient:
    # Fresh tables per test so cases don't leak state into each other.
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def session() -> Session:
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session
