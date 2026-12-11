# PLAN — Gmail OAuth + sync (build order step 2)

## Objective

Ingest Gmail threads relevant to the job search into `threads`/`messages`,
auto-link them to `applications`, and surface them in the existing Inbox view —
with incremental sync so it stays current without re-reading the mailbox.

## Acceptance criteria

- [ ] OAuth flow completes from the UI; connection status visible.
- [ ] Manual "Sync now" ingests matching threads; re-runs dedupe cleanly.
- [ ] Incremental sync via `history.list` resumes from a persisted cursor;
      falls back to a bounded `messages.list` query on first run / cursor expiry.
- [ ] Job-mail classification maps known senders to `MailSource`
      (gmail / indeed-alert / linkedin-alert / other); unknown job-ish mail
      lands as `other` or stays unclassified per rules below.
- [ ] Auto-link sets `application_id` only above a confidence threshold;
      everything else stays unlinked (visible via existing `unlinked_only` filter).
- [ ] Manual link/unlink via `PATCH /api/threads/{id}`.
- [ ] Unit tests for rules + linking + sync (HTTP mocked); integration smoke
      against a real mailbox is manual.

## Boundaries (NOT this step)

- No compose/send/reply (needs `gmail.send`/`gmail.compose` scope — phase 2b).
- No LinkedIn/Indeed scraping; board alert *emails* only.
- No AI features; no scheduler polish beyond a working interval.

## Google Cloud prerequisites (user action)

1. Create/select a Google Cloud project → enable **Gmail API**.
2. OAuth consent screen → External → app name "Job Search Manager".
3. **Publish the app** (leave unverified). Do NOT leave it in "Testing" mode:
   testing-mode refresh tokens expire every 7 days → weekly re-auth. Published
   but unverified shows a one-time "Google hasn't verified this app" warning
   (Advanced → Go to app) and refresh tokens persist. Restricted-scope
   verification is only needed for public multi-user apps — not us.
4. OAuth client: **Web application**; authorized redirect URI
   `http://localhost:3020/api/gmail/callback` (adjust for EXTERNAL deploy host).
5. Add `GMAIL_CLIENT_ID` / `GMAIL_CLIENT_SECRET` to `.env`.

Scopes: request **`gmail.readonly`** only for this step. Adding send/compose
later triggers one re-consent — acceptable, keeps the stored token minimal.

## Backend design

New package `backend/app/services/gmail/`:

| Module | Responsibility |
| --- | --- |
| `client.py` | Thin httpx wrapper over Gmail REST (`users.watch`-free): `list_history`, `get_thread`, `get_message`, token refresh. No `google-api-python-client` — fewer deps, easy to mock. |
| `rules.py` | `classify_thread(thread) -> MailSource` + `is_job_related(thread) -> bool`. Sender-domain/subject heuristics: indeed.com, linkedin.com/msgs, greenhouse.io, lever.co, myworkdayjobs/workday, ashbyhq, smartrecruiters, icims, plus subject patterns ("application", "interview", "offer", "reject"). Thresholds as named constants. |
| `linking.py` | `suggest_application(thread, applications) -> application_id | None`. Normalize company names (strip Inc/LLC/corp, lowercase); match against sender domain + subject tokens; require a unique confident match else None. |
| `sync.py` | Orchestrator: load cursor → `history.list` (or bootstrap query) → fetch threads → classify → upsert `Thread`/`Message` → link → save cursor. Idempotent via `provider_thread_id` + message `external_id`. |
| `tokens.py` | OAuth token lifecycle: build auth URL (with `state`), exchange code, refresh access token, persist to `data/gmail_token.json` (gitignored `data/` volume). File-based, mode 0600 — simpler than a DB table for a single user. |

API (`backend/app/api/gmail.py`):

- `GET /api/gmail/auth/url` → returns OAuth URL (UI opens it)
- `GET /api/gmail/callback` → exchanges code, stores token, redirects to `/`
- `GET /api/gmail/status` → `{connected, email, last_sync_at, last_error}`
- `POST /api/gmail/sync` → run sync now, return counts `{threads_new, messages_new, linked}`

DB changes (`models.py`):

- `Message.external_id: Optional[str]` — Gmail message id, unique index, for
  dedup. **Schema note:** no production data yet — add the column now and let
  `init_db` recreate dev DBs; introduce Alebiate-style migrations before real
  data matters.
- New `SyncState` table: `source` (pk-ish), `cursor`, `updated_at`.
- `Thread`: add `gmail_history_id` not needed — `provider_thread_id` already
  stores the Gmail thread id.

Scheduler: `backend/app/scheduler.py` — APScheduler interval job (default
15 min, `GMAIL_SYNC_INTERVAL_MINUTES` env) calling `sync.py`; disabled when
`GMAIL_SYNC_ENABLED=false` or not connected. Start in lifespan.

## Frontend changes

- Inbox header: Gmail status pill (connected email / "Connect Gmail" button →
  opens auth URL) + "Sync now" button with pending/success/error states.
- Thread rows: "Link to application" affordance when `application_id` is null
  (dropdown of active applications → `PATCH /api/threads/{id}`).
- Settings can wait — status lives in Inbox for now.

## Testing

- `rules.py`: table-driven tests over sender/subject fixtures representing
  pattern *classes* (board ATS domains, recruiter gmail, unrelated mail) —
  not brand-specific strings beyond documented domains.
- `linking.py`: company-name normalization cases ("Acme Inc" vs "acme.io",
  ambiguous two-match → None).
- `sync.py`: mocked httpx responses — bootstrap path, history path, dedup on
  re-run, cursor expiry fallback.
- Manual: real mailbox smoke via UI sync button.

## Risks / honest notes

- **Bootstrap volume:** first sync should use a bounded query
  (`newer_than:90d` + job-related OR clauses) — not `messages.list` unfiltered.
- **History cursor expiry** (Gmail returns 404 on stale historyId) → fallback
  to bootstrap query, log it.
- **Auto-link precision over recall:** wrong links are worse than unlinked;
  threshold biased conservative, UI makes linking one click.
- **Token file** in `data/` is plaintext — acceptable on a self-hosted
  single-user box behind Tailscale; note in README.
