"""Organizer / event-creator portal endpoints."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.api.deps import CustomerUser, OrganizerUser, SessionDep
from app.core.exceptions import bad_request, conflict, forbidden, not_found
from app.core.security import hash_password, payout_reference, utcnow
from app.models import (
    Event,
    GateStaffAssignment,
    Order,
    OrganizerProfile,
    PayoutRequest,
    PromoCode,
    Showtime,
    Ticket,
    User,
    UserRole,
    Venue,
    WalletTransaction,
)
from app.schemas.organizer import OrganizerApply, PayoutCreate, PromoCreate, StaffCreate
from app.schemas.event import EventCreate, EventUpdate
from app.serializers import (
    event_detail,
    event_summary,
    paginate,
    payout_out,
    promo_out,
    venue_summary,
    wallet_tx_out,
)
from app.services import analytics_service, event_service
from app.services.queries import event_options, get_event
from app.services.wallet_service import balances

router = APIRouter(prefix="/organizer", tags=["Organizer portal"])


async def _owned_event(session, user: User, event_id: int) -> Event:
    event = await get_event(session, event_id)
    if event is None:
        raise not_found("Event")
    if user.role != UserRole.admin.value and event.organizer_id != user.id:
        raise forbidden("This event belongs to another organizer.")
    return event


@router.post("/apply", status_code=201)
async def apply_organizer(
    payload: OrganizerApply, user: CustomerUser, session: SessionDep
) -> dict:
    existing = (
        await session.execute(
            select(OrganizerProfile).where(OrganizerProfile.user_id == user.id)
        )
    ).scalar_one_or_none()
    if existing is not None and existing.status in {"pending", "approved"}:
        raise conflict(
            "already_applied",
            "You already have an organizer application in progress.",
            status=existing.status,
        )
    if existing is None:
        profile = OrganizerProfile(
            user_id=user.id,
            organization_name_fa=payload.organization_name_fa,
            organization_name_en=payload.organization_name_en,
            contact_phone=payload.contact_phone,
            sheba_iban=payload.sheba_iban,
            bio=payload.bio,
            sample_event_type=payload.sample_event_type,
            status="pending",
        )
        session.add(profile)
    else:
        existing.organization_name_fa = payload.organization_name_fa
        existing.organization_name_en = payload.organization_name_en
        existing.contact_phone = payload.contact_phone
        existing.sheba_iban = payload.sheba_iban
        existing.bio = payload.bio
        existing.sample_event_type = payload.sample_event_type
        existing.status = "pending"
        existing.admin_note = None
        profile = existing
    await session.commit()
    return {
        "application_id": profile.id,
        "status": "pending_approval",
        "message": "application_submitted",
    }


@router.get("/dashboard")
async def dashboard(
    user: OrganizerUser,
    session: SessionDep,
    date_range: str | None = Query(None, description="7d | 30d | 90d | 1y | all"),
) -> dict:
    return await analytics_service.organizer_dashboard(session, user, date_range)


@router.get("/events")
async def list_my_events(
    user: OrganizerUser,
    session: SessionDep,
    status: str | None = Query(None, description="draft|pending|approved|rejected|live|ended"),
    page: int = 1,
    limit: int = Query(20, le=60),
) -> dict:
    query = select(Event).options(*event_options())
    if user.role != UserRole.admin.value:
        query = query.where(Event.organizer_id == user.id)

    if status in {"draft", "pending", "approved", "rejected"}:
        query = query.where(Event.approval_status == status)
    elif status == "live":
        query = query.where(
            Event.approval_status == "approved",
            Event.status.in_(["on_sale", "coming_soon"]),
        )
    elif status == "ended":
        query = query.where(Event.status == "past")

    total = (
        await session.execute(select(func.count()).select_from(query.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            query.order_by(Event.id.desc()).offset((page - 1) * limit).limit(limit)
        )
    ).unique().scalars().all()

    items = []
    for event in rows:
        data = event_summary(event)
        sold = (
            await session.execute(
                select(func.count(Ticket.id))
                .join(Order, Ticket.order_id == Order.id)
                .where(Ticket.event_id == event.id, Order.status == "paid")
            )
        ).scalar_one()
        gross = (
            await session.execute(
                select(func.coalesce(func.sum(Order.total_toman), 0)).where(
                    Order.event_id == event.id, Order.status == "paid"
                )
            )
        ).scalar_one()
        data.update(
            {
                "sold": int(sold),
                "gross_toman": int(gross),
                "tiers_count": len(event.tiers),
            }
        )
        items.append(data)
    return paginate(items, int(total), page, limit)


@router.post("/events", status_code=201)
async def create_event(
    payload: EventCreate, user: OrganizerUser, session: SessionDep
) -> dict:
    event = await event_service.create_event(session, user, payload)
    refreshed = await get_event(session, event.id)
    return event_detail(refreshed)


@router.get("/events/{event_id}")
async def get_event_detail(
    event_id: int, user: OrganizerUser, session: SessionDep
) -> dict:
    event = await _owned_event(session, user, event_id)
    return event_detail(event)


@router.put("/events/{event_id}")
async def update_event(
    event_id: int, payload: EventUpdate, user: OrganizerUser, session: SessionDep
) -> dict:
    event = await _owned_event(session, user, event_id)
    await event_service.update_event(session, event, payload)
    refreshed = await get_event(session, event.id)
    return event_detail(refreshed)


@router.post("/events/{event_id}/submit")
async def submit_event(
    event_id: int, user: OrganizerUser, session: SessionDep
) -> dict:
    event = await _owned_event(session, user, event_id)
    if not event.tiers or not event.showtimes:
        raise bad_request(
            "incomplete_event", "Add tiers and at least one showtime before submitting."
        )
    event.approval_status = "pending"
    event.rejection_reason = None
    await session.commit()
    return {"event_id": event.id, "approval_status": event.approval_status}


@router.get("/events/{event_id}/analytics")
async def event_analytics(
    event_id: int,
    user: OrganizerUser,
    session: SessionDep,
    showtime_id: int | None = None,
) -> dict:
    event = await _owned_event(session, user, event_id)
    return await analytics_service.organizer_event_analytics(
        session, event, showtime_id
    )


@router.get("/events/{event_id}/attendees/export")
async def export_attendees(
    event_id: int, user: OrganizerUser, session: SessionDep, format: str = "csv"
) -> StreamingResponse:
    event = await _owned_event(session, user, event_id)
    tickets = (
        await session.execute(
            select(Ticket)
            .where(Ticket.event_id == event.id)
            .options(joinedload(Ticket.tier))
            .order_by(Ticket.id.asc())
        )
    ).unique().scalars().all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["ticket_code", "attendee_name", "tier", "seat", "status", "checked_in"]
    )
    for ticket in tickets:
        writer.writerow(
            [
                ticket.code,
                ticket.attendee_name,
                ticket.tier.code if ticket.tier else "",
                ticket.seat_label or "",
                ticket.status,
                "yes" if ticket.checked_in else "no",
            ]
        )
    buffer.seek(0)
    filename = f"attendees-{event.slug}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/promotions", status_code=201)
async def create_promotion(
    payload: PromoCreate, user: OrganizerUser, session: SessionDep
) -> dict:
    code = payload.code.strip().upper()
    existing = (
        await session.execute(select(PromoCode).where(func.upper(PromoCode.code) == code))
    ).scalar_one_or_none()
    if existing is not None:
        raise conflict("promo_exists", "A promo code with this name already exists.")
    promo = PromoCode(
        organizer_id=user.id,
        event_id=payload.event_id,
        code=code,
        discount_type=payload.discount_type,
        value=payload.value,
        max_uses=payload.max_uses,
        minimum_toman=payload.minimum_toman,
        max_discount_toman=payload.max_discount_toman,
        expires_at=payload.expires_at,
        is_active=True,
    )
    session.add(promo)
    await session.commit()
    return promo_out(promo)


@router.get("/promotions")
async def list_promotions(user: OrganizerUser, session: SessionDep) -> dict:
    rows = (
        await session.execute(
            select(PromoCode)
            .where(PromoCode.organizer_id == user.id)
            .order_by(PromoCode.id.desc())
        )
    ).scalars().all()
    return {"items": [promo_out(p) for p in rows], "count": len(rows)}


@router.get("/finance/wallet")
async def wallet(
    user: OrganizerUser, session: SessionDep, page: int = 1, limit: int = Query(20, le=100)
) -> dict:
    summary = await balances(session, user.id)
    total = (
        await session.execute(
            select(func.count(WalletTransaction.id)).where(
                WalletTransaction.organizer_id == user.id
            )
        )
    ).scalar_one()
    rows = (
        await session.execute(
            select(WalletTransaction)
            .where(WalletTransaction.organizer_id == user.id)
            .order_by(WalletTransaction.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).scalars().all()
    summary["ledger_transactions"] = [wallet_tx_out(t) for t in rows]
    summary["pagination"] = {
        "total_count": int(total),
        "page": page,
        "limit": limit,
        "total_pages": max((int(total) + limit - 1) // limit, 1),
    }
    return summary


@router.post("/finance/payouts", status_code=201)
async def request_payout(
    payload: PayoutCreate, user: OrganizerUser, session: SessionDep
) -> dict:
    wallet_summary = await balances(session, user.id)
    available = wallet_summary["available_balance_toman"] - wallet_summary[
        "pending_payouts_toman"
    ]
    if payload.amount_toman > available:
        raise bad_request(
            "insufficient_balance",
            "The requested amount exceeds your available balance.",
            available_toman=max(available, 0),
        )
    profile = (
        await session.execute(
            select(OrganizerProfile).where(OrganizerProfile.user_id == user.id)
        )
    ).scalar_one_or_none()
    sheba = payload.sheba_iban or (profile.sheba_iban if profile else None)
    if not sheba:
        raise bad_request("missing_sheba", "A Sheba (IBAN) number is required.")
    payout = PayoutRequest(
        code=payout_reference(),
        organizer_id=user.id,
        amount_toman=payload.amount_toman,
        sheba_iban=sheba,
        status="pending",
    )
    session.add(payout)
    await session.commit()
    return payout_out(payout)


@router.get("/finance/payouts")
async def list_payouts(user: OrganizerUser, session: SessionDep) -> dict:
    rows = (
        await session.execute(
            select(PayoutRequest)
            .where(PayoutRequest.organizer_id == user.id)
            .order_by(PayoutRequest.id.desc())
        )
    ).scalars().all()
    return {"items": [payout_out(p) for p in rows], "count": len(rows)}


@router.post("/staff", status_code=201)
async def create_staff(
    payload: StaffCreate, user: OrganizerUser, session: SessionDep
) -> dict:
    existing = (
        await session.execute(select(User).where(User.phone == payload.phone_number))
    ).scalar_one_or_none()
    if existing is not None:
        # Promote an existing account to gate staff.
        existing.role = UserRole.gate_staff.value
        staff = existing
    else:
        staff = User(
            full_name=payload.full_name,
            phone=payload.phone_number,
            role=UserRole.gate_staff.value,
            hashed_password=hash_password(payload.password or "1234"),
            is_phone_verified=True,
        )
        session.add(staff)
    await session.flush()

    for event_id in payload.assigned_event_ids:
        session.add(
            GateStaffAssignment(
                staff_id=staff.id, event_id=event_id, created_by_id=user.id
            )
        )
    await session.commit()
    return {
        "staff_id": staff.id,
        "full_name": staff.full_name,
        "phone": staff.phone,
        "role": staff.role,
        "assigned_event_ids": payload.assigned_event_ids,
    }


@router.get("/staff")
async def list_staff(user: OrganizerUser, session: SessionDep) -> dict:
    assignments = (
        await session.execute(
            select(GateStaffAssignment).where(GateStaffAssignment.created_by_id == user.id)
        )
    ).scalars().all()
    by_staff: dict[int, dict] = {}
    for assignment in assignments:
        staff = await session.get(User, assignment.staff_id)
        entry = by_staff.setdefault(
            assignment.staff_id,
            {
                "staff_id": assignment.staff_id,
                "full_name": staff.full_name if staff else "",
                "phone": staff.phone if staff else "",
                "assigned_event_ids": [],
            },
        )
        entry["assigned_event_ids"].append(assignment.event_id)
    return {"items": list(by_staff.values()), "count": len(by_staff)}


@router.get("/venues")
async def list_venues_for_wizard(session: SessionDep, user: OrganizerUser) -> dict:
    venues = (await session.execute(select(Venue))).scalars().all()
    return {"items": [venue_summary(v) for v in venues], "count": len(venues)}
