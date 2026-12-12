"""End-to-end smoke test hitting a running local API.

Run the server first::

    .venv\\Scripts\\python -m uvicorn app.main:app --port 8000
    .venv\\Scripts\\python scripts\\smoke_test.py
"""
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


def call(method: str, path: str, body: dict | None = None, token: str | None = None):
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
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return exc.code, payload


def check(label: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {label}")
    else:
        failed += 1
        print(f"  FAIL  {label}  {detail}")


def wait_for_server() -> None:
    for _ in range(40):
        try:
            status, _ = call("GET", "/health")
            if status == 200:
                return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
    print("Server did not become ready.")
    sys.exit(1)


def main() -> None:
    wait_for_server()
    print("Server ready.\n")

    status, home = call("GET", API + "/public/home")
    check("GET /public/home", status == 200 and "trending_events" in home, str(status))
    check("home has banners", len(home.get("hero_banners", [])) >= 1)

    status, events = call("GET", API + "/public/events?limit=5")
    check("GET /public/events", status == 200 and events["pagination"]["total_count"] >= 5)
    first_slug = events["items"][0]["slug"]

    status, detail = call("GET", API + f"/public/events/{first_slug}")
    check("GET /public/events/{slug}", status == 200 and detail["slug"] == first_slug)
    check("event has tiers", len(detail["tiers"]) >= 1)
    check("event has showtimes", len(detail["showtimes"]) >= 1)

    # ── OTP auth ─────────────────────────────────────────────────────────────
    status, _ = call("POST", API + "/auth/otp/request", {"phone_number": "09121234567"})
    check("POST /auth/otp/request", status == 200)
    status, auth = call(
        "POST", API + "/auth/otp/verify", {"phone_number": "09121234567", "otp_code": "1234"}
    )
    check("POST /auth/otp/verify", status == 200 and "access_token" in auth, str(status))
    customer_token = auth.get("access_token", "")

    status, me = call("GET", API + "/users/me", token=customer_token)
    check("GET /users/me", status == 200 and me["role"] == "customer", str(status))

    # ── booking flow (seated event) ──────────────────────────────────────────
    status, seated = call("GET", API + "/public/events/nasser-zeynali-live")
    showtime_id = seated["showtimes"][0]["id"]
    status, avail = call("GET", API + f"/booking/showtimes/{showtime_id}/availability")
    check("GET availability", status == 200 and avail["seating_mode"] == "seated")
    seats = [s for s in avail["seats"] if s["status"] == "available"][:2]
    check("availability returns seats", len(seats) == 2)

    status, reservation = call(
        "POST",
        API + "/booking/reservations",
        {"showtime_id": showtime_id, "seat_ids": [s["seat_id"] for s in seats]},
        token=customer_token,
    )
    check("POST seat reservation", status == 201 and "reservation_id" in reservation, str(status))
    rid = reservation.get("id")

    status, promo = call(
        "POST",
        API + f"/booking/reservations/{rid}/promo",
        {"promo_code": "MELO20"},
        token=customer_token,
    )
    check("apply promo MELO20", status == 200 and promo.get("is_valid") is True, str(status))

    status, checkout = call(
        "POST",
        API + "/checkout/initiate-shaparak",
        {
            "reservation_id": rid,
            "attendee_name": "Sara Ahmadi",
            "attendee_phone": "09121234567",
            "attendee_email": "sara.ahmadi@example.com",
            "accepted_terms": True,
        },
        token=customer_token,
    )
    check("POST initiate-shaparak", status == 200 and "shaparak_token" in checkout, str(status))
    authority = checkout.get("shaparak_token")

    status, paid = call(
        "POST",
        API + "/payments/shaparak/callback",
        {"authority": authority, "ref_num": "TESTREF123", "state": "OK"},
    )
    check(
        "POST shaparak callback (success)",
        status == 200 and paid.get("payment_status") == "success",
        str(paid)[:160],
    )
    order = paid.get("order", {})
    check("order generated tickets", len(order.get("tickets", [])) == 2)

    status, tickets = call("GET", API + "/tickets/me", token=customer_token)
    check("GET /tickets/me", status == 200 and tickets["count"] >= 1, str(status))

    # ── admin ────────────────────────────────────────────────────────────────
    _, admin_auth = call("POST", API + "/auth/login/email", {"email": "admin@aryotik.com", "password": "1234"})
    admin_token = admin_auth.get("access_token", "")
    check("admin email login", bool(admin_token))
    status, dash = call("GET", API + "/admin/dashboard", token=admin_token)
    check("GET /admin/dashboard", status == 200 and "total_gmv_toman" in dash, str(status))
    status, approvals = call("GET", API + "/admin/approvals/organizers?status=pending", token=admin_token)
    check("GET /admin/approvals/organizers", status == 200 and approvals["count"] >= 1)

    # ── organizer ────────────────────────────────────────────────────────────
    _, org_auth = call("POST", API + "/auth/login/email", {"email": "live@aryotik.com", "password": "1234"})
    org_token = org_auth.get("access_token", "")
    check("organizer email login", bool(org_token))
    status, org_dash = call("GET", API + "/organizer/dashboard", token=org_token)
    check("GET /organizer/dashboard", status == 200 and "gross_sales_toman" in org_dash, str(status))
    status, wallet = call("GET", API + "/organizer/finance/wallet", token=org_token)
    check("GET /organizer/finance/wallet", status == 200 and "available_balance_toman" in wallet)

    # ── scanner ──────────────────────────────────────────────────────────────
    _, staff_auth = call("POST", API + "/auth/login/email", {"email": "staff@aryotik.com", "password": "1234"})
    staff_token = staff_auth.get("access_token", "")
    status, showtimes = call("GET", API + "/scanner/showtimes", token=staff_token)
    check("GET /scanner/showtimes", status == 200 and showtimes["count"] >= 1, str(status))

    if showtimes["count"]:
        target = showtimes["items"][0]
        # find a seeded ticket for that showtime
        matched = [t for t in tickets["items"] if t["showtime_id"] == target["showtime_id"]]
        if matched:
            ticket = matched[0]
            status, scan = call(
                "POST",
                API + "/scanner/validate",
                {"showtime_id": target["showtime_id"], "qr_payload": ticket["qr_payload"]},
                token=staff_token,
            )
            check("POST /scanner/validate (first)", status == 200 and scan["scan_result"] == "VALID", str(scan))
            status, scan2 = call(
                "POST",
                API + "/scanner/validate",
                {"showtime_id": target["showtime_id"], "qr_payload": ticket["qr_payload"]},
                token=staff_token,
            )
            check("POST /scanner/validate (duplicate)", scan2.get("scan_result") == "ALREADY_SCANNED", str(scan2))
        else:
            print("  SKIP  scanner validate (no seeded ticket in window)")

    print(f"\n{passed} passed, {failed} failed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
