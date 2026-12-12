"""Aggregations for the organizer & admin dashboards (DB-agnostic)."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import utcnow
from app.models import Event, Order, PayoutRequest, Ticket, TicketTier, User
from app.models.organizer import OrganizerProfile
from app.services.wallet_service import balances


def _range_start(date_range: str | None):
    if not date_range:
        return None
    mapping = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}
    days = mapping.get(date_range)
    if days is None:
        return None
    return utcnow() - timedelta(days=days)


def _gross(order: Order) -> int:
    return max(order.subtotal_toman - order.discount_toman, 0)


def _daily_series(orders: list[Order]) -> list[dict]:
    buckets: dict[str, dict] = {}
    for order in orders:
        key = order.created_at.date().isoformat()
        bucket = buckets.setdefault(key, {"date": key, "value": 0, "tickets": 0})
        bucket["value"] += _gross(order)
        bucket["tickets"] += len(order.tickets or [])
    return [buckets[k] for k in sorted(buckets)]


async def organizer_dashboard(
    session: AsyncSession, organizer: User, date_range: str | None = None
) -> dict:
    start = _range_start(date_range)
    stmt = (
        select(Order)
        .where(Order.organizer_id == organizer.id, Order.status == "paid")
        .options(selectinload(Order.tickets))
    )
    if start is not None:
        stmt = stmt.where(Order.created_at >= start)
    orders = (await session.execute(stmt)).scalars().all()

    gross = sum(_gross(o) for o in orders)
    commission = sum(o.commission_toman for o in orders)
    net = sum(o.organizer_net_toman for o in orders)

    tickets_sold = (
        await session.execute(
            select(func.count(Ticket.id))
            .join(Order, Ticket.order_id == Order.id)
            .where(Order.organizer_id == organizer.id, Order.status == "paid")
        )
    ).scalar_one()

    active_events = (
        await session.execute(
            select(func.count(Event.id)).where(
                Event.organizer_id == organizer.id,
                Event.approval_status == "approved",
                Event.status.in_(["on_sale", "coming_soon"]),
            )
        )
    ).scalar_one()

    pending_events = (
        await session.execute(
            select(func.count(Event.id)).where(
                Event.organizer_id == organizer.id,
                Event.approval_status == "pending",
            )
        )
    ).scalar_one()

    tier_rows = (
        await session.execute(
            select(
                TicketTier.code,
                TicketTier.name_fa,
                TicketTier.name_en,
                TicketTier.color,
                func.count(Ticket.id),
            )
            .join(Ticket, Ticket.tier_id == TicketTier.id)
            .join(Order, Ticket.order_id == Order.id)
            .where(Order.organizer_id == organizer.id, Order.status == "paid")
            .group_by(TicketTier.id)
        )
    ).all()

    wallet = await balances(session, organizer.id)

    return {
        "gross_sales_toman": gross,
        "total_commission_paid_toman": commission,
        "net_sales_toman": net,
        "net_wallet_balance_toman": wallet["available_balance_toman"],
        "pending_payouts_toman": wallet["pending_payouts_toman"],
        "total_tickets_sold": int(tickets_sold),
        "active_events_count": int(active_events),
        "pending_approval_events_count": int(pending_events),
        "average_ticket_toman": round(gross / tickets_sold) if tickets_sold else 0,
        "daily_sales_chart": _daily_series(orders),
        "tier_breakdown": [
            {
                "code": code,
                "name": {"fa": name_fa, "en": name_en},
                "color": color,
                "sold": int(count),
            }
            for code, name_fa, name_en, color, count in tier_rows
        ],
    }


async def organizer_event_analytics(
    session: AsyncSession, event: Event, showtime_id: int | None = None
) -> dict:
    tier_by_id = {t.id: t for t in event.tiers}
    ticket_stmt = (
        select(Ticket)
        .where(Ticket.event_id == event.id, Ticket.status == "valid")
    )
    if showtime_id is not None:
        ticket_stmt = ticket_stmt.where(Ticket.showtime_id == showtime_id)
    tickets = (await session.execute(ticket_stmt)).scalars().all()

    per_tier: dict[int, dict] = {}
    checked_in = 0
    for ticket in tickets:
        tier = tier_by_id.get(ticket.tier_id)
        entry = per_tier.setdefault(
            ticket.tier_id,
            {
                "tier_id": ticket.tier_id,
                "code": tier.code if tier else None,
                "name": {"fa": tier.name_fa, "en": tier.name_en} if tier else None,
                "sold": 0,
                "checked_in": 0,
                "capacity": tier.capacity if tier else 0,
            },
        )
        entry["sold"] += 1
        if ticket.checked_in:
            entry["checked_in"] += 1
            checked_in += 1

    total_capacity = sum(t.capacity for t in event.tiers) or 1
    return {
        "event_id": event.id,
        "event_slug": event.slug,
        "event_title": {"fa": event.title_fa, "en": event.title_en},
        "tickets_sold": len(tickets),
        "checked_in": checked_in,
        "check_in_rate_percent": round((checked_in / len(tickets)) * 100, 1)
        if tickets
        else 0.0,
        "occupancy_percent": round((len(tickets) / total_capacity) * 100, 1),
        "per_tier": list(per_tier.values()),
        "attendees": [
            {
                "ticket_code": t.code,
                "attendee_name": t.attendee_name,
                "tier_id": t.tier_id,
                "seat_label": t.seat_label,
                "checked_in": t.checked_in,
                "checked_in_at": t.checked_in_at.isoformat() + "Z"
                if t.checked_in_at
                else None,
            }
            for t in tickets
        ],
    }


async def admin_dashboard(
    session: AsyncSession, date_range: str | None = None
) -> dict:
    start = _range_start(date_range)
    stmt = select(Order).where(Order.status == "paid")
    if start is not None:
        stmt = stmt.where(Order.created_at >= start)
    orders = (await session.execute(stmt)).scalars().all()

    gmv = sum(o.total_toman for o in orders)
    commission = sum(o.commission_toman for o in orders)
    service_fees = sum(o.service_fee_toman for o in orders)

    pending_organizers = (
        await session.execute(
            select(func.count(OrganizerProfile.id)).where(
                OrganizerProfile.status == "pending"
            )
        )
    ).scalar_one()
    pending_events = (
        await session.execute(
            select(func.count(Event.id)).where(Event.approval_status == "pending")
        )
    ).scalar_one()
    pending_payouts = (
        await session.execute(
            select(func.count(PayoutRequest.id)).where(PayoutRequest.status == "pending")
        )
    ).scalar_one()

    top_rows = (
        await session.execute(
            select(Order.organizer_id, func.sum(Order.total_toman))
            .where(Order.status == "paid")
            .group_by(Order.organizer_id)
            .order_by(func.sum(Order.total_toman).desc())
            .limit(5)
        )
    ).all()
    top_organizers = []
    for organizer_id, total in top_rows:
        organizer = await session.get(User, organizer_id)
        profile = (
            await session.execute(
                select(OrganizerProfile).where(
                    OrganizerProfile.user_id == organizer_id
                )
            )
        ).scalar_one_or_none()
        top_organizers.append(
            {
                "organizer_id": organizer_id,
                "name": {
                    "fa": profile.organization_name_fa if profile else "",
                    "en": profile.organization_name_en if profile else "",
                },
                "full_name": organizer.full_name if organizer else "",
                "total_toman": int(total or 0),
            }
        )

    daily: dict[str, dict] = {}
    for order in orders:
        key = order.created_at.date().isoformat()
        bucket = daily.setdefault(key, {"date": key, "value": 0})
        bucket["value"] += order.total_toman

    return {
        "total_gmv_toman": gmv,
        "total_platform_commission_toman": commission + service_fees,
        "total_commission_toman": commission,
        "total_service_fees_toman": service_fees,
        "orders_count": len(orders),
        "pending_organizer_approvals": int(pending_organizers),
        "pending_event_approvals": int(pending_events),
        "pending_payout_requests": int(pending_payouts),
        "top_organizers": top_organizers,
        "revenue_chart": [daily[k] for k in sorted(daily)],
    }
