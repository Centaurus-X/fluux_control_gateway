from product_proxy_gateway.websocket_gateway import make_ack, parse_client_frame, serialize_server_frame


def test_parse_client_frame_requires_object():
    parsed = parse_client_frame('{"type":"hello"}')
    assert parsed == {"type": "hello"}


def test_serialize_ack_frame():
    frame = make_ack("hello", "req-1", {"client_id": "client_1"})
    text = serialize_server_frame(frame)
    assert '"ack_type":"hello"' in text
    assert '"client_id":"client_1"' in text
