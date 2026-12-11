"""Listing scoring + save/dismiss endpoint tests."""

from sqlmodel import Session, select

from app.models import Application, JobListing, ListingStatus, UserProfile
from app.services.jobsources.scoring import match_score, significant_terms


class TestScoring:
    def test_coverage_score(self) -> None:
        resume = "Senior Python engineer with FDA quality systems and medical device experience."
        job = "We need a Python engineer. FDA quality systems and medical device knowledge required."
        score = match_score(job, resume)
        assert score is not None and score > 0

    def test_no_overlap_scores_low(self) -> None:
        resume = "nurse with patient care experience"
        job = "Kubernetes platform engineer golang terraform aws"
        score = match_score(job, resume)
        assert score is not None and score < 10

    def test_missing_inputs_return_none(self) -> None:
        assert match_score(None, "resume") is None
        assert match_score("job", None) is None
        assert match_score("", "") is None

    def test_stopwords_excluded(self) -> None:
        terms = significant_terms("The team will work on this role")
        assert "the" not in terms and "team" not in terms and "role" not in terms


class TestListingActions:
    def _listing(self, session: Session) -> JobListing:
        listing = JobListing(
            source="greenhouse",
            external_id="e1",
            title="SWE",
            company="Acme",
            url="https://x/jobs/1",
            status=ListingStatus.NEW,
        )
        session.add(listing)
        session.commit()
        session.refresh(listing)
        return listing

    def test_save_creates_application_and_links(self, client, session: Session) -> None:
        listing = self._listing(session)
        resp = client.post(f"/api/listings/{listing.id}/save")
        assert resp.status_code == 201
        app = resp.json()
        assert app["company"] == "Acme"
        assert app["role"] == "SWE"
        assert app["kind"] == "job"
        assert app["stage"] == "saved"

        session.expire_all()
        row = session.get(JobListing, listing.id)
        assert row.status == ListingStatus.SAVED
        assert row.application_id == app["id"]

    def test_save_is_idempotent(self, client, session: Session) -> None:
        listing = self._listing(session)
        first = client.post(f"/api/listings/{listing.id}/save").json()
        second = client.post(f"/api/listings/{listing.id}/save").json()
        assert first["id"] == second["id"]
        apps = session.exec(select(Application)).all()
        assert len(apps) == 1

    def test_dismiss(self, client, session: Session) -> None:
        listing = self._listing(session)
        resp = client.post(f"/api/listings/{listing.id}/dismiss")
        assert resp.status_code == 200
        assert resp.json()["status"] == "dismissed"

    def test_score_endpoint(self, client, session: Session) -> None:
        session.add(
            UserProfile(email="a@b.c", resume_text="python kubernetes terraform")
        )
        listing = self._listing(session)
        listing.description = "We need python and kubernetes experience."
        session.add(listing)
        session.commit()

        resp = client.post("/api/listings/score")
        assert resp.status_code == 200
        assert resp.json()["scored"] >= 1

        session.expire_all()
        assert session.get(JobListing, listing.id).match_score is not None

    def test_score_is_stale_only_unless_forced(self, client, session: Session) -> None:
        from app.services.jobsources.scoring import SCORE_VERSION

        session.add(
            UserProfile(email="a@b.c", resume_text="python kubernetes terraform")
        )
        listing = self._listing(session)
        listing.description = "We need python and kubernetes experience."
        session.add(listing)
        session.commit()

        first = client.post("/api/listings/score").json()
        assert first["stale"] == 1

        second = client.post("/api/listings/score").json()
        assert second["stale"] == 0 and second["scored"] == 0

        forced = client.post("/api/listings/score?force=true").json()
        assert forced["stale"] == 1

        session.expire_all()
        row = session.get(JobListing, listing.id)
        assert row.score_version == SCORE_VERSION
