#!/usr/bin/env python3
"""Render GKE public HTTPS manifests locally without contacting Google Cloud.

Example:
  python3 scripts/render_public_access.py --hostname app.example.com \
    --static-ip-name turbo-web-ip --output /tmp/turbo-public.yaml
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "kubernetes" / "public-access"
HOSTNAME = re.compile(r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
IP_NAME = re.compile(r"[a-z](?:[-a-z0-9]*[a-z0-9])?$")


def render(hostname: str, static_ip_name: str) -> str:
    if not HOSTNAME.fullmatch(hostname) or "." not in hostname or ".." in hostname:
        raise ValueError("Supply a real DNS hostname (e.g. app.example.com)")
    if not IP_NAME.fullmatch(static_ip_name) or len(static_ip_name) > 63:
        raise ValueError("Invalid GCP global static address name")
    docs = []
    for filename in ("managed-certificate.yaml.template", "ingress.yaml.template"):
        value = (SOURCE / filename).read_text(encoding="utf-8")
        value = value.replace("__PUBLIC_HOSTNAME__", hostname)
        value = value.replace("__STATIC_IP_NAME__", static_ip_name)
        docs.append(value)
    return "---\n".join(docs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hostname", required=True)
    parser.add_argument("--static-ip-name", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Output already exists: refusing to overwrite")
    rendered = render(args.hostname.lower(), args.static_ip_name)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(rendered, encoding="utf-8")
    print(f"Rendered (not deployed): {output}")


if __name__ == "__main__":
    main()
