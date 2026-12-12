"""Super-admin control center endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import delete, func, select
from sqlalchemy.orm import joinedload, selectinload

from app.api.deps import AdminUser, SessionDep
from app.core.exceptions import bad_request, not_found
from app.core.security import slugify, utcnow
from app.models import (
    CmsBanner,
    Event,
    Order,
    OrganizerProfile,
    PayoutRequest,
    SeatMapTemplate,
    User,
    UserRole,
    Venue,
)
from app.schemas.admin import (
    CmsBannersUpdate,
    CommissionUpdate,
    EventApproval,
    OrganizerApproval,
    PayoutDecision,
    RefundRequest,
    UserRoleUpdate,
)
from app.schemas.catalog import SeatMapCreate, SeatMapUpdate, VenueCreate
from app.serializers import (
    banner_out,
    event_summary,
    order_out,
    organizer_profile_out,
    paginate,
    payout_out,
    seat_map_out,
    user_public,
    venue_summary,
)
from app.services import analytics_service, payment_service, settings_service
from app.services.queries import get_event, get_order
from app.services.wallet_service import record_transaction

router = APIRouter(prefix="/admin", tags=["Admin control center"])


@router.get("/dashboard")
async def dashboard(
    user: AdminUser,
    session: SessionDep,
    date_range: str | None = Query(None, description="7d | 30d | 90d | 1y | all"),
) -> dict:
    return await analytics_service.admin_dashboard(session, date_range)


# ── organizer approvals ──────────────────────────────────────────────────────


@router.get("/approvals/organizers")
async def list_organizer_applications(
    user: AdminUser,
    session: SessionDep,
    status: str | None = None,
) -> dict:
    query = select(OrganizerProfile).options(joinedload(OrganizerProfile.user))
    if status:
        query = query.where(OrganizerProfile.status == status)
    rows = (
        await session.execute(query.order_by(OrganizerProfile.id.desc()))
    ).unique().scalars().all()
    items = []
    for profile in rows:
        data = organizer_profile_out(profile)
        data["user"] = {
            "id": profile.user.id,
            "full_name": profile.user.full_name,
            "email": profile.user.email,
            "phone": profile.user.phone,
        }
        items.append(data)
    return {"items": items, "count": len(items)}


@router.patch("/approvals/organizers/{profile_id}")
async def decide_organizer(
    profile_id: int,
    payload: OrganizerApproval,
    user: AdminUser,
    session: SessionDep,
) -> dict:
    profile = await session.get(OrganizerProfile, profile_id)
    if profile is None:
        raise not_found("Organizer application")
    decision = payload.decision.lower()
    if decision not in {"approve", "reject"}:
        raise bad_request("invalid_decision", "decision must be 'approve' or 'reject'.")
    profile.status = "approved" if decision == "approve" else "rejected"
    profile.admin_note = payload.admin_note
    profile.reviewed_at = utcnow()
    if payload.custom_commission_rate is not None:
        profile.custom_commission_rate = payload.custom_commission_rate
    if decision == "approve":
        account = await session.get(User, profile.user_id)
        if account is not None and account.role == UserRole.customer.value:
            account.role = UserRole.organizer.value
    await session.commit()
    return organizer_profile_out(profile)


# ── event approvals ──────────────────────────────────────────────────────────


@router.get("/approvals/events")
async def list_event_submissions(
    user: AdminUser, session: SessionDep, status: str = "pending"
) -> dict:
    query = select(Event).where(Event.approval_status == status).options(
        joinedload(Event.organizer).joinedload(User.organizer_profile),
        joinedload(Event.venue),
    )
    rows = (
        await session.execute(query.order_by(Event.id.desc()))
    ).unique().scalars().all()
    items = []
    for event in rows:
        data = {
            "id": event.id,
            "slug": event.slug,
            "title": {"fa": event.title_fa, "en": event.title_en},
            "category": event.category,
            "city": event.city,
            "seating_mode": event.seating_mode,
            "approval_status": event.approval_status,
            "image": event.image,
            "start_date": event.start_date.isoformat() + "Z" if event.start_date else None,
            "organizer_name": {
                "fa": event.organizer.organizer_profile.organization_name_fa
                if event.organizer and event.organizer.organizer_profile
                else "",
                "en": event.organizer.organizer_profile.organization_name_en
                if event.organizer and event.organizer.organizer_profile
                else "",
            }
            if getattr(event, "organizer", None)
            else None,
            "venue": {
                "fa": event.venue.name_fa,
                "en": event.venue.name_en,
            }
            if event.venue
            else None,
            "capacity": event.venue.capacity if event.venue else None,
            "description": {
                "fa": (event.description_fa or [""])[0],
                "en": (event.description_en or [""])[0],
            },
            "submitted_at": event.created_at.isoformat() + "Z"
            if event.created_at
            else None,
        }
        items.append(data)
    return {"items": items, "count": len(items)}


@router.patch("/approvals/events/{event_id}")
async def decide_event(
    event_id: int, payload: EventApproval, user: AdminUser, session: SessionDep
) -> dict:
    event = await get_event(session, event_id)
    if event is None:
        raise not_found("Event")
    decision = payload.decision.lower()
    if decision not in {"approve", "reject"}:
        raise bad_request("invalid_decision", "decision must be 'approve' or 'reject'.")
    if decision == "approve":
        event.approval_status = "approved"
        event.status = "on_sale"
        event.rejection_reason = None
    else:
        event.approval_status = "rejected"
        event.rejection_reason = payload.rejection_reason or "rejected"
    await session.commit()
    return event_summary(event)


# ── venues & seat maps ───────────────────────────────────────────────────────


@router.get("/venues")
async def admin_list_venues(user: AdminUser, session: SessionDep) -> dict:
    rows = (await session.execute(select(Venue))).scalars().all()
    return {"items": [venue_summary(v) for v in rows], "count": len(rows)}


@router.post("/venues", status_code=201)
async def create_venue(
    payload: VenueCreate, user: AdminUser, session: SessionDep
) -> dict:
    slug = payload.slug or slugify(payload.name_en or payload.name_fa)
    existing = (
        await session.execute(select(Venue).where(Venue.slug == slug))
    ).scalar_one_or_none()
    if existing is not None:
        slug = f"{slug}-{existing.id + 1}"
    venue = Venue(
        slug=slug,
        name_fa=payload.name_fa,
        name_en=payload.name_en,
        city=payload.city,
        type=payload.type,
        capacity=payload.capacity,
        address_fa=payload.address_fa,
        address_en=payload.address_en,
        image=payload.image,
        gallery=payload.gallery,
        amenities=payload.amenities,
        about_fa=payload.about_fa,
        about_en=payload.about_en,
        map_lat=payload.map_lat,
        map_lng=payload.map_lng,
        phone=payload.phone,
    )
    session.add(venue)
    await session.commit()
    return venue_summary(venue)


@router.get("/seat-maps")
async def list_seat_maps(user: AdminUser, session: SessionDep) -> dict:
    rows = (
        await session.execute(select(SeatMapTemplate).order_by(SeatMapTemplate.id.desc()))
    ).scalars().all()
    return {"items": [seat_map_out(m) for m in rows], "count": len(rows)}


@router.post("/venues/{venue_id}/seat-maps", status_code=201)
async def create_seat_map(
    venue_id: int, payload: SeatMapCreate, user: AdminUser, session: SessionDep
) -> dict:
    venue = await session.get(Venue, venue_id)
    if venue is None:
        raise not_found("Venue")
    template = SeatMapTemplate(
        venue_id=venue_id,
        name=payload.name,
        description=payload.description,
        layout=payload.layout,
    )
    session.add(template)
    await session.commit()
    return seat_map_out(template)


@router.put("/seat-maps/{seat_map_id}")
async def update_seat_map(
    seat_map_id: int, payload: SeatMapUpdate, user: AdminUser, session: SessionDep
) -> dict:
    template = await session.get(SeatMapTemplate, seat_map_id)
    if template is None:
        raise not_found("Seat map")
    if payload.name is not None:
        template.name = payload.name
    if payload.description is not None:
        template.description = payload.description
    if payload.layout is not None:
        template.layout = payload.layout
    if payload.is_active is not None:
        template.is_active = payload.is_active
    await session.commit()
    return seat_map_out(template)


# ── orders & refunds ─────────────────────────────────────────────────────────


@router.get("/orders")
async def list_all_orders(
    user: AdminUser,
    session: SessionDep,
    search: str | None = None,
    status: str | None = None,
    event_id: int | None = None,
    page: int = 1,
    limit: int = Query(20, le=100),
) -> dict:
    query = select(Order)
    if status:
        query = query.where(Order.status == status)
    if event_id:
        query = query.where(Order.event_id == event_id)
    if search:
        term = f"%{search}%"
        query = query.where(
            Order.code.ilike(term)
            | Order.shaparak_ref_id.ilike(term)
            | Order.attendee_phone.ilike(term)
            | Order.attendee_name.ilike(term)
        )
    total = (
        await session.execute(select(func.count()).select_from(query.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            select(Order)
            .where(Order.id.in_(select(query.subquery().c.id)))
            .options(
                joinedload(Order.event).joinedload(Event.venue),
                joinedload(Order.showtime),
                selectinload(Order.tickets),
            )
            .order_by(Order.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).unique().scalars().all()
    return paginate(
        [order_out(o, include_tickets=False) for o in rows], int(total), page, limit
    )


@router.post("/orders/{order_id}/refund")
async def refund_order(
    order_id: int, payload: RefundRequest, user: AdminUser, session: SessionDep
) -> dict:
    order = await get_order(session, order_id)
    if order is None:
        raise not_found("Order")
    await payment_service.refund_order(
        session,
        order,
        reason=payload.refund_reason,
        refund_type=payload.refund_type,
        amount=payload.amount_toman,
    )
    await session.commit()
    refreshed = await get_order(session, order_id)
    return order_out(refreshed)


# ── finance: commissions & payouts ───────────────────────────────────────────


@router.get("/finance/commissions")
async def get_commissions(user: AdminUser, session: SessionDep) -> dict:
    return await settings_service.get_commission_config(session)


@router.put("/finance/commissions")
async def update_commissions(
    payload: CommissionUpdate, user: AdminUser, session: SessionDep
) -> dict:
    return await settings_service.set_commission_config(
        session, payload.global_rate_percent, payload.category_rates
    )


@router.get("/finance/payouts")
async def list_payouts(
    user: AdminUser,
    session: SessionDep,
    status: str | None = None,
) -> dict:
    query = select(PayoutRequest)
    if status:
        query = query.where(PayoutRequest.status == status)
    rows = (
        await session.execute(query.order_by(PayoutRequest.id.desc()))
    ).scalars().all()
    items = []
    for payout in rows:
        data = payout_out(payout)
        organizer = await session.get(User, payout.organizer_id)
        data["organizer_name"] = organizer.full_name if organizer else ""
        items.append(data)
    return {"items": items, "count": len(items)}


@router.patch("/finance/payouts/{payout_id}")
async def decide_payout(
    payout_id: int, payload: PayoutDecision, user: AdminUser, session: SessionDep
) -> dict:
    payout = await session.get(PayoutRequest, payout_id)
    if payout is None:
        raise not_found("Payout request")
    if payload.status not in {"paid", "rejected"}:
        raise bad_request("invalid_status", "status must be 'paid' or 'rejected'.")
    payout.status = payload.status
    payout.bank_transfer_receipt_ref = payload.bank_transfer_receipt_ref
    payout.admin_note = payload.admin_note
    payout.processed_at = utcnow()
    if payload.status == "paid":
        await record_transaction(
            session,
            organizer_id=payout.organizer_id,
            tx_type="payout",
            direction="debit",
            amount=payout.amount_toman,
            description=f"Settlement {payout.code}",
            payout_id=payout.id,
            net=-payout.amount_toman,
        )
    await session.commit()
    return payout_out(payout)


# ── users ────────────────────────────────────────────────────────────────────


@router.get("/users")
async def list_users(
    user: AdminUser,
    session: SessionDep,
    role: str | None = None,
    search: str | None = None,
    page: int = 1,
    limit: int = Query(20, le=100),
) -> dict:
    query = select(User).options(joinedload(User.organizer_profile))
    if role:
        query = query.where(User.role == role)
    if search:
        term = f"%{search}%"
        query = query.where(
            User.full_name.ilike(term)
            | User.email.ilike(term)
            | User.phone.ilike(term)
        )
    total = (
        await session.execute(select(func.count()).select_from(query.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            query.order_by(User.id.desc()).offset((page - 1) * limit).limit(limit)
        )
    ).unique().scalars().all()
    return paginate([user_public(u) for u in rows], int(total), page, limit)


@router.patch("/users/{user_id}/role")
async def update_user_role(
    user_id: int, payload: UserRoleUpdate, user: AdminUser, session: SessionDep
) -> dict:
    account = await session.get(User, user_id, options=[joinedload(User.organizer_profile)])
    if account is None:
        raise not_found("User")
    if payload.role is not None:
        if payload.role not in {r.value for r in UserRole}:
            raise bad_request("invalid_role", "Unknown role.")
        account.role = payload.role
    if payload.is_active is not None:
        account.is_active = payload.is_active
    await session.commit()
    return user_public(account)


# ── CMS banners ──────────────────────────────────────────────────────────────


@router.get("/cms/banners")
async def list_banners(user: AdminUser, session: SessionDep) -> dict:
    rows = (
        await session.execute(
            select(CmsBanner).order_by(CmsBanner.sort_order.asc())
        )
    ).scalars().all()
    return {"items": [banner_out(b) for b in rows], "count": len(rows)}


@router.put("/cms/banners")
async def replace_banners(
    payload: CmsBannersUpdate, user: AdminUser, session: SessionDep
) -> dict:
    await session.execute(delete(CmsBanner))
    created = []
    for index, banner in enumerate(payload.banners):
        row = CmsBanner(
            title_fa=banner.title_fa,
            title_en=banner.title_en,
            subtitle_fa=banner.subtitle_fa,
            subtitle_en=banner.subtitle_en,
            image=banner.image,
            target_url=banner.target_url,
            event_id=banner.event_id,
            badge_fa=banner.badge_fa,
            badge_en=banner.badge_en,
            is_active=banner.is_active,
            sort_order=banner.sort_order or index,
        )
        session.add(row)
        created.append(row)
    await session.commit()
    return {"items": [banner_out(b) for b in created], "count": len(created)}
