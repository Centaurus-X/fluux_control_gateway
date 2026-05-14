from __future__ import annotations

from typing import Any

INVALID_TOPIC_PART_CHARS = {"+", "#", "/", "\x00"}


def sanitize_topic_part(value: str) -> str:
    text = str(value).strip()
    if not text:
        raise ValueError("Topic part must not be empty")
    for char in INVALID_TOPIC_PART_CHARS:
        if char in text:
            raise ValueError(f"Invalid character in topic part: {char!r}")
    return text


def sanitize_topic_filter_part(value: str) -> str:
    text = str(value).strip()
    if text in {"+", "#"}:
        return text
    return sanitize_topic_part(text)


def join_topic_parts(parts: list[str]) -> str:
    sanitized = [sanitize_topic_part(part) for part in parts]
    return "/".join(sanitized)


def build_worker_command_topic(worker_id: str, command_domain: str = "runtime") -> str:
    return join_topic_parts(["worker", worker_id, "command", command_domain])


def build_worker_event_topic(worker_id: str, event_domain: str = "runtime") -> str:
    return join_topic_parts(["worker", worker_id, "event", event_domain])


def build_worker_reply_topic(worker_id: str, client_id: str) -> str:
    return join_topic_parts(["worker", worker_id, "reply", client_id])


def build_worker_snapshot_topic(worker_id: str, snapshot_domain: str = "runtime") -> str:
    return join_topic_parts(["worker", worker_id, "snapshot", snapshot_domain])


def build_worker_presence_topic(worker_id: str) -> str:
    return join_topic_parts(["worker", worker_id, "presence"])


def build_proxy_presence_topic(proxy_id: str) -> str:
    return join_topic_parts(["proxy", proxy_id, "presence"])


def build_master_topic(master_id: str, domain: str = "control") -> str:
    return join_topic_parts(["master", master_id, domain])


def match_mqtt_topic_filter(topic_filter: str, topic: str) -> bool:
    filter_parts = topic_filter.split("/")
    topic_parts = topic.split("/")

    topic_index = 0
    for filter_index, filter_part in enumerate(filter_parts):
        if filter_part == "#":
            return filter_index == len(filter_parts) - 1
        if topic_index >= len(topic_parts):
            return False
        if filter_part != "+" and filter_part != topic_parts[topic_index]:
            return False
        topic_index += 1

    return topic_index == len(topic_parts)


def expand_semantic_interest(interest: dict[str, Any]) -> list[str]:
    interest_type = interest.get("type")
    worker_id = interest.get("worker_id", "+")
    domain = interest.get("domain", "+")

    if interest_type == "worker_events":
        return [f"worker/{sanitize_topic_filter_part(worker_id)}/event/{sanitize_topic_filter_part(domain)}"]

    if interest_type == "worker_replies":
        client_id = interest.get("client_id")
        if not client_id:
            raise ValueError("worker_replies interest requires client_id")
        return [f"worker/{sanitize_topic_filter_part(worker_id)}/reply/{sanitize_topic_filter_part(client_id)}"]

    if interest_type == "worker_presence":
        return [f"worker/{sanitize_topic_filter_part(worker_id)}/presence"]

    if interest_type == "worker_snapshots":
        return [f"worker/{sanitize_topic_filter_part(worker_id)}/snapshot/{sanitize_topic_filter_part(domain)}"]

    if interest_type == "master_events":
        master_id = interest.get("master_id", "+")
        master_domain = interest.get("domain", "+")
        return [f"master/{sanitize_topic_filter_part(master_id)}/{sanitize_topic_filter_part(master_domain)}"]

    raise ValueError(f"Unsupported semantic interest type: {interest_type}")


def expand_interest(interest: dict[str, Any], allow_raw_topic: bool = False) -> list[str]:
    if interest.get("mode", "semantic") == "topic":
        if not allow_raw_topic:
            raise PermissionError("Raw topic subscriptions are not enabled for this client")
        topic_filter = interest.get("topic_filter")
        if not isinstance(topic_filter, str) or not topic_filter:
            raise ValueError("Raw topic interest requires topic_filter")
        return [topic_filter]
    return expand_semantic_interest(interest)
