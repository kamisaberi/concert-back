"""Checkout & payment schemas."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class CheckoutInitiate(BaseModel):
    reservation_id: int
    attendee_name: str = Field(..., min_length=2, max_length=160)
    attendee_phone: str
    attendee_email: EmailStr | None = None
    attendee_national_id: str | None = None
    accepted_terms: bool = True


class ShaparakCallback(BaseModel):
    authority: str
    ref_num: str | None = None
    state: str | None = Field(None, description="OK | NOK | success | failed")
    card_pan: str | None = None
