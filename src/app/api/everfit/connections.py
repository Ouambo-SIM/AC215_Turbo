"""Validation of user-supplied Supabase connections.

Server-side request forgery protection: only `https://<project-ref>.supabase.co` is
accepted (no ports, paths, credentials, query strings), and every address the host
resolves to must be a public internet address. The connection test is read-only and
error messages never contain the key.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from data_processor.monitoring_data import (
    DEFAULT_MONITORING_TABLE,
    check_monitoring_schema,
    fetch_monitoring_records,
    validate_table_name,
)

from .security import classify_supabase_key, is_privileged_key, key_fingerprint

SUPABASE_HOST = re.compile(r"^[a-z0-9]{20}\.supabase\.co$")
KEY_PATTERN = re.compile(r"^[A-Za-z0-9._\-]{20,4096}$")
CONNECTION_TIMEOUT_S = 15


class ConnectionValidationError(ValueError):
    """Raised with a message that is safe to show in the browser."""

    def __init__(self, message: str, field_name: str | None = None):
        super().__init__(message)
        self.field = field_name


@dataclass
class ConnectionReport:
    url: str
    host: str
    table: str
    rows_checked: int
    key_kind: str
    key_fingerprint: str
    warnings: list[str] = field(default_factory=list)


def _resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def validate_supabase_url(raw: str, resolver=_resolve) -> str:
    """Return the normalized `https://<ref>.supabase.co` URL or raise."""
    url = (raw or "").strip()
    if not url or len(url) > 200:
        raise ConnectionValidationError("Enter your Supabase project URL.", "url")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ConnectionValidationError("The Supabase URL is not valid.", "url") from None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https":
        raise ConnectionValidationError("The Supabase URL must start with https://.", "url")
    if parts.username or parts.password or port not in (None, 443):
        raise ConnectionValidationError("The Supabase URL must not contain a user name or port.", "url")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ConnectionValidationError(
            "Use the project URL only, like https://abcdefghijklmnopqrst.supabase.co.", "url")
    if not SUPABASE_HOST.fullmatch(host):
        raise ConnectionValidationError(
            "Only Supabase project URLs (https://<project-ref>.supabase.co) are accepted.", "url")
    try:
        addresses = resolver(host)
    except (OSError, UnicodeError):
        raise ConnectionValidationError("The Supabase project could not be found. Check the URL.", "url") from None
    if not addresses:
        raise ConnectionValidationError("The Supabase project could not be found. Check the URL.", "url")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
        except ValueError:
            raise ConnectionValidationError("The Supabase URL resolved to an invalid address.", "url") from None
        if not ip.is_global:
            raise ConnectionValidationError("The Supabase URL resolved to a non-public address.", "url")
    return f"https://{host}"


def validate_api_key(key: str) -> str:
    key = (key or "").strip()
    if not KEY_PATTERN.fullmatch(key):
        raise ConnectionValidationError("Enter a valid Supabase API key.", "key")
    return key


def validate_table(table: str | None) -> str:
    table = (table or "").strip() or DEFAULT_MONITORING_TABLE
    try:
        return validate_table_name(table)
    except ValueError as exc:
        raise ConnectionValidationError(str(exc), "table") from None


def _redact(text: str, key: str) -> str:
    return text.replace(key, "[redacted]") if key else text


def _classify_fetch_error(exc: Exception, key: str, table: str) -> ConnectionValidationError:
    text_ = _redact(f"{type(exc).__name__}: {exc}", key).lower()
    if any(s in text_ for s in ("pgrst205", "42p01", "does not exist", "could not find the table")):
        return ConnectionValidationError(
            f'Table "{table}" was not found or is not exposed through the Supabase API. '
            "Check the name and its capitalization.", "table")
    if any(s in text_ for s in ("invalid api key", "unregistered api key", "jwt", "401", "no api key", "unauthorized")):
        return ConnectionValidationError("Supabase rejected the API key.", "key")
    if any(s in text_ for s in ("permission denied", "42501", "403")):
        return ConnectionValidationError(
            f'The API key cannot read table "{table}". Grant it read (SELECT) access.', "key")
    if any(s in text_ for s in ("timeout", "timed out", "connect", "network", "name or service")):
        return ConnectionValidationError("Could not reach the Supabase project. Try again.", "url")
    return ConnectionValidationError("Could not read from the database. Check the URL, key and table.")


def probe_connection(raw_url: str, raw_key: str, raw_table: str | None,
                    resolver=_resolve, fetch=fetch_monitoring_records) -> ConnectionReport:
    """Validate inputs, read the newest rows (read-only) and check the dataset schema."""
    url = validate_supabase_url(raw_url, resolver=resolver)
    key = validate_api_key(raw_key)
    table = validate_table(raw_table)
    try:
        records = fetch(url, key, table=table, timeout=CONNECTION_TIMEOUT_S)
    except ConnectionValidationError:
        raise
    except Exception as exc:  # noqa: BLE001 - mapped to a safe message, never re-raised raw
        raise _classify_fetch_error(exc, key, table) from None
    try:
        df, _report = check_monitoring_schema(records)
    except ValueError as exc:
        raise ConnectionValidationError(
            f'Table "{table}" does not meet the monitoring requirements: {_redact(str(exc), key)}',
            "table") from None
    kind = classify_supabase_key(key)
    warnings = []
    if is_privileged_key(kind):
        warnings.append(
            "This is a privileged (service-role/secret) key. EverFit.ai only reads data, "
            "but a read-only key is recommended.")
    return ConnectionReport(
        url=url, host=url.removeprefix("https://"), table=table, rows_checked=len(df),
        key_kind=kind, key_fingerprint=key_fingerprint(key), warnings=warnings)
