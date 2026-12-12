"""Typed application errors mapped to consistent JSON responses."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status


class AppError(HTTPException):
    """Base error carrying a machine-readable ``code`` and optional details."""

    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        *,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"code": code, "message": detail}
        if extra:
            payload.update(extra)
        super().__init__(status_code=status_code, detail=payload, headers=headers)


def bad_request(code: str, detail: str, **extra: Any) -> AppError:
    return AppError(status.HTTP_400_BAD_REQUEST, code, detail, extra=extra or None)


def unauthorized(detail: str = "Authentication required.") -> AppError:
    return AppError(
        status.HTTP_401_UNAUTHORIZED,
        "unauthorized",
        detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def forbidden(detail: str = "You do not have access to this resource.") -> AppError:
    return AppError(status.HTTP_403_FORBIDDEN, "forbidden", detail)


def not_found(resource: str = "Resource") -> AppError:
    return AppError(status.HTTP_404_NOT_FOUND, "not_found", f"{resource} not found.")


def conflict(code: str, detail: str, **extra: Any) -> AppError:
    return AppError(status.HTTP_409_CONFLICT, code, detail, extra=extra or None)


def gone(code: str, detail: str) -> AppError:
    return AppError(status.HTTP_410_GONE, code, detail)
