"""
demo_requests.py - The public site's "Explore demo" form (Dec 2026, Track A: Manthan Nimodiya)

Endpoints:
- POST /demo-requests   public: a visitor leaves their name, email, phone, optional company and any areas they want to
                        explore (optional, several allowed), then the site opens the demo. Rate-limited with the sign-in bucket.
- GET  /demo-requests   ADMIN only, newest first. The shared demo accounts are refused: their password is published,
                        so letting them read visitors' contact details would make those details public.
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.logging import logger
from app.core.security import require_roles
from app.models.demo_request import DemoRequest
from app.models.user import User, UserRole
from app.schemas.demo_request import DemoRequestAccepted, DemoRequestCreate, DemoRequestResponse
from app.services.demo_data import PUBLISHED_DEMO_EMAILS

router = APIRouter()

ACCEPTED = "Thanks! Your demo is ready."
DEMO_ACCOUNT_REFUSED = ("Visitor contact details are hidden from the shared demo accounts. "
                        "Sign in with your own administrator account to see demo requests.")


@router.post("", response_model=DemoRequestAccepted, status_code=status.HTTP_201_CREATED,
             summary="Request access to the demo (public)")
def create_demo_request(body: DemoRequestCreate, db: Session = Depends(get_db)):
    if body.website:
        # Honeypot filled: answer exactly as for a person so the bot learns nothing, but keep nothing.
        logger.info("Demo request discarded: honeypot field was filled.")
        return DemoRequestAccepted(message=ACCEPTED)
    db.add(DemoRequest(full_name=body.full_name, email=body.email, phone=body.phone, company=body.company,
                       explore_areas=[a.value for a in body.explore_areas], consent=body.consent))
    db.commit()
    return DemoRequestAccepted(message=ACCEPTED)


@router.get("", response_model=List[DemoRequestResponse], summary="List demo requests (real administrators only)")
def list_demo_requests(
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([UserRole.ADMIN])),
):
    if user.email.lower() in PUBLISHED_DEMO_EMAILS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=DEMO_ACCOUNT_REFUSED)
    return (db.query(DemoRequest)
            .order_by(DemoRequest.created_at.desc(), DemoRequest.id.desc())
            .offset(skip).limit(limit).all())
