import asyncio
import json
from types import SimpleNamespace

import pytest

from product_proxy_gateway.envelope import make_envelope
from product_proxy_gateway.main import create_proxy_runtime_tasks
from product_proxy_gateway.mqtt_bridge import encode_mqtt_payload, handle_mqtt_message
from product_proxy_gateway.pending_requests import register_pending_request
from product_proxy_gateway.routing import command_target_to_topic
from product_proxy_gateway.runtime_state import create_runtime_state
from product_proxy_gateway.websocket_gateway import handle_command_frame, handle_subscribe_frame


def make_config():
    return {
        "proxy": {"proxy_id": "proxy_v01_4_test"},
        "registry": {"known_worker_ids": ["worker_fn_01"], "unknown_worker_mode": "only_known"},
        "routing": {"raw_topic_roles": ["admin", "service"], "pending_request_ttl_seconds": 120},
        "websocket": {
            "outbound_queue_max_messages": 10,
            "max_subscription_interests": 8,
            "outbound_drain_interval_seconds": 0.001,
        },
        "mqtt": {"max_payload_bytes": 65536, "dlq": {"max_entries_memory": 10}},
        "delivery_policy": {"command": {"mqtt_qos": 2, "app_priority": 3, "retain": False}},
    }


def make_acl_rules():
    return [
        {
            "rule_id": "allow_engineer_worker_read",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["subscribe"],
            "topic_filters": ["worker/+/event/+", "worker/+/reply/+", "worker/+/snapshot/+", "worker/+/presence"],
        },
        {
            "rule_id": "allow_engineer_worker_commands",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["publish"],
            "topic_filters": ["worker/+/command/+"],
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
    runtime["acl_rules"] = make_acl_rules()
    return config, runtime


def make_fake_mqtt_client():
    published = []

    def publish(topic, payload=None, qos=0, retain=False):
        published.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})
        return SimpleNamespace(rc=0)

    return SimpleNamespace(publish=publish, published=published)


def test_command_target_to_topic_rejects_invalid_worker_id():
    with pytest.raises(ValueError):
        command_target_to_topic({"worker_id": "bad/worker", "domain": "runtime"})


def test_command_to_unknown_worker_is_rejected_before_publish():
    config, runtime = make_runtime()
    runtime["mqtt_client"] = make_fake_mqtt_client()
    frame = {
        "type": "command",
        "request_id": "req-unknown",
        "command": {"worker_id": "worker_unknown", "domain": "runtime", "payload": {"op": "noop"}},
    }
    with pytest.raises(PermissionError):
        asyncio.run(handle_command_frame("client_x", frame, runtime, config))
    assert runtime["mqtt_client"].published == []


def test_command_to_known_worker_publishes_and_registers_pending_request():
    config, runtime = make_runtime()
    runtime["mqtt_client"] = make_fake_mqtt_client()
    frame = {
        "type": "command",
        "request_id": "req-cmd-001",
        "idempotency_key": "idem-001",
        "command": {"worker_id": "worker_fn_01", "domain": "runtime", "payload": {"op": "noop"}},
    }
    response = asyncio.run(handle_command_frame("client_x", frame, runtime, config))
    assert response["ack_type"] == "command"
    assert runtime["mqtt_client"].published[0]["topic"] == "worker/worker_fn_01/command/runtime"
    assert runtime["mqtt_client"].published[0]["qos"] == 2
    assert "req-cmd-001" in runtime["pending_requests"]


def test_pending_reply_routes_to_client_without_explicit_subscription():
    config, runtime = make_runtime()
    register_pending_request(runtime, config, "req-cmd-001", "client_x", "worker_fn_01", "runtime", "command", "worker/worker_fn_01/command/runtime", "command-envelope-001")
    envelope = make_envelope(
        "reply",
        "runtime",
        {"kind": "worker", "ref": "worker_fn_01"},
        {"status": "accepted"},
        target={"kind": "client", "ref": "client_x"},
        request_id="req-cmd-001",
        correlation_id="req-cmd-001",
    )
    message = SimpleNamespace(topic="worker/worker_fn_01/reply/client_x", payload=encode_mqtt_payload(envelope))
    handle_mqtt_message(None, None, message, runtime=runtime, config=config)
    assert len(runtime["outbound_websocket_queue"]) == 1
    delivery = runtime["outbound_websocket_queue"][0]["deliveries"][0]
    assert delivery["client_id"] == "client_x"
    assert delivery["deliver"] is True
    assert delivery["route"] == "pending_request"
    assert "req-cmd-001" not in runtime["pending_requests"]


def test_outbound_queue_limit_records_dlq():
    config, runtime = make_runtime()
    config["websocket"]["outbound_queue_max_messages"] = 1
    runtime["subscriptions"] = {
        "client_x": [{"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"}]
    }
    envelope_1 = make_envelope("event", "runtime", {"kind": "worker", "ref": "worker_fn_01"}, {"value": 1})
    envelope_2 = make_envelope("event", "runtime", {"kind": "worker", "ref": "worker_fn_01"}, {"value": 2})
    handle_mqtt_message(None, None, SimpleNamespace(topic="worker/worker_fn_01/event/runtime", payload=encode_mqtt_payload(envelope_1)), runtime=runtime, config=config)
    handle_mqtt_message(None, None, SimpleNamespace(topic="worker/worker_fn_01/event/runtime", payload=encode_mqtt_payload(envelope_2)), runtime=runtime, config=config)
    assert len(runtime["outbound_websocket_queue"]) == 1
    assert runtime["metrics"]["websocket_outbound_queue_rejected_total"] == 1
    assert runtime["dlq"]


def test_subscribe_frame_validates_acl_immediately():
    config, runtime = make_runtime()
    frame = {
        "type": "subscribe",
        "request_id": "sub-001",
        "interests": [{"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"}],
    }
    response = asyncio.run(handle_subscribe_frame("client_x", frame, runtime, config))
    assert response["ack_type"] == "subscribe"
    assert response["details"]["topics"] == ["worker/worker_fn_01/event/runtime"]


def test_runtime_task_factory_starts_websocket_and_delivery_tasks(monkeypatch):
    async def fake_websocket_server(config, runtime):
        await asyncio.sleep(10)

    async def fake_delivery_loop(runtime, config):
        await asyncio.sleep(10)

    import product_proxy_gateway.main as main_module

    monkeypatch.setattr(main_module, "run_websocket_server", fake_websocket_server)
    monkeypatch.setattr(main_module, "run_outbound_delivery_loop", fake_delivery_loop)

    async def run_check():
        config, runtime = make_runtime()
        tasks = create_proxy_runtime_tasks(config, runtime)
        try:
            assert len(tasks) == 3
            assert "websocket_server" in runtime["runtime_tasks"]
            assert "outbound_delivery_loop" in runtime["runtime_tasks"]
            assert "registry_maintenance_loop" in runtime["runtime_tasks"]
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(run_check())
