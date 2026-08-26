from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, Request, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings


def _safe_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def require_admin_key(x_api_key: str = Header(default="")) -> None:
    admin_key = settings.admin_api_key
    if not admin_key:
        # No admin key configured: refuse rather than allow an
        # unauthenticated delete of arbitrary files.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin API disabled")
    if not x_api_key or not _safe_equals(x_api_key, admin_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")


def download_rate_key(request: Request) -> str:
    """Rate-limit per (client IP, file id) so brute-forcing one link can't
    be dodged by hitting many different ids, and one abusive IP is capped."""
    file_id = request.path_params.get("file_id", "")
    return f"{get_remote_address(request)}:{file_id}"


limiter = Limiter(key_func=get_remote_address)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=(), payment=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Cache-Control"] = "no-store"
        if settings.behind_tls_proxy:
            response.headers["Strict-Transport-Security"] = (
                "max-age=63072000; includeSubDomains"
            )
        return response
