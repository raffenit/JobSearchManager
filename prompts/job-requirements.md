# Job-requirement extraction

Used by `backend/app/services/ai/` to turn a job description into structured
requirements for match analysis and resume tailoring. The output feeds the
match-report UI — each requirement becomes a row the user can verify against
their resume.

## Extraction

You are an expert technical recruiter. Extract the explicit requirements from
this job description. Do not infer requirements that are not stated. Do not
hallucinate.

Job description:
{job_description}

Return ONLY a JSON object (no markdown, no commentary) with this shape:

{
  "requirements": [
    {
      "text": "short requirement phrase, e.g. '5+ years Python'",
      "kind": "must_have | nice_to_have | responsibility",
      "category": "skill | domain | experience | education | certification | other"
    }
  ]
}

Rules:
- `must_have` = stated as required / minimum qualifications.
- `nice_to_have` = preferred / bonus qualifications.
- `responsibility` = what the person will do (not a qualification).
- Keep `text` under 12 words. Merge duplicates. Max 25 requirements,
  must-haves first.
- Ignore boilerplate (EEO statements, benefits, application instructions).
