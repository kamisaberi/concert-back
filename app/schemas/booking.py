"""Booking / reservation schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class TierQuantity(BaseModel):
    tier_id: int
    qty: int = Field(..., ge=1, le=20)


class ReservationCreate(BaseModel):
    showtime_id: int
    seat_ids: list[int] = []
    tier_quantities: list[TierQuantity] = []


class PromoApply(BaseModel):
    promo_code: str
