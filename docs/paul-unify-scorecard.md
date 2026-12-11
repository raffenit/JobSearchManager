# PAUL UNIFY Scorecard — scaffold rebuild (2026-12-10)

## 1. Code Modularity & Health

| Metric | Result | Notes |
| --- | --- | --- |
| Cyclomatic complexity ≤10 | Pass | Routers are thin CRUD; views are presentational |
| Component coupling | Pass | `api.ts`/`hooks/` boundary; views receive props only |
| File/function size | Ask | `PipelineView.tsx` ~142 lines (over 100 soft cap) — acceptable for scaffold; split stage-column/card into components when it grows |
| Duplication | Pass | Shared badges, single fetch wrapper, single data hook |

## 2. UI Simplicity & Cohesiveness

| Metric | Result | Notes |
| --- | --- | --- |
| Action path depth | Pass | Track application: 1 click + form; stage change: 1 select |
| Element density | Pass | Functional-only scaffold views |
| UI consistency | Pass | Loading/error/pending states on all async controls; hover/focus/disabled styles present |
| Streamlined UX | Pass | Tab nav, no duplicated info |

## 3. Technical Validation

- [x] **Tests:** `pytest tests/ -q` → 4 passed; `npm run build` (tsc + vite) clean; smoke test confirmed SPA + `/api` served from one origin.
- [x] **Documentation:** README, AGENTS.md, CODE-MAP.md, PLAN.md written; prompts/ indexed.
- [x] **Diagnostics:** API returns FastAPI default errors; tests assert status codes; stage filter covered.

**Final Recommendation:** Proceed — scaffold verified; next PLAN is Gmail OAuth sync (PLAN.md build order step 2).

---

## Scorecard — Gmail OAuth + sync (2026-12-10)

## 1. Code Modularity & Health

| Metric | Result | Notes |
| --- | --- | --- |
| Cyclomatic complexity ≤10 | Pass | `sync.py` split into `_collect_message_ids`/`_upsert_thread`/`_upsert_messages`; rules/linking are pure functions |
| Component coupling | Pass | `services/gmail/` modules depend inward only; `run_sync` accepts injected client for tests |
| File/function size | Pass | InboxView split → `GmailBar` + `ThreadRow`; all files < ~200 lines |
| Duplication | Pass | Message parsing shared via `parse_message`; no copy-paste heuristics |

## 2. UI Simplicity & Cohesiveness

| Metric | Result | Notes |
| --- | --- | --- |
| Action path depth | Pass | Connect: 1 click → Google → back; Sync: 1 click |
| Element density | Pass | Status pill + sync button inline in Inbox header |
| UI consistency | Pass | Pending ("Syncing…"/disabled), success notice, error banner — all async paths covered |
| Streamlined UX | Pass | Link dropdown replaces manual ID entry |

## 3. Technical Validation

- [x] **Tests:** 17 passed — rules table cases, linking ambiguity, sync bootstrap/dedup/link with fake client; `npm run build` clean.
- [x] **Documentation:** CODE-MAP, README (Gmail section), .env.example updated; plan-gmail-sync.md linked.
- [x] **Diagnostics:** sync returns per-stage stats + error list; HistoryExpired falls back to bootstrap with warning log; OAuth state is single-use.

**Final Recommendation:** Proceed — pending live verification: real OAuth consent + first mailbox sync (requires user action in browser).
