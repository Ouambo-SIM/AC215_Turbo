"""Password hashing, signed session tokens and encryption of stored database keys.

- Passwords: Argon2id (argon2-cffi defaults). Only hashes are stored.
- Sessions: stateless HMAC-SHA256 signed tokens with an expiry. Every backend replica
  shares EVERFIT_SESSION_SECRET, so a session works whichever replica answers.
- Database keys: Fernet (AES-128-CBC + HMAC-SHA256) with EVERFIT_ENCRYPTION_KEY.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

_hasher = PasswordHasher()          # Argon2id with the library's recommended parameters
_DUMMY_HASH: str | None = None
TOKEN_VERSION = "v1"
MIN_SECRET_BYTES = 32


class ConfigurationError(RuntimeError):
    """A required secret is missing or malformed (message never contains the value)."""


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 12:
        raise ValueError("Passwords must be at least 12 characters long.")
    if len(password) > 256:
        raise ValueError("Passwords must be at most 256 characters long.")
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work check. With no hash (unknown user) a dummy hash is verified so the
    response time does not reveal whether the account exists."""
    global _DUMMY_HASH
    if not isinstance(password, str) or len(password) > 256:
        password = ""
    if not password_hash:
        if _DUMMY_HASH is None:
            _DUMMY_HASH = _hasher.hash("everfit-dummy-password-for-timing")
        try:
            _hasher.verify(_DUMMY_HASH, password)
        except VerificationError:
            pass
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# ---------------------------------------------------------------- sessions
def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _secret_bytes(secret: str | None) -> bytes:
    if not secret or len(secret.encode()) < MIN_SECRET_BYTES:
        raise ConfigurationError(
            f"EVERFIT_SESSION_SECRET must be set to at least {MIN_SECRET_BYTES} random characters."
        )
    return secret.encode()


def make_session_token(user_id: str, email: str, secret: str, ttl_seconds: int,
                       now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    payload = {"uid": user_id, "em": email, "iat": issued, "exp": issued + int(ttl_seconds)}
    body = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signed = f"{TOKEN_VERSION}.{body}"
    sig = hmac.new(_secret_bytes(secret), signed.encode(), hashlib.sha256).digest()
    return f"{signed}.{_b64e(sig)}"


def read_session_token(token: str | None, secret: str, now: float | None = None) -> dict | None:
    """Return the payload of a valid, unexpired token, else None."""
    key = _secret_bytes(secret)
    if not token or not isinstance(token, str) or len(token) > 2048:
        return None
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_VERSION:
        return None
    signed = f"{parts[0]}.{parts[1]}"
    expected = hmac.new(key, signed.encode(), hashlib.sha256).digest()
    try:
        given = _b64d(parts[2])
        payload = json.loads(_b64d(parts[1]))
    except (ValueError, binascii.Error):
        return None
    if not hmac.compare_digest(expected, given):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("uid"), str):
        return None
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp <= int(now if now is not None else time.time()):
        return None
    return payload


# ---------------------------------------------------------------- stored database keys
def _fernet(key: str | None) -> Fernet:
    if not key:
        raise ConfigurationError("EVERFIT_ENCRYPTION_KEY is not set.")
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except (ValueError, TypeError, binascii.Error):
        raise ConfigurationError(
            "EVERFIT_ENCRYPTION_KEY is not a valid Fernet key (generate one with scripts/generate_secrets.py)."
        ) from None


def encrypt_secret(plaintext: str, key: str) -> str:
    return _fernet(key).encrypt(plaintext.encode()).decode("ascii")


def decrypt_secret(ciphertext: str, key: str) -> str:
    try:
        return _fernet(key).decrypt(ciphertext.encode()).decode()
    except InvalidToken:
        raise ConfigurationError(
            "A stored database key could not be decrypted (was EVERFIT_ENCRYPTION_KEY changed?)."
        ) from None


def generate_encryption_key() -> str:
    return Fernet.generate_key().decode("ascii")


def key_fingerprint(secret: str) -> str:
    """Short, non-reversible identifier so users can tell keys apart without seeing them."""
    return hashlib.sha256(secret.encode()).hexdigest()[:12]


def classify_supabase_key(key: str) -> str:
    """'service_role', 'anon', 'secret', 'publishable' or 'unknown' (signature not verified;
    used only to warn users about over-privileged keys)."""
    if key.startswith("sb_secret_"):
        return "secret"
    if key.startswith("sb_publishable_"):
        return "publishable"
    parts = key.split(".")
    if len(parts) == 3:
        try:
            role = json.loads(_b64d(parts[1])).get("role")
        except (ValueError, binascii.Error, AttributeError):
            return "unknown"
        if role in ("service_role", "anon"):
            return role
    return "unknown"


def is_privileged_key(kind: str) -> bool:
    return kind in ("service_role", "secret")
