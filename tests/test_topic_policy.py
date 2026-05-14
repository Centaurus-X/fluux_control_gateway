from product_proxy_gateway.topic_policy import (
    build_worker_command_topic,
    expand_interest,
    match_mqtt_topic_filter,
)


def test_worker_command_topic():
    topic = build_worker_command_topic("worker_fn_01", "runtime")
    assert topic == "worker/worker_fn_01/command/runtime"


def test_topic_filter_matching():
    assert match_mqtt_topic_filter("worker/+/event/+", "worker/worker_fn_01/event/runtime")
    assert match_mqtt_topic_filter("worker/#", "worker/worker_fn_01/event/runtime")
    assert not match_mqtt_topic_filter("worker/+/presence", "worker/worker_fn_01/event/runtime")


def test_semantic_interest_expansion():
    topics = expand_interest(
        {"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"}
    )
    assert topics == ["worker/worker_fn_01/event/runtime"]
