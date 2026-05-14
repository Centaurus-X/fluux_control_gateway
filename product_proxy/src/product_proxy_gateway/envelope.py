from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

MQTT_QOS_LEVELS = {0, 1, 2}
APP_PRIORITY_LEVELS = {0, 1, 2, 3}
ENVELOPE_VERSION = "proxy-envelope-v1"

DEFAULT_DELIVERY_POLICY: dict[str, dict[str, Any]] = {
    "command": {"app_priority": 3, "mqtt_qos": 2, "retain": False},
    "event": {"app_priority": 2, "mqtt_qos": 1, "retain": False},
    "reply": {"app_priority": 2, "mqtt_qos": 1, "retain": False},
    "presence": {"app_priority": 1, "mqtt_qos": 1, "retain": True},
    "snapshot": {"app_priority": 2, "mqtt_qos": 1, "retain": False},
    "telemetry": {"app_priority": 1, "mqtt_qos": 0, "retain": False},
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    normalized_prefix = prefix.strip().lower().replace("_", "-")
    return f"{normalized_prefix}-{uuid4().hex}"


def normalize_mqtt_qos(value: Any, fallback: int = 0) -> int:
    try:
        qos = int(value)
    except (TypeError, ValueError):
        qos = fallback
    if qos not in MQTT_QOS_LEVELS:
        raise ValueError(f"MQTT QoS must be one of 0, 1, 2. Got: {value}")
    return qos


def normalize_app_priority(value: Any, fallback: int = 0) -> int:
    try:
        priority = int(value)
    except (TypeError, ValueError):
        priority = fallback
    if priority not in APP_PRIORITY_LEVELS:
        raise ValueError(f"Application priority must be one of 0, 1, 2, 3. Got: {value}")
    return priority


def get_delivery_policy(kind: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    configured = {}
    if config:
        configured = config.get("delivery_policy", {}).get(kind, {})
    defaults = DEFAULT_DELIVERY_POLICY.get(kind, DEFAULT_DELIVERY_POLICY["event"])
    merged = dict(defaults)
    merged.update(configured)
    merged["mqtt_qos"] = normalize_mqtt_qos(merged.get("mqtt_qos"), defaults["mqtt_qos"])
    merged["app_priority"] = normalize_app_priority(
        merged.get("app_priority"), defaults["app_priority"]
    )
    merged["retain"] = bool(merged.get("retain", False))
    return merged


def make_envelope(
    kind: str,
    domain: str,
    source: dict[str, Any],
    payload: dict[str, Any] | None = None,
    target: dict[str, Any] | None = None,
    request_id: str | None = None,
    correlation_id: str | None = None,
    causation_id: str | None = None,
    idempotency_key: str | None = None,
    delivery: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    envelope_id = new_id(kind)
    active_delivery = dict(delivery or {})
    active_payload = dict(payload or {})
    envelope = {
        "envelope_version": ENVELOPE_VERSION,
        "envelope_id": envelope_id,
        "kind": kind,
        "domain": domain,
        "created_at": utc_now_iso(),
        "source": dict(source),
        "target": dict(target or {}),
        "request_id": request_id or envelope_id,
        "correlation_id": correlation_id or request_id or envelope_id,
        "causation_id": causation_id,
        "idempotency_key": idempotency_key,
        "delivery": active_delivery,
        "payload": active_payload,
        "metadata": dict(metadata or {}),
    }
    return envelope


def validate_envelope(envelope: Any) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not isinstance(envelope, dict):
        return False, ["Envelope must be an object"]

    required_fields = [
        "envelope_version",
        "envelope_id",
        "kind",
        "domain",
        "created_at",
        "source",
        "request_id",
        "correlation_id",
        "payload",
    ]
    for field_name in required_fields:
        if field_name not in envelope:
            errors.append(f"Missing field: {field_name}")

    if envelope.get("envelope_version") != ENVELOPE_VERSION:
        errors.append(f"Unsupported envelope_version: {envelope.get('envelope_version')}")

    if not isinstance(envelope.get("source"), dict):
        errors.append("source must be an object")

    if not isinstance(envelope.get("target", {}), dict):
        errors.append("target must be an object")

    if not isinstance(envelope.get("payload"), dict):
        errors.append("payload must be an object")

    delivery = envelope.get("delivery", {})
    if delivery:
        if not isinstance(delivery, dict):
            errors.append("delivery must be an object")
        else:
            if "mqtt_qos" in delivery:
                try:
                    normalize_mqtt_qos(delivery.get("mqtt_qos"))
                except ValueError as exc:
                    errors.append(str(exc))
            if "app_priority" in delivery:
                try:
                    normalize_app_priority(delivery.get("app_priority"))
                except ValueError as exc:
                    errors.append(str(exc))

    return len(errors) == 0, errors


def apply_delivery_policy(envelope: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    result = dict(envelope)
    kind = str(result.get("kind", "event"))
    delivery = get_delivery_policy(kind, config)
    explicit_delivery = result.get("delivery", {})
    if isinstance(explicit_delivery, dict):
        delivery.update(explicit_delivery)
    delivery["mqtt_qos"] = normalize_mqtt_qos(delivery.get("mqtt_qos"))
    delivery["app_priority"] = normalize_app_priority(delivery.get("app_priority"))
    delivery["retain"] = bool(delivery.get("retain", False))
    result["delivery"] = delivery
    return result
