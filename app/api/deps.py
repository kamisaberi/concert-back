"""Shared FastAPI dependencies: session, current user and RBAC guards."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.exceptions import forbidden, unauthorized
from app.core.security import ACCESS, decode_token
from app.db.session import get_session
from app.models import User, UserRole

SessionDep = Annotated[AsyncSession, Depends(get_session)]

_bearer = HTTPBearer(auto_error=False)


async def _load_user(session: AsyncSession, user_id: int) -> User | None:
    return (
        await session.execute(
            select(User)
            .where(User.id == user_id)
            .options(joinedload(User.organizer_profile))
        )
    ).scalar_one_or_none()


async def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None or not credentials.credentials:
        raise unauthorized()
    try:
        payload = decode_token(credentials.credentials)
    except Exception as exc:  # noqa: BLE001 - normalised to 401
        raise unauthorized("Invalid or expired token.") from exc
    if payload.get("type") != ACCESS:
        raise unauthorized("Invalid token type.")
    user = await _load_user(session, int(payload.get("sub", 0)))
    if user is None or not user.is_active:
        raise unauthorized("Account not found or disabled.")
    return user


async def get_optional_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_token(credentials.credentials)
        if payload.get("type") != ACCESS:
            return None
        return await _load_user(session, int(payload.get("sub", 0)))
    except Exception:  # noqa: BLE001
        return None


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def require_roles(*roles: str):
    allowed = set(roles)

    async def _guard(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise forbidden(
                "This action requires one of the following roles: "
                + ", ".join(sorted(allowed))
                + "."
            )
        return user

    return _guard


CustomerUser = Annotated[User, Depends(require_roles(
    UserRole.customer.value,
    UserRole.organizer.value,
    UserRole.admin.value,
    UserRole.gate_staff.value,
))]
OrganizerUser = Annotated[User, Depends(require_roles(
    UserRole.organizer.value, UserRole.admin.value
))]
AdminUser = Annotated[User, Depends(require_roles(UserRole.admin.value))]
ScannerUser = Annotated[User, Depends(require_roles(
    UserRole.gate_staff.value,
    UserRole.organizer.value,
    UserRole.admin.value,
))]
