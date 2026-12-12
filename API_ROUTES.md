# Aryotik Backend — API Routes Reference

**Base URL:** `http://localhost:8000`
**API prefix:** `/api/v1`
**Interactive docs:** `/docs` (Swagger UI) · `/redoc` (ReDoc) · `/openapi.json`

All request/response bodies are JSON. Authenticated endpoints require a
`Authorization: Bearer <access_token>` header.

**Language resolution:** public read endpoints read `?lang=fa|en` first, then
the `Accept-Language` header, defaulting to `fa`. Bilingual display fields are
returned as `{"fa": "...", "en": "..."}` objects (and lists as `{fa:[], en:[]}`),
while write endpoints accept paired `*_fa` / `*_en` fields.

---

## 1. Roles & permissions

| Role | Description | Key capabilities |
| :--- | :--- | :--- |
| `customer` | Default role on signup | Browse, favorite, lock seats, pay, view/download tickets, order history, apply to become an organizer |
| `organizer` | Event creator | Create/edit events, configure tiers/showtimes, analytics, promo codes, wallet & payouts, manage gate staff |
| `admin` | Platform super-admin | Approve organizers/events, build venues & seat maps, refunds, commissions, payouts, users, CMS |
| `gate_staff` | Door scanner staff | Scan QR tickets for assigned showtimes only |

A customer becomes an `organizer` automatically when their application is
approved (`PATCH /admin/approvals/organizers/{id}`).

---

## 2. Authentication & account

| Method & Route | Role | Request | Response |
| :--- | :--- | :--- | :--- |
| `POST /auth/otp/request` | Public | `{ "phone_number": "09121234567" }` | `{ message, expires_in_seconds, otp_hint? }` — SMS is mocked; in dev the code is `1234` and logged to the terminal |
| `POST /auth/otp/verify` | Public | `{ "phone_number", "otp_code", "preferred_lang"? }` | `{ access_token, refresh_token, token_type, user, is_new_user }` (creates the account on first login) |
| `POST /auth/login/email` | Public | `{ "email", "password" }` | `{ access_token, refresh_token, token_type, user, is_new_user }` |
| `POST /auth/register/email` | Public | `{ "full_name", "email", "password", "preferred_lang"?, "phone_number"? }` | `{ access_token, refresh_token, user, is_new_user }` (201) |
| `POST /auth/refresh` | Public | `{ "refresh_token" }` | `{ access_token, refresh_token, token_type }` |
| `GET /users/me` | Any auth | — | Full profile incl. `role`, `points`, and `organizer` profile when present |
| `PATCH /users/me` | Any auth | `{ "full_name"?, "email"?, "preferred_lang"?, "city"?, "avatar_url"? }` | Updated profile |
| `POST /users/favorites/{event_id}` | Any auth | — | `{ "is_favorited": true \| false }` (toggles) |
| `GET /users/favorites?page&limit` | Any auth | — | `{ items: [EventSummary], pagination }` |

---

## 3. Public discovery

### `GET /public/home`
Query: `city?` · Returns `{ hero_banners[], categories[], cities[], featured_events[], trending_events[], vip_celebrity_events[], cinema_now_showing[], concert_events[], popular_venues[] }`.

### `GET /public/events`
Query: `lang?`, `category?`, `city?`, `search?`, `date_from?`, `date_to?`,
`min_price?`, `max_price?`, `artist_id?`, `status?`, `sort?`
(`recommended|trending|date|date_desc|rating`), `page`, `limit`.
Returns `{ items: [EventSummary], pagination }`.

`EventSummary` = `{ id, slug, title{fa,en}, subtitle, category, city, mode,
status, approval_status, image, banner, rating, review_count, date, end_date,
organizer{fa,en}, venue{id,slug,name{fa,en},city}, artists[], starting_price_toman,
availability{total,sold,remaining,is_sold_out}, tiers[], showtimes[], trending,
featured, premium, tags{fa,en} }`.

### `GET /public/events/{slug}`
Returns `EventDetail` = `EventSummary` + `{ description{fa,en}, trailer_url,
duration, age_rating, language{fa,en}, genre{fa,en}, gallery[], organizer_id,
venue_id, seat_map_id }`.

### `GET /public/venues` · `GET /public/venues/{slug}`
List (query `city?`, `type?`, `page`) or detail with `upcoming_events[]`.

### `GET /public/artists` · `GET /public/artists/{slug}`
List (query `search?`) or detail with `bio`, `genres`, `gallery`, `upcoming_events[]`.

### `GET /public/categories` · `GET /public/cities`
Static taxonomy used by the storefront navigation.

---

## 4. Booking — seat map, tiers & 10-minute locking

### `GET /booking/showtimes/{showtime_id}/availability`
Public. Returns:
```json
{
  "showtime_id": 1, "event_id": 3, "event_slug": "nasser-zeynali-live",
  "seating_mode": "seated",
  "stage_label": "stage",
  "seat_map_layout": { "stage_label": "stage", "rows": [ { "label": "A", "seats": [ {"id":1,"row":"A","number":1,"tier_id":5,"status":"available","price_toman":2200000,"accessible":true} ] } ] },
  "tiers": [ { "id": 5, "code": "cip", "color": "cip", "name": {"fa":"","en":""}, "price_toman": 2200000, "capacity": 120, "sold": 3, "locked": 1, "remaining": 116 } ],
  "seats": [ { "seat_id": 1, "row": "A", "number": 1, "tier_id": 5, "tier_code": "cip", "status": "available", "accessible": true, "price_toman": 2200000 } ],
  "server_time": "2026-12-12T10:00:00Z"
}
```

### `POST /booking/reservations` — Role: `customer+`
Request (seated, general or hybrid — mix as needed):
```json
{
  "showtime_id": 1,
  "seat_ids": [1, 2],
  "tier_quantities": [ { "tier_id": 9, "qty": 1 } ]
}
```
Atomically locks seats (`UPDATE ... WHERE status='available'`) and reserves tier
capacity. Returns `Reservation` (see below) with `expires_at`, `remaining_seconds`
(600) and `final_amount_toman`. Conflicts: `409 seat_taken` / `409 insufficient_inventory`.

```json
{
  "id": 12, "reservation_id": "ARY-R-9F3A2B", "status": "active",
  "showtime_id": 1,
  "subtotal_toman": 4400000, "discount_toman": 0, "service_fee_toman": 132000,
  "total_toman": 4532000, "promo_code": null,
  "items": [ { "id": 1, "kind": "seat", "tier_id": 5, "tier_name": {"fa":"","en":""}, "tier_color":"cip", "seat_instance_id": 1, "seat_label": "A-1", "quantity": 1, "unit_price_toman": 2200000, "line_total_toman": 2200000 } ],
  "expires_at": "2026-12-12T10:10:00Z", "created_at": "2026-12-12T10:00:00Z",
  "remaining_seconds": 600, "final_amount_toman": 4532000
}
```

| Method & Route | Role | Request | Response |
| :--- | :--- | :--- | :--- |
| `GET /booking/reservations/{id}` | `customer+` (owner) | — | Reservation with live `remaining_seconds` |
| `DELETE /booking/reservations/{id}` | `customer+` (owner) | — | `{ status: "released", reservation_id }` (frees seats immediately) |
| `POST /booking/reservations/{id}/promo` | `customer+` (owner) | `{ "promo_code": "MELO20" }` | `{ is_valid, discount_amount_toman, new_final_amount_toman, message, subtotal_toman, service_fee_toman }` |
| `DELETE /booking/reservations/{id}/promo` | `customer+` (owner) | - | Clears the promo and restores pre-discount totals |

Promo codes seeded: `MELO20` (20%, cap 2,000,000), `NOWRUZ` (fixed 300,000,
min 1,000,000), `STUDENT10` (10%, cap 900,000).

> A background task releases expired holds every 30 s (configurable).

---

## 5. Checkout & Shaparak payment

### `POST /checkout/initiate-shaparak` — Role: `customer+`
Request:
```json
{ "reservation_id": 12, "attendee_name": "Sara Ahmadi",
  "attendee_phone": "09121234567", "attendee_email": "sara@example.com",
  "accepted_terms": true }
```
Creates a `pending` order, computes commission/net split, and returns:
```json
{ "order_id": 5, "order_code": "ARY-87642",
  "payment_gateway_url": "http://localhost:8000/api/v1/payments/shaparak/mock-page?authority=...",
  "shaparak_token": "ceee5018...", "amount_toman": 4532000,
  "reservation_expires_at": "2026-12-12T10:10:00Z" }
```

### `POST /payments/shaparak/callback` — Public (bank webhook)
Request: `{ "authority": "...", "ref_num"?": "...", "state": "OK"|"NOK", "card_pan"? }`
Returns:
```json
{ "payment_status": "success" | "failed" | "already_paid", "order": OrderDetail }
```
On success: seats → `sold`, tier inventory incremented, QR tickets generated,
organizer wallet credited, order → `paid`. On failure/expiry: seats released.

### Mock PSP (local testing)
| Method & Route | Description |
| :--- | :--- |
| `GET /payments/shaparak/mock-page?authority=` | HTML simulator with **پرداخت موفق / پرداخت ناموفق** buttons |
| `GET /payments/shaparak/mock-complete?authority=&outcome=success\|fail` | Confirms/fails payment and shows a return link to the frontend |
| `GET /payments/shaparak/mock-redirect?authority=` | Convenience redirect to the mock page |

---

## 6. Orders & e-tickets

| Method & Route | Role | Request | Response |
| :--- | :--- | :--- | :--- |
| `GET /orders/me?status&page&limit` | Any auth | — | `{ items: [OrderSummary], pagination }` |
| `GET /orders/me/{order_id}` | Any auth (owner) | — | `OrderDetail` incl. `tickets[]` |
| `GET /orders/me/by-code/{code}` | Any auth (owner) | — | `OrderDetail` by order code (used by the checkout result page) |
| `GET /tickets/me?filter=all\|upcoming\|past` | Any auth | — | `{ items: [Ticket], count }` |
| `GET /tickets/{ticket_id}/pdf?lang=fa\|en` | Any auth (owner) | — | `application/pdf` — bilingual branded e-ticket with QR |

`Ticket` = `{ id, ticket_code, order_id, status, event_id, event_slug,
event_title{fa,en}, event_image, showtime_id, date, venue{fa,en},
tier_name{fa,en}, tier_color, seat_label, attendee_name, qr_payload,
is_checked_in, checked_in_at }`.

---

## 7. Organizer portal — Role: `organizer` (or `admin`)

| Method & Route | Role | Request / Query | Response |
| :--- | :--- | :--- | :--- |
| `POST /organizer/apply` | `customer` | `{ organization_name_fa, organization_name_en, contact_phone, sheba_iban, bio?, sample_event_type? }` | `{ application_id, status: "pending_approval" }` (201) |
| `GET /organizer/dashboard` | `organizer` | `date_range=7d\|30d\|90d\|1y\|all` | KPIs: `gross_sales_toman`, `total_commission_paid_toman`, `net_sales_toman`, `net_wallet_balance_toman`, `pending_payouts_toman`, `total_tickets_sold`, `active_events_count`, `pending_approval_events_count`, `average_ticket_toman`, `daily_sales_chart[]`, `tier_breakdown[]` |
| `GET /organizer/events` | `organizer` | `status=draft\|pending\|approved\|rejected\|live\|ended`, `page` | `{ items:[EventSummary + {sold, gross_toman, tiers_count}], pagination }` |
| `POST /organizer/events` | `organizer` | `EventCreate` (see below) | `EventDetail` (201) |
| `GET /organizer/events/{event_id}` | `organizer` (owner) | — | `EventDetail` |
| `PUT /organizer/events/{event_id}` | `organizer` (owner) | `EventUpdate` | `EventDetail` (rejects tier/showtime changes after sales) |
| `POST /organizer/events/{event_id}/submit` | `organizer` (owner) | — | `{ event_id, approval_status: "pending" }` |
| `GET /organizer/events/{event_id}/analytics` | `organizer` (owner) | `showtime_id?` | `{ tickets_sold, checked_in, check_in_rate_percent, occupancy_percent, per_tier[], attendees[] }` |
| `GET /organizer/events/{event_id}/attendees/export?format=csv` | `organizer` (owner) | — | `text/csv` attendee manifest |
| `POST /organizer/promotions` | `organizer` | `{ event_id?, code, discount_type: "percent"\|"fixed", value, max_uses?, minimum_toman?, max_discount_toman?, expires_at? }` | Promo object (201) |
| `GET /organizer/promotions` | `organizer` | — | `{ items:[Promo], count }` |
| `GET /organizer/finance/wallet` | `organizer` | `page`, `limit` | `{ available_balance_toman, locked_pre_event_balance_toman, total_withdrawn_toman, pending_payouts_toman, gross_credited_toman, total_debited_toman, ledger_transactions[], pagination }` |
| `POST /organizer/finance/payouts` | `organizer` | `{ amount_toman, sheba_iban? }` | Payout request (201, `status: "pending"`) |
| `GET /organizer/finance/payouts` | `organizer` | — | `{ items:[Payout], count }` |
| `POST /organizer/staff` | `organizer` | `{ full_name, phone_number, assigned_event_ids[], password? }` | `{ staff_id, full_name, phone, role: "gate_staff", assigned_event_ids }` (201) |
| `GET /organizer/staff` | `organizer` | — | `{ items:[{staff_id, full_name, phone, assigned_event_ids[]}], count }` |
| `GET /organizer/venues` | `organizer` | — | `{ items:[VenueSummary], count }` (for the event wizard) |

**`EventCreate` body**
```json
{
  "title_fa": "کنسرت نمونه", "title_en": "Sample Concert",
  "subtitle_fa": "", "subtitle_en": "",
  "description_fa": ["..."], "description_en": ["..."],
  "category": "concert", "city": "tehran",
  "seating_mode": "seated",
  "venue_id": 1, "seat_map_id": null,
  "image": "/images/poster.jpg", "banner": "/images/hero.jpg", "trailer_url": null,
  "duration": 120, "age_rating": 0,
  "language_fa": "فارسی", "language_en": "Persian",
  "genre_fa": "پاپ", "genre_en": "Pop",
  "tags_fa": ["زنده"], "tags_en": ["Live"],
  "trending": false, "featured": true, "premium": false,
  "artist_ids": [1, 2],
  "tiers": [
    { "code": "cip", "name_fa": "تجربه CIP", "name_en": "CIP", "price_toman": 2200000, "capacity": 120, "color": "cip", "perks_fa": [], "perks_en": [] },
    { "code": "vip", "name_fa": "ویژه", "name_en": "VIP", "price_toman": 1350000, "capacity": 240, "color": "vip" },
    { "code": "regular", "name_fa": "عادی", "name_en": "Regular", "price_toman": 900000, "capacity": 600, "color": "regular" }
  ],
  "showtimes": [
    { "start_at": "2026-12-20T21:30:00", "label_fa": "", "label_en": "", "hall": "Espinas" }
  ]
}
```
Seat instances + per-showtime inventory are generated automatically based on
`seating_mode` (`seated` → all tiers seated, `hybrid` → VIP/CIP seated + Regular
standing, `non_seated` → capacity pools only).

---

## 8. Admin control center — Role: `admin`

| Method & Route | Request / Query | Response |
| :--- | :--- | :--- |
| `GET /admin/dashboard` | `date_range?` | `{ total_gmv_toman, total_platform_commission_toman, total_commission_toman, total_service_fees_toman, orders_count, pending_organizer_approvals, pending_event_approvals, pending_payout_requests, top_organizers[], revenue_chart[] }` |
| `GET /admin/approvals/organizers?status=pending` | — | `{ items:[OrganizerProfile + user], count }` |
| `PATCH /admin/approvals/organizers/{profile_id}` | `{ decision: "approve"\|"reject", custom_commission_rate?, admin_note? }` | Updated profile (approve upgrades the user to `organizer`) |
| `GET /admin/approvals/events?status=pending` | — | `{ items:[EventSubmission], count }` |
| `PATCH /admin/approvals/events/{event_id}` | `{ decision: "approve"\|"reject", rejection_reason? }` | `EventSummary` (approve publishes it live) |
| `GET /admin/venues` | — | `{ items:[VenueSummary], count }` |
| `POST /admin/venues` | `VenueCreate` | `VenueSummary` (201) |
| `GET /admin/seat-maps` | — | `{ items:[SeatMap], count }` |
| `POST /admin/venues/{venue_id}/seat-maps` | `{ name, description?, layout: {…canvas JSON…} }` | Seat map (201) |
| `PUT /admin/seat-maps/{seat_map_id}` | `{ name?, description?, layout?, is_active? }` | Updated seat map |
| `GET /admin/orders` | `search?`, `status?`, `event_id?`, `page`, `limit` | `{ items:[OrderSummary], pagination }` |
| `POST /admin/orders/{order_id}/refund` | `{ refund_reason, refund_type: "full"\|"partial", amount_toman? }` | Refunded `OrderDetail` |
| `GET /admin/finance/commissions` | — | `{ global_rate_percent, category_rates {cinema,concert,theater,celebrity,comedy,festival} }` |
| `PUT /admin/finance/commissions` | `{ global_rate_percent, category_rates }` | Updated config |
| `GET /admin/finance/payouts?status=pending` | — | `{ items:[Payout + organizer_name], count }` |
| `PATCH /admin/finance/payouts/{payout_id}` | `{ status: "paid"\|"rejected", bank_transfer_receipt_ref?, admin_note? }` | Updated payout (paid → wallet debit) |
| `GET /admin/users` | `role?`, `search?`, `page`, `limit` | `{ items:[User], pagination }` |
| `PATCH /admin/users/{user_id}/role` | `{ role?, is_active? }` | Updated user |
| `GET /admin/cms/banners` | — | `{ items:[Banner], count }` |
| `PUT /admin/cms/banners` | `{ banners: [ {title_fa,title_en,subtitle_fa,subtitle_en,image,target_url,event_id,badge_fa,badge_en,is_active,sort_order} ] }` | Replaced banner set |

---

## 9. Gate scanner — Role: `gate_staff` (or `organizer`/`admin`)

| Method & Route | Request | Response |
| :--- | :--- | :--- |
| `GET /scanner/showtimes` | — (auto-filtered to assigned/own events within a −8h/+48h window) | `{ items:[{ showtime_id, event_id, event_title{fa,en}, venue{fa,en}, start_at, hall, total_sold, checked_in_count }], count }` |
| `POST /scanner/validate` | `{ showtime_id, qr_payload? \| ticket_code? }` | `{ scan_result: "VALID"\|"ALREADY_SCANNED"\|"WRONG_SHOWTIME"\|"INVALID", ticket_code?, ticket_tier?, seat_label?, attendee_name?, previous_scan_time?, gate?, total_sold, checked_in_count }` |

---

## 10. Meta

| Method & Route | Description |
| :--- | :--- |
| `GET /` | Service metadata (name, version, docs link) |
| `GET /health` | Liveness probe → `{ "status": "ok" }` |

---

## 11. Connection map — Next.js pages ↔ FastAPI endpoints

| Frontend page (`/[locale]/…`) | Endpoint(s) | Role |
| :--- | :--- | :--- |
| `/` (home) | `GET /public/home` | Public |
| `/events`, `/categories/[slug]` | `GET /public/events` | Public |
| `/events/[slug]` | `GET /public/events/{slug}` · `POST /users/favorites/{event_id}` | Public / auth |
| `/venues`, `/venues/[slug]` | `GET /public/venues` · `GET /public/venues/{slug}` | Public |
| `/artists`, `/artists/[slug]` | `GET /public/artists` · `GET /public/artists/{slug}` | Public |
| `/login`, `/register` | `POST /auth/otp/request` → `/auth/otp/verify` · `POST /auth/login/email` · `POST /auth/register/email` | Public |
| `/events/[slug]/book` | `GET /booking/showtimes/{id}/availability` · `POST /booking/reservations` | Public / auth |
| `/checkout`, `/checkout/gateway` | `GET/DELETE /booking/reservations/{id}` · `POST /booking/reservations/{id}/promo` · `POST /checkout/initiate-shaparak` | `customer+` |
| `/checkout/result` | `POST /payments/shaparak/callback` · `GET /orders/me/{id}` | auth |
| `/account/tickets` | `GET /tickets/me` · `GET /tickets/{id}/pdf` | auth |
| `/account/orders`, `/account/favorites`, `/account/profile` | `GET /orders/me` · `GET /users/favorites` · `GET/PATCH /users/me` | auth |
| `/partner` | `POST /organizer/apply` | `customer` |
| `/organizer` (dashboard) | `GET /organizer/dashboard` | `organizer` |
| `/organizer/events`, `/organizer/events/new` | `GET/POST /organizer/events` · `PUT /organizer/events/{id}` · `POST /organizer/events/{id}/submit` | `organizer` |
| `/organizer/attendees`, `/organizer/events/[slug]/analytics` | `GET /organizer/events/{id}/analytics` · `GET …/attendees/export` | `organizer` |
| `/organizer/promotions`, `/organizer/finance` | `POST/GET /organizer/promotions` · `GET /organizer/finance/wallet` · `POST/GET /organizer/finance/payouts` | `organizer` |
| `/admin` (dashboard) | `GET /admin/dashboard` | `admin` |
| `/admin/approvals` | `GET/PATCH /admin/approvals/organizers` · `GET/PATCH /admin/approvals/events` | `admin` |
| `/admin/seat-map` | `POST /admin/venues` · `POST /admin/venues/{id}/seat-maps` · `PUT /admin/seat-maps/{id}` | `admin` |
| `/admin/orders`, `/admin/finance` | `GET /admin/orders` · `POST /admin/orders/{id}/refund` · `GET/PUT /admin/finance/commissions` · `GET/PATCH /admin/finance/payouts` | `admin` |
| `/admin/users`, `/admin/cms` | `GET/PATCH /admin/users` · `GET/PUT /admin/cms/banners` | `admin` |
| `/scanner` | `GET /scanner/showtimes` · `POST /scanner/validate` | `gate_staff`+ |

---

## 12. Error format

All errors return a consistent JSON body:
```json
{ "code": "seat_taken", "message": "One or more selected seats were just taken.", "remaining": 0 }
```
Validation errors return `422` with `{ "code": "validation_error", "message", "errors": [...] }`.

Common codes: `unauthorized` (401), `forbidden` (403), `not_found` (404),
`seat_taken` / `insufficient_inventory` / `reservation_inactive` (409),
`reservation_expired` (410), `validation_error` (422).
