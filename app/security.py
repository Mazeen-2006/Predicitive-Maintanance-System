"""Authentication, password verification, rate limiting, role guards, and CSRF protection."""

from collections import defaultdict
import hashlib
import hmac
import secrets
import time
from fastapi import HTTPException, Request


class NotAuthenticatedError(Exception):
    """Raised when an unauthenticated user requests a protected page."""


# In-memory failed login tracker: username -> list of failure timestamps (epoch seconds)
_LOGIN_FAILURES: dict[str, list[float]] = defaultdict(list)
MAX_FAILURES_PER_MIN = 5
WINDOW_SECONDS = 60.0


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify password against '<salt_hex>$<pbkdf2_sha256_hex>' using constant-time comparison."""
    if not stored_hash or "$" not in stored_hash:
        return False
    salt_hex, expected_hex = stored_hash.split("$", 1)
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    derived_hex = hashlib.pbkdf2_hmac(
        "sha256", plain_password.encode("utf-8"), salt, 100_000
    ).hex()
    return hmac.compare_digest(derived_hex, expected_hex)


def is_rate_limited(username: str) -> bool:
    """Return True if username has >= 5 failed logins in the last 60 seconds."""
    key = username.strip().lower()
    now = time.monotonic()
    recent = [ts for ts in _LOGIN_FAILURES[key] if now - ts < WINDOW_SECONDS]
    _LOGIN_FAILURES[key] = recent
    return len(recent) >= MAX_FAILURES_PER_MIN


def record_login_failure(username: str) -> None:
    """Record a failed login attempt for rate limiting."""
    key = username.strip().lower()
    _LOGIN_FAILURES[key].append(time.monotonic())


def clear_login_failures(username: str) -> None:
    """Clear failure history after a successful login."""
    _LOGIN_FAILURES.pop(username.strip().lower(), None)


def get_current_user(request: Request) -> dict | None:
    """Return the logged-in user dict from session, or None."""
    return request.session.get("user")


def require_user(request: Request) -> dict:
    """Ensure a user is logged in, otherwise trigger redirect to /login."""
    user = get_current_user(request)
    if not user:
        raise NotAuthenticatedError()
    return user


def require_role(request: Request, role: str) -> dict:
    """Ensure the logged-in user has the expected role, otherwise raise 403."""
    user = require_user(request)
    if user.get("role") != role:
        raise HTTPException(status_code=403, detail="You do not have permission to view this page.")
    return user


def get_csrf_token(request: Request) -> str:
    """Return the per-session CSRF token, creating one if absent."""
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def verify_csrf(request: Request, submitted_token: str | None) -> None:
    """Validate the submitted CSRF token against the session token."""
    expected = request.session.get("csrf_token")
    if not expected or not submitted_token or not hmac.compare_digest(expected, submitted_token):
        raise HTTPException(status_code=403, detail="Invalid or missing security token (CSRF). Please reload and try again.")


def flash(request: Request, message: str, category: str = "info") -> None:
    """Store a one-time notification banner in the session."""
    messages = request.session.get("flashes", [])
    messages.append({"message": message, "category": category})
    request.session["flashes"] = messages


def pop_flashes(request: Request) -> list[dict]:
    """Retrieve and clear pending flash messages."""
    return request.session.pop("flashes", [])
