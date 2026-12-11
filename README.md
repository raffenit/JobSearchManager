# Job Search Manager

Self-hosted job-search tracker: a web UI for managing applications, a unified
inbox (Gmail + board alerts), scraped job listings, and AI-assisted materials
(cover letters, company briefs, interview prep).

Rebuilt from scratch — the original Python CLI is preserved under
[`archive/legacy-cli/`](archive/legacy-cli/). See [PLAN.md](PLAN.md) for
architecture and roadmap.

## Stack

- **Backend** — FastAPI + SQLModel + SQLite (`backend/`)
- **Frontend** — React 19 + Vite + Tailwind 4 (`frontend/`), built SPA served by
  the same container as the API
- **Deploy** — single container behind Caddy; `CADDY_STYLE=STANDALONE`
  (bundled Caddy) or `EXTERNAL` (shared `infrastructure/` Caddy on
  `media-network`), same pattern as Nutrition-Tracker

## Quickstart (local dev)

```bash
# Backend — http://localhost:8000 (API only until frontend is built)
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload

# Frontend — http://localhost:5173 (proxies /api → :8000)
cd frontend
npm install
npm run dev
```

Or build the SPA and let FastAPI serve everything from `:8000`:

```bash
cd frontend && npm run build
cd ../backend && WEB_DIR=../frontend/dist .venv/bin/uvicorn app.main:app
```

## Docker deploy

```bash
cp .env.example .env   # set CADDY_STYLE, JOBSEARCH_PORT, etc.
./deploy.sh            # build + up (STANDALONE by default)
./deploy.sh ps         # any docker compose args pass through
```

- **STANDALONE**: bundled Caddy publishes `JOBSEARCH_PORT` (default 3020).
- **EXTERNAL**: set `CADDY_STYLE=EXTERNAL` and add a `:3020` route to
  `docker-files/infrastructure/Caddyfile` (see PLAN.md).

Data lives in `./data/` (SQLite) — gitignored, bind-mounted into the container.

## Gmail integration

Set `GMAIL_CLIENT_ID` / `GMAIL_CLIENT_SECRET` in `.env` (see `.env.example`),
then open **Inbox** in the UI and click **Connect Gmail** — the OAuth callback
lands back on `/` and scheduled sync starts automatically (every
`GMAIL_SYNC_INTERVAL_MINUTES`, default 15). Only job-related threads are
stored; auto-linking to applications is heuristic — use the per-thread
"unlinked — assign…" dropdown to fix misses. Sync state and the OAuth token
live in `data/` (gitignored).

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests/ -q
cd frontend && npm run build   # includes tsc typecheck
```

## Layout

| Path | Purpose |
| --- | --- |
| `backend/app/` | API + models + DB |
| `frontend/src/` | React SPA (Dashboard, Pipeline, Inbox, Jobs) |
| `prompts/` | LLM prompt library for planned AI features |
| `caddy/` | Bundled-Caddy Caddyfile |
| `archive/legacy-cli/` | Original Python scraper CLI (reference only) |
