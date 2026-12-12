"""Authentication & account schemas."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field, field_validator


def _normalize_phone(value: str) -> str:
    v = (value or "").strip().replace(" ", "").replace("-", "")
    if v.startswith("+98"):
        v = "0" + v[3:]
    elif v.startswith("0098"):
        v = "0" + v[4:]
    elif v.startswith("98") and len(v) == 12:
        v = "0" + v[2:]
    return v


class OtpRequest(BaseModel):
    phone_number: str = Field(..., examples=["09121234567"])

    @field_validator("phone_number")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = _normalize_phone(v)
        if not (len(v) == 11 and v.startswith("09") and v.isdigit()):
            raise ValueError("A valid Iranian mobile number is required (09xxxxxxxxx).")
        return v


class OtpVerify(BaseModel):
    phone_number: str
    otp_code: str = Field(..., examples=["1234"])
    preferred_lang: str = "fa"

    @field_validator("phone_number")
    @classmethod
    def _phone(cls, v: str) -> str:
        return _normalize_phone(v)


class EmailLogin(BaseModel):
    email: EmailStr
    password: str


class EmailRegister(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    preferred_lang: str = "fa"
    phone_number: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None
    preferred_lang: str | None = None
    city: str | None = None
    avatar_url: str | None = None
