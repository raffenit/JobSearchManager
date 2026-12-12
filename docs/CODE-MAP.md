# Code map — feature → files

## Backend (`backend/app/`)

| Concern | Path | Symbols |
| --- | --- | --- |
| App entry / SPA mount | `main.py` | `app`, `lifespan`, `health`, `WEB_DIR` |
| DB engine/session | `db.py` | `engine`, `init_db`, `get_session`, `DATABASE_URL` |
| Domain models | `models.py` | `Application`, `JobListing` (+`tracked_org_id`), `Thread` (+`match_score`/`needs_review`/`review_verdict`), `Message`, `SyncState`, `TrackedOrg` (+`careers_url`), enums, schemas |
| Applications API | `api/applications.py` | `list_applications`, `create_application`, `get_application`, `update_application`, `delete_application` |
| Threads API | `api/threads.py` | `list_threads`, `get_thread`, `update_thread` (link/unlink), `list_messages` |
| Gmail API | `api/gmail.py` | `gmail_auth_url`, `gmail_callback`, `gmail_status`, `gmail_sync_now`, `gmail_configured` |
| Tracked orgs API | `api/tracked_orgs.py` | `list_tracked_orgs`, `create_tracked_org`, `update_tracked_org`, `delete_tracked_org` |
| Listings API | `api/listings.py` | `list_listings`, `poll_now` |
| Career-platform adapters | `services/jobsources/` | `registry.detect_adapter`, adapters: `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`; `poller.poll_all`/`poll_org`/`upsert_listing` |
| Scheduler | `scheduler.py` | `start_scheduler`, `stop_scheduler` (interval Gmail sync) |
| Gmail — OAuth tokens | `services/gmail/tokens.py` | `build_auth_url`, `complete_authorization`, `get_access_token`, `is_connected` |
| Gmail — REST client | `services/gmail/client.py` | `GmailClient`, `parse_message`, `extract_email_address`, `HistoryExpiredError` |
| Gmail — classification | `services/gmail/rules.py` | `classify_sender`, `is_job_related` (keyword + watched-domain rules), `sender_domain_labels`, `normalize_company_name`, `normalize_domain` |
| Gmail — auto-link | `services/gmail/linking.py` | `suggest_application` |
| Gmail — sync | `services/gmail/sync.py` | `run_sync`, `SyncStats`, `BOOTSTRAP_QUERY` |
| Tests | `tests/` | `conftest.py` (fresh SQLite per test), `test_applications.py`, `test_gmail_rules.py`, `test_gmail_linking.py`, `test_gmail_sync.py` |

## Frontend (`frontend/src/`)

| Concern | Path | Symbols |
| --- | --- | --- |
| API client | `api.ts` | `api.listApplications`, `api.createApplication`, `api.updateApplication`, `api.deleteApplication`, `api.listThreads`, `api.listMessages`, `api.listTrackedOrgs`, `api.createTrackedOrg`, `api.deleteTrackedOrg`, `api.gmail*` |
| Shared types | `types.ts` | `Application`, `Thread`, `Message`, stage/source unions |
| Data hook | `hooks/useApplications.ts` | `useApplications` |
| Badges | `components/badges.tsx` | `StageBadge`, `SourceBadge`, `STAGE_ORDER` |
| Gmail controls | `components/GmailBar.tsx` | `GmailBar` (connect / status / sync-now) |
| Tracked orgs panel | `components/TrackedOrgs.tsx` | `TrackedOrgs` (watchlist CRUD + optional pipeline entry) |
| Views | `views/` | `DashboardView`, `PipelineView`, `InboxView`, `JobsView` |
| App shell | `App.tsx` | tab nav + view switching |

## Deploy / ops

| Concern | Path |
| --- | --- |
| Multi-stage image | `Dockerfile` (node build → python:3.12-slim, serves SPA + API on :3020) |
| Compose (app only) | `docker-compose.yml` — external `media-network`, `./data:/data` |
| Compose (bundled Caddy) | `docker-compose.standalone.yml` |
| Caddy route | `caddy/Caddyfile` — `:3020 → jobsearch-manager:3020` |
| Deploy dispatch | `deploy.sh` — `CADDY_STYLE` is `STANDALONE` or `EXTERNAL` |
| Env template | `.env.example` |
| LLM prompt library | `prompts/*.md` |
| Legacy CLI (reference) | `archive/legacy-cli/` |

## Data flow

```text
React SPA ──/api──▶ FastAPI routers ──▶ SQLModel ──▶ SQLite (./data/jobsearch.db)
                     │
                     └─ StaticFiles mount serves frontend/dist at /
```
