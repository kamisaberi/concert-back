"""Organizer partner profiles and gate-staff assignments."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.mixins import PKMixin, TimestampMixin


class OrganizerProfile(PKMixin, TimestampMixin, Base):
    __tablename__ = "organizer_profiles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    organization_name_fa: Mapped[str] = mapped_column(String(200), default="")
    organization_name_en: Mapped[str] = mapped_column(String(200), default="")
    contact_phone: Mapped[str] = mapped_column(String(20), default="")
    sheba_iban: Mapped[str | None] = mapped_column(String(40))
    bio: Mapped[str | None] = mapped_column(Text)
    sample_event_type: Mapped[str | None] = mapped_column(String(80))
    custom_commission_rate: Mapped[float | None] = mapped_column(Float)
    # pending | approved | rejected
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    admin_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)

    user: Mapped["User"] = relationship(back_populates="organizer_profile")  # noqa: F821


class GateStaffAssignment(PKMixin, TimestampMixin, Base):
    __tablename__ = "gate_staff_assignments"

    staff_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    staff: Mapped["User"] = relationship(  # noqa: F821
        back_populates="staff_assignments", foreign_keys=[staff_id]
    )
    event: Mapped["Event"] = relationship()  # noqa: F821
