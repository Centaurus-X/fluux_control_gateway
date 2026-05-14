from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from product_proxy_gateway.identity import hash_token


def build_postgres_dsn(config: dict[str, Any]) -> str:
    pg = config.get("postgres", {})
    host = pg.get("host", "127.0.0.1")
    port = int(pg.get("port", 5432))
    database = pg.get("database", "proxy_gateway")
    user = pg.get("user", "proxy_gateway")
    password = pg.get("password", "proxy_gateway_dev_password")
    sslmode = pg.get("sslmode", "disable")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}?sslmode={sslmode}"


def connect_postgres(config: dict[str, Any]) -> Any:
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("psycopg is required for PostgreSQL support") from exc
    return psycopg.connect(build_postgres_dsn(config), autocommit=True)


def run_sql_file(connection: Any, path: str | Path) -> None:
    sql = Path(path).read_text(encoding="utf-8")
    connection.execute(sql)


def run_migration_directory(connection: Any, directory: str | Path) -> None:
    migration_dir = Path(directory)
    for path in sorted(migration_dir.glob("*.sql")):
        run_sql_file(connection, path)


def fetch_acl_rules(connection: Any) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        select rule_id, enabled, effect, subject_kind, subject_ref,
               roles_json, actions_json, topic_filters_json, resource_json
        from proxy_gateway.acl_rules
        order by priority asc, rule_id asc
        """
    ).fetchall()
    rules: list[dict[str, Any]] = []
    for row in rows:
        rules.append(
            {
                "rule_id": row[0],
                "enabled": row[1],
                "effect": row[2],
                "subject_kind": row[3],
                "subject_ref": row[4],
                "roles": row[5],
                "actions": row[6],
                "topic_filters": row[7],
                "resource": row[8],
            }
        )
    return rules


def fetch_known_worker_ids(connection: Any) -> list[str]:
    rows = connection.execute(
        "select worker_id from proxy_gateway.workers where enabled = true order by worker_id"
    ).fetchall()
    return [str(row[0]) for row in rows]


def fetch_postgres_user_credentials(connection: Any, username: str) -> dict[str, Any] | None:
    row = connection.execute(
        """
        select u.user_id, u.username, u.email, u.display_name, u.enabled,
               u.password_hash, u.session_version,
               coalesce(jsonb_agg(ur.role_id order by ur.role_id)
                   filter (where ur.role_id is not null), '[]'::jsonb) as roles_json
        from proxy_gateway.users u
        left join proxy_gateway.user_roles ur on ur.user_id = u.user_id
        where lower(u.username) = lower(%s)
        group by u.user_id, u.username, u.email, u.display_name, u.enabled,
                 u.password_hash, u.session_version
        """,
        (username,),
    ).fetchone()
    if row is None:
        return None
    return {
        "user_id": row[0],
        "username": row[1],
        "email": row[2],
        "display_name": row[3],
        "enabled": row[4],
        "password_hash": row[5],
        "session_version": row[6],
        "roles": list(row[7] or []),
    }


def create_postgres_session(connection: Any, record: dict[str, Any]) -> str:
    subject = record.get("subject", {})
    subject_kind = subject.get("subject_kind", "user")
    subject_ref = subject.get("subject_ref", "")
    roles_json = json.dumps(subject.get("roles", []))
    tenant_ref = subject.get("tenant_ref")
    row = connection.execute(
        """
        insert into proxy_gateway.sessions(
            session_id, token_hash, subject_kind, subject_ref, tenant_ref,
            roles_json, session_version, expires_at, revoked_at
        )
        values (gen_random_uuid()::text, %s, %s, %s, %s, %s::jsonb, %s, %s::timestamptz, null)
        returning session_id
        """,
        (
            record.get("token_hash"),
            subject_kind,
            subject_ref,
            tenant_ref,
            roles_json,
            int(record.get("session_version", 1)),
            record.get("expires_at"),
        ),
    ).fetchone()
    return str(row[0])


def validate_session_token(connection: Any, token: str) -> dict[str, Any] | None:
    token_hash = hash_token(token)
    row = connection.execute(
        """
        select s.session_id, s.subject_kind, s.subject_ref, s.roles_json, s.tenant_ref,
               s.session_version, s.expires_at, s.revoked_at,
               u.session_version as user_session_version, u.enabled as user_enabled
        from proxy_gateway.sessions s
        left join proxy_gateway.users u on u.user_id = s.subject_ref and s.subject_kind = 'user'
        where s.token_hash = %s
        """,
        (token_hash,),
    ).fetchone()
    if row is None:
        return None

    revoked_at = row[7]
    user_enabled = row[9]
    if revoked_at is not None:
        return None
    if user_enabled is not None and not bool(user_enabled):
        return None

    session_version = int(row[5])
    user_session_version = row[8]
    if user_session_version is not None and session_version != int(user_session_version):
        return None

    return {
        "session_id": row[0],
        "subject_kind": row[1],
        "subject_ref": row[2],
        "roles": list(row[3] or []),
        "tenant_ref": row[4],
        "session_version": session_version,
        "expires_at": row[6].isoformat() if row[6] else None,
    }


def make_external_user_id(provider_id: str, external_subject: str) -> str:
    digest = hash_token(f"{provider_id}:{external_subject}").split("$", 1)[1][:24]
    return f"user_ext_{digest}"


def upsert_external_identity_user(connection: Any, identity: dict[str, Any]) -> str:
    provider_id = str(identity.get("provider_id", "openldap_default"))
    external_subject = str(identity.get("external_subject", ""))
    user_id = make_external_user_id(provider_id, external_subject)
    username = identity.get("username")
    email = identity.get("email")
    display_name = identity.get("display_name") or username or user_id
    roles = list(identity.get("roles", []))
    raw_profile_json = json.dumps(identity.get("raw_profile", {}))

    connection.execute(
        """
        insert into proxy_gateway.users(user_id, username, email, display_name, enabled, auth_provider)
        values (%s, %s, %s, %s, true, %s)
        on conflict (user_id) do update set
            username = excluded.username,
            email = excluded.email,
            display_name = excluded.display_name,
            auth_provider = excluded.auth_provider,
            updated_at = now()
        """,
        (user_id, username, email, display_name, provider_id),
    )
    connection.execute(
        """
        insert into proxy_gateway.external_identities(
            provider_id, external_subject, user_id, username, email, display_name,
            last_login_at, raw_profile_json
        )
        values (%s, %s, %s, %s, %s, %s, now(), %s::jsonb)
        on conflict (provider_id, external_subject) do update set
            user_id = excluded.user_id,
            username = excluded.username,
            email = excluded.email,
            display_name = excluded.display_name,
            last_login_at = now(),
            raw_profile_json = excluded.raw_profile_json,
            updated_at = now()
        """,
        (provider_id, external_subject, user_id, username, email, display_name, raw_profile_json),
    )
    for role in roles:
        connection.execute(
            """
            insert into proxy_gateway.user_roles(user_id, role_id, source_provider_id)
            values (%s, %s, %s)
            on conflict (user_id, role_id) do update set
                source_provider_id = excluded.source_provider_id
            """,
            (user_id, str(role), provider_id),
        )
    return user_id


def revoke_session(connection: Any, session_id: str) -> None:
    connection.execute(
        "update proxy_gateway.sessions set revoked_at = now() where session_id = %s",
        (session_id,),
    )


def revoke_all_user_sessions(connection: Any, user_id: str) -> None:
    connection.execute(
        "update proxy_gateway.users set session_version = session_version + 1 where user_id = %s",
        (user_id,),
    )


def upsert_proxy_runtime(connection: Any, proxy_id: str, metadata: dict[str, Any] | None = None) -> None:
    metadata_json = json.dumps(metadata or {}, sort_keys=True)
    connection.execute(
        """
        insert into proxy_gateway.proxies(proxy_id, display_name, enabled, metadata_json, last_seen_at)
        values (%s, %s, true, %s::jsonb, now())
        on conflict (proxy_id) do update set
            enabled = true,
            metadata_json = proxy_gateway.proxies.metadata_json || excluded.metadata_json,
            last_seen_at = now(),
            updated_at = now()
        """,
        (str(proxy_id), str((metadata or {}).get("instance_name", proxy_id)), metadata_json),
    )


def upsert_client_connection(
    connection: Any,
    proxy_id: str,
    session_id: str,
    client_id: str,
    subject: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> None:
    subject_json = json.dumps(subject or {}, sort_keys=True)
    metadata_json = json.dumps(metadata or {}, sort_keys=True)
    subject_kind = str((subject or {}).get("subject_kind", "unknown"))
    subject_ref = str((subject or {}).get("subject_ref", client_id))
    connection.execute(
        """
        insert into proxy_gateway.clients(
            client_id, subject_kind, subject_ref, display_name, enabled,
            metadata_json, online, active_session_id, last_seen_at, last_connected_at
        )
        values (%s, %s, %s, %s, true, %s::jsonb, true, %s, now(), now())
        on conflict (client_id) do update set
            subject_kind = excluded.subject_kind,
            subject_ref = excluded.subject_ref,
            metadata_json = proxy_gateway.clients.metadata_json || excluded.metadata_json,
            online = true,
            active_session_id = excluded.active_session_id,
            last_seen_at = now(),
            last_connected_at = now(),
            updated_at = now()
        """,
        (str(client_id), subject_kind, subject_ref, str(client_id), metadata_json, str(session_id)),
    )
    connection.execute(
        """
        insert into proxy_gateway.client_connections(
            session_id, client_id, proxy_id, subject_json, metadata_json,
            connected, connected_at, last_seen_at
        )
        values (%s, %s, %s, %s::jsonb, %s::jsonb, true, now(), now())
        on conflict (session_id) do update set
            client_id = excluded.client_id,
            proxy_id = excluded.proxy_id,
            subject_json = excluded.subject_json,
            metadata_json = proxy_gateway.client_connections.metadata_json || excluded.metadata_json,
            connected = true,
            disconnected_at = null,
            last_seen_at = now()
        """,
        (str(session_id), str(client_id), str(proxy_id), subject_json, metadata_json),
    )


def mark_client_connection_offline(
    connection: Any,
    session_id: str,
    client_id: str | None = None,
) -> None:
    connection.execute(
        """
        update proxy_gateway.client_connections
        set connected = false,
            disconnected_at = now(),
            last_seen_at = now()
        where session_id = %s
        """,
        (str(session_id),),
    )
    if client_id:
        connection.execute(
            """
            update proxy_gateway.clients c
            set online = exists (
                    select 1
                    from proxy_gateway.client_connections cc
                    where cc.client_id = c.client_id and cc.connected = true
                ),
                active_session_id = (
                    select cc.session_id
                    from proxy_gateway.client_connections cc
                    where cc.client_id = c.client_id and cc.connected = true
                    order by cc.last_seen_at desc nulls last
                    limit 1
                ),
                last_disconnected_at = now(),
                last_seen_at = now(),
                updated_at = now()
            where c.client_id = %s
            """,
            (str(client_id),),
        )


def upsert_worker_presence_runtime(
    connection: Any,
    worker_id: str,
    presence: dict[str, Any] | None = None,
    known: bool | None = None,
) -> None:
    presence_payload = dict(presence or {})
    metadata_json = json.dumps({"last_presence": presence_payload}, sort_keys=True)
    capabilities = presence_payload.get("capabilities")
    if not isinstance(capabilities, list):
        capabilities = []
    capabilities_json = json.dumps(capabilities, sort_keys=True)
    enabled = True if known is None else bool(known)
    connection.execute(
        """
        insert into proxy_gateway.workers(
            worker_id, display_name, enabled, capabilities_json,
            metadata_json, last_presence_json, status, last_seen_at
        )
        values (%s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, 'online', now())
        on conflict (worker_id) do update set
            enabled = proxy_gateway.workers.enabled or excluded.enabled,
            capabilities_json = case
                when jsonb_array_length(excluded.capabilities_json) > 0 then excluded.capabilities_json
                else proxy_gateway.workers.capabilities_json
            end,
            metadata_json = proxy_gateway.workers.metadata_json || excluded.metadata_json,
            last_presence_json = excluded.last_presence_json,
            status = 'online',
            last_seen_at = now(),
            updated_at = now()
        """,
        (str(worker_id), str(worker_id), enabled, capabilities_json, metadata_json, json.dumps(presence_payload, sort_keys=True)),
    )


def mark_stale_workers(connection: Any, stale_after_seconds: int) -> int:
    row = connection.execute(
        """
        update proxy_gateway.workers
        set status = 'stale', updated_at = now()
        where last_seen_at is not null
          and last_seen_at < now() - (%s::text || ' seconds')::interval
          and coalesce(status, '') <> 'stale'
        returning worker_id
        """,
        (int(stale_after_seconds),),
    ).fetchall()
    return len(row or [])
