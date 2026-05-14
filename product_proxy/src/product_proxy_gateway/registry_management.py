from __future__ import annotations

import asyncio
import logging
from typing import Any

from product_proxy_gateway.audit import append_memory_audit, insert_audit_record, make_audit_record
from product_proxy_gateway.pending_requests import prune_expired_pending_requests

LOGGER = logging.getLogger(__name__)


def _bump_metric(runtime: dict[str, Any], name: str, amount: int = 1) -> None:
    runtime.setdefault("metrics", {}).setdefault(name, 0)
    runtime["metrics"][name] += int(amount)


def _get_proxy_id(config: dict[str, Any]) -> str:
    return str(config.get("proxy", {}).get("proxy_id", "proxy_v01_8_7"))


def _cfg_bool(config: dict[str, Any], section: str, key: str, default: bool) -> bool:
    value = config.get(section, {}).get(key, default)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return bool(default)


def _cfg_float(config: dict[str, Any], section: str, key: str, default: float) -> float:
    try:
        return float(config.get(section, {}).get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _cfg_int(config: dict[str, Any], section: str, key: str, default: int) -> int:
    try:
        return int(config.get(section, {}).get(key, default))
    except (TypeError, ValueError):
        return int(default)


def registry_persistence_enabled(config: dict[str, Any]) -> bool:
    return _cfg_bool(config, "registry", "persistence_enabled", True)


def audit_postgres_enabled(config: dict[str, Any]) -> bool:
    return _cfg_bool(config, "audit", "postgres_enabled", True)


def audit_memory_enabled(config: dict[str, Any]) -> bool:
    return _cfg_bool(config, "audit", "memory_enabled", True)


def get_maintenance_interval_seconds(config: dict[str, Any]) -> float:
    registry_value = config.get("registry", {}).get("maintenance_interval_seconds")
    if registry_value is not None:
        try:
            return float(registry_value)
        except (TypeError, ValueError):
            return 1.0
    return _cfg_float(config, "maintenance", "interval_seconds", 1.0)


def get_heartbeat_interval_seconds(config: dict[str, Any]) -> float:
    return _cfg_float(config, "registry", "heartbeat_interval_seconds", 30.0)


def get_worker_stale_after_seconds(config: dict[str, Any]) -> int:
    return _cfg_int(config, "registry", "worker_stale_after_seconds", 180)


def get_max_memory_audit_entries(config: dict[str, Any]) -> int:
    return _cfg_int(config, "audit", "max_memory_entries", 5000)


def trim_memory_audit(runtime: dict[str, Any], config: dict[str, Any]) -> None:
    audit_log = runtime.setdefault("audit_log", [])
    max_entries = get_max_memory_audit_entries(config)
    if max_entries <= 0:
        audit_log.clear()
        return
    overflow = len(audit_log) - max_entries
    if overflow > 0:
        del audit_log[:overflow]


def get_postgres_connection(runtime: dict[str, Any]) -> Any:
    return runtime.get("postgres_connection")


def db_call(runtime: dict[str, Any], operation_name: str, fn: Any, *args: Any) -> bool:
    connection = get_postgres_connection(runtime)
    if connection is None:
        return False
    try:
        fn(connection, *args)
        return True
    except Exception as exc:
        _bump_metric(runtime, "registry_db_write_errors_total")
        LOGGER.warning("PostgreSQL registry operation failed (%s): %s", operation_name, exc)
        return False


def record_audit(
    runtime: dict[str, Any],
    event_type: str,
    subject: dict[str, Any] | None = None,
    resource: dict[str, Any] | None = None,
    outcome: str = "info",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config = runtime.get("config", {})
    record = make_audit_record(event_type, subject, resource, outcome, details)
    if audit_memory_enabled(config):
        append_memory_audit(runtime, record)
        trim_memory_audit(runtime, config)
        _bump_metric(runtime, "audit_memory_records_total")
    connection = get_postgres_connection(runtime)
    if connection is not None and audit_postgres_enabled(config):
        try:
            insert_audit_record(connection, record)
            _bump_metric(runtime, "audit_postgres_records_total")
        except Exception as exc:
            _bump_metric(runtime, "audit_persist_errors_total")
            LOGGER.warning("PostgreSQL audit insert failed: %s", exc)
    return record


def persist_proxy_heartbeat(runtime: dict[str, Any], config: dict[str, Any]) -> bool:
    if not registry_persistence_enabled(config):
        return False
    from product_proxy_gateway.postgres_client import upsert_proxy_runtime

    proxy_id = _get_proxy_id(config)
    metadata = {
        "instance_name": config.get("proxy", {}).get("instance_name", proxy_id),
        "environment": config.get("proxy", {}).get("environment", ""),
        "version": "v01.8.7",
    }
    ok = db_call(runtime, "upsert_proxy_runtime", upsert_proxy_runtime, proxy_id, metadata)
    if ok:
        _bump_metric(runtime, "registry_heartbeats_total")
    return ok


def persist_client_online(
    runtime: dict[str, Any],
    config: dict[str, Any],
    session_id: str,
    client_id: str,
    subject: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> bool:
    if not registry_persistence_enabled(config):
        return False
    from product_proxy_gateway.postgres_client import upsert_client_connection

    ok = db_call(
        runtime,
        "upsert_client_connection",
        upsert_client_connection,
        _get_proxy_id(config),
        str(session_id),
        str(client_id),
        dict(subject),
        dict(metadata or {}),
    )
    if ok:
        _bump_metric(runtime, "registry_client_online_total")
    return ok


def persist_client_offline(
    runtime: dict[str, Any],
    config: dict[str, Any],
    session_id: str,
    client_id: str | None = None,
) -> bool:
    if not registry_persistence_enabled(config):
        return False
    from product_proxy_gateway.postgres_client import mark_client_connection_offline

    ok = db_call(
        runtime,
        "mark_client_connection_offline",
        mark_client_connection_offline,
        str(session_id),
        str(client_id) if client_id else None,
    )
    if ok:
        _bump_metric(runtime, "registry_client_offline_total")
    return ok


def persist_worker_presence(
    runtime: dict[str, Any],
    config: dict[str, Any],
    worker_id: str,
    presence: dict[str, Any] | None = None,
    known: bool | None = None,
) -> bool:
    if not registry_persistence_enabled(config):
        return False
    from product_proxy_gateway.postgres_client import upsert_worker_presence_runtime

    ok = db_call(
        runtime,
        "upsert_worker_presence_runtime",
        upsert_worker_presence_runtime,
        str(worker_id),
        dict(presence or {}),
        known,
    )
    if ok:
        _bump_metric(runtime, "registry_worker_presence_total")
    return ok


def mark_stale_workers_if_enabled(runtime: dict[str, Any], config: dict[str, Any]) -> int:
    if not registry_persistence_enabled(config):
        return 0
    if not _cfg_bool(config, "registry", "stale_sweep_enabled", True):
        return 0
    connection = get_postgres_connection(runtime)
    if connection is None:
        return 0
    from product_proxy_gateway.postgres_client import mark_stale_workers

    try:
        count = mark_stale_workers(connection, get_worker_stale_after_seconds(config))
    except Exception as exc:
        _bump_metric(runtime, "registry_db_write_errors_total")
        LOGGER.warning("PostgreSQL stale worker sweep failed: %s", exc)
        return 0
    if count:
        _bump_metric(runtime, "registry_stale_workers_marked_total", count)
    return count


async def run_registry_maintenance_loop(runtime: dict[str, Any], config: dict[str, Any]) -> None:
    interval = get_maintenance_interval_seconds(config)
    heartbeat_interval = get_heartbeat_interval_seconds(config)
    next_heartbeat = 0.0
    while True:
        loop_time = asyncio.get_running_loop().time()
        try:
            expired = prune_expired_pending_requests(runtime, config)
            _bump_metric(runtime, "pending_requests_prune_ticks_total")
            if expired:
                record_audit(
                    runtime,
                    "pending_requests_expired",
                    outcome="info",
                    details={"expired_count": expired},
                )
            if loop_time >= next_heartbeat:
                persist_proxy_heartbeat(runtime, config)
                mark_stale_workers_if_enabled(runtime, config)
                next_heartbeat = loop_time + heartbeat_interval
        except Exception as exc:
            _bump_metric(runtime, "background_task_failures_total")
            LOGGER.warning("Registry maintenance loop failed one tick: %s", exc)
        await asyncio.sleep(interval)
