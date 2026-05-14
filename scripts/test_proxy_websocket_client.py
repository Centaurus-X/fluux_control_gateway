from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WebSocket live-test client for Product Proxy Gateway v01.8.7")
    parser.add_argument("--url", default="ws://192.168.0.26:8765")
    parser.add_argument("--client-id", default="engineering_client")
    parser.add_argument("--worker-id", default="worker_fn_01")
    parser.add_argument("--domain", default="runtime")
    parser.add_argument("--auth-method", choices=["dev_token", "postgres_password", "session_token"], default="dev_token")
    parser.add_argument("--dev-token", default="dev-engineering-token-change-me")
    parser.add_argument("--username", default="engineer")
    parser.add_argument("--password", default="")
    parser.add_argument("--session-token", default="")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--command-value", default="proxy-gateway-v01.8.7-live-test")
    return parser.parse_args(argv)


def make_auth(args: argparse.Namespace) -> dict[str, Any]:
    if args.auth_method == "dev_token":
        return {"method": "dev_token", "token": args.dev_token}
    if args.auth_method == "postgres_password":
        return {"method": "postgres_password", "username": args.username, "password": args.password}
    return {"method": "session_token", "token": args.session_token}


def make_hello_frame(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "type": "hello",
        "request_id": "live-test-hello-001",
        "client_id": args.client_id,
        "auth": make_auth(args),
    }


def make_subscribe_frame(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "type": "subscribe",
        "request_id": "live-test-subscribe-001",
        "interests": [
            {"type": "worker_events", "worker_id": args.worker_id, "domain": args.domain},
            {"type": "worker_replies", "worker_id": args.worker_id, "client_id": args.client_id},
            {"type": "worker_presence", "worker_id": args.worker_id},
            {"type": "worker_snapshots", "worker_id": args.worker_id, "domain": args.domain},
        ],
    }


def make_command_frame(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "type": "command",
        "request_id": "live-test-command-001",
        "idempotency_key": "live-test-command-001",
        "command": {
            "worker_id": args.worker_id,
            "domain": args.domain,
            "payload": {
                "operation": "echo",
                "value": args.command_value,
            },
        },
    }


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


async def run_live_test(args: argparse.Namespace) -> int:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("websockets is required for the live test") from exc

    async with websockets.connect(args.url, max_size=1048576) as websocket:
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

        await send_json(websocket, make_command_frame(args))
        command_ack = await receive_json(websocket, args.timeout)
        print_frame("command_ack", command_ack)
        if command_ack.get("type") != "ack":
            return 4

        deadline = asyncio.get_running_loop().time() + args.timeout
        while asyncio.get_running_loop().time() < deadline:
            remaining = max(0.1, deadline - asyncio.get_running_loop().time())
            frame = await receive_json(websocket, remaining)
            print_frame("delivery", frame)
            if frame.get("type") == "mqtt_event":
                envelope = frame.get("envelope", {})
                if isinstance(envelope, dict) and envelope.get("kind") in {"reply", "event", "presence"}:
                    return 0
        return 5


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run_live_test(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
