from __future__ import annotations

import time
from typing import Any

from product_proxy_gateway.acl import evaluate_acl


def get_pending_request_ttl_seconds(config: dict[str, Any]) -> float:
    routing_config = config.get("routing", {})
    return float(routing_config.get("pending_request_ttl_seconds", 120.0))


def auto_deliver_replies_enabled(config: dict[str, Any]) -> bool:
    routing_config = config.get("routing", {})
    return bool(routing_config.get("auto_deliver_replies", True))


def auto_close_pending_reply_enabled(config: dict[str, Any]) -> bool:
    routing_config = config.get("routing", {})
    return bool(routing_config.get("auto_close_pending_replies", True))


def update_pending_request_metrics(runtime: dict[str, Any]) -> None:
    runtime.setdefault("metrics", {})["pending_requests_active"] = len(
        runtime.setdefault("pending_requests", {})
    )


def prune_expired_pending_requests(runtime: dict[str, Any], config: dict[str, Any]) -> int:
    pending_requests = runtime.setdefault("pending_requests", {})
    now_monotonic = time.monotonic()
    expired_keys: list[str] = []
    for request_id, record in list(pending_requests.items()):
        try:
            expires_at_monotonic = float(record.get("expires_at_monotonic", 0.0))
        except (TypeError, ValueError):
            expires_at_monotonic = 0.0
        if expires_at_monotonic <= now_monotonic:
            expired_keys.append(str(request_id))
    for request_id in expired_keys:
        pending_requests.pop(request_id, None)
    if expired_keys:
        runtime.setdefault("metrics", {}).setdefault("pending_requests_expired_total", 0)
        runtime["metrics"]["pending_requests_expired_total"] += len(expired_keys)
    update_pending_request_metrics(runtime)
    return len(expired_keys)


def register_pending_request(
    runtime: dict[str, Any],
    config: dict[str, Any],
    request_id: str,
    client_id: str,
    worker_id: str,
    domain: str,
    request_kind: str,
    topic: str,
    envelope_id: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    prune_expired_pending_requests(runtime, config)
    ttl_seconds = get_pending_request_ttl_seconds(config)
    now_monotonic = time.monotonic()
    record = {
        "request_id": str(request_id),
        "client_id": str(client_id),
        "session_id": str(session_id) if session_id else None,
        "worker_id": str(worker_id),
        "domain": str(domain),
        "request_kind": str(request_kind),
        "topic": str(topic),
        "envelope_id": envelope_id,
        "created_at_monotonic": now_monotonic,
        "expires_at_monotonic": now_monotonic + ttl_seconds,
    }
    runtime.setdefault("pending_requests", {})[str(request_id)] = record
    runtime.setdefault("metrics", {}).setdefault("pending_requests_registered_total", 0)
    runtime["metrics"]["pending_requests_registered_total"] += 1
    update_pending_request_metrics(runtime)
    return record


def parse_worker_reply_topic(topic: str) -> dict[str, str] | None:
    parts = str(topic).split("/")
    if len(parts) != 4:
        return None
    if parts[0] != "worker" or parts[2] != "reply":
        return None
    return {"worker_id": parts[1], "client_id": parts[3]}


def extract_reply_request_ids(envelope: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ["request_id", "correlation_id"]:
        value = envelope.get(key)
        if value is None:
            continue
        text = str(value)
        if text and text not in values:
            values.append(text)
    return values


def pending_request_matches_reply(
    record: dict[str, Any],
    topic_info: dict[str, str] | None,
    envelope: dict[str, Any],
) -> bool:
    if topic_info is not None:
        if str(record.get("worker_id", "")) != topic_info.get("worker_id"):
            return False
        if str(record.get("client_id", "")) != topic_info.get("client_id"):
            return False

    target = envelope.get("target", {})
    if isinstance(target, dict):
        target_kind = target.get("kind")
        target_ref = target.get("ref")
        if target_kind == "client" and target_ref and str(record.get("client_id", "")) != str(target_ref):
            return False

    reply_request_ids = extract_reply_request_ids(envelope)
    if str(record.get("request_id", "")) in reply_request_ids:
        return True
    return False


def _subject_for_pending_delivery(runtime: dict[str, Any], record: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    session_id = record.get("session_id")
    if session_id:
        subject = runtime.get("session_subjects", {}).get(str(session_id))
        if subject:
            return str(session_id), subject
        subject = runtime.get("client_subjects", {}).get(str(session_id))
        if subject:
            return str(session_id), subject
    client_id = str(record.get("client_id", ""))
    return client_id, runtime.get("client_subjects", {}).get(client_id)


def make_pending_delivery(
    runtime: dict[str, Any],
    acl_rules: list[dict[str, Any]],
    topic: str,
    record: dict[str, Any],
) -> dict[str, Any]:
    delivery_ref, subject = _subject_for_pending_delivery(runtime, record)
    logical_client_id = str(record.get("client_id", ""))
    session_id = record.get("session_id")
    if not subject:
        return {
            "client_id": delivery_ref,
            "logical_client_id": logical_client_id,
            "session_id": session_id,
            "deliver": False,
            "reason": "pending reply client is not connected or not authenticated",
            "topic": topic,
            "source": "pending_request",
            "route": "pending_request",
        }
    allowed, reason = evaluate_acl(acl_rules, subject, "subscribe", topic)
    return {
        "client_id": delivery_ref,
        "logical_client_id": logical_client_id,
        "session_id": session_id,
        "deliver": bool(allowed),
        "reason": reason,
        "topic": topic,
        "source": "pending_request",
        "route": "pending_request",
    }


def route_pending_reply_to_clients(
    runtime: dict[str, Any],
    topic: str,
    envelope: dict[str, Any],
    acl_rules: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    if not auto_deliver_replies_enabled(config):
        return []
    if envelope.get("kind") != "reply" and parse_worker_reply_topic(topic) is None:
        return []

    prune_expired_pending_requests(runtime, config)
    pending_requests = runtime.setdefault("pending_requests", {})
    topic_info = parse_worker_reply_topic(topic)
    deliveries: list[dict[str, Any]] = []
    matched_request_ids: list[str] = []

    for request_id, record in list(pending_requests.items()):
        if not pending_request_matches_reply(record, topic_info, envelope):
            continue
        deliveries.append(make_pending_delivery(runtime, acl_rules, topic, record))
        matched_request_ids.append(str(request_id))

    if matched_request_ids:
        runtime.setdefault("metrics", {}).setdefault("pending_replies_matched_total", 0)
        runtime["metrics"]["pending_replies_matched_total"] += len(matched_request_ids)

    if auto_close_pending_reply_enabled(config):
        for request_id in matched_request_ids:
            pending_requests.pop(request_id, None)
        update_pending_request_metrics(runtime)

    return deliveries


def merge_delivery_lists(
    base_deliveries: list[dict[str, Any]],
    extra_deliveries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for delivery in list(base_deliveries) + list(extra_deliveries):
        client_id = str(delivery.get("client_id", ""))
        if not client_id:
            continue
        existing = merged.get(client_id)
        if existing is None:
            merged[client_id] = dict(delivery)
            order.append(client_id)
            continue
        if bool(delivery.get("deliver", False)) and not bool(existing.get("deliver", False)):
            merged[client_id] = dict(delivery)
            continue
        if bool(delivery.get("deliver", False)) and bool(existing.get("deliver", False)):
            source = str(existing.get("source", "subscription"))
            new_source = str(delivery.get("source", "subscription"))
            existing["source"] = ",".join(sorted(set(source.split(",") + new_source.split(","))))
            merged[client_id] = existing
    return [merged[client_id] for client_id in order]
