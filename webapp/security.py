"""
webapp/security.py — deployment-mode detection and request hardening.

OneShot holds LLM API keys and a person's résumé, so a public deployment must
never run open. The rules:

* Local use (``python run.py``) stays zero-config: no password needed.
* Production (``wsgi.py`` under gunicorn, or any Railway environment) refuses
  to start unless APP_PASSWORD and SECRET_KEY are set to non-trivial values.
* State-changing requests from a foreign Origin are rejected (CSRF guard on
  top of SameSite=Lax cookies).
* Failed logins are rate-limited per client IP.
"""
from __future__ import annotations

import hmac
import os
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

MIN_PASSWORD_LEN = 12
MIN_SECRET_KEY_LEN = 32

# Login throttling: at most this many failures per IP inside the window.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 15 * 60

# The only keys the Settings page may write through PUT/DELETE /api/env.
# Anything else (PATH, LD_PRELOAD, APP_PASSWORD, RESUME_URL, ...) is refused.
ENV_WRITABLE_KEYS = frozenset({
    "LLM_PROVIDER",
    "LLM_MODEL",
    "LLM_MODEL_CHEAP",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "CLAUDE_BUDGET_USD",
    "ATS_TARGET_MIN",
    "ATS_MAX_REWRITES",
})
API_KEY_NAMES = frozenset({"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"})

_TRUTHY = {"1", "true", "yes", "on"}


def is_production() -> bool:
    """True when running as a deployed server rather than on a laptop.

    ONESHOT_ENV=production forces it on; ONESHOT_ENV=local forces it off.
    Otherwise any Railway or Vercel environment counts as production.
    """
    mode = os.environ.get("ONESHOT_ENV", "").strip().lower()
    if mode == "production":
        return True
    if mode == "local":
        return False
    return any(os.environ.get(v) for v in (
        "RAILWAY_ENVIRONMENT", "RAILWAY_ENVIRONMENT_NAME", "VERCEL",
    ))


def flag(name: str) -> bool:
    """Read a boolean feature flag from the environment."""
    return os.environ.get(name, "").strip().lower() in _TRUTHY


def check_production_config(password: str, secret_key: str) -> None:
    """Raise RuntimeError if a production deployment is not locked down.

    Failing at startup is deliberate: a crash-looping deploy is visible and
    harmless, an open one leaks API keys and résumé data to anyone.
    """
    problems: list[str] = []
    if len(password) < MIN_PASSWORD_LEN:
        problems.append(f"APP_PASSWORD must be set (at least {MIN_PASSWORD_LEN} characters)")
    if len(secret_key) < MIN_SECRET_KEY_LEN:
        problems.append(
            f"SECRET_KEY must be set (at least {MIN_SECRET_KEY_LEN} characters; "
            "generate one with: python -c \"import secrets; print(secrets.token_hex(32))\")"
        )
    if problems:
        raise RuntimeError(
            "Refusing to start OneShot in production without access control: "
            + "; ".join(problems)
            + ". Set ONESHOT_ENV=local only for a private, non-public machine."
        )


def passwords_match(given: str, expected: str) -> bool:
    """Constant-time password comparison."""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


class LoginThrottle:
    """In-memory sliding-window limiter for failed logins (one gunicorn worker)."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES,
                 window_seconds: float = LOGIN_WINDOW_SECONDS) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def is_blocked(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            return len(self._prune(key, now)) >= self.max_failures

    def record_failure(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


def origin_allowed(origin: str | None, host_url: str, allowed_origin: str = "") -> bool:
    """CSRF guard: a state-changing request's Origin must be this server.

    Requests without an Origin header (curl, same-origin GETs in old browsers)
    are allowed; browsers always send Origin on cross-site POST/PUT/DELETE.
    """
    if not origin:
        return True
    def _norm(u: str) -> tuple[str, str]:
        parts = urlsplit(u)
        return parts.scheme.lower(), parts.netloc.lower()
    own_scheme, own_netloc = _norm(host_url)
    o_scheme, o_netloc = _norm(origin)
    if o_netloc == own_netloc:
        # Behind a TLS-terminating proxy the scheme can differ; host match is what counts.
        return True
    return bool(allowed_origin) and _norm(allowed_origin) == (o_scheme, o_netloc)


def validate_env_value(value: str) -> bool:
    """Reject values that could inject extra lines into .env."""
    return not any(ch in value for ch in ("\n", "\r", "\x00"))
