from __future__ import annotations

import json
import logging
from functools import partial
from typing import Any

from product_proxy_gateway.dlq import record_dlq_entry
from product_proxy_gateway.envelope import apply_delivery_policy, validate_envelope
from product_proxy_gateway.limits import (
    append_with_queue_limit,
    check_payload_limit as check_configured_payload_limit,
    get_max_websocket_queue_items,
)
from product_proxy_gateway.mqtt_tls import configure_mqtt_client_tls, get_default_mqtt_port
from product_proxy_gateway.pending_requests import merge_delivery_lists, route_pending_reply_to_clients
from product_proxy_gateway.registry import is_worker_allowed, upsert_worker
from product_proxy_gateway.registry_management import persist_worker_presence, record_audit
from product_proxy_gateway.routing import route_mqtt_topic_to_clients

LOGGER = logging.getLogger(__name__)


def decode_mqtt_payload(payload: bytes) -> dict[str, Any]:
    try:
        decoded = payload.decode("utf-8")
        loaded = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("MQTT payload must be UTF-8 JSON") from exc
    if not isinstance(loaded, dict):
        raise ValueError("MQTT payload root must be an object")
    return loaded


def encode_mqtt_payload(envelope: dict[str, Any]) -> bytes:
    return json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")


def get_mqtt_payload_limit(config: dict[str, Any]) -> int:
    return int(config.get("mqtt", {}).get("max_payload_bytes", 1048576))


def check_payload_limit(payload: bytes, config: dict[str, Any], direction: str) -> None:
    check_configured_payload_limit(payload, config, direction)


def resolve_mqtt_protocol(mqtt_module: Any, config: dict[str, Any]) -> Any:
    requested = str(config.get("mqtt", {}).get("protocol_version", "mqttv5")).lower()
    if requested in {"5", "v5", "mqtt5", "mqttv5"}:
        return getattr(mqtt_module, "MQTTv5", None)
    if requested in {"311", "3.1.1", "mqttv311"}:
        return getattr(mqtt_module, "MQTTv311", None)
    if requested in {"31", "3.1", "mqttv31"}:
        return getattr(mqtt_module, "MQTTv31", None)
    return getattr(mqtt_module, "MQTTv5", None)


def normalize_subscribe_filters(config: dict[str, Any]) -> list[dict[str, Any]]:
    mqtt_config = config.get("mqtt", {})
    filters = mqtt_config.get(
        "subscribe_topic_filters",
        ["worker/+/event/+", "worker/+/reply/+", "worker/+/presence"],
    )
    result: list[dict[str, Any]] = []
    default_qos = int(mqtt_config.get("subscribe_qos", 1))
    for item in filters:
        if isinstance(item, str):
            result.append({"topic_filter": item, "qos": default_qos})
            continue
        if isinstance(item, dict):
            topic_filter = item.get("topic_filter") or item.get("topic")
            if topic_filter:
                result.append({"topic_filter": str(topic_filter), "qos": int(item.get("qos", default_qos))})
    return result


def normalize_subscribe_topic_filters(config: dict[str, Any]) -> list[tuple[str, int]]:
    return [(item["topic_filter"], int(item.get("qos", 1))) for item in normalize_subscribe_filters(config)]


def subscribe_configured_topics(client: Any, config: dict[str, Any]) -> None:
    for item in normalize_subscribe_filters(config):
        client.subscribe(item["topic_filter"], qos=item["qos"])


def handle_mqtt_connect(
    client: Any,
    userdata: Any,
    flags: Any,
    reason_code: Any,
    properties: Any = None,
    runtime: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
) -> None:
    del userdata, flags, properties
    active_runtime = runtime or {}
    active_config = config or {}
    subscribe_configured_topics(client, active_config)
    LOGGER.info("MQTT connected with reason_code=%s", reason_code)
    active_runtime.setdefault("metrics", {}).setdefault("mqtt_connected_total", 0)
    active_runtime["metrics"]["mqtt_connected_total"] += 1
    record_audit(active_runtime, "mqtt_connected", outcome="info", details={"reason_code": str(reason_code)})


def handle_mqtt_disconnect(
    client: Any,
    userdata: Any,
    flags: Any = None,
    reason_code: Any = None,
    properties: Any = None,
    runtime: dict[str, Any] | None = None,
) -> None:
    del client, userdata, flags, properties
    active_runtime = runtime or {}
    active_runtime.setdefault("metrics", {}).setdefault("mqtt_disconnected_total", 0)
    active_runtime["metrics"]["mqtt_disconnected_total"] += 1
    LOGGER.warning("MQTT disconnected with reason_code=%s", reason_code)
    record_audit(active_runtime, "mqtt_disconnected", outcome="warning", details={"reason_code": str(reason_code)})


def reject_mqtt_message(
    runtime: dict[str, Any],
    topic: str,
    payload: bytes,
    reason: str,
    direction: str = "mqtt_inbound",
) -> None:
    runtime.setdefault("metrics", {}).setdefault("mqtt_rejected_total", 0)
    runtime["metrics"]["mqtt_rejected_total"] += 1
    record_dlq_entry(runtime, topic, payload, reason, direction)
    record_audit(
        runtime,
        "mqtt_message_rejected",
        resource={"topic": topic, "direction": direction},
        outcome="error",
        details={"reason": reason},
    )
    LOGGER.error("Rejected MQTT message on %s: %s", topic, reason)


def update_worker_presence_from_topic(
    runtime: dict[str, Any],
    config: dict[str, Any],
    topic: str,
    payload: bytes,
    envelope: dict[str, Any],
) -> bool:
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != "worker":
        return True
    worker_id = parts[1]
    mode = config.get("registry", {}).get("unknown_worker_mode", "only_known")
    if not is_worker_allowed(runtime["registry"], worker_id, mode):
        reject_mqtt_message(runtime, topic, payload, f"unknown worker_id rejected: {worker_id}")
        return False
    if parts[2] == "presence":
        presence = envelope.get("payload", {})
        upsert_worker(runtime["registry"], worker_id, presence)
        persist_worker_presence(runtime, config, worker_id, presence, known=True)
    return True


def enqueue_websocket_delivery(
    runtime: dict[str, Any],
    config: dict[str, Any],
    topic: str,
    payload: bytes,
    envelope: dict[str, Any],
    deliveries: list[dict[str, Any]],
) -> None:
    if not deliveries:
        runtime.setdefault("metrics", {}).setdefault("mqtt_messages_dropped_no_subscriber_total", 0)
        runtime["metrics"]["mqtt_messages_dropped_no_subscriber_total"] += 1
        return
    queue = runtime.setdefault("outbound_websocket_queue", [])
    entry = {"topic": topic, "envelope": envelope, "deliveries": deliveries}
    accepted, reason = append_with_queue_limit(queue, entry, get_max_websocket_queue_items(config))
    runtime.setdefault("metrics", {})["websocket_outbound_queue_depth"] = len(queue)
    if not accepted:
        runtime["metrics"].setdefault("websocket_outbound_queue_rejected_total", 0)
        runtime["metrics"]["websocket_outbound_queue_rejected_total"] += 1
        reject_mqtt_message(runtime, topic, payload, reason, "websocket_outbound_queue")
        return
    runtime.setdefault("metrics", {}).setdefault("mqtt_messages_routed_total", 0)
    runtime["metrics"]["mqtt_messages_routed_total"] += 1


def handle_mqtt_message(
    client: Any,
    userdata: Any,
    message: Any,
    runtime: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
) -> None:
    del client, userdata
    active_runtime = runtime or {}
    active_config = config or {}
    active_runtime.setdefault("metrics", {}).setdefault("mqtt_messages_in_total", 0)
    active_runtime["metrics"]["mqtt_messages_in_total"] += 1

    topic = str(message.topic)
    payload = bytes(message.payload)
    try:
        check_payload_limit(payload, active_config, "incoming")
        envelope = decode_mqtt_payload(payload)
        is_valid, errors = validate_envelope(envelope)
        if not is_valid:
            raise ValueError("Invalid envelope: " + "; ".join(errors))
    except ValueError as exc:
        reject_mqtt_message(active_runtime, topic, payload, str(exc))
        return

    if not update_worker_presence_from_topic(active_runtime, active_config, topic, payload, envelope):
        return

    subscription_deliveries = route_mqtt_topic_to_clients(
        topic,
        active_runtime.get("subscriptions", {}),
        active_runtime.get("client_subjects", {}),
        active_runtime.get("acl_rules", []),
        active_config,
    )
    pending_deliveries = route_pending_reply_to_clients(
        active_runtime,
        topic,
        envelope,
        active_runtime.get("acl_rules", []),
        active_config,
    )
    deliveries = merge_delivery_lists(subscription_deliveries, pending_deliveries)
    enqueue_websocket_delivery(active_runtime, active_config, topic, payload, envelope, deliveries)


def create_mqtt_client(config: dict[str, Any], runtime: dict[str, Any]) -> Any:
    try:
        import paho.mqtt.client as mqtt
    except ImportError as exc:
        raise RuntimeError("paho-mqtt is required for MQTT support") from exc

    mqtt_config = config.get("mqtt", {})
    client_id = mqtt_config.get("client_id") or config.get("proxy", {}).get("proxy_id", "proxy_v01_8_7")
    protocol = resolve_mqtt_protocol(mqtt, config)
    kwargs: dict[str, Any] = {"client_id": client_id}
    if protocol is not None:
        kwargs["protocol"] = protocol

    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, **kwargs)
    else:
        client = mqtt.Client(**kwargs)

    username = mqtt_config.get("username")
    password = mqtt_config.get("password")
    if username:
        client.username_pw_set(username, password)

    configure_mqtt_client_tls(client, config)

    client.on_connect = partial(handle_mqtt_connect, runtime=runtime, config=config)
    client.on_disconnect = partial(handle_mqtt_disconnect, runtime=runtime)
    client.on_message = partial(handle_mqtt_message, runtime=runtime, config=config)
    return client


def connect_mqtt_client(client: Any, config: dict[str, Any]) -> None:
    mqtt_config = config.get("mqtt", {})
    host = mqtt_config.get("host", "127.0.0.1")
    port = get_default_mqtt_port(config)
    keepalive = int(mqtt_config.get("keepalive", 60))
    client.connect(host, port, keepalive=keepalive)
    client.loop_start()


def get_publish_config(config: dict[str, Any]) -> dict[str, Any]:
    mqtt_config = config.get("mqtt", {})
    publish_config = mqtt_config.get("publish", {})
    if not isinstance(publish_config, dict):
        publish_config = {}
    return publish_config


def publish_wait_for_ack_enabled(config: dict[str, Any], qos: int) -> bool:
    publish_config = get_publish_config(config)
    enabled = bool(publish_config.get("wait_for_ack", True))
    qos_min = int(publish_config.get("wait_for_ack_qos_min", 1))
    return enabled and int(qos) >= qos_min


def publish_ack_timeout_seconds(config: dict[str, Any]) -> float:
    publish_config = get_publish_config(config)
    try:
        return float(publish_config.get("ack_timeout_seconds", 2.0))
    except (TypeError, ValueError):
        return 2.0


def publish_result_rc(publish_info: Any) -> int | None:
    if publish_info is None:
        return None
    rc = getattr(publish_info, "rc", None)
    if rc is None:
        return None
    try:
        return int(rc)
    except (TypeError, ValueError):
        return None


def publish_result_mid(publish_info: Any) -> int | None:
    if publish_info is None:
        return None
    mid = getattr(publish_info, "mid", None)
    if mid is None:
        return None
    try:
        return int(mid)
    except (TypeError, ValueError):
        return None


def wait_for_publish_ack(publish_info: Any, timeout_seconds: float) -> bool | None:
    wait_fn = getattr(publish_info, "wait_for_publish", None)
    if not callable(wait_fn):
        return None
    wait_result = wait_fn(timeout=timeout_seconds)
    is_published_fn = getattr(publish_info, "is_published", None)
    if callable(is_published_fn):
        return bool(is_published_fn())
    if isinstance(wait_result, bool):
        return wait_result
    return True


def publish_envelope(client: Any, topic: str, envelope: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    prepared = apply_delivery_policy(envelope, config)
    delivery = prepared.get("delivery", {})
    qos = int(delivery.get("mqtt_qos", 0))
    retain = bool(delivery.get("retain", False))
    payload = encode_mqtt_payload(prepared)
    check_payload_limit(payload, config, "outgoing")
    publish_info = client.publish(topic, payload=payload, qos=qos, retain=retain)
    rc = publish_result_rc(publish_info)
    result = {
        "topic": topic,
        "qos": qos,
        "retain": retain,
        "mid": publish_result_mid(publish_info),
        "rc": rc,
        "ack_waited": False,
        "ack_published": None,
    }
    if rc is not None and rc != 0:
        raise RuntimeError(f"MQTT publish failed: topic={topic} rc={rc}")
    if publish_wait_for_ack_enabled(config, qos):
        result["ack_waited"] = True
        ack_published = wait_for_publish_ack(publish_info, publish_ack_timeout_seconds(config))
        result["ack_published"] = ack_published
        if ack_published is False:
            raise RuntimeError(f"MQTT publish ACK timeout: topic={topic}")
    return result
