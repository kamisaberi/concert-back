"""Public discovery endpoints (home, events, venues, artists, taxonomy)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select

from app.api.deps import OptionalUser, SessionDep
from app.core.exceptions import not_found
from app.core.i18n import L
from app.models import (
    Artist,
    CmsBanner,
    Event,
    TicketTier,
    Venue,
    event_artists,
)
from app.models import Event as EventModel
from app.serializers import (
    artist_detail,
    artist_summary,
    banner_out,
    event_detail,
    event_summary,
    paginate,
    venue_detail,
    venue_summary,
)
from app.services.queries import event_options, get_event_by_slug

router = APIRouter(tags=["Public discovery"])

CATEGORIES = [
    {"slug": "movies", "category": "cinema", "name": L("سینما", "Movies"),
     "description": L("اکران‌های تازه، کلاسیک‌ها و سانس‌های آخر شب.", "Premieres, classics and late-night screenings."),
     "icon": "Film", "image": "/images/hero-cinema.jpg", "accent": "from-sky-500/20 to-blue-900/10"},
    {"slug": "concerts", "category": "concert", "name": L("کنسرت", "Concerts"),
     "description": L(
         "تورهای بزرگ، اجراهای صمیمی و افسانه‌های زنده.",
         "Arena tours, intimate sessions and live legends.",
     ),
     "icon": "Music2", "image": "/images/hero-concert.jpg", "accent": "from-rose-500/20 to-red-900/10"},
    {"slug": "theater", "category": "theater", "name": L("تئاتر", "Theater"),
     "description": L(
         "نمایش‌های جسور، موزیکال‌ها و صحنه‌های فراموش‌نشدنی.",
         "Bold plays, musicals and unforgettable stagecraft.",
     ),
     "icon": "Drama", "image": "/images/hero-theater.jpg", "accent": "from-fuchsia-500/20 to-purple-900/10"},
    {"slug": "celebrities", "category": "celebrity", "name": L("سلبریتی‌ها", "Celebrities"),
     "description": L("از نزدیک با چهره‌های پشت هنر آشنا شوید.", "Meet the faces behind the art, up close."),
     "icon": "Sparkles", "image": "/images/hero-vip.jpg", "accent": "from-amber-400/20 to-yellow-900/10"},
    {"slug": "comedy", "category": "comedy", "name": L("کمدی", "Comedy"),
     "description": L("استندآپ، بداهه و خنده‌دارترین شب‌های شهر.", "Stand-up, improv and the city's funniest nights."),
     "icon": "Laugh", "image": "/images/poster-comedy.jpg", "accent": "from-orange-400/20 to-amber-900/10"},
    {"slug": "festivals", "category": "festival", "name": L("جشنواره‌ها", "Festivals"),
     "description": L("جشنواره‌های چندروزه موسیقی، فیلم و فرهنگ.", "Multi-day celebrations of music, film and culture."),
     "icon": "PartyPopper", "image": "/images/poster-festival.jpg", "accent": "from-emerald-400/20 to-teal-900/10"},
]

CITIES = [
    {"key": "tehran", "name": L("تهران", "Tehran")},
    {"key": "isfahan", "name": L("اصفهان", "Isfahan")},
    {"key": "kish", "name": L("کیش", "Kish")},
    {"key": "gorgan", "name": L("گرگان", "Gorgan")},
    {"key": "tabriz", "name": L("تبریز", "Tabriz")},
    {"key": "shiraz", "name": L("شیراز", "Shiraz")},
]


def _min_price_subquery():
    return (
        select(func.min(TicketTier.price_toman))
        .where(TicketTier.event_id == EventModel.id)
        .scalar_subquery()
    )


def _event_filters(query, **f):
    if f.get("category"):
        query = query.where(Event.category == f["category"])
    if f.get("city"):
        query = query.where(Event.city == f["city"])
    if f.get("search"):
        term = f"%{f['search']}%"
        query = query.where(
            Event.title_fa.ilike(term)
            | Event.title_en.ilike(term)
            | Event.subtitle_fa.ilike(term)
            | Event.subtitle_en.ilike(term)
        )
    if f.get("artist_id"):
        query = query.where(
            Event.id.in_(
                select(event_artists.c.event_id).where(
                    event_artists.c.artist_id == f["artist_id"]
                )
            )
        )
    if f.get("date_from"):
        query = query.where(Event.start_date >= f["date_from"])
    if f.get("date_to"):
        query = query.where(Event.start_date <= f["date_to"])
    if f.get("min_price") is not None:
        query = query.where(_min_price_subquery() >= f["min_price"])
    if f.get("max_price") is not None:
        query = query.where(_min_price_subquery() <= f["max_price"])
    if f.get("status"):
        query = query.where(Event.status == f["status"])
    return query


_SORTS = {
    "recommended": (Event.featured.desc(), Event.start_date.asc()),
    "trending": (Event.trending.desc(), Event.start_date.asc()),
    "date": (Event.start_date.asc(),),
    "date_desc": (Event.start_date.desc(),),
    "rating": (Event.rating.desc(),),
}


@router.get("/public/home")
async def home(session: SessionDep, request: Request, city: str | None = None) -> dict:
    event_query = (
        select(Event)
        .where(Event.approval_status == "approved")
        .options(*event_options())
    )
    if city:
        event_query = event_query.where(Event.city == city)

    def subset(*, category=None, trending=None, premium=None, limit=8):
        q = event_query
        if category:
            q = q.where(Event.category == category)
        if trending is not None:
            q = q.where(Event.trending.is_(trending))
        if premium is not None:
            q = q.where(Event.premium.is_(premium))
        return q.order_by(Event.featured.desc(), Event.start_date.asc()).limit(limit)

    trending = (await session.execute(subset(trending=True))).unique().scalars().all()
    celebrity = (
        await session.execute(subset(category="celebrity", limit=6))
    ).unique().scalars().all()
    cinema = (
        await session.execute(subset(category="cinema", limit=8))
    ).unique().scalars().all()
    concerts = (
        await session.execute(subset(category="concert", limit=8))
    ).unique().scalars().all()
    featured = (
        await session.execute(
            event_query.where(Event.featured.is_(True))
            .order_by(Event.start_date.asc())
            .limit(6)
        )
    ).unique().scalars().all()

    banners = (
        await session.execute(
            select(CmsBanner)
            .where(CmsBanner.is_active.is_(True))
            .order_by(CmsBanner.sort_order.asc())
        )
    ).scalars().all()

    venues = (
        await session.execute(select(Venue).limit(6))
    ).scalars().all()

    return {
        "hero_banners": [banner_out(b) for b in banners],
        "categories": CATEGORIES,
        "cities": CITIES,
        "featured_events": [event_summary(e) for e in featured],
        "trending_events": [event_summary(e) for e in trending],
        "vip_celebrity_events": [event_summary(e) for e in celebrity],
        "cinema_now_showing": [event_summary(e) for e in cinema],
        "concert_events": [event_summary(e) for e in concerts],
        "popular_venues": [venue_summary(v) for v in venues],
    }


@router.get("/public/events")
async def list_events(
    session: SessionDep,
    request: Request,
    category: str | None = None,
    city: str | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    artist_id: int | None = None,
    status: str | None = None,
    sort: str = "recommended",
    page: int = 1,
    limit: int = Query(12, le=60),
) -> dict:
    filters = dict(
        category=category,
        city=city,
        search=search,
        date_from=date_from,
        date_to=date_to,
        min_price=min_price,
        max_price=max_price,
        artist_id=artist_id,
        status=status,
    )
    base = select(Event).where(Event.approval_status == "approved")
    base = _event_filters(base, **filters)

    count_query = select(func.count()).select_from(base.subquery())
    total = (await session.execute(count_query)).scalar_one()

    ordering = _SORTS.get(sort, _SORTS["recommended"])
    rows = (
        await session.execute(
            base.options(*event_options())
            .order_by(*ordering)
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).unique().scalars().all()

    return paginate([event_summary(e) for e in rows], int(total), page, limit)


@router.get("/public/events/{slug}")
async def event_by_slug(
    slug: str, session: SessionDep, request: Request, user: OptionalUser = None
) -> dict:
    event = await get_event_by_slug(session, slug)
    if event is None:
        raise not_found("Event")
    if event.approval_status != "approved" and (
        user is None or user.role not in {"admin", "organizer"}
    ):
        raise not_found("Event")
    return event_detail(event)


@router.get("/public/venues")
async def list_venues(
    session: SessionDep,
    city: str | None = None,
    type: str | None = None,
    page: int = 1,
    limit: int = Query(12, le=60),
) -> dict:
    query = select(Venue)
    if city:
        query = query.where(Venue.city == city)
    if type:
        query = query.where(Venue.type == type)
    total = (
        await session.execute(select(func.count()).select_from(query.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            query.order_by(Venue.id.asc()).offset((page - 1) * limit).limit(limit)
        )
    ).scalars().all()

    counts = dict(
        (
            await session.execute(
                select(Event.venue_id, func.count(Event.id))
                .where(Event.approval_status == "approved")
                .group_by(Event.venue_id)
            )
        ).all()
    )
    items = [venue_summary(v, events_count=int(counts.get(v.id, 0))) for v in rows]
    return paginate(items, int(total), page, limit)


@router.get("/public/venues/{slug}")
async def venue_by_slug(slug: str, session: SessionDep) -> dict:
    venue = (
        await session.execute(select(Venue).where(Venue.slug == slug))
    ).scalar_one_or_none()
    if venue is None:
        raise not_found("Venue")
    events = (
        await session.execute(
            select(Event)
            .where(Event.venue_id == venue.id, Event.approval_status == "approved")
            .options(*event_options())
            .order_by(Event.start_date.asc())
            .limit(20)
        )
    ).unique().scalars().all()
    data = venue_detail(venue)
    data["upcoming_events"] = [event_summary(e) for e in events]
    return data


@router.get("/public/artists")
async def list_artists(
    session: SessionDep,
    search: str | None = None,
    page: int = 1,
    limit: int = Query(24, le=60),
) -> dict:
    query = select(Artist)
    if search:
        term = f"%{search}%"
        query = query.where(Artist.name_fa.ilike(term) | Artist.name_en.ilike(term))
    total = (
        await session.execute(select(func.count()).select_from(query.subquery()))
    ).scalar_one()
    rows = (
        await session.execute(
            query.order_by(Artist.id.asc()).offset((page - 1) * limit).limit(limit)
        )
    ).scalars().all()
    return paginate([artist_summary(a) for a in rows], int(total), page, limit)


@router.get("/public/artists/{slug}")
async def artist_by_slug(slug: str, session: SessionDep) -> dict:
    artist = (
        await session.execute(select(Artist).where(Artist.slug == slug))
    ).scalar_one_or_none()
    if artist is None:
        raise not_found("Artist")
    events = (
        await session.execute(
            select(Event)
            .join(event_artists, event_artists.c.event_id == Event.id)
            .where(
                event_artists.c.artist_id == artist.id,
                Event.approval_status == "approved",
            )
            .options(*event_options())
            .order_by(Event.start_date.asc())
            .limit(20)
        )
    ).unique().scalars().all()
    data = artist_detail(artist)
    data["upcoming_events"] = [event_summary(e) for e in events]
    return data


@router.get("/public/categories")
async def list_categories() -> dict:
    return {"items": CATEGORIES}


@router.get("/public/cities")
async def list_cities() -> dict:
    return {"items": CITIES}
