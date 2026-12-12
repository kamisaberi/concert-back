"""Authentication & account endpoints (OTP, email auth, tokens, profile)."""
from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, status
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, OptionalUser, SessionDep
from app.core.config import settings
from app.core.exceptions import conflict, not_found, unauthorized
from app.core.i18n import resolve_lang
from app.core.security import (
    REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_otp,
    hash_password,
    utcnow,
    verify_password,
)
from app.models import OtpCode, User, UserRole
from app.schemas.auth import (
    EmailLogin,
    EmailRegister,
    OtpRequest,
    OtpVerify,
    RefreshRequest,
    UserUpdate,
)
from app.serializers import user_public

router = APIRouter(tags=["Authentication"])
logger = logging.getLogger("aryotik.auth")

OTP_TTL_SECONDS = 120


def _token_pair(user: User) -> dict:
    return {
        "access_token": create_access_token(user.id),
        "refresh_token": create_refresh_token(user.id),
        "token_type": "bearer",
    }


@router.post("/auth/otp/request")
async def request_otp(payload: OtpRequest, session: SessionDep) -> dict:
    code = (
        settings.demo_otp_code
        if settings.environment in {"development", "test"}
        else generate_otp()
    )
    otp = OtpCode(
        phone=payload.phone_number,
        code=code,
        expires_at=utcnow() + timedelta(seconds=OTP_TTL_SECONDS),
    )
    session.add(otp)
    await session.commit()

    # Mock SMS gateway (Kavenegar in production).
    logger.info("OTP for %s is %s", payload.phone_number, code)
    response = {"message": "otp_sent", "expires_in_seconds": OTP_TTL_SECONDS}
    if settings.environment in {"development", "test"}:
        response["otp_hint"] = code
    return response


@router.post("/auth/otp/verify")
async def verify_otp(payload: OtpVerify, session: SessionDep) -> dict:
    otp = (
        await session.execute(
            select(OtpCode)
            .where(OtpCode.phone == payload.phone_number, OtpCode.consumed.is_(False))
            .order_by(OtpCode.id.desc())
        )
    ).scalars().first()

    valid = otp is not None and otp.code == payload.otp_code and otp.expires_at > utcnow()
    if not valid:
        if otp is not None:
            otp.attempts += 1
            await session.commit()
        raise unauthorized("Invalid or expired verification code.")
    otp.consumed = True

    user = (
        await session.execute(
            select(User).where(User.phone == payload.phone_number)
        )
    ).scalar_one_or_none()
    is_new = user is None
    if user is None:
        user = User(
            full_name="",
            phone=payload.phone_number,
            role=UserRole.customer.value,
            preferred_lang=payload.preferred_lang or "fa",
            is_phone_verified=True,
        )
        session.add(user)
        await session.flush()
    else:
        user.is_phone_verified = True
        if payload.preferred_lang:
            user.preferred_lang = payload.preferred_lang

    await session.commit()
    fresh = await session.get(User, user.id)
    return {**_token_pair(user), "user": user_public(fresh), "is_new_user": is_new}


@router.post("/auth/login/email")
async def login_email(payload: EmailLogin, session: SessionDep) -> dict:
    user = (
        await session.execute(
            select(User).where(func.lower(User.email) == str(payload.email).lower())
        )
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise unauthorized("Email or password is incorrect.")
    if not user.is_active:
        raise unauthorized("This account is disabled.")
    return {**_token_pair(user), "user": user_public(user), "is_new_user": False}


@router.post("/auth/register/email", status_code=status.HTTP_201_CREATED)
async def register_email(payload: EmailRegister, session: SessionDep) -> dict:
    existing = (
        await session.execute(
            select(User).where(func.lower(User.email) == str(payload.email).lower())
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise conflict("email_taken", "An account with this email already exists.")

    if payload.phone_number:
        phone_taken = (
            await session.execute(
                select(User).where(User.phone == payload.phone_number)
            )
        ).scalar_one_or_none()
        if phone_taken is not None:
            raise conflict("phone_taken", "An account with this phone already exists.")

    user = User(
        full_name=payload.full_name,
        email=str(payload.email),
        phone=payload.phone_number,
        hashed_password=hash_password(payload.password),
        role=UserRole.customer.value,
        preferred_lang=payload.preferred_lang or "fa",
        is_email_verified=False,
    )
    session.add(user)
    await session.commit()
    return {**_token_pair(user), "user": user_public(user), "is_new_user": True}


@router.post("/auth/refresh")
async def refresh_token(payload: RefreshRequest, session: SessionDep) -> dict:
    try:
        claims = decode_token(payload.refresh_token)
    except Exception as exc:  # noqa: BLE001
        raise unauthorized("Invalid refresh token.") from exc
    if claims.get("type") != REFRESH:
        raise unauthorized("Invalid token type.")
    user = await session.get(User, int(claims.get("sub", 0)))
    if user is None or not user.is_active:
        raise unauthorized("Account not found or disabled.")
    return {**_token_pair(user), "token_type": "bearer"}


@router.get("/users/me")
async def get_me(user: CurrentUser) -> dict:
    return user_public(user)


@router.patch("/users/me")
async def update_me(payload: UserUpdate, user: CurrentUser, session: SessionDep) -> dict:
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.email is not None:
        user.email = str(payload.email)
    if payload.preferred_lang is not None:
        user.preferred_lang = payload.preferred_lang
    if payload.city is not None:
        user.city = payload.city
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url
    await session.commit()
    return user_public(user)


@router.post("/users/favorites/{event_id}")
async def toggle_favorite(event_id: int, user: CurrentUser, session: SessionDep) -> dict:
    from app.models import Favorite

    existing = (
        await session.execute(
            select(Favorite).where(
                Favorite.user_id == user.id, Favorite.event_id == event_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        await session.delete(existing)
        await session.commit()
        return {"is_favorited": False}
    session.add(Favorite(user_id=user.id, event_id=event_id))
    await session.commit()
    return {"is_favorited": True}


@router.get("/users/favorites")
async def list_favorites(
    session: SessionDep, user: CurrentUser, page: int = 1, limit: int = 12
) -> dict:
    from app.models import Favorite
    from app.serializers import event_summary, paginate
    from app.services.queries import get_event

    rows = (
        await session.execute(
            select(Favorite)
            .where(Favorite.user_id == user.id)
            .order_by(Favorite.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).scalars().all()

    events = []
    for fav in rows:
        event = await get_event(session, fav.event_id)
        if event is not None:
            events.append(event_summary(event))
    return paginate(events, len(events), page, limit)
