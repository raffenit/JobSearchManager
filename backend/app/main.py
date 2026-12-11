import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import applications, blocked, gmail, listings, profile, threads, tracked_orgs
from app.db import init_db
from app.scheduler import start_scheduler, stop_scheduler

WEB_DIR = Path(os.environ.get("WEB_DIR", Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"))

# Load repo-root .env for local dev (Docker gets env vars from compose instead).
for _env_candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
    if _env_candidate.is_file():
        load_dotenv(_env_candidate)
        break


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="Job Search Manager", lifespan=lifespan)

_cors_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(applications.router, prefix="/api")
app.include_router(threads.router, prefix="/api")
app.include_router(gmail.router, prefix="/api")
app.include_router(tracked_orgs.router, prefix="/api")
app.include_router(listings.router, prefix="/api")
app.include_router(profile.router, prefix="/api")
app.include_router(blocked.router, prefix="/api")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
