"""Platform commission settings stored in ``platform_settings``."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import OrganizerProfile, PlatformSetting, User

COMMISSION_KEY = "commissions"


async def get_commission_config(session: AsyncSession) -> dict:
    row = (
        await session.execute(
            select(PlatformSetting).where(PlatformSetting.key == COMMISSION_KEY)
        )
    ).scalar_one_or_none()
    if row is None:
        return {
            "global_rate_percent": settings.default_commission_rate,
            "category_rates": {
                "cinema": settings.default_commission_rate,
                "concert": settings.default_commission_rate,
                "theater": settings.default_commission_rate,
                "celebrity": settings.default_commission_rate,
                "comedy": settings.default_commission_rate,
                "festival": settings.default_commission_rate,
            },
        }
    return dict(row.value or {})


async def set_commission_config(
    session: AsyncSession, global_rate: float, category_rates: dict[str, float]
) -> dict:
    value = {
        "global_rate_percent": global_rate,
        "category_rates": {k: float(v) for k, v in category_rates.items()},
    }
    row = (
        await session.execute(
            select(PlatformSetting).where(PlatformSetting.key == COMMISSION_KEY)
        )
    ).scalar_one_or_none()
    if row is None:
        row = PlatformSetting(
            key=COMMISSION_KEY,
            value=value,
            description="Platform commission rates (global + per category).",
        )
        session.add(row)
    else:
        row.value = value
    await session.flush()
    return value


async def resolve_commission_rate(
    session: AsyncSession,
    organizer: User | None,
    category: str,
) -> float:
    """Priority: organizer custom rate → category rate → global rate."""
    profile = None
    if organizer is not None:
        profile = (
            await session.execute(
                select(OrganizerProfile).where(OrganizerProfile.user_id == organizer.id)
            )
        ).scalar_one_or_none()
    if profile and profile.custom_commission_rate is not None:
        return float(profile.custom_commission_rate)

    config = await get_commission_config(session)
    rates = config.get("category_rates") or {}
    if category in rates:
        return float(rates[category])
    return float(config.get("global_rate_percent", settings.default_commission_rate))
