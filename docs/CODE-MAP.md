# Code map — feature → files

| Concern | Path | Symbols |
| --- | --- | --- |
| Orchestration | `src/JobAppManager.py` | `read_config`, main scrape/filter/match pipeline |
| Job board clients | `src/job_scrapers/JobBoardClients.py` | `get_job_board_client` |
| Reddit scraper | `src/job_scrapers/reddit_scraper.py` | board-specific fetch |
| Filters (age, scams, sentiment) | `src/job_search_filters/FilterJobs.py` | `apply_filters` |
| Resume scoring | `src/resume_matching/CompareJobResume.py` | `compare_job_resume` |
| Cover letters | `src/resume_matching/CoverLetterBuilder.py` | `CoverLetterBuilder` |
| Company sentiment | `src/company_sentiment/CompanySentiment.py` | sentiment helpers |
| Config | `res/config.example.json` | template; runtime `res/config.json` |

## Data flow

```text
JobAppManager → get_job_board_client → scrape → apply_filters → compare_job_resume → CoverLetterBuilder
```

## Maintenance

New job board: implement client in `job_scrapers/`, register in `JobBoardClients.py`, update this table.
