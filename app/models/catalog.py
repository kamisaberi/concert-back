"""Catalog models: venues, reusable seat-map templates and artists."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.mixins import PKMixin, TimestampMixin


class Venue(PKMixin, TimestampMixin, Base):
    __tablename__ = "venues"

    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    name_fa: Mapped[str] = mapped_column(String(200), default="")
    name_en: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(40), index=True, default="tehran")
    type: Mapped[str] = mapped_column(String(40), default="concert_hall")
    capacity: Mapped[int] = mapped_column(Integer, default=0)
    address_fa: Mapped[str] = mapped_column(Text, default="")
    address_en: Mapped[str] = mapped_column(Text, default="")
    image: Mapped[str | None] = mapped_column(String(400))
    gallery: Mapped[list] = mapped_column(JSON, default=list)
    amenities: Mapped[list] = mapped_column(JSON, default=list)
    about_fa: Mapped[list] = mapped_column(JSON, default=list)
    about_en: Mapped[list] = mapped_column(JSON, default=list)
    map_lat: Mapped[float | None] = mapped_column(Float)
    map_lng: Mapped[float | None] = mapped_column(Float)
    phone: Mapped[str | None] = mapped_column(String(40))

    seat_maps: Mapped[list["SeatMapTemplate"]] = relationship(
        back_populates="venue", cascade="all, delete-orphan"
    )
    events: Mapped[list["Event"]] = relationship(back_populates="venue")  # noqa: F821


class SeatMapTemplate(PKMixin, TimestampMixin, Base):
    """A reusable canvas layout (rows, sections, stage position, zones)."""

    __tablename__ = "seat_maps"

    venue_id: Mapped[int | None] = mapped_column(
        ForeignKey("venues.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str | None] = mapped_column(Text)
    # ``layout`` stores the visual canvas JSON produced by the admin builder.
    layout: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    venue: Mapped["Venue | None"] = relationship(back_populates="seat_maps")


class Artist(PKMixin, TimestampMixin, Base):
    __tablename__ = "artists"

    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    name_fa: Mapped[str] = mapped_column(String(200), default="")
    name_en: Mapped[str] = mapped_column(String(200), default="")
    role_fa: Mapped[str] = mapped_column(String(120), default="")
    role_en: Mapped[str] = mapped_column(String(120), default="")
    city: Mapped[str] = mapped_column(String(40), default="tehran")
    image: Mapped[str | None] = mapped_column(String(400))
    followers: Mapped[str] = mapped_column(String(40), default="0")
    bio_fa: Mapped[list] = mapped_column(JSON, default=list)
    bio_en: Mapped[list] = mapped_column(JSON, default=list)
    genres_fa: Mapped[list] = mapped_column(JSON, default=list)
    genres_en: Mapped[list] = mapped_column(JSON, default=list)
    gallery: Mapped[list] = mapped_column(JSON, default=list)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
