from __future__ import annotations

import json
from typing import Any

DEFAULT_MAX_PAYLOAD_BYTES = 1048576


def get_first_limit_value(config: dict[str, Any], dotted_paths: list[str], default: int) -> int:
    for dotted_path in dotted_paths:
        current: Any = config
        found = True
        for part in dotted_path.split("."):
            if not isinstance(current, dict) or part not in current:
                found = False
                break
            current = current[part]
        if not found:
            continue
        try:
            return int(current)
        except (TypeError, ValueError):
            return int(default)
    return int(default)


def get_max_mqtt_payload_bytes(config: dict[str, Any]) -> int:
    return get_first_limit_value(
        config,
        [
            "mqtt.limits.max_inbound_payload_bytes",
            "mqtt.message_limits.max_inbound_payload_bytes",
            "mqtt.max_payload_bytes",
            "message_limits.max_inbound_mqtt_payload_bytes",
            "message_limits.max_mqtt_payload_bytes",
            "limits.max_mqtt_payload_bytes",
        ],
        DEFAULT_MAX_PAYLOAD_BYTES,
    )


def get_max_outbound_mqtt_payload_bytes(config: dict[str, Any]) -> int:
    return get_first_limit_value(
        config,
        [
            "mqtt.limits.max_outbound_payload_bytes",
            "mqtt.message_limits.max_outbound_payload_bytes",
            "mqtt.max_outbound_payload_bytes",
            "message_limits.max_outbound_mqtt_payload_bytes",
            "message_limits.max_mqtt_payload_bytes",
            "limits.max_mqtt_payload_bytes",
        ],
        DEFAULT_MAX_PAYLOAD_BYTES,
    )


def get_max_websocket_frame_bytes(config: dict[str, Any]) -> int:
    return get_first_limit_value(
        config,
        ["websocket.max_frame_bytes", "limits.max_websocket_frame_bytes", "message_limits.max_websocket_frame_bytes"],
        DEFAULT_MAX_PAYLOAD_BYTES,
    )


def get_max_websocket_queue_items(config: dict[str, Any]) -> int:
    return get_first_limit_value(
        config,
        ["websocket.outbound_queue_max_messages", "limits.max_websocket_queue_items", "message_limits.max_websocket_queue_items"],
        10000,
    )


def get_max_subscription_interests(config: dict[str, Any]) -> int:
    return get_first_limit_value(
        config,
        ["websocket.max_subscription_interests", "limits.max_subscription_interests", "message_limits.max_subscription_interests"],
        256,
    )


def payload_size(payload: bytes | str) -> int:
    if isinstance(payload, bytes):
        return len(payload)
    return len(str(payload).encode("utf-8"))


def payload_size_allowed(payload: bytes | str, max_bytes: int) -> tuple[bool, str]:
    size = payload_size(payload)
    if size <= int(max_bytes):
        return True, "payload size accepted"
    return False, f"payload size {size} exceeds limit {max_bytes}"


def check_payload_limit(payload: bytes | str, config: dict[str, Any], direction: str = "incoming") -> None:
    if direction in {"outgoing", "outbound", "publish"}:
        max_bytes = get_max_outbound_mqtt_payload_bytes(config)
    else:
        max_bytes = get_max_mqtt_payload_bytes(config)
    allowed, reason = payload_size_allowed(payload, max_bytes)
    if not allowed:
        raise ValueError(reason)


def make_payload_preview(payload: bytes | str, limit: int = 512) -> str:
    if isinstance(payload, bytes):
        return payload[:limit].decode("utf-8", errors="replace")
    return str(payload)[:limit]


def append_with_queue_limit(queue: Any, item: Any, max_items: int) -> tuple[bool, str]:
    if len(queue) >= int(max_items):
        return False, f"queue limit {max_items} reached"
    queue.append(item)
    return True, "queued"


def validate_websocket_frame_size(frame_text: str, config: dict[str, Any]) -> None:
    max_bytes = get_max_websocket_frame_bytes(config)
    size = len(frame_text.encode("utf-8"))
    if size > max_bytes:
        raise ValueError(f"WebSocket frame size {size} exceeds limit {max_bytes}")


def ensure_subscription_interest_limit(interests: list[Any], config: dict[str, Any]) -> None:
    max_items = get_max_subscription_interests(config)
    if len(interests) > max_items:
        raise ValueError(f"Subscription interest count {len(interests)} exceeds limit {max_items}")


def estimate_json_size(value: Any) -> int:
    return len(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8"))
