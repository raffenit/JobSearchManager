from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlmodel import Session, select

from app.db import get_session
from app.models import (
    Application,
    ApplicationCreate,
    ApplicationKind,
    ApplicationStage,
    ApplicationUpdate,
    utcnow,
)
from app.services.ai import llm_available
from app.services.ai.analysis import analyze_application

router = APIRouter(prefix="/applications", tags=["applications"])

# Background analysis outlives any reasonable LLM call chain; older than
# this, "running" means the task died without writing a result.
_ANALYSIS_STALE_SECONDS = 15 * 60


@router.get("", response_model=list[Application])
def list_applications(
    stage: ApplicationStage | None = None,
    kind: ApplicationKind | None = None,
    q: str | None = None,
    session: Session = Depends(get_session),
) -> list[Application]:
    statement = select(Application).order_by(Application.updated_at.desc())
    if stage is not None:
        statement = statement.where(Application.stage == stage)
    if kind is not None:
        statement = statement.where(Application.kind == kind)
    if q:
        like = f"%{q}%"
        statement = statement.where(
            Application.company.ilike(like) | Application.role.ilike(like)
        )
    return list(session.exec(statement).all())


@router.post("", response_model=Application, status_code=201)
def create_application(
    payload: ApplicationCreate, session: Session = Depends(get_session)
) -> Application:
    application = Application.model_validate(payload)
    session.add(application)
    session.commit()
    session.refresh(application)
    return application


@router.get("/{application_id}", response_model=Application)
def get_application(
    application_id: int, session: Session = Depends(get_session)
) -> Application:
    application = session.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


@router.patch("/{application_id}", response_model=Application)
def update_application(
    application_id: int,
    payload: ApplicationUpdate,
    session: Session = Depends(get_session),
) -> Application:
    application = session.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(application, field, value)
    application.updated_at = utcnow()
    session.add(application)
    session.commit()
    session.refresh(application)
    return application


@router.post("/{application_id}/analyze", response_model=Application)
def analyze_match(
    application_id: int,
    background_tasks: BackgroundTasks,
    force: bool = False,
    session: Session = Depends(get_session),
) -> Application:
    """Kick off resume-match analysis in the background.

    LLM calls take tens of seconds on local models, so this returns
    immediately with match_analysis.status="running"; the UI polls the
    application until status is done/error.
    """
    application = session.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if not llm_available():
        raise HTTPException(status_code=503, detail="no LLM provider configured")
    # A "running" status older than the stale window means the background
    # task died (e.g. container restart) — allow a fresh run instead of
    # leaving the UI on a spinner forever.
    existing = application.match_analysis or {}
    if existing.get("status") == "running":
        started = existing.get("started_at")
        try:
            age = (utcnow() - datetime.fromisoformat(str(started))).total_seconds()
        except (TypeError, ValueError):
            age = _ANALYSIS_STALE_SECONDS
        if age < _ANALYSIS_STALE_SECONDS and not force:
            session.refresh(application)
            return application
    application.match_analysis = {"status": "running", "started_at": utcnow().isoformat()}
    session.add(application)
    session.commit()
    session.refresh(application)
    background_tasks.add_task(analyze_application, application_id)
    return application


@router.delete("/{application_id}", status_code=204)
def delete_application(
    application_id: int, session: Session = Depends(get_session)
) -> None:
    application = session.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    session.delete(application)
    session.commit()
