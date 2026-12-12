"""Bilingual e-ticket PDF generation (ReportLab + Vazirmatn).

Persian text is shaped with ``arabic-reshaper`` + ``python-bidi`` so the PDF
renders correct connected glyphs and right-to-left ordering.
"""
from __future__ import annotations

import io
import os

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A5
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "fonts")
_REGISTERED = False
_BRAND = HexColor("#e11d48")
_INK = HexColor("#15151b")
_MUTED = HexColor("#6b7280")


def _register_fonts() -> str:
    """Register the Persian font once; fall back to Helvetica."""
    global _REGISTERED
    if _REGISTERED:
        return "Vazirmatn" if "Vazirmatn" in pdfmetrics.getRegisteredFontNames() else "Helvetica"

    candidates = {
        "Vazirmatn": ["Vazirmatn-Variable.ttf", "Vazirmatn-Regular.ttf"],
        "AryotikSans": ["PlusJakartaSans-Variable.ttf", "Inter-Variable.woff2"],
    }
    for name, files in candidates.items():
        for filename in files:
            path = os.path.join(_FONT_DIR, filename)
            if os.path.exists(path) and filename.endswith(".ttf"):
                try:
                    pdfmetrics.registerFont(TTFont(name, path))
                except Exception:  # pragma: no cover - best effort
                    continue
                break
    _REGISTERED = True
    if "Vazirmatn" in pdfmetrics.getRegisteredFontNames():
        return "Vazirmatn"
    return "Helvetica"


def _shape(text: str, lang: str) -> str:
    if lang == "fa":
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display

            return get_display(arabic_reshaper.reshape(text))
        except Exception:  # pragma: no cover
            return text
    return text


def build_ticket_pdf(fields: dict, qr_png_bytes: bytes, lang: str = "fa") -> bytes:
    font = _register_fonts()
    width, height = A5
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A5)
    pdf.setTitle(f"E-ticket {fields.get('ticket_code', '')}")

    margin = 24
    # header band
    pdf.setFillColor(_BRAND)
    pdf.rect(0, height - 70, width, 70, stroke=0, fill=1)
    pdf.setFillColor(HexColor("#ffffff"))
    pdf.setFont(font, 18)
    pdf.drawString(margin, height - 44, "ARYOTIK")
    pdf.setFont(font, 9)
    pdf.drawString(margin, height - 60, _shape("بلیت الکترونیکی / E-Ticket", lang))

    # event title
    y = height - 110
    pdf.setFillColor(_INK)
    pdf.setFont(font, 16)
    title = fields.get("event_title", "")
    pdf.drawString(margin, y, _shape(title, lang))

    y -= 26
    pdf.setFont(font, 11)
    rows = [
        ("کد بلیت / Ticket", fields.get("ticket_code", "")),
        ("رده / Tier", fields.get("tier_name", "")),
        ("صندلی / Seat", fields.get("seat_label") or "-"),
        ("تاریخ / Date", fields.get("date", "")),
        ("زمان / Time", fields.get("time", "")),
        ("سالن / Venue", fields.get("venue", "")),
        ("در / Gate", fields.get("gate") or "-"),
        ("نام / Name", fields.get("attendee_name", "")),
    ]
    for label, value in rows:
        pdf.setFillColor(_MUTED)
        pdf.setFont(font, 9)
        pdf.drawString(margin, y, _shape(label, lang))
        pdf.setFillColor(_INK)
        pdf.setFont(font, 11)
        pdf.drawString(margin + 110, y, _shape(str(value), lang))
        y -= 20

    # QR
    try:
        qr_reader = ImageReader(io.BytesIO(qr_png_bytes))
        qr_size = 150
        pdf.drawImage(
            qr_reader,
            width - margin - qr_size,
            margin,
            width=qr_size,
            height=qr_size,
            preserveAspectRatio=True,
        )
    except Exception:  # pragma: no cover
        pass

    pdf.setFillColor(_MUTED)
    pdf.setFont(font, 8)
    pdf.drawString(
        margin,
        margin + 4,
        _shape("این بلیت را در ورودی سالن ارائه دهید.", lang),
    )

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
