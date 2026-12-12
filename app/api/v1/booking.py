"""Hybrid seat-map availability and the reservation lock endpoints."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CustomerUser, SessionDep
from app.core.exceptions import conflict, forbidden, not_found
from app.schemas.booking import PromoApply, ReservationCreate
from app.serializers import reservation_out
from app.services import booking_service
from app.services.queries import get_reservation, get_showtime

router = APIRouter(prefix="/booking", tags=["Booking & seat locking"])


def _reservation_payload(reservation) -> dict:
    data = reservation_out(reservation)
    data["remaining_seconds"] = booking_service.remaining_seconds(reservation)
    data["final_amount_toman"] = reservation.total_toman
    return data


@router.get("/showtimes/{showtime_id}/availability")
async def get_availability(showtime_id: int, session: SessionDep) -> dict:
    showtime = await get_showtime(session, showtime_id)
    if showtime is None:
        raise not_found("Showtime")
    return await booking_service.availability(session, showtime)


@router.post("/reservations", status_code=201)
async def create_reservation(
    payload: ReservationCreate, user: CustomerUser, session: SessionDep
) -> dict:
    reservation = await booking_service.create_reservation(
        session,
        user,
        showtime_id=payload.showtime_id,
        seat_ids=payload.seat_ids,
        tier_quantities=[(t.tier_id, t.qty) for t in payload.tier_quantities],
    )
    return _reservation_payload(reservation)


async def _owned_reservation(session, user, reservation_id: int):
    reservation = await get_reservation(session, reservation_id)
    if reservation is None:
        raise not_found("Reservation")
    if reservation.user_id != user.id:
        raise forbidden("This reservation belongs to another account.")
    return reservation


@router.get("/reservations/{reservation_id}")
async def get_reservation_detail(
    reservation_id: int, user: CustomerUser, session: SessionDep
) -> dict:
    reservation = await _owned_reservation(session, user, reservation_id)
    return _reservation_payload(reservation)


@router.delete("/reservations/{reservation_id}")
async def release_reservation(
    reservation_id: int, user: CustomerUser, session: SessionDep
) -> dict:
    reservation = await _owned_reservation(session, user, reservation_id)
    if reservation.status != "active":
        raise conflict("reservation_inactive", "This reservation is already closed.")
    await booking_service.release_reservation(session, reservation)
    await session.commit()
    return {"status": "released", "reservation_id": reservation.code}


@router.post("/reservations/{reservation_id}/promo")
async def apply_promo(
    reservation_id: int,
    payload: PromoApply,
    user: CustomerUser,
    session: SessionDep,
) -> dict:
    reservation = await _owned_reservation(session, user, reservation_id)
    if reservation.status != "active":
        raise conflict("reservation_inactive", "This reservation is no longer active.")
    if booking_service.remaining_seconds(reservation) <= 0:
        raise conflict("reservation_expired", "The reservation timer has expired.")
    result = await booking_service.apply_promo(session, reservation, payload.promo_code)
    await session.commit()
    result["subtotal_toman"] = reservation.subtotal_toman
    result["service_fee_toman"] = reservation.service_fee_toman
    return result


@router.delete("/reservations/{reservation_id}/promo")
async def clear_promo(
    reservation_id: int,
    user: CustomerUser,
    session: SessionDep,
) -> dict:
    reservation = await _owned_reservation(session, user, reservation_id)
    if reservation.status != "active":
        raise conflict("reservation_inactive", "This reservation is no longer active.")
    result = await booking_service.clear_promo(session, reservation)
    await session.commit()
    result["subtotal_toman"] = reservation.subtotal_toman
    result["service_fee_toman"] = reservation.service_fee_toman
    return result
