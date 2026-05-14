from __future__ import annotations

from typing import Any

from product_proxy_gateway.topic_policy import match_mqtt_topic_filter


def normalize_roles(subject: dict[str, Any]) -> set[str]:
    roles = subject.get("roles", [])
    if isinstance(roles, str):
        return {roles}
    if isinstance(roles, list):
        return {str(role) for role in roles}
    return set()


def subject_matches_rule(rule: dict[str, Any], subject: dict[str, Any]) -> bool:
    subject_ref = rule.get("subject_ref", "*")
    subject_kind = rule.get("subject_kind", "*")
    rule_roles = rule.get("roles", [])

    if subject_ref != "*" and subject_ref != subject.get("subject_ref"):
        return False

    if subject_kind != "*" and subject_kind != subject.get("subject_kind"):
        return False

    if rule_roles:
        active_roles = normalize_roles(subject)
        expected_roles = {str(role) for role in rule_roles}
        if not active_roles.intersection(expected_roles):
            return False

    return True


def action_matches_rule(rule: dict[str, Any], action: str) -> bool:
    rule_actions = rule.get("actions", ["*"])
    return "*" in rule_actions or action in rule_actions


def topic_matches_rule(rule: dict[str, Any], topic: str) -> bool:
    topic_filters = rule.get("topic_filters", ["#"])
    for topic_filter in topic_filters:
        if match_mqtt_topic_filter(str(topic_filter), topic):
            return True
    return False


def resource_matches_rule(rule: dict[str, Any], resource: dict[str, Any] | None) -> bool:
    resource_match = rule.get("resource", {})
    if not resource_match:
        return True
    active_resource = resource or {}
    for key, expected in resource_match.items():
        if expected == "*":
            continue
        if active_resource.get(key) != expected:
            return False
    return True


def rule_matches(
    rule: dict[str, Any],
    subject: dict[str, Any],
    action: str,
    topic: str,
    resource: dict[str, Any] | None = None,
) -> bool:
    if not subject_matches_rule(rule, subject):
        return False
    if not action_matches_rule(rule, action):
        return False
    if not topic_matches_rule(rule, topic):
        return False
    if not resource_matches_rule(rule, resource):
        return False
    return True


def evaluate_acl(
    rules: list[dict[str, Any]],
    subject: dict[str, Any],
    action: str,
    topic: str,
    resource: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    matching_denies: list[str] = []
    matching_allows: list[str] = []

    for rule in rules:
        if not rule.get("enabled", True):
            continue
        if not rule_matches(rule, subject, action, topic, resource):
            continue
        effect = str(rule.get("effect", "deny")).lower()
        rule_id = str(rule.get("rule_id", "unnamed_rule"))
        if effect == "deny":
            matching_denies.append(rule_id)
        if effect == "allow":
            matching_allows.append(rule_id)

    if matching_denies:
        return False, f"Denied by ACL rule: {matching_denies[0]}"
    if matching_allows:
        return True, f"Allowed by ACL rule: {matching_allows[0]}"
    return False, "Denied by default policy"


def filter_authorized_topics(
    rules: list[dict[str, Any]],
    subject: dict[str, Any],
    action: str,
    topics: list[str],
) -> list[str]:
    authorized: list[str] = []
    for topic in topics:
        allowed, _reason = evaluate_acl(rules, subject, action, topic)
        if allowed:
            authorized.append(topic)
    return authorized
