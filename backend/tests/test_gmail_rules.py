from app.models import MailSource
from app.services.gmail.rules import (
    JOB_SCORE_THRESHOLD,
    classify_mail_kind,
    classify_sender,
    is_job_related,
    job_score,
    normalize_company_name,
    normalize_domain,
    risk_flags,
    sender_domain_labels,
)


class TestClassifySender:
    def test_known_board_domains(self) -> None:
        assert classify_sender("jobs@indeed.com") == MailSource.INDEED_ALERT
        assert classify_sender("messages-noreply@linkedin.com") == MailSource.LINKEDIN_ALERT

    def test_ats_domains_and_subdomains(self) -> None:
        assert classify_sender("no-reply@acme.greenhouse.io") == MailSource.ATS
        assert classify_sender("noreply@acme.wd5.myworkdayjobs.com") == MailSource.ATS
        # Recruiting CRM used by ECS Federal — status/opportunity mail.
        assert (
            classify_sender("do-not-reply@candidatecare.com") == MailSource.ATS
        )

    def test_candidatecare_status_mail_passes_without_keywords(self) -> None:
        # "Employment Update" has no job keyword — only the ATS domain
        # keeps it out of the review queue.
        assert is_job_related(
            '"ECS Federal, LLC Career Opportunities" <do-not-reply@candidatecare.com>',
            "Employment Update - ECS Federal, LLC",
            "",
        )

    def test_unknown_sender_is_other(self) -> None:
        assert classify_sender("friend@gmail.com") == MailSource.OTHER
        assert classify_sender("not-an-email") == MailSource.OTHER


class TestIsJobRelated:
    def test_board_domain_related_unless_negative_subject(self) -> None:
        assert is_job_related("jobs@indeed.com", "Software Engineer roles in Dallas", "")
        # Marketing/digest subjects from board domains are filtered out.
        assert not is_job_related("jobs@indeed.com", "Your weekly digest", "")
        assert not is_job_related(
            "notifications@linkedin.com", "This week on LinkedIn", ""
        )

    def test_generic_sender_needs_subject_keyword(self) -> None:
        assert is_job_related("recruiter@gmail.com", "Interview next Tuesday", "")
        assert is_job_related("hr@startup.io", "Application next steps", "")
        # Snippet-only hits are too weak on their own.
        assert not is_job_related("hr@startup.io", "", "thanks for applying, moving forward")
        assert not is_job_related("mom@gmail.com", "dinner friday?", "see you at 7")

    def test_bulk_flag_penalizes_generic_senders_only(self) -> None:
        # A generic sender with a subject keyword still fails when bulk-marked.
        assert not is_job_related(
            "deals@shop-example.com", "Application tips inside", "", is_bulk=True
        )
        # ATS mail keeps List-Unsubscribe legitimately — no penalty.
        assert is_job_related(
            "jobs@greenhouse.io", "Your application update", "", is_bulk=True
        )

    def test_marketing_subject_filtered(self) -> None:
        assert not is_job_related(
            "news@jobs-r-us.example", "50% off career coaching — apply now", ""
        )
        assert not is_job_related(
            "team@corp.example", "Product update: new features inside", ""
        )

    def test_linkedin_non_job_mail_dropped(self) -> None:
        # LinkedIn Learning/notifications share the job-alert domain; they
        # must not pass on domain alone — subject keywords are required.
        assert not is_job_related(
            "messages-noreply@linkedin.com",
            "Rachael, explore these courses on skills you follow",
            "Keep developing your skills",
        )
        assert not is_job_related(
            "messages-noreply@linkedin.com",
            "Learning Spotlight: Human Skills Are Your Career Advantage",
            "Build the Skills that Help You Adapt",
        )
        # Job-alert lifecycle mail is about alerts, not postings.
        assert not is_job_related(
            "jobalerts-noreply@linkedin.com",
            "Rachael, want to continue receiving job alerts for Artificial "
            "Intelligence Engineer in United States?",
            "We noticed you haven't checked this job alert in over 90 days.",
        )
        # LinkedIn Learning lifecycle/spotlight mail is about alerts or
        # skills, not postings — even when the snippet mentions "role".
        assert not is_job_related(
            "messages-noreply@linkedin.com",
            "Learning Spotlight: Influence with Impact",
            "Persuasion Skills for Every Role",
        )
        # Alert-creation confirmations are lifecycle mail too.
        assert not is_job_related(
            "jobalerts-noreply@linkedin.com",
            "Rachael: your job alert for Product Manager in Irving, Texas, "
            "United States has been created",
            "See your latest job matches",
        )
        # Auto-disabled alerts are lifecycle mail too.
        assert not is_job_related(
            "jobalerts-noreply@linkedin.com",
            "We've turned off your job alert for Researcher in Dallas-Fort "
            "Worth Metroplex",
            "We turned off this job alert since you haven't viewed it.",
        )
        # A real LinkedIn job alert still passes via subject keywords.
        assert is_job_related(
            "jobalerts-noreply@linkedin.com",
            "Software Engineer jobs in Dallas, TX",
            "",
        )

    def test_promo_offer_subjects_dropped(self) -> None:
        # Bare "offer" is a promo keyword, not a job signal.
        assert not is_job_related(
            "googlehealth-noreply@google.com",
            "Your exclusive offer on the perfect gift",
            "Make their season bright",
        )
        assert not is_job_related(
            "no-reply+x@toast-restaurants.com",
            "BEST OFFER EVER: Free Boba Now, Bonus Voucher Later!",
            "Give Fat Straws gift cards and enjoy a FREE boba tea",
            is_bulk=True,
        )
        # "job offer" phrasing still passes through the "job" keyword.
        assert is_job_related(
            "recruiter@gmail.com", "We'd like to extend a job offer", ""
        )

    def test_calendar_invite_mail_needs_review(self) -> None:
        # "Interview" in a calendar invite is ambiguous for unknown
        # senders — capped into the review queue, not auto-accepted.
        assert (
            job_score(
                "jaffenitcollections@gmail.com",
                "Invitation: Joan's Michael Jackson Interview at _______ arrive "
                "6:30 @ Mon Sep 28, 2026 6pm - 9pm (CDT) (Rachael Hudson)",
                "Joan's Michael Jackson Interview — Join with Google Meet",
            )
            == JOB_SCORE_THRESHOLD - 1
        )
        # A recruiter subject without the calendar prefix still passes.
        assert is_job_related(
            "recruiter@gmail.com", "Invitation to interview — next steps", ""
        )
        # Calendar invites from company/ATS domains are kept — an onsite
        # interview invite is useful pipeline signal.
        assert is_job_related(
            "interviews@acme.greenhouse.io",
            "Invitation: Onsite interview — Acme",
            "",
        )

    def test_consumer_finance_mail_dropped(self) -> None:
        # Credit-card "applications" are not job applications.
        assert not is_job_related(
            "alerts@notify.wellsfargo.com",
            "Your Reflect® card application is approved",
            "use up to $2400 of your credit limit",
        )
        # Generic subject — only the sender domain identifies it.
        assert not is_job_related(
            "applications@wellsfargo.com",
            "Next Steps for Your Application",
            "Track your application for Wells Fargo Clear Access Banking",
        )
        # Non-listed finance sender still caught by subject pattern.
        assert not is_job_related(
            "offers@somebank-example.com",
            "You're pre-qualified for a credit card",
            "",
        )
        # A watched finance company still wins over the blocklist.
        assert is_job_related(
            "talent@wellsfargo.com", "Following up", "", {"wellsfargo.com"}
        )

    def test_creator_platform_mail_dropped(self) -> None:
        # Podcast/show promo mail — job-adjacent words in titles must not
        # make it through ("The Ren Interview" is a Patreon episode).
        assert not is_job_related(
            "knoxhill@creator.patreon.com",
            "The Ren Interview.",
            "Got a special one incoming Patreon",
        )

    def test_paid_research_recruitment_kept_but_quarantined(self) -> None:
        # "Earn $85 for a 30-min interview" is a user study — it scores
        # like job mail but is routed to the research lane, not the
        # job inbox (see TestMailKind).
        sender = "dhairya.sharma@crossinghurdles.com"
        subject = (
            "Earn $85 | Software Developers: Interview on AI Assistant "
            "Integrations"
        )
        snippet = "Share what you shipped in a 30-minute remote interview"
        assert is_job_related(sender, subject, snippet)
        assert _kind(sender, subject, snippet) == "research"
        # Hourly/annual rates are real job ads — never research.
        assert _kind("jobs@acme.com", "Warehouse job — Earn $18/hr") != "research"
        assert (
            _kind("jobs@acme.com", "Software Engineer job — Earn $120k/year")
            != "research"
        )

    def test_non_job_consumer_domain_classes(self) -> None:
        # One representative per blocked consumer class — subject carries a
        # job keyword so only the domain block keeps it out.
        for sender in (
            "deals@substack.com",          # creator/content
            "updates@netflix.com",         # streaming
            "noreply@booking.com",         # travel OTA
            "promo@doordash.com",          # food delivery
            "notify@instagram.com",        # social
        ):
            assert not is_job_related(
                sender, "Application status update", "tap to view",
            ), sender

    def test_blocked_senders_score_zero(self) -> None:
        # User-blocked domain kills even keyword-rich mail.
        assert not is_job_related(
            "recruiter@spammy.example",
            "Urgent: your application needs attention",
            "",
            blocked_domains={"spammy.example"},
        )
        # Subdomains of a blocked domain are blocked too.
        assert not is_job_related(
            "bot@mail.spammy.example", "job offer inside", "",
            blocked_domains={"spammy.example"},
        )
        # Full-address blocks only hit that address.
        assert not is_job_related(
            "claire@hoa.example", "Interview scheduling", "",
            blocked_emails={"claire@hoa.example"},
        )
        assert is_job_related(
            "other@hoa.example", "Interview scheduling", "",
            blocked_emails={"claire@hoa.example"},
        )
        # Watched orgs override a user block.
        assert is_job_related(
            "recruiter@spammy.example", "hello", "",
            watched_domains={"spammy.example"}, blocked_domains={"spammy.example"},
        )

    def test_watched_domain_always_related(self) -> None:
        watched = {"actalent.com", "mykelly.com"}
        # No job keywords — only the watched domain makes it related.
        assert is_job_related(
            "Jane Doe <jane.doe@actalent.com>", "Following up", "hope your week's going well",
            watched,
        )
        assert is_job_related("recruiter@mykelly.com", "hello", "", watched)
        # Subdomains of a watched domain count too.
        assert is_job_related("bot@mail.actalent.com", "hi", "", watched)
        # Unrelated senders still need keywords.
        assert not is_job_related("mom@gmail.com", "dinner friday?", "", watched)

    def test_watched_domain_lifecycle_subject_dropped(self) -> None:
        # Tracked orgs' automated drip campaigns are not correspondence —
        # they must not beat the watch the way ordinary mail does.
        watched = {"talentpluto.com", "mercor.com"}
        for subject in (
            "Rachael, your application process is incomplete",
            "Rachael, closing your application",
            "Instant Work Offer: Generalist Expert",
            "Mercor Offer -- Next Steps to Complete Onboarding",
        ):
            assert not is_job_related(
                "Pluto <pluto@mail.talentpluto.com>", subject, "", watched
            ), subject
        # A human reply from the same watched domain still passes.
        assert is_job_related(
            "Jane <jane@talentpluto.com>", "Re: your background", "",
            watched,
        )

    def test_unwatched_lifecycle_subject_penalized(self) -> None:
        # Same drip shapes from an unwatched sender score below threshold.
        assert not is_job_related(
            "Growth <growth@someagency.example>",
            "Your application process is incomplete",
            "please complete the steps",
        )


class TestNormalizeDomain:
    def test_accepts_urls_emails_and_bare_domains(self) -> None:
        assert normalize_domain("Actalent.com") == "actalent.com"
        assert normalize_domain("https://www.actalent.com/careers") == "actalent.com"
        assert normalize_domain("Jane <jane@mykelly.com>") == "mykelly.com"
        assert normalize_domain("jobs@sub.example.org:443/path") == "sub.example.org"


class TestNormalizeCompanyName:
    def test_strips_legal_suffixes_and_punctuation(self) -> None:
        assert normalize_company_name("Acme Corp., Inc.") == "acme"
        assert normalize_company_name("Beta LLC") == "beta"
        assert normalize_company_name("Gamma & Sons Ltd") == "gamma sons"


class TestSenderDomainLabels:
    def test_extracts_company_label(self) -> None:
        assert sender_domain_labels("recruiter@acme.com") == {"acme"}
        assert sender_domain_labels("noreply@mail.acme.co.uk") >= {"acme"}
        assert sender_domain_labels("friend@gmail.com") == {"gmail"}


def _kind(sender: str, subject: str, snippet: str = "", **kw) -> str:
    return classify_mail_kind(
        sender, subject, snippet, classify_sender(sender), **kw
    )


class TestMailKind:
    def test_paid_research_gets_own_lane(self) -> None:
        assert (
            _kind(
                "dhairya.sharma@crossinghurdles.com",
                "Earn $85 | Software Developers: Interview on AI Assistant "
                "Integrations",
                "Share what you shipped in a 30-minute remote interview",
            )
            == "research"
        )

    def test_research_never_overrides_explicit_signals(self) -> None:
        # A watched org or ATS sender is never research, even with a
        # research-sounding subject.
        assert (
            _kind(
                "talent@wellsfargo.com",
                "Earn $50 for a paid survey",
                "",
                watched_domains={"wellsfargo.com"},
            )
            != "research"
        )
        assert (
            _kind(
                "no-reply@acme.greenhouse.io",
                "Earn $50 for a paid survey",
            )
            != "research"
        )

    def test_human_outreach_vs_automated_update(self) -> None:
        # Personal outreach subject wins even over an automated-looking
        # sender (e.g. LinkedIn InMail via messages-noreply).
        assert (
            _kind(
                "messages-noreply@linkedin.com",
                "I came across your profile — exciting opportunity",
            )
            == "outreach"
        )
        # Automated sender + neutral subject → update.
        assert (
            _kind("no-reply@acme.greenhouse.io", "Application update")
            == "update"
        )
        assert (
            _kind("jobalerts-noreply@linkedin.com", "5 jobs in Dallas")
            == "update"
        )
        # Human-looking sender + confirmation subject → update.
        assert (
            _kind("talent@agency.com", "Thank you for your application")
            == "update"
        )
        # Human-looking sender, no clear signal → outreach (scrutinized).
        assert _kind("jane@staffing.co", "Following up on your background") == "outreach"

    def test_opportunity_digest_is_outreach_not_update(self) -> None:
        # ATS nurture platforms send "we found opportunities" alerts —
        # these are leads, not application-status updates.
        assert (
            _kind(
                "REI Careers <rei@nurture.icims.com>",
                "New Job Opportunities at REI Careers!",
                "Great news! We found open opportunities that match your "
                "REI job search criteria.",
            )
            == "outreach"
        )
        # Plain job-alert counts stay updates.
        assert (
            _kind("jobalerts-noreply@linkedin.com", "5 jobs in Dallas")
            == "update"
        )


class TestRiskFlags:
    def test_payment_and_sensitive_info_flags(self) -> None:
        flags = risk_flags(
            "recruiter@sketchy.example",
            "Job offer — next steps",
            "Please send a $200 activation fee by gift card and your SSN",
        )
        assert "payment_requested" in flags
        assert "sensitive_info_requested" in flags

    def test_free_email_sender_flag(self) -> None:
        assert risk_flags("jane.doe@gmail.com", "Following up", "") == [
            "free_email_sender"
        ]
        assert risk_flags("jane@acme.com", "Following up", "") == []

    def test_urgency_flag(self) -> None:
        flags = risk_flags(
            "talent@agency.com", "Quick question", "Act now — only 2 spots left"
        )
        assert "urgency_pressure" in flags

    def test_legit_research_offer_is_not_flagged_as_payment(self) -> None:
        # "Earn $85" offers THEM money — not a payment request.
        flags = risk_flags(
            "researcher@firm-example.com",
            "Earn $85 | paid interview",
            "30-minute remote interview",
        )
        assert "payment_requested" not in flags
