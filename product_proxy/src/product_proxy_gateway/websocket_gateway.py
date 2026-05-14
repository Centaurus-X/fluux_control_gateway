from __future__ import annotations

import asyncio
import inspect
import json
import logging
import uuid
from functools import partial
from typing import Any

from product_proxy_gateway.acl import evaluate_acl
from product_proxy_gateway.authentication import authenticate_client_frame
from product_proxy_gateway.envelope import make_envelope
from product_proxy_gateway.limits import ensure_subscription_interest_limit, validate_websocket_frame_size
from product_proxy_gateway.pending_requests import register_pending_request
from product_proxy_gateway.registry import (
    get_unknown_worker_mode,
    register_client,
    require_worker_allowed,
    unregister_client,
)
from product_proxy_gateway.registry_management import (
    persist_client_offline,
    persist_client_online,
    record_audit,
)
from product_proxy_gateway.routing import (
    clear_client_interests,
    command_target_to_topic,
    set_client_interest,
    validate_client_interests_authorized,
)
from product_proxy_gateway.topic_policy import build_worker_command_topic

LOGGER = logging.getLogger(__name__)


def parse_client_frame(frame_text: str) -> dict[str, Any]:
    try:
        loaded = json.loads(frame_text)
    except json.JSONDecodeError as exc:
        raise ValueError("WebSocket frame must be JSON") from exc
    if not isinstance(loaded, dict):
        raise ValueError("WebSocket frame root must be an object")
    return loaded


def serialize_server_frame(frame: dict[str, Any]) -> str:
    return json.dumps(frame, sort_keys=True, separators=(",", ":"))


def make_ack(frame_type: str, request_id: str | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"type": "ack", "ack_type": frame_type, "request_id": request_id, "details": dict(details or {})}


def make_error(error: str, request_id: str | None = None) -> dict[str, Any]:
    return {"type": "error", "request_id": request_id, "error": error}


def make_pong(request_id: str | None = None) -> dict[str, Any]:
    return {"type": "pong", "request_id": request_id}


def make_mqtt_delivery_frame(topic: str, envelope: dict[str, Any]) -> dict[str, Any]:
    return {"type": "mqtt_event", "topic": topic, "envelope": envelope}


def get_request_id(frame: Any) -> str | None:
    if not isinstance(frame, dict):
        return None
    value = frame.get("request_id")
    if value is None:
        return None
    return str(value)


def resolve_frame_request_id(frame: dict[str, Any], fallback: str) -> str:
    value = frame.get("request_id")
    if value is None or str(value).strip() == "":
        return str(fallback)
    return str(value)


def make_websocket_session_id(config: dict[str, Any]) -> str:
    prefix = str(config.get("websocket", {}).get("session_id_prefix", "ws")) or "ws"
    return f"{prefix}_{uuid.uuid4().hex}"


def get_command_worker_id(command: dict[str, Any]) -> str:
    worker_id = command.get("worker_id")
    if not worker_id:
        raise ValueError("Command requires worker_id")
    return str(worker_id)


def require_worker_target_allowed(worker_id: str, runtime: dict[str, Any], config: dict[str, Any]) -> None:
    mode = get_unknown_worker_mode(config)
    try:
        require_worker_allowed(runtime["registry"], worker_id, mode)
    except PermissionError:
        runtime.setdefault("metrics", {}).setdefault("unknown_worker_rejected_total", 0)
        runtime["metrics"]["unknown_worker_rejected_total"] += 1
        raise


def require_command_worker_allowed(command: dict[str, Any], runtime: dict[str, Any], config: dict[str, Any]) -> str:
    worker_id = get_command_worker_id(command)
    require_worker_target_allowed(worker_id, runtime, config)
    return worker_id


def require_snapshot_worker_allowed(worker_id: str, runtime: dict[str, Any], config: dict[str, Any]) -> None:
    require_worker_target_allowed(worker_id, runtime, config)


def resolve_client_context(client_ref: str, runtime: dict[str, Any]) -> dict[str, Any]:
    ref = str(client_ref)
    session_record = runtime.get("websocket_sessions", {}).get(ref)
    if isinstance(session_record, dict):
        subject = runtime.get("session_subjects", {}).get(ref) or runtime.get("client_subjects", {}).get(ref)
        return {
            "client_ref": ref,
            "session_id": ref,
            "client_id": str(session_record.get("client_id", ref)),
            "subject": subject,
            "websocket": session_record.get("websocket"),
        }
    subject = runtime.get("client_subjects", {}).get(ref)
    return {
        "client_ref": ref,
        "session_id": None,
        "client_id": ref,
        "subject": subject,
        "websocket": runtime.get("websocket_clients", {}).get(ref),
    }


def require_authenticated_context(client_ref: str, runtime: dict[str, Any]) -> dict[str, Any]:
    context = resolve_client_context(client_ref, runtime)
    if not context.get("subject"):
        raise PermissionError("Client is not authenticated")
    return context


def require_authenticated_subject(client_id: str, runtime: dict[str, Any]) -> dict[str, Any]:
    return dict(require_authenticated_context(client_id, runtime)["subject"])


def require_mqtt_client(runtime: dict[str, Any]) -> Any:
    mqtt_client = runtime.get("mqtt_client")
    if mqtt_client is None:
        raise RuntimeError("MQTT client is not connected")
    return mqtt_client


def maybe_record_pending_request(
    runtime: dict[str, Any],
    config: dict[str, Any],
    client_id: str,
    request_id: str | None,
    worker_id: str,
    domain: str,
    request_kind: str,
    topic: str,
    envelope_id: str | None,
    session_id: str | None = None,
) -> None:
    if request_id is None or str(request_id).strip() == "":
        return
    register_pending_request(
        runtime,
        config,
        str(request_id),
        client_id,
        worker_id,
        domain,
        request_kind,
        topic,
        envelope_id,
        session_id=session_id,
    )


async def maybe_await_send(send_result: Any) -> None:
    if inspect.isawaitable(send_result):
        await send_result


async def send_server_frame(websocket: Any, frame: dict[str, Any]) -> None:
    await maybe_await_send(websocket.send(serialize_server_frame(frame)))


def register_websocket_session(
    websocket: Any,
    client_id: str,
    subject: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> str:
    session_id = make_websocket_session_id(config)
    client_sessions = runtime.setdefault("client_sessions", {}).setdefault(str(client_id), set())
    if client_sessions:
        runtime.setdefault("metrics", {}).setdefault("websocket_duplicate_client_sessions_total", 0)
        runtime["metrics"]["websocket_duplicate_client_sessions_total"] += 1
    client_sessions.add(session_id)

    register_client(runtime["registry"], str(client_id), subject, {"transport": "websocket", "session_id": session_id})
    runtime.setdefault("client_subjects", {})[str(client_id)] = subject
    runtime.setdefault("client_subjects", {})[session_id] = subject
    runtime.setdefault("session_subjects", {})[session_id] = subject
    runtime.setdefault("websocket_clients", {})[str(client_id)] = websocket
    runtime.setdefault("websocket_sessions", {})[session_id] = {
        "session_id": session_id,
        "client_id": str(client_id),
        "websocket": websocket,
    }
    runtime.setdefault("metrics", {}).setdefault("websocket_connected_total", 0)
    runtime["metrics"]["websocket_connected_total"] += 1
    runtime["metrics"]["websocket_sessions_active"] = len(runtime.get("websocket_sessions", {}))
    persist_client_online(
        runtime,
        config,
        session_id,
        str(client_id),
        subject,
        {"transport": "websocket"},
    )
    record_audit(
        runtime,
        "websocket_client_connected",
        subject=subject,
        resource={"client_id": str(client_id), "session_id": session_id},
        outcome="success",
    )
    return session_id


def unregister_websocket_session(
    session_id: str, runtime: dict[str, Any], config: dict[str, Any]) -> None:
    session_record = runtime.setdefault("websocket_sessions", {}).pop(str(session_id), None)
    subject = runtime.setdefault("session_subjects", {}).pop(str(session_id), None)
    runtime.setdefault("client_subjects", {}).pop(str(session_id), None)
    client_id = None
    if isinstance(session_record, dict):
        client_id = str(session_record.get("client_id", "")) or None
    if client_id:
        sessions = runtime.setdefault("client_sessions", {}).get(client_id)
        if isinstance(sessions, set):
            sessions.discard(str(session_id))
            if not sessions:
                runtime["client_sessions"].pop(client_id, None)
                runtime.setdefault("client_subjects", {}).pop(client_id, None)
                runtime.setdefault("websocket_clients", {}).pop(client_id, None)
                unregister_client(runtime["registry"], client_id)
            else:
                next_session_id = sorted(sessions)[-1]
                next_session = runtime.get("websocket_sessions", {}).get(next_session_id, {})
                next_subject = runtime.get("session_subjects", {}).get(next_session_id)
                if next_subject is not None:
                    runtime.setdefault("client_subjects", {})[client_id] = next_subject
                if isinstance(next_session, dict) and next_session.get("websocket") is not None:
                    runtime.setdefault("websocket_clients", {})[client_id] = next_session.get("websocket")
        clear_client_interests(runtime.setdefault("subscriptions", {}), str(session_id))
        persist_client_offline(runtime, config, str(session_id), client_id)
        record_audit(
            runtime,
            "websocket_client_disconnected",
            subject=subject if isinstance(subject, dict) else None,
            resource={"client_id": client_id, "session_id": str(session_id)},
            outcome="info",
        )
    runtime.setdefault("metrics", {}).setdefault("websocket_disconnected_total", 0)
    runtime["metrics"]["websocket_disconnected_total"] += 1
    runtime["metrics"]["websocket_sessions_active"] = len(runtime.get("websocket_sessions", {}))


async def handle_hello_frame(
    websocket: Any,
    frame: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    subject = authenticate_client_frame(frame, config, runtime)
    client_id = frame.get("client_id") or subject.get("metadata", {}).get("client_id")
    if not client_id:
        raise PermissionError("client_id is required")
    session_id = register_websocket_session(websocket, str(client_id), subject, runtime, config)
    details = {
        "client_id": str(client_id),
        "session_id": session_id,
        "subject_kind": subject.get("subject_kind"),
        "subject_ref": subject.get("subject_ref"),
        "roles": subject.get("roles", []),
        "auth_provider": subject.get("metadata", {}).get("auth_provider"),
    }
    session_token = subject.get("metadata", {}).get("session_token")
    if session_token:
        details["session_token"] = session_token
    return session_id, details


async def handle_subscribe_frame(
    client_id: str,
    frame: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    context = require_authenticated_context(client_id, runtime)
    subject = context["subject"]
    interests = frame.get("interests", [])
    if not isinstance(interests, list):
        raise ValueError("interests must be a list")
    ensure_subscription_interest_limit(interests, config)
    for interest in interests:
        if not isinstance(interest, dict):
            raise ValueError("each interest must be an object")
    topic_filters, errors = validate_client_interests_authorized(
        interests,
        subject,
        runtime.get("acl_rules", []),
        config,
    )
    if errors:
        runtime["metrics"].setdefault("acl_denied_total", 0)
        runtime["metrics"]["acl_denied_total"] += len(errors)
        raise PermissionError("; ".join(errors))
    subscription_ref = str(context.get("session_id") or context.get("client_id"))
    for interest in interests:
        set_client_interest(runtime["subscriptions"], subscription_ref, interest)
    return make_ack(
        "subscribe",
        frame.get("request_id"),
        {"count": len(interests), "topics": topic_filters, "subscription_ref": subscription_ref},
    )


async def handle_unsubscribe_frame(
    client_id: str,
    frame: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    del config
    context = require_authenticated_context(client_id, runtime)
    subscription_ref = str(context.get("session_id") or context.get("client_id"))
    clear_client_interests(runtime["subscriptions"], subscription_ref)
    return make_ack("unsubscribe", frame.get("request_id"), {"cleared": True, "subscription_ref": subscription_ref})


def record_publish_metrics(runtime: dict[str, Any], publish_result: dict[str, Any]) -> None:
    runtime.setdefault("metrics", {}).setdefault("mqtt_publish_success_total", 0)
    runtime["metrics"]["mqtt_publish_success_total"] += 1
    if publish_result.get("ack_waited"):
        runtime["metrics"].setdefault("mqtt_publish_ack_wait_total", 0)
        runtime["metrics"]["mqtt_publish_ack_wait_total"] += 1


def record_publish_failure(runtime: dict[str, Any], exc: Exception, topic: str) -> None:
    runtime.setdefault("metrics", {}).setdefault("mqtt_publish_failures_total", 0)
    runtime["metrics"]["mqtt_publish_failures_total"] += 1
    if "ACK timeout" in str(exc):
        runtime["metrics"].setdefault("mqtt_publish_ack_timeout_total", 0)
        runtime["metrics"]["mqtt_publish_ack_timeout_total"] += 1
    record_audit(
        runtime,
        "mqtt_publish_failed",
        resource={"topic": topic},
        outcome="error",
        details={"error": str(exc)},
    )


async def handle_command_frame(
    client_id: str,
    frame: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    context = require_authenticated_context(client_id, runtime)
    subject = context["subject"]
    logical_client_id = str(context["client_id"])
    session_id = context.get("session_id")
    command = frame.get("command", {})
    if not isinstance(command, dict):
        raise ValueError("command must be an object")
    worker_id = require_command_worker_allowed(command, runtime, config)
    topic = command_target_to_topic(command)
    allowed, reason = evaluate_acl(runtime.get("acl_rules", []), subject, "publish", topic)
    if not allowed:
        runtime["metrics"].setdefault("acl_denied_total", 0)
        runtime["metrics"]["acl_denied_total"] += 1
        raise PermissionError(reason)

    request_id = resolve_frame_request_id(frame, f"command-{logical_client_id}")
    envelope = make_envelope(
        "command",
        str(command.get("domain", "runtime")),
        {"kind": "client", "ref": logical_client_id},
        command.get("payload", {}),
        target={"kind": "worker", "ref": worker_id},
        request_id=request_id,
        correlation_id=request_id,
        idempotency_key=frame.get("idempotency_key"),
    )
    from product_proxy_gateway.mqtt_bridge import publish_envelope

    try:
        publish_result = publish_envelope(require_mqtt_client(runtime), topic, envelope, config)
        record_publish_metrics(runtime, publish_result)
    except RuntimeError as exc:
        record_publish_failure(runtime, exc, topic)
        raise
    maybe_record_pending_request(
        runtime,
        config,
        logical_client_id,
        request_id,
        worker_id,
        str(command.get("domain", "runtime")),
        "command",
        topic,
        str(envelope.get("envelope_id")),
        session_id=str(session_id) if session_id else None,
    )
    runtime["metrics"].setdefault("mqtt_messages_out_total", 0)
    runtime["metrics"]["mqtt_messages_out_total"] += 1
    return make_ack(
        "command",
        frame.get("request_id"),
        {
            "topic": topic,
            "worker_id": worker_id,
            "pending_reply": True,
            "client_id": logical_client_id,
            "session_id": session_id,
            "publish": publish_result,
        },
    )


async def handle_snapshot_frame(
    client_id: str,
    frame: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    context = require_authenticated_context(client_id, runtime)
    subject = context["subject"]
    logical_client_id = str(context["client_id"])
    session_id = context.get("session_id")
    worker_id = str(frame.get("worker_id", ""))
    snapshot_domain = str(frame.get("domain", "runtime"))
    if not worker_id:
        raise ValueError("snapshot frame requires worker_id")
    require_snapshot_worker_allowed(worker_id, runtime, config)

    topic = build_worker_command_topic(worker_id, "snapshot")
    allowed, reason = evaluate_acl(runtime.get("acl_rules", []), subject, "publish", topic)
    if not allowed:
        runtime["metrics"].setdefault("acl_denied_total", 0)
        runtime["metrics"]["acl_denied_total"] += 1
        raise PermissionError(reason)

    payload = {
        "snapshot_domain": snapshot_domain,
        "options": dict(frame.get("options", {}) or {}),
        "reply_to_client_id": logical_client_id,
        "reply_to_session_id": session_id,
    }
    request_id = resolve_frame_request_id(frame, f"snapshot-{logical_client_id}")
    envelope = make_envelope(
        "command",
        "snapshot",
        {"kind": "client", "ref": logical_client_id},
        payload,
        target={"kind": "worker", "ref": worker_id},
        request_id=request_id,
        correlation_id=request_id,
        idempotency_key=frame.get("idempotency_key"),
    )
    from product_proxy_gateway.mqtt_bridge import publish_envelope

    try:
        publish_result = publish_envelope(require_mqtt_client(runtime), topic, envelope, config)
        record_publish_metrics(runtime, publish_result)
    except RuntimeError as exc:
        record_publish_failure(runtime, exc, topic)
        raise
    maybe_record_pending_request(
        runtime,
        config,
        logical_client_id,
        request_id,
        worker_id,
        snapshot_domain,
        "snapshot",
        topic,
        str(envelope.get("envelope_id")),
        session_id=str(session_id) if session_id else None,
    )
    runtime["metrics"].setdefault("mqtt_messages_out_total", 0)
    runtime["metrics"]["mqtt_messages_out_total"] += 1
    return make_ack(
        "snapshot",
        frame.get("request_id"),
        {
            "topic": topic,
            "worker_id": worker_id,
            "pending_reply": True,
            "client_id": logical_client_id,
            "session_id": session_id,
            "publish": publish_result,
        },
    )


async def dispatch_authenticated_frame(
    client_id: str,
    frame: dict[str, Any],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    frame_type = frame.get("type")
    if frame_type == "ping":
        return make_pong(frame.get("request_id"))
    if frame_type == "subscribe":
        return await handle_subscribe_frame(client_id, frame, runtime, config)
    if frame_type == "unsubscribe":
        return await handle_unsubscribe_frame(client_id, frame, runtime, config)
    if frame_type == "command":
        return await handle_command_frame(client_id, frame, runtime, config)
    if frame_type == "snapshot":
        return await handle_snapshot_frame(client_id, frame, runtime, config)
    raise ValueError(f"Unsupported frame type: {frame_type}")


async def handle_client_connection(websocket: Any, config: dict[str, Any], runtime: dict[str, Any]) -> None:
    client_ref: str | None = None
    frame: dict[str, Any] | None = None
    try:
        async for frame_text in websocket:
            try:
                validate_websocket_frame_size(str(frame_text), config)
                frame = parse_client_frame(frame_text)
                if frame.get("type") == "hello":
                    client_ref, details = await handle_hello_frame(websocket, frame, runtime, config)
                    await send_server_frame(websocket, make_ack("hello", frame.get("request_id"), details))
                    continue
                if client_ref is None:
                    raise PermissionError("First frame must be authenticated hello")
                response = await dispatch_authenticated_frame(client_ref, frame, runtime, config)
                await send_server_frame(websocket, response)
            except (PermissionError, RuntimeError, ValueError) as exc:
                await send_server_frame(websocket, make_error(str(exc), get_request_id(frame)))
    finally:
        if client_ref is not None:
            unregister_websocket_session(client_ref, runtime, config)


def get_websocket_send_timeout_seconds(runtime: dict[str, Any]) -> float:
    config = runtime.get("config", {})
    try:
        return float(config.get("websocket", {}).get("client_send_timeout_seconds", 2.0))
    except (TypeError, ValueError):
        return 2.0


def resolve_delivery_websocket(delivery: dict[str, Any], runtime: dict[str, Any]) -> Any:
    session_id = delivery.get("session_id")
    if session_id:
        session = runtime.get("websocket_sessions", {}).get(str(session_id))
        if isinstance(session, dict) and session.get("websocket") is not None:
            return session.get("websocket")
    client_ref = str(delivery.get("client_id", ""))
    session = runtime.get("websocket_sessions", {}).get(client_ref)
    if isinstance(session, dict) and session.get("websocket") is not None:
        return session.get("websocket")
    return runtime.get("websocket_clients", {}).get(client_ref)


async def deliver_single_delivery(topic: str, envelope: dict[str, Any], delivery: dict[str, Any], runtime: dict[str, Any]) -> int:
    if not bool(delivery.get("deliver", False)):
        return 0
    client_ref = str(delivery.get("client_id", ""))
    websocket = resolve_delivery_websocket(delivery, runtime)
    if websocket is None:
        return 0
    try:
        timeout_seconds = get_websocket_send_timeout_seconds(runtime)
        if timeout_seconds > 0:
            await asyncio.wait_for(send_server_frame(websocket, make_mqtt_delivery_frame(topic, envelope)), timeout_seconds)
        else:
            await send_server_frame(websocket, make_mqtt_delivery_frame(topic, envelope))
        runtime["metrics"].setdefault("websocket_messages_out_total", 0)
        runtime["metrics"].setdefault("websocket_messages_delivered_total", 0)
        runtime["metrics"]["websocket_messages_out_total"] += 1
        runtime["metrics"]["websocket_messages_delivered_total"] += 1
        return 1
    except asyncio.TimeoutError:
        runtime["metrics"].setdefault("websocket_delivery_errors_total", 0)
        runtime["metrics"].setdefault("websocket_slow_client_timeouts_total", 0)
        runtime["metrics"]["websocket_delivery_errors_total"] += 1
        runtime["metrics"]["websocket_slow_client_timeouts_total"] += 1
        LOGGER.warning("Timed out delivering MQTT event to websocket client_ref=%s", client_ref)
        return 0
    except Exception as exc:
        runtime["metrics"].setdefault("websocket_delivery_errors_total", 0)
        runtime["metrics"]["websocket_delivery_errors_total"] += 1
        LOGGER.warning("Failed to deliver MQTT event to websocket client_ref=%s: %s", client_ref, exc)
        return 0


async def deliver_outbound_entry(entry: dict[str, Any], runtime: dict[str, Any]) -> int:
    topic = str(entry.get("topic", ""))
    envelope = entry.get("envelope", {})
    deliveries = entry.get("deliveries", [])
    tasks: list[asyncio.Task[int]] = []
    for delivery in deliveries:
        if not bool(delivery.get("deliver", False)):
            continue
        tasks.append(asyncio.create_task(deliver_single_delivery(topic, envelope, delivery, runtime)))
    if not tasks:
        return 0
    results = await asyncio.gather(*tasks, return_exceptions=True)
    delivered = 0
    for result in results:
        if isinstance(result, int):
            delivered += result
        else:
            runtime["metrics"].setdefault("websocket_delivery_errors_total", 0)
            runtime["metrics"]["websocket_delivery_errors_total"] += 1
    return delivered


async def dispatch_mqtt_delivery_item(entry: dict[str, Any], runtime: dict[str, Any]) -> int:
    return await deliver_outbound_entry(entry, runtime)


def pop_outbound_queue_item(queue: Any) -> Any:
    if hasattr(queue, "popleft"):
        return queue.popleft()
    return queue.pop(0)


async def flush_outbound_websocket_queue_once(runtime: dict[str, Any], config: dict[str, Any]) -> int:
    del config
    delivered = 0
    queue = runtime.setdefault("outbound_websocket_queue", [])
    while queue:
        entry = pop_outbound_queue_item(queue)
        delivered += await deliver_outbound_entry(entry, runtime)
    runtime["metrics"]["websocket_outbound_queue_depth"] = len(queue)
    return delivered


async def flush_outbound_websocket_queue(runtime: dict[str, Any]) -> int:
    return await flush_outbound_websocket_queue_once(runtime, runtime.get("config", {}))


async def run_outbound_delivery_loop(runtime: dict[str, Any], config: dict[str, Any]) -> None:
    interval = float(config.get("websocket", {}).get("outbound_drain_interval_seconds", 0.02))
    while True:
        await flush_outbound_websocket_queue_once(runtime, config)
        await asyncio.sleep(interval)


async def drain_outbound_websocket_queue(config: dict[str, Any], runtime: dict[str, Any]) -> None:
    await run_outbound_delivery_loop(runtime, config)


async def run_websocket_server(config: dict[str, Any], runtime: dict[str, Any]) -> None:
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("websockets is required for WebSocket support") from exc

    ws_config = config.get("websocket", {})
    host = ws_config.get("host", "127.0.0.1")
    port = int(ws_config.get("port", 8765))
    max_size = int(ws_config.get("max_frame_bytes", 1048576))
    handler = partial(handle_client_connection, config=config, runtime=runtime)

    LOGGER.info("Starting WebSocket gateway on %s:%s", host, port)
    server = await websockets.serve(handler, host, port, max_size=max_size)
    await server.wait_closed()
