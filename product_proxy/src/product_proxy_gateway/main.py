from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path
from typing import Any

from product_proxy_gateway.config_loader import load_config
from product_proxy_gateway.logging_setup import configure_logging
from product_proxy_gateway.mqtt_bridge import connect_mqtt_client, create_mqtt_client
from product_proxy_gateway.mqtt_tls import validate_mqtt_tls_config
from product_proxy_gateway.runtime_state import (
    create_runtime_state,
    set_acl_rules,
    set_mqtt_client,
    set_postgres_connection,
)
from product_proxy_gateway.registry_management import persist_proxy_heartbeat, record_audit, run_registry_maintenance_loop
from product_proxy_gateway.websocket_gateway import run_outbound_delivery_loop, run_websocket_server

LOGGER = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MQTTS/WebSocket Proxy Gateway v01.8.7")
    parser.add_argument("--config", default="config/proxy_config.yaml", help="Path to proxy_config.yaml")
    parser.add_argument("--no-mqtt", action="store_true", help="Start without MQTT")
    parser.add_argument("--no-postgres", action="store_true", help="Start without PostgreSQL")
    parser.add_argument("--check-config", action="store_true", help="Validate config and exit")
    return parser.parse_args(argv)


def _validate_positive_int(errors: list[str], value: Any, name: str) -> None:
    try:
        if int(value) <= 0:
            errors.append(f"{name} must be positive")
    except (TypeError, ValueError):
        errors.append(f"{name} must be an integer")


def _validate_positive_float(errors: list[str], value: Any, name: str, allow_zero: bool = False) -> None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        errors.append(f"{name} must be a number")
        return
    if allow_zero:
        if parsed < 0:
            errors.append(f"{name} must be zero or positive")
        return
    if parsed <= 0:
        errors.append(f"{name} must be positive")


def validate_proxy_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not config.get("proxy", {}).get("proxy_id"):
        errors.append("proxy.proxy_id is required")
    mode = config.get("registry", {}).get("unknown_worker_mode", "only_known")
    if mode not in {"only_known", "allow_unknown", "learn_unknown"}:
        errors.append("registry.unknown_worker_mode is invalid")
    websocket_config = config.get("websocket", {})
    _validate_positive_int(errors, websocket_config.get("outbound_queue_max_messages", 10000), "websocket.outbound_queue_max_messages")
    _validate_positive_float(errors, websocket_config.get("client_send_timeout_seconds", 2.0), "websocket.client_send_timeout_seconds", allow_zero=True)
    registry_config = config.get("registry", {})
    _validate_positive_float(errors, registry_config.get("maintenance_interval_seconds", 1.0), "registry.maintenance_interval_seconds")
    _validate_positive_float(errors, registry_config.get("heartbeat_interval_seconds", 30.0), "registry.heartbeat_interval_seconds")
    _validate_positive_int(errors, registry_config.get("worker_stale_after_seconds", 180), "registry.worker_stale_after_seconds")
    publish_config = config.get("mqtt", {}).get("publish", {})
    if isinstance(publish_config, dict):
        _validate_positive_float(errors, publish_config.get("ack_timeout_seconds", 2.0), "mqtt.publish.ack_timeout_seconds")
        try:
            qos_min = int(publish_config.get("wait_for_ack_qos_min", 1))
            if qos_min < 0 or qos_min > 2:
                errors.append("mqtt.publish.wait_for_ack_qos_min must be between 0 and 2")
        except (TypeError, ValueError):
            errors.append("mqtt.publish.wait_for_ack_qos_min must be an integer")
    try:
        validate_mqtt_tls_config(config)
    except ValueError as exc:
        errors.append(str(exc))
    return errors


def check_proxy_config(config_path: str) -> dict[str, Any]:
    config = load_config(Path(config_path))
    configure_logging(config)
    tls_errors: list[str] = []
    try:
        tls_config = validate_mqtt_tls_config(config)
    except ValueError as exc:
        tls_config = {"enabled": False}
        tls_errors.append(str(exc))
    report = {
        "status": "error" if tls_errors else "ok",
        "config_path": str(config_path),
        "proxy_id": config.get("proxy", {}).get("proxy_id", ""),
        "mqtt_host": config.get("mqtt", {}).get("host", ""),
        "mqtt_port": config.get("mqtt", {}).get("port", ""),
        "mqtt_tls_enabled": bool(tls_config.get("enabled", False)) or str(config.get("mqtt", {}).get("transport_security", "")).lower() in {"mqtts", "tls", "ssl"},
        "postgres_enabled": bool(config.get("postgres", {}).get("enabled", False)),
        "ldap_enabled": bool(config.get("identity", {}).get("providers", {}).get("ldap", {}).get("enabled", False)),
        "errors": tls_errors,
    }
    return report


def attach_postgres_if_enabled(config: dict[str, Any], runtime: dict[str, Any], no_postgres: bool) -> None:
    pg_config = config.get("postgres", {})
    if no_postgres or not pg_config.get("enabled", False):
        LOGGER.warning("Proxy starts without PostgreSQL connection")
        return

    from product_proxy_gateway.postgres_client import (
        connect_postgres,
        fetch_acl_rules,
        fetch_known_worker_ids,
    )

    connection = connect_postgres(config)
    set_postgres_connection(runtime, connection)
    set_acl_rules(runtime, fetch_acl_rules(connection))
    known_worker_ids = fetch_known_worker_ids(connection)
    for worker_id in known_worker_ids:
        runtime["registry"]["workers"][worker_id] = {"worker_id": worker_id, "known": True}
    persist_proxy_heartbeat(runtime, config)
    record_audit(runtime, "proxy_postgres_connected", outcome="success", details={"known_workers": sorted(known_worker_ids)})
    LOGGER.info("PostgreSQL connected and control-plane data loaded")


def attach_mqtt_if_enabled(config: dict[str, Any], runtime: dict[str, Any], no_mqtt: bool) -> None:
    if no_mqtt:
        LOGGER.warning("Proxy starts without MQTT connection")
        return
    mqtt_client = create_mqtt_client(config, runtime)
    set_mqtt_client(runtime, mqtt_client)
    connect_mqtt_client(mqtt_client, config)
    LOGGER.info("MQTT client connected")


def create_proxy_runtime_tasks(config: dict[str, Any], runtime: dict[str, Any]) -> list[asyncio.Task[Any]]:
    websocket_task = asyncio.create_task(run_websocket_server(config, runtime), name="proxy_websocket_server")
    delivery_task = asyncio.create_task(run_outbound_delivery_loop(runtime, config), name="proxy_outbound_delivery_loop")
    registry_task = asyncio.create_task(run_registry_maintenance_loop(runtime, config), name="proxy_registry_maintenance_loop")
    runtime_tasks = runtime.setdefault("runtime_tasks", {})
    runtime_tasks["websocket_server"] = websocket_task
    runtime_tasks["outbound_delivery_loop"] = delivery_task
    runtime_tasks["registry_maintenance_loop"] = registry_task
    return [websocket_task, delivery_task, registry_task]


async def cancel_pending_tasks(tasks: list[asyncio.Task[Any]]) -> None:
    pending = [task for task in tasks if not task.done()]
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def run_proxy_runtime_services(config: dict[str, Any], runtime: dict[str, Any]) -> None:
    tasks = create_proxy_runtime_tasks(config, runtime)
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in done:
        exception = task.exception()
        if exception is not None:
            await cancel_pending_tasks(list(pending))
            raise exception
    await cancel_pending_tasks(list(pending))


async def run_proxy(
    config_path: str,
    no_mqtt: bool = False,
    no_postgres: bool = False,
    check_config: bool = False,
) -> None:
    config = load_config(Path(config_path))
    configure_logging(config)
    errors = validate_proxy_config(config)
    if errors:
        raise ValueError("Invalid proxy configuration: " + "; ".join(errors))
    if check_config:
        LOGGER.info("Proxy configuration is valid")
        return
    runtime = create_runtime_state(config)
    attach_postgres_if_enabled(config, runtime, no_postgres)
    attach_mqtt_if_enabled(config, runtime, no_mqtt)
    await run_proxy_runtime_services(config, runtime)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    asyncio.run(run_proxy(args.config, args.no_mqtt, args.no_postgres, args.check_config))


if __name__ == "__main__":
    main()
