from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from product_proxy_gateway.config_loader import load_config
from product_proxy_gateway.identity import create_password_hash
from product_proxy_gateway.main import validate_proxy_config
from product_proxy_gateway.postgres_client import connect_postgres, run_migration_directory


def add_common_config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default="config/proxy_config.yaml")


def escape_sql_text(value: str) -> str:
    return str(value).replace("'", "''")


def resolve_project_path(config: dict[str, Any], value: str | Path) -> Path:
    candidate = Path(value).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    root = Path(str(config.get("_meta", {}).get("project_root", Path.cwd()))).expanduser().resolve()
    return (root / candidate).resolve()


def make_user_password_sql(username: str, password_hash: str) -> str:
    escaped_username = escape_sql_text(username)
    escaped_hash = escape_sql_text(password_hash)
    return (
        "update proxy_gateway.users "
        f"set password_hash = '{escaped_hash}', "
        "auth_provider = 'postgres_local', "
        "updated_at = now(), "
        "session_version = session_version + 1 "
        f"where lower(username) = lower('{escaped_username}');"
    )


def make_set_user_password_sql(username: str, password: str) -> str:
    return make_user_password_sql(username, create_password_hash(password))


def make_register_worker_sql(worker_id: str, display_name: str | None = None) -> str:
    escaped_worker_id = escape_sql_text(worker_id)
    escaped_display_name = escape_sql_text(display_name or worker_id)
    return (
        "insert into proxy_gateway.workers(worker_id, display_name, enabled) "
        f"values ('{escaped_worker_id}', '{escaped_display_name}', true) "
        "on conflict (worker_id) do update set "
        "display_name = excluded.display_name, enabled = true, updated_at = now();"
    )


def make_insert_worker_sql(worker_id: str, display_name: str | None = None) -> str:
    return make_register_worker_sql(worker_id, display_name)


def make_revoke_user_sessions_sql(user_id: str) -> str:
    escaped_user_id = escape_sql_text(user_id)
    return (
        "update proxy_gateway.users "
        "set session_version = session_version + 1, updated_at = now() "
        f"where user_id = '{escaped_user_id}';"
    )


def run_check_config(args: argparse.Namespace) -> int:
    config = load_config(Path(args.config))
    errors = validate_proxy_config(config)
    print(json.dumps({"status": "error" if errors else "ok", "errors": errors}, indent=2, sort_keys=True))
    return 1 if errors else 0


def run_migrate(args: argparse.Namespace) -> int:
    config = load_config(Path(args.config))
    migration_dir = resolve_project_path(config, args.migration_dir)
    connection = connect_postgres(config)
    run_migration_directory(connection, migration_dir)
    print(json.dumps({"status": "ok", "migration_dir": str(migration_dir)}, indent=2, sort_keys=True))
    return 0


def run_hash_password(args: argparse.Namespace) -> int:
    print(create_password_hash(str(args.password)))
    return 0


def run_set_user_password_sql(args: argparse.Namespace) -> int:
    print(make_set_user_password_sql(str(args.username), str(args.password)))
    return 0


def run_register_worker_sql(args: argparse.Namespace) -> int:
    print(make_register_worker_sql(str(args.worker_id), str(args.display_name or args.worker_id)))
    return 0


def run_revoke_user_sessions_sql(args: argparse.Namespace) -> int:
    print(make_revoke_user_sessions_sql(str(args.user_id)))
    return 0


def run_audit_tail(args: argparse.Namespace) -> int:
    config = load_config(Path(args.config))
    connection = connect_postgres(config)
    rows = connection.execute(
        """
        select audit_id, event_type, outcome, created_at, subject_json, resource_json, details_json
        from proxy_gateway.audit_log
        order by created_at desc
        limit %s
        """,
        (int(args.limit),),
    ).fetchall()
    records: list[dict[str, Any]] = []
    for row in rows:
        records.append(
            {
                "audit_id": row[0],
                "event_type": row[1],
                "outcome": row[2],
                "created_at": row[3].isoformat() if hasattr(row[3], "isoformat") else str(row[3]),
                "subject": row[4],
                "resource": row[5],
                "details": row[6],
            }
        )
    print(json.dumps({"status": "ok", "records": records}, indent=2, sort_keys=True))
    return 0


def configure_subparsers(subparsers: Any) -> None:
    check_parser = subparsers.add_parser("check-config", help="Validate proxy configuration")
    add_common_config_argument(check_parser)
    check_parser.set_defaults(handler=run_check_config)

    migrate_parser = subparsers.add_parser("migrate", help="Run SQL migrations")
    add_common_config_argument(migrate_parser)
    migrate_parser.add_argument("--migration-dir", "--dir", default="db/postgres/init")
    migrate_parser.set_defaults(handler=run_migrate)

    hash_parser = subparsers.add_parser("hash-password", help="Create a PostgreSQL password hash")
    hash_parser.add_argument("password")
    hash_parser.set_defaults(handler=run_hash_password)

    password_hash_parser = subparsers.add_parser("password-hash", help="Alias for hash-password")
    password_hash_parser.add_argument("password")
    password_hash_parser.set_defaults(handler=run_hash_password)

    set_password_parser = subparsers.add_parser("set-user-password-sql", help="Print SQL to set a user password hash")
    set_password_parser.add_argument("username")
    set_password_parser.add_argument("password")
    set_password_parser.set_defaults(handler=run_set_user_password_sql)

    set_password_alias_parser = subparsers.add_parser("set-password-sql", help="Alias for set-user-password-sql")
    set_password_alias_parser.add_argument("username")
    set_password_alias_parser.add_argument("password")
    set_password_alias_parser.set_defaults(handler=run_set_user_password_sql)

    register_worker_parser = subparsers.add_parser("register-worker-sql", help="Print SQL to register a known worker")
    register_worker_parser.add_argument("worker_id")
    register_worker_parser.add_argument("display_name", nargs="?", default="")
    register_worker_parser.set_defaults(handler=run_register_worker_sql)

    revoke_parser = subparsers.add_parser("revoke-user-sessions-sql", help="Print SQL to revoke all user sessions")
    revoke_parser.add_argument("user_id")
    revoke_parser.set_defaults(handler=run_revoke_user_sessions_sql)

    audit_parser = subparsers.add_parser("audit-tail", help="Print recent audit records")
    add_common_config_argument(audit_parser)
    audit_parser.add_argument("--limit", default="20")
    audit_parser.set_defaults(handler=run_audit_tail)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Proxy Gateway PostgreSQL/Admin helper CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    configure_subparsers(subparsers)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
