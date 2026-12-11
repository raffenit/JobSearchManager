# Code map — feature → files

## Backend (`backend/app/`)

| Concern | Path | Symbols |
| --- | --- | --- |
| App entry / SPA mount | `main.py` | `app`, `lifespan`, `health`, `WEB_DIR` |
| DB engine/session | `db.py` | `engine`, `init_db`, `get_session`, `DATABASE_URL` |
| Domain models | `models.py` | `Application`, `JobListing`, `Thread`, `Message`, enums (`ApplicationStage`, `JobSource`, `MailSource`, `ListingStatus`), schemas (`ApplicationCreate/Update`, `ThreadRead`, `MessageRead`) |
| Applications API | `api/applications.py` | `list_applications`, `create_application`, `get_application`, `update_application`, `delete_application` |
| Threads API | `api/threads.py` | `list_threads`, `get_thread`, `list_messages` |
| Tests | `tests/` | `conftest.py` (fresh SQLite per test), `test_applications.py` |

## Frontend (`frontend/src/`)

| Concern | Path | Symbols |
| --- | --- | --- |
| API client | `api.ts` | `api.listApplications`, `api.createApplication`, `api.updateApplication`, `api.deleteApplication`, `api.listThreads`, `api.listMessages` |
| Shared types | `types.ts` | `Application`, `Thread`, `Message`, stage/source unions |
| Data hook | `hooks/useApplications.ts` | `useApplications` |
| Badges | `components/badges.tsx` | `StageBadge`, `SourceBadge`, `STAGE_ORDER` |
| Views | `views/` | `DashboardView`, `PipelineView`, `InboxView`, `JobsView` |
| App shell | `App.tsx` | tab nav + view switching |

## Deploy / ops

| Concern | Path |
| --- | --- |
| Multi-stage image | `Dockerfile` (node build → python:3.12-slim, serves SPA + API on :3020) |
| Compose (app only) | `docker-compose.yml` — external `media-network`, `./data:/data` |
| Compose (bundled Caddy) | `docker-compose.standalone.yml` |
| Caddy route | `caddy/Caddyfile` — `:3020 → jobsearch-manager:3020` |
| Deploy dispatch | `deploy.sh` — `CADDY_STYLE=STANDALONE|EXTERNAL` |
| Env template | `.env.example` |
| LLM prompt library | `prompts/*.md` |
| Legacy CLI (reference) | `archive/legacy-cli/` |

## Data flow

```text
React SPA ──/api──▶ FastAPI routers ──▶ SQLModel ──▶ SQLite (./data/jobsearch.db)
                     │
                     └─ StaticFiles mount serves frontend/dist at /
```
