from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import asyncio
from types import SimpleNamespace
from typing import Any

from product_proxy_gateway.envelope import make_envelope
from product_proxy_gateway.mqtt_bridge import encode_mqtt_payload, handle_mqtt_message
from product_proxy_gateway.runtime_state import create_runtime_state, set_acl_rules
from product_proxy_gateway.routing import set_client_interest
from product_proxy_gateway.websocket_gateway import dispatch_mqtt_delivery_item


def make_config() -> dict[str, Any]:
    return {
        "proxy": {"proxy_id": "proxy_smoke", "version": "v01.4"},
        "registry": {"unknown_worker_mode": "only_known", "known_worker_ids": ["worker_fn_01"]},
        "mqtt": {"max_payload_bytes": 65536, "dlq": {"enabled": False}},
        "limits": {"max_mqtt_payload_bytes": 65536, "max_websocket_queue_items": 100},
    }


def make_fake_websocket(sent: list[str]) -> Any:
    async def send(text: str) -> None:
        sent.append(text)

    return SimpleNamespace(send=send)


async def run_smoke() -> dict[str, Any]:
    config = make_config()
    runtime = create_runtime_state(config)
    sent: list[str] = []
    runtime["websocket_clients"]["client_1"] = make_fake_websocket(sent)
    runtime["client_subjects"]["client_1"] = {
        "subject_kind": "user",
        "subject_ref": "user_engineering",
        "roles": ["engineer"],
    }
    set_client_interest(
        runtime["subscriptions"],
        "client_1",
        {"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"},
    )
    set_acl_rules(
        runtime,
        [
            {
                "rule_id": "allow_read",
                "enabled": True,
                "effect": "allow",
                "subject_kind": "user",
                "subject_ref": "*",
                "roles": ["engineer"],
                "actions": ["subscribe"],
                "topic_filters": ["worker/+/event/+"],
            }
        ],
    )
    envelope = make_envelope("event", "runtime", {"kind": "worker", "ref": "worker_fn_01"}, {"value": 1})
    message = SimpleNamespace(topic="worker/worker_fn_01/event/runtime", payload=encode_mqtt_payload(envelope))
    handle_mqtt_message(None, None, message, runtime=runtime, config=config)
    delivered = 0
    while runtime["outbound_websocket_queue"]:
        item = runtime["outbound_websocket_queue"].pop(0)
        delivered += await dispatch_mqtt_delivery_item(item, runtime)
    return {"status": "ok", "delivered": delivered, "sent_frames": len(sent), "dlq": len(runtime["dlq"])}


def main() -> None:
    result = asyncio.run(run_smoke())
    print(result)


if __name__ == "__main__":
    main()
