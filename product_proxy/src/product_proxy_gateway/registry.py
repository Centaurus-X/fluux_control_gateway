from __future__ import annotations

from typing import Any

from product_proxy_gateway.identity import utc_now_iso


def create_registry_state(config: dict[str, Any] | None = None) -> dict[str, Any]:
    active_config = config or {}
    known_workers = active_config.get("registry", {}).get("known_worker_ids", [])
    return {
        "clients": {},
        "workers": {str(worker_id): {"worker_id": str(worker_id), "known": True} for worker_id in known_workers},
        "proxies": {},
        "masters": {},
        "presence": {},
    }


def register_proxy(registry: dict[str, Any], proxy_id: str, metadata: dict[str, Any] | None = None) -> None:
    registry["proxies"][proxy_id] = {
        "proxy_id": proxy_id,
        "metadata": dict(metadata or {}),
        "registered_at": utc_now_iso(),
        "last_seen_at": utc_now_iso(),
    }


def register_client(
    registry: dict[str, Any],
    client_id: str,
    subject: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> None:
    registry["clients"][client_id] = {
        "client_id": client_id,
        "subject": dict(subject),
        "metadata": dict(metadata or {}),
        "registered_at": utc_now_iso(),
        "last_seen_at": utc_now_iso(),
    }


def unregister_client(registry: dict[str, Any], client_id: str) -> None:
    registry["clients"].pop(client_id, None)


def upsert_worker(
    registry: dict[str, Any],
    worker_id: str,
    presence: dict[str, Any] | None = None,
    known: bool | None = None,
) -> None:
    existing = dict(registry["workers"].get(worker_id, {}))
    existing["worker_id"] = worker_id
    existing["last_seen_at"] = utc_now_iso()
    if known is not None:
        existing["known"] = bool(known)
    if presence is not None:
        existing["presence"] = dict(presence)
    registry["workers"][worker_id] = existing


def is_known_worker(registry: dict[str, Any], worker_id: str) -> bool:
    worker = registry.get("workers", {}).get(str(worker_id))
    if not isinstance(worker, dict):
        return False
    return bool(worker.get("known", False))


def is_worker_allowed(registry: dict[str, Any], worker_id: str, mode: str = "only_known") -> bool:
    normalized_worker_id = str(worker_id)
    if mode == "allow_unknown":
        return True
    if mode == "learn_unknown":
        if normalized_worker_id not in registry.get("workers", {}):
            upsert_worker(registry, normalized_worker_id, known=False)
        return True
    return is_known_worker(registry, normalized_worker_id)


def require_worker_allowed(registry: dict[str, Any], worker_id: str, mode: str = "only_known") -> None:
    if not is_worker_allowed(registry, worker_id, mode):
        raise PermissionError(f"unknown worker_id rejected: {worker_id}")


def get_unknown_worker_mode(config: dict[str, Any]) -> str:
    return str(config.get("registry", {}).get("unknown_worker_mode", "only_known"))


def register_master(registry: dict[str, Any], master_id: str, metadata: dict[str, Any] | None = None) -> None:
    registry["masters"][master_id] = {
        "master_id": master_id,
        "metadata": dict(metadata or {}),
        "registered_at": utc_now_iso(),
        "last_seen_at": utc_now_iso(),
    }
