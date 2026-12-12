"""Extended coverage: organizer event creation, admin ops, refunds, fail-pay."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
API = BASE + "/api/v1"
passed = 0
failed = 0


def call(method, path, body=None, token=None):
    url = path if path.startswith("http") else BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}


def check(label, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {label}")
    else:
        failed += 1
        print(f"  FAIL  {label}  {detail}")


def login(email):
    _, a = call("POST", "/api/v1/auth/login/email", {"email": email, "password": "1234"})
    return a.get("access_token", "")


def wait():
    for _ in range(40):
        try:
            if call("GET", "/health")[0] == 200:
                return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    sys.exit("server not ready")


def main():
    wait()
    admin = login("admin@aryotik.com")
    org = login("live@aryotik.com")
    customer = login("sara.ahmadi@example.com")
    stamp = str(int(time.time()))[-6:]

    # ── admin: venue + seat map ──────────────────────────────────────────────
    status, venue = call("POST", "/api/v1/admin/venues",
                         {"name_fa": f"سالن تست {stamp}", "name_en": f"Test Hall {stamp}",
                          "city": "tehran", "capacity": 300}, token=admin)
    check("admin create venue", status == 201 and "id" in venue, str(status))
    venue_id = venue.get("id")

    status, smap = call("POST", f"/api/v1/admin/venues/{venue_id}/seat-maps",
                        {"name": "Template A", "layout": {"rows": [{"label": "A", "seats": 10}]}},
                        token=admin)
    check("admin create seat map", status == 201 and "id" in smap, str(status))
    status, smaps = call("GET", "/api/v1/admin/seat-maps", token=admin)
    check("admin list seat maps", status == 200 and smaps["count"] >= 1)

    # ── organizer: create event ──────────────────────────────────────────────
    payload = {
        "title_fa": f"کنسرت تست {stamp}", "title_en": f"Test Concert {stamp}",
        "subtitle_fa": "زیرعنوان", "subtitle_en": "subtitle",
        "description_fa": ["توضیح"], "description_en": ["desc"],
        "category": "concert", "city": "tehran", "seating_mode": "hybrid",
        "venue_id": venue_id,
        "tiers": [
            {"code": "vip", "name_fa": "ویژه", "name_en": "VIP", "price_toman": 1500000, "capacity": 40, "color": "vip"},
            {"code": "regular", "name_fa": "عادی", "name_en": "Regular", "price_toman": 700000, "capacity": 200, "color": "regular"},
        ],
        "showtimes": [{"start_at": "2026-12-25T21:00:00", "label_en": "Night 1"}],
    }
    status, event = call("POST", "/api/v1/organizer/events", payload, token=org)
    check("organizer create event", status == 201 and "slug" in event, str(status)[:120])
    event_id = event.get("id")
    check("created event hybrid", event.get("mode") == "hybrid")
    check("showtime generated inventory", len(event.get("showtimes", [{}])[0].get("inventory", [])) == 2)

    status, listing = call("GET", "/api/v1/organizer/events", token=org)
    check("organizer list events", status == 200 and listing["pagination"]["total_count"] >= 1)

    status, submitted = call("POST", f"/api/v1/organizer/events/{event_id}/submit", token=org)
    check("organizer submit event", status == 200 and submitted.get("approval_status") == "pending")

    status, analytics = call("GET", f"/api/v1/organizer/events/{event_id}/analytics", token=org)
    check("organizer event analytics", status == 200 and "occupancy_percent" in analytics, str(status))

    status, promo = call("POST", "/api/v1/organizer/promotions",
                         {"event_id": event_id, "code": f"TEST{stamp}",
                          "discount_type": "percent", "value": 15}, token=org)
    check("organizer create promo", status == 201 and promo["code"] == f"TEST{stamp}", str(status))

    status, wallet = call("GET", "/api/v1/organizer/finance/wallet", token=org)
    avail = wallet.get("available_balance_toman", 0)
    if avail > 1_000_000:
        status, payout = call("POST", "/api/v1/organizer/finance/payouts",
                              {"amount_toman": 500_000}, token=org)
        check("organizer request payout", status == 201 and payout["status"] == "pending", str(status))
    else:
        print("  SKIP  organizer request payout (no balance)")

    status, staff = call("POST", "/api/v1/organizer/staff",
                         {"full_name": "Test Guard", "phone_number": f"0912{stamp}",
                          "assigned_event_ids": [event_id]}, token=org)
    check("organizer create staff", status == 201 and staff["role"] == "gate_staff", str(status)[:120])

    # ── admin: approvals ─────────────────────────────────────────────────────
    status, pending = call("GET", "/api/v1/admin/approvals/events?status=pending", token=admin)
    check("admin list pending events", status == 200 and pending["count"] >= 1, str(status))
    status, approved = call("PATCH", f"/api/v1/admin/approvals/events/{event_id}",
                            {"decision": "approve"}, token=admin)
    check("admin approve event", status == 200 and approved.get("approval_status") == "approved", str(status))

    _, org_pending = call("GET", "/api/v1/admin/approvals/organizers?status=pending", token=admin)
    if org_pending["count"]:
        pid = org_pending["items"][0]["id"]
        status, decided = call("PATCH", f"/api/v1/admin/approvals/organizers/{pid}",
                               {"decision": "approve", "custom_commission_rate": 12.5}, token=admin)
        check("admin approve organizer", status == 200 and decided["status"] == "approved", str(status))

    # ── admin: users, commissions, cms ───────────────────────────────────────
    status, users = call("GET", "/api/v1/admin/users?role=customer", token=admin)
    check("admin list users", status == 200 and users["pagination"]["total_count"] >= 1)
    if users["items"]:
        uid = users["items"][0]["id"]
        status, _ = call("PATCH", f"/api/v1/admin/users/{uid}/role",
                         {"is_active": True}, token=admin)
        check("admin patch user", status == 200, str(status))

    status, comm = call("GET", "/api/v1/admin/finance/commissions", token=admin)
    check("admin get commissions", status == 200 and "global_rate_percent" in comm)
    status, comm2 = call("PUT", "/api/v1/admin/finance/commissions",
                         {"global_rate_percent": 14, "category_rates": {"concert": 16}}, token=admin)
    check("admin set commissions", status == 200 and comm2["global_rate_percent"] == 14)

    status, banners = call("PUT", "/api/v1/admin/cms/banners",
                           {"banners": [{"title_fa": "تست", "title_en": "Test",
                                         "image": "/images/hero-concert.jpg", "is_active": True}]},
                           token=admin)
    check("admin replace banners", status == 200 and banners["count"] == 1)
    status, banners2 = call("GET", "/api/v1/admin/cms/banners", token=admin)
    check("admin list banners", status == 200 and banners2["count"] == 1)

    # ── admin: orders + refund ───────────────────────────────────────────────
    status, orders = call("GET", "/api/v1/admin/orders?status=paid", token=admin)
    check("admin list orders", status == 200 and orders["pagination"]["total_count"] >= 1, str(status))
    if orders["items"]:
        oid = orders["items"][0]["id"]
        status, refunded = call("POST", f"/api/v1/admin/orders/{oid}/refund",
                                {"refund_reason": "customer request", "refund_type": "full"},
                                token=admin)
        check("admin refund order", status == 200 and refunded["status"] == "refunded", str(status)[:160])

    # ── payment failure path ─────────────────────────────────────────────────
    _, detail = call("GET", "/api/v1/public/events/last-frame")
    sid = detail["showtimes"][0]["id"]
    _, avail = call("GET", f"/api/v1/booking/showtimes/{sid}/availability")
    seats = [s["seat_id"] for s in avail["seats"] if s["status"] == "available"][:1]
    if seats:
        _, res = call("POST", "/api/v1/booking/reservations",
                      {"showtime_id": sid, "seat_ids": seats}, token=customer)
        _, co = call("POST", "/api/v1/checkout/initiate-shaparak",
                     {"reservation_id": res["id"], "attendee_name": "Sara",
                      "attendee_phone": "09121234567", "accepted_terms": True}, token=customer)
        status, failed_pay = call("POST", "/api/v1/payments/shaparak/callback",
                              {"authority": co["shaparak_token"], "state": "NOK"})
        check("payment fail path", status == 200 and failed_pay["payment_status"] == "failed", str(failed_pay))
        # seat should be available again
        _, avail2 = call("GET", f"/api/v1/booking/showtimes/{sid}/availability")
        seat = next((s for s in avail2["seats"] if s["seat_id"] == seats[0]), None)
        check("seat released after fail", seat is not None and seat["status"] == "available")

    # ── bilingual ────────────────────────────────────────────────────────────
    status, en = call("GET", "/api/v1/public/events?lang=en&limit=1")
    check("bilingual events (?lang=en)", status == 200 and en["pagination"]["total_count"] >= 1)

    print(f"\n{passed} passed, {failed} failed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
