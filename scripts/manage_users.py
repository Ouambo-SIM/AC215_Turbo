#!/usr/bin/env python3
"""Create EverFit.ai accounts and set their passwords (stored only as Argon2id hashes).

Reads EVERFIT_DATABASE_URL (and EVERFIT_AUTHORIZED_EMAILS) from secrets/turbo.env.
Passwords are typed at a hidden prompt (or piped with --password-stdin) and are never
printed, logged or written anywhere except as a hash in everfit_app.users.

    uv run python scripts/manage_users.py check-db
    uv run python scripts/manage_users.py setup-all            # every EVERFIT_AUTHORIZED_EMAILS account
    uv run python scripts/manage_users.py set-password someone@school.edu --trusted
    uv run python scripts/manage_users.py list
    uv run python scripts/manage_users.py disable someone@school.edu
    uv run python scripts/manage_users.py enable someone@school.edu

Accounts persist in the Supabase database: restarts, shutdowns and redeployments do not
affect them. Re-running set-password replaces the password.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "src", ROOT / "src" / "app" / "api"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from everfit.security import hash_password  # noqa: E402
from everfit.store import Store, StoreError  # noqa: E402


def _load_env(env_file: str) -> None:
    path = Path(env_file)
    if path.is_file():
        from dotenv import load_dotenv

        load_dotenv(path, override=False)


def _authorized() -> list[str]:
    raw = os.getenv("EVERFIT_AUTHORIZED_EMAILS", "")
    return [e.strip().lower() for e in raw.split(",") if e.strip()]


def _store() -> Store:
    url = os.getenv("EVERFIT_DATABASE_URL", "")
    if not url:
        raise SystemExit("EVERFIT_DATABASE_URL is not set (add it to secrets/turbo.env).")
    store = Store(url, pool_size=1, max_overflow=0)
    if store.is_sqlite:
        store.create_all()
    return store


def _read_password(email: str, from_stdin: bool, stdin=None) -> str:
    if from_stdin:
        password = (stdin or sys.stdin).readline().rstrip("\n")
    else:
        password = getpass.getpass(f"New password for {email}: ")
        if getpass.getpass("Repeat the password: ") != password:
            raise SystemExit("The passwords do not match; nothing changed.")
    hash_password(password)              # validates the length rules before any change
    return password


def _check_email(email: str, force: bool) -> str:
    email = email.strip().lower()
    if "@" not in email or len(email) > 320:
        raise SystemExit("That does not look like an email address.")
    allowed = _authorized()
    if allowed and email not in allowed and not force:
        raise SystemExit(f"{email} is not in EVERFIT_AUTHORIZED_EMAILS; add it there first "
                         "(or use --force).")
    return email


def cmd_set_password(store: Store, email: str, trusted: bool, from_stdin: bool, force: bool,
                     stdin=None) -> None:
    email = _check_email(email, force)
    password = _read_password(email, from_stdin, stdin)
    store.upsert_user(email, hash_password(password), trusted_presenter=trusted)
    print(f"Password set for {email} (trusted presenter: {'yes' if trusted else 'no'}).")


def cmd_setup_all(store: Store, from_stdin: bool, stdin=None) -> None:
    emails = _authorized()
    if not emails:
        raise SystemExit("Set EVERFIT_AUTHORIZED_EMAILS in secrets/turbo.env first.")
    for email in emails:
        cmd_set_password(store, email, trusted=True, from_stdin=from_stdin, force=False, stdin=stdin)


def cmd_list(store: Store) -> None:
    rows = store.list_users()
    if not rows:
        print("No accounts yet.")
    for row in rows:
        lock = " (temporarily locked)" if row.get("locked_until") else ""
        print(f"{row['email']:<40} trusted={'yes' if row['trusted_presenter'] else 'no':<4}"
              f" active={'yes' if row['active'] else 'no'}{lock}")


def main(argv=None, stdin=None) -> int:
    parser = argparse.ArgumentParser(description="Manage EverFit.ai accounts.")
    parser.add_argument("--env-file", default=str(ROOT / "secrets" / "turbo.env"))
    sub = parser.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("set-password", help="create an account or replace its password")
    sp.add_argument("email")
    sp.add_argument("--trusted", action="store_true",
                    help="may upload .pkl/.joblib model files (trusted presenter)")
    sp.add_argument("--password-stdin", action="store_true")
    sp.add_argument("--force", action="store_true", help="allow an email outside EVERFIT_AUTHORIZED_EMAILS")
    sa = sub.add_parser("setup-all", help="set passwords for every EVERFIT_AUTHORIZED_EMAILS account")
    sa.add_argument("--password-stdin", action="store_true")
    sub.add_parser("list")
    sub.add_parser("check-db", help="check the connection and that the schema exists")
    for name in ("disable", "enable"):
        p = sub.add_parser(name)
        p.add_argument("email")
    args = parser.parse_args(argv)

    _load_env(args.env_file)
    store = _store()
    try:
        if args.command == "set-password":
            cmd_set_password(store, args.email, args.trusted, args.password_stdin, args.force, stdin)
        elif args.command == "setup-all":
            cmd_setup_all(store, args.password_stdin, stdin)
        elif args.command == "list":
            cmd_list(store)
        elif args.command == "check-db":
            store.ping()
            store.list_users()
            print("Connected; the everfit_app tables are available.")
        else:
            if not store.set_user_active(args.email, args.command == "enable"):
                raise SystemExit("No such account.")
            print(f"{args.email.strip().lower()} {args.command}d.")
    except SystemExit:
        raise
    except (StoreError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:  # noqa: BLE001 - e.g. schema not created yet
        name = type(exc).__name__
        raise SystemExit(f"Database error ({name}). Did you run db/everfit_app_schema.sql "
                         "in the Supabase SQL Editor?") from None
    finally:
        store.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
