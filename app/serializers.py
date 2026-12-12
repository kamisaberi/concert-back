"""Helpers that turn ORM objects into JSON-friendly, localised dicts.

Response shapes intentionally mirror the Next.js storefront types so the
existing frontend components can consume them with minimal mapping.
"""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import inspect

from app.core.i18n import LL, L
from app.core.security import iso
from app.models import (
    Artist,
    CmsBanner,
    Event,
    Order,
    OrganizerProfile,
    PayoutRequest,
    PromoCode,
    Reservation,
    SeatMapTemplate,
    Ticket,
    TicketTier,
    User,
    Venue,
    WalletTransaction,
)


def _rel(obj, name, default=None):
    """Return a relationship value only when already loaded (never lazy-loads)."""
    if obj is None:
        return default
    try:
        if name in inspect(obj).unloaded:
            return default
        return getattr(obj, name)
    except Exception:  # noqa: BLE001
        return default


def _float(value) -> float:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return 0.0


# ── users ────────────────────────────────────────────────────────────────────


def user_public(user: User, *, include_profile: bool = True) -> dict:
    profile = _rel(user, "organizer_profile") if include_profile else None
    data = {
        "id": user.id,
        "full_name": user.full_name,
        "phone": user.phone,
        "email": user.email,
        "role": user.role,
        "preferred_lang": user.preferred_lang,
        "city": user.city,
        "avatar_url": user.avatar_url,
        "points": user.points,
        "is_active": user.is_active,
        "is_phone_verified": user.is_phone_verified,
        "created_at": iso(user.created_at),
    }
    if include_profile and profile is not None:
        data["organizer"] = organizer_profile_out(profile)
    return data


def organizer_profile_out(p: OrganizerProfile) -> dict:
    return {
        "id": p.id,
        "user_id": p.user_id,
        "organization_name": L(p.organization_name_fa, p.organization_name_en),
        "contact_phone": p.contact_phone,
        "sheba_iban": p.sheba_iban,
        "bio": p.bio,
        "sample_event_type": p.sample_event_type,
        "custom_commission_rate": p.custom_commission_rate,
        "status": p.status,
        "admin_note": p.admin_note,
        "created_at": iso(p.created_at),
        "reviewed_at": iso(p.reviewed_at),
    }


# ── catalog ──────────────────────────────────────────────────────────────────


def venue_summary(v: Venue, *, events_count: int | None = None) -> dict:
    return {
        "id": v.id,
        "slug": v.slug,
        "name": L(v.name_fa, v.name_en),
        "city": v.city,
        "type": v.type,
        "address": L(v.address_fa, v.address_en),
        "capacity": v.capacity,
        "image": v.image,
        "phone": v.phone,
        "active_events_count": events_count,
    }


def venue_detail(v: Venue) -> dict:
    data = venue_summary(v)
    data.update(
        {
            "about": LL(v.about_fa, v.about_en),
            "amenities": v.amenities or [],
            "gallery": v.gallery or [],
            "map_url": None
            if v.map_lat is None
            else f"https://maps.google.com/?q={v.map_lat},{v.map_lng}",
            "map_lat": v.map_lat,
            "map_lng": v.map_lng,
        }
    )
    return data


def seat_map_out(m: SeatMapTemplate) -> dict:
    return {
        "id": m.id,
        "venue_id": m.venue_id,
        "name": m.name,
        "description": m.description,
        "layout": m.layout or {},
        "is_active": m.is_active,
        "created_at": iso(m.created_at),
        "updated_at": iso(m.updated_at),
    }


def artist_summary(a: Artist) -> dict:
    return {
        "id": a.id,
        "slug": a.slug,
        "name": L(a.name_fa, a.name_en),
        "role": L(a.role_fa, a.role_en),
        "image": a.image,
        "followers": a.followers,
        "city": a.city,
        "verified": a.verified,
    }


def artist_detail(a: Artist) -> dict:
    data = artist_summary(a)
    data.update(
        {
            "bio": LL(a.bio_fa, a.bio_en),
            "genres": LL(a.genres_fa, a.genres_en),
            "gallery": a.gallery or [],
        }
    )
    return data


# ── events ───────────────────────────────────────────────────────────────────


def tier_out(t: TicketTier) -> dict:
    return {
        "id": t.id,
        "code": t.code,
        "color": t.color,
        "name": L(t.name_fa, t.name_en),
        "description": L(t.description_fa, t.description_en),
        "price_toman": t.price_toman,
        "capacity": t.capacity,
        "perks": LL(t.perks_fa, t.perks_en),
    }


def showtime_out(st) -> dict:
    inventory = [
        {
            "tier_id": i.tier_id,
            "capacity": i.capacity,
            "sold": i.sold_count,
            "remaining": max(i.capacity - i.sold_count, 0),
        }
        for i in getattr(st, "inventory", [])
    ]
    return {
        "id": st.id,
        "start_at": iso(st.start_at),
        "label": L(st.label_fa, st.label_en),
        "hall": st.hall,
        "is_active": st.is_active,
        "inventory": inventory,
    }


def _organizer_display(ev: Event) -> dict:
    organizer = getattr(ev, "organizer", None)
    if organizer is None:
        return L("", "")
    profile = getattr(organizer, "organizer_profile", None)
    if profile and (profile.organization_name_fa or profile.organization_name_en):
        return L(profile.organization_name_fa, profile.organization_name_en)
    return L(organizer.full_name, organizer.full_name)


def _availability(ev: Event) -> dict:
    total = 0
    sold = 0
    for st in getattr(ev, "showtimes", []):
        for inv in getattr(st, "inventory", []) or []:
            total += inv.capacity
            sold += inv.sold_count
    remaining = max(total - sold, 0)
    return {
        "total": total,
        "sold": sold,
        "remaining": remaining,
        "is_sold_out": total > 0 and remaining == 0,
    }


def event_summary(ev: Event) -> dict:
    tiers = list(getattr(ev, "tiers", []) or [])
    starting_price = min((t.price_toman for t in tiers), default=0)
    availability = _availability(ev)
    return {
        "id": ev.id,
        "slug": ev.slug,
        "title": L(ev.title_fa, ev.title_en),
        "subtitle": L(ev.subtitle_fa, ev.subtitle_en),
        "category": ev.category,
        "city": ev.city,
        "mode": ev.seating_mode,
        "status": ev.status,
        "approval_status": ev.approval_status,
        "image": ev.image,
        "banner": ev.banner,
        "rating": _float(ev.rating),
        "review_count": ev.review_count,
        "date": iso(ev.start_date),
        "end_date": iso(ev.end_date),
        "organizer": _organizer_display(ev),
        "venue": {
            "id": ev.venue.id,
            "slug": ev.venue.slug,
            "name": L(ev.venue.name_fa, ev.venue.name_en),
            "city": ev.venue.city,
        }
        if getattr(ev, "venue", None)
        else None,
        "artists": [artist_summary(a) for a in getattr(ev, "artists", []) or []],
        "starting_price_toman": starting_price,
        "availability": availability,
        "tiers": [tier_out(t) for t in tiers],
        "showtimes": [showtime_out(st) for st in getattr(ev, "showtimes", []) or []],
        "trending": ev.trending,
        "featured": ev.featured,
        "premium": ev.premium,
        "tags": LL(ev.tags_fa, ev.tags_en),
    }


def event_detail(ev: Event) -> dict:
    data = event_summary(ev)
    data.update(
        {
            "description": LL(ev.description_fa, ev.description_en),
            "trailer_url": ev.trailer_url,
            "duration": ev.duration,
            "age_rating": ev.age_rating,
            "language": L(ev.language_fa, ev.language_en),
            "genre": L(ev.genre_fa, ev.genre_en),
            "gallery": ev.gallery or [],
            "organizer_id": ev.organizer_id,
            "venue_id": ev.venue_id,
            "seat_map_id": ev.seat_map_id,
        }
    )
    return data


# ── booking / orders ─────────────────────────────────────────────────────────


def reservation_out(r: Reservation) -> dict:
    items = []
    for it in getattr(r, "items", []) or []:
        items.append(
            {
                "id": it.id,
                "kind": it.kind,
                "tier_id": it.tier_id,
                "tier_name": L(it.tier.name_fa, it.tier.name_en) if it.tier else None,
                "tier_color": it.tier.color if it.tier else None,
                "seat_instance_id": it.seat_instance_id,
                "seat_label": it.seat_label,
                "quantity": it.quantity,
                "unit_price_toman": it.unit_price_toman,
                "line_total_toman": it.unit_price_toman * it.quantity,
            }
        )
    return {
        "id": r.id,
        "reservation_id": r.code,
        "status": r.status,
        "showtime_id": r.showtime_id,
        "subtotal_toman": r.subtotal_toman,
        "discount_toman": r.discount_toman,
        "service_fee_toman": r.service_fee_toman,
        "total_toman": r.total_toman,
        "promo_code": r.promo_code,
        "items": items,
        "expires_at": iso(r.expires_at),
        "created_at": iso(r.created_at),
    }


def order_out(o: Order, *, include_tickets: bool = True) -> dict:
    event = _rel(o, "event")
    showtime = _rel(o, "showtime")
    venue = _rel(event, "venue") if event else None
    tickets = _rel(o, "tickets", []) or []
    data = {
        "id": o.id,
        "order_id": o.code,
        "status": o.status,
        "user_id": o.user_id,
        "event_id": o.event_id,
        "event_slug": event.slug if event else None,
        "event_title": L(event.title_fa, event.title_en) if event else None,
        "showtime_id": o.showtime_id,
        "date": iso(showtime.start_at) if showtime else None,
        "venue": L(venue.name_fa, venue.name_en) if venue else None,
        "attendee": {
            "full_name": o.attendee_name,
            "phone": o.attendee_phone,
            "email": o.attendee_email,
        },
        "subtotal_toman": o.subtotal_toman,
        "discount_toman": o.discount_toman,
        "service_fee_toman": o.service_fee_toman,
        "total_toman": o.total_toman,
        "total_paid_toman": o.total_toman,
        "promo_code": o.promo_code,
        "commission_rate": o.commission_rate,
        "commission_toman": o.commission_toman,
        "organizer_net_toman": o.organizer_net_toman,
        "payment_method": "shaparak",
        "shaparak_ref_id": o.shaparak_ref_id,
        "ticket_count": len(tickets),
        "gate": o.gate,
        "created_at": iso(o.created_at),
        "paid_at": iso(o.paid_at),
        "refunded_at": iso(o.refunded_at),
        "refund_reason": o.refund_reason,
    }
    if include_tickets:
        data["tickets"] = [ticket_out(t) for t in tickets]
    return data


def ticket_out(t: Ticket) -> dict:
    ev = _rel(t, "event")
    st = _rel(t, "showtime")
    tier = _rel(t, "tier")
    st_event = _rel(st, "event")
    venue = _rel(ev, "venue") or _rel(st_event, "venue")
    return {
        "id": t.id,
        "ticket_code": t.code,
        "order_id": t.order_id,
        "status": t.status,
        "event_id": t.event_id,
        "event_slug": ev.slug if ev else None,
        "event_title": L(ev.title_fa, ev.title_en) if ev else None,
        "event_image": ev.image if ev else None,
        "showtime_id": t.showtime_id,
        "date": iso(st.start_at) if st else None,
        "venue": L(venue.name_fa, venue.name_en) if venue else None,
        "tier_name": L(tier.name_fa, tier.name_en) if tier else None,
        "tier_color": tier.color if tier else None,
        "seat_label": t.seat_label,
        "attendee_name": t.attendee_name,
        "qr_payload": t.qr_payload,
        "is_checked_in": t.checked_in,
        "checked_in_at": iso(t.checked_in_at),
    }


def wallet_tx_out(tx: WalletTransaction) -> dict:
    return {
        "id": tx.id,
        "type": tx.type,
        "direction": tx.direction,
        "amount_toman": tx.amount_toman,
        "gross_toman": tx.gross_toman,
        "commission_toman": tx.commission_toman,
        "net_toman": tx.net_toman,
        "description": tx.description,
        "status": tx.status,
        "order_id": tx.order_id,
        "created_at": iso(tx.created_at),
    }


def payout_out(p: PayoutRequest) -> dict:
    return {
        "id": p.id,
        "code": p.code,
        "organizer_id": p.organizer_id,
        "amount_toman": p.amount_toman,
        "sheba_iban": p.sheba_iban,
        "status": p.status,
        "bank_transfer_receipt_ref": p.bank_transfer_receipt_ref,
        "admin_note": p.admin_note,
        "created_at": iso(p.created_at),
        "processed_at": iso(p.processed_at),
    }


def promo_out(p: PromoCode) -> dict:
    return {
        "id": p.id,
        "code": p.code,
        "event_id": p.event_id,
        "discount_type": p.discount_type,
        "value": p.value,
        "max_uses": p.max_uses,
        "used_count": p.used_count,
        "minimum_toman": p.minimum_toman,
        "max_discount_toman": p.max_discount_toman,
        "expires_at": iso(p.expires_at),
        "is_active": p.is_active,
    }


def banner_out(b: CmsBanner) -> dict:
    return {
        "id": b.id,
        "title": L(b.title_fa, b.title_en),
        "subtitle": L(b.subtitle_fa, b.subtitle_en),
        "image": b.image,
        "target_url": b.target_url,
        "event_id": b.event_id,
        "badge": L(b.badge_fa, b.badge_en),
        "is_active": b.is_active,
        "sort_order": b.sort_order,
    }


def paginate(items: Iterable, total: int, page: int, limit: int) -> dict:
    total_pages = max((total + limit - 1) // limit, 1) if limit else 1
    return {
        "items": list(items),
        "pagination": {
            "total_count": total,
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
        },
    }
