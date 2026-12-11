# Resume ↔ requirement matching

Second stage of match analysis: given extracted job requirements and a
resume, verdict each requirement and identify which resume content is
actually relevant to this job. Output feeds the match-report UI — the
user reviews every verdict, so evidence matters more than prose.

## Inputs

Resume text:
{resume_text}

Job requirements (JSON array of {text, kind, category}):
{requirements_json}

## Task

For EVERY requirement (by index), decide:

- `matched` — the resume clearly demonstrates it. Quote the shortest
  supporting resume phrase in `evidence` (verbatim or near-verbatim).
- `partial` — related experience exists but is weaker/adjacent. Say why
  in `evidence`.
- `missing` — nothing in the resume addresses it. `evidence` = "".

Then segment the resume into discrete items (bullets, roles, skills,
certifications — skip contact info and section headers) and mark each:

- `used` — this item is relevant evidence for at least one requirement.
- `partial` — tangentially relevant.
- `unused` — nothing in the job description calls for it.

Do not hallucinate resume content. If the resume is thin, say so in
`summary` honestly.

Return ONLY a JSON object (no markdown):

{
  "matches": [
    {"index": 0, "verdict": "matched|partial|missing", "evidence": "..."}
  ],
  "resume_items": [
    {"text": "short label for the item, <=15 words", "verdict": "used|partial|unused"}
  ],
  "summary": "2-3 sentence honest assessment of fit"
}
