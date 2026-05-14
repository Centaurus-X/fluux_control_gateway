from __future__ import annotations

from typing import Any

from product_proxy_gateway.identity import utc_now_iso


def make_audit_record(
    event_type: str,
    subject: dict[str, Any] | None = None,
    resource: dict[str, Any] | None = None,
    outcome: str = "info",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "event_type": event_type,
        "subject": dict(subject or {}),
        "resource": dict(resource or {}),
        "outcome": outcome,
        "details": dict(details or {}),
        "created_at": utc_now_iso(),
    }


def append_memory_audit(runtime: dict[str, Any], record: dict[str, Any]) -> None:
    audit_log = runtime.setdefault("audit_log", [])
    audit_log.append(dict(record))


def insert_audit_record(connection: Any, record: dict[str, Any]) -> None:
    import json

    sql = """
        insert into proxy_gateway.audit_log
        (event_type, subject_json, resource_json, outcome, details_json, created_at)
        values (%s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s)
    """
    connection.execute(
        sql,
        (
            record.get("event_type"),
            json.dumps(record.get("subject", {}), sort_keys=True),
            json.dumps(record.get("resource", {}), sort_keys=True),
            record.get("outcome"),
            json.dumps(record.get("details", {}), sort_keys=True),
            record.get("created_at"),
        ),
    )
