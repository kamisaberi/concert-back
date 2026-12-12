"""Reusable eager-loading query helpers.

Async SQLAlchemy forbids implicit lazy loads, so every read path explicitly
pre-loads the relationships its serializer touches.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.models import (
    Event,
    Order,
    Reservation,
    ReservationItem,
    Showtime,
    ShowtimeTier,
    Ticket,
    User,
)


def event_options():
    return [
        selectinload(Event.tiers),
        selectinload(Event.showtimes).selectinload(Showtime.inventory),
        selectinload(Event.artists),
        joinedload(Event.venue),
        joinedload(Event.organizer).joinedload(User.organizer_profile),
    ]


def showtime_options():
    return [
        joinedload(Showtime.event).selectinload(Event.tiers),
        joinedload(Showtime.event).selectinload(Event.artists),
        joinedload(Showtime.event).joinedload(Event.venue),
        joinedload(Showtime.event)
        .joinedload(Event.organizer)
        .joinedload(User.organizer_profile),
        selectinload(Showtime.inventory).joinedload(ShowtimeTier.tier),
        selectinload(Showtime.seats),
    ]


def order_options():
    return [
        joinedload(Order.event).joinedload(Event.venue),
        joinedload(Order.showtime),
        selectinload(Order.tickets).joinedload(Ticket.tier),
        selectinload(Order.tickets)
        .joinedload(Ticket.showtime)
        .joinedload(Showtime.event)
        .joinedload(Event.venue),
        selectinload(Order.tickets).joinedload(Ticket.event).joinedload(Event.venue),
    ]


def reservation_options():
    return [selectinload(Reservation.items).joinedload(ReservationItem.tier)]


async def get_event(session: AsyncSession, event_id: int) -> Event | None:
    return (
        await session.execute(
            select(Event).where(Event.id == event_id).options(*event_options())
        )
    ).unique().scalar_one_or_none()


async def get_event_by_slug(session: AsyncSession, slug: str) -> Event | None:
    return (
        await session.execute(
            select(Event).where(Event.slug == slug).options(*event_options())
        )
    ).unique().scalar_one_or_none()


async def get_showtime(session: AsyncSession, showtime_id: int) -> Showtime | None:
    return (
        await session.execute(
            select(Showtime).where(Showtime.id == showtime_id).options(*showtime_options())
        )
    ).unique().scalar_one_or_none()


async def get_order(session: AsyncSession, order_id: int) -> Order | None:
    return (
        await session.execute(
            select(Order).where(Order.id == order_id).options(*order_options())
        )
    ).unique().scalar_one_or_none()


async def get_order_by_authority(session: AsyncSession, authority: str) -> Order | None:
    return (
        await session.execute(
            select(Order)
            .where(Order.shaparak_authority == authority)
            .options(*order_options())
        )
    ).unique().scalar_one_or_none()


async def get_reservation(
    session: AsyncSession, reservation_id: int
) -> Reservation | None:
    return (
        await session.execute(
            select(Reservation)
            .where(Reservation.id == reservation_id)
            .options(*reservation_options())
        )
    ).unique().scalar_one_or_none()
