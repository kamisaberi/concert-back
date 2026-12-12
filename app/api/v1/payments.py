"""Direct Shaparak payment: webhook callback + local mock PSP page."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.config import settings
from app.core.exceptions import not_found
from app.models import Order
from app.schemas.order import ShaparakCallback
from app.services import payment_service

router = APIRouter(prefix="/payments", tags=["Payments (Shaparak)"])


@router.post("/shaparak/callback")
async def shaparak_callback(payload: ShaparakCallback, session: SessionDep) -> dict:
    """Server-to-server verification endpoint (called by the bank/PSP)."""
    return await payment_service.confirm_payment(
        session,
        authority=payload.authority,
        ref_num=payload.ref_num,
        card_pan=payload.card_pan,
        state=payload.state,
    )


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ margin:0; font-family: Tahoma, system-ui, sans-serif; background:#f6f7f9; color:#15151b;
         display:flex; min-height:100vh; align-items:center; justify-content:center; }}
  .card {{ background:#fff; width:min(420px,92vw); border-radius:20px; padding:28px;
           box-shadow:0 20px 60px -30px rgba(0,0,0,.35); text-align:center; }}
  .brand {{ color:#e11d48; font-weight:800; letter-spacing:.5px; margin-bottom:4px; }}
  h1 {{ font-size:1.15rem; margin:8px 0 4px; }}
  p {{ color:#6b7280; font-size:.9rem; margin:6px 0; }}
  .amount {{ font-size:1.6rem; font-weight:800; margin:12px 0; }}
  .row {{ display:flex; gap:10px; margin-top:18px; }}
  a.btn {{ flex:1; text-decoration:none; padding:12px 14px; border-radius:12px; font-weight:700; font-size:.95rem; }}
  .ok {{ background:#e11d48; color:#fff; }}
  .no {{ background:#f1f1f4; color:#15151b; }}
  .muted {{ font-size:.75rem; color:#9ca3af; margin-top:14px; }}
</style>
</head>
<body><div class="card">{body}</div></body></html>"""


@router.get("/shaparak/mock-page", response_class=HTMLResponse)
async def mock_shaparak_page(authority: str, session: SessionDep) -> HTMLResponse:
    order = (
        await session.execute(
            select(Order).where(Order.shaparak_authority == authority)
        )
    ).scalar_one_or_none()
    if order is None:
        raise not_found("Order")

    base = settings.backend_base_url + settings.api_v1_prefix
    ok_href = f"{base}/payments/shaparak/mock-complete?authority={authority}&outcome=success"
    no_href = f"{base}/payments/shaparak/mock-complete?authority={authority}&outcome=fail"
    body = f"""
      <div class="brand">ARYOTIK · Shaparak</div>
      <h1>درگاه پرداخت آزمایشی</h1>
      <p>سفارش {order.code}</p>
      <div class="amount">{order.total_toman:,} تومان</div>
      <div class="row">
        <a class="btn ok" href="{ok_href}">پرداخت موفق</a>
        <a class="btn no" href="{no_href}">پرداخت ناموفق</a>
      </div>
      <div class="muted">این صفحه شبیه‌ساز درگاه بانکی برای نسخه آزمایشی است.</div>
    """
    return HTMLResponse(_page("Shaparak — Aryotik", body))


@router.get("/shaparak/mock-complete", response_class=HTMLResponse)
async def mock_shaparak_complete(
    authority: str, outcome: str, session: SessionDep
) -> HTMLResponse:
    state = "OK" if outcome in {"success", "ok"} else "NOK"
    result = await payment_service.confirm_payment(
        session, authority=authority, state=state
    )
    status = result.get("payment_status")
    order = result.get("order") or {}
    order_code = order.get("order_id") or result.get("order_code") or ""
    front = settings.frontend_base_url
    link = f"{front}/fa/checkout/result?order={order_code}&status={status}"
    ok = status in {"success", "already_paid"}
    body = f"""
      <div class="brand">ARYOTIK</div>
      <h1>{'پرداخت با موفقیت انجام شد' if ok else 'پرداخت ناموفق بود'}</h1>
      <p>شماره سفارش: {order_code}</p>
      <div class="row"><a class="btn ok" href="{link}">بازگشت به آریوتیک</a></div>
    """
    return HTMLResponse(_page("Shaparak — Aryotik", body))


@router.get("/shaparak/mock-redirect", include_in_schema=False)
async def mock_redirect(authority: str) -> RedirectResponse:
    return RedirectResponse(
        f"{settings.backend_base_url}{settings.api_v1_prefix}"
        f"/payments/shaparak/mock-page?authority={authority}"
    )
