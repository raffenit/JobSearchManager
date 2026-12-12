"""Tests for editing tracked orgs (Companies of interest)."""

import pytest
from fastapi import HTTPException
from sqlmodel import Session

from app.api.tracked_orgs import update_tracked_org
from app.models import TrackedOrg, TrackedOrgUpdate


class TestUpdateTrackedOrg:
    def test_updates_name_domain_and_clears_aliases(self, session: Session) -> None:
        org = TrackedOrg(
            name="ECS",
            domain="ecstech.com",
            domain_aliases="old.ecstech.com",
        )
        session.add(org)
        session.commit()

        updated = update_tracked_org(
            org.id,
            TrackedOrgUpdate(
                name="Everforth (ECS)",
                domain="https://Everforth.com/",
                domain_aliases="",
            ),
            session=session,
        )
        assert updated.name == "Everforth (ECS)"
        assert updated.domain == "everforth.com"
        assert updated.domain_aliases is None

    def test_rejects_duplicate_domain(self, session: Session) -> None:
        first = TrackedOrg(name="Everforth", domain="everforth.com")
        second = TrackedOrg(name="ECS", domain="ecstech.com")
        session.add_all([first, second])
        session.commit()

        with pytest.raises(HTTPException) as exc:
            update_tracked_org(
                second.id,
                TrackedOrgUpdate(domain="everforth.com"),
                session=session,
            )
        assert exc.value.status_code == 409
