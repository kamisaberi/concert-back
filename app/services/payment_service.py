"""Checkout orchestration + direct Shaparak payment (mocked locally)."""
from __future__ import annotations

import random

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import conflict, gone, not_found
from app.core.security import authority_token, order_code, qr_payload, ticket_code, utcnow
from app.models import (
    Order,
    OrderStatus,
    PromoCode,
    Reservation,
    SeatInstance,
    ShowtimeTier,
    Ticket,
    User,
)
from app.serializers import order_out
from app.services.booking_service import release_reservation, remaining_seconds
from app.services.queries import get_order_by_authority, get_reservation, get_showtime
from app.services.settings_service import resolve_commission_rate
from app.services.wallet_service import record_transaction

_FAIL_STATES = {"nok", "fail", "failed", "cancel", "canceled", "cancelled", "reversed"}
_GATES = ["A", "B", "C"]


async def _bump_inventory(
    session: AsyncSession, showtime_id: int, tier_id: int, delta: int
) -> None:
    await session.execute(
        update(ShowtimeTier)
        .where(
            ShowtimeTier.showtime_id == showtime_id,
            ShowtimeTier.tier_id == tier_id,
        )
        .values(sold_count=ShowtimeTier.sold_count + delta)
    )


async def initiate_checkout(session: AsyncSession, user: User, payload) -> dict:
    reservation = await get_reservation(session, payload.reservation_id)
    if reservation is None or reservation.user_id != user.id:
        raise not_found("Reservation")
    if reservation.status != "active":
        raise conflict(
            "reservation_inactive",
            "This reservation is no longer active. Please start again.",
            status=reservation.status,
        )
    if remaining_seconds(reservation) <= 0:
        await release_reservation(session, reservation)
        await session.commit()
        raise gone("reservation_expired", "The reservation timer has expired.")

    showtime = await get_showtime(session, reservation.showtime_id)
    if showtime is None:
        raise not_found("Showtime")
    event = showtime.event

    rate = await resolve_commission_rate(session, event.organizer, event.category)
    gross = max(reservation.subtotal_toman - reservation.discount_toman, 0)
    commission = round(gross * (rate / 100))

    order = Order(
        code=order_code(),
        user_id=user.id,
        event_id=event.id,
        showtime_id=showtime.id,
        organizer_id=event.organizer_id,
        reservation_id=reservation.id,
        attendee_name=payload.attendee_name,
        attendee_phone=payload.attendee_phone,
        attendee_email=str(payload.attendee_email) if payload.attendee_email else None,
        subtotal_toman=reservation.subtotal_toman,
        discount_toman=reservation.discount_toman,
        service_fee_toman=reservation.service_fee_toman,
        total_toman=reservation.total_toman,
        promo_code=reservation.promo_code,
        commission_rate=rate,
        commission_toman=commission,
        organizer_net_toman=max(gross - commission, 0),
        status=OrderStatus.pending.value,
        shaparak_authority=authority_token(),
        gate=random.choice(_GATES),
    )
    session.add(order)
    await session.flush()
    await session.commit()

    authority = order.shaparak_authority
    gateway_url = (
        f"{settings.backend_base_url}{settings.api_v1_prefix}"
        f"/payments/shaparak/mock-page?authority={authority}"
        if settings.shaparak_mock
        else f"https://shaparak.example/redirect/{authority}"
    )
    return {
        "order_id": order.id,
        "order_code": order.code,
        "payment_gateway_url": gateway_url,
        "shaparak_token": authority,
        "amount_toman": order.total_toman,
        "reservation_expires_at": reservation.expires_at.isoformat() + "Z",
    }


async def _issue_tickets(
    session: AsyncSession, order: Order, reservation: Reservation
) -> None:
    showtime = await get_showtime(session, order.showtime_id)
    event = showtime.event
    for item in reservation.items:
        if item.kind == "tier":
            for _ in range(item.quantity):
                code = ticket_code()
                order.tickets.append(
                    Ticket(
                        code=code,
                        order_id=order.id,
                        event_id=order.event_id,
                        showtime_id=order.showtime_id,
                        tier_id=item.tier_id,
                        seat_label=None,
                        qr_payload=qr_payload(code, event.slug, order.showtime_id),
                        attendee_name=order.attendee_name,
                        status="valid",
                    )
                )
            await _bump_inventory(session, order.showtime_id, item.tier_id, item.quantity)
        else:
            code = ticket_code()
            order.tickets.append(
                Ticket(
                    code=code,
                    order_id=order.id,
                    event_id=order.event_id,
                    showtime_id=order.showtime_id,
                    tier_id=item.tier_id,
                    seat_instance_id=item.seat_instance_id,
                    seat_label=item.seat_label,
                    qr_payload=qr_payload(code, event.slug, order.showtime_id),
                    attendee_name=order.attendee_name,
                    status="valid",
                )
            )
            await _bump_inventory(session, order.showtime_id, item.tier_id, 1)


async def _mark_seats_sold(session: AsyncSession, reservation: Reservation) -> None:
    await session.execute(
        update(SeatInstance)
        .where(SeatInstance.locked_by_reservation_id == reservation.id)
        .values(status="sold", locked_by_reservation_id=None)
    )


async def _bump_promo_usage(session: AsyncSession, code: str | None) -> None:
    if not code:
        return
    await session.execute(
        update(PromoCode)
        .where(func.upper(PromoCode.code) == code.upper())
        .values(used_count=PromoCode.used_count + 1)
    )


async def _fulfill(
    session: AsyncSession,
    order: Order,
    reservation: Reservation,
    ref_num: str | None,
    card_pan: str | None,
) -> None:
    await _mark_seats_sold(session, reservation)
    await _issue_tickets(session, order, reservation)
    await _bump_promo_usage(session, reservation.promo_code)

    gross = max(order.subtotal_toman - order.discount_toman, 0)
    await record_transaction(
        session,
        organizer_id=order.organizer_id,
        tx_type="sale",
        direction="credit",
        amount=order.organizer_net_toman,
        description=f"Ticket sale {order.code}",
        order_id=order.id,
        gross=gross,
        commission=order.commission_toman,
        net=order.organizer_net_toman,
    )

    reservation.status = "converted"
    reservation.converted_order_id = order.id
    order.status = OrderStatus.paid.value
    order.paid_at = utcnow()
    order.shaparak_ref_id = ref_num or f"Shaparak-{random.randint(10**6, 10**7 - 1)}"
    order.shaparak_card_pan = card_pan


async def confirm_payment(
    session: AsyncSession,
    authority: str,
    ref_num: str | None = None,
    card_pan: str | None = None,
    state: str | None = None,
) -> dict:
    order = await get_order_by_authority(session, authority)
    if order is None:
        raise not_found("Order")

    if order.status == OrderStatus.paid.value:
        return {"payment_status": "already_paid", "order": order_out(order)}

    reservation = (
        await get_reservation(session, order.reservation_id)
        if order.reservation_id
        else None
    )

    if state and state.strip().lower() in _FAIL_STATES:
        order.status = OrderStatus.failed.value
        if reservation is not None:
            await release_reservation(session, reservation)
        await session.commit()
        return {
            "payment_status": "failed",
            "order_id": order.id,
            "order_code": order.code,
        }

    if reservation is None or reservation.status != "active":
        order.status = OrderStatus.failed.value
        await session.commit()
        return {
            "payment_status": "failed",
            "order_id": order.id,
            "order_code": order.code,
            "reason": "reservation_unavailable",
        }

    await _fulfill(session, order, reservation, ref_num, card_pan)
    await session.commit()

    refreshed = await get_order_by_authority(session, authority)
    return {"payment_status": "success", "order": order_out(refreshed)}


async def refund_order(
    session: AsyncSession,
    order: Order,
    reason: str,
    refund_type: str = "full",
    amount: int | None = None,
) -> Order:
    if order.status != OrderStatus.paid.value:
        raise conflict("invalid_state", "Only paid orders can be refunded.")

    tiers_to_decrement: dict[int, int] = {}
    for ticket in order.tickets:
        if ticket.seat_instance_id is not None:
            await session.execute(
                update(SeatInstance)
                .where(SeatInstance.id == ticket.seat_instance_id)
                .values(status="available", locked_by_reservation_id=None)
            )
        tiers_to_decrement[ticket.tier_id] = tiers_to_decrement.get(ticket.tier_id, 0) + 1
        ticket.status = "cancelled"

    for tier_id, delta in tiers_to_decrement.items():
        await _bump_inventory(session, order.showtime_id, tier_id, -delta)

    refund_amount = (
        amount
        if refund_type == "partial" and amount
        else order.total_toman
    )
    order.status = OrderStatus.refunded.value
    order.refunded_at = utcnow()
    order.refund_reason = reason

    await record_transaction(
        session,
        organizer_id=order.organizer_id,
        tx_type="refund",
        direction="debit",
        amount=order.organizer_net_toman,
        description=f"Refund {order.code} ({refund_type})",
        order_id=order.id,
        net=-order.organizer_net_toman,
    )
    order.refund_reason = f"{reason} | refunded: {refund_amount}"
    await session.flush()
    return order
