# Job Search Manager — plan & architecture

Self-hosted job-search tracker: web UI for managing applications across Gmail,
LinkedIn, Indeed, and other sources. Rebuilt from scratch; the old Python CLI is
preserved under `archive/legacy-cli/` for reference only.

## Decisions (locked)

| Question | Decision |
| --- | --- |
| Hosting | Self-hosted on Frankenstein (`media-network`) or standalone via bundled Caddy — same `CADDY_STYLE` pattern as Nutrition-Tracker |
| Messaging | **Email-centric**: unified inbox from Gmail API + board alert emails. No LinkedIn DM scraping |
| Old code | Fresh start; old CLI archived, not ported |
| Database | SQLite (single user), bind-mounted `./data` |
| Stack | FastAPI + SQLModel backend, React 19 + Vite + Tailwind 4 frontend, one container serves both |

## Layout

```
backend/app/
  main.py            FastAPI app, lifespan init_db, /api routers, SPA static mount
  db.py              engine/session (DATABASE_URL), init_db
  models.py          Application, JobListing, Thread, Message + enums + API schemas
  api/applications.py  CRUD + stage transitions + search
  api/threads.py       unified inbox feed + messages
frontend/src/
  api.ts, types.ts, hooks/useApplications.ts
  views/  Dashboard, Pipeline (kanban), Inbox, Jobs
prompts/             LLM prompt library (from ChatGPT prompt PDF) — future AI service
caddy/Caddyfile      bundled-Caddy route :3020 → jobsearch-manager:3020
docker-compose.yml            app only (external media-network)
docker-compose.standalone.yml bundled Caddy + local media-network
deploy.sh            CADDY_STYLE dispatcher (STANDALONE default / EXTERNAL)
archive/legacy-cli/  old Python CLI, kept for reference
```

## Data model

- `applications` — spine: company, role, source, stage
  (`saved→applied→screen→interview→offer/rejected/withdrawn`), url, notes.
- `job_listings` — scraped postings, deduped by `url`, `match_score`, status,
  optional `application_id` link.
- `threads` / `messages` — unified mail feed; `source` ∈ gmail / indeed-alert /
  linkedin-alert / other; `application_id` nullable (heuristic auto-link,
  manual link fallback).
- `ai_artifacts` (planned) — generated outputs (cover letters, briefs, gap
  analyses, interview kits) with `application_id`, `kind`, prompt-template
  version, and content.
- `resume_blocks` (planned) — master resume decomposed into atomic,
  reusable units (headline, summary, per-role bullets, skills) so a tailored
  resume is assembled per application rather than regenerated from scratch.

## Build order

1. **Scaffold (this change)** — API + SPA shell, pipeline CRUD/kanban, inbox
   read views, deploy plumbing. *Done.*
2. **Gmail OAuth + sync** — detailed plan in
   [docs/plan-gmail-sync.md](docs/plan-gmail-sync.md): OAuth flow, history-poll,
   job-mail rules, auto-link threads→applications, compose/reply endpoints.
3. **Job listings + matcher** — `services/board_scrapers.py` (Playwright,
   Indeed first then LinkedIn — LinkedIn is the fragile one, isolate failures),
   `services/matcher.py` resume/profile scoring. "Track" action creates an
   `application` at `saved`.
   - *No-LLM option first:* keyword-gap analysis (resume.md step 4) — extract
     hard-skill terms from JD text, count occurrences in JD vs. resume/profile,
     tabular diff → powers `match_score` and a "why this score" view. Pure
     algorithm, testable, no API key.
4. **AI features** — `services/ai/` loads `prompts/*.md` templates. Needs an
   LLM provider decision (API key vs local model). Options below, roughly in
   suggested build order.
5. **Follow-up reminders + digest** — scheduled nudges for stale applications,
   daily/weekly summary.

## AI feature options

Sourced from `prompts/` (extracted from the ChatGPT prompt PDF). Each is a
per-application action in the UI that calls `services/ai/` with the relevant
template + context (resume/profile, job description, company). Multi-turn
chat-style prompts (interview coach, DISC interviewer) get restructured into
one-shot structured generation and stored as artifacts.

| Option | Prompt source | Output artifact | Notes |
| --- | --- | --- | --- |
| **Cover letter** | `cover-letter.md` | Draft letter per application | Strongest fit — well-specified, ≤275 words, needs resume + JD. First AI feature to build. |
| **Resume gap analysis** | `resume.md` steps 1–3, 5 | Gap list + tailored bullets + summary | Pairs with keyword-gap scorer; LLM adds semantic matching beyond frequency counts. |
| **Company brief** | `company-research.md` | Brief + SWOT per company | Needs search-capable model or web-search tool for citations. Cache per company. |
| **Interview kit** | `interview.md` | Question list, answer drafts, STAR stories | Restructure multi-turn coach prompts into one-shot generation; store as prep doc on application. |
| **LinkedIn skills gap** | `linkedin.md` skills-alignment | Skills to add, ranked by JD frequency | Aggregates across `job_listings` — not per-application; powers profile/profile-strength view. |
| **Open-to-work post / About section** | `linkedin.md` | Marketing copy | One-shot, low frequency — nice-to-have, not core tracking. |
| **Networking call prep** | `networking.md` | Contact brief + affinity points | Needs contact LinkedIn data input — manual paste for now. |
| **Salary lookup** | `salary.md` | Salary table | Skip LLM — call BLS APIs directly later. |

**Deferred / rejected:** DISC voice interviewer, Zoom chat extraction, "teach
ChatGPT your writing style" — ChatGPT-app-specific or trivial, not worth
porting.

## Resume tailoring (planned)

Motivation: LinkedIn's own "resume suggestions" show the pattern — per-job,
emphasize different bullets/skills/headline framing (e.g. "Senior software +
AI + healthtech" for an ML role vs. "medical device regulatory/compliance"
for a TPM role). We do this deliberately instead of trusting LinkedIn's black
box.

Design:

1. **Master resume → `resume_blocks`**: parse the master resume once into
   atomic blocks (headline, summary, per-role achievement bullets, skill
   terms). User curates/reorders in a Resume view.
2. **Per-application tailoring**: for a given `application`/`job_listing`,
   score blocks against the JD (keyword-gap scorer first; LLM ranking later),
   select + order the top bullets, optionally rewrite phrasing via
   `prompts/` template → stored as `ai_artifacts` kind=`tailored_resume`.
3. **Export**: render the selection to PDF/DOCX (plain-text/markdown first,
   real template later) for download/attach.

Non-goals for v1: no ATS-format guessing, no cover-letter merging (separate
artifact), no auto-submit.

## Deploy

- **STANDALONE** (default): `./deploy.sh` merges `docker-compose.standalone.yml`,
  publishes `JOBSEARCH_PORT` (3020) via bundled Caddy.
- **EXTERNAL**: `CADDY_STYLE=EXTERNAL` in `.env`; requires
  `docker-files/infrastructure` running on `media-network` plus a `:3020`
  route in its Caddyfile:
  ```
  :3020 {
      reverse_proxy jobsearch-manager:3020
      encode gzip
  }
  ```

## Known gaps / honest notes

- SPA has no client-side router yet — single-page tab UI; add fallback routing
  when deep links are needed (StaticFiles `html=True` only serves `/`).
- Auto-linking mail→application is heuristic (~80% target); unlinked bucket +
  manual link UI planned.
- LinkedIn scraping will need session persistence + conservative rates.
- `res/config.json` (legacy, may contain keys) is tracked in git history —
  consider purging if it holds live secrets.
