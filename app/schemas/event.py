"""Event creation / editing schemas (organizer portal)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TierInput(BaseModel):
    code: str = Field("regular", description="regular | vip | cip")
    name_fa: str
    name_en: str
    description_fa: str = ""
    description_en: str = ""
    price_toman: int = 0
    capacity: int = 0
    perks_fa: list[str] = []
    perks_en: list[str] = []
    color: str = "regular"


class ShowtimeInput(BaseModel):
    start_at: datetime
    label_fa: str = ""
    label_en: str = ""
    hall: str | None = None
    # Optional per-tier capacity overrides for this specific showtime.
    tier_capacity: dict[str, int] | None = None


class EventCreate(BaseModel):
    title_fa: str
    title_en: str
    subtitle_fa: str = ""
    subtitle_en: str = ""
    description_fa: list[str] = []
    description_en: list[str] = []
    category: str = "concert"
    city: str = "tehran"
    seating_mode: str = Field("seated", description="seated | non_seated | hybrid")
    venue_id: int
    seat_map_id: int | None = None
    image: str | None = None
    banner: str | None = None
    trailer_url: str | None = None
    duration: int = 120
    age_rating: int = 0
    language_fa: str = "فارسی"
    language_en: str = "Persian"
    genre_fa: str = ""
    genre_en: str = ""
    tags_fa: list[str] = []
    tags_en: list[str] = []
    trending: bool = False
    featured: bool = False
    premium: bool = False
    artist_ids: list[int] = []
    tiers: list[TierInput] = []
    showtimes: list[ShowtimeInput] = []


class EventUpdate(BaseModel):
    title_fa: str | None = None
    title_en: str | None = None
    subtitle_fa: str | None = None
    subtitle_en: str | None = None
    description_fa: list[str] | None = None
    description_en: list[str] | None = None
    category: str | None = None
    city: str | None = None
    seating_mode: str | None = None
    venue_id: int | None = None
    poster: str | None = None
    image: str | None = None
    banner: str | None = None
    trailer_url: str | None = None
    duration: int | None = None
    age_rating: int | None = None
    tags_fa: list[str] | None = None
    tags_en: list[str] | None = None
    trending: bool | None = None
    featured: bool | None = None
    premium: bool | None = None
    artist_ids: list[int] | None = None
    tiers: list[TierInput] | None = None
    showtimes: list[ShowtimeInput] | None = None
