from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import asyncio
import json
from types import SimpleNamespace
from typing import Any

from product_proxy_gateway.config_loader import load_config
from product_proxy_gateway.envelope import apply_delivery_policy, make_envelope, validate_envelope
from product_proxy_gateway.mqtt_bridge import encode_mqtt_payload, handle_mqtt_message
from product_proxy_gateway.mqtt_tls import is_mqtt_tls_enabled, validate_mqtt_tls_config
from product_proxy_gateway.routing import route_mqtt_topic_to_clients, set_client_interest
from product_proxy_gateway.runtime_state import create_runtime_state, set_acl_rules
from product_proxy_gateway.websocket_gateway import flush_outbound_websocket_queue_once


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Offline runtime integration smoke test for Proxy Gateway")
    parser.add_argument("--config", default="config/proxy_config.yaml")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    return parser.parse_args(argv)


def smoke_check_config(config: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    if is_mqtt_tls_enabled(config):
        validate_mqtt_tls_config(config)
        findings.append("MQTTS configuration validated")
    else:
        findings.append("MQTTS disabled")
    if config.get("registry", {}).get("unknown_worker_mode") == "only_known":
        findings.append("unknown_worker_mode is only_known")
    else:
        findings.append("unknown_worker_mode is not only_known")
    return findings


def smoke_check_envelope(config: dict[str, Any]) -> dict[str, Any]:
    envelope = make_envelope(
        "command",
        "runtime",
        {"kind": "client", "ref": "smoke_client"},
        {"command": "noop"},
        target={"kind": "worker", "ref": "worker_fn_01"},
        request_id="smoke-request-001",
    )
    prepared = apply_delivery_policy(envelope, config)
    valid, errors = validate_envelope(prepared)
    return {"valid": valid, "errors": errors, "delivery": prepared.get("delivery", {})}


def make_acl_rules() -> list[dict[str, Any]]:
    return [
        {
            "rule_id": "allow_engineer_runtime_events",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["subscribe"],
            "topic_filters": ["worker/+/event/+"],
        }
    ]


def smoke_check_routing() -> dict[str, Any]:
    subscriptions: dict[str, list[dict[str, Any]]] = {}
    set_client_interest(
        subscriptions,
        "client_1",
        {"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"},
    )
    subjects = {"client_1": {"subject_kind": "user", "subject_ref": "user_1", "roles": ["engineer"]}}
    deliveries = route_mqtt_topic_to_clients(
        "worker/worker_fn_01/event/runtime",
        subscriptions,
        subjects,
        make_acl_rules(),
        {},
    )
    return {"deliveries": deliveries}


def make_fake_websocket(sent_frames: list[str]) -> Any:
    async def send(text: str) -> None:
        sent_frames.append(text)

    return SimpleNamespace(send=send)


async def run_offline_delivery_check(config: dict[str, Any]) -> dict[str, Any]:
    runtime = create_runtime_state(config)
    sent_frames: list[str] = []
    runtime["websocket_clients"]["client_1"] = make_fake_websocket(sent_frames)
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
    set_acl_rules(runtime, make_acl_rules())
    envelope = make_envelope(
        "event",
        "runtime",
        {"kind": "worker", "ref": "worker_fn_01"},
        {"value": 1},
    )
    message = SimpleNamespace(topic="worker/worker_fn_01/event/runtime", payload=encode_mqtt_payload(envelope))
    handle_mqtt_message(None, None, message, runtime=runtime, config=config)
    delivered = await flush_outbound_websocket_queue_once(runtime, config)
    return {
        "delivered": delivered,
        "sent_frames": len(sent_frames),
        "dlq_entries": len(runtime.get("dlq", [])),
        "metrics": dict(runtime.get("metrics", {})),
    }


def build_smoke_report(config_path: str) -> dict[str, Any]:
    config = load_config(Path(config_path))
    return {
        "config_path": config_path,
        "findings": smoke_check_config(config),
        "envelope": smoke_check_envelope(config),
        "routing": smoke_check_routing(),
        "offline_delivery": asyncio.run(run_offline_delivery_check(config)),
    }


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    report = build_smoke_report(args.config)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    print("Proxy Gateway offline smoke test")
    for finding in report["findings"]:
        print("-", finding)
    print("Envelope valid:", report["envelope"]["valid"])
    print("Routing deliveries:", len(report["routing"]["deliveries"]))
    print("Offline delivery sent frames:", report["offline_delivery"]["sent_frames"])


if __name__ == "__main__":
    main()
