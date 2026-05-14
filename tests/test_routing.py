from product_proxy_gateway.routing import route_mqtt_topic_to_clients, set_client_interest


def test_route_mqtt_topic_to_interested_client():
    subscriptions = {}
    set_client_interest(
        subscriptions,
        "client_1",
        {"type": "worker_events", "worker_id": "worker_fn_01", "domain": "runtime"},
    )
    subjects = {
        "client_1": {"subject_kind": "user", "subject_ref": "user_engineering", "roles": ["engineer"]}
    }
    rules = [
        {
            "rule_id": "allow_read",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["subscribe"],
            "topic_filters": ["worker/+/event/+"],
        }
    ]
    deliveries = route_mqtt_topic_to_clients(
        "worker/worker_fn_01/event/runtime",
        subscriptions,
        subjects,
        rules,
        {},
    )
    assert deliveries == [
        {
            "client_id": "client_1",
            "deliver": True,
            "reason": "Allowed by ACL rule: allow_read",
            "topic": "worker/worker_fn_01/event/runtime",
        }
    ]
