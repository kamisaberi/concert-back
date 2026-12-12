"""Temporary seat/tier reservations (the 10-minute lock)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.mixins import PKMixin, TimestampMixin


class Reservation(PKMixin, TimestampMixin, Base):
    __tablename__ = "reservations"

    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    showtime_id: Mapped[int] = mapped_column(
        ForeignKey("showtimes.id", ondelete="CASCADE"), index=True
    )

    # active | converted | expired | released
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    subtotal_toman: Mapped[int] = mapped_column(Integer, default=0)
    discount_toman: Mapped[int] = mapped_column(Integer, default=0)
    service_fee_toman: Mapped[int] = mapped_column(Integer, default=0)
    total_toman: Mapped[int] = mapped_column(Integer, default=0)
    promo_code: Mapped[str | None] = mapped_column(String(40))

    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    # Plain integer (not a FK) to avoid a circular dependency between the
    # reservations and orders tables.
    converted_order_id: Mapped[int | None] = mapped_column(Integer, index=True)

    items: Mapped[list["ReservationItem"]] = relationship(
        back_populates="reservation", cascade="all, delete-orphan"
    )


class ReservationItem(PKMixin, Base):
    __tablename__ = "reservation_items"

    reservation_id: Mapped[int] = mapped_column(
        ForeignKey("reservations.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10), default="seat")  # seat | tier
    tier_id: Mapped[int] = mapped_column(
        ForeignKey("ticket_tiers.id", ondelete="CASCADE"), index=True
    )
    seat_instance_id: Mapped[int | None] = mapped_column(
        ForeignKey("seat_instances.id", ondelete="SET NULL")
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price_toman: Mapped[int] = mapped_column(Integer, default=0)
    seat_label: Mapped[str | None] = mapped_column(String(40))

    reservation: Mapped["Reservation"] = relationship(back_populates="items")
    tier: Mapped["TicketTier"] = relationship()  # noqa: F821
    seat: Mapped["SeatInstance | None"] = relationship()  # noqa: F821
