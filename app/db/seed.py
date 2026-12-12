"""Idempotent database seeder with bilingual demo data.

Seeds admin / organizers / customers / gate staff, venues, artists, events
across all three seating modes, promo codes, banners, sample paid orders with
QR e-tickets, a wallet ledger, a pending payout and moderation-queue items.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    hash_password,
    order_code,
    qr_payload,
    ticket_code,
    utcnow,
)
from app.models import (
    Artist,
    CmsBanner,
    Event,
    Favorite,
    GateStaffAssignment,
    Order,
    OrderStatus,
    OrganizerProfile,
    PayoutRequest,
    PlatformSetting,
    PromoCode,
    SeatInstance,
    SeatMapTemplate,
    Showtime,
    ShowtimeTier,
    Ticket,
    TicketTier,
    User,
    UserRole,
    Venue,
)
from app.services.event_service import _rebuild_inventory_and_seats
from app.services.wallet_service import record_transaction

logger = logging.getLogger("aryotik.seed")

PASSWORD = "1234"


# ── lookup helpers ───────────────────────────────────────────────────────────


async def _already_seeded(session: AsyncSession) -> bool:
    users = (await session.execute(select(func.count(User.id)))).scalar_one()
    return int(users) > 0


def _at(day_offset: int, hour: int, minute: int = 0):
    base = utcnow() + timedelta(days=day_offset)
    return base.replace(hour=hour, minute=minute, second=0, microsecond=0)


async def _make_user(
    session: AsyncSession,
    *,
    full_name: str,
    email: str,
    phone: str,
    role: str,
    lang: str = "fa",
) -> User:
    user = User(
        full_name=full_name,
        email=email,
        phone=phone,
        hashed_password=hash_password(PASSWORD),
        role=role,
        preferred_lang=lang,
        is_phone_verified=True,
        is_email_verified=True,
        city="tehran",
    )
    session.add(user)
    await session.flush()
    return user


# ── catalog data ─────────────────────────────────────────────────────────────

VENUES = [
    dict(slug="espinas-palace", name_fa="هتل اسپیناس پالاس", name_en="Espinas Palace Hotel",
         city="tehran", type="concert_hall", capacity=1200,
         address_fa="تهران، بزرگراه شهید همت، بلوار شهید صیاد شیرازی", address_en="Sayyad Shirazi Blvd, Hemmat Expy, Tehran",
         image="/images/venue-1.jpg", map_lat=35.7719, map_lng=51.4022),
    dict(slug="milad-tower", name_fa="برج میلاد", name_en="Milad Tower",
         city="tehran", type="concert_hall", capacity=1400,
         address_fa="تهران، بزرگراه همت، بلوار شهید همت", address_en="Milad Tower, Tehran",
         image="/images/venue-2.jpg", map_lat=35.7448, map_lng=51.3753),
    dict(slug="areke-iranian", name_fa="تالار ارکه ایرانیان", name_en="Areke Iranian Hall",
         city="tehran", type="theater", capacity=420,
         address_fa="تهران، خیابان ولیعصر", address_en="Valiasr St, Tehran",
         image="/images/venue-3.jpg", map_lat=35.7448, map_lng=51.4096),
    dict(slug="mahak-hall", name_fa="سالن محک", name_en="Mahak Hall",
         city="tehran", type="concert_hall", capacity=520,
         address_fa="تهران، سعادت‌آباد", address_en="Saadatabad, Tehran",
         image="/images/venue-4.jpg", map_lat=35.7860, map_lng=51.3740),
    dict(slug="royal-hall-panorama", name_fa="رویال هال پانوراما", name_en="Royal Hall Panorama",
         city="kish", type="concert_hall", capacity=510,
         address_fa="جزیره کیش، میدان امیرکبیر", address_en="Amirkabir Sq, Kish Island",
         image="/images/venue-5.jpg", map_lat=26.5578, map_lng=53.9800),
    dict(slug="iran-mall-cinema", name_fa="سینما ایران مال", name_en="Iran Mall Cinema",
         city="tehran", type="cinema", capacity=240,
         address_fa="تهران، اتوبان خرازی، ایران مال", address_en="Iran Mall, Kharazi Hwy, Tehran",
         image="/images/venue-6.jpg", map_lat=35.7420, map_lng=51.1870),
    dict(slug="rudaki-hall", name_fa="تالار رودکی", name_en="Rudaki Hall",
         city="tehran", type="theater", capacity=380,
         address_fa="تهران، خیابان شهریار", address_en="Shahriar St, Tehran",
         image="/images/venue-1.jpg", map_lat=35.7000, map_lng=51.4050),
    dict(slug="isfahan-city-center", name_fa="مرکز شهر اصفهان", name_en="Isfahan City Center",
         city="isfahan", type="cinema", capacity=200,
         address_fa="اصفهان، بزرگراه شهید کشوری", address_en="Keshavarzi Hwy, Isfahan",
         image="/images/venue-2.jpg", map_lat=32.5730, map_lng=51.6600),
]

ARTISTS = [
    dict(slug="nasser-zeynali", name_fa="ناصر زینلی", name_en="Nasser Zeynali",
         role_fa="خواننده پاپ", role_en="Pop vocalist", image="/images/artist-1.jpg",
         followers="2.4M", city="tehran", verified=True,
         bio_fa=["یکی از محبوب‌ترین خواننده‌های پاپ ایران با اجراهای پرشور و آهنگ‌های ماندگار."],
         bio_en=["One of Iran's most beloved pop vocalists, known for electrifying live shows."],
         genres_fa=["پاپ", "سنتی"], genres_en=["Pop", "Traditional"]),
    dict(slug="masih-arash", name_fa="مسیح و آرش", name_en="Masih & Arash",
         role_fa="گروه دو نفره", role_en="Duo", image="/images/artist-2.jpg",
         followers="3.1M", city="tehran", verified=True,
         bio_fa=["دو نوازنده و خواننده که موسیقی الکترونیک و پاپ را با هم می‌آمیزند."],
         bio_en=["A duo blending electronic textures with pop songwriting."],
         genres_fa=["الکترونیک", "پاپ"], genres_en=["Electronic", "Pop"]),
    dict(slug="armin-zarei", name_fa="آرمین زارعی", name_en="Armin Zarei",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-3.jpg",
         followers="1.2M", city="tehran", verified=True,
         bio_fa=["صدای جوان صحنه پاپ ایران با تورهای پرشمار."], bio_en=["A young pop voice with packed national tours."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="benyamin", name_fa="بنیامین بهادری", name_en="Benyamin Bahadori",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-4.jpg",
         followers="4.6M", city="tehran", verified=True,
         bio_fa=["از شناخته‌شده‌ترین خواننده‌های پاپ ایران."], bio_en=["One of Iran's most recognizable pop stars."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="aroon-afshar", name_fa="آرون افشار", name_en="Aroon Afshar",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-5.jpg",
         followers="1.9M", city="kish", verified=True,
         bio_fa=["خواننده و آهنگساز با اجراهای پرطرفدار در جزیره کیش."], bio_en=["Singer-songwriter with popular island shows."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="navan-band", name_fa="گروه نوان", name_en="Navan Band",
         role_fa="گروه موسیقی", role_en="Band", image="/images/artist-6.jpg",
         followers="780K", city="tehran", verified=False,
         bio_fa=["گروهی جوان با تلفیق راک و فولک ایرانی."], bio_en=["A young act fusing rock and Iranian folk."],
         genres_fa=["راک", "فولک"], genres_en=["Rock", "Folk"]),
]


def _tiers(*specs):
    return list(specs)


EVENTS = [
    dict(slug="nasser-zeynali-live", org="live", venue="espinas-palace", category="concert",
         city="tehran", mode="seated", image="/images/poster-naser.jpg", banner="/images/hero-concert.jpg",
         title_fa="کنسرت ناصر زینلی", title_en="Nasser Zeynali Live",
         subtitle_fa="دو شب ویژه در تهران", subtitle_en="Two special nights in Tehran",
         trending=True, featured=True, premium=True, rating=4.9, reviews=1284,
         artists=["nasser-zeynali"],
         tiers=_tiers(
             dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=2200000, capacity=120),
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1350000, capacity=240),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=900000, capacity=600),
         ),
         showtimes=[(6, 21, 30), (7, 21, 30)]),
    dict(slug="masih-arash-live", org="live", venue="milad-tower", category="concert",
         city="tehran", mode="seated", image="/images/poster-majid.jpg", banner="/images/hero-concert.jpg",
         title_fa="مسیح و آرش — اجرای زنده", title_en="Masih & Arash — Live",
         subtitle_fa="تور ملی", subtitle_en="National tour", featured=True, premium=True, rating=4.8, reviews=942,
         artists=["masih-arash"],
         tiers=_tiers(
             dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=2500000, capacity=100),
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1500000, capacity=300),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=950000, capacity=700),
         ),
         showtimes=[(20, 20, 0), (21, 20, 0)]),
    dict(slug="armin-zarei-tour", org="live", venue="milad-tower", category="concert",
         city="tehran", mode="seated", image="/images/poster-armin.jpg", banner="/images/hero-concert.jpg",
         title_fa="تور آرمین زارعی", title_en="Armin Zarei Tour",
         subtitle_fa="اجرای تک‌شب", subtitle_en="One-night show", trending=True, rating=4.6, reviews=511,
         artists=["armin-zarei"],
         tiers=_tiers(
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1350000, capacity=200),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=750000, capacity=800),
         ),
         showtimes=[(14, 21, 0)]),
    dict(slug="benyamin-bahadori-night", org="live", venue="mahak-hall", category="concert",
         city="tehran", mode="non_seated", image="/images/poster-benyamin.jpg", banner="/images/hero-vip.jpg",
         title_fa="شب بنیامین بهادری", title_en="A Night with Benyamin",
         subtitle_fa="ایستاده، روبه‌روی صحنه", subtitle_en="Standing, right at the stage", rating=4.7, reviews=388,
         artists=["benyamin"],
         tiers=_tiers(
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP pass", price_toman=1200000, capacity=120),
             dict(code="regular", color="regular", name_fa="بلیت ایستاده", name_en="Standing", price_toman=500000, capacity=400),
         ),
         showtimes=[(2, 21, 0)]),
    dict(slug="navan-band-live", org="live", venue="espinas-palace", category="concert",
         city="tehran", mode="hybrid", image="/images/poster-avan.jpg", banner="/images/hero-concert.jpg",
         title_fa="گروه نوان — اجرای زنده", title_en="Navan Band — Live",
         subtitle_fa="ترکیب راک و فولک", subtitle_en="Rock meets folk", approval="pending", rating=4.4, reviews=96,
         artists=["navan-band"],
         tiers=_tiers(
             dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=2000000, capacity=80),
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1300000, capacity=200),
             dict(code="regular", color="regular", name_fa="ایستاده", name_en="Standing", price_toman=700000, capacity=400),
         ),
         showtimes=[(25, 20, 30)]),
    dict(slug="melody-festival", org="cinema", venue="areke-iranian", category="festival",
         city="tehran", mode="non_seated", image="/images/poster-festival.jpg", banner="/images/hero-theater.jpg",
         title_fa="جشنواره ملودی", title_en="Melody Festival",
         subtitle_fa="سه روز موسیقی", subtitle_en="Three days of music", approval="draft", rating=4.5, reviews=54,
         tiers=_tiers(
             dict(code="regular", color="regular", name_fa="بلیت روزانه", name_en="Day pass", price_toman=600000, capacity=800),
         ),
         showtimes=[(30, 18, 0)]),
    dict(slug="aroon-afshar-kish", org="live", venue="royal-hall-panorama", category="concert",
         city="kish", mode="seated", image="/images/poster-aroon.jpg", banner="/images/hero-concert.jpg",
         title_fa="کنسرت آرون افشار (کیش)", title_en="Aroon Afshar in Kish",
         subtitle_fa="اجرای به‌پایان‌رسیده", subtitle_en="Past performance", ended=True, rating=4.6, reviews=430,
         artists=["aroon-afshar"],
         tiers=_tiers(
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1800000, capacity=200),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=800000, capacity=310),
         ),
         showtimes=[(-10, 21, 0)]),
    dict(slug="last-frame", org="cinema", venue="iran-mall-cinema", category="cinema",
         city="tehran", mode="seated", image="/images/poster-cinema-1.jpg", banner="/images/hero-cinema.jpg",
         title_fa="آخرین قاب", title_en="Last Frame",
         subtitle_fa="اکران ویژه", subtitle_en="Special screening", trending=True, rating=4.3, reviews=211,
         tiers=_tiers(
             dict(code="cip", color="cip", name_fa="صندلی لانژ", name_en="Lounge seat", price_toman=520000, capacity=90),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=350000, capacity=150),
         ),
         showtimes=[(1, 20, 0), (1, 22, 30)]),
    dict(slug="zari-khanom-3", org="cinema", venue="areke-iranian", category="theater",
         city="tehran", mode="seated", image="/images/poster-comedy.jpg", banner="/images/hero-theater.jpg",
         title_fa="قهوه‌خانه زری خانوم ۳", title_en="Zari Khanom's Coffeehouse 3",
         subtitle_fa="نمایش کمدی", subtitle_en="Comedy play", rating=4.8, reviews=356,
         tiers=_tiers(
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=850000, capacity=100),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=450000, capacity=250),
         ),
         showtimes=[(7, 19, 0)]),
    dict(slug="shab-show", org="cinema", venue="rudaki-hall", category="theater",
         city="tehran", mode="seated", image="/images/poster-hamim.jpg", banner="/images/hero-theater.jpg",
         title_fa="نمایش شب", title_en="Shab Show",
         subtitle_fa="نمایش موزیکال", subtitle_en="Musical theater", rating=4.5, reviews=187,
         tiers=_tiers(
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=900000, capacity=80),
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=500000, capacity=300),
         ),
         showtimes=[(4, 21, 0)]),
    dict(slug="celebrity-dinner", org="live", venue="espinas-palace", category="celebrity",
         city="tehran", mode="seated", image="/images/artist-7.jpg", banner="/images/hero-vip.jpg",
         title_fa="شام با ستاره‌ها", title_en="Dinner with the Stars",
         subtitle_fa="یک شب خاص", subtitle_en="An exclusive evening", premium=True, rating=4.9, reviews=88,
         tiers=_tiers(
             dict(code="cip", color="cip", name_fa="میز VIP", name_en="VIP table", price_toman=3500000, capacity=60),
             dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=2500000, capacity=120),
         ),
         showtimes=[(18, 20, 0)]),
    dict(slug="isfahan-screening", org="cinema", venue="isfahan-city-center", category="cinema",
         city="isfahan", mode="seated", image="/images/poster-cinema-2.jpg", banner="/images/hero-cinema.jpg",
         title_fa="اکران اصفهان", title_en="Isfahan Screening",
         subtitle_fa="سانس شب", subtitle_en="Evening screening", rating=4.2, reviews=73,
         tiers=_tiers(
             dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=300000, capacity=180),
         ),
         showtimes=[(3, 19, 30), (3, 22, 0)]),
]


def _summary_fa(text_en: str) -> str:
    return text_en


async def _seed_catalog(session: AsyncSession) -> tuple[dict, dict]:
    venues: dict[str, Venue] = {}
    for data in VENUES:
        venue = Venue(
            slug=data["slug"],
            name_fa=data["name_fa"],
            name_en=data["name_en"],
            city=data["city"],
            type=data["type"],
            capacity=data["capacity"],
            address_fa=data["address_fa"],
            address_en=data["address_en"],
            image=data["image"],
            gallery=["/images/experience-1.jpg", "/images/experience-2.jpg"],
            amenities=["parking", "foodDrink", "accessible"],
            about_fa=["سالنی مجهز با آکوستیک دقیق و دسترسی آسان."],
            about_en=["A well-equipped hall with precise acoustics and easy access."],
            map_lat=data["map_lat"],
            map_lng=data["map_lng"],
            phone="021-00000000",
        )
        session.add(venue)
        venues[data["slug"]] = venue
    await session.flush()

    artists: dict[str, Artist] = {}
    for data in ARTISTS:
        artist = Artist(
            slug=data["slug"],
            name_fa=data["name_fa"],
            name_en=data["name_en"],
            role_fa=data["role_fa"],
            role_en=data["role_en"],
            city=data["city"],
            image=data["image"],
            followers=data["followers"],
            bio_fa=data["bio_fa"],
            bio_en=data["bio_en"],
            genres_fa=data["genres_fa"],
            genres_en=data["genres_en"],
            gallery=["/images/artist-1.jpg", "/images/artist-2.jpg", "/images/artist-3.jpg"],
            verified=data["verified"],
        )
        session.add(artist)
        artists[data["slug"]] = artist
    await session.flush()
    return venues, artists


async def _seed_events(
    session: AsyncSession, organizers: dict[str, User], venues: dict, artists: dict
) -> dict[str, Event]:
    events: dict[str, Event] = {}
    for data in EVENTS:
        event = Event(
            slug=data["slug"],
            organizer_id=organizers[data["org"]].id,
            venue_id=venues[data["venue"]].id,
            title_fa=data["title_fa"],
            title_en=data["title_en"],
            subtitle_fa=data["subtitle_fa"],
            subtitle_en=data["subtitle_en"],
            description_fa=[
                "تجربه‌ای فراموش‌نشدنی با اجرای زنده، صدای شفاف و فضایی گرم.",
                "درها یک ساعت پیش از شروع باز می‌شوند.",
            ],
            description_en=[
                "An unforgettable night of live performance, crisp sound and a warm crowd.",
                "Doors open one hour before the show.",
            ],
            category=data["category"],
            city=data["city"],
            seating_mode=data["mode"],
            image=data["image"],
            banner=data["banner"],
            trailer_url=None,
            gallery=["/images/experience-1.jpg", "/images/experience-2.jpg"],
            duration=120,
            age_rating=0,
            language_fa="فارسی",
            language_en="Persian",
            genre_fa="پاپ",
            genre_en="Pop",
            rating=data.get("rating", 4.5),
            review_count=data.get("reviews", 0),
            status="past" if data.get("ended") else "on_sale",
            approval_status=data.get("approval", "approved"),
            trending=data.get("trending", False),
            featured=data.get("featured", False),
            premium=data.get("premium", False),
            tags_fa=["زنده", "ویژه"],
            tags_en=["Live", "Special"],
        )
        for slug in data.get("artists", []):
            event.artists.append(artists[slug])
        session.add(event)
        await session.flush()
        events[data["slug"]] = event

        for index, tier in enumerate(data["tiers"]):
            session.add(
                TicketTier(
                    event_id=event.id,
                    code=tier["code"],
                    color=tier["color"],
                    name_fa=tier["name_fa"],
                    name_en=tier["name_en"],
                    description_fa="",
                    description_en="",
                    price_toman=tier["price_toman"],
                    capacity=tier["capacity"],
                    perks_fa=["ورود اختصاصی"],
                    perks_en=["Priority entry"],
                    sort_order=index,
                )
            )
        await session.flush()

        for offset, hour, minute in data["showtimes"]:
            session.add(
                Showtime(
                    event_id=event.id,
                    start_at=_at(offset, hour, minute),
                    label_fa="",
                    label_en="",
                    hall=venues[data["venue"]].name_en,
                )
            )
        await session.flush()

        await session.refresh(event, ["tiers", "showtimes"])
        await _rebuild_inventory_and_seats(session, event)
        starts = [s.start_at for s in event.showtimes]
        event.start_date = min(starts)
        event.end_date = max(starts)
    await session.flush()
    return events


async def _seed_orders(
    session: AsyncSession,
    customer: User,
    events: dict[str, Event],
    picks: list[tuple[str, str | None, int]],
) -> None:
    """picks: list of (event_slug, tier_code, ticket_count)."""
    for event_slug, tier_code, count in picks:
        event = events[event_slug]
        showtime = event.showtimes[0]
        tier = next((t for t in event.tiers if t.code == tier_code), event.tiers[0])
        seats = (
            await session.execute(
                select(SeatInstance)
                .where(
                    SeatInstance.showtime_id == showtime.id,
                    SeatInstance.tier_id == tier.id,
                    SeatInstance.status == "available",
                )
                .limit(count)
            )
        ).scalars().all()

        subtotal = tier.price_toman * count
        fee = round(subtotal * settings.service_fee_rate)
        rate = settings.default_commission_rate
        commission = round(subtotal * rate / 100)
        order = Order(
            code=order_code(),
            user_id=customer.id,
            event_id=event.id,
            showtime_id=showtime.id,
            organizer_id=event.organizer_id,
            attendee_name=customer.full_name,
            attendee_phone=customer.phone or "",
            attendee_email=customer.email,
            subtotal_toman=subtotal,
            discount_toman=0,
            service_fee_toman=fee,
            total_toman=subtotal + fee,
            commission_rate=rate,
            commission_toman=commission,
            organizer_net_toman=subtotal - commission,
            status=OrderStatus.paid.value,
            shaparak_ref_id=f"Shaparak-{9000000 + order_code().__hash__() % 999999}",
            gate="A",
            paid_at=utcnow(),
        )
        session.add(order)
        await session.flush()

        for index, seat in enumerate(seats):
            code = ticket_code()
            session.add(
                Ticket(
                    code=code,
                    order_id=order.id,
                    event_id=event.id,
                    showtime_id=showtime.id,
                    tier_id=tier.id,
                    seat_instance_id=seat.id if seats else None,
                    seat_label=seat.label if seats else None,
                    qr_payload=qr_payload(code, event.slug, showtime.id),
                    attendee_name=customer.full_name,
                    status="valid",
                )
            )
            if seats:
                seat.status = "sold"
        inventory = (
            await session.execute(
                select(ShowtimeTier).where(
                    ShowtimeTier.showtime_id == showtime.id,
                    ShowtimeTier.tier_id == tier.id,
                )
            )
        ).scalar_one_or_none()
        if inventory is not None:
            inventory.sold_count += count

        await record_transaction(
            session,
            organizer_id=event.organizer_id,
            tx_type="sale",
            direction="credit",
            amount=order.organizer_net_toman,
            description=f"Ticket sale {order.code}",
            order_id=order.id,
            gross=subtotal,
            commission=commission,
            net=order.organizer_net_toman,
        )


async def seed_all(session: AsyncSession) -> None:
    if await _already_seeded(session):
        return
    logger.info("Seeding demo data…")

    # ── users ────────────────────────────────────────────────────────────────
    admin = await _make_user(session, full_name="مدیر پلتفرم آریوتیک", email="admin@aryotik.com",
                             phone="09120000001", role=UserRole.admin.value)
    cinema_org = await _make_user(session, full_name="مدیر سینما پارس", email="cinema@aryotik.com",
                                  phone="09120000002", role=UserRole.organizer.value)
    live_org = await _make_user(session, full_name="نیلوفر موسوی", email="live@aryotik.com",
                                phone="09120000003", role=UserRole.organizer.value)
    customer = await _make_user(session, full_name="سارا احمدی", email="sara.ahmadi@example.com",
                                phone="09121234567", role=UserRole.customer.value)
    await _make_user(session, full_name="امیر رضایی", email="amir@example.com",
                     phone="09121234568", role=UserRole.customer.value)
    gate_staff = await _make_user(session, full_name="نگهبان درب", email="staff@aryotik.com",
                                  phone="09120000009", role=UserRole.gate_staff.value)
    applicant = await _make_user(session, full_name="متقاضی همکاری", email="applicant@example.com",
                                 phone="09120000010", role=UserRole.customer.value)

    session.add_all(
        [
            OrganizerProfile(
                user_id=cinema_org.id,
                organization_name_fa="زنجیره سینمایی پارس",
                organization_name_en="Pars Cinema Chain",
                contact_phone=cinema_org.phone,
                sheba_iban="IR820170000000123456789012",
                bio="بزرگ‌ترین زنجیره سینمایی کشور.",
                status="approved",
                reviewed_at=utcnow(),
            ),
            OrganizerProfile(
                user_id=live_org.id,
                organization_name_fa="استودیو شب روشن",
                organization_name_en="Bright Night Studio",
                contact_phone=live_org.phone,
                sheba_iban="IR820170000000987654321098",
                bio="برگزارکننده کنسرت‌های بزرگ.",
                status="approved",
                reviewed_at=utcnow(),
            ),
            OrganizerProfile(
                user_id=applicant.id,
                organization_name_fa="گروه هنری نو",
                organization_name_en="New Arts Group",
                contact_phone=applicant.phone,
                sheba_iban="IR820170000000111122223333",
                bio="درخواست تازه برای همکاری.",
                status="pending",
            ),
        ]
    )
    await session.flush()

    # ── catalog ──────────────────────────────────────────────────────────────
    venues, artists = await _seed_catalog(session)

    # seat-map templates
    session.add(
        SeatMapTemplate(
            venue_id=venues["espinas-palace"].id,
            name="Espinas grand hall — template",
            description="Curved rows, centre stage, CIP front.",
            layout={
                "stage": "top",
                "rows": [{"label": "A", "seats": 18}, {"label": "B", "seats": 18}],
                "zones": [{"tier": "cip", "rows": ["A"]}, {"tier": "vip", "rows": ["B"]}],
            },
        )
    )
    await session.flush()

    # ── events ───────────────────────────────────────────────────────────────
    organizers = {"cinema": cinema_org, "live": live_org}
    events = await _seed_events(session, organizers, venues, artists)

    # ── promo codes ──────────────────────────────────────────────────────────
    session.add_all(
        [
            PromoCode(code="MELO20", discount_type="percent", value=20,
                      max_discount_toman=2000000, minimum_toman=0, is_active=True),
            PromoCode(code="NOWRUZ", discount_type="fixed", value=300000,
                      max_discount_toman=300000, minimum_toman=1000000, is_active=True),
            PromoCode(code="STUDENT10", discount_type="percent", value=10,
                      max_discount_toman=900000, minimum_toman=0, is_active=True),
        ]
    )

    # ── platform settings ────────────────────────────────────────────────────
    session.add(
        PlatformSetting(
            key="commissions",
            value={
                "global_rate_percent": settings.default_commission_rate,
                "category_rates": {
                    "cinema": 10.0,
                    "concert": 15.0,
                    "theater": 12.0,
                    "celebrity": 18.0,
                    "comedy": 12.0,
                    "festival": 15.0,
                },
            },
            description="Platform commission rates.",
        )
    )

    # ── CMS banners ──────────────────────────────────────────────────────────
    session.add_all(
        [
            CmsBanner(
                title_fa="فصل تازه رسید — منتظرترین شب‌های شهر را کشف کنید",
                title_en="The new season is here — discover the city's most anticipated nights.",
                subtitle_fa="از کنسرت‌های بزرگ تا اجراهای صمیمی",
                subtitle_en="From arena tours to intimate sessions",
                image="/images/hero-concert.jpg",
                target_url="/fa/events",
                badge_fa="ویژه", badge_en="Featured", is_active=True, sort_order=0,
            ),
            CmsBanner(
                title_fa="پیش‌فروش کنسرت‌های زمستان",
                title_en="Winter concert presale",
                subtitle_fa="با کد MELO20 تخفیف بگیرید",
                subtitle_en="Save with code MELO20",
                image="/images/hero-vip.jpg",
                target_url="/fa/categories/concerts",
                badge_fa="پیش‌فروش", badge_en="Presale", is_active=True, sort_order=1,
            ),
            CmsBanner(
                title_fa="سینما در دسترس شما",
                title_en="Cinema at your fingertips",
                subtitle_fa="سانس‌های تازه هر هفته",
                subtitle_en="Fresh screenings every week",
                image="/images/hero-cinema.jpg",
                target_url="/fa/categories/movies",
                badge_fa="سینما", badge_en="Cinema", is_active=True, sort_order=2,
            ),
        ]
    )

    # ── favorites ────────────────────────────────────────────────────────────
    for slug in ["masih-arash-live", "armin-zarei-tour", "celebrity-dinner"]:
        session.add(Favorite(user_id=customer.id, event_id=events[slug].id))

    # ── gate staff assignments ───────────────────────────────────────────────
    for slug in ["nasser-zeynali-live", "last-frame"]:
        session.add(
            GateStaffAssignment(
                staff_id=gate_staff.id, event_id=events[slug].id, created_by_id=live_org.id
            )
        )

    await session.commit()

    # ── sample paid orders (needs committed events for wallet) ───────────────
    await _seed_orders(
        session,
        customer,
        events,
        [
            ("nasser-zeynali-live", "cip", 2),
            ("zari-khanom-3", "vip", 1),
            ("last-frame", "cip", 2),
            ("benyamin-bahadori-night", "regular", 2),
        ],
    )

    # ── pending payout for admin review ──────────────────────────────────────
    session.add(
        PayoutRequest(
            code="PO-SEED0001",
            organizer_id=live_org.id,
            amount_toman=50_000_000,
            sheba_iban="IR820170000000987654321098",
            status="pending",
        )
    )
    await session.commit()
    logger.info("Demo data seeded.")
