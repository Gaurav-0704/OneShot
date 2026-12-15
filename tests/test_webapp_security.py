"""
Tests for the web app's access control and request hardening
(webapp/app.py, webapp/security.py, webapp/routes/api.py, webapp/routes/files.py).

No network, no API keys: each test builds the Flask app on a temp directory.
"""
from pathlib import Path

import pytest

from webapp import security
from webapp.app import create_app

PASSWORD = "correct-horse-battery"
SECRET = "s" * 64

_ENV_VARS = (
    "APP_PASSWORD", "SECRET_KEY", "ONESHOT_ENV", "RAILWAY_ENVIRONMENT",
    "RAILWAY_ENVIRONMENT_NAME", "VERCEL", "ALLOW_DEMO_RESET", "ALLOWED_ORIGIN",
    "LLM_PROVIDER", "LLM_MODEL", "ANTHROPIC_API_KEY",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in _ENV_VARS:
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    return tmp_path


def _prod_app(root: Path, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", PASSWORD)
    monkeypatch.setenv("SECRET_KEY", SECRET)
    app = create_app(root, production=True)
    app.config["TESTING"] = True
    return app


def _login(client, password=PASSWORD):
    return client.post("/login", data={"password": password})


# ── Production refuses to run open ────────────────────────────────────────────

def test_production_refuses_to_start_without_password(root):
    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        create_app(root, production=True)


def test_production_refuses_short_password_or_missing_secret(root, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "short")
    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        create_app(root, production=True)
    monkeypatch.setenv("APP_PASSWORD", PASSWORD)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(root, production=True)


def test_railway_environment_counts_as_production(monkeypatch):
    assert security.is_production() is False
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    assert security.is_production() is True
    monkeypatch.setenv("ONESHOT_ENV", "local")
    assert security.is_production() is False


def test_vercel_counts_as_production(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    assert security.is_production() is True


def test_local_mode_stays_open_without_password(root):
    app = create_app(root, production=False)
    assert app.test_client().get("/api/status").status_code == 200


# ── Login gate ────────────────────────────────────────────────────────────────

def test_api_requires_login_in_production(root, monkeypatch):
    c = _prod_app(root, monkeypatch).test_client()
    assert c.get("/api/env").status_code == 401
    assert c.get("/").status_code == 302
    assert c.get("/healthz").status_code == 200


def test_login_with_correct_password_grants_access(root, monkeypatch):
    c = _prod_app(root, monkeypatch).test_client()
    assert _login(c).status_code == 302
    assert c.get("/api/env").status_code == 200


def test_wrong_password_is_rejected_and_throttled(root, monkeypatch):
    c = _prod_app(root, monkeypatch).test_client()
    for _ in range(security.LOGIN_MAX_FAILURES):
        r = _login(c, "wrong-password-123")
        assert r.status_code == 200 and b"Incorrect password" in r.data
    # Even the right password is refused while throttled.
    assert _login(c).status_code == 429
    assert c.get("/api/env").status_code == 401


def test_session_cookie_is_hardened_in_production(root, monkeypatch):
    app = _prod_app(root, monkeypatch)
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_login_throttle_window_expires():
    t = security.LoginThrottle(max_failures=2, window_seconds=10)
    t.record_failure("ip", now=0)
    t.record_failure("ip", now=1)
    assert t.is_blocked("ip", now=2)
    assert not t.is_blocked("ip", now=12)


# ── CSRF guard ────────────────────────────────────────────────────────────────

def test_cross_origin_post_is_refused(root):
    c = create_app(root, production=False).test_client()
    r = c.put("/api/env", json={"set": {"LLM_MODEL": "x"}},
              headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_same_origin_post_is_allowed(root):
    c = create_app(root, production=False).test_client()
    r = c.put("/api/env", json={"set": {"LLM_MODEL": "x"}},
              headers={"Origin": "http://localhost"})
    assert r.status_code == 200


def test_origin_allowed_helper():
    assert security.origin_allowed(None, "http://a.test/")
    assert security.origin_allowed("https://a.test", "http://a.test/")
    assert not security.origin_allowed("https://b.test", "http://a.test/")
    assert security.origin_allowed("https://b.test", "http://a.test/", "https://b.test")


# ── /api/env allowlist ────────────────────────────────────────────────────────

def test_env_rejects_unknown_keys(root):
    c = create_app(root, production=False).test_client()
    r = c.put("/api/env", json={"set": {"LD_PRELOAD": "/tmp/x.so"}})
    assert r.status_code == 400
    assert not (root / ".env").exists()
    r = c.delete("/api/env", json={"unset": ["PATH"]})
    assert r.status_code == 400


def test_env_rejects_newline_injection(root):
    c = create_app(root, production=False).test_client()
    r = c.put("/api/env", json={"set": {"LLM_MODEL": "x\nAPP_PASSWORD=pwned"}})
    assert r.status_code == 400
    assert not (root / ".env").exists()


def test_env_allows_known_keys_locally(root):
    c = create_app(root, production=False).test_client()
    r = c.put("/api/env", json={"set": {"LLM_MODEL": "m1", "ANTHROPIC_API_KEY": "k"}})
    assert r.status_code == 200
    assert "LLM_MODEL=m1" in (root / ".env").read_text()


def test_env_blocks_api_key_changes_in_production(root, monkeypatch):
    c = _prod_app(root, monkeypatch).test_client()
    _login(c)
    assert c.put("/api/env", json={"set": {"ANTHROPIC_API_KEY": "k"}}).status_code == 403
    assert c.delete("/api/env", json={"unset": ["ANTHROPIC_API_KEY"]}).status_code == 403
    assert c.put("/api/env", json={"set": {"LLM_MODEL": "m1"}}).status_code == 200


# ── Clear data / reset-demo ───────────────────────────────────────────────────

def _seed_data(root: Path) -> Path:
    resume = root / "config" / "master_resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")
    return resume


def test_reset_requires_confirmation(root):
    resume = _seed_data(root)
    c = create_app(root, production=False).test_client()
    assert c.post("/api/reset-demo", json={}).status_code == 400
    assert resume.exists()
    assert c.post("/api/reset-demo", json={"confirm": "RESET"}).status_code == 200
    assert not resume.exists()


def test_reset_disabled_in_production_by_default(root, monkeypatch):
    resume = _seed_data(root)
    c = _prod_app(root, monkeypatch).test_client()
    _login(c)
    assert c.post("/api/reset-demo", json={"confirm": "RESET"}).status_code == 403
    assert resume.exists()


def test_reset_can_be_enabled_in_production(root, monkeypatch):
    resume = _seed_data(root)
    monkeypatch.setenv("ALLOW_DEMO_RESET", "1")
    c = _prod_app(root, monkeypatch).test_client()
    _login(c)
    assert c.post("/api/reset-demo", json={"confirm": "RESET"}).status_code == 200
    assert not resume.exists()


def test_reset_requires_login_in_production(root, monkeypatch):
    monkeypatch.setenv("ALLOW_DEMO_RESET", "1")
    c = _prod_app(root, monkeypatch).test_client()
    assert c.post("/api/reset-demo", json={"confirm": "RESET"}).status_code == 401


# ── File routes ───────────────────────────────────────────────────────────────

def test_tailored_file_serving_blocks_sibling_dir_traversal(root):
    tailored = root / "outputs" / "tailored"
    (tailored / "job-1").mkdir(parents=True)
    (tailored / "job-1" / "resume.txt").write_text("ok")
    sibling = root / "outputs" / "tailored_secret"
    sibling.mkdir(parents=True)
    (sibling / "s.txt").write_text("secret")
    c = create_app(root, production=False).test_client()
    assert c.get("/api/files/tailored/job-1/resume.txt").data == b"ok"
    assert c.get("/api/files/tailored/..%2Ftailored_secret/s.txt").status_code in (403, 404)


def test_open_folder_rejects_paths_outside_outputs(root):
    c = create_app(root, production=False).test_client()
    r = c.post("/api/files/open-folder", json={"path": str(root / "outputs" / "tailored_x")})
    assert r.status_code == 403


def test_open_folder_unavailable_in_production(root, monkeypatch):
    c = _prod_app(root, monkeypatch).test_client()
    _login(c)
    r = c.post("/api/files/open-folder", json={"path": str(root / "outputs" / "tailored")})
    assert r.status_code == 404
