"""Fast unit tests for pure helpers (no database / network required)."""
from __future__ import annotations

from datetime import timedelta

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    qr_payload,
    slugify,
    ticket_code,
    verify_password,
)
from app.services.pricing import evaluate_promo, service_fee_for, totals_for


class _Promo:
    def __init__(self, **kw):
        self.is_active = kw.get("is_active", True)
        self.expires_at = kw.get("expires_at")
        self.max_uses = kw.get("max_uses")
        self.used_count = kw.get("used_count", 0)
        self.minimum_toman = kw.get("minimum_toman", 0)
        self.discount_type = kw.get("discount_type", "percent")
        self.value = kw.get("value", 10)
        self.max_discount_toman = kw.get("max_discount_toman")


def test_password_hash_roundtrip():
    stored = hash_password("1234")
    assert stored != "1234"
    assert verify_password("1234", stored)
    assert not verify_password("wrong", stored)


def test_jwt_tokens():
    access = create_access_token(42)
    assert decode_token(access)["sub"] == "42"
    assert decode_token(access)["type"] == "access"
    assert decode_token(create_refresh_token(7))["type"] == "refresh"


def test_service_fee_and_totals():
    assert service_fee_for(1_000_000) == 30_000
    totals = totals_for(1_000_000, 200_000)
    assert totals == {
        "subtotal_toman": 1_000_000,
        "discount_toman": 200_000,
        "service_fee_toman": 24_000,
        "total_toman": 824_000,
    }


def test_promo_percent_capped():
    promo = _Promo(discount_type="percent", value=20, max_discount_toman=2_000_000)
    ok, discount, _ = evaluate_promo(promo, 5_000_000)
    assert ok and discount == 1_000_000


def test_promo_minimum_and_expired():
    promo = _Promo(discount_type="fixed", value=300_000, minimum_toman=1_000_000)
    assert evaluate_promo(promo, 500_000)[0] is False
    assert evaluate_promo(promo, 2_000_000)[1] == 300_000
    from app.core.security import utcnow

    expired = _Promo(expires_at=utcnow() - timedelta(days=1))
    assert evaluate_promo(expired, 2_000_000)[0] is False


def test_slugify_and_codes():
    assert slugify("Masih & Arash — Live!") == "masih-arash-live"
    code = ticket_code()
    assert code.startswith("ARY-") and len(code.split("-")) == 3
    assert qr_payload(code, "demo", 3).startswith("ARYOTIK|")


def test_qr_and_pdf_render():
    from app.services.pdf_service import build_ticket_pdf
    from app.services.qr_service import qr_png

    png = qr_png("ARYOTIK|ARY-1234-5678|demo|1")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"

    pdf = build_ticket_pdf(
        {
            "event_title": "کنسرت ناصر زینلی",
            "ticket_code": "ARY-1234-5678",
            "tier_name": "تجربه CIP",
            "seat_label": "B-14",
            "date": "2026-12-18",
            "time": "21:30",
            "venue": "اسپیناس پالاس",
            "gate": "A",
            "attendee_name": "سارا احمدی",
        },
        png,
        lang="fa",
    )
    assert pdf[:5] == b"%PDF-"
