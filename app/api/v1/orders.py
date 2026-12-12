"""Customer orders, e-tickets and PDF download."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.api.deps import CurrentUser, SessionDep
from app.core.exceptions import forbidden, not_found
from app.core.i18n import pick, resolve_lang
from app.models import Event, Order, Showtime, Ticket
from app.serializers import order_out, paginate, ticket_out
from app.services.pdf_service import build_ticket_pdf
from app.services.qr_service import qr_png
from app.services.queries import get_order, order_options

router = APIRouter(tags=["Orders & e-tickets"])


@router.get("/orders/me")
async def my_orders(
    session: SessionDep,
    user: CurrentUser,
    status: str | None = None,
    page: int = 1,
    limit: int = Query(12, le=60),
) -> dict:
    query = select(Order).where(Order.user_id == user.id)
    if status:
        query = query.where(Order.status == status)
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


@router.get("/orders/me/{order_id}")
async def my_order_detail(order_id: int, user: CurrentUser, session: SessionDep) -> dict:
    order = await get_order(session, order_id)
    if order is None:
        raise not_found("Order")
    if order.user_id != user.id:
        raise forbidden("This order belongs to another account.")
    return order_out(order)


@router.get("/orders/me/by-code/{code}")
async def my_order_by_code(code: str, user: CurrentUser, session: SessionDep) -> dict:
    order = (
        await session.execute(
            select(Order)
            .where(Order.code == code, Order.user_id == user.id)
            .options(*order_options())
        )
    ).unique().scalar_one_or_none()
    if order is None:
        raise not_found("Order")
    return order_out(order)


def _ticket_options():
    return [
        joinedload(Ticket.event).joinedload(Event.venue),
        joinedload(Ticket.tier),
        joinedload(Ticket.showtime).joinedload(Showtime.event).joinedload(Event.venue),
    ]


@router.get("/tickets/me")
async def my_tickets(
    session: SessionDep,
    user: CurrentUser,
    filter: str = Query("all", pattern="^(all|upcoming|past)$"),
) -> dict:
    query = (
        select(Ticket)
        .join(Order, Ticket.order_id == Order.id)
        .where(Order.user_id == user.id, Ticket.status == "valid")
        .options(*_ticket_options())
    )
    now = datetime.utcnow()
    if filter == "upcoming":
        query = query.where(Ticket.showtime.has(Showtime.start_at >= now))
    elif filter == "past":
        query = query.where(Ticket.showtime.has(Showtime.start_at < now))
    rows = (
        await session.execute(query.order_by(Ticket.id.desc()))
    ).unique().scalars().all()
    return {"items": [ticket_out(t) for t in rows], "count": len(rows)}


@router.get("/tickets/{ticket_id}/pdf")
async def ticket_pdf(
    ticket_id: int, session: SessionDep, user: CurrentUser, lang: str | None = None
) -> Response:
    ticket = (
        await session.execute(
            select(Ticket).where(Ticket.id == ticket_id).options(*_ticket_options())
        )
    ).unique().scalar_one_or_none()
    if ticket is None:
        raise not_found("Ticket")

    order = await session.get(Order, ticket.order_id)
    if order is None or order.user_id != user.id:
        raise forbidden("This ticket belongs to another account.")

    active_lang = resolve_lang(None, lang)
    event = ticket.event
    showtime = ticket.showtime
    start = showtime.start_at if showtime else None
    fields = {
        "event_title": pick({"fa": event.title_fa, "en": event.title_en}, active_lang),
        "ticket_code": ticket.code,
        "tier_name": pick(
            {"fa": ticket.tier.name_fa, "en": ticket.tier.name_en}, active_lang
        )
        if ticket.tier
        else "",
        "seat_label": ticket.seat_label,
        "date": start.strftime("%Y-%m-%d") if start else "",
        "time": start.strftime("%H:%M") if start else "",
        "venue": pick(
            {"fa": event.venue.name_fa, "en": event.venue.name_en}, active_lang
        )
        if event.venue
        else "",
        "gate": order.gate,
        "attendee_name": ticket.attendee_name,
    }
    pdf_bytes = build_ticket_pdf(fields, qr_png(ticket.qr_payload), lang=active_lang)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="ticket-{ticket.code}.pdf"'
        },
    )
