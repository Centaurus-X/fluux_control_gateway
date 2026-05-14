import asyncio
import json
from types import SimpleNamespace

import pytest

from product_proxy_gateway.envelope import make_envelope
from product_proxy_gateway.mqtt_bridge import encode_mqtt_payload, handle_mqtt_message
from product_proxy_gateway.pending_requests import register_pending_request
from product_proxy_gateway.runtime_state import create_runtime_state, set_acl_rules
from product_proxy_gateway.websocket_gateway import (
    flush_outbound_websocket_queue_once,
    handle_command_frame,
    handle_snapshot_frame,
    handle_subscribe_frame,
)


def make_config():
    return {
        "proxy": {"proxy_id": "proxy_v01_4_test"},
        "registry": {"unknown_worker_mode": "only_known", "known_worker_ids": ["worker_fn_01"]},
        "mqtt": {"max_payload_bytes": 1048576},
        "websocket": {"max_subscription_interests": 2},
        "routing": {
            "auto_deliver_replies": True,
            "auto_close_pending_replies": True,
            "pending_request_ttl_seconds": 120,
            "raw_topic_roles": ["admin", "service"],
        },
        "delivery_policy": {
            "command": {"app_priority": 3, "mqtt_qos": 2, "retain": False},
            "reply": {"app_priority": 2, "mqtt_qos": 1, "retain": False},
        },
    }


def make_acl_rules():
    return [
        {
            "rule_id": "allow_engineer_publish_commands",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["publish"],
            "topic_filters": ["worker/+/command/+"],
        },
        {
            "rule_id": "allow_engineer_subscribe_replies",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["subscribe"],
            "topic_filters": ["worker/+/reply/+", "worker/+/event/+", "worker/+/snapshot/+"],
        },
    ]


def make_runtime():
    config = make_config()
    runtime = create_runtime_state(config)
    runtime["client_subjects"]["client_x"] = {
        "subject_kind": "user",
        "subject_ref": "user_engineering",
        "roles": ["engineer"],
    }
    set_acl_rules(runtime, make_acl_rules())
    return config, runtime


def make_fake_mqtt_client(published):
    def publish(topic, payload=None, qos=0, retain=False):
        published.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})

    return SimpleNamespace(publish=publish)


def make_fake_websocket(sent):
    async def send(text):
        sent.append(text)

    return SimpleNamespace(send=send)


def test_client_command_rejects_unknown_worker_before_publish():
    config, runtime = make_runtime()
    published = []
    runtime["mqtt_client"] = make_fake_mqtt_client(published)
    frame = {
        "type": "command",
        "request_id": "req-unknown",
        "command": {
            "worker_id": "worker_unknown",
            "domain": "runtime",
            "payload": {"operation": "noop"},
        },
    }
    with pytest.raises(PermissionError) as exc:
        asyncio.run(handle_command_frame("client_x", frame, runtime, config))
    assert "unknown worker_id rejected" in str(exc.value)
    assert published == []
    assert runtime["metrics"]["unknown_worker_rejected_total"] == 1


def test_client_command_accepts_known_worker_and_registers_pending_request():
    config, runtime = make_runtime()
    published = []
    runtime["mqtt_client"] = make_fake_mqtt_client(published)
    frame = {
        "type": "command",
        "request_id": "req-cmd-1",
        "idempotency_key": "idem-1",
        "command": {
            "worker_id": "worker_fn_01",
            "domain": "runtime",
            "payload": {"operation": "noop"},
        },
    }
    ack = asyncio.run(handle_command_frame("client_x", frame, runtime, config))
    assert ack["ack_type"] == "command"
    assert ack["details"]["topic"] == "worker/worker_fn_01/command/runtime"
    assert ack["details"]["pending_reply"] is True
    assert len(published) == 1
    assert published[0]["qos"] == 2
    assert "req-cmd-1" in runtime["pending_requests"]


def test_snapshot_rejects_unknown_worker_before_publish():
    config, runtime = make_runtime()
    published = []
    runtime["mqtt_client"] = make_fake_mqtt_client(published)
    frame = {"type": "snapshot", "request_id": "req-snap", "worker_id": "worker_unknown"}
    with pytest.raises(PermissionError):
        asyncio.run(handle_snapshot_frame("client_x", frame, runtime, config))
    assert published == []


def test_pending_reply_is_delivered_without_explicit_reply_subscription():
    config, runtime = make_runtime()
    sent = []
    runtime["websocket_clients"]["client_x"] = make_fake_websocket(sent)
    register_pending_request(
        runtime,
        config,
        "req-cmd-1",
        "client_x",
        "worker_fn_01",
        "runtime",
        "command",
        "worker/worker_fn_01/command/runtime",
        "command-envelope-1",
    )
    envelope = make_envelope(
        "reply",
        "runtime",
        {"kind": "worker", "ref": "worker_fn_01"},
        {"status": "accepted"},
        target={"kind": "client", "ref": "client_x"},
        request_id="req-cmd-1",
        correlation_id="req-cmd-1",
    )
    message = SimpleNamespace(
        topic="worker/worker_fn_01/reply/client_x",
        payload=encode_mqtt_payload(envelope),
    )
    handle_mqtt_message(None, None, message, runtime=runtime, config=config)
    assert len(runtime["outbound_websocket_queue"]) == 1
    delivered = asyncio.run(flush_outbound_websocket_queue_once(runtime, config))
    assert delivered == 1
    assert len(sent) == 1
    decoded = json.loads(sent[0])
    assert decoded["type"] == "mqtt_event"
    assert decoded["topic"] == "worker/worker_fn_01/reply/client_x"
    assert "req-cmd-1" not in runtime["pending_requests"]


def test_subscribe_validates_interest_limit():
    config, runtime = make_runtime()
    frame = {
        "type": "subscribe",
        "request_id": "sub-too-many",
        "interests": [
            {"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"},
            {"type": "worker_presence", "worker_id": "worker_fn_01"},
            {"type": "worker_snapshots", "worker_id": "worker_fn_01", "domain": "runtime"},
        ],
    }
    with pytest.raises(ValueError) as exc:
        asyncio.run(handle_subscribe_frame("client_x", frame, runtime, config))
    assert "Subscription interest count" in str(exc.value)


def test_command_topic_rejects_invalid_topic_characters():
    config, runtime = make_runtime()
    published = []
    runtime["mqtt_client"] = make_fake_mqtt_client(published)
    frame = {
        "type": "command",
        "request_id": "req-invalid-topic",
        "command": {
            "worker_id": "worker_fn_01/evil",
            "domain": "runtime",
            "payload": {"operation": "noop"},
        },
    }
    with pytest.raises(PermissionError):
        asyncio.run(handle_command_frame("client_x", frame, runtime, config))
    assert published == []
