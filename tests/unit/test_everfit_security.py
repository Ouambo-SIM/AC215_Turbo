"""Unit tests: password hashing, signed sessions, stored-key encryption, key classification."""
import base64
import json

import pytest
from cryptography.fernet import Fernet
from everfit import security

SECRET = "x" * 48
pytestmark = pytest.mark.unit


def _jwt(payload: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'HS256'})}.{enc(payload)}.signature"


# ---------------------------------------------------------------- passwords
def test_password_hash_is_argon2id_and_verifies():
    hashed = security.hash_password("a long enough password")
    assert hashed.startswith("$argon2id$")
    assert "a long enough password" not in hashed
    assert security.verify_password(hashed, "a long enough password")
    assert not security.verify_password(hashed, "wrong password!!")


@pytest.mark.parametrize("bad", ["short", "x" * 257, None])
def test_password_rules(bad):
    with pytest.raises(ValueError):
        security.hash_password(bad)


def test_verify_without_hash_or_with_garbage_is_false():
    assert security.verify_password(None, "anything at all") is False
    assert security.verify_password("not-a-hash", "anything at all") is False
    assert security.verify_password(security.hash_password("a long enough password"), None) is False
    assert security.password_needs_rehash("not-a-hash") is True


# ---------------------------------------------------------------- sessions
def test_session_token_round_trip():
    token = security.make_session_token("u1", "a@b.edu", SECRET, 60, now=1000)
    payload = security.read_session_token(token, SECRET, now=1010)
    assert payload["uid"] == "u1" and payload["em"] == "a@b.edu" and payload["exp"] == 1060


def test_expired_token_is_rejected():
    token = security.make_session_token("u1", "a@b.edu", SECRET, 60, now=1000)
    assert security.read_session_token(token, SECRET, now=1060) is None


def test_token_signed_with_another_secret_is_rejected():
    token = security.make_session_token("u1", "a@b.edu", "y" * 48, 60)
    assert security.read_session_token(token, SECRET) is None


def test_tampered_token_is_rejected():
    token = security.make_session_token("u1", "a@b.edu", SECRET, 60)
    version, body, sig = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=="))
    payload["uid"] = "someone-else"
    forged = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    assert security.read_session_token(f"{version}.{forged}.{sig}", SECRET) is None


@pytest.mark.parametrize("token", ["", "abc", "v1.a", "v2.a.b", "v1.@@@.###", "v1." + "a" * 3000 + ".b"])
def test_malformed_tokens_are_rejected(token):
    assert security.read_session_token(token, SECRET) is None


def test_short_session_secret_is_a_configuration_error():
    with pytest.raises(security.ConfigurationError):
        security.make_session_token("u1", "a@b.edu", "short", 60)


# ---------------------------------------------------------------- encryption of stored keys
def test_encrypt_decrypt_round_trip_and_ciphertext_hides_the_key():
    key = Fernet.generate_key().decode()
    ciphertext = security.encrypt_secret("my-supabase-key", key)
    assert "my-supabase-key" not in ciphertext
    assert security.decrypt_secret(ciphertext, key) == "my-supabase-key"


def test_decrypt_with_another_key_fails_without_leaking():
    ciphertext = security.encrypt_secret("my-supabase-key", Fernet.generate_key().decode())
    with pytest.raises(security.ConfigurationError) as err:
        security.decrypt_secret(ciphertext, Fernet.generate_key().decode())
    assert "my-supabase-key" not in str(err.value)


@pytest.mark.parametrize("bad", ["", None, "not-a-fernet-key"])
def test_invalid_encryption_key_is_a_configuration_error(bad):
    with pytest.raises(security.ConfigurationError):
        security.encrypt_secret("x", bad)


def test_generated_encryption_key_works():
    key = security.generate_encryption_key()
    assert security.decrypt_secret(security.encrypt_secret("v", key), key) == "v"


# ---------------------------------------------------------------- key classification
@pytest.mark.parametrize("key, kind", [
    (_jwt({"role": "anon"}), "anon"),
    (_jwt({"role": "service_role"}), "service_role"),
    (_jwt({"role": "other"}), "unknown"),
    ("sb_secret_abcdefghijklmnop", "secret"),
    ("sb_publishable_abcdefghijk", "publishable"),
    ("plain-key-without-structure", "unknown"),
    ("a.%%%.c", "unknown"),
])
def test_key_classification(key, kind):
    assert security.classify_supabase_key(key) == kind


def test_privileged_kinds():
    assert security.is_privileged_key("service_role") and security.is_privileged_key("secret")
    assert not security.is_privileged_key("anon")


def test_fingerprint_is_short_stable_and_not_the_key():
    fp = security.key_fingerprint("my-supabase-key")
    assert fp == security.key_fingerprint("my-supabase-key") and len(fp) == 12
    assert "supabase" not in fp
