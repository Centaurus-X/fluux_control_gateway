from __future__ import annotations

from typing import Any

from product_proxy_gateway.acl import evaluate_acl
from product_proxy_gateway.topic_policy import (
    build_worker_command_topic,
    expand_interest,
    match_mqtt_topic_filter,
)


def create_subscription_state() -> dict[str, list[dict[str, Any]]]:
    return {}


def set_client_interest(
    subscriptions: dict[str, list[dict[str, Any]]],
    client_id: str,
    interest: dict[str, Any],
) -> None:
    current = list(subscriptions.get(client_id, []))
    current.append(dict(interest))
    subscriptions[client_id] = current


def clear_client_interests(subscriptions: dict[str, list[dict[str, Any]]], client_id: str) -> None:
    subscriptions.pop(client_id, None)


def normalize_subject_roles(subject: dict[str, Any]) -> set[str]:
    roles = subject.get("roles", [])
    if isinstance(roles, str):
        return {roles}
    if isinstance(roles, list):
        return {str(role) for role in roles}
    return set()


def client_allows_raw_topic(subject: dict[str, Any], config: dict[str, Any] | None = None) -> bool:
    active_config = config or {}
    roles = normalize_subject_roles(subject)
    raw_roles = set(active_config.get("routing", {}).get("raw_topic_roles", ["admin", "service"]))
    return bool(roles.intersection(raw_roles))


def expand_client_interests(
    interests: list[dict[str, Any]],
    subject: dict[str, Any],
    config: dict[str, Any] | None = None,
) -> list[str]:
    allow_raw = client_allows_raw_topic(subject, config)
    topics: list[str] = []
    for interest in interests:
        topics.extend(expand_interest(interest, allow_raw_topic=allow_raw))
    return topics


def validate_client_interests_authorized(
    interests: list[dict[str, Any]],
    subject: dict[str, Any],
    acl_rules: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
) -> tuple[list[str], list[str]]:
    topic_filters = expand_client_interests(interests, subject, config)
    errors: list[str] = []
    for topic_filter in topic_filters:
        allowed, reason = evaluate_acl(acl_rules, subject, "subscribe", topic_filter)
        if not allowed:
            errors.append(f"subscription denied for {topic_filter}: {reason}")
    return topic_filters, errors


def route_mqtt_topic_to_clients(
    mqtt_topic: str,
    subscriptions: dict[str, list[dict[str, Any]]],
    client_subjects: dict[str, dict[str, Any]],
    acl_rules: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    deliveries: list[dict[str, Any]] = []

    for client_id, interests in subscriptions.items():
        subject = client_subjects.get(client_id)
        if not subject:
            continue
        try:
            candidate_filters = expand_client_interests(interests, subject, config)
        except (PermissionError, ValueError) as exc:
            deliveries.append(
                {
                    "client_id": client_id,
                    "deliver": False,
                    "reason": str(exc),
                    "topic": mqtt_topic,
                }
            )
            continue
        matched = False
        for topic_filter in candidate_filters:
            if match_mqtt_topic_filter(topic_filter, mqtt_topic):
                matched = True
                break
        if not matched:
            continue
        allowed, reason = evaluate_acl(acl_rules, subject, "subscribe", mqtt_topic)
        if not allowed:
            deliveries.append(
                {
                    "client_id": client_id,
                    "deliver": False,
                    "reason": reason,
                    "topic": mqtt_topic,
                }
            )
            continue
        deliveries.append(
            {
                "client_id": client_id,
                "deliver": True,
                "reason": reason,
                "topic": mqtt_topic,
            }
        )

    return deliveries



def command_target_to_topic(command: dict[str, Any]) -> str:
    worker_id = command.get("worker_id")
    domain = command.get("domain", "runtime")
    if not worker_id:
        raise ValueError("Command requires worker_id")
    return build_worker_command_topic(str(worker_id), str(domain))
