# Prompt library

LLM prompt templates for job-search workflows, extracted from
`ChatGPT Prompt template update 09 15 2026.pdf`. These are the knowledge files a
future AI service (`backend/app/services/ai/`) will load when generating
company briefs, resume analyses, cover letters, interview prep, etc.

## Conventions

- `{placeholder}` marks user-supplied input; `[bracketed]` marks optional input.
- Each file lists the template name, purpose, and the prompt body.
- An LLM call should always supply: task, context (resume/profile, job
  description), format, and tone — the six prompt components from the source doc.

## Index

| File | Covers |
| --- | --- |
| `company-research.md` | Company brief, historic growth, SWOT, industry trends, PE firms |
| `resume.md` | Bullet rewrites, gap analysis, headline alignment, skill keyword counts, summary |
| `cover-letter.md` | Tailored cover letter (≤275 words) |
| `linkedin.md` | About section, open-to-work post, skills alignment |
| `interview.md` | Common questions, answer drafting, mock interviewer, coach, STAR stories |
| `networking.md` | Discovery call prep, meeting-chat extraction, personal branding |
| `salary.md` | BLS salary/role lookup |
| `onboarding.md` | First-90-days plan |
