"""Offline validation for the opt-in GKE public HTTPS manifests."""
import importlib.util
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "render_public_access.py"
spec = importlib.util.spec_from_file_location("render_public_access", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_renders_ingress_and_managed_certificate():
    resources = list(yaml.safe_load_all(module.render("app.example.com", "turbo-ip")))
    assert [r["kind"] for r in resources] == ["ManagedCertificate", "Ingress"]
    assert resources[0]["spec"]["domains"] == ["app.example.com"]
    ingress = resources[1]
    assert ingress["spec"]["rules"][0]["host"] == "app.example.com"
    assert ingress["metadata"]["annotations"]["kubernetes.io/ingress.global-static-ip-name"] == "turbo-ip"
    backend = ingress["spec"]["rules"][0]["http"]["paths"][0]["backend"]["service"]
    assert backend["name"] == "turbo-frontend"
    assert backend["port"]["number"] == 80


@pytest.mark.parametrize("hostname,static_ip", [
    ("", "turbo-ip"),
    ("no-dot", "turbo-ip"),
    ("a..example.com", "turbo-ip"),
    ("app.example.com", "bad_name"),
    ("app.example.com", ""),
])
def test_rejects_bad_inputs(hostname, static_ip):
    with pytest.raises(ValueError):
        module.render(hostname, static_ip)
