"""
demo_requests.py - The public site's "Explore demo" form (Dec 2026, Track A: Manthan Nimodiya)

Endpoints:
- POST   /demo-requests       public: a visitor leaves their name, email, phone, optional company and any areas they
                              want to explore (optional, several allowed), then the site opens the demo. Rate-limited
                              with the sign-in bucket. The team is emailed about each new request
                              (DEMO_REQUEST_NOTIFY_TO). Requests older than DEMO_REQUEST_RETENTION_DAYS are deleted,
                              as the privacy notice at /privacy says.
- GET    /demo-requests       ADMIN only, newest first.
- DELETE /demo-requests/{id}  ADMIN only: for a visitor who asks to have their details removed.
The shared demo accounts are refused both: their password is published, so letting them read or delete visitors'
contact details would make those details public.
"""

from datetime import timedelta
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings

from app.core.database import get_db
from app.core.logging import logger
from app.core.security import require_roles
from app.models.base import utc_now
from app.models.demo_request import DemoRequest
from app.models.user import User, UserRole
from app.schemas.demo_request import DemoRequestAccepted, DemoRequestCreate, DemoRequestResponse
from app.services.demo_data import PUBLISHED_DEMO_EMAILS
from app.services.demo_request_alerts import DemoRequestAlert, send_alert

router = APIRouter()

ACCEPTED = "Thanks! Your demo is ready."
DEMO_ACCOUNT_REFUSED = ("Visitor contact details are hidden from the shared demo accounts. "
                        "Sign in with your own administrator account to see demo requests.")


@router.post("", response_model=DemoRequestAccepted, status_code=status.HTTP_201_CREATED,
             summary="Request access to the demo (public)")
def create_demo_request(body: DemoRequestCreate, background: BackgroundTasks, db: Session = Depends(get_db)):
    if body.website:
        # Honeypot filled: answer exactly as for a person so the bot learns nothing, but keep nothing.
        logger.info("Demo request discarded: honeypot field was filled.")
        return DemoRequestAccepted(message=ACCEPTED)
    _delete_expired(db)
    row = DemoRequest(full_name=body.full_name, email=body.email, phone=body.phone, company=body.company,
                      explore_areas=[a.value for a in body.explore_areas], consent=body.consent)
    db.add(row)
    db.commit()
    background.add_task(send_alert, DemoRequestAlert(
        full_name=row.full_name, email=row.email, phone=row.phone, company=row.company,
        created_at=row.created_at, explore_areas=list(row.explore_areas)))
    return DemoRequestAccepted(message=ACCEPTED)


@router.get("", response_model=List[DemoRequestResponse], summary="List demo requests (real administrators only)")
def list_demo_requests(
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([UserRole.ADMIN])),
):
    _refuse_demo_accounts(user)
    return (db.query(DemoRequest)
            .order_by(DemoRequest.created_at.desc(), DemoRequest.id.desc())
            .offset(skip).limit(limit).all())


@router.delete("/{request_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Delete a demo request (real administrators only)")
def delete_demo_request(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([UserRole.ADMIN])),
):
    _refuse_demo_accounts(user)
    row = db.get(DemoRequest, request_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo request not found.")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _refuse_demo_accounts(user: User) -> None:
    if user.email.lower() in PUBLISHED_DEMO_EMAILS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=DEMO_ACCOUNT_REFUSED)


def _delete_expired(db: Session) -> None:
    """Keeps the retention promise without a scheduler: each new request clears the ones past their time."""
    cutoff = utc_now() - timedelta(days=settings.DEMO_REQUEST_RETENTION_DAYS)
    removed = db.query(DemoRequest).filter(DemoRequest.created_at < cutoff).delete(synchronize_session=False)
    if removed:
        logger.info(f"Deleted {removed} demo request(s) past the {settings.DEMO_REQUEST_RETENTION_DAYS}-day retention.")
