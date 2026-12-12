"""Venue, seat-map and artist schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class VenueCreate(BaseModel):
    slug: str | None = None
    name_fa: str
    name_en: str
    city: str = "tehran"
    type: str = "concert_hall"
    capacity: int = 0
    address_fa: str = ""
    address_en: str = ""
    image: str | None = None
    gallery: list[str] = []
    amenities: list[str] = []
    about_fa: list[str] = []
    about_en: list[str] = []
    map_lat: float | None = None
    map_lng: float | None = None
    phone: str | None = None


class VenueUpdate(BaseModel):
    name_fa: str | None = None
    name_en: str | None = None
    city: str | None = None
    capacity: int | None = None
    address_fa: str | None = None
    address_en: str | None = None
    phone: str | None = None


class SeatMapCreate(BaseModel):
    name: str
    description: str | None = None
    layout: dict = Field(default_factory=dict)


class SeatMapUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    layout: dict | None = None
    is_active: bool | None = None


class ArtistCreate(BaseModel):
    slug: str | None = None
    name_fa: str
    name_en: str
    role_fa: str = ""
    role_en: str = ""
    city: str = "tehran"
    image: str | None = None
    followers: str = "0"
    bio_fa: list[str] = []
    bio_en: list[str] = []
    genres_fa: list[str] = []
    genres_en: list[str] = []
    gallery: list[str] = []
    verified: bool = False
