#!/usr/bin/env python3
"""Add EverFit.ai's application secrets to your private env file (values are never printed).

    uv run python scripts/generate_secrets.py                 # secrets/turbo.env
    uv run python scripts/generate_secrets.py --env-file other.env

Generates, only when missing or empty:
    EVERFIT_SESSION_SECRET   signs login sessions (shared by all backend replicas)
    EVERFIT_ENCRYPTION_KEY   encrypts users' stored database API keys (Fernet)

Existing values are never replaced: changing EVERFIT_ENCRYPTION_KEY would make every
stored database connection unreadable (users would simply need to reconnect).
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _generators():
    from cryptography.fernet import Fernet

    return {
        "EVERFIT_SESSION_SECRET": lambda: secrets.token_urlsafe(48),
        "EVERFIT_ENCRYPTION_KEY": lambda: Fernet.generate_key().decode("ascii"),
    }


def ensure_secrets(env_file: Path) -> list[str]:
    """Fill missing secrets in env_file; return the names that were added."""
    text = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
    added = []
    for name, make in _generators().items():
        pattern = re.compile(rf"^{name}=(.*)$", re.MULTILINE)
        match = pattern.search(text)
        if match and match.group(1).strip():
            continue
        line = f"{name}={make()}"
        if match:
            text = pattern.sub(line, text, count=1)
        else:
            text = text + ("" if not text or text.endswith("\n") else "\n") + line + "\n"
        added.append(name)
    if added:
        env_file.parent.mkdir(parents=True, exist_ok=True)
        env_file.write_text(text, encoding="utf-8")
    try:
        os.chmod(env_file, 0o600)
    except OSError:
        pass
    return added


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env-file", default=str(ROOT / "secrets" / "turbo.env"))
    args = parser.parse_args(argv)
    env_file = Path(args.env_file)
    added = ensure_secrets(env_file)
    if added:
        print(f"Added to {env_file}: {', '.join(added)} (values not shown).")
    else:
        print(f"{env_file} already has EVERFIT_SESSION_SECRET and EVERFIT_ENCRYPTION_KEY; nothing changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
