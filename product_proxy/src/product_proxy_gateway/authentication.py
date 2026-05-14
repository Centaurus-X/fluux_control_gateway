from __future__ import annotations

from typing import Any

from product_proxy_gateway.identity import make_subject, make_session_record, verify_password


def authenticate_dev_client(frame: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    auth = frame.get("auth", {})
    client_id = frame.get("client_id") or auth.get("client_id")
    if not client_id:
        raise PermissionError("client_id is required")
    local_dev_config = config.get("identity", {}).get("local_dev", {})
    if not local_dev_config.get("enabled", False):
        raise PermissionError("Local development authentication is disabled")
    dev_clients = config.get("identity", {}).get("dev_clients", {})
    client_profile = dev_clients.get(client_id)
    if not client_profile:
        raise PermissionError("Unknown dev client")
    token = auth.get("token")
    expected = client_profile.get("token")
    if expected and token != expected:
        raise PermissionError("Invalid dev token")
    return make_subject(
        client_profile.get("subject_kind", "user"),
        client_profile.get("subject_ref", client_id),
        client_profile.get("roles", []),
        client_profile.get("tenant_ref"),
        {"client_id": client_id, "auth_provider": "local_dev"},
    )


def authenticate_postgres_password(frame: dict[str, Any], config: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    provider_config = config.get("identity", {}).get("providers", {}).get("postgres", {})
    if not provider_config.get("enabled", False):
        raise PermissionError("PostgreSQL credential provider is disabled")
    if not provider_config.get("allow_password_login", True):
        raise PermissionError("PostgreSQL password login is disabled")

    auth = frame.get("auth", {})
    username = str(auth.get("username", ""))
    password = str(auth.get("password", ""))
    if not username or not password:
        raise PermissionError("PostgreSQL username and password are required")

    connection = runtime.get("postgres_connection")
    if connection is None:
        raise RuntimeError("PostgreSQL connection is required for postgres_password authentication")

    from product_proxy_gateway.postgres_client import fetch_postgres_user_credentials

    record = fetch_postgres_user_credentials(connection, username)
    if record is None:
        raise PermissionError("Invalid username or password")
    if not bool(record.get("enabled", False)):
        raise PermissionError("User is disabled")
    password_hash = str(record.get("password_hash", ""))
    if not password_hash:
        raise PermissionError("User has no PostgreSQL credential")
    if not verify_password(password, password_hash):
        raise PermissionError("Invalid username or password")

    return make_subject(
        "user",
        str(record["user_id"]),
        list(record.get("roles", [])),
        record.get("tenant_ref"),
        {
            "client_id": frame.get("client_id"),
            "auth_provider": "postgres",
            "username": record.get("username"),
            "email": record.get("email"),
        },
    )


def authenticate_session_token(frame: dict[str, Any], config: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    del config
    auth = frame.get("auth", {})
    token = str(auth.get("token", ""))
    if not token:
        raise PermissionError("Session token is required")
    connection = runtime.get("postgres_connection")
    if connection is None:
        raise RuntimeError("PostgreSQL connection is required for session_token authentication")

    from product_proxy_gateway.postgres_client import validate_session_token

    record = validate_session_token(connection, token)
    if record is None:
        raise PermissionError("Invalid or revoked session token")
    return make_subject(
        record.get("subject_kind", "user"),
        record.get("subject_ref", ""),
        record.get("roles", []),
        record.get("tenant_ref"),
        {"client_id": frame.get("client_id"), "auth_provider": "postgres_session"},
    )


def authenticate_ldap_password(frame: dict[str, Any], config: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    ldap_config = config.get("identity", {}).get("providers", {}).get("ldap", {})
    if not ldap_config.get("enabled", False):
        raise PermissionError("LDAP provider is disabled")
    auth = frame.get("auth", {})
    username = str(auth.get("username", ""))
    password = str(auth.get("password", ""))

    from product_proxy_gateway.ldap_auth import authenticate_ldap_password as ldap_bind_password

    identity = ldap_bind_password(username, password, ldap_config)
    connection = runtime.get("postgres_connection")
    if connection is not None:
        from product_proxy_gateway.postgres_client import upsert_external_identity_user

        subject_ref = upsert_external_identity_user(connection, identity)
    else:
        subject_ref = f"ldap:{identity.get('provider_id')}:{identity.get('external_subject')}"

    return make_subject(
        "user",
        subject_ref,
        list(identity.get("roles", [])),
        None,
        {
            "client_id": frame.get("client_id"),
            "auth_provider": "ldap",
            "username": identity.get("username"),
            "email": identity.get("email"),
            "external_subject": identity.get("external_subject"),
        },
    )


def create_persistent_session_for_subject(
    subject: dict[str, Any],
    config: dict[str, Any],
    runtime: dict[str, Any],
) -> str | None:
    session_config = config.get("identity", {}).get("sessions", {})
    if not session_config.get("create_session_after_password_login", True):
        return None
    connection = runtime.get("postgres_connection")
    if connection is None:
        return None
    ttl_seconds = int(session_config.get("ttl_seconds", 28800))
    token, record = make_session_record(subject, ttl_seconds, 1)
    from product_proxy_gateway.postgres_client import create_postgres_session

    create_postgres_session(connection, record)
    return token


def authenticate_client_frame(frame: dict[str, Any], config: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    auth = frame.get("auth", {})
    method = auth.get("method", "dev_token")
    if method == "dev_token":
        subject = authenticate_dev_client(frame, config)
        subject["metadata"]["session_token"] = None
        return subject
    if method == "postgres_password":
        subject = authenticate_postgres_password(frame, config, runtime)
        subject["metadata"]["session_token"] = create_persistent_session_for_subject(subject, config, runtime)
        return subject
    if method == "session_token":
        subject = authenticate_session_token(frame, config, runtime)
        subject["metadata"]["session_token"] = None
        return subject
    if method == "ldap_password":
        subject = authenticate_ldap_password(frame, config, runtime)
        subject["metadata"]["session_token"] = create_persistent_session_for_subject(subject, config, runtime)
        return subject
    raise PermissionError(f"Unsupported auth method: {method}")
