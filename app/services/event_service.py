"""Event creation/editing: tiers, showtimes, seat instances and inventory."""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import bad_request, conflict
from app.core.security import slugify
from app.models import (
    Artist,
    Event,
    SeatInstance,
    Showtime,
    ShowtimeTier,
    TicketTier,
    User,
)
from app.schemas.event import EventCreate, EventUpdate

ROW_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
SEATS_PER_ROW = 18


def _seated_tier_codes(event: Event) -> set[str]:
    if event.seating_mode == "non_seated":
        return set()
    if event.seating_mode == "seated":
        return {t.code for t in event.tiers}
    # hybrid → only premium tiers get assigned seats
    return {t.code for t in event.tiers if t.code in {"vip", "cip"}}


async def _unique_slug(session: AsyncSession, base: str) -> str:
    slug = slugify(base)
    candidate = slug
    index = 2
    while (
        await session.execute(select(Event.id).where(Event.slug == candidate))
    ).scalar_one_or_none() is not None:
        candidate = f"{slug}-{index}"
        index += 1
    return candidate


async def _rebuild_inventory_and_seats(
    session: AsyncSession, event: Event
) -> None:
    seated_codes = _seated_tier_codes(event)
    for showtime in event.showtimes:
        row_index = 0
        for tier in event.tiers:
            is_seated = tier.code in seated_codes
            if is_seated:
                count = max(tier.capacity, 1)
                capacity = count
                session.add(
                    ShowtimeTier(
                        showtime_id=showtime.id, tier_id=tier.id, capacity=capacity
                    )
                )
                remaining = count
                seat_no = 0
                while remaining > 0:
                    label = ROW_LETTERS[row_index % len(ROW_LETTERS)]
                    row_index += 1
                    per_row = min(SEATS_PER_ROW, remaining)
                    for number in range(1, per_row + 1):
                        seat_no += 1
                        session.add(
                            SeatInstance(
                                showtime_id=showtime.id,
                                tier_id=tier.id,
                                row_label=label,
                                seat_number=number,
                                section=tier.code,
                                status="available",
                                price_toman=tier.price_toman,
                                accessible=number == 1,
                            )
                        )
                    remaining -= per_row
            else:
                capacity = max(tier.capacity, 1)
                session.add(
                    ShowtimeTier(
                        showtime_id=showtime.id, tier_id=tier.id, capacity=capacity
                    )
                )
    await session.flush()


async def create_event(
    session: AsyncSession, organizer: User, payload: EventCreate
) -> Event:
    if not payload.tiers:
        raise bad_request("no_tiers", "At least one ticket tier is required.")
    if not payload.showtimes:
        raise bad_request("no_showtimes", "At least one showtime is required.")

    slug = await _unique_slug(session, payload.title_en or payload.title_fa)
    event = Event(
        slug=slug,
        organizer_id=organizer.id,
        venue_id=payload.venue_id,
        seat_map_id=payload.seat_map_id,
        title_fa=payload.title_fa,
        title_en=payload.title_en,
        subtitle_fa=payload.subtitle_fa,
        subtitle_en=payload.subtitle_en,
        description_fa=payload.description_fa,
        description_en=payload.description_en,
        category=payload.category,
        city=payload.city,
        seating_mode=payload.seating_mode,
        image=payload.image,
        banner=payload.banner,
        trailer_url=payload.trailer_url,
        gallery=[],
        duration=payload.duration,
        age_rating=payload.age_rating,
        language_fa=payload.language_fa,
        language_en=payload.language_en,
        genre_fa=payload.genre_fa,
        genre_en=payload.genre_en,
        tags_fa=payload.tags_fa,
        tags_en=payload.tags_en,
        rating=0,
        status="coming_soon",
        approval_status="draft",
        trending=payload.trending,
        featured=payload.featured,
        premium=payload.premium,
    )
    session.add(event)
    await session.flush()

    if payload.artist_ids:
        artists = (
            await session.execute(
                select(Artist).where(Artist.id.in_(payload.artist_ids))
            )
        ).scalars().all()
        event.artists = list(artists)

    for index, tier in enumerate(payload.tiers):
        session.add(
            TicketTier(
                event_id=event.id,
                code=tier.code,
                name_fa=tier.name_fa,
                name_en=tier.name_en,
                description_fa=tier.description_fa,
                description_en=tier.description_en,
                price_toman=tier.price_toman,
                capacity=tier.capacity,
                perks_fa=tier.perks_fa,
                perks_en=tier.perks_en,
                color=tier.color,
                sort_order=index,
            )
        )
    await session.flush()

    for showtime_input in payload.showtimes:
        session.add(
            Showtime(
                event_id=event.id,
                start_at=showtime_input.start_at,
                label_fa=showtime_input.label_fa,
                label_en=showtime_input.label_en,
                hall=showtime_input.hall,
            )
        )
    await session.flush()

    await session.refresh(event, ["tiers", "showtimes"])
    await _rebuild_inventory_and_seats(session, event)

    starts = [s.start_at for s in event.showtimes]
    event.start_date = min(starts) if starts else None
    event.end_date = max(starts) if starts else None
    event.status = "on_sale"
    await session.commit()
    return event


async def update_event(
    session: AsyncSession, event: Event, payload: EventUpdate
) -> Event:
    simple_fields = [
        "title_fa",
        "title_en",
        "subtitle_fa",
        "subtitle_en",
        "description_fa",
        "description_en",
        "category",
        "city",
        "seating_mode",
        "venue_id",
        "image",
        "banner",
        "trailer_url",
        "duration",
        "age_rating",
        "tags_fa",
        "tags_en",
        "trending",
        "featured",
        "premium",
    ]
    for field in simple_fields:
        value = getattr(payload, field)
        if value is not None:
            setattr(event, field, value)

    if payload.artist_ids is not None:
        artists = (
            await session.execute(
                select(Artist).where(Artist.id.in_(payload.artist_ids))
            )
        ).scalars().all()
        event.artists = list(artists)

    structural_change = payload.tiers is not None or payload.showtimes is not None
    if structural_change:
        sold = (
            await session.execute(
                select(func.count(SeatInstance.id))
                .join(Showtime, SeatInstance.showtime_id == Showtime.id)
                .where(Showtime.event_id == event.id, SeatInstance.status == "sold")
            )
        ).scalar_one()
        if sold:
            raise conflict(
                "tickets_already_sold",
                "Tiers and showtimes cannot be changed after tickets are sold.",
            )

    if payload.tiers is not None:
        await session.execute(
            delete(TicketTier).where(TicketTier.event_id == event.id)
        )
        for index, tier in enumerate(payload.tiers):
            session.add(
                TicketTier(
                    event_id=event.id,
                    code=tier.code,
                    name_fa=tier.name_fa,
                    name_en=tier.name_en,
                    description_fa=tier.description_fa,
                    description_en=tier.description_en,
                    price_toman=tier.price_toman,
                    capacity=tier.capacity,
                    perks_fa=tier.perks_fa,
                    perks_en=tier.perks_en,
                    color=tier.color,
                    sort_order=index,
                )
            )
        await session.flush()

    if payload.showtimes is not None:
        await session.execute(
            delete(Showtime).where(Showtime.event_id == event.id)
        )
        for showtime_input in payload.showtimes:
            session.add(
                Showtime(
                    event_id=event.id,
                    start_at=showtime_input.start_at,
                    label_fa=showtime_input.label_fa,
                    label_en=showtime_input.label_en,
                    hall=showtime_input.hall,
                )
            )
        await session.flush()

    if structural_change:
        await session.refresh(event, ["tiers", "showtimes"])
        await _rebuild_inventory_and_seats(session, event)
        starts = [s.start_at for s in event.showtimes]
        event.start_date = min(starts) if starts else None
        event.end_date = max(starts) if starts else None

    await session.commit()
    return event
