from types import SimpleNamespace

import pytest

from product_proxy_gateway.authentication import authenticate_client_frame
from product_proxy_gateway.identity import create_password_hash, hash_token
from product_proxy_gateway.runtime_state import create_runtime_state


def make_config():
    return {
        "identity": {
            "local_dev": {"enabled": True},
            "sessions": {
                "create_session_after_password_login": True,
                "ttl_seconds": 3600,
            },
            "providers": {
                "postgres": {
                    "enabled": True,
                    "allow_password_login": True,
                },
                "ldap": {"enabled": False},
            },
            "dev_clients": {
                "engineering_client": {
                    "token": "dev-token",
                    "subject_kind": "user",
                    "subject_ref": "user_engineering",
                    "tenant_ref": "default",
                    "roles": ["engineer", "operator"],
                }
            },
        },
        "registry": {"known_worker_ids": []},
    }


def make_fetchone_result(row):
    def fetchone():
        return row

    return SimpleNamespace(fetchone=fetchone)


def make_fake_postgres_connection():
    password_hash = create_password_hash("secret")
    created_sessions = []

    def execute(sql, params=None):
        normalized_sql = " ".join(str(sql).split())
        if "from proxy_gateway.users u" in normalized_sql:
            return make_fetchone_result(
                (
                    "user_engineering",
                    "engineer",
                    "engineer@example.org",
                    "Engineering User",
                    True,
                    password_hash,
                    1,
                    ["engineer", "operator"],
                )
            )
        if "insert into proxy_gateway.sessions" in normalized_sql:
            created_sessions.append(params)
            return make_fetchone_result(("session_001",))
        if "from proxy_gateway.sessions s" in normalized_sql:
            token_hash = hash_token("valid-session")
            supplied_hash = params[0]
            if supplied_hash != token_hash:
                return make_fetchone_result(None)
            return make_fetchone_result(
                (
                    "session_001",
                    "user",
                    "user_engineering",
                    ["engineer", "operator"],
                    "default",
                    1,
                    SimpleNamespace(isoformat=make_isoformat),
                    None,
                    1,
                    True,
                )
            )
        return make_fetchone_result(None)

    def read_created_sessions():
        return list(created_sessions)

    return SimpleNamespace(execute=execute, read_created_sessions=read_created_sessions)


def make_isoformat():
    return "2026-05-09T00:00:00+00:00"


def test_authenticate_dev_token():
    config = make_config()
    runtime = create_runtime_state(config)
    frame = {
        "type": "hello",
        "client_id": "engineering_client",
        "auth": {"method": "dev_token", "token": "dev-token"},
    }
    result = authenticate_client_frame(frame, config, runtime)
    assert result["subject_ref"] == "user_engineering"
    assert result["metadata"]["auth_provider"] == "local_dev"


def test_authenticate_postgres_password_creates_session_token():
    config = make_config()
    runtime = create_runtime_state(config)
    runtime["postgres_connection"] = make_fake_postgres_connection()
    frame = {
        "type": "hello",
        "client_id": "engineering_ws_01",
        "auth": {
            "method": "postgres_password",
            "username": "engineer",
            "password": "secret",
        },
    }
    result = authenticate_client_frame(frame, config, runtime)
    assert result["subject_ref"] == "user_engineering"
    assert result["metadata"]["auth_provider"] == "postgres"
    assert isinstance(result["metadata"]["session_token"], str)
    assert runtime["postgres_connection"].read_created_sessions()


def test_authenticate_postgres_password_rejects_wrong_password():
    config = make_config()
    runtime = create_runtime_state(config)
    runtime["postgres_connection"] = make_fake_postgres_connection()
    frame = {
        "type": "hello",
        "client_id": "engineering_ws_01",
        "auth": {
            "method": "postgres_password",
            "username": "engineer",
            "password": "wrong",
        },
    }
    with pytest.raises(PermissionError):
        authenticate_client_frame(frame, config, runtime)


def test_authenticate_session_token():
    config = make_config()
    runtime = create_runtime_state(config)
    runtime["postgres_connection"] = make_fake_postgres_connection()
    frame = {
        "type": "hello",
        "client_id": "engineering_ws_01",
        "auth": {"method": "session_token", "token": "valid-session"},
    }
    result = authenticate_client_frame(frame, config, runtime)
    assert result["subject_ref"] == "user_engineering"
    assert result["metadata"]["auth_provider"] == "postgres_session"


def test_ldap_is_rejected_when_disabled():
    config = make_config()
    runtime = create_runtime_state(config)
    frame = {
        "type": "hello",
        "client_id": "ldap_client",
        "auth": {
            "method": "ldap_password",
            "username": "philipp",
            "password": "secret",
        },
    }
    with pytest.raises(PermissionError):
        authenticate_client_frame(frame, config, runtime)
