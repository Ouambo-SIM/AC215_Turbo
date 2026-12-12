"""Email + password login for a fixed set of accounts, and the session dependency.

Accounts exist only in everfit_app.users (created by scripts/manage_users.py); there is
no registration. Optionally EVERFIT_AUTHORIZED_EMAILS (comma separated) further restricts
which of those accounts may sign in.

Brute-force protection:
- per account: EVERFIT_LOGIN_MAX_FAILURES failures lock it for EVERFIT_LOGIN_LOCK_MINUTES
  (stored in the database, so it holds across replicas);
- per client IP: at most EVERFIT_LOGIN_PER_IP attempts per 10 minutes per replica
  (nginx adds its own limit in front of all replicas).
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import HTTPException, Request

from .security import (
    ConfigurationError,
    hash_password,
    make_session_token,
    password_needs_rehash,
    read_session_token,
    verify_password,
)
from .store import get_store, utcnow

COOKIE_NAME = "everfit_session"
CSRF_HEADER = "x-everfit-request"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
INVALID_LOGIN = "Invalid email or password."


@dataclass(frozen=True)
class AuthSettings:
    session_secret: str
    session_seconds: int
    cookie_secure: bool
    authorized_emails: frozenset[str] | None
    trust_proxy: bool
    max_failures: int
    lock_minutes: int
    per_ip_attempts: int


def auth_settings() -> AuthSettings:
    emails = os.getenv("EVERFIT_AUTHORIZED_EMAILS", "").strip()
    return AuthSettings(
        session_secret=os.getenv("EVERFIT_SESSION_SECRET", ""),
        session_seconds=int(float(os.getenv("EVERFIT_SESSION_HOURS", "8")) * 3600),
        cookie_secure=os.getenv("EVERFIT_COOKIE_SECURE", "1") != "0",
        authorized_emails=frozenset(e.strip().lower() for e in emails.split(",") if e.strip()) or None,
        trust_proxy=os.getenv("EVERFIT_TRUST_PROXY", "0") == "1",
        max_failures=int(os.getenv("EVERFIT_LOGIN_MAX_FAILURES", "5")),
        lock_minutes=int(os.getenv("EVERFIT_LOGIN_LOCK_MINUTES", "15")),
        per_ip_attempts=int(os.getenv("EVERFIT_LOGIN_PER_IP", "20")),
    )


class LoginThrottle:
    """In-memory sliding window per client IP (per replica)."""

    def __init__(self, window_seconds: int = 600):
        self.window = window_seconds
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            if len(self._hits) > 10_000:          # bound memory
                self._hits = {k: v for k, v in self._hits.items() if v}
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


throttle = LoginThrottle()


def client_ip(request: Request, settings: AuthSettings) -> str:
    if settings.trust_proxy:
        real = request.headers.get("x-real-ip", "").strip()
        if real:
            return real[:64]
    return request.client.host if request.client else "unknown"


def _email_allowed(email: str, settings: AuthSettings) -> bool:
    return settings.authorized_emails is None or email in settings.authorized_emails


def authenticate(email: str, password: str, request: Request) -> tuple[dict, str]:
    """Check credentials; return (user, session token) or raise HTTPException."""
    settings = auth_settings()
    if not settings.session_secret:
        raise HTTPException(503, "Sign-in is not configured on this server.")
    if not throttle.allow(client_ip(request, settings), settings.per_ip_attempts):
        raise HTTPException(429, "Too many sign-in attempts. Wait a few minutes and try again.")

    email = (email or "").strip().lower()
    store = get_store()
    user = store.get_user_by_email(email) if email and len(email) <= 320 else None
    if user is None or not user["active"] or not _email_allowed(email, settings):
        verify_password(None, password)              # same work as a real check
        raise HTTPException(401, INVALID_LOGIN)
    if user["locked_until"] and user["locked_until"] > utcnow():
        raise HTTPException(429, "Too many failed sign-in attempts. Try again later.")
    if not verify_password(user["password_hash"], password):
        store.record_failed_login(user["id"], settings.max_failures, settings.lock_minutes)
        raise HTTPException(401, INVALID_LOGIN)

    new_hash = hash_password(password) if password_needs_rehash(user["password_hash"]) else None
    store.record_successful_login(user["id"], new_hash)
    try:
        token = make_session_token(user["id"], user["email"], settings.session_secret,
                                   settings.session_seconds)
    except ConfigurationError:
        raise HTTPException(503, "Sign-in is not configured on this server.") from None
    return user, token


def current_user(request: Request) -> dict:
    """FastAPI dependency: the signed-in, active, authorized user (else 401)."""
    settings = auth_settings()
    header = request.headers.get("authorization", "")
    from_cookie = False
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
    else:
        token = request.cookies.get(COOKIE_NAME)
        from_cookie = True
    try:
        payload = read_session_token(token, settings.session_secret) if token else None
    except ConfigurationError:
        raise HTTPException(503, "Sign-in is not configured on this server.") from None
    if payload is None:
        raise HTTPException(401, "Please sign in.")
    user = get_store().get_user(payload["uid"])
    if (user is None or not user["active"] or user["email"] != payload.get("em")
            or not _email_allowed(user["email"], settings)):
        raise HTTPException(401, "Please sign in.")
    # Cookie sessions must prove the request came from our page (cross-site forms can't
    # set custom headers). Combined with SameSite=Strict this blocks CSRF.
    if from_cookie and request.method in UNSAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "Missing request header.")
    return user
