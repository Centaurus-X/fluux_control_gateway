from __future__ import annotations

import base64
from typing import Any

from product_proxy_gateway.identity import utc_now_iso


def encode_payload_preview(payload: bytes, max_preview_bytes: int = 512) -> str:
    preview = payload[:max_preview_bytes]
    return base64.b64encode(preview).decode("ascii")


def create_dlq_entry(
    topic: str,
    payload: bytes,
    reason: str,
    direction: str,
    max_preview_bytes: int = 512,
) -> dict[str, Any]:
    return {
        "created_at": utc_now_iso(),
        "topic": topic,
        "direction": direction,
        "reason": reason,
        "payload_size_bytes": len(payload),
        "payload_preview_b64": encode_payload_preview(payload, max_preview_bytes),
    }


def get_dlq_limit(runtime: dict[str, Any]) -> int:
    config = runtime.get("config", {})
    return int(config.get("mqtt", {}).get("dlq", {}).get("max_entries_memory", 1000))


def record_dlq_entry(
    runtime: dict[str, Any],
    topic: str,
    payload: bytes,
    reason: str,
    direction: str,
) -> dict[str, Any]:
    entry = create_dlq_entry(topic, payload, reason, direction)
    dlq_entries = runtime.setdefault("dlq", [])
    dlq_entries.append(entry)
    limit = get_dlq_limit(runtime)
    if limit > 0 and len(dlq_entries) > limit:
        del dlq_entries[0 : len(dlq_entries) - limit]
    runtime.setdefault("metrics", {}).setdefault("dlq_entries_total", 0)
    runtime["metrics"]["dlq_entries_total"] += 1
    return entry
