"""Job-mail classification heuristics.

Domain rules encode known ATS/board mail providers; subject/snippet keyword
rules catch recruiter mail on generic providers (e.g. a recruiter's Gmail).
Thresholds are named constants so tuning is one place, not scattered strings.
"""

import re
from typing import Container

from app.models import MailSource
from app.services.gmail.client import extract_email_address

# Sender-domain suffix → mail source. Suffix match covers subdomains like
# `noreply@acme.wd5.myworkdayjobs.com`.
_DOMAIN_SOURCES: dict[str, MailSource] = {
    "indeed.com": MailSource.INDEED_ALERT,
    "linkedin.com": MailSource.LINKEDIN_ALERT,
    "greenhouse.io": MailSource.ATS,
    "lever.co": MailSource.ATS,
    "myworkdayjobs.com": MailSource.ATS,
    "myworkday.com": MailSource.ATS,
    "workday.com": MailSource.ATS,
    "ashbyhq.com": MailSource.ATS,
    "smartrecruiters.com": MailSource.ATS,
    "icims.com": MailSource.ATS,
    "jobvite.com": MailSource.ATS,
    "bamboohr.com": MailSource.ATS,
    "workable.com": MailSource.ATS,
    "breezy.hr": MailSource.ATS,
    "recruitee.com": MailSource.ATS,
    "teamtailor.com": MailSource.ATS,
    "successfactors.com": MailSource.ATS,
    "gem.com": MailSource.ATS,
    "rippling.com": MailSource.ATS,
    "peopleadmin.com": MailSource.ATS,
    "pageuppeople.com": MailSource.ATS,
    "taleo.net": MailSource.ATS,
    "oraclecloud.com": MailSource.ATS,
    "ultipro.com": MailSource.ATS,
    "dayforce.com": MailSource.ATS,
    "interfolio.com": MailSource.ATS,
    "neogov.com": MailSource.ATS,
    "governmentjobs.com": MailSource.ATS,
    "paylocity.com": MailSource.ATS,
    "paycomonline.net": MailSource.ATS,
    "brassring.com": MailSource.ATS,
    "avature.net": MailSource.ATS,
    "phenompeople.com": MailSource.ATS,
    "eightfold.ai": MailSource.ATS,
    "applytojob.com": MailSource.ATS,
    "clearcompany.com": MailSource.ATS,
    "isolvedhire.com": MailSource.ATS,
    # CandidateCare — recruiting CRM used by ECS Federal (ecs.jobs.net);
    # sends application-status and opportunity mail on behalf of employers.
    "candidatecare.com": MailSource.ATS,
}

# NOTE: bare "offer" is deliberately absent — promo subjects ("exclusive
# offer", "best offer ever") outnumber job offers, and "job offer" is still
# caught by "job". "jobs" is included for board-alert subjects ("X jobs in
# Dallas").
_JOB_KEYWORD_RE = re.compile(
    r"\b(application|applying|applied|interview|position|role|job|jobs|opportunity|"
    r"candidate|recruiter|recruiting|hiring|resume|cv|vacancy|screening|"
    r"assessment|next steps|status update|your application)\b",
    re.IGNORECASE,
)

# Domain labels that never identify a company (mail host parts, TLD-ish parts).
_GENERIC_DOMAIN_LABELS = {
    "www", "mail", "email", "e", "noreply", "no", "reply", "jobs", "job",
    "careers", "career", "hr", "talent", "recruiting", "com", "net", "org",
    "io", "co", "us", "uk", "app", "go", "get", "try", "hello", "hi",
}

_COMPANY_SUFFIXES = {
    "inc", "llc", "corp", "corporation", "co", "ltd", "llp", "lp", "plc",
    "gmbh", "pty", "sa", "bv", "ag", "sas", "srl", "incorporated",
}


def _sender_domain(from_header: str) -> str:
    address = extract_email_address(from_header)
    if not address or "@" not in address:
        return ""
    return address.rsplit("@", 1)[1]


def classify_sender(from_header: str) -> MailSource:
    """Classify by sender domain only."""
    domain = _sender_domain(from_header)
    if not domain:
        return MailSource.OTHER
    for suffix, source in _DOMAIN_SOURCES.items():
        if domain == suffix or domain.endswith(f".{suffix}"):
            return source
    return MailSource.OTHER


# Sender local-parts that suggest a recruiting/hiring human or desk.
_RECRUITER_LOCAL_PARTS = (
    "recruit", "talent", "hiring", "hr", "career", "jobs", "job",
    "people", "staffing", "sourcing", "contact",
)

# Subject patterns that mark marketing/lifecycle/social noise. Kept tight —
# false positives here silently drop real job mail.
_NEGATIVE_SUBJECT_RE = re.compile(
    r"\b(newsletter|digest|webinar|whitepaper|case study|unsubscribe|survey|"
    r"view in browser|this week (?:in|on)|monthly recap|product update|release notes|"
    r"invoice|receipt|order (confirm|update|shipped)|shipping|delivery update|"
    r"% off|\bsale\b|clearance|promo code|"
    # Consumer-finance products — "application" here means a credit
    # application, not a job application.
    r"credit card|card application|loan application|"
    r"pre-?qualified|pre-?approved|preapproval|"
    # Job-alert lifecycle mail (LinkedIn "keep receiving alerts?",
    # expiry warnings) — about alerts, not actual postings.
    r"continue receiving job alerts|haven't checked (?:this|your) job alert|"
    r"turned off (?:your |this )?job alerts?|disabled job alerts?|"
    r"job alerts?[^.]{0,80}(?:created|set up|confirmed|activated)|"
    r"(?:created|set up|confirmed|activated)[^.]{0,40}job alerts?|"
    r"job alerts?[^.]{0,60}(?:expir|paus|stop|inactive|ending)\w*|"
    r"job alerts?[^.]{0,60}(?:expir|paus|stop|inactive|ending)\w*)\b|"
    # Application-funnel drip sequences (auto-apply agents, staffing
    # marketplaces): nag/reminder/close-out lifecycle mail, not real
    # correspondence. Deliberately narrow — a human recruiter's
    # "following up on your application" must not match.
    r"application process is incomplete|application is still waiting|"
    r"closing your application|finish your job application|"
    r"complete your application|instant work offer|"
    r"steps to complete onboarding|complete your onboarding\b",
    re.IGNORECASE,
)

# Paid research/survey recruitment — "earn $85 for a 30-min interview" is
# a user study, not a job. These threads are stored in their own lane
# (mail_kind="research") rather than scored up or dropped. Lookaheads keep
# real pay in job ads ("$18/hr", "$120k/year") from matching.
_RESEARCH_RE = re.compile(
    r"earn\s*\$(?![\d,.]*\s*(?:k|m|/|per)\b)(?!\d{1,3}(?:,\d{3})+|\d{4,})|"
    r"get paid (?:to|for)|paid (?:survey|interview|study|"
    r"research|focus ?group|usability)|user research (?:study|"
    r"participant)|\$\d[\d,]*[^.]{0,40}(?:interview|survey|study)",
    re.IGNORECASE,
)

# Local-part tokens that mark system-generated mail rather than a human
# hitting send. Token match (not substring) so "jobalerts-noreply" and
# "messages-noreply" count but "auto" inside "automotive" does not.
_AUTOMATED_LOCAL_TOKENS = {
    "noreply", "notification", "notifications", "alert", "alerts",
    "jobalerts", "newsletter", "marketing", "updates", "update",
    "mailer", "daemon", "bounce", "system", "bot", "automated",
}

# Subject patterns that read as automated notifications (confirmations,
# status changes, digests, scheduling) rather than personal outreach.
_UPDATE_SUBJECT_RE = re.compile(
    r"application (?:received|confirmation|update|status)|"
    r"thank(?:s| you) for (?:your )?(?:application|interest|applying)|"
    r"taking the time to apply|we(?:'ve| have) received|status update|"
    r"next steps|"
    r"job alerts?|new jobs? (?:for|in|matching)|matches? for you|digest|"
    r"your (?:application|candidacy|interview)|"
    r"(?:interview|call|screen|assessment|take[- ]home).{0,30}"
    r"(?:scheduled|confirmed|invitation|reminder)|"
    r"(?:scheduled|confirmed|invitation|reminder).{0,30}"
    r"(?:interview|call|screen|assessment)",
    re.IGNORECASE,
)

# Subject patterns that read as a human initiating contact — the
# high-value, high-skepticism lane.
_OUTREACH_SUBJECT_RE = re.compile(
    r"i (?:came across|found|saw|noticed) your|came across your|"
    r"your (?:profile|background|experience|resume|work) (?:caught|"
    r"impressed|intrigued|stood out)|exciting opportunit|"
    r"following up|reach(?:ing)? out|wanted to (?:connect|reach)|"
    r"would you be open|open to (?:a |an |some )?(?:new |contract |"
    r"remote |flexible )?(?:role|position|opportunity|gig)|"
    r"quick question|love your|pleased to (?:introduce|share|connect)|"
    r"introduce you to|contract (?:role|position|opportunity|work)|"
    r"freelance (?:role|opportunity|project|work)|"
    # Opportunity digests/alerts are top-of-funnel leads, not status
    # updates — "New Job Opportunities matching your criteria" belongs
    # in outreach even when an ATS nurture platform sends it.
    r"new (?:job |career |employment )?opportunities?|"
    r"opportunities? (?:that )?match(?:ing|es)?|"
    r"(?:jobs?|roles?|positions?) (?:that )?match(?:ing|es)? (?:your|the)|"
    r"(?:jobs?|roles?|positions?) matching (?:your|the) (?:search )?"
    r"(?:criteria|preferences|profile)|"
    r"job search criteria",
    re.IGNORECASE,
)

# Calendar/meeting mail prefix ("Invitation:", "Accepted:") — ambiguous
# for unclassified senders: could be a recruiter's interview invite or a
# personal event. job_score caps these at review-queue level rather than
# penalizing, since interview scheduling is useful signal when it IS
# job-related. ATS/company/watched senders are unaffected. Separate regex
# because these end in non-word chars and anchor to the subject start.
_NEGATIVE_SUBJECT_PREFIX_RE = re.compile(
    r"^(?:updated )?invitation:|^(?:accepted|declined|tentatively accepted|"
    r"canceled|cancelled):",
    re.IGNORECASE,
)

# Sender domains whose consumer promo/notification stream is not job mail —
# catches generic subjects ("Next Steps for Your Application") where only
# the sender identifies the mail. This is NOT a claim the org never
# recruits: a real application confirmation could arrive from these
# domains. Escape hatches: watched orgs always override, and most large
# employers' recruiting flows through ATS domains anyway. Kept to
# high-volume promo senders — when in doubt, leave it out.
_NON_JOB_SENDER_DOMAINS = {
    # Consumer finance / banking — "application" means a credit application.
    "wellsfargo.com", "chase.com", "citi.com", "americanexpress.com",
    "discover.com", "capitalone.com", "synchrony.com", "upgrade.com",
    "lendingclub.com", "affirm.com", "paypal.com", "venmo.com",
    "robinhood.com", "fidelity.com", "schwab.com", "usaa.com",
    "navyfederal.org", "pnc.com",
    # Creator / content platforms — episode and post promos whose titles
    # carry job-adjacent words ("The Ren Interview" is a podcast).
    "patreon.com", "substack.com", "medium.com", "beehiiv.com",
    "kit.com", "tumblr.com",
    # Streaming / media — viewership notifications and promos.
    "netflix.com", "spotify.com", "hulu.com", "disneyplus.com",
    "primevideo.com", "crunchyroll.com", "audible.com", "twitch.tv",
    "paramountplus.com",
    # Travel OTAs / lodging — booking and promo mail. Airlines and hotel
    # *brands* are excluded: their corporate domains can carry recruiting.
    "booking.com", "expedia.com", "airbnb.com", "kayak.com",
    "tripadvisor.com", "vrbo.com", "hotwire.com", "priceline.com",
    "agoda.com", "hotels.com",
    # Food delivery / restaurant platforms — order and promo mail.
    "doordash.com", "ubereats.com", "grubhub.com", "instacart.com",
    "toast-restaurants.com",
    # Social platforms (non-employer) — connection and content
    # notifications. LinkedIn is scored separately (job alerts share its
    # domain); Meta/X excluded because their corporate domains plausibly
    # carry recruiting mail.
    "instagram.com", "tiktok.com", "snapchat.com", "reddit.com",
    "pinterest.com", "nextdoor.com", "discord.com",
}

# Score threshold for is_job_related/job_score. ATS domains start at 4 so
# they pass unless a negative pattern hits; generic senders need a
# subject-level job keyword (3) plus at most one penalty. Scores in
# (0, JOB_SCORE_THRESHOLD) from unclassified senders go to human review.
JOB_SCORE_THRESHOLD = 3
_ATS_DOMAIN_SCORE = 4
# LinkedIn sends heavy non-job volume (Learning, messaging, connections)
# from the same domain as job alerts, so it needs keyword evidence on top
# of the domain bonus. Indeed is job-alert-only and keeps the full score.
_LINKEDIN_DOMAIN_SCORE = 2
_SUBJECT_KEYWORD_SCORE = 3
_SNIPPET_KEYWORD_SCORE = 1
_RECRUITER_LOCAL_SCORE = 1
_NEGATIVE_SUBJECT_PENALTY = 3
_BULK_PENALTY = 3


def _sender_local_part(from_header: str) -> str:
    address = extract_email_address(from_header)
    return address.split("@", 1)[0] if "@" in address else ""


def _domain_matches(domain: str, watched: Container[str]) -> bool:
    """True if `domain` equals or is a subdomain of a watched domain."""
    return any(domain == w or domain.endswith(f".{w}") for w in watched)


# Explicit application-confirmation subjects — never penalize these for
# bulk headers or benign words like "receipt" ("Application Receipt").
_CONFIRMATION_SUBJECT_RE = re.compile(
    r"application (?:received|confirmation|receipt|has been received|"
    r"was received|submitted)|"
    r"thank(?:s| you) for (?:your )?(?:application|applying)|"
    r"(?:received|receipt of) your application",
    re.IGNORECASE,
)


def _is_negative_subject(subject: str) -> bool:
    if _CONFIRMATION_SUBJECT_RE.search(subject):
        return False
    return bool(_NEGATIVE_SUBJECT_RE.search(subject))


def job_score(
    from_header: str,
    subject: str,
    snippet: str,
    watched_domains: Container[str] = (),
    is_bulk: bool = False,
    blocked_domains: Container[str] = (),
    blocked_emails: Container[str] = (),
) -> int:
    """Heuristic job-relatedness score — higher is more likely job mail.

    Watched-org domains short-circuit to a passing score. Known ATS/board
    domains get a strong base. Generic senders need subject-level keywords;
    snippet-only hits, bulk-mail headers, and marketing subject patterns all
    push the score down. User-blocked senders score 0 (watched orgs still
    win — explicit watch intent overrides a block).
    """
    domain = _sender_domain(from_header)
    watched = bool(domain) and _domain_matches(domain, watched_domains)
    if watched:
        # Watched orgs get a passing score — except lifecycle/marketing
        # subjects, which are drip campaigns, not correspondence. Drop them
        # outright rather than letting them land in the review queue.
        if _is_negative_subject(subject):
            return 0
        return JOB_SCORE_THRESHOLD + 2
    else:
        if domain and _domain_matches(domain, _NON_JOB_SENDER_DOMAINS):
            return 0
        if domain and _domain_matches(domain, blocked_domains):
            return 0
        address = extract_email_address(from_header).lower()
        if address and address in blocked_emails:
            return 0

        source = classify_sender(from_header)
        score = 0
        if source == MailSource.LINKEDIN_ALERT:
            score += _LINKEDIN_DOMAIN_SCORE
        elif source != MailSource.OTHER:
            score += _ATS_DOMAIN_SCORE
        if _JOB_KEYWORD_RE.search(subject):
            score += _SUBJECT_KEYWORD_SCORE
        elif (
            source != MailSource.LINKEDIN_ALERT
            and _JOB_KEYWORD_RE.search(snippet)
        ):
            # Snippet-only hits are too weak for LinkedIn's volume — Learning
            # and notification mail routinely mention "role"/"skills" in previews.
            score += _SNIPPET_KEYWORD_SCORE
        local = _sender_local_part(from_header).lower()
        # Token match, not substring: "jobalerts-noreply" must not count as a
        # recruiter local just because it contains "job". Allow short suffixes
        # so careers@/recruiting@/hiring-manager@ still match.
        local_tokens = [t for t in re.split(r"[^a-z0-9]+", local) if t]
        if any(
            token == part or (token.startswith(part) and len(token) - len(part) <= 3)
            for token in local_tokens
            for part in _RECRUITER_LOCAL_PARTS
        ):
            score += _RECRUITER_LOCAL_SCORE
        if _NEGATIVE_SUBJECT_PREFIX_RE.search(subject) and source == MailSource.OTHER:
            score = min(score, JOB_SCORE_THRESHOLD - 1)
        # Bulk penalty only applies to unclassified senders — ATS/board mail
        # and explicit application confirmations legitimately carry
        # List-Unsubscribe or bulk precedence and must not be dropped for it.
        if (
            is_bulk
            and source == MailSource.OTHER
            and not _CONFIRMATION_SUBJECT_RE.search(subject)
        ):
            score -= _BULK_PENALTY
    # Lifecycle/marketing subject patterns penalize unclassified and
    # ATS/board senders alike.
    if _is_negative_subject(subject):
        score -= _NEGATIVE_SUBJECT_PENALTY
    return score


def is_job_related(
    from_header: str,
    subject: str,
    snippet: str,
    watched_domains: Container[str] = (),
    is_bulk: bool = False,
    blocked_domains: Container[str] = (),
    blocked_emails: Container[str] = (),
) -> bool:
    """True if the thread is plausibly job-search related (score ≥ threshold)."""
    return job_score(
        from_header, subject, snippet, watched_domains, is_bulk,
        blocked_domains, blocked_emails,
    ) >= JOB_SCORE_THRESHOLD


# ---------------------------------------------------------------------------
# Mail lane + risk classification
# ---------------------------------------------------------------------------


def is_research_mail(
    from_header: str,
    subject: str,
    snippet: str,
    watched_domains: Container[str] = (),
    blocked_domains: Container[str] = (),
    blocked_emails: Container[str] = (),
) -> bool:
    """Paid research/survey recruitment from an unclassified sender.

    Stored in its own lane rather than scored as job mail. Watched orgs,
    user-blocked senders, and known non-job domains are excluded — an
    explicit watch or block always wins over the research heuristic.
    """
    domain = _sender_domain(from_header)
    if domain and (
        _domain_matches(domain, watched_domains)
        or _domain_matches(domain, _NON_JOB_SENDER_DOMAINS)
        or _domain_matches(domain, blocked_domains)
    ):
        return False
    address = extract_email_address(from_header).lower()
    if address and address in blocked_emails:
        return False
    if classify_sender(from_header) != MailSource.OTHER:
        return False
    return bool(
        _RESEARCH_RE.search(subject or "") or _RESEARCH_RE.search(snippet or "")
    )


def classify_mail_kind(
    from_header: str,
    subject: str,
    snippet: str,
    source: MailSource,
    watched_domains: Container[str] = (),
    blocked_domains: Container[str] = (),
    blocked_emails: Container[str] = (),
) -> str:
    """Which lane the thread belongs to: research | outreach | update.

    outreach = human-initiated contact (the valuable, scam-prone lane);
    update = automated notifications (ATS confirmations, status changes,
    alert digests); research = paid studies, quarantined from job mail.
    """
    if is_research_mail(
        from_header, subject, snippet, watched_domains, blocked_domains,
        blocked_emails,
    ):
        return "research"
    if _OUTREACH_SUBJECT_RE.search(subject or ""):
        return "outreach"
    local = _sender_local_part(from_header).lower()
    local_tokens = [t for t in re.split(r"[^a-z0-9]+", local) if t]
    automated_sender = any(t in _AUTOMATED_LOCAL_TOKENS for t in local_tokens)
    if source in (MailSource.ATS, MailSource.INDEED_ALERT) or automated_sender:
        return "update"
    # Confirmation phrasing often lives in the snippet when the subject is
    # just the job title ("Research Scientist, Levi Lab-968579").
    if _UPDATE_SUBJECT_RE.search(subject or "") or _UPDATE_SUBJECT_RE.search(
        snippet or ""
    ):
        return "update"
    return "outreach"


# Sketch signals for unsolicited contact — fake-job scams and research
# mills share these shapes. Flags are advisory chips, not filters.
_RISK_FLAG_PATTERNS: dict[str, re.Pattern[str]] = {
    # Asks YOU to send money — the classic advance-fee shape.
    "payment_requested": re.compile(
        r"gift ?cards?|wire transfer|upfront (?:fee|payment|cost)|"
        r"processing fee|purchase (?:a |an )?(?:gift )?card|"
        r"send (?:us |me )?(?:money|payment|\$)|\$\s*\d[\d,]*\s*"
        r"(?:fee|deposit|activation)|cash\s?app|zelle|western union|"
        r"moneygram|pay(?:ing)? (?:a |the )?(?:fee|deposit|activation)",
        re.IGNORECASE,
    ),
    # Asks for credentials/identity — never legitimate at first contact.
    "sensitive_info_requested": re.compile(
        r"social security|\bssn\b|routing number|account number|"
        r"bank (?:account|details|info)|credit card (?:number|details)|"
        r"card number|password|login credentials|date of birth|\bdob\b|"
        r"driver'?s license|passport",
        re.IGNORECASE,
    ),
    # Pressure tactics — scarcity/urgency to short-circuit judgment.
    "urgency_pressure": re.compile(
        r"act now|limited[- ]time|only \d+ (?:spots|slots|openings|"
        r"positions|seats)|expires? (?:today|soon|in \d)|last chance|"
        r"don'?t miss out|hurry\b|immediate action",
        re.IGNORECASE,
    ),
}

# Free webmail senders are inherently unverifiable — a personal address
# claiming to recruit is weaker evidence than a company domain.
_FREE_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com",
    "icloud.com", "me.com", "mac.com", "proton.me", "protonmail.com",
    "msn.com", "live.com", "comcast.net", "att.net", "sbcglobal.net",
    "verizon.net", "earthlink.net", "mail.com", "gmx.com",
}


def risk_flags(from_header: str, subject: str, snippet: str) -> list[str]:
    """Advisory sketch signals for a thread, from subject + snippet."""
    text = f"{subject or ''}\n{snippet or ''}"
    flags = [name for name, rx in _RISK_FLAG_PATTERNS.items() if rx.search(text)]
    if _sender_domain(from_header) in _FREE_EMAIL_DOMAINS:
        flags.append("free_email_sender")
    return flags


_DOMAIN_JUNK = re.compile(r"[^a-z0-9.-]+")


def normalize_domain(value: str) -> str:
    """'https://www.Actalent.com/x' | 'Jane <jane@actalent.com>' → 'actalent.com'."""
    v = value.strip().lower()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if "@" in v:
        v = v.rsplit("@", 1)[1]
    v = v.split(":", 1)[0]
    v = _DOMAIN_JUNK.sub("", v).strip(".")
    if v.startswith("www."):
        v = v[4:]
    return v


def sender_domain_labels(from_header: str) -> set[str]:
    """Plausible company-identifying labels from the sender domain.

    `jobs@acme.com` → {"acme"}; `noreply@mail.acme.co.uk` → {"acme", "co", "uk"}
    minus generic labels → {"acme"}.
    """
    domain = _sender_domain(from_header)
    if not domain:
        return set()
    return {
        label
        for label in re.split(r"[.-]", domain)
        if label and label not in _GENERIC_DOMAIN_LABELS and len(label) > 1
    }


def normalize_company_name(name: str) -> str:
    """'Acme Corp., Inc.' → 'acme'. Lowercase alnum tokens minus suffixes."""
    tokens = re.split(r"[^a-z0-9]+", name.lower())
    kept = [t for t in tokens if t and t not in _COMPANY_SUFFIXES]
    return " ".join(kept)
