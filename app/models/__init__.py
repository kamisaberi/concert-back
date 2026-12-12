"""ORM models. Importing this package registers every mapper."""
from app.models.booking import Reservation, ReservationItem
from app.models.catalog import Artist, SeatMapTemplate, Venue
from app.models.event import (
    Event,
    SeatInstance,
    Showtime,
    ShowtimeTier,
    TicketTier,
    event_artists,
)
from app.models.organizer import GateStaffAssignment, OrganizerProfile
from app.models.order import (
    Order,
    OrderStatus,
    PayoutRequest,
    PromoCode,
    Ticket,
    WalletTransaction,
)
from app.models.system import CmsBanner, PlatformSetting
from app.models.user import Favorite, OtpCode, User, UserRole

__all__ = [
    "Artist",
    "CmsBanner",
    "Event",
    "Favorite",
    "GateStaffAssignment",
    "Order",
    "OrderStatus",
    "OrganizerProfile",
    "OtpCode",
    "PayoutRequest",
    "PlatformSetting",
    "PromoCode",
    "Reservation",
    "ReservationItem",
    "SeatInstance",
    "SeatMapTemplate",
    "Showtime",
    "ShowtimeTier",
    "Ticket",
    "TicketTier",
    "User",
    "UserRole",
    "Venue",
    "WalletTransaction",
    "event_artists",
]
