from types import SimpleNamespace

from product_proxy_gateway.dlq import record_dlq_entry
from product_proxy_gateway.mqtt_bridge import check_payload_limit, handle_mqtt_message
from product_proxy_gateway.runtime_state import create_runtime_state


def test_record_dlq_entry_keeps_limit():
    runtime = {"config": {"mqtt": {"dlq": {"max_entries_memory": 1}}}, "metrics": {}}
    record_dlq_entry(runtime, "topic/1", b"one", "reason-1", "test")
    record_dlq_entry(runtime, "topic/2", b"two", "reason-2", "test")
    assert len(runtime["dlq"]) == 1
    assert runtime["dlq"][0]["topic"] == "topic/2"


def test_payload_limit_rejects_large_payload():
    config = {"mqtt": {"max_payload_bytes": 3}}
    try:
        check_payload_limit(b"abcd", config, "incoming")
    except ValueError as exc:
        assert "exceeds limit" in str(exc)
        return
    raise AssertionError("expected ValueError")


def test_invalid_mqtt_message_is_recorded_in_dlq():
    config = {
        "proxy": {"proxy_id": "proxy_test"},
        "registry": {"known_worker_ids": ["worker_fn_01"], "unknown_worker_mode": "only_known"},
        "mqtt": {"max_payload_bytes": 1024, "dlq": {"max_entries_memory": 10}},
    }
    runtime = create_runtime_state(config)
    message = SimpleNamespace(topic="worker/worker_fn_01/event/runtime", payload=b"not-json")
    handle_mqtt_message(None, None, message, runtime=runtime, config=config)
    assert len(runtime["dlq"]) == 1
    assert runtime["metrics"]["dlq_entries_total"] == 1
