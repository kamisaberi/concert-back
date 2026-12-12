"""Organizer portal schemas."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class OrganizerApply(BaseModel):
    organization_name_fa: str
    organization_name_en: str
    contact_phone: str
    sheba_iban: str
    bio: str | None = None
    sample_event_type: str | None = None


class PromoCreate(BaseModel):
    event_id: int | None = None
    code: str
    discount_type: str = Field("percent", description="percent | fixed")
    value: float
    max_uses: int | None = None
    minimum_toman: int = 0
    max_discount_toman: int | None = None
    expires_at: datetime | None = None


class PayoutCreate(BaseModel):
    amount_toman: int = Field(..., gt=0)
    sheba_iban: str | None = None


class StaffCreate(BaseModel):
    full_name: str
    phone_number: str
    assigned_event_ids: list[int] = []
    password: str | None = None
