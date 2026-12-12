#!/usr/bin/env python3
"""Multi-user load test for EverFit.ai (reports latency, throughput and errors).

Each virtual user acts for one account (accounts are shared round-robin by the virtual
users) and repeatedly calls the read endpoints a dashboard user triggers:
GET /auth/me, /connection, /models and /health. Requests go round-robin over every
--base-url, so several local replicas (or one cluster URL) can be targeted.

Authentication (no passwords are typed or printed):
  --mint-tokens   default: signs short-lived session tokens with EVERFIT_SESSION_SECRET for
                  the active accounts in the application database (EVERFIT_DATABASE_URL),
                  both read from secrets/turbo.env. Tokens are never printed or written.

Optional --start-jobs: every account starts one evaluation and polls it until it finishes
(several users at once). Against the cluster this runs the REAL agent (OpenAI cost):
it is refused unless --i-understand-this-costs-money is also given.

    uv run python scripts/load_test.py --base-url http://127.0.0.1:8081/api --users 20 --duration 120
    uv run python scripts/load_test.py --base-url http://127.0.0.1:8001 --base-url http://127.0.0.1:8002 \\
        --users 40 --duration 60 --json-out /tmp/load.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READ_ENDPOINTS = ("/auth/me", "/connection", "/models", "/health")


# ---------------------------------------------------------------------------- statistics
def percentile(sorted_values: list[float], q: float) -> float | None:
    if not sorted_values:
        return None
    k = (len(sorted_values) - 1) * q / 100
    lo, hi = math.floor(k), math.ceil(k)
    return sorted_values[lo] if lo == hi else sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


@dataclass
class Stats:
    latencies: dict = field(default_factory=lambda: defaultdict(list))   # endpoint -> [ms]
    statuses: dict = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    jobs: list = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None

    def record(self, endpoint: str, status: int | str, ms: float) -> None:
        self.latencies[endpoint].append(ms)
        self.statuses[endpoint][str(status)] += 1

    def summary(self) -> dict:
        elapsed = (self.finished or time.monotonic()) - self.started
        rows, all_ms, total, errors = {}, [], 0, 0
        for endpoint in sorted(self.latencies):
            values = sorted(self.latencies[endpoint])
            all_ms += values
            count = len(values)
            errs = sum(n for s, n in self.statuses[endpoint].items() if not s.startswith("2"))
            total, errors = total + count, errors + errs
            rows[endpoint] = {
                "requests": count, "errors": errs, "statuses": dict(self.statuses[endpoint]),
                "p50_ms": percentile(values, 50), "p95_ms": percentile(values, 95),
                "p99_ms": percentile(values, 99), "max_ms": values[-1] if values else None,
            }
        all_ms.sort()
        return {
            "duration_s": round(elapsed, 1), "requests": total, "errors": errors,
            "error_rate": round(errors / total, 4) if total else 0.0,
            "throughput_rps": round(total / elapsed, 1) if elapsed else 0.0,
            "p50_ms": percentile(all_ms, 50), "p95_ms": percentile(all_ms, 95),
            "p99_ms": percentile(all_ms, 99), "endpoints": rows, "jobs": self.jobs,
        }


def render_markdown(summary: dict) -> str:
    f = lambda v: "–" if v is None else f"{v:.0f}"  # noqa: E731
    lines = [
        f"Duration {summary['duration_s']} s · {summary['requests']} requests · "
        f"{summary['throughput_rps']} req/s · errors {summary['errors']} ({summary['error_rate']:.2%}) · "
        f"p50 {f(summary['p50_ms'])} ms · p95 {f(summary['p95_ms'])} ms · p99 {f(summary['p99_ms'])} ms",
        "",
        "| Endpoint | Requests | Errors | p50 ms | p95 ms | p99 ms | max ms | Statuses |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for endpoint, r in summary["endpoints"].items():
        lines.append(f"| `{endpoint}` | {r['requests']} | {r['errors']} | {f(r['p50_ms'])} | "
                     f"{f(r['p95_ms'])} | {f(r['p99_ms'])} | {f(r['max_ms'])} | "
                     f"{', '.join(f'{k}×{v}' for k, v in sorted(r['statuses'].items()))} |")
    if summary["jobs"]:
        lines += ["", "| Account | Job start | Final status | Seconds |", "|---|---|---|---:|"]
        for j in summary["jobs"]:
            lines.append(f"| {j['account']} | {j['start_status']} | {j.get('final', '–')} | {j.get('seconds', '–')} |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------- accounts
def mint_tokens(env_file: Path, emails: list[str] | None, minutes: int) -> list[tuple[str, str]]:
    """[(label, token)] for active accounts. Labels hide most of the email."""
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "src" / "app" / "api")]
    from dotenv import load_dotenv

    from everfit.security import make_session_token
    from everfit.store import Store

    if env_file.is_file():
        load_dotenv(env_file, override=False)
    secret = os.getenv("EVERFIT_SESSION_SECRET", "")
    store = Store(os.getenv("EVERFIT_DATABASE_URL", ""), pool_size=1, max_overflow=0)
    try:
        wanted = {e.strip().lower() for e in emails} if emails else None
        tokens = []
        for row in store.list_users():
            if not row["active"] or (wanted and row["email"] not in wanted):
                continue
            user = store.get_user_by_email(row["email"])
            label = row["email"][:3] + "…@" + row["email"].split("@")[-1]
            tokens.append((label, make_session_token(user["id"], user["email"], secret, minutes * 60)))
    finally:
        store.dispose()
    if not tokens:
        raise SystemExit("No active accounts found for the load test.")
    return tokens


# ---------------------------------------------------------------------------- traffic
async def virtual_user(client, bases, token, stats, stop_at, think_ms):
    headers = {"Authorization": f"Bearer {token}"}
    while time.monotonic() < stop_at:
        endpoint = random.choice(READ_ENDPOINTS)
        base = random.choice(bases)
        t0 = time.monotonic()
        try:
            r = await client.get(base + endpoint, headers=headers)
            status = r.status_code
        except Exception as exc:  # noqa: BLE001
            status = type(exc).__name__
        stats.record(endpoint, status, (time.monotonic() - t0) * 1000)
        if think_ms:
            await asyncio.sleep(random.uniform(0, think_ms) / 1000)


async def account_job(client, bases, label, token, stats, timeout_s):
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    entry = {"account": label}
    t0 = time.monotonic()
    r = await client.post(random.choice(bases) + "/evaluations", headers=headers, content="{}")
    entry["start_status"] = r.status_code
    stats.record("POST /evaluations", r.status_code, (time.monotonic() - t0) * 1000)
    if r.status_code == 200:
        job_id = r.json()["job_id"]
        while time.monotonic() - t0 < timeout_s:
            await asyncio.sleep(2)
            p0 = time.monotonic()
            # Polls deliberately alternate replicas: job state must be visible from any of them.
            jr = await client.get(random.choice(bases) + f"/jobs/{job_id}", headers=headers)
            stats.record("GET /jobs/{id}", jr.status_code, (time.monotonic() - p0) * 1000)
            body = jr.json() if jr.status_code == 200 else {}
            if body.get("status") in ("done", "error"):
                entry["final"] = body["status"]
                break
        entry["seconds"] = round(time.monotonic() - t0, 1)
    stats.jobs.append(entry)


async def run(args, tokens) -> dict:
    import httpx

    bases = [b.rstrip("/") for b in args.base_url]
    stats = Stats()
    limits = httpx.Limits(max_connections=args.users + 16, max_keepalive_connections=args.users)
    async with httpx.AsyncClient(timeout=args.timeout, limits=limits, verify=not args.insecure) as client:
        stop_at = time.monotonic() + args.duration
        tasks = []
        if args.start_jobs:
            tasks += [asyncio.create_task(account_job(client, bases, label, token, stats, args.job_timeout))
                      for label, token in tokens]
        for i in range(args.users):
            if args.ramp:
                await asyncio.sleep(args.ramp / args.users)
            token = tokens[i % len(tokens)][1]
            tasks.append(asyncio.create_task(virtual_user(client, bases, token, stats, stop_at, args.think_ms)))
        await asyncio.gather(*tasks)
    stats.finished = time.monotonic()
    return stats.summary()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="EverFit.ai multi-user load test.")
    parser.add_argument("--base-url", action="append", required=True,
                        help="API base, e.g. https://everfit.ai/api (repeat for several replicas)")
    parser.add_argument("--users", type=int, default=20, help="concurrent virtual users")
    parser.add_argument("--duration", type=float, default=60, help="seconds of traffic")
    parser.add_argument("--ramp", type=float, default=5, help="seconds to start all users")
    parser.add_argument("--think-ms", type=float, default=200, help="max random pause between requests")
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--env-file", type=Path, default=ROOT / "secrets" / "turbo.env")
    parser.add_argument("--email", action="append", help="limit to these accounts (repeatable)")
    parser.add_argument("--token-minutes", type=int, default=30)
    parser.add_argument("--start-jobs", action="store_true", help="each account starts one evaluation")
    parser.add_argument("--i-understand-this-costs-money", action="store_true")
    parser.add_argument("--simulated-server", action="store_true",
                        help="the target runs AGENT_RUNNER=simulated on localhost (no cost)")
    parser.add_argument("--job-timeout", type=float, default=900)
    parser.add_argument("--insecure", action="store_true", help="skip TLS verification (local tests only)")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    local = all(b.startswith(("http://127.0.0.1", "http://localhost")) for b in args.base_url)
    if args.simulated_server and not local:
        raise SystemExit("--simulated-server is only for local servers.")
    if args.start_jobs and not (args.i_understand_this_costs_money or args.simulated_server):
        raise SystemExit("--start-jobs runs real agent evaluations on a deployed server (OpenAI cost). "
                         "Add --i-understand-this-costs-money to confirm, or use the local simulated runner.")

    tokens = mint_tokens(args.env_file, args.email, args.token_minutes)
    print(f"Load test: {args.users} virtual users over {len(tokens)} accounts, {args.duration:.0f} s, "
          f"{len(args.base_url)} base URL(s){', with one evaluation per account' if args.start_jobs else ''}.")
    summary = asyncio.run(run(args, tokens))
    print(render_markdown(summary))
    if args.json_out:
        args.json_out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0 if summary["error_rate"] < 0.01 else 1


if __name__ == "__main__":
    sys.exit(main())
