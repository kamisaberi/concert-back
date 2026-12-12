"""Seat/tier availability and the atomic 10-minute reservation engine."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import bad_request, conflict, not_found
from app.core.security import reservation_code, utcnow
from app.models import (
    Event,
    PromoCode,
    Reservation,
    ReservationItem,
    SeatInstance,
    Showtime,
    TicketTier,
    User,
)
from app.services.pricing import evaluate_promo, totals_for
from app.services.queries import get_reservation, get_showtime

# ── availability ─────────────────────────────────────────────────────────────


async def locked_qty_by_tier(session: AsyncSession, showtime_id: int) -> dict[int, int]:
    rows = (
        await session.execute(
            select(
                ReservationItem.tier_id,
                func.coalesce(func.sum(ReservationItem.quantity), 0),
            )
            .join(Reservation, ReservationItem.reservation_id == Reservation.id)
            .where(
                Reservation.showtime_id == showtime_id,
                Reservation.status == "active",
                ReservationItem.kind == "tier",
            )
            .group_by(ReservationItem.tier_id)
        )
    ).all()
    return {int(tid): int(qty) for tid, qty in rows}


def _layout_for(showtime: Showtime) -> dict:
    event: Event = showtime.event
    grouped: dict[str, list] = {}
    order: list[str] = []
    for seat in sorted(showtime.seats, key=lambda s: (s.row_label, s.seat_number)):
        if seat.row_label not in grouped:
            grouped[seat.row_label] = []
            order.append(seat.row_label)
        grouped[seat.row_label].append(
            {
                "id": seat.id,
                "seat_id": seat.id,
                "row": seat.row_label,
                "number": seat.seat_number,
                "tier_id": seat.tier_id,
                "section": seat.section,
                "status": seat.status,
                "accessible": seat.accessible,
                "price_toman": seat.price_toman,
            }
        )
    stage_label = "screen" if event.category == "cinema" else "stage"
    return {
        "stage_label": stage_label,
        "rows": [{"label": label, "seats": grouped[label]} for label in order],
    }


async def availability(session: AsyncSession, showtime: Showtime) -> dict:
    event: Event = showtime.event
    locked = await locked_qty_by_tier(session, showtime.id)
    tier_by_id = {t.id: t for t in event.tiers}
    inventory_by_tier = {i.tier_id: i for i in showtime.inventory}

    tiers = []
    for tier in event.tiers:
        inv = inventory_by_tier.get(tier.id)
        capacity = inv.capacity if inv else tier.capacity
        sold = inv.sold_count if inv else 0
        locked_qty = locked.get(tier.id, 0)
        tiers.append(
            {
                "id": tier.id,
                "code": tier.code,
                "color": tier.color,
                "name": {"fa": tier.name_fa, "en": tier.name_en},
                "price_toman": tier.price_toman,
                "capacity": capacity,
                "sold": sold,
                "locked": locked_qty,
                "remaining": max(capacity - sold - locked_qty, 0),
            }
        )

    seats = [
        {
            "seat_id": s.id,
            "row": s.row_label,
            "number": s.seat_number,
            "section": s.section,
            "tier_id": s.tier_id,
            "tier_code": tier_by_id[s.tier_id].code if s.tier_id in tier_by_id else None,
            "status": s.status,
            "accessible": s.accessible,
            "price_toman": s.price_toman,
        }
        for s in showtime.seats
    ]

    return {
        "showtime_id": showtime.id,
        "event_id": event.id,
        "event_slug": event.slug,
        "seating_mode": event.seating_mode,
        "stage_label": "screen" if event.category == "cinema" else "stage",
        "seat_map_layout": _layout_for(showtime),
        "tiers": tiers,
        "seats": seats,
        "server_time": utcnow().isoformat() + "Z",
    }


# ── reservation lifecycle ────────────────────────────────────────────────────


def remaining_seconds(reservation: Reservation) -> int:
    delta = (reservation.expires_at - utcnow()).total_seconds()
    return max(int(delta), 0)


async def create_reservation(
    session: AsyncSession,
    user: User,
    showtime_id: int,
    seat_ids: list[int],
    tier_quantities: list[tuple[int, int]],
) -> Reservation:
    showtime = await get_showtime(session, showtime_id)
    if showtime is None:
        raise not_found("Showtime")
    event: Event = showtime.event
    if event.approval_status != "approved":
        raise conflict("event_unavailable", "This event is not open for booking yet.")
    if not seat_ids and not tier_quantities:
        raise bad_request("empty_selection", "Select at least one seat or ticket tier.")

    tiers_by_id: dict[int, TicketTier] = {t.id: t for t in event.tiers}
    expires_at = utcnow() + timedelta(seconds=settings.reservation_ttl_seconds)
    reservation = Reservation(
        code=reservation_code(),
        user_id=user.id,
        showtime_id=showtime.id,
        status="active",
        expires_at=expires_at,
    )
    session.add(reservation)
    await session.flush()

    subtotal = 0

    # ── seated picks (atomic row-level locking) ──────────────────────────────
    unique_seat_ids = list(dict.fromkeys(seat_ids))
    if unique_seat_ids:
        seats = (
            await session.execute(
                select(SeatInstance).where(
                    SeatInstance.id.in_(unique_seat_ids),
                    SeatInstance.showtime_id == showtime.id,
                )
            )
        ).scalars().all()
        if len(seats) != len(unique_seat_ids):
            raise bad_request("invalid_seats", "One or more seats are invalid.")

        result = await session.execute(
            update(SeatInstance)
            .where(
                SeatInstance.id.in_(unique_seat_ids),
                SeatInstance.showtime_id == showtime.id,
                SeatInstance.status == "available",
            )
            .values(status="locked", locked_by_reservation_id=reservation.id)
        )
        if result.rowcount != len(unique_seat_ids):
            await session.rollback()
            raise conflict(
                "seat_taken",
                "One or more selected seats were just taken. Please pick again.",
            )

        for seat in seats:
            tier = tiers_by_id.get(seat.tier_id)
            price = seat.price_toman or (tier.price_toman if tier else 0)
            session.add(
                ReservationItem(
                    reservation_id=reservation.id,
                    kind="seat",
                    tier_id=seat.tier_id,
                    seat_instance_id=seat.id,
                    quantity=1,
                    unit_price_toman=price,
                    seat_label=seat.label,
                )
            )
            subtotal += price

    # ── non-seated / hybrid tier picks ───────────────────────────────────────
    requested: dict[int, int] = {}
    for tier_id, qty in tier_quantities:
        requested[tier_id] = requested.get(tier_id, 0) + qty
    locked_map = await locked_qty_by_tier(session, showtime.id)
    inventory_map = {i.tier_id: i for i in showtime.inventory}

    for tier_id, qty in requested.items():
        tier = tiers_by_id.get(tier_id)
        if tier is None:
            raise bad_request("invalid_tier", f"Unknown tier #{tier_id}.")
        inv = inventory_map.get(tier_id)
        capacity = inv.capacity if inv else tier.capacity
        sold = inv.sold_count if inv else 0
        remaining = capacity - sold - locked_map.get(tier_id, 0)
        if qty > remaining:
            raise conflict(
                "insufficient_inventory",
                "Not enough tickets remain in this tier.",
                tier_id=tier_id,
                remaining=max(remaining, 0),
            )
        session.add(
            ReservationItem(
                reservation_id=reservation.id,
                kind="tier",
                tier_id=tier_id,
                quantity=qty,
                unit_price_toman=tier.price_toman,
            )
        )
        subtotal += tier.price_toman * qty

    totals = totals_for(subtotal, 0)
    reservation.subtotal_toman = totals["subtotal_toman"]
    reservation.discount_toman = totals["discount_toman"]
    reservation.service_fee_toman = totals["service_fee_toman"]
    reservation.total_toman = totals["total_toman"]

    await session.commit()
    return await get_reservation(session, reservation.id)


async def release_reservation(session: AsyncSession, reservation: Reservation) -> None:
    if reservation.status != "active":
        return
    await session.execute(
        update(SeatInstance)
        .where(SeatInstance.locked_by_reservation_id == reservation.id)
        .values(status="available", locked_by_reservation_id=None)
    )
    reservation.status = "released"
    await session.flush()


async def expire_stale_reservations(session: AsyncSession) -> int:
    stale = (
        await session.execute(
            select(Reservation).where(
                Reservation.status == "active",
                Reservation.expires_at < utcnow(),
            )
        )
    ).scalars().all()
    count = 0
    for reservation in stale:
        await session.execute(
            update(SeatInstance)
            .where(SeatInstance.locked_by_reservation_id == reservation.id)
            .values(status="available", locked_by_reservation_id=None)
        )
        reservation.status = "expired"
        count += 1
    if count:
        await session.commit()
    return count


async def apply_promo(
    session: AsyncSession, reservation: Reservation, code: str
) -> dict:
    normalized = code.strip().upper()
    promo = (
        await session.execute(
            select(PromoCode).where(func.upper(PromoCode.code) == normalized)
        )
    ).scalar_one_or_none()
    valid, discount, message = evaluate_promo(promo, reservation.subtotal_toman)
    if not valid:
        return {
            "is_valid": False,
            "discount_amount_toman": 0,
            "new_final_amount_toman": reservation.total_toman,
            "message": message,
        }
    totals = totals_for(reservation.subtotal_toman, discount)
    reservation.discount_toman = totals["discount_toman"]
    reservation.service_fee_toman = totals["service_fee_toman"]
    reservation.total_toman = totals["total_toman"]
    reservation.promo_code = promo.code  # type: ignore[union-attr]
    await session.flush()
    return {
        "is_valid": True,
        "discount_amount_toman": totals["discount_toman"],
        "new_final_amount_toman": totals["total_toman"],
        "message": "ok",
    }


async def clear_promo(session: AsyncSession, reservation: Reservation) -> dict:
    totals = totals_for(reservation.subtotal_toman, 0)
    reservation.discount_toman = 0
    reservation.service_fee_toman = totals["service_fee_toman"]
    reservation.total_toman = totals["total_toman"]
    reservation.promo_code = None
    await session.flush()
    return {
        "promo_code": None,
        "discount_toman": 0,
        "total_toman": totals["total_toman"],
    }
