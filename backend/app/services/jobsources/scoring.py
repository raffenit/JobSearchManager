"""Keyword-coverage match score for job listings vs the user's resume.

Deliberately deterministic and cheap — this ranks Discover listings at
ingest time. The LLM match analysis (services.ai.analysis) remains the
deep per-application dive; this score answers "is it worth a look?".

Raw coverage (fraction of a posting's significant terms found in the
resume) compresses into a narrow band because job descriptions are full
of boilerplate. To spread scores meaningfully we IDF-weight terms by
their document frequency across the listing corpus: terms that appear
in nearly every posting (benefits, EEO language, generic duties) count
for almost nothing, while distinctive skills/domains dominate.

Score = weighted coverage, 0-100. None when either side is missing.
"""

import math
import re
from collections import Counter

from app.services.jobsources.jobtext import core_text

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


# Bump when the scoring pipeline changes in a way that invalidates stored
# match_score values (core-text extraction, resume cleaning, similarity
# formula, score scaling). /score only recomputes listings whose
# score_version differs unless force=true.
# v2: resume side now goes through clean_resume_text (contact/header/
# date/org stripping) before embedding or keyword scoring.
# v3: order-independent section-aware core_text (applied to keyword scoring
# too) + less aggressive clean_resume_text preserving domain/skill lines.
SCORE_VERSION = 3


def corpus_df(descriptions: list[str | None]) -> dict[str, int]:
    """Document frequency of each significant term across core job text."""
    df: Counter[str] = Counter()
    for text in descriptions:
        df.update(significant_terms(core_text(text)))
    return dict(df)


def _weight(term: str, df: dict[str, int], n_docs: int) -> float:
    """Smoothed IDF: rare terms weigh more, corpus-common terms ~0."""
    freq = df.get(term, 0)
    return math.log((n_docs + 1) / (freq + 1)) + 1.0


def match_score(
    job_text: str | None,
    resume_text: str | None,
    df: dict[str, int] | None = None,
    n_docs: int = 0,
) -> float | None:
    """0-100 weighted keyword coverage of the job description by the resume.

    Without corpus stats (df=None) every term weighs equally — still
    useful, just compressed. Pass df/n_docs from corpus_df() for the
    spread-out IDF-weighted score.
    """
    job_terms = significant_terms(core_text(job_text))
    resume_terms = significant_terms(resume_text)
    if not job_terms or not resume_terms:
        return None
    if df:
        total = sum(_weight(t, df, n_docs) for t in job_terms)
        covered = sum(
            _weight(t, df, n_docs) for t in job_terms & resume_terms
        )
    else:
        total = len(job_terms)
        covered = len(job_terms & resume_terms)
    if total <= 0:
        return None
    return round(100 * covered / total, 1)
