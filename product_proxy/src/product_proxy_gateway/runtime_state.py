from __future__ import annotations

from collections import deque
from typing import Any

from product_proxy_gateway.registry import create_registry_state, register_proxy
from product_proxy_gateway.routing import create_subscription_state


PROXY_GATEWAY_VERSION = "v01.8.7"


def create_runtime_metrics() -> dict[str, int]:
    return {
        "websocket_connected_total": 0,
        "websocket_disconnected_total": 0,
        "websocket_sessions_active": 0,
        "websocket_duplicate_client_sessions_total": 0,
        "websocket_messages_out_total": 0,
        "websocket_messages_delivered_total": 0,
        "websocket_delivery_errors_total": 0,
        "websocket_slow_client_timeouts_total": 0,
        "websocket_outbound_queue_depth": 0,
        "websocket_outbound_queue_rejected_total": 0,
        "websocket_direct_replies_total": 0,
        "websocket_no_delivery_total": 0,
        "mqtt_connected_total": 0,
        "mqtt_disconnected_total": 0,
        "mqtt_messages_in_total": 0,
        "mqtt_messages_out_total": 0,
        "mqtt_messages_routed_total": 0,
        "mqtt_messages_dropped_no_subscriber_total": 0,
        "mqtt_messages_unrouted_total": 0,
        "mqtt_rejected_total": 0,
        "mqtt_publish_success_total": 0,
        "mqtt_publish_failures_total": 0,
        "mqtt_publish_ack_wait_total": 0,
        "mqtt_publish_ack_timeout_total": 0,
        "acl_denied_total": 0,
        "dlq_entries_total": 0,
        "pending_requests_registered_total": 0,
        "pending_requests_completed_total": 0,
        "pending_requests_expired_total": 0,
        "pending_requests_active": 0,
        "pending_requests_prune_ticks_total": 0,
        "pending_replies_matched_total": 0,
        "unknown_worker_rejected_total": 0,
        "registry_db_write_errors_total": 0,
        "registry_heartbeats_total": 0,
        "registry_client_online_total": 0,
        "registry_client_offline_total": 0,
        "registry_worker_presence_total": 0,
        "registry_stale_workers_marked_total": 0,
        "audit_memory_records_total": 0,
        "audit_postgres_records_total": 0,
        "audit_persist_errors_total": 0,
        "background_task_failures_total": 0,
    }


def create_runtime_state(config: dict[str, Any]) -> dict[str, Any]:
    registry = create_registry_state(config)
    proxy_id = config.get("proxy", {}).get("proxy_id", "proxy_v01_8_7")
    register_proxy(registry, proxy_id, {"version": PROXY_GATEWAY_VERSION})
    return {
        "config": config,
        "registry": registry,
        "subscriptions": create_subscription_state(),
        # Backward-compatible client maps. v01.8.7 routes internally by session_id
        # when a real WebSocket connection has authenticated.
        "client_subjects": {},
        "websocket_clients": {},
        # v01.8.7 session-aware connection registry.
        "session_subjects": {},
        "websocket_sessions": {},
        "client_sessions": {},
        "pending_requests": {},
        "outbound_websocket_queue": deque(),
        "mqtt_client": None,
        "postgres_connection": None,
        "acl_rules": [],
        "audit_log": [],
        "dlq": [],
        "metrics": create_runtime_metrics(),
        "async_tasks": {},
        "runtime_tasks": {},
    }


def set_postgres_connection(runtime: dict[str, Any], connection: Any) -> None:
    runtime["postgres_connection"] = connection


def set_mqtt_client(runtime: dict[str, Any], mqtt_client: Any) -> None:
    runtime["mqtt_client"] = mqtt_client


def set_acl_rules(runtime: dict[str, Any], rules: list[dict[str, Any]]) -> None:
    runtime["acl_rules"] = [dict(rule) for rule in rules]
