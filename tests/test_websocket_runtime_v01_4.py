import asyncio
from types import SimpleNamespace

from product_proxy_gateway.websocket_gateway import (
    deliver_outbound_entry,
    handle_unsubscribe_frame,
    make_mqtt_delivery_frame,
    make_pong,
)


def make_fake_websocket(sent):
    async def send(text):
        sent.append(text)

    return SimpleNamespace(send=send)


def test_make_pong():
    assert make_pong("req-1") == {"type": "pong", "request_id": "req-1"}


def test_make_mqtt_delivery_frame():
    frame = make_mqtt_delivery_frame("worker/w1/event/runtime", {"kind": "event"})
    assert frame["type"] == "mqtt_event"
    assert frame["topic"] == "worker/w1/event/runtime"


def test_deliver_outbound_entry_sends_to_client():
    sent = []
    runtime = {
        "websocket_clients": {"client_1": make_fake_websocket(sent)},
        "metrics": {"websocket_messages_out_total": 0, "websocket_delivery_errors_total": 0},
    }
    entry = {
        "topic": "worker/w1/event/runtime",
        "envelope": {"kind": "event"},
        "deliveries": [{"client_id": "client_1", "deliver": True}],
    }
    asyncio.run(deliver_outbound_entry(entry, runtime))
    assert sent
    assert runtime["metrics"]["websocket_messages_out_total"] == 1


def test_unsubscribe_clears_interests():
    runtime = {
        "client_subjects": {"client_1": {"subject_kind": "user"}},
        "subscriptions": {"client_1": [{"type": "worker_events"}]},
    }
    response = asyncio.run(handle_unsubscribe_frame("client_1", {"request_id": "req-1"}, runtime, {}))
    assert response["ack_type"] == "unsubscribe"
    assert "client_1" not in runtime["subscriptions"]
