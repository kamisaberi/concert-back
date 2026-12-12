# Aryotik — Backend API (FastAPI)

Bilingual (Persian / English) entertainment & event-ticketing marketplace
backend. Built with **FastAPI + async SQLAlchemy**, using **SQLite locally**
(zero-setup demos) and **PostgreSQL in development/production** — the switch is a
single connection-string change.

> Full route reference: **[`API_ROUTES.md`](./API_ROUTES.md)**
> Interactive docs when running: **http://localhost:8000/docs**

---

## Highlights

- **4 roles** with strict RBAC: `customer`, `organizer`, `admin`, `gate_staff`.
- **Hybrid booking**: seated, general-admission and hybrid events with
  **Regular / VIP / CIP** tiers.
- **Atomic 10-minute seat locking** with a background task that releases expired
  holds every 30 s.
- **Direct Shaparak payment** with a **local mock PSP** (Success / Fail buttons)
  for end-to-end demos without real bank credentials.
- **Commission engine**: per-organizer / per-category / global rates; organizer
  wallet ledger and Sheba payout requests.
- **Bilingual QR e-tickets** with PDF generation (Vazirmatn + RTL shaping).
- **Gate scanner** API with `VALID` / `ALREADY_SCANNED` / `WRONG_SHOWTIME` / `INVALID`.
- **Alembic** migrations + an idempotent **demo seeder**.
- Auto Swagger/ReDoc docs.

---

## Requirements

- Python 3.12+
- (optional) PostgreSQL 14+ for the development environment

---

## Quick start (SQLite)

```powershell
cd back
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt

# Create tables + seed demo data (idempotent)
.\.venv\Scripts\python manage.py reset

# Run the API
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Then open http://localhost:8000/docs.

On Windows you can also use the convenience scripts under `scripts/`.

### Run the end-to-end smoke test

```powershell
# with the server running on :8000
.\.venv\Scripts\python scripts\smoke_test.py
```

---

## Switching to PostgreSQL

Everything is standard SQLAlchemy, so no code changes are required. Edit
`.env`:

```env
DATABASE_URL=postgresql+asyncpg://aryotik:aryotik@localhost:5432/aryotik
```

Then create the schema and seed:

```powershell
.\.venv\Scripts\python manage.py reset
# or, using migrations:
.\.venv\Scripts\python -m alembic upgrade head
```

`asyncpg` is already in `requirements.txt`.

---

## Database migrations (Alembic)

```powershell
# apply all migrations
.\.venv\Scripts\python -m alembic upgrade head

# create a new migration after editing models
.\.venv\Scripts\python -m alembic revision --autogenerate -m "describe change"
```

The env is configured for async engines and reads `DATABASE_URL` from `.env`.
The initial schema migration lives in `alembic/versions/`.

---

## Demo credentials

| Role | Email | Password | Phone |
| :--- | :--- | :--- | :--- |
| Admin | `admin@aryotik.com` | `1234` | `09120000001` |
| Organizer (cinema chain) | `cinema@aryotik.com` | `1234` | `09120000002` |
| Organizer (concert) | `live@aryotik.com` | `1234` | `09120000003` |
| Organizer (theater) | `theater@aryotik.com` | `1234` | `09120000004` |
| Customer | `sara.ahmadi@example.com` | `1234` | `09121234567` |
| Gate staff | `staff@aryotik.com` | `1234` | `09120000009` |

- **OTP login:** request a code for any `09xxxxxxxxx`; in development the code is
  always **`1234`** (also printed to the server terminal).
- **Organizer applicant (pending):** `applicant@example.com`.
- **Shaparak mock:** open the `payment_gateway_url` returned by
  `POST /checkout/initiate-shaparak`.

### What the seed contains

1 admin · 2 organizers · 2 customers · 1 gate staff · seats across **8 venues**,
**6 artists**, **12 bilingual events** covering `seated`, `non_seated` and
`hybrid` modes with Regular/VIP/CIP tiers, 3 promo codes, 3 CMS banners, sample
paid orders with QR tickets, a wallet ledger, a pending payout and items in the
admin moderation queue.

---

## Project structure

```
back/
├─ app/
│  ├─ main.py                # FastAPI app, CORS, error handlers, lifespan
│  ├─ core/                  # config, security (JWT/password/OTP), i18n, errors
│  ├─ db/                    # async engine/session + seeder
│  ├─ models/                # SQLAlchemy models (users, events, orders, …)
│  ├─ schemas/               # Pydantic request/response models
│  ├─ serializers.py         # ORM → localised JSON helpers
│  ├─ services/              # booking, payments, wallet, analytics, PDF, QR
│  ├─ api/
│  │  ├─ deps.py             # session + current-user + RBAC guards
│  │  └─ v1/                 # auth, public, booking, checkout, payments,
│  │                         # orders, organizer, admin, scanner
│  ├─ tasks/                 # background reservation-expiry loop
│  └─ assets/fonts/          # Vazirmatn (Persian PDF)
├─ alembic/                  # migrations
├─ scripts/smoke_test.py     # end-to-end happy-path test
├─ manage.py                 # initdb / seed / drop / reset
├─ API_ROUTES.md             # full route reference
└─ requirements.txt
```

---

## Configuration

All settings are environment variables (see `.env.example`):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./aryotik.db` | SQLite or PostgreSQL DSN |
| `AUTO_CREATE_TABLES` | `true` | Create tables on startup (dev) |
| `SEED_ON_STARTUP` | `true` | Seed demo data on startup |
| `SECRET_KEY` | — | JWT signing key (**change in prod**) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `120` | Access token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `30` | Refresh token lifetime |
| `RESERVATION_TTL_SECONDS` | `600` | Seat-lock window (10 min) |
| `RELEASE_TASK_INTERVAL_SECONDS` | `30` | Expiry sweep interval |
| `SERVICE_FEE_RATE` | `0.03` | Buyer service fee (3%) |
| `DEFAULT_COMMISSION_RATE` | `15` | Platform commission % |
| `DEMO_OTP_CODE` | `1234` | Dev OTP |
| `SHAPARAK_MOCK` | `true` | Use the local mock PSP page |
| `FRONTEND_BASE_URL` | `http://localhost:3000` | Return links from the mock PSP |
| `BACKEND_BASE_URL` | `http://localhost:8000` | Base for generated gateway URLs |

---

## Architecture notes

- **Money:** `gross = subtotal − discount`; `service_fee = 3% × gross` is added
  to the buyer total; `commission = rate% × gross`; `organizer_net = gross −
  commission`.
- **Locking:** seat rows are locked with a conditional `UPDATE … WHERE
  status='available'`; tier pools are checked against
  `capacity − sold − active_locked`. Works on SQLite (serialized writes) and
  PostgreSQL (`rowcount` + `FOR UPDATE`-friendly design).
- **Async discipline:** every read path eager-loads the relationships it
  serializes (no implicit lazy loads). Serializers are lazy-load-safe.
- **Bilingual:** content is stored as paired `*_fa` / `*_en` columns; reads
  resolve the active language from `?lang=` / `Accept-Language` and still return
  both languages for display fields.

---

## Roadmap

- Connect the mock OTP/Shaparak adapters to Kavenegar and a real PSP.
- Redis-backed locking for high-concurrency production.
- Object storage for posters/banners/PDF exports.
