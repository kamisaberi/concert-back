"""QR gate check-in scanner endpoints."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.api.deps import ScannerUser, SessionDep
from app.core.exceptions import not_found
from app.core.i18n import pick
from app.core.security import utcnow
from app.models import (
    Event,
    GateStaffAssignment,
    Order,
    Showtime,
    ShowtimeTier,
    Ticket,
    User,
    UserRole,
)
from app.schemas.scanner import ScanValidate

router = APIRouter(prefix="/scanner", tags=["Gate scanner"])


async def _visible_showtimes(session, user: User):
    now = utcnow()
    window_start = now - timedelta(hours=8)
    window_end = now + timedelta(hours=48)
    query = (
        select(Showtime)
        .join(Event, Showtime.event_id == Event.id)
        .where(Showtime.start_at >= window_start, Showtime.start_at <= window_end)
        .options(
            joinedload(Showtime.event).joinedload(Event.venue),
            joinedload(Showtime.event).joinedload(Event.organizer),
        )
        .order_by(Showtime.start_at.asc())
    )
    if user.role == UserRole.gate_staff.value:
        assigned = select(GateStaffAssignment.event_id).where(
            GateStaffAssignment.staff_id == user.id,
            GateStaffAssignment.is_active.is_(True),
        )
        query = query.where(Showtime.event_id.in_(assigned))
    elif user.role == UserRole.organizer.value:
        query = query.where(Event.organizer_id == user.id)
    return (await session.execute(query)).unique().scalars().all()


async def _headcount(session, showtime_id: int) -> dict:
    sold = (
        await session.execute(
            select(func.count(Ticket.id)).where(
                Ticket.showtime_id == showtime_id, Ticket.status == "valid"
            )
        )
    ).scalar_one()
    checked_in = (
        await session.execute(
            select(func.count(Ticket.id)).where(
                Ticket.showtime_id == showtime_id,
                Ticket.status == "valid",
                Ticket.checked_in.is_(True),
            )
        )
    ).scalar_one()
    capacity = (
        await session.execute(
            select(func.coalesce(func.sum(ShowtimeTier.capacity), 0)).where(
                ShowtimeTier.showtime_id == showtime_id
            )
        )
    ).scalar_one()
    return {
        "total_sold": int(sold),
        "checked_in_count": int(checked_in),
        "capacity": int(capacity),
    }


@router.get("/showtimes")
async def scanner_showtimes(user: ScannerUser, session: SessionDep) -> dict:
    showtimes = await _visible_showtimes(session, user)
    items = []
    for showtime in showtimes:
        event = showtime.event
        counts = await _headcount(session, showtime.id)
        items.append(
            {
                "showtime_id": showtime.id,
                "event_id": event.id,
                "event_title": {"fa": event.title_fa, "en": event.title_en},
                "venue": {
                    "fa": event.venue.name_fa,
                    "en": event.venue.name_en,
                }
                if event.venue
                else None,
                "start_at": showtime.start_at.isoformat() + "Z",
                "hall": showtime.hall,
                **counts,
            }
        )
    return {"items": items, "count": len(items)}


@router.post("/validate")
async def validate_scan(
    payload: ScanValidate, user: ScannerUser, session: SessionDep
) -> dict:
    if not payload.qr_payload and not payload.ticket_code:
        return {"scan_result": "INVALID", "message": "no_ticket_provided"}

    showtime = (
        await session.execute(
            select(Showtime)
            .where(Showtime.id == payload.showtime_id)
            .options(joinedload(Showtime.event).joinedload(Event.venue))
        )
    ).unique().scalar_one_or_none()
    if showtime is None:
        raise not_found("Showtime")

    ticket = None
    if payload.qr_payload:
        ticket = (
            await session.execute(
                select(Ticket)
                .where(Ticket.qr_payload == payload.qr_payload)
                .options(joinedload(Ticket.tier))
            )
        ).unique().scalar_one_or_none()
        # also try parsing the ticket code out of the payload
        if ticket is None and "|" in payload.qr_payload:
            parts = payload.qr_payload.split("|")
            if len(parts) >= 2:
                ticket = (
                    await session.execute(
                        select(Ticket)
                        .where(Ticket.code == parts[1])
                        .options(joinedload(Ticket.tier))
                    )
                ).unique().scalar_one_or_none()
    if ticket is None and payload.ticket_code:
        ticket = (
            await session.execute(
                select(Ticket)
                .where(Ticket.code == payload.ticket_code)
                .options(joinedload(Ticket.tier))
            )
        ).unique().scalar_one_or_none()

    if ticket is None:
        return {"scan_result": "INVALID", "message": "ticket_not_found"}

    if ticket.status != "valid":
        return {
            "scan_result": "INVALID",
            "message": "ticket_not_valid",
            "ticket_status": ticket.status,
        }

    if ticket.showtime_id != showtime.id:
        return {
            "scan_result": "WRONG_SHOWTIME",
            "message": "ticket_belongs_to_another_showtime",
        }

    order = await session.get(Order, ticket.order_id)
    tier_name = (
        pick({"fa": ticket.tier.name_fa, "en": ticket.tier.name_en}, "fa")
        if ticket.tier
        else None
    )

    if ticket.checked_in:
        counts = await _headcount(session, showtime.id)
        return {
            "scan_result": "ALREADY_SCANNED",
            "ticket_code": ticket.code,
            "ticket_tier": tier_name,
            "seat_label": ticket.seat_label,
            "attendee_name": ticket.attendee_name,
            "previous_scan_time": ticket.checked_in_at.isoformat() + "Z"
            if ticket.checked_in_at
            else None,
            **counts,
        }

    ticket.checked_in = True
    ticket.checked_in_at = utcnow()
    ticket.checked_in_by = user.id
    await session.commit()

    counts = await _headcount(session, showtime.id)
    return {
        "scan_result": "VALID",
        "ticket_code": ticket.code,
        "ticket_tier": tier_name,
        "seat_label": ticket.seat_label,
        "attendee_name": ticket.attendee_name,
        "gate": order.gate if order else None,
        **counts,
    }
