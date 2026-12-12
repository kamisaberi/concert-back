"""Checkout initiation (converts a reservation into a pending order)."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CustomerUser, SessionDep
from app.schemas.order import CheckoutInitiate
from app.services import payment_service

router = APIRouter(prefix="/checkout", tags=["Checkout"])


@router.post("/initiate-shaparak")
async def initiate_shaparak(
    payload: CheckoutInitiate, user: CustomerUser, session: SessionDep
) -> dict:
    return await payment_service.initiate_checkout(session, user, payload)
