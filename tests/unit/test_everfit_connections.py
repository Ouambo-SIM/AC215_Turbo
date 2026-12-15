"""Database connection tests: URL/SSRF validation, credentials, tables, schema, switching."""
import pytest
from everfit import connections
from everfit.connections import ConnectionValidationError, probe_connection, validate_supabase_url
from everfit_testkit import GOOD_KEY, GOOD_URL, OTHER_URL, PUBLIC_IP, FakeSupabase, sample_records

PUBLIC = lambda host: PUBLIC_IP  # noqa: E731


# ---------------------------------------------------------------- URL validation / SSRF
@pytest.mark.unit
@pytest.mark.parametrize("url", [
    "https://abcdefghijklmnopqrst.supabase.co",
    "https://abcdefghijklmnopqrst.supabase.co/",
    "  HTTPS://ABCDEFGHIJKLMNOPQRST.SUPABASE.CO  ",
])
def test_valid_project_urls_are_normalized(url):
    assert validate_supabase_url(url, resolver=PUBLIC) == GOOD_URL


@pytest.mark.unit
@pytest.mark.parametrize("url", [
    "", "not a url", "http://abcdefghijklmnopqrst.supabase.co",
    "https://evil.example.com", "https://abcdefghijklmnopqrst.supabase.co.evil.com",
    "https://supabase.co", "https://short.supabase.co",
    "https://abcdefghijklmnopqrst.supabase.co:8443",
    "https://user:pw@abcdefghijklmnopqrst.supabase.co",
    "https://abcdefghijklmnopqrst.supabase.co/rest/v1",
    "https://abcdefghijklmnopqrst.supabase.co?x=1",
    "https://abcdefghijklmnopqrst.supabase.co#frag",
    "https://169.254.169.254", "https://localhost", "https://10.0.0.1",
    "file:///etc/passwd", "gopher://abcdefghijklmnopqrst.supabase.co",
    "https://" + "a" * 300 + ".supabase.co",
])
def test_unsafe_or_foreign_urls_are_rejected(url):
    with pytest.raises(ConnectionValidationError):
        validate_supabase_url(url, resolver=PUBLIC)


@pytest.mark.unit
@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"], ["10.1.2.3"], ["169.254.169.254"], ["192.168.0.5"], ["::1"],
    ["fe80::1%eth0"], ["104.18.38.10", "172.16.0.9"], [], ["not-an-ip"],
])
def test_hosts_resolving_to_internal_addresses_are_rejected(addresses):
    with pytest.raises(ConnectionValidationError):
        validate_supabase_url(GOOD_URL, resolver=lambda host: addresses)


@pytest.mark.unit
def test_unresolvable_host_is_rejected():
    def fail(host):
        raise OSError("no such host")

    with pytest.raises(ConnectionValidationError, match="could not be found"):
        validate_supabase_url(GOOD_URL, resolver=fail)


@pytest.mark.unit
def test_real_resolver_is_used_by_default(monkeypatch):
    monkeypatch.setattr(connections.socket, "getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("104.18.38.10", 443))])
    assert validate_supabase_url(GOOD_URL) == GOOD_URL


# ---------------------------------------------------------------- keys and tables
@pytest.mark.unit
@pytest.mark.parametrize("key", ["", "short", "has spaces in the key value", "x" * 5000, "key\nwith-newline-0123456789"])
def test_invalid_keys_are_rejected(key):
    with pytest.raises(ConnectionValidationError):
        connections.validate_api_key(key)


@pytest.mark.unit
def test_table_defaults_to_drift_dataset_and_keeps_capitalization():
    assert connections.validate_table(None) == "Drift_Dataset"
    assert connections.validate_table("  ") == "Drift_Dataset"
    assert connections.validate_table("My_Table2") == "My_Table2"


@pytest.mark.unit
@pytest.mark.parametrize("table", ["sales;DROP TABLE x", "public.sales", "1abc", "a-b", 'x"y', "a" * 64])
def test_unsafe_table_names_are_rejected(table):
    with pytest.raises(ConnectionValidationError):
        connections.validate_table(table)


# ---------------------------------------------------------------- probe
def _probe(supabase, url=GOOD_URL, key=GOOD_KEY, table=None):
    return probe_connection(url, key, table, resolver=PUBLIC, fetch=supabase.fetch)


@pytest.mark.unit
def test_probe_reports_a_valid_connection():
    fake = FakeSupabase()
    fake.add()

    report = _probe(fake)

    assert report.table == "Drift_Dataset" and report.rows_checked == 40
    assert report.host == "abcdefghijklmnopqrst.supabase.co"
    assert report.key_kind == "unknown" and report.warnings == []
    assert GOOD_KEY not in repr(report.__dict__.get("key_fingerprint"))


@pytest.mark.unit
def test_probe_warns_about_privileged_keys():
    key = "sb_secret_0123456789abcdefghij"
    fake = FakeSupabase()
    fake.add(key=key)

    report = _probe(fake, key=key)

    assert report.key_kind == "secret" and "read-only key is recommended" in report.warnings[0]


@pytest.mark.unit
@pytest.mark.parametrize("setup, kwargs, message", [
    (dict(), dict(key=GOOD_KEY + "-wrong"), "rejected the API key"),
    (dict(), dict(table="Other_Table"), "was not found"),
    (dict(), dict(url=OTHER_URL), "Could not reach"),
    (dict(records=[]), dict(), "table is empty"),
    (dict(records=[{"id": 1}]), dict(), "missing required columns"),
    (dict(records=sample_records(10)), dict(), "at least 32"),
    (dict(records=sample_records(sales_quantity="lots")), dict(), "Non-numeric"),
    (dict(records=sample_records(lag_features="{oops")), dict(), "invalid lag_features"),
    (dict(records=sample_records(created_at="yesterday")), dict(), "timestamps"),
])
def test_probe_failures_have_clear_safe_messages(setup, kwargs, message):
    fake = FakeSupabase()
    fake.add(**setup)

    with pytest.raises(ConnectionValidationError) as err:
        _probe(fake, **kwargs)

    assert message in str(err.value)
    assert GOOD_KEY not in str(err.value)


@pytest.mark.unit
@pytest.mark.parametrize("raw, field", [
    ("permission denied for table Drift_Dataset (42501)", "key"),
    ("ReadTimeout: timed out", "url"),
    ("something totally unexpected", None),
])
def test_probe_maps_other_errors(raw, field):
    def fetch(*a, **k):
        raise RuntimeError(raw + " " + GOOD_KEY)

    with pytest.raises(ConnectionValidationError) as err:
        probe_connection(GOOD_URL, GOOD_KEY, None, resolver=PUBLIC, fetch=fetch)

    assert err.value.field == field
    assert GOOD_KEY not in str(err.value)


# ---------------------------------------------------------------- API: connect / switch / disconnect
def _connect(client, url=GOOD_URL, key=GOOD_KEY, table=None):
    body = {"url": url, "key": key}
    if table is not None:
        body["table"] = table
    return client.post("/connection", json=body)


@pytest.mark.integration
def test_connect_stores_an_encrypted_key_and_never_returns_it(everfit_env):
    from everfit.security import decrypt_secret
    import os

    client = everfit_env.client("new@example.edu", connected=False)
    everfit_env.supabase.add()

    response = _connect(client)

    assert response.status_code == 200
    assert GOOD_KEY not in response.text
    assert response.json()["connection"]["table"] == "Drift_Dataset"
    ws = everfit_env.store.get_workspace(everfit_env.store.get_user_by_email("new@example.edu")["id"])
    assert ws["db_key_ciphertext"] != GOOD_KEY and GOOD_KEY not in ws["db_key_ciphertext"]
    assert decrypt_secret(ws["db_key_ciphertext"], os.environ["EVERFIT_ENCRYPTION_KEY"]) == GOOD_KEY
    assert GOOD_KEY not in client.get("/connection").text
    assert GOOD_KEY not in str(everfit_env.store.list_events(ws["id"]))


@pytest.mark.integration
def test_custom_table_name_is_used_with_its_capitalization(everfit_env):
    client = everfit_env.client("new@example.edu", connected=False)
    everfit_env.supabase.add(table="Sales_History")

    response = _connect(client, table="Sales_History")

    assert response.status_code == 200
    assert response.json()["connection"]["table"] == "Sales_History"
    assert everfit_env.supabase.calls[-1] == (GOOD_URL, "Sales_History")


@pytest.mark.integration
@pytest.mark.parametrize("kwargs, status", [
    (dict(url="http://abcdefghijklmnopqrst.supabase.co"), 400),
    (dict(url="https://internal.service.local"), 400),
    (dict(key="definitely-the-wrong-key-123"), 400),
    (dict(table="Missing_Table"), 400),
    (dict(table="bad;name"), 400),
])
def test_invalid_connections_are_refused(everfit_env, kwargs, status):
    client = everfit_env.client("new@example.edu", connected=False)
    everfit_env.supabase.add()

    response = _connect(client, **kwargs)

    assert response.status_code == status
    assert client.get("/connection").json()["connection"] is None


@pytest.mark.integration
def test_failed_change_keeps_the_previous_connection(everfit_env):
    client = everfit_env.client()
    before = client.get("/connection").json()["connection"]

    failed = _connect(client, key="definitely-the-wrong-key-123")

    assert failed.status_code == 400
    assert client.get("/connection").json()["connection"] == before


@pytest.mark.integration
def test_switching_to_another_database(everfit_env):
    client = everfit_env.client()
    everfit_env.supabase.add(url=OTHER_URL, key="other-project-key-0123456789", table="Drift_Dataset")

    response = _connect(client, url=OTHER_URL, key="other-project-key-0123456789")

    assert response.status_code == 200
    assert client.get("/connection").json()["connection"]["host"] == "tsrqponmlkjihgfedcba.supabase.co"


@pytest.mark.integration
def test_disconnect_then_operations_are_blocked(everfit_env):
    client = everfit_env.client()

    assert client.delete("/connection").json() == {"connection": None}

    assert client.post("/evaluations").status_code == 409
    assert client.post("/models/upload", files={"file": ("m.joblib", b"x")}).status_code == 409


@pytest.mark.integration
def test_connection_cannot_change_while_a_run_is_active(everfit_env, monkeypatch):
    import threading

    from everfit_testkit import wait_for_job

    release = threading.Event()
    monkeypatch.setattr(everfit_env.turbo_api, "run_agent", lambda job: release.wait(5) and {"incident_id": "i1"})
    client = everfit_env.client()
    job = client.post("/evaluations").json()["job_id"]
    try:
        assert _connect(client).status_code == 409
        assert client.delete("/connection").status_code == 409
    finally:
        release.set()
    wait_for_job(client, job)


@pytest.mark.integration
def test_connect_without_encryption_key_fails_safely(everfit_env, monkeypatch):
    client = everfit_env.client("new@example.edu", connected=False)
    everfit_env.supabase.add()
    monkeypatch.setenv("EVERFIT_ENCRYPTION_KEY", "")

    response = _connect(client)

    assert response.status_code == 503
    assert client.get("/connection").json()["connection"] is None


@pytest.mark.integration
@pytest.mark.parametrize("endpoint", ["/evaluations", "/experiments"])
def test_revoked_credentials_block_cloud_work(
    everfit_env, monkeypatch, endpoint
):
    client = everfit_env.client()

    for project in list(everfit_env.supabase.projects):
        everfit_env.supabase.projects[project] = RuntimeError(
            "Unregistered API key"
        )

    launched = []

    def unexpected_start(*args, **kwargs):
        launched.append(True)
        raise AssertionError("Invalid credentials launched a job")

    monkeypatch.setattr(
        everfit_env.turbo_api,
        "_start_job",
        unexpected_start,
    )

    response = client.post(endpoint)

    assert response.status_code == 409
    assert "Reconnect" in response.json()["detail"]
    assert not launched
