"""Finance & fulfilment models: orders, e-tickets, wallet and payouts."""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.mixins import PKMixin, TimestampMixin


class OrderStatus(str, enum.Enum):
    pending = "pending"
    paid = "paid"
    failed = "failed"
    refunded = "refunded"
    reversed = "reversed"


class Order(PKMixin, TimestampMixin, Base):
    __tablename__ = "orders"

    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    showtime_id: Mapped[int] = mapped_column(
        ForeignKey("showtimes.id", ondelete="CASCADE"), index=True
    )
    organizer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    reservation_id: Mapped[int | None] = mapped_column(
        ForeignKey("reservations.id", ondelete="SET NULL")
    )

    attendee_name: Mapped[str] = mapped_column(String(160), default="")
    attendee_phone: Mapped[str] = mapped_column(String(20), default="")
    attendee_email: Mapped[str | None] = mapped_column(String(200))

    subtotal_toman: Mapped[int] = mapped_column(Integer, default=0)
    discount_toman: Mapped[int] = mapped_column(Integer, default=0)
    service_fee_toman: Mapped[int] = mapped_column(Integer, default=0)
    total_toman: Mapped[int] = mapped_column(Integer, default=0)
    promo_code: Mapped[str | None] = mapped_column(String(40))

    commission_rate: Mapped[float] = mapped_column(Float, default=0)
    commission_toman: Mapped[int] = mapped_column(Integer, default=0)
    organizer_net_toman: Mapped[int] = mapped_column(Integer, default=0)

    status: Mapped[str] = mapped_column(
        String(16), default=OrderStatus.pending.value, index=True
    )
    payment_method: Mapped[str] = mapped_column(String(40), default="shaparak")
    shaparak_authority: Mapped[str | None] = mapped_column(
        String(80), unique=True, index=True
    )
    shaparak_ref_id: Mapped[str | None] = mapped_column(String(80), index=True)
    shaparak_card_pan: Mapped[str | None] = mapped_column(String(40))
    gate: Mapped[str | None] = mapped_column(String(20))

    refund_reason: Mapped[str | None] = mapped_column(Text)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime)

    event: Mapped["Event"] = relationship()  # noqa: F821
    showtime: Mapped["Showtime"] = relationship()  # noqa: F821
    user: Mapped["User"] = relationship(foreign_keys=[user_id])  # noqa: F821
    tickets: Mapped[list["Ticket"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class Ticket(PKMixin, TimestampMixin, Base):
    __tablename__ = "tickets"

    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    showtime_id: Mapped[int] = mapped_column(
        ForeignKey("showtimes.id", ondelete="CASCADE"), index=True
    )
    tier_id: Mapped[int] = mapped_column(ForeignKey("ticket_tiers.id"))
    seat_instance_id: Mapped[int | None] = mapped_column(
        ForeignKey("seat_instances.id", ondelete="SET NULL")
    )
    seat_label: Mapped[str | None] = mapped_column(String(40))
    qr_payload: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    attendee_name: Mapped[str] = mapped_column(String(160), default="")
    # valid | cancelled | refunded
    status: Mapped[str] = mapped_column(String(16), default="valid", index=True)
    checked_in: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime)
    checked_in_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    order: Mapped["Order"] = relationship(back_populates="tickets")
    event: Mapped["Event"] = relationship()  # noqa: F821
    showtime: Mapped["Showtime"] = relationship()  # noqa: F821
    tier: Mapped["TicketTier"] = relationship()  # noqa: F821


class WalletTransaction(PKMixin, Base):
    __tablename__ = "wallet_transactions"

    organizer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), index=True
    )
    payout_id: Mapped[int | None] = mapped_column(
        ForeignKey("payout_requests.id", ondelete="SET NULL")
    )
    # sale | commission | refund | payout | adjustment
    type: Mapped[str] = mapped_column(String(20), default="sale")
    direction: Mapped[str] = mapped_column(String(8), default="credit")  # credit|debit
    amount_toman: Mapped[int] = mapped_column(Integer, default=0)
    gross_toman: Mapped[int] = mapped_column(Integer, default=0)
    commission_toman: Mapped[int] = mapped_column(Integer, default=0)
    net_toman: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(String(300), default="")
    # pending | available | paid
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )


class PayoutRequest(PKMixin, TimestampMixin, Base):
    __tablename__ = "payout_requests"

    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    organizer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    amount_toman: Mapped[int] = mapped_column(Integer, default=0)
    sheba_iban: Mapped[str] = mapped_column(String(40), default="")
    # pending | paid | rejected
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    bank_transfer_receipt_ref: Mapped[str | None] = mapped_column(String(80))
    admin_note: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)


class PromoCode(PKMixin, TimestampMixin, Base):
    __tablename__ = "promo_codes"
    __table_args__ = (UniqueConstraint("code", name="uq_promo_code"),)

    organizer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(40), index=True)
    discount_type: Mapped[str] = mapped_column(String(10), default="percent")  # percent|fixed
    value: Mapped[float] = mapped_column(Float, default=0)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    minimum_toman: Mapped[int] = mapped_column(Integer, default=0)
    max_discount_toman: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
