from __future__ import annotations

import argparse
import asyncio
import json
import os
import ssl
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

from product_proxy_gateway.envelope import apply_delivery_policy, make_envelope
from product_proxy_gateway.mqtt_bridge import encode_mqtt_payload


def get_default(name: str, fallback: str) -> str:
    value = os.environ.get(name, "")
    if value:
        return value
    return fallback


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Proxy Presence Loopback Test: WebSocket Login + Subscribe + MQTTS Publish + Delivery"
    )
    parser.add_argument("--ws-url", default=get_default("TEST_PROXY_WS_URL", "ws://127.0.0.1:8765"))
    parser.add_argument("--client-id", default=get_default("TEST_CLIENT_ID", "engineering_client"))
    parser.add_argument("--username", default=get_default("TEST_CLIENT_USERNAME", "admin"))
    parser.add_argument("--password", default=get_default("TEST_CLIENT_PASSWORD", ""))
    parser.add_argument("--worker-id", default=get_default("TEST_CLIENT_WORKER_ID", "worker_fn_01"))
    parser.add_argument("--domain", default=get_default("TEST_CLIENT_DOMAIN", "runtime"))
    parser.add_argument("--mqtt-host", default=get_default("PROXY_MQTT_HOST", "192.168.0.31"))
    parser.add_argument("--mqtt-port", type=int, default=int(get_default("PROXY_MQTTS_PORT", "8883")))
    parser.add_argument("--mqtt-ca-file", default=get_default("PROXY_MQTT_CA_FILE", "/app/certs/brokers/emqx-root-ca.pem"))
    parser.add_argument("--mqtt-client-id", default=get_default("TEST_MQTT_CLIENT_ID", "proxy-presence-loopback-test"))
    parser.add_argument("--mqtt-username", default=get_default("PROXY_MQTT_USERNAME", ""))
    parser.add_argument("--mqtt-password", default=get_default("PROXY_MQTT_PASSWORD", ""))
    parser.add_argument("--timeout", type=float, default=float(get_default("TEST_CLIENT_TIMEOUT", "20")))
    return parser.parse_args(argv)


def make_hello_frame(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "type": "hello",
        "request_id": "presence-loopback-hello-001",
        "client_id": args.client_id,
        "auth": {
            "method": "postgres_password",
            "username": args.username,
            "password": args.password,
        },
    }


def make_subscribe_frame(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "type": "subscribe",
        "request_id": "presence-loopback-subscribe-001",
        "interests": [
            {
                "type": "worker_presence",
                "worker_id": args.worker_id,
            }
        ],
    }


def make_presence_envelope(args: argparse.Namespace) -> dict[str, Any]:
    envelope = make_envelope(
        "presence",
        args.domain,
        {"kind": "worker", "ref": args.worker_id},
        {
            "status": "online",
            "source": "proxy_presence_loopback_test",
            "capabilities": ["presence_loopback", "echo"],
            "observed_at_epoch": time.time(),
        },
    )
    return apply_delivery_policy(envelope, None)


def create_mqtt_client(args: argparse.Namespace) -> Any:
    try:
        import paho.mqtt.client as mqtt
    except ImportError as exc:
        raise RuntimeError("paho-mqtt is required for the loopback test") from exc

    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.mqtt_client_id)
    else:
        client = mqtt.Client(client_id=args.mqtt_client_id)

    if args.mqtt_username:
        client.username_pw_set(args.mqtt_username, args.mqtt_password)

    client.tls_set(ca_certs=args.mqtt_ca_file, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    return client


def publish_presence(args: argparse.Namespace) -> None:
    client = create_mqtt_client(args)
    topic = f"worker/{args.worker_id}/presence"
    payload = encode_mqtt_payload(make_presence_envelope(args))
    client.connect(args.mqtt_host, args.mqtt_port, keepalive=60)
    client.loop_start()
    try:
        publish_info = client.publish(topic, payload=payload, qos=1, retain=False)
        publish_info.wait_for_publish(timeout=args.timeout)
        if hasattr(publish_info, "is_published") and not publish_info.is_published():
            raise RuntimeError("MQTT publish was not acknowledged within the timeout")
        print(json.dumps({"label": "mqtt_publish", "topic": topic, "rc": int(publish_info.rc), "mid": int(publish_info.mid)}))
    finally:
        client.loop_stop()
        client.disconnect()


def print_frame(label: str, frame: Any) -> None:
    print(json.dumps({"label": label, "frame": frame}, indent=2, sort_keys=True))


async def send_json(websocket: Any, frame: dict[str, Any]) -> None:
    await websocket.send(json.dumps(frame, separators=(",", ":"), sort_keys=True))


async def receive_json(websocket: Any, timeout: float) -> dict[str, Any]:
    raw = await asyncio.wait_for(websocket.recv(), timeout=timeout)
    loaded = json.loads(raw)
    if not isinstance(loaded, dict):
        raise RuntimeError("Server frame root must be an object")
    return loaded


async def run_loopback_test(args: argparse.Namespace) -> int:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("websockets is required for the loopback test") from exc

    if not args.password:
        raise RuntimeError("TEST_CLIENT_PASSWORD beziehungsweise --password fehlt")

    async with websockets.connect(args.ws_url, max_size=1048576) as websocket:
        await send_json(websocket, make_hello_frame(args))
        hello_ack = await receive_json(websocket, args.timeout)
        print_frame("hello_ack", hello_ack)
        if hello_ack.get("type") != "ack":
            return 2

        await send_json(websocket, make_subscribe_frame(args))
        subscribe_ack = await receive_json(websocket, args.timeout)
        print_frame("subscribe_ack", subscribe_ack)
        if subscribe_ack.get("type") != "ack":
            return 3

        publish_presence(args)

        deadline = asyncio.get_running_loop().time() + args.timeout
        while asyncio.get_running_loop().time() < deadline:
            remaining = max(0.1, deadline - asyncio.get_running_loop().time())
            frame = await receive_json(websocket, remaining)
            print_frame("delivery", frame)
            if frame.get("type") != "mqtt_event":
                continue
            if frame.get("topic") != f"worker/{args.worker_id}/presence":
                continue
            envelope = frame.get("envelope", {})
            if isinstance(envelope, dict) and envelope.get("kind") == "presence":
                return 0
        return 5


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run_loopback_test(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
