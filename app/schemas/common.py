"""Shared schema helpers and generic envelopes."""
from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


class Pagination(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int


class Page(BaseModel, Generic[T]):
    items: list[T]
    pagination: Pagination


class LocalizedText(BaseModel):
    fa: str = ""
    en: str = ""


class LocalizedList(BaseModel):
    fa: list[str] = []
    en: list[str] = []


class Decision(BaseModel):
    decision: str
    note: str | None = None
