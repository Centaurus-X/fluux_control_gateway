from product_proxy_gateway.acl import evaluate_acl


def test_acl_allows_engineer_worker_command():
    rules = [
        {
            "rule_id": "allow_engineer_commands",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "user",
            "subject_ref": "*",
            "roles": ["engineer"],
            "actions": ["publish"],
            "topic_filters": ["worker/+/command/+"],
        }
    ]
    subject = {"subject_kind": "user", "subject_ref": "user_engineering", "roles": ["engineer"]}
    allowed, reason = evaluate_acl(rules, subject, "publish", "worker/worker_fn_01/command/runtime")
    assert allowed is True
    assert "allow_engineer_commands" in reason


def test_acl_denies_by_default():
    subject = {"subject_kind": "user", "subject_ref": "user_operator", "roles": ["operator"]}
    allowed, reason = evaluate_acl([], subject, "publish", "worker/worker_fn_01/command/runtime")
    assert allowed is False
    assert reason == "Denied by default policy"


def test_acl_deny_overrides_allow():
    rules = [
        {
            "rule_id": "allow_all",
            "enabled": True,
            "effect": "allow",
            "subject_kind": "*",
            "subject_ref": "*",
            "actions": ["*"],
            "topic_filters": ["#"],
        },
        {
            "rule_id": "deny_master",
            "enabled": True,
            "effect": "deny",
            "subject_kind": "*",
            "subject_ref": "*",
            "actions": ["publish"],
            "topic_filters": ["master/+/+"],
        },
    ]
    subject = {"subject_kind": "user", "subject_ref": "user_engineering", "roles": ["engineer"]}
    allowed, reason = evaluate_acl(rules, subject, "publish", "master/master_01/command")
    assert allowed is False
    assert "deny_master" in reason
