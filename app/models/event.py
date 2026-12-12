"""Event, tier, showtime and physical-seat models."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.mixins import PKMixin, TimestampMixin

# Many-to-many: events ⇄ artists
event_artists = Table(
    "event_artists",
    Base.metadata,
    Column("event_id", ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
    Column("artist_id", ForeignKey("artists.id", ondelete="CASCADE"), primary_key=True),
)


class Event(PKMixin, TimestampMixin, Base):
    __tablename__ = "events"

    slug: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    organizer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"), index=True)
    seat_map_id: Mapped[int | None] = mapped_column(
        ForeignKey("seat_maps.id", ondelete="SET NULL")
    )

    title_fa: Mapped[str] = mapped_column(String(220), default="")
    title_en: Mapped[str] = mapped_column(String(220), default="")
    subtitle_fa: Mapped[str] = mapped_column(String(300), default="")
    subtitle_en: Mapped[str] = mapped_column(String(300), default="")
    description_fa: Mapped[list] = mapped_column(JSON, default=list)
    description_en: Mapped[list] = mapped_column(JSON, default=list)

    category: Mapped[str] = mapped_column(String(40), index=True, default="concert")
    city: Mapped[str] = mapped_column(String(40), index=True, default="tehran")
    seating_mode: Mapped[str] = mapped_column(String(20), default="seated")

    image: Mapped[str | None] = mapped_column(String(400))
    banner: Mapped[str | None] = mapped_column(String(400))
    trailer_url: Mapped[str | None] = mapped_column(String(400))
    gallery: Mapped[list] = mapped_column(JSON, default=list)

    duration: Mapped[int] = mapped_column(Integer, default=120)
    age_rating: Mapped[int] = mapped_column(Integer, default=0)
    language_fa: Mapped[str] = mapped_column(String(120), default="")
    language_en: Mapped[str] = mapped_column(String(120), default="")
    genre_fa: Mapped[str] = mapped_column(String(160), default="")
    genre_en: Mapped[str] = mapped_column(String(160), default="")

    rating: Mapped[float] = mapped_column(Numeric(3, 2), default=0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)

    # on_sale | coming_soon | sold_out | past
    status: Mapped[str] = mapped_column(String(20), default="on_sale", index=True)
    # draft | pending | approved | rejected
    approval_status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    trending: Mapped[bool] = mapped_column(Boolean, default=False)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    premium: Mapped[bool] = mapped_column(Boolean, default=False)

    tags_fa: Mapped[list] = mapped_column(JSON, default=list)
    tags_en: Mapped[list] = mapped_column(JSON, default=list)

    start_date: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    end_date: Mapped[datetime | None] = mapped_column(DateTime)

    venue: Mapped["Venue"] = relationship(back_populates="events")  # noqa: F821
    organizer: Mapped["User"] = relationship()  # noqa: F821
    artists: Mapped[list["Artist"]] = relationship(secondary=event_artists)  # noqa: F821
    tiers: Mapped[list["TicketTier"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="TicketTier.sort_order",
    )
    showtimes: Mapped[list["Showtime"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="Showtime.start_at",
    )


class TicketTier(PKMixin, TimestampMixin, Base):
    __tablename__ = "ticket_tiers"

    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(20), default="regular")  # regular|vip|cip
    name_fa: Mapped[str] = mapped_column(String(120), default="")
    name_en: Mapped[str] = mapped_column(String(120), default="")
    description_fa: Mapped[str] = mapped_column(Text, default="")
    description_en: Mapped[str] = mapped_column(Text, default="")
    price_toman: Mapped[int] = mapped_column(Integer, default=0)
    capacity: Mapped[int] = mapped_column(Integer, default=0)
    perks_fa: Mapped[list] = mapped_column(JSON, default=list)
    perks_en: Mapped[list] = mapped_column(JSON, default=list)
    color: Mapped[str] = mapped_column(String(20), default="regular")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    event: Mapped["Event"] = relationship(back_populates="tiers")
    showtime_inventory: Mapped[list["ShowtimeTier"]] = relationship(
        back_populates="tier", cascade="all, delete-orphan"
    )


class Showtime(PKMixin, TimestampMixin, Base):
    __tablename__ = "showtimes"

    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    start_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    label_fa: Mapped[str] = mapped_column(String(120), default="")
    label_en: Mapped[str] = mapped_column(String(120), default="")
    hall: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    event: Mapped["Event"] = relationship(back_populates="showtimes")
    inventory: Mapped[list["ShowtimeTier"]] = relationship(
        back_populates="showtime", cascade="all, delete-orphan"
    )
    seats: Mapped[list["SeatInstance"]] = relationship(
        back_populates="showtime", cascade="all, delete-orphan"
    )


class ShowtimeTier(PKMixin, Base):
    """Per-showtime inventory for a tier (drives non-seated capacity)."""

    __tablename__ = "showtime_tiers"

    showtime_id: Mapped[int] = mapped_column(
        ForeignKey("showtimes.id", ondelete="CASCADE"), index=True
    )
    tier_id: Mapped[int] = mapped_column(
        ForeignKey("ticket_tiers.id", ondelete="CASCADE"), index=True
    )
    capacity: Mapped[int] = mapped_column(Integer, default=0)
    sold_count: Mapped[int] = mapped_column(Integer, default=0)

    showtime: Mapped["Showtime"] = relationship(back_populates="inventory")
    tier: Mapped["TicketTier"] = relationship(back_populates="showtime_inventory")


class SeatInstance(PKMixin, Base):
    __tablename__ = "seat_instances"

    showtime_id: Mapped[int] = mapped_column(
        ForeignKey("showtimes.id", ondelete="CASCADE"), index=True
    )
    tier_id: Mapped[int] = mapped_column(
        ForeignKey("ticket_tiers.id", ondelete="CASCADE"), index=True
    )
    row_label: Mapped[str] = mapped_column(String(10), default="")
    seat_number: Mapped[int] = mapped_column(Integer, default=0)
    section: Mapped[str] = mapped_column(String(60), default="")
    # available | locked | sold | blocked
    status: Mapped[str] = mapped_column(String(16), default="available", index=True)
    accessible: Mapped[bool] = mapped_column(Boolean, default=False)
    price_toman: Mapped[int] = mapped_column(Integer, default=0)
    locked_by_reservation_id: Mapped[int | None] = mapped_column(
        ForeignKey("reservations.id", ondelete="SET NULL"), index=True
    )

    showtime: Mapped["Showtime"] = relationship(back_populates="seats")
    tier: Mapped["TicketTier"] = relationship()

    @property
    def label(self) -> str:
        return f"{self.row_label}-{self.seat_number}" if self.row_label else str(self.seat_number)
