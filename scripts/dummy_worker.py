from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

from product_proxy_gateway.envelope import apply_delivery_policy, make_envelope
from product_proxy_gateway.mqtt_bridge import decode_mqtt_payload, encode_mqtt_payload
from product_proxy_gateway.topic_policy import (
    build_worker_event_topic,
    build_worker_presence_topic,
    build_worker_reply_topic,
    build_worker_snapshot_topic,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Dummy Worker for Proxy Gateway v01.8.7 Live-Tests")
    parser.add_argument("--worker-id", default="worker_fn_01")
    parser.add_argument("--mqtt-host", default="192.168.0.31")
    parser.add_argument("--mqtt-port", type=int, default=1883)
    parser.add_argument("--mqtts", action="store_true")
    parser.add_argument("--ca-file", default="")
    parser.add_argument("--username", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--client-id", default="")
    parser.add_argument("--run-seconds", type=float, default=0.0)
    parser.add_argument("--event-interval", type=float, default=5.0)
    parser.add_argument("--runtime-version", default="dummy-v01.8.7")
    parser.add_argument("--no-periodic-events", action="store_true")
    return parser.parse_args(argv)


def now_seconds() -> float:
    return time.monotonic()


def make_worker_runtime(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "args": args,
        "connected": False,
        "stop": False,
        "last_event_at": 0.0,
        "messages_in": 0,
        "messages_out": 0,
    }


def request_stop(signum: int, frame: Any, runtime: dict[str, Any]) -> None:
    del signum, frame
    runtime["stop"] = True


def publish_envelope(client: Any, topic: str, envelope: dict[str, Any], qos: int = 1, retain: bool = False) -> None:
    payload = encode_mqtt_payload(envelope)
    client.publish(topic, payload=payload, qos=qos, retain=retain)


def publish_presence(client: Any, runtime: dict[str, Any]) -> None:
    args = runtime["args"]
    envelope = make_envelope(
        "presence",
        "worker",
        {"kind": "worker", "ref": args.worker_id},
        {
            "status": "online",
            "runtime_version": args.runtime_version,
            "capabilities": ["runtime", "events", "commands", "snapshots"],
        },
    )
    prepared = apply_delivery_policy(envelope, {"delivery_policy": {"presence": {"mqtt_qos": 1, "retain": True}}})
    publish_envelope(client, build_worker_presence_topic(args.worker_id), prepared, qos=1, retain=True)
    runtime["messages_out"] += 1


def publish_runtime_event(client: Any, runtime: dict[str, Any], event_type: str = "dummy_runtime_tick") -> None:
    args = runtime["args"]
    envelope = make_envelope(
        "event",
        "runtime",
        {"kind": "worker", "ref": args.worker_id},
        {
            "event_type": event_type,
            "worker_id": args.worker_id,
            "value": int(time.time()),
        },
    )
    prepared = apply_delivery_policy(envelope, {"delivery_policy": {"event": {"mqtt_qos": 1, "retain": False}}})
    publish_envelope(client, build_worker_event_topic(args.worker_id, "runtime"), prepared, qos=1, retain=False)
    runtime["messages_out"] += 1


def extract_client_ref(envelope: dict[str, Any]) -> str:
    source = envelope.get("source", {})
    if isinstance(source, dict) and source.get("ref"):
        return str(source.get("ref"))
    payload = envelope.get("payload", {})
    if isinstance(payload, dict) and payload.get("reply_to_client_id"):
        return str(payload.get("reply_to_client_id"))
    return "unknown_client"


def publish_reply(client: Any, runtime: dict[str, Any], command_envelope: dict[str, Any]) -> None:
    args = runtime["args"]
    client_ref = extract_client_ref(command_envelope)
    command_payload = command_envelope.get("payload", {})
    reply_payload = {
        "status": "accepted",
        "worker_id": args.worker_id,
        "received_payload": command_payload if isinstance(command_payload, dict) else {},
    }
    envelope = make_envelope(
        "reply",
        str(command_envelope.get("domain", "runtime")),
        {"kind": "worker", "ref": args.worker_id},
        reply_payload,
        target={"kind": "client", "ref": client_ref},
        request_id=str(command_envelope.get("request_id", "")),
        correlation_id=str(command_envelope.get("correlation_id") or command_envelope.get("request_id", "")),
        causation_id=str(command_envelope.get("envelope_id", "")),
    )
    prepared = apply_delivery_policy(envelope, {"delivery_policy": {"reply": {"mqtt_qos": 1, "retain": False}}})
    publish_envelope(client, build_worker_reply_topic(args.worker_id, client_ref), prepared, qos=1, retain=False)
    runtime["messages_out"] += 1


def publish_snapshot_if_requested(client: Any, runtime: dict[str, Any], command_envelope: dict[str, Any]) -> None:
    args = runtime["args"]
    if str(command_envelope.get("domain", "")) != "snapshot":
        return
    payload = command_envelope.get("payload", {})
    snapshot_domain = "runtime"
    if isinstance(payload, dict):
        snapshot_domain = str(payload.get("snapshot_domain", "runtime"))
    envelope = make_envelope(
        "snapshot",
        snapshot_domain,
        {"kind": "worker", "ref": args.worker_id},
        {
            "worker_id": args.worker_id,
            "snapshot_domain": snapshot_domain,
            "state": "dummy_snapshot",
            "values": {"process_state": "running", "control_method": "auto"},
        },
    )
    prepared = apply_delivery_policy(envelope, {"delivery_policy": {"snapshot": {"mqtt_qos": 1, "retain": False}}})
    publish_envelope(client, build_worker_snapshot_topic(args.worker_id, snapshot_domain), prepared, qos=1, retain=False)
    runtime["messages_out"] += 1


def handle_connect(client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None, runtime: dict[str, Any] | None = None) -> None:
    del userdata, flags, properties
    active_runtime = runtime or {}
    args = active_runtime["args"]
    active_runtime["connected"] = True
    topic = f"worker/{args.worker_id}/command/+"
    client.subscribe(topic, qos=1)
    publish_presence(client, active_runtime)
    publish_runtime_event(client, active_runtime, "dummy_worker_online")
    print(json.dumps({"status": "connected", "reason_code": str(reason_code), "subscribed": topic}, sort_keys=True))


def handle_disconnect(client: Any, userdata: Any, flags: Any = None, reason_code: Any = None, properties: Any = None, runtime: dict[str, Any] | None = None) -> None:
    del client, userdata, flags, properties
    active_runtime = runtime or {}
    active_runtime["connected"] = False
    print(json.dumps({"status": "disconnected", "reason_code": str(reason_code)}, sort_keys=True))


def handle_message(client: Any, userdata: Any, message: Any, runtime: dict[str, Any] | None = None) -> None:
    del userdata
    active_runtime = runtime or {}
    active_runtime["messages_in"] += 1
    try:
        envelope = decode_mqtt_payload(bytes(message.payload))
        publish_reply(client, active_runtime, envelope)
        publish_snapshot_if_requested(client, active_runtime, envelope)
        print(json.dumps({"status": "command_handled", "topic": str(message.topic)}, sort_keys=True))
    except Exception as exc:
        print(json.dumps({"status": "command_error", "topic": str(message.topic), "error": str(exc)}, sort_keys=True))


def create_client(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    try:
        import paho.mqtt.client as mqtt
    except ImportError as exc:
        raise RuntimeError("paho-mqtt is required for the Dummy Worker") from exc

    client_id = args.client_id or f"dummy-worker-{args.worker_id}"
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, protocol=mqtt.MQTTv5)
    else:
        client = mqtt.Client(client_id=client_id)
    if args.username:
        client.username_pw_set(args.username, args.password)
    if args.mqtts:
        ca_file = args.ca_file or None
        client.tls_set(ca_certs=ca_file)
        client.tls_insecure_set(False)
    client.on_connect = partial(handle_connect, runtime=runtime)
    client.on_disconnect = partial(handle_disconnect, runtime=runtime)
    client.on_message = partial(handle_message, runtime=runtime)
    return client


def run_worker(args: argparse.Namespace) -> int:
    runtime = make_worker_runtime(args)
    signal.signal(signal.SIGINT, partial(request_stop, runtime=runtime))
    signal.signal(signal.SIGTERM, partial(request_stop, runtime=runtime))
    client = create_client(args, runtime)
    client.connect(args.mqtt_host, int(args.mqtt_port), keepalive=60)
    client.loop_start()
    started = now_seconds()
    try:
        while not runtime["stop"]:
            if args.run_seconds > 0 and now_seconds() - started >= args.run_seconds:
                break
            if not args.no_periodic_events and runtime["connected"]:
                due = now_seconds() - float(runtime.get("last_event_at", 0.0)) >= float(args.event_interval)
                if due:
                    publish_runtime_event(client, runtime)
                    runtime["last_event_at"] = now_seconds()
            time.sleep(0.2)
    finally:
        client.loop_stop()
        client.disconnect()
    print(json.dumps({"status": "stopped", "messages_in": runtime["messages_in"], "messages_out": runtime["messages_out"]}, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    return run_worker(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
