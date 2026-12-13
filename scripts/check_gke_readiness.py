#!/usr/bin/env python3
"""Read-only GKE/HTTPS/CI deployment readiness summary for EverFit.ai.

No resource creation, mutation, scaling, DNS changes or secret output.
Examples:
  python3 scripts/check_gke_readiness.py
  python3 scripts/check_gke_readiness.py --url https://app.example.com
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
VARIABLES = (
    "DEPLOY_GCP_PROJECT", "DEPLOY_GKE_CLUSTER", "DEPLOY_GKE_LOCATION",
    "DEPLOY_ARTIFACT_REGISTRY", "DEPLOY_WIF_PROVIDER",
    "DEPLOY_SERVICE_ACCOUNT", "DEPLOY_CLOUD_RUN_REGION",
)


def read_command(args: list[str], *, cwd: Path | None = None) -> str | None:
    try:
        run = subprocess.run(args, cwd=cwd, text=True, capture_output=True,
                             check=False, timeout=25)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout.strip() if run.returncode == 0 else None


def read_pulumi_outputs() -> dict:
    output = read_command(["pulumi", "stack", "output", "--json"],
                          cwd=ROOT / "infrastructure")
    if not output:
        return {}
    try:
        value = json.loads(output)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def status(label: str, passed: bool, details: str) -> bool:
    print(f"{'PASS' if passed else 'CHECK'}  {label}: {details}")
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", help="Deployment GCP project (otherwise Pulumi output)")
    parser.add_argument("--cluster", help="Existing GKE cluster (otherwise Pulumi output)")
    parser.add_argument("--location", help="Cluster region/zone (otherwise Pulumi output)")
    parser.add_argument("--url", help="Optional deployed HTTPS website to probe")
    args = parser.parse_args()

    print("EverFit.ai GKE/CI readiness — READ ONLY")
    print("---------------------------------------")
    tools = {name: bool(shutil.which(name)) for name in ("gcloud", "kubectl", "pulumi", "gh")}
    for tool, available in tools.items():
        status(tool, available, "installed" if available else "install or configure it")

    infra = read_pulumi_outputs() if tools["pulumi"] else {}
    project = args.project or infra.get("deployment_project", "")
    cluster = args.cluster or infra.get("cluster_name", "")
    location = args.location or infra.get("cluster_location", "")
    have_target = all((project, cluster, location))
    status("deployment target", have_target,
           f"{project or '?'} / {cluster or '?'} / {location or '?'}")
    print("Note: these must name YOUR approved deployment project, not necessarily training GCP.")

    if have_target and tools["gcloud"]:
        live = read_command(["gcloud", "container", "clusters", "describe", cluster,
                             "--project", project, "--location", location,
                             "--format=value(status)"])
        status("GKE cluster", bool(live) and live.upper() == "RUNNING",
               live or "not accessible or not created")
        run_job_region = infra.get("region", "")
        if run_job_region:
            job = read_command(["gcloud", "run", "jobs", "describe", "everfit-agent",
                                "--project", project, "--region", run_job_region,
                                "--format=value(metadata.name)"])
            status("Cloud Run agent job", bool(job),
                   "accessible" if job else "missing or permissions insufficient")

    if have_target and tools["kubectl"]:
        expected = f"gke_{project}_{location}_{cluster}"
        current = read_command(["kubectl", "config", "current-context"])
        matched = current == expected
        status("Kubernetes context", matched, "correct cluster" if matched else
               f"expected {expected}; current is {current or 'unset'}")
        if matched:
            for kind, name in (("deployment", "turbo-api"),
                               ("deployment", "turbo-frontend"),
                               ("service", "turbo-frontend"),
                               ("hpa", "turbo-api")):
                result = read_command(["kubectl", "--context", expected,
                                       "-n", "turbo", "get", kind, name, "-o", "name"])
                status(f"{kind} {name}", bool(result),
                       "present" if result else "missing or not accessible")
            cert = read_command(["kubectl", "--context", expected,
                                 "-n", "turbo", "get", "managedcertificate",
                                 "turbo-public-cert", "-o", "name"])
            status("GKE HTTPS certificate", bool(cert),
                   "resource present (verify Active separately)" if cert else "not configured yet")
            ing = read_command(["kubectl", "--context", expected,
                                "-n", "turbo", "get", "ingress", "turbo-public", "-o", "name"])
            status("public Ingress", bool(ing),
                   "resource present" if ing else "not configured yet")

    if tools["gh"]:
        listing = read_command(["gh", "variable", "list", "-R", "Ouambo-SIM/AC215_Turbo"])
        names = {line.split("\t")[0].split()[0] for line in listing.splitlines() if line.strip()} if listing else set()
        missing = [name for name in VARIABLES if name not in names]
        status("GitHub deployment variable names", bool(names) and not missing,
               "all seven present" if names and not missing else
               f"not verified or missing: {', '.join(missing)}")
    else:
        print("CHECK  GitHub deployment variables: install/login gh, then run: ")
        print("       gh variable list -R Ouambo-SIM/AC215_Turbo")

    if args.url:
        if not args.url.startswith("https://"):
            status("public HTTPS", False, "provide an https:// URL")
        else:
            try:
                with urlopen(Request(args.url.rstrip("/") + "/api/health",
                                     headers={"User-Agent": "EverFit-readiness/1"}), timeout=12) as response:
                    body = response.read(2048).decode("utf-8", errors="replace")
                    valid = response.status == 200 and json.loads(body).get("status") == "ok"
                    status("public HTTPS + API health", valid,
                           "HTTP 200 and status=ok" if valid else "unexpected health response")
            except (HTTPError, URLError, OSError, ValueError) as exc:
                status("public HTTPS + API health", False, type(exc).__name__)

    print("---------------------------------------")
    print("This report does NOT prove login, database access, forecasting, cost, or autoscaling.")
    print("Next: docs/MS5_DEPLOYMENT_FINISH.md, then public end-to-end smoke test.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
