"""Session cookies (opaque server-issued owner_ref) and short-lived download tokens.

Follows the database design requirement:
- owner_ref is ALWAYS set by the server, never taken from the request body.
- Export download links are short-lived HMAC-signed URLs, never raw storage keys.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional, Tuple
from urllib.parse import urlparse


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _sign(payload_b64: str, secret: str) -> str:
    mac = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256)
    return _b64u_encode(mac.digest())


def create_session_token(
    owner_ref: str,
    secret: str,
    display_name: str = "Guest Reviewer",
    auth_mode: str = "guest",
) -> str:
    payload = {
        "owner_ref": owner_ref,
        "display_name": display_name[:60],
        "auth_mode": auth_mode,
        "iat": int(time.time()),
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    payload_b64 = _b64u_encode(raw)
    sig = _sign(payload_b64, secret)
    return f"{payload_b64}.{sig}"


def verify_session_token(token: str, secret: str) -> Optional[dict]:
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected = _sign(payload_b64, secret)
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    owner_ref = data.get("owner_ref")
    if not isinstance(owner_ref, str) or not owner_ref or len(owner_ref) > 128:
        return None
    return {
        "owner_ref": owner_ref,
        "display_name": str(data.get("display_name") or "Guest Reviewer")[:60],
        "auth_mode": str(data.get("auth_mode") or "guest"),
    }


def generate_owner_ref() -> str:
    return f"sess_{secrets.token_urlsafe(24)}"


def create_download_token(
    export_id: str,
    owner_ref: str,
    secret: str,
    ttl_seconds: int = 300,
) -> Tuple[str, int]:
    expires_at = int(time.time()) + max(30, ttl_seconds)
    payload = {
        "eid": export_id,
        "own": owner_ref,
        "exp": expires_at,
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    payload_b64 = _b64u_encode(raw)
    sig = _sign(payload_b64, secret)
    return f"{payload_b64}.{sig}", expires_at


def verify_download_token(
    token: str,
    expected_export_id: str,
    secret: str,
) -> Optional[str]:
    """Returns owner_ref if valid and unexpired, else None."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected = _sign(payload_b64, secret)
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    if data.get("eid") != expected_export_id:
        return None
    exp = data.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        return None
    owner_ref = data.get("own")
    if not isinstance(owner_ref, str) or not owner_ref:
        return None
    return owner_ref


def is_local_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}
