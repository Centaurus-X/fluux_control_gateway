import asyncio
import json
from collections import deque
from types import SimpleNamespace

import pytest

from product_proxy_gateway.envelope import make_envelope
from product_proxy_gateway.mqtt_bridge import encode_mqtt_payload, handle_mqtt_message, publish_envelope
from product_proxy_gateway.pending_requests import register_pending_request
from product_proxy_gateway.registry_management import (
    mark_stale_workers_if_enabled,
    persist_client_offline,
    persist_client_online,
    persist_proxy_heartbeat,
    persist_worker_presence,
)
from product_proxy_gateway.runtime_state import create_runtime_state
from product_proxy_gateway.websocket_gateway import (
    deliver_outbound_entry,
    flush_outbound_websocket_queue_once,
    handle_subscribe_frame,
    register_websocket_session,
)


def make_config():
    return {
        "proxy": {"proxy_id": "proxy_v01_8_7_test", "instance_name": "proxy_v01_8_7_test"},
        "registry": {
            "known_worker_ids": ["worker_fn_01", "worker_fn_02"],
            "unknown_worker_mode": "only_known",
            "persistence_enabled": True,
            "worker_stale_after_seconds": 180,
            "stale_sweep_enabled": True,
        },
        "websocket": {
            "outbound_queue_max_messages": 10,
            "max_subscription_interests": 8,
            "client_send_timeout_seconds": 0.02,
            "session_id_prefix": "testws",
        },
        "mqtt": {
            "max_payload_bytes": 65536,
            "dlq": {"max_entries_memory": 10},
            "publish": {"wait_for_ack": True, "wait_for_ack_qos_min": 1, "ack_timeout_seconds": 0.01},
        },
        "routing": {
            "auto_deliver_replies": True,
            "auto_close_pending_replies": True,
            "pending_request_ttl_seconds": 120,
            "raw_topic_roles": ["admin", "service"],
        },
        "audit": {"memory_enabled": True, "postgres_enabled": True, "max_memory_entries": 100},
        "delivery_policy": {
            "command": {"mqtt_qos": 2, "app_priority": 3, "retain": False},
            "event": {"mqtt_qos": 1, "app_priority": 2, "retain": False},
            "reply": {"mqtt_qos": 1, "app_priority": 2, "retain": False},
        },
    }


def make_acl_rules():
    return [
        {
            "rule_id": "allow_engineer_subscribe",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["subscribe"],
            "topic_filters": ["worker/+/event/+", "worker/+/reply/+", "worker/+/snapshot/+", "worker/+/presence"],
        },
        {
            "rule_id": "allow_engineer_publish",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["publish"],
            "topic_filters": ["worker/+/command/+"],
        },
    ]


def make_subject():
    return {"subject_kind": "user", "subject_ref": "user_engineering", "roles": ["engineer"]}


def make_runtime():
    config = make_config()
    runtime = create_runtime_state(config)
    runtime["acl_rules"] = make_acl_rules()
    return config, runtime


def make_fake_websocket(sent, delay_seconds=0.0):
    async def send(text):
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)
        sent.append(text)

    return SimpleNamespace(send=send)


def make_message(topic, envelope):
    return SimpleNamespace(topic=topic, payload=encode_mqtt_payload(envelope))


def make_publish_result(rc=0, mid=7, is_published=True):
    def wait_for_publish(timeout=None):
        return None

    def get_is_published():
        return bool(is_published)

    return SimpleNamespace(rc=rc, mid=mid, wait_for_publish=wait_for_publish, is_published=get_is_published)


def make_fake_mqtt_client(publish_result):
    published = []

    def publish(topic, payload=None, qos=0, retain=False):
        published.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})
        return publish_result

    return SimpleNamespace(publish=publish, published=published)


def test_runtime_outbound_queue_is_deque():
    config, runtime = make_runtime()
    assert isinstance(runtime["outbound_websocket_queue"], deque)
    assert hasattr(runtime["outbound_websocket_queue"], "popleft")


def test_duplicate_client_id_creates_independent_sessions_and_delivery():
    config, runtime = make_runtime()
    sent_a = []
    sent_b = []
    session_a = register_websocket_session(make_fake_websocket(sent_a), "client_x", make_subject(), runtime, config)
    session_b = register_websocket_session(make_fake_websocket(sent_b), "client_x", make_subject(), runtime, config)

    assert session_a != session_b
    assert len(runtime["client_sessions"]["client_x"]) == 2
    assert runtime["metrics"]["websocket_duplicate_client_sessions_total"] == 1

    subscribe = {
        "type": "subscribe",
        "request_id": "sub-1",
        "interests": [{"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"}],
    }
    ack_a = asyncio.run(handle_subscribe_frame(session_a, subscribe, runtime, config))
    ack_b = asyncio.run(handle_subscribe_frame(session_b, subscribe, runtime, config))
    assert ack_a["details"]["subscription_ref"] == session_a
    assert ack_b["details"]["subscription_ref"] == session_b

    envelope = make_envelope("event", "runtime", {"kind": "worker", "ref": "worker_fn_01"}, {"value": 42})
    handle_mqtt_message(None, None, make_message("worker/worker_fn_01/event/runtime", envelope), runtime=runtime, config=config)
    delivered = asyncio.run(flush_outbound_websocket_queue_once(runtime, config))
    assert delivered == 2
    assert len(sent_a) == 1
    assert len(sent_b) == 1
    assert json.loads(sent_a[0])["type"] == "mqtt_event"
    assert json.loads(sent_b[0])["topic"] == "worker/worker_fn_01/event/runtime"


def test_slow_client_does_not_block_fast_client_in_same_delivery_entry():
    config, runtime = make_runtime()
    fast_sent = []
    slow_sent = []
    runtime["websocket_clients"]["fast"] = make_fake_websocket(fast_sent)
    runtime["websocket_clients"]["slow"] = make_fake_websocket(slow_sent, delay_seconds=0.2)
    entry = {
        "topic": "worker/worker_fn_01/event/runtime",
        "envelope": {"kind": "event", "payload": {"value": 1}},
        "deliveries": [
            {"client_id": "slow", "deliver": True},
            {"client_id": "fast", "deliver": True},
        ],
    }
    delivered = asyncio.run(deliver_outbound_entry(entry, runtime))
    assert delivered == 1
    assert len(fast_sent) == 1
    assert slow_sent == []
    assert runtime["metrics"]["websocket_slow_client_timeouts_total"] == 1


def test_pending_reply_targets_session_id_not_last_duplicate_client_mapping():
    config, runtime = make_runtime()
    sent_a = []
    sent_b = []
    session_a = register_websocket_session(make_fake_websocket(sent_a), "client_x", make_subject(), runtime, config)
    register_websocket_session(make_fake_websocket(sent_b), "client_x", make_subject(), runtime, config)

    register_pending_request(
        runtime,
        config,
        "req-session-a",
        "client_x",
        "worker_fn_01",
        "runtime",
        "command",
        "worker/worker_fn_01/command/runtime",
        "env-1",
        session_id=session_a,
    )
    envelope = make_envelope(
        "reply",
        "runtime",
        {"kind": "worker", "ref": "worker_fn_01"},
        {"status": "accepted"},
        target={"kind": "client", "ref": "client_x"},
        request_id="req-session-a",
        correlation_id="req-session-a",
    )
    handle_mqtt_message(None, None, make_message("worker/worker_fn_01/reply/client_x", envelope), runtime=runtime, config=config)
    assert len(runtime["outbound_websocket_queue"]) == 1
    delivery = runtime["outbound_websocket_queue"][0]["deliveries"][0]
    assert delivery["client_id"] == session_a
    assert delivery["logical_client_id"] == "client_x"
    delivered = asyncio.run(flush_outbound_websocket_queue_once(runtime, config))
    assert delivered == 1
    assert len(sent_a) == 1
    assert sent_b == []


def test_publish_envelope_rejects_nonzero_mqtt_rc():
    config, runtime = make_runtime()
    del runtime
    client = make_fake_mqtt_client(make_publish_result(rc=4, is_published=False))
    envelope = make_envelope("command", "runtime", {"kind": "client", "ref": "client_x"}, {"op": "noop"})
    with pytest.raises(RuntimeError) as exc:
        publish_envelope(client, "worker/worker_fn_01/command/runtime", envelope, config)
    assert "rc=4" in str(exc.value)


def test_publish_envelope_rejects_ack_timeout():
    config, runtime = make_runtime()
    del runtime
    client = make_fake_mqtt_client(make_publish_result(rc=0, is_published=False))
    envelope = make_envelope("command", "runtime", {"kind": "client", "ref": "client_x"}, {"op": "noop"})
    with pytest.raises(RuntimeError) as exc:
        publish_envelope(client, "worker/worker_fn_01/command/runtime", envelope, config)
    assert "ACK timeout" in str(exc.value)


def test_publish_envelope_returns_ack_metadata_on_success():
    config, runtime = make_runtime()
    del runtime
    client = make_fake_mqtt_client(make_publish_result(rc=0, mid=99, is_published=True))
    envelope = make_envelope("command", "runtime", {"kind": "client", "ref": "client_x"}, {"op": "noop"})
    result = publish_envelope(client, "worker/worker_fn_01/command/runtime", envelope, config)
    assert result["rc"] == 0
    assert result["mid"] == 99
    assert result["ack_waited"] is True
    assert result["ack_published"] is True


def make_fake_connection():
    calls = []

    def execute(sql, params=None):
        calls.append({"sql": sql, "params": params})

        def fetchall():
            return [("worker_fn_02",)]

        return SimpleNamespace(fetchall=fetchall)

    return SimpleNamespace(execute=execute, calls=calls)


def test_runtime_registry_db_writes_are_called_and_metriced():
    config, runtime = make_runtime()
    connection = make_fake_connection()
    runtime["postgres_connection"] = connection

    assert persist_proxy_heartbeat(runtime, config) is True
    assert persist_client_online(runtime, config, "session-1", "client_x", make_subject(), {"transport": "websocket"}) is True
    assert persist_client_offline(runtime, config, "session-1", "client_x") is True
    assert persist_worker_presence(runtime, config, "worker_fn_01", {"capabilities": ["runtime"]}, known=True) is True
    assert mark_stale_workers_if_enabled(runtime, config) == 1

    joined_sql = "\n".join(str(call["sql"]) for call in connection.calls)
    assert "proxy_gateway.proxies" in joined_sql
    assert "proxy_gateway.clients" in joined_sql
    assert "proxy_gateway.client_connections" in joined_sql
    assert "proxy_gateway.workers" in joined_sql
    assert runtime["metrics"]["registry_heartbeats_total"] == 1
    assert runtime["metrics"]["registry_client_online_total"] == 1
    assert runtime["metrics"]["registry_client_offline_total"] == 1
    assert runtime["metrics"]["registry_worker_presence_total"] == 1
    assert runtime["metrics"]["registry_stale_workers_marked_total"] == 1
