# Job Search Manager

Python CLI/orchestrator for scraping job boards, filtering listings, resume match scoring, and cover letter drafts. Config: `res/config.json` (see `res/config.example.json`).

## Finding code

1. [docs/CODE-MAP.md](./docs/CODE-MAP.md) — modules and entrypoints.
2. Ripgrep class/function names; no line-number maps ([navigation.md](../../.devin/rules/navigation.md)).

## Commands

- Run main workflow: `python src/JobAppManager.py` (from repo root; uses `res/config.json`).
- Use a venv; dependencies are local (see README).

## Conventions

- Board clients live under `src/job_scrapers/`; add new boards via `JobBoardClients.get_job_board_client`.
- Filters: `src/job_search_filters/FilterJobs.py` — `apply_filters`.
- Resume match: `src/resume_matching/CompareJobResume.py`, `CoverLetterBuilder.py`.
- Cache/output: `.jobboard_scraper_cache/`, `.jobboard_scraper_output/` (gitignored).

Do not commit `res/config.json` if it contains API keys.
