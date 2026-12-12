"""Super-admin schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class OrganizerApproval(BaseModel):
    decision: str = Field(..., description="approve | reject")
    custom_commission_rate: float | None = None
    admin_note: str | None = None


class EventApproval(BaseModel):
    decision: str = Field(..., description="approve | reject")
    rejection_reason: str | None = None


class RefundRequest(BaseModel):
    refund_reason: str
    refund_type: str = Field("full", description="full | partial")
    amount_toman: int | None = None


class CommissionUpdate(BaseModel):
    global_rate_percent: float
    category_rates: dict[str, float] = {}


class PayoutDecision(BaseModel):
    status: str = Field(..., description="paid | rejected")
    bank_transfer_receipt_ref: str | None = None
    admin_note: str | None = None


class UserRoleUpdate(BaseModel):
    role: str | None = Field(None, description="customer | organizer | admin | gate_staff")
    is_active: bool | None = None


class BannerInput(BaseModel):
    title_fa: str
    title_en: str
    subtitle_fa: str = ""
    subtitle_en: str = ""
    image: str | None = None
    target_url: str | None = None
    event_id: int | None = None
    badge_fa: str | None = None
    badge_en: str | None = None
    is_active: bool = True
    sort_order: int = 0


class CmsBannersUpdate(BaseModel):
    banners: list[BannerInput]
