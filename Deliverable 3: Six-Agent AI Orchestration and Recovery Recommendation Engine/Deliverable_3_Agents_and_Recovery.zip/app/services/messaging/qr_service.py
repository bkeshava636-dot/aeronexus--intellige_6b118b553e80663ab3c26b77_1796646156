"""Passenger QR check-in and signed rebooking link service (Subtask 3.3.3).

Generates HMAC-SHA256 signed links pointing to valid AeroNexus routes and
renders QR codes as SVG/base64 data URIs. Links never claim a booking is
confirmed unless the booking workflow explicitly confirms it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlencode

import qrcode
import qrcode.image.svg

from app.config import load_config


@dataclass(frozen=True)
class PassengerLinks:
    """Bundle of passenger-specific check-in, rebooking, and QR artefacts."""

    pnr: str
    flight_id: str
    token: str
    qr_checkin_url: str
    rebooking_url: str
    qr_svg: str
    qr_data_uri: str
    booking_status: str = "pending_confirmation"


def _resolve_base_url(base_url: Optional[str] = None) -> str:
    if base_url and base_url.strip():
        return base_url.strip().rstrip("/")
    cfg = load_config()
    if cfg.public_base_url:
        return cfg.public_base_url.rstrip("/")
    return "http://127.0.0.1:5000"


def _resolve_secret(secret_key: Optional[str] = None) -> str:
    if secret_key and secret_key.strip():
        return secret_key.strip()
    return load_config().flask_secret_key


def generate_signed_token(
    *,
    pnr: str,
    flight_id: str,
    action: str,
    secret_key: Optional[str] = None,
    ttl_seconds: int = 86400,
) -> str:
    """Create a URL-safe HMAC-SHA256 signed token for a passenger action."""
    if not pnr or not pnr.strip():
        raise ValueError("pnr is required to generate a passenger token.")
    if not flight_id or not flight_id.strip():
        raise ValueError("flight_id is required to generate a passenger token.")

    payload = {
        "pnr": pnr.strip().upper(),
        "flight_id": flight_id.strip().upper(),
        "action": action.strip().lower(),
        "exp": int(time.time()) + max(60, ttl_seconds),
    }
    raw_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded_payload = base64.urlsafe_b64encode(raw_bytes).rstrip(b"=").decode("ascii")
    sig = hmac.new(
        _resolve_secret(secret_key).encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    encoded_sig = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    return f"{encoded_payload}.{encoded_sig}"


def verify_signed_token(
    token: str,
    *,
    secret_key: Optional[str] = None,
    now_ts: Optional[int] = None,
) -> Optional[dict[str, object]]:
    """Verify an HMAC-signed passenger token; return payload dict or ``None``."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    encoded_payload, encoded_sig = parts

    expected_sig = hmac.new(
        _resolve_secret(secret_key).encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(encoded_sig, expected_b64):
        return None

    padded = encoded_payload + "=" * (-len(encoded_payload) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None

    current_time = int(time.time()) if now_ts is None else now_ts
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < current_time:
        return None
    return payload


def generate_qr_svg(content: str) -> str:
    """Render an inline SVG QR code string for the supplied URL or payload."""
    if not content or not content.strip():
        raise ValueError("QR content cannot be empty.")
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(content.strip())
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buffer = io.BytesIO()
    img.save(buffer)
    return buffer.getvalue().decode("utf-8")


def generate_passenger_links(
    *,
    pnr: str,
    flight_id: str,
    airport_code: Optional[str] = None,
    base_url: Optional[str] = None,
    secret_key: Optional[str] = None,
    booking_confirmed: bool = False,
    ttl_seconds: int = 86400,
) -> PassengerLinks:
    """Generate passenger-specific QR check-in and rebooking links.

    Points to AeroNexus's ``/passengers`` portal route with signed query tokens
    so links always resolve to an existing application route.
    """
    clean_pnr = pnr.strip().upper()
    clean_flight = flight_id.strip().upper()
    root = _resolve_base_url(base_url)

    checkin_token = generate_signed_token(
        pnr=clean_pnr,
        flight_id=clean_flight,
        action="checkin",
        secret_key=secret_key,
        ttl_seconds=ttl_seconds,
    )
    rebook_token = generate_signed_token(
        pnr=clean_pnr,
        flight_id=clean_flight,
        action="rebook",
        secret_key=secret_key,
        ttl_seconds=ttl_seconds,
    )

    checkin_params: dict[str, str] = {"mode": "checkin", "pnr": clean_pnr, "token": checkin_token}
    rebook_params: dict[str, str] = {"mode": "rebook", "pnr": clean_pnr, "token": rebook_token}
    if airport_code and airport_code.strip():
        clean_airport = airport_code.strip().upper()
        checkin_params["airport"] = clean_airport
        rebook_params["airport"] = clean_airport

    qr_checkin_url = f"{root}/passengers?{urlencode(checkin_params)}"
    rebooking_url = f"{root}/passengers?{urlencode(rebook_params)}"
    svg = generate_qr_svg(qr_checkin_url)
    data_uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")

    return PassengerLinks(
        pnr=clean_pnr,
        flight_id=clean_flight,
        token=checkin_token,
        qr_checkin_url=qr_checkin_url,
        rebooking_url=rebooking_url,
        qr_svg=svg,
        qr_data_uri=data_uri,
        booking_status="confirmed" if booking_confirmed else "pending_confirmation",
    )
