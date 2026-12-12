"""Aggregate API v1 router."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    booking,
    checkout,
    orders,
    organizer,
    payments,
    public,
    scanner,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(public.router)
api_router.include_router(booking.router)
api_router.include_router(checkout.router)
api_router.include_router(payments.router)
api_router.include_router(orders.router)
api_router.include_router(organizer.router)
api_router.include_router(admin.router)
api_router.include_router(scanner.router)
