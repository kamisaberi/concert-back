"""Bilingual helpers.

Content is stored with paired ``*_fa`` / ``*_en`` columns. Read endpoints
resolve the *active* language from ``?lang=`` or the ``Accept-Language`` header
and always return both languages for display fields.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence

from fastapi import Request

SUPPORTED = ("fa", "en")
DEFAULT = "fa"


def resolve_lang(request: Request | None = None, explicit: str | None = None) -> str:
    """Return the active language code (``fa`` or ``en``)."""
    if explicit and explicit.lower()[:2] in SUPPORTED:
        return explicit.lower()[:2]
    if request is not None:
        query_lang = request.query_params.get("lang")
        if query_lang and query_lang.lower()[:2] in SUPPORTED:
            return query_lang.lower()[:2]
        header = request.headers.get("accept-language", "")
        for part in header.split(","):
            code = part.split(";")[0].strip().lower()[:2]
            if code in SUPPORTED:
                return code
    return DEFAULT


def L(fa: str | None, en: str | None) -> dict[str, str]:
    """Build a localized text object ``{fa, en}``."""
    return {"fa": fa or "", "en": en or ""}


def LL(fa: Sequence[str] | None, en: Sequence[str] | None) -> dict[str, list[str]]:
    """Build a localized list object ``{fa: [...], en: [...]}``."""
    return {"fa": list(fa or []), "en": list(en or [])}


def pick(value: dict[str, str] | None, lang: str) -> str:
    if not value:
        return ""
    return value.get(lang) or value.get(DEFAULT) or next(iter(value.values()), "")


def as_list(value: Iterable[str] | str | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    return list(value)
