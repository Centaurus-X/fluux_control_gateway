from product_proxy_gateway.envelope import apply_delivery_policy, make_envelope, validate_envelope


def test_envelope_validation_accepts_valid_envelope():
    envelope = make_envelope(
        "event",
        "runtime",
        {"kind": "worker", "ref": "worker_fn_01"},
        {"value": 1},
    )
    valid, errors = validate_envelope(envelope)
    assert valid is True
    assert errors == []


def test_delivery_policy_maps_command_priority_to_qos_two():
    envelope = make_envelope(
        "command",
        "runtime",
        {"kind": "client", "ref": "client_1"},
        {"command": "noop"},
    )
    prepared = apply_delivery_policy(envelope, {})
    assert prepared["delivery"]["app_priority"] == 3
    assert prepared["delivery"]["mqtt_qos"] == 2


def test_qos_three_is_rejected():
    envelope = make_envelope(
        "event",
        "runtime",
        {"kind": "worker", "ref": "worker_fn_01"},
        {"value": 1},
        delivery={"mqtt_qos": 3},
    )
    valid, errors = validate_envelope(envelope)
    assert valid is False
    assert "MQTT QoS must be one of 0, 1, 2" in errors[0]
