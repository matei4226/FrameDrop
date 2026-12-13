"""Admin dependency + client identification for public endpoints."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Header, Request

from .config import settings
from .tiktok import check_admin


def require_admin(x_admin_token: str | None = Header(None)) -> None:
    check_admin(x_admin_token)


def client_ip(request: Request) -> str:
    """Behind the website proxy / tunnel: CF-Connecting-IP, else first X-Forwarded-For hop, else the socket peer.
    (The API listens on localhost only; these headers are trusted because only the proxy can reach it.)"""
    h = request.headers
    ip = (h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0]).strip()
    return ip[:64] or (request.client.host if request.client else "unknown")


def _salt() -> bytes:
    f = settings.secrets_dir / "ip_salt.txt"
    settings.secrets_dir.mkdir(parents=True, exist_ok=True)
    if not f.is_file():
        f.write_text(secrets.token_hex(32), encoding="utf-8")
    return f.read_text(encoding="utf-8").strip().encode()


def ip_hash(ip: str) -> str:
    """Salted HMAC so raw IPs are never stored."""
    return hmac.new(_salt(), ip.encode(), hashlib.sha256).hexdigest()[:32]
