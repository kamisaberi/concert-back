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
    points: int = 0,
) -> User:
    user = User(
        full_name=full_name,
        email=email,
        phone=phone,
        hashed_password=hash_password(PASSWORD),
        role=role,
        preferred_lang=lang,
        points=points,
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
    dict(slug="vahdat-hall", name_fa="تالار وحدت", name_en="Vahdat Hall",
         city="tehran", type="theater", capacity=900,
         address_fa="تهران، خیابان شهریار، تالار وحدت", address_en="Shahriar St, Vahdat Hall, Tehran",
         image="/images/venue-3.jpg", map_lat=35.7020, map_lng=51.4180),
    dict(slug="niavaran-cultural", name_fa="فرهنگسرای نیاوران", name_en="Niavaran Cultural Center",
         city="tehran", type="concert_hall", capacity=600,
         address_fa="تهران، نیاوران، فرهنگسرای نیاوران", address_en="Niavaran, Tehran",
         image="/images/venue-4.jpg", map_lat=35.8140, map_lng=51.4720),
    dict(slug="olympic-hotel", name_fa="هتل المپیک", name_en="Olympic Hotel",
         city="tehran", type="concert_hall", capacity=800,
         address_fa="تهران، بزرگراه همت، هتل المپیک", address_en="Hemmat Hwy, Olympic Hotel, Tehran",
         image="/images/venue-5.jpg", map_lat=35.7530, map_lng=51.3620),
    dict(slug="hafez-hall-shiraz", name_fa="تالار حافظ شیراز", name_en="Hafez Hall Shiraz",
         city="shiraz", type="theater", capacity=500,
         address_fa="شیراز، خیابان حافظ", address_en="Hafez St, Shiraz",
         image="/images/venue-6.jpg", map_lat=29.6260, map_lng=52.5310),
    dict(slug="tabriz-parvin", name_fa="تالار پروین اعتصامی", name_en="Parvin Etesami Hall",
         city="tabriz", type="theater", capacity=400,
         address_fa="تبریز، خیابان آبرسان", address_en="Abrasan St, Tabriz",
         image="/images/venue-1.jpg", map_lat=38.0730, map_lng=46.2900),
    dict(slug="gorgan-golestan", name_fa="تالار گلستان گرگان", name_en="Golestan Hall Gorgan",
         city="gorgan", type="concert_hall", capacity=350,
         address_fa="گرگان، خیابان شهید بهشتی", address_en="Beheshti St, Gorgan",
         image="/images/venue-2.jpg", map_lat=36.8420, map_lng=54.4340),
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
    dict(slug="googoosh", name_fa="گوگوش", name_en="Googoosh",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-7.jpg",
         followers="5.2M", city="tehran", verified=True,
         bio_fa=["اسطوره موسیقی پاپ ایران با شش دهه اجرا."], bio_en=["A legendary voice of Iranian pop across six decades."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="ebi", name_fa="ابی", name_en="Ebi",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-8.jpg",
         followers="4.1M", city="tehran", verified=True,
         bio_fa=["صدای ماندگار پاپ ایران."], bio_en=["An enduring voice of Persian pop."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="shadmehr", name_fa="شادمهر عقیلی", name_en="Shadmehr Aghili",
         role_fa="خواننده و آهنگساز", role_en="Singer-songwriter", image="/images/artist-1.jpg",
         followers="3.8M", city="tehran", verified=True,
         bio_fa=["خواننده، نوازنده و آهنگساز پرطرفدار."], bio_en=["Beloved singer, instrumentalist and composer."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="mohsen-yeganeh", name_fa="محسن یگانه", name_en="Mohsen Yeganeh",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-2.jpg",
         followers="3.3M", city="tehran", verified=True,
         bio_fa=["از پرطرفدارترین خواننده‌های پاپ دهه اخیر."], bio_en=["One of the most popular pop vocalists of recent years."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="reza-sadeghi", name_fa="رضا صادقی", name_en="Reza Sadeghi",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-3.jpg",
         followers="2.9M", city="tehran", verified=True,
         bio_fa=["خواننده پاپ با اجراهای پرانرژی."], bio_en=["An energetic pop performer."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="homayoun-shajarian", name_fa="همایون شجریان", name_en="Homayoun Shajarian",
         role_fa="خواننده سنتی", role_en="Classical vocalist", image="/images/artist-4.jpg",
         followers="2.6M", city="tehran", verified=True,
         bio_fa=["خواننده موسیقی سنتی و تلفیقی."], bio_en=["A master of classical and fusion Persian music."],
         genres_fa=["سنتی", "تلفیقی"], genres_en=["Classical", "Fusion"]),
    dict(slug="ali-zand-vakili", name_fa="علی زند وکیلی", name_en="Ali Zand Vakili",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-5.jpg",
         followers="1.4M", city="tehran", verified=True,
         bio_fa=["صدای گرم صحنه پاپ و تلفیقی."], bio_en=["A warm presence in pop and fusion."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="sattar", name_fa="ستار", name_en="Sattar",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-6.jpg",
         followers="2.2M", city="tehran", verified=True,
         bio_fa=["از پیشگامان موسیقی پاپ ایران."], bio_en=["A pioneer of Iranian pop music."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="kourosh-yaghmaei", name_fa="کوروش یغمایی", name_en="Kourosh Yaghmaei",
         role_fa="خواننده و گیتاریست", role_en="Singer & guitarist", image="/images/artist-7.jpg",
         followers="1.1M", city="tehran", verified=True,
         bio_fa=["پدر راک ایرانی."], bio_en=["The father of Iranian rock."],
         genres_fa=["راک"], genres_en=["Rock"]),
    dict(slug="maziar-fallahi", name_fa="مازیار فلاحی", name_en="Maziar Fallahi",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-8.jpg",
         followers="980K", city="tehran", verified=False,
         bio_fa=["خواننده و آهنگساز جوان."], bio_en=["A rising singer-songwriter."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
    dict(slug="mahsa-navab", name_fa="مهسا نواب", name_en="Mahsa Navab",
         role_fa="خواننده", role_en="Vocalist", image="/images/artist-1.jpg",
         followers="640K", city="isfahan", verified=False,
         bio_fa=["صدای تازه موسیقی پاپ اصفهان."], bio_en=["A fresh voice from Isfahan."],
         genres_fa=["پاپ"], genres_en=["Pop"]),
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
    dict(slug="zari-khanom-3", org="theater", venue="areke-iranian", category="theater",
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
    dict(slug="googoosh-legend-live", org="live", venue="espinas-palace", category="concert", city="tehran", mode="seated", image="/images/poster-naser.jpg", banner="/images/hero-concert.jpg",
         title_fa="گوگوش — افسانه زنده", title_en="Googoosh — Legend Live", subtitle_fa="دو شب ویژه", subtitle_en="Two special nights", trending=True, featured=True, premium=True, rating=4.9, reviews=2104,
         artists=["googoosh"],
         tiers=_tiers(dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=3000000, capacity=120), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1800000, capacity=260), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=1100000, capacity=620)),
         showtimes=[(12, 21, 30), (13, 21, 30)]),
    dict(slug="ebi-tehran-night", org="live", venue="milad-tower", category="concert", city="tehran", mode="seated", image="/images/poster-majid.jpg", banner="/images/hero-concert.jpg",
         title_fa="ابی — شب تهران", title_en="Ebi — Tehran Night", subtitle_fa="اجرای ویژه", subtitle_en="A special performance", featured=True, premium=True, rating=4.8, reviews=1560,
         artists=["ebi"],
         tiers=_tiers(dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=2700000, capacity=100), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1600000, capacity=300), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=950000, capacity=700)),
         showtimes=[(22, 20, 30)]),
    dict(slug="shadmehr-tour", org="live", venue="olympic-hotel", category="concert", city="tehran", mode="seated", image="/images/poster-armin.jpg", banner="/images/hero-concert.jpg",
         title_fa="تور شادمهر عقیلی", title_en="Shadmehr Aghili Tour", subtitle_fa="اجرای تک‌شب", subtitle_en="One-night show", trending=True, rating=4.7, reviews=880,
         artists=["shadmehr"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1500000, capacity=250), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=850000, capacity=500)),
         showtimes=[(16, 21, 0)]),
    dict(slug="mohsen-yeganeh-live", org="live", venue="vahdat-hall", category="concert", city="tehran", mode="seated", image="/images/poster-benyamin.jpg", banner="/images/hero-concert.jpg",
         title_fa="محسن یگانه — زنده", title_en="Mohsen Yeganeh — Live", subtitle_fa="دو شب", subtitle_en="Two nights", featured=True, rating=4.7, reviews=1023,
         artists=["mohsen-yeganeh"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1300000, capacity=200), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=750000, capacity=600)),
         showtimes=[(9, 21, 0), (10, 21, 0)]),
    dict(slug="reza-sadeghi-night", org="live", venue="mahak-hall", category="concert", city="tehran", mode="non_seated", image="/images/poster-avan.jpg", banner="/images/hero-vip.jpg",
         title_fa="شب رضا صادقی", title_en="Reza Sadeghi Night", subtitle_fa="ایستاده", subtitle_en="Standing", rating=4.5, reviews=540,
         artists=["reza-sadeghi"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP pass", price_toman=1100000, capacity=150), dict(code="regular", color="regular", name_fa="ایستاده", name_en="Standing", price_toman=550000, capacity=400)),
         showtimes=[(5, 21, 30)]),
    dict(slug="homayoun-orchestra", org="live", venue="vahdat-hall", category="concert", city="tehran", mode="seated", image="/images/poster-hamim.jpg", banner="/images/hero-theater.jpg",
         title_fa="همایون شجریان و ارکستر", title_en="Homayoun Shajarian & Orchestra", subtitle_fa="شب موسیقی سنتی", subtitle_en="An evening of classical music", premium=True, rating=4.9, reviews=760,
         artists=["homayoun-shajarian"],
         tiers=_tiers(dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=2400000, capacity=80), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1500000, capacity=220), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=900000, capacity=500)),
         showtimes=[(26, 20, 0)]),
    dict(slug="ali-zand-isfahan", org="live", venue="isfahan-city-center", category="concert", city="isfahan", mode="seated", image="/images/poster-armin.jpg", banner="/images/hero-concert.jpg",
         title_fa="علی زند وکیلی در اصفهان", title_en="Ali Zand Vakili in Isfahan", subtitle_fa="اجرای اصفهان", subtitle_en="Isfahan show", rating=4.4, reviews=290,
         artists=["ali-zand-vakili"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1200000, capacity=120), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=650000, capacity=260)),
         showtimes=[(11, 20, 30)]),
    dict(slug="sattar-farewell", org="live", venue="espinas-palace", category="concert", city="tehran", mode="seated", image="/images/poster-naser.jpg", banner="/images/hero-concert.jpg",
         title_fa="ستار — شبی برای یادها", title_en="Sattar — A Night to Remember", subtitle_fa="اجرای ویژه", subtitle_en="A special evening", featured=True, premium=True, rating=4.8, reviews=640,
         artists=["sattar"],
         tiers=_tiers(dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=2600000, capacity=90), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1500000, capacity=240), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=950000, capacity=560)),
         showtimes=[(28, 21, 0)]),
    dict(slug="kourosh-yaghmaei-legend", org="live", venue="niavaran-cultural", category="concert", city="tehran", mode="seated", image="/images/poster-avan.jpg", banner="/images/hero-concert.jpg",
         title_fa="کوروش یغمایی — راک ایرانی", title_en="Kourosh Yaghmaei — Persian Rock", subtitle_fa="اسطوره راک", subtitle_en="A rock legend", rating=4.6, reviews=310,
         artists=["kourosh-yaghmaei"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1400000, capacity=150), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=800000, capacity=350)),
         showtimes=[(19, 21, 0)]),
    dict(slug="maziar-fallahi-live", org="live", venue="mahak-hall", category="concert", city="tehran", mode="hybrid", image="/images/poster-armin.jpg", banner="/images/hero-concert.jpg",
         title_fa="مازیار فلاحی — اجرای زنده", title_en="Maziar Fallahi — Live", subtitle_fa="ترکیبی", subtitle_en="Seated + standing", rating=4.3, reviews=180,
         artists=["maziar-fallahi"],
         tiers=_tiers(dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=1800000, capacity=60), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1100000, capacity=160), dict(code="regular", color="regular", name_fa="ایستاده", name_en="Standing", price_toman=600000, capacity=300)),
         showtimes=[(8, 21, 0)]),
    dict(slug="hamlet-tehran", org="theater", venue="vahdat-hall", category="theater", city="tehran", mode="seated", image="/images/poster-hamim.jpg", banner="/images/hero-theater.jpg",
         title_fa="هملت", title_en="Hamlet", subtitle_fa="نمایشنامه شکسپیر", subtitle_en="Shakespeare's tragedy", trending=True, rating=4.8, reviews=420,
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1000000, capacity=200), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=550000, capacity=600)),
         showtimes=[(6, 19, 30), (7, 19, 30)]),
    dict(slug="the-mousetrap", org="theater", venue="rudaki-hall", category="theater", city="tehran", mode="seated", image="/images/poster-comedy.jpg", banner="/images/hero-theater.jpg",
         title_fa="تلّه موش", title_en="The Mousetrap", subtitle_fa="معمایی آگاتا کریستی", subtitle_en="An Agatha Christie mystery", rating=4.6, reviews=210,
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=850000, capacity=80), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=450000, capacity=280)),
         showtimes=[(13, 19, 0)]),
    dict(slug="le-mis-musical", org="theater", venue="areke-iranian", category="theater", city="tehran", mode="seated", image="/images/poster-hamim.jpg", banner="/images/hero-theater.jpg",
         title_fa="بینوایان — موزیکال", title_en="Les Misérables — Musical", subtitle_fa="موزیکال بزرگ", subtitle_en="The grand musical", featured=True, rating=4.9, reviews=530,
         tiers=_tiers(dict(code="cip", color="cip", name_fa="تجربه CIP", name_en="CIP experience", price_toman=1500000, capacity=60), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=950000, capacity=120), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=500000, capacity=240)),
         showtimes=[(24, 19, 30)]),
    dict(slug="standup-night", org="cinema", venue="mahak-hall", category="comedy", city="tehran", mode="non_seated", image="/images/poster-comedy.jpg", banner="/images/hero-vip.jpg",
         title_fa="شب استندآپ", title_en="Stand-up Night", subtitle_fa="خنده‌دارترین شب", subtitle_en="The funniest night", trending=True, rating=4.6, reviews=340,
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP pass", price_toman=800000, capacity=100), dict(code="regular", color="regular", name_fa="ایستاده", name_en="Standing", price_toman=400000, capacity=350)),
         showtimes=[(4, 21, 0)]),
    dict(slug="improv-cup", org="cinema", venue="areke-iranian", category="comedy", city="tehran", mode="seated", image="/images/poster-comedy.jpg", banner="/images/hero-theater.jpg",
         title_fa="جام بداهه", title_en="Improv Cup", subtitle_fa="مسابقه بداهه", subtitle_en="Improv competition", rating=4.4, reviews=120,
         tiers=_tiers(dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=350000, capacity=200)),
         showtimes=[(9, 20, 0)]),
    dict(slug="dune-premiere", org="cinema", venue="iran-mall-cinema", category="cinema", city="tehran", mode="seated", image="/images/poster-cinema-1.jpg", banner="/images/hero-cinema.jpg",
         title_fa="تل‌ماسه: بخش دوم", title_en="Dune: Part Two", subtitle_fa="اکران ویژه", subtitle_en="Special screening", trending=True, featured=True, rating=4.7, reviews=880,
         tiers=_tiers(dict(code="cip", color="cip", name_fa="صندلی لانژ", name_en="Lounge seat", price_toman=620000, capacity=80), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=420000, capacity=160)),
         showtimes=[(1, 18, 0), (1, 21, 0)]),
    dict(slug="oppenheimer-retro", org="cinema", venue="isfahan-city-center", category="cinema", city="isfahan", mode="seated", image="/images/poster-cinema-2.jpg", banner="/images/hero-cinema.jpg",
         title_fa="اوپنهایمر — بازنمایی", title_en="Oppenheimer — Retro", subtitle_fa="نمایش دوباره", subtitle_en="Retro screening", rating=4.5, reviews=260,
         tiers=_tiers(dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=320000, capacity=180)),
         showtimes=[(2, 20, 0)]),
    dict(slug="persian-classics", org="cinema", venue="iran-mall-cinema", category="cinema", city="tehran", mode="seated", image="/images/poster-cinema-1.jpg", banner="/images/hero-cinema.jpg",
         title_fa="کلاسیک‌های سینمای ایران", title_en="Persian Cinema Classics", subtitle_fa="مرور آثار", subtitle_en="A retrospective", rating=4.3, reviews=140,
         tiers=_tiers(dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=280000, capacity=150)),
         showtimes=[(3, 19, 0), (3, 21, 30)]),
    dict(slug="tehran-music-week", org="live", venue="niavaran-cultural", category="festival", city="tehran", mode="non_seated", image="/images/poster-festival.jpg", banner="/images/hero-concert.jpg",
         title_fa="هفته موسیقی تهران", title_en="Tehran Music Week", subtitle_fa="سه روز جشن", subtitle_en="Three days of celebration", featured=True, rating=4.6, reviews=210,
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP pass", price_toman=1600000, capacity=200), dict(code="regular", color="regular", name_fa="بلیت روزانه", name_en="Day pass", price_toman=700000, capacity=500)),
         showtimes=[(32, 18, 0)]),
    dict(slug="shiraz-film-festival", org="cinema", venue="hafez-hall-shiraz", category="festival", city="shiraz", mode="non_seated", image="/images/poster-festival.jpg", banner="/images/hero-cinema.jpg",
         title_fa="جشنواره فیلم شیراز", title_en="Shiraz Film Festival", subtitle_fa="نمایش فیلم‌های منتخب", subtitle_en="Selected screenings", rating=4.4, reviews=95,
         tiers=_tiers(dict(code="regular", color="regular", name_fa="بلیت روزانه", name_en="Day pass", price_toman=500000, capacity=400)),
         showtimes=[(35, 17, 0)]),
    dict(slug="meet-googoosh", org="live", venue="olympic-hotel", category="celebrity", city="tehran", mode="seated", image="/images/artist-7.jpg", banner="/images/hero-vip.jpg",
         title_fa="نشست صمیمی با گوگوش", title_en="An Intimate Evening with Googoosh", subtitle_fa="تجربه محدود", subtitle_en="A limited experience", premium=True, rating=5.0, reviews=60,
         artists=["googoosh"],
         tiers=_tiers(dict(code="cip", color="cip", name_fa="میز VIP", name_en="VIP table", price_toman=4000000, capacity=40), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=2800000, capacity=90)),
         showtimes=[(15, 20, 0)]),
    dict(slug="vip-gala-night", org="live", venue="espinas-palace", category="celebrity", city="tehran", mode="seated", image="/images/artist-8.jpg", banner="/images/hero-vip.jpg",
         title_fa="گالای ویژه شب", title_en="VIP Gala Night", subtitle_fa="شام و اجرا", subtitle_en="Dinner & show", premium=True, rating=4.8, reviews=44,
         tiers=_tiers(dict(code="cip", color="cip", name_fa="میز VIP", name_en="VIP table", price_toman=3500000, capacity=50), dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=2500000, capacity=110)),
         showtimes=[(27, 20, 30)]),
    dict(slug="gorgan-live-night", org="live", venue="gorgan-golestan", category="concert", city="gorgan", mode="seated", image="/images/poster-armin.jpg", banner="/images/hero-concert.jpg",
         title_fa="شب زنده گرگان", title_en="Gorgan Live Night", subtitle_fa="اجرای شمال", subtitle_en="A northern show", rating=4.2, reviews=70,
         artists=["mahsa-navab"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=900000, capacity=80), dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=450000, capacity=200)),
         showtimes=[(10, 21, 0)]),
    dict(slug="tabriz-theater-festival", org="theater", venue="tabriz-parvin", category="theater", city="tabriz", mode="seated", image="/images/poster-hamim.jpg", banner="/images/hero-theater.jpg",
         title_fa="جشنواره تئاتر تبریز", title_en="Tabriz Theater Festival", subtitle_fa="نمایش‌های منتخب", subtitle_en="Selected plays", rating=4.3, reviews=60,
         tiers=_tiers(dict(code="regular", color="regular", name_fa="رده عادی", name_en="Regular", price_toman=400000, capacity=300)),
         showtimes=[(21, 19, 0)]),
    dict(slug="isfahan-mahsa-live", org="live", venue="isfahan-city-center", category="concert", city="isfahan", mode="non_seated", image="/images/poster-avan.jpg", banner="/images/hero-concert.jpg",
         title_fa="مهسا نواب — اصفهان", title_en="Mahsa Navab — Isfahan", subtitle_fa="اجرای ایستاده", subtitle_en="Standing show", approval="pending", rating=4.1, reviews=30,
         artists=["mahsa-navab"],
         tiers=_tiers(dict(code="regular", color="regular", name_fa="بلیت ایستاده", name_en="Standing", price_toman=600000, capacity=300)),
         showtimes=[(29, 20, 30)]),
    dict(slug="navan-tabriz", org="live", venue="tabriz-parvin", category="concert", city="tabriz", mode="hybrid", image="/images/poster-avan.jpg", banner="/images/hero-concert.jpg",
         title_fa="گروه نوان در تبریز", title_en="Navan Band in Tabriz", subtitle_fa="ترکیبی", subtitle_en="Seated + standing", approval="draft", rating=4.0, reviews=12,
         artists=["navan-band"],
         tiers=_tiers(dict(code="vip", color="vip", name_fa="بلیت ویژه", name_en="VIP seat", price_toman=1000000, capacity=120), dict(code="regular", color="regular", name_fa="ایستاده", name_en="Standing", price_toman=500000, capacity=300)),
         showtimes=[(40, 20, 0)]),
]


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

        for seat in seats:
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
    await _make_user(session, full_name="مدیر پلتفرم آریوتیک", email="admin@aryotik.com",
                     phone="09120000001", role=UserRole.admin.value)
    cinema_org = await _make_user(session, full_name="مدیر سینما پارس", email="cinema@aryotik.com",
                                  phone="09120000002", role=UserRole.organizer.value)
    live_org = await _make_user(session, full_name="نیلوفر موسوی", email="live@aryotik.com",
                                phone="09120000003", role=UserRole.organizer.value)
    theater_org = await _make_user(session, full_name="مدیر تئاتر شهر", email="theater@aryotik.com",
                                   phone="09120000004", role=UserRole.organizer.value)
    customer = await _make_user(session, full_name="سارا احمدی", email="sara.ahmadi@example.com",
                                phone="09121234567", role=UserRole.customer.value, points=1280)
    amir = await _make_user(session, full_name="امیر رضایی", email="amir@example.com",
                            phone="09121234568", role=UserRole.customer.value, points=640)
    negar = await _make_user(session, full_name="نگار کریمی", email="negar@example.com",
                             phone="09121234569", role=UserRole.customer.value, points=320)
    hossein = await _make_user(session, full_name="حسین نادری", email="hossein@example.com",
                               phone="09121234570", role=UserRole.customer.value, points=180)
    mahsa = await _make_user(session, full_name="مهسا شریفی", email="mahsa@example.com",
                             phone="09121234571", role=UserRole.customer.value, points=90)
    kian = await _make_user(session, full_name="کیان مرادی", email="kian@example.com",
                            phone="09121234572", role=UserRole.customer.value, points=60)
    roya = await _make_user(session, full_name="رویا تهرانی", email="roya@example.com",
                            phone="09121234573", role=UserRole.customer.value, points=450)
    sam = await _make_user(session, full_name="سام رضایی", email="sam@example.com",
                           phone="09121234574", role=UserRole.customer.value, points=210)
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
            OrganizerProfile(
                user_id=theater_org.id,
                organization_name_fa="گروه تئاتر شهر",
                organization_name_en="Shahr Theater Group",
                contact_phone=theater_org.phone,
                sheba_iban="IR820170000000444455556666",
                bio="تولیدکننده نمایش‌های صحنه‌ای و موزیکال.",
                status="approved",
                reviewed_at=utcnow(),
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
    organizers = {"cinema": cinema_org, "live": live_org, "theater": theater_org}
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

    # ── bulk orders across customers & events (rich dashboards) ──────────────
    extra_customers = [amir, negar, hossein, mahsa, kian, roya, sam]
    extra_picks = [
        ("dune-premiere", "cip", 2),
        ("googoosh-legend-live", "vip", 2),
        ("hamlet-tehran", "regular", 2),
        ("shadmehr-tour", "regular", 3),
        ("standup-night", "regular", 2),
        ("mohsen-yeganeh-live", "vip", 1),
        ("ebi-tehran-night", "regular", 2),
        ("le-mis-musical", "vip", 2),
        ("homayoun-orchestra", "regular", 1),
        ("persian-classics", "regular", 3),
        ("googoosh-legend-live", "cip", 1),
        ("tehran-music-week", "regular", 2),
        ("zari-khanom-3", "regular", 2),
        ("shab-show", "vip", 2),
        ("sattar-farewell", "regular", 2),
        ("dune-premiere", "regular", 3),
        ("the-mousetrap", "regular", 2),
        ("kourosh-yaghmaei-legend", "regular", 2),
        ("celebrity-dinner", "vip", 1),
        ("meet-googoosh", "vip", 2),
        ("reza-sadeghi-night", "regular", 2),
        ("oppenheimer-retro", "regular", 2),
        ("improv-cup", "regular", 2),
    ]
    for index, (slug, tier_code, count) in enumerate(extra_picks):
        await _seed_orders(
            session, extra_customers[index % len(extra_customers)], events,
            [(slug, tier_code, count)],
        )

    # ── pending payout for admin review ──────────────────────────────────────
    session.add(
        PayoutRequest(
            code="PO-SEED0001",
            organizer_id=live_org.id,
            amount_toman=2_000_000,
            sheba_iban="IR820170000000987654321098",
            status="pending",
        )
    )
    await session.commit()
    logger.info("Demo data seeded.")
