"""Keyword-coverage match score for job listings vs the user's resume.

Deliberately deterministic and cheap — this ranks Discover listings at
ingest time. The LLM match analysis (services.ai.analysis) remains the
deep per-application dive; this score answers "is it worth a look?".

Score = percentage of the posting's significant terms that also appear
in the resume, 0-100. Significant = alphabetic tokens ≥4 chars minus a
stopword list. Coverage (not Jaccard) so long resumes don't dilute it.
"""

import re

_TOKEN_RE = re.compile(r"[a-z][a-z0-9+#.]{3,}")

_STOPWORDS = {
    "about", "above", "after", "again", "against", "all", "also", "am", "an",
    "and", "any", "are", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "both", "but", "by", "can", "cannot",
    "could", "did", "do", "does", "doing", "down", "during", "each", "few",
    "for", "from", "further", "had", "has", "have", "having", "he", "her",
    "here", "hers", "him", "himself", "his", "how", "i", "if", "in",
    "into", "is", "it", "its", "itself", "just", "like", "me", "more",
    "most", "my", "myself", "no", "nor", "not", "now", "of", "off", "on",
    "once", "only", "or", "other", "ought", "our", "ours", "ourselves",
    "out", "over", "own", "same", "she", "should", "so", "some", "such",
    "than", "that", "the", "their", "theirs", "them", "themselves", "then",
    "there", "these", "they", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "we", "were", "what", "when",
    "where", "which", "while", "who", "whom", "why", "will", "with",
    "would", "you", "your", "yours", "yourself", "yourselves",
    # job-posting boilerplate
    "work", "working", "team", "role", "job", "position", "candidate",
    "candidates", "experience", "experienced", "year", "years", "including",
    "include", "includes", "required", "requirements", "preferred",
    "qualifications", "responsibilities", "ability", "able", "strong",
    "excellent", "knowledge", "skills", "skill", "related", "field",
    "degree", "bachelor", "master", "equivalent", "combination",
    "education", "background", "must", "may", "will", "shall", "etc",
}


def significant_terms(text: str | None) -> set[str]:
    """Distinct lowercase terms worth matching on."""
    if not text:
        return set()
    return {
        t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS
    }


def match_score(job_text: str | None, resume_text: str | None) -> float | None:
    """0-100 keyword coverage of the job description by the resume.

    None when either side is missing — no resume means no meaningful
    score rather than a misleading 0.
    """
    job_terms = significant_terms(job_text)
    resume_terms = significant_terms(resume_text)
    if not job_terms or not resume_terms:
        return None
    covered = len(job_terms & resume_terms)
    return round(100 * covered / len(job_terms), 1)
