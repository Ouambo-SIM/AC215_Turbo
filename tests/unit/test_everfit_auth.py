"""Security tests: sign-in, sessions, lockout, throttling, CSRF and endpoint protection."""
import pytest
from everfit_testkit import TEST_PASSWORD
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def _anon(env, **headers):
    return TestClient(env.turbo_api.app, headers={"X-EverFit-Request": "1", **headers})


def _login(client, email="alice@example.edu", password=TEST_PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_login_sets_an_httponly_strict_session_cookie(everfit_env):
    everfit_env.add_user("alice@example.edu")
    client = _anon(everfit_env)

    response = _login(client)

    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "everfit_session=" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    assert response.json()["user"]["email"] == "alice@example.edu"
    assert "password" not in response.text.lower()


def test_secure_cookie_flag_is_on_by_default(everfit_env, monkeypatch):
    monkeypatch.delenv("EVERFIT_COOKIE_SECURE")
    everfit_env.add_user("alice@example.edu")

    response = _login(_anon(everfit_env))

    assert "secure" in response.headers["set-cookie"].lower()


def test_login_email_is_case_insensitive(everfit_env):
    everfit_env.add_user("alice@example.edu")
    assert _login(_anon(everfit_env), "  Alice@Example.EDU ").status_code == 200


def test_wrong_password_and_unknown_email_get_the_same_answer(everfit_env):
    everfit_env.add_user("alice@example.edu")
    client = _anon(everfit_env)

    wrong = _login(client, password="not the right password")
    unknown = _login(client, email="nobody@example.edu")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid email or password."}


def test_disabled_account_cannot_sign_in(everfit_env):
    everfit_env.add_user("alice@example.edu")
    everfit_env.store.set_user_active("alice@example.edu", False)
    assert _login(_anon(everfit_env)).status_code == 401


def test_account_locks_after_repeated_failures(everfit_env):
    everfit_env.add_user("alice@example.edu")
    client = _anon(everfit_env)
    for _ in range(5):
        assert _login(client, password="wrong password!!!").status_code == 401

    locked = _login(client)            # even the right password is refused while locked

    assert locked.status_code == 429


def test_successful_login_resets_the_failure_count(everfit_env):
    everfit_env.add_user("alice@example.edu")
    client = _anon(everfit_env)
    for _ in range(4):
        _login(client, password="wrong password!!!")
    assert _login(client).status_code == 200
    for _ in range(4):
        _login(client, password="wrong password!!!")
    assert _login(client).status_code == 200


def test_per_ip_throttle(everfit_env, monkeypatch):
    monkeypatch.setenv("EVERFIT_LOGIN_PER_IP", "3")
    client = _anon(everfit_env)
    codes = [_login(client, email=f"n{i}@example.edu").status_code for i in range(4)]
    assert codes == [401, 401, 401, 429]


def test_trusted_proxy_header_is_used_for_throttling(everfit_env, monkeypatch):
    monkeypatch.setenv("EVERFIT_LOGIN_PER_IP", "1")
    monkeypatch.setenv("EVERFIT_TRUST_PROXY", "1")
    a = _anon(everfit_env, **{"X-Real-IP": "203.0.113.1"})
    b = _anon(everfit_env, **{"X-Real-IP": "203.0.113.2"})
    assert _login(a, email="x@example.edu").status_code == 401
    assert _login(b, email="x@example.edu").status_code == 401      # different client
    assert _login(a, email="x@example.edu").status_code == 429


def test_allowlist_blocks_accounts_not_listed(everfit_env, monkeypatch):
    everfit_env.add_user("alice@example.edu")
    everfit_env.add_user("mallory@example.edu")
    client_a, client_m = _anon(everfit_env), _anon(everfit_env)
    assert _login(client_m, "mallory@example.edu").status_code == 200
    monkeypatch.setenv("EVERFIT_AUTHORIZED_EMAILS", "alice@example.edu, other@example.edu")

    assert _login(client_a).status_code == 200
    assert _login(_anon(everfit_env), "mallory@example.edu").status_code == 401
    assert client_m.get("/auth/me").status_code == 401          # existing session also ends


def test_sign_in_unconfigured_returns_503(everfit_env, monkeypatch):
    everfit_env.add_user("alice@example.edu")
    monkeypatch.setenv("EVERFIT_SESSION_SECRET", "")
    assert _login(_anon(everfit_env)).status_code == 503


@pytest.mark.parametrize("method, path", [
    ("get", "/auth/me"), ("get", "/connection"), ("post", "/connection"), ("delete", "/connection"),
    ("post", "/models/demo"), ("post", "/models/upload"), ("get", "/models"),
    ("post", "/evaluations"), ("post", "/experiments"), ("get", "/jobs/abc"), ("post", "/decisions"),
])
def test_every_workspace_endpoint_requires_sign_in(everfit_env, method, path):
    response = getattr(_anon(everfit_env), method)(path)
    assert response.status_code == 401


def test_public_endpoints_need_no_sign_in(everfit_env):
    client = _anon(everfit_env)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


def test_logout_ends_the_session(everfit_env):
    client = everfit_env.client(connected=False)
    assert client.get("/auth/me").status_code == 200

    client.post("/auth/logout")

    assert client.get("/auth/me").status_code == 401


def test_tampered_or_expired_cookie_is_rejected(everfit_env, monkeypatch):
    from everfit.security import make_session_token

    user = everfit_env.add_user("alice@example.edu")
    expired = make_session_token(user["id"], user["email"], "s" * 48, -1)
    client = _anon(everfit_env)
    client.cookies.set("everfit_session", expired)
    assert client.get("/auth/me").status_code == 401
    client.cookies.set("everfit_session", "v1.garbage.garbage")
    assert client.get("/auth/me").status_code == 401


def test_token_for_another_email_is_rejected(everfit_env):
    from everfit.security import make_session_token

    user = everfit_env.add_user("alice@example.edu")
    token = make_session_token(user["id"], "someone@else.edu", "s" * 48, 60)
    assert _anon(everfit_env, Authorization=f"Bearer {token}").get("/auth/me").status_code == 401


def test_cookie_sessions_need_the_csrf_header_for_changes(everfit_env):
    client = everfit_env.client(connected=False)
    plain = TestClient(everfit_env.turbo_api.app)
    plain.cookies = client.cookies

    assert plain.get("/auth/me").status_code == 200                 # reads are fine
    assert plain.delete("/connection").status_code == 403           # changes need the header
    assert client.delete("/connection").status_code == 200


def test_bearer_sessions_work_without_cookie_and_are_stateless_across_replicas(everfit_env):
    """A token from one replica works on another: nothing session-related is kept in memory."""
    from everfit.security import make_session_token

    user = everfit_env.add_user("alice@example.edu")
    token = make_session_token(user["id"], user["email"], "s" * 48, 600)
    replica_b = TestClient(everfit_env.turbo_api.app, headers={"Authorization": f"Bearer {token}"})

    assert replica_b.get("/auth/me").json()["user"]["email"] == "alice@example.edu"
    assert replica_b.delete("/connection").status_code == 200       # no CSRF header needed


def test_me_reports_workspace_status_without_secrets(everfit_env):
    client = everfit_env.client()

    body = client.get("/auth/me").json()

    ws = body["workspace"]
    assert ws["connection"]["table"] == "Drift_Dataset"
    assert ws["connection"]["host"] == "abcdefghijklmnopqrst.supabase.co"
    assert ws["production_model"]["source"] == "demo"
    assert "test-anon-key" not in str(body)
    assert body["user"]["can_upload_models"] is True


def test_validation_errors_never_echo_submitted_values(everfit_env):
    client = everfit_env.client(connected=False)

    response = client.post("/connection", json={"url": "https://x.supabase.co", "key": ["sk-SECRET-VALUE"]})

    assert response.status_code == 422
    assert "sk-SECRET-VALUE" not in response.text
