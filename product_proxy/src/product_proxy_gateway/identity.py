from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

PBKDF2_ITERATIONS = 390000
PASSWORD_HASH_VERSION = "pbkdf2-sha256-v1"
TOKEN_HASH_VERSION = "sha256-token-v1"


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z")


def create_password_hash(password: str, salt: bytes | None = None) -> str:
    active_salt = salt or secrets.token_bytes(32)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        active_salt,
        PBKDF2_ITERATIONS,
    )
    salt_text = base64.urlsafe_b64encode(active_salt).decode("ascii")
    hash_text = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"{PASSWORD_HASH_VERSION}${PBKDF2_ITERATIONS}${salt_text}${hash_text}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 4:
        return False
    version, iterations_text, salt_text, expected_text = parts
    if version != PASSWORD_HASH_VERSION:
        return False
    try:
        iterations = int(iterations_text)
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(expected_text.encode("ascii"))
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def create_session_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return f"{TOKEN_HASH_VERSION}${digest}"


def make_subject(
    subject_kind: str,
    subject_ref: str,
    roles: list[str] | None = None,
    tenant_ref: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "subject_kind": subject_kind,
        "subject_ref": subject_ref,
        "roles": list(roles or []),
        "tenant_ref": tenant_ref,
        "metadata": dict(metadata or {}),
    }


def make_session_record(
    subject: dict[str, Any],
    ttl_seconds: int,
    session_version: int = 1,
) -> tuple[str, dict[str, Any]]:
    token = create_session_token()
    expires_at = utc_now() + timedelta(seconds=ttl_seconds)
    record = {
        "token_hash": hash_token(token),
        "subject": dict(subject),
        "session_version": session_version,
        "created_at": utc_now_iso(),
        "expires_at": expires_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "revoked_at": None,
    }
    return token, record


def is_session_record_active(record: dict[str, Any], expected_session_version: int | None = None) -> bool:
    if record.get("revoked_at"):
        return False
    expires_at_text = record.get("expires_at")
    if not isinstance(expires_at_text, str):
        return False
    normalized = expires_at_text.replace("Z", "+00:00")
    try:
        expires_at = datetime.fromisoformat(normalized)
    except ValueError:
        return False
    if expires_at <= utc_now():
        return False
    if expected_session_version is not None:
        if int(record.get("session_version", 0)) != int(expected_session_version):
            return False
    return True
