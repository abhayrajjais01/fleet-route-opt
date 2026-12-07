"""Schemas for the public "Explore demo" form (see api/v1/demo_requests.py)."""

import re
from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.sanitize import CleanStr
from app.models.demo_request import ExploreArea
from app.schemas.auth import Email

# Digits with the usual separators: "+91 90287 06683", "(022) 2345-6789". Checked again for at least 7 digits.
_PHONE = re.compile(r"^\+?[0-9 ()\-]{7,20}$")


class DemoRequestCreate(BaseModel):
    full_name: CleanStr = Field(..., min_length=2, max_length=100)
    email: Email
    phone: CleanStr = Field(..., min_length=7, max_length=20)
    company: Optional[CleanStr] = Field(None, max_length=120)
    # What they'd like to see: any number of areas, including none. Repeats are dropped.
    explore_areas: List[ExploreArea] = Field(default_factory=list, max_length=len(ExploreArea))
    consent: bool
    # Honeypot: hidden from people by the form, so only bots fill it. A filled one is accepted but not stored.
    website: Optional[str] = Field(None, max_length=200)

    @field_validator("phone")
    @classmethod
    def phone_number(cls, v: str) -> str:
        if not _PHONE.match(v) or sum(ch.isdigit() for ch in v) < 7:
            raise ValueError("Enter a phone number of 7 to 15 digits, for example +91 90287 06683.")
        return v

    @field_validator("company")
    @classmethod
    def blank_company(cls, v: Optional[str]) -> Optional[str]:
        return v or None

    @field_validator("explore_areas", mode="before")
    @classmethod
    def unique_areas(cls, v):
        return list(dict.fromkeys(v)) if isinstance(v, list) else v

    @field_validator("consent")
    @classmethod
    def consent_given(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Please agree to be contacted about the demo.")
        return v


class DemoRequestAccepted(BaseModel):
    message: str


class DemoRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    phone: str
    company: Optional[str]
    explore_areas: List[ExploreArea]
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def as_utc(cls, v: datetime) -> datetime:
        # The app writes UTC; SQLite hands it back without a zone, so say so instead of letting clients guess local time.
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
