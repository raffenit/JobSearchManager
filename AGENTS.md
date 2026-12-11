# Job Search Manager

Self-hosted job-search tracker: FastAPI + SQLite backend, React + Vite +
Tailwind frontend, single container behind Caddy (STANDALONE bundled or
EXTERNAL shared `media-network` proxy — see `PLAN.md`).

The old Python CLI lives in `archive/legacy-cli/` — reference only, do not
extend it.

## Finding code

1. [docs/CODE-MAP.md](./docs/CODE-MAP.md) — modules and entrypoints.
2. Ripgrep class/function names; no line-number maps.

## Commands

- Backend tests: `cd backend && .venv/bin/python -m pytest tests/ -q`
- Backend dev: `cd backend && .venv/bin/uvicorn app.main:app --reload` (:8000)
- Frontend dev: `cd frontend && npm run dev` (:5173, proxies `/api` → :8000)
- Frontend build/typecheck: `cd frontend && npm run build`
- Deploy: `./deploy.sh` (`CADDY_STYLE` in `.env`); pass-through compose args
  (`./deploy.sh ps`, `./deploy.sh logs -f jobsearch`)

## Conventions

- API routers in `backend/app/api/`; domain models + enums in
  `backend/app/models.py`; DB engine/session in `backend/app/db.py`.
- `Application` is the spine entity — threads, listings, and future AI
  artifacts link to it.
- Frontend: types in `src/types.ts`, fetch wrapper in `src/api.ts`, data hooks
  in `src/hooks/`, views in `src/views/`. Components < ~100 lines; no `any`.
- Every async control shows pending + settled (success/error) state — see
  workspace `ui-interaction-feedback.md`.
- SQLite DB and `data/` are gitignored runtime state; never commit `.env` or
  `archive/legacy-cli/res/config.json` contents (may hold keys).
- LLM prompt templates live in `prompts/` — the future `services/ai/` layer
  loads them; keep `{placeholder}` convention.

## Agent rules

Project rules live in `.agents/rules/` (canonical) with symlinks in `.devin/rules/`, `.cursor/rules/`, and `.cline/rules/` — edit only `.agents/rules/`. Workspace-global rules are in the parent `Projects/.agents/rules/`.
