"""QR gate-scanner schemas."""
from __future__ import annotations

from pydantic import BaseModel


class ScanValidate(BaseModel):
    showtime_id: int
    qr_payload: str | None = None
    ticket_code: str | None = None
