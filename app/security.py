from __future__ import annotations

import hashlib
import hmac
import ipaddress
import threading
import time
from collections import deque
from typing import Callable

from fastapi import HTTPException, Request, Response

from app.config import Settings


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with injectable clock for testing."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._clock: Callable[[], float] = clock or time.monotonic
        self._last_gc = self._clock()

    def set_clock(self, clock: Callable[[], float]) -> None:
        with self._lock:
            self._clock = clock
            self._last_gc = clock()
            self._buckets.clear()

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0
        now = self._clock()
        cutoff = now - window_seconds

        with self._lock:
            if now - self._last_gc > 300:
                stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] < now - 7200]
                for k in stale:
                    del self._buckets[k]
                self._last_gc = now

            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= limit:
                retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
                return False, retry_after

            dq.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._last_gc = self._clock()


rate_limiter = SlidingWindowRateLimiter()


def _parse_trusted_networks(raw: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue
    return nets


def _is_trusted_peer(host: str | None, settings: Settings) -> bool:
    if not host:
        return False
    if host in ("127.0.0.1", "::1", "localhost", "testclient"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(ip in net for net in _parse_trusted_networks(settings.trusted_proxy_ips))


def get_client_ip(request: Request, settings: Settings) -> str:
    """
    Resolve client IP safely according to PROXY_MODE:
    - direct: ignore all forwarded headers (safe without Cloudflare or reverse proxy)
    - reverse_proxy: trust X-Forwarded-For / X-Real-IP only from trusted proxies
    - cloudflare: trust CF-Connecting-IP then X-Forwarded-For only from trusted proxies
    """
    peer = request.client.host if request.client else "unknown"
    if settings.proxy_mode == "direct":
        return peer
    if not _is_trusted_peer(peer, settings):
        return peer

    if settings.proxy_mode == "cloudflare":
        cf_ip = request.headers.get("cf-connecting-ip", "").strip()
        if cf_ip:
            return cf_ip

    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    return peer


def compute_dedup_hash(survey_slug: str, client_ip: str, settings: Settings) -> str:
    """One-way per-survey keyed HMAC of normalized IP. Never reversible or cross-survey linkable."""
    normalized_ip = client_ip.strip().lower()
    try:
        ip_obj = ipaddress.ip_address(normalized_ip)
        if isinstance(ip_obj, ipaddress.IPv6Address):
            net = ipaddress.IPv6Network(f"{ip_obj}/64", strict=False)
            normalized_ip = str(net.network_address)
        else:
            normalized_ip = str(ip_obj)
    except ValueError:
        pass

    msg = f"survey:{survey_slug.lower()}:ip:{normalized_ip}".encode("utf-8")
    return hmac.new(settings.dedup_hmac_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def create_form_token(survey_slug: str, settings: Settings, issued_at: int | None = None) -> str:
    ts = int(time.time()) if issued_at is None else int(issued_at)
    payload = f"{survey_slug.lower()}:{ts}"
    sig = hmac.new(
        settings.form_token_secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return f"{payload}.{sig}"


def verify_form_token(
    token: str | None,
    survey_slug: str,
    settings: Settings,
    now_ts: float | None = None,
) -> tuple[bool, str]:
    if not token or "." not in token or ":" not in token:
        return False, "Missing or invalid form session token. Please refresh and try again."
    payload, sig = token.rsplit(".", 1)
    expected = hmac.new(
        settings.form_token_secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected):
        return False, "Invalid form session token. Please refresh and try again."

    slug_part, ts_part = payload.rsplit(":", 1)
    if slug_part != survey_slug.lower():
        return False, "Form token does not match this survey."
    try:
        issued_at = int(ts_part)
    except ValueError:
        return False, "Malformed form token."

    now = time.time() if now_ts is None else now_ts
    elapsed = now - issued_at
    if elapsed < settings.min_form_fill_seconds:
        return False, "Submitted a bit too quickly—please pause a moment and try again."
    if elapsed > settings.max_form_token_age_seconds:
        return False, "Your form session expired. Please refresh and submit again."
    return True, ""


def _submitted_cookie_name(survey_slug: str) -> str:
    safe = "".join(ch if ch.isalnum() else "_" for ch in survey_slug.lower())[:40]
    return f"pp_done_{safe}"


def _submitted_cookie_value(survey_slug: str, settings: Settings) -> str:
    sig = hmac.new(
        settings.form_token_secret.encode("utf-8"),
        f"done:{survey_slug.lower()}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:24]
    return f"1.{sig}"


def has_submitted_cookie(request: Request, survey_slug: str, settings: Settings) -> bool:
    cookie_val = request.cookies.get(_submitted_cookie_name(survey_slug), "")
    if not cookie_val:
        return False
    expected = _submitted_cookie_value(survey_slug, settings)
    return hmac.compare_digest(cookie_val, expected)


def set_submitted_cookie(
    response: Response, request: Request, survey_slug: str, settings: Settings
) -> None:
    if settings.cookie_secure == "true":
        secure = True
    elif settings.cookie_secure == "false":
        secure = False
    else:
        proto = request.headers.get("x-forwarded-proto", request.url.scheme).lower()
        secure = proto == "https"

    cookie_path = settings.base_path or "/"
    response.set_cookie(
        key=_submitted_cookie_name(survey_slug),
        value=_submitted_cookie_value(survey_slug, settings),
        max_age=60 * 60 * 24 * 180,
        httponly=True,
        samesite="lax",
        secure=secure,
        path=cookie_path,
    )


def extract_api_key(request: Request) -> str | None:
    x_key = request.headers.get("x-api-key", "").strip()
    if x_key:
        return x_key
    auth = request.headers.get("authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def is_valid_admin_request(request: Request, settings: Settings) -> bool:
    key = extract_api_key(request)
    if not key:
        return False
    if not hmac.compare_digest(key, settings.admin_api_key):
        return False
    # If UI sends X-Admin-User header, verify it matches configured ADMIN_USERNAME
    x_user = request.headers.get("x-admin-user")
    if x_user is not None and not hmac.compare_digest(x_user.strip(), settings.admin_username):
        return False
    return True


def require_admin_auth(request: Request, settings: Settings) -> None:
    client_ip = get_client_ip(request, settings)
    if is_valid_admin_request(request, settings):
        return
    allowed, retry = rate_limiter.check(
        f"auth_fail:{client_ip}", settings.rate_limit_auth_fail_per_min, 60
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many failed authentication attempts. Please wait a minute.",
            headers={"Retry-After": str(retry)},
        )
    raise HTTPException(
        status_code=401,
        detail="Unauthorized. Provide valid credentials (X-API-Key or Authorization: Bearer).",
    )


def enforce_rate_limit(
    request: Request,
    bucket: str,
    limit: int,
    window_seconds: int,
    settings: Settings,
) -> None:
    client_ip = get_client_ip(request, settings)
    allowed, retry = rate_limiter.check(f"{bucket}:{client_ip}", limit, window_seconds)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Please wait about {retry} seconds before trying again.",
            headers={"Retry-After": str(retry)},
        )
