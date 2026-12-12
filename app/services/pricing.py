"""Pricing helpers: service fee and promo evaluation."""
from __future__ import annotations

from app.core.config import settings
from app.models import PromoCode


def service_fee_for(discounted_subtotal: int) -> int:
    return round(discounted_subtotal * settings.service_fee_rate)


def totals_for(subtotal: int, discount: int) -> dict:
    discounted = max(subtotal - discount, 0)
    fee = service_fee_for(discounted)
    return {
        "subtotal_toman": subtotal,
        "discount_toman": discount,
        "service_fee_toman": fee,
        "total_toman": discounted + fee,
    }


def evaluate_promo(promo: PromoCode | None, subtotal: int) -> tuple[bool, int, str]:
    """Return ``(is_valid, discount_toman, message)`` for a promo code."""
    if promo is None or not promo.is_active:
        return False, 0, "promo_not_found"
    from app.core.security import utcnow

    if promo.expires_at is not None and promo.expires_at < utcnow():
        return False, 0, "promo_expired"
    if promo.max_uses is not None and promo.used_count >= promo.max_uses:
        return False, 0, "promo_exhausted"
    if subtotal < promo.minimum_toman:
        return False, 0, "promo_minimum_not_met"

    if promo.discount_type == "percent":
        raw = round(subtotal * (promo.value / 100))
    else:
        raw = int(promo.value)
    caps = [raw, subtotal]
    if promo.max_discount_toman is not None:
        caps.append(promo.max_discount_toman)
    return True, max(min(caps), 0), "ok"
