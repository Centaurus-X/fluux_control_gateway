from __future__ import annotations

import json
import socket
import ssl
from pathlib import Path
from typing import Any

from product_proxy_gateway.identity import utc_now_iso

PEM_BEGIN = "-----BEGIN CERTIFICATE-----"
PEM_END = "-----END CERTIFICATE-----"


def normalize_certificate_name(name: str) -> str:
    text = str(name or "broker_ca").strip().lower()
    safe_chars: list[str] = []
    last_was_separator = False
    for char in text:
        if char.isalnum():
            safe_chars.append(char)
            last_was_separator = False
            continue
        if not last_was_separator:
            safe_chars.append("_")
            last_was_separator = True
    normalized = "".join(safe_chars).strip("_")
    if not normalized:
        normalized = "broker_ca"
    if not normalized.endswith(".pem"):
        normalized = normalized + ".pem"
    return normalized


def normalize_certificate_alias(alias: str) -> str:
    return normalize_certificate_name(alias)


def validate_pem_certificate_text(pem_text: str) -> list[str]:
    errors: list[str] = []
    text = str(pem_text or "")
    if PEM_BEGIN not in text:
        errors.append("missing PEM certificate begin marker")
    if PEM_END not in text:
        errors.append("missing PEM certificate end marker")
    begin_index = text.find(PEM_BEGIN)
    end_index = text.find(PEM_END)
    if begin_index >= 0 and end_index >= 0 and end_index <= begin_index:
        errors.append("PEM certificate markers are not ordered")
    return errors


def resolve_import_target(import_dir: str | Path, alias: str) -> Path:
    base_dir = Path(import_dir).expanduser().resolve()
    filename = normalize_certificate_name(alias)
    return base_dir / filename


def write_certificate_manifest(target: Path, record: dict[str, Any]) -> Path:
    manifest_path = target.with_suffix(target.suffix + ".manifest.json")
    manifest = dict(record)
    manifest.setdefault("created_at", utc_now_iso())
    manifest.setdefault("certificate_path", str(target))
    manifest.setdefault("manifest_path", str(manifest_path))
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path


def write_certificate(destination: str | Path, pem_text: str, overwrite: bool = False) -> dict[str, Any]:
    target = Path(destination).expanduser().resolve()
    if target.exists() and not overwrite:
        raise FileExistsError(f"Certificate target already exists: {target}")
    errors = validate_pem_certificate_text(pem_text)
    if errors:
        raise ValueError("Invalid PEM certificate: " + "; ".join(errors))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(str(pem_text).strip() + "\n", encoding="utf-8")
    record = {
        "mode": "write_certificate",
        "certificate_name": target.name,
        "certificate_path": str(target),
    }
    manifest_path = write_certificate_manifest(target, record)
    record["manifest_path"] = str(manifest_path)
    return record


def import_certificate_file(source: str | Path, import_dir: str | Path, alias: str) -> Path:
    source_path = Path(source).expanduser().resolve()
    if not source_path.exists() or not source_path.is_file():
        raise ValueError(f"Source certificate file does not exist: {source_path}")
    target = resolve_import_target(import_dir, alias)
    pem_text = source_path.read_text(encoding="utf-8")
    record = write_certificate(target, pem_text, True)
    write_certificate_manifest(
        target,
        {
            "mode": "file",
            "source_path": str(source_path),
            "alias": alias,
            "certificate_name": target.name,
            "certificate_path": str(target),
            "previous_manifest_path": record.get("manifest_path"),
        },
    )
    return target


def fetch_broker_certificate_pem(
    host: str,
    port: int = 8883,
    server_name: str | None = None,
    timeout: float = 10.0,
) -> str:
    context = ssl.create_default_context()
    raw_connection = socket.create_connection((host, int(port)), timeout=float(timeout))
    try:
        tls_connection = context.wrap_socket(raw_connection, server_hostname=server_name or host)
        try:
            der_certificate = tls_connection.getpeercert(binary_form=True)
            if not der_certificate:
                raise ValueError("Broker did not provide a TLS certificate")
            return ssl.DER_cert_to_PEM_cert(der_certificate)
        finally:
            tls_connection.close()
    finally:
        try:
            raw_connection.close()
        except OSError:
            pass


def import_certificate_from_server(
    host: str,
    port: int,
    import_dir: str | Path,
    alias: str,
    server_name: str | None = None,
    timeout: float = 10.0,
) -> Path:
    pem_text = fetch_broker_certificate_pem(host, int(port), server_name or host, float(timeout))
    target = resolve_import_target(import_dir, alias)
    record = write_certificate(target, pem_text, True)
    write_certificate_manifest(
        target,
        {
            "mode": "server_fetch",
            "host": host,
            "port": int(port),
            "server_name": server_name or host,
            "alias": alias,
            "certificate_name": target.name,
            "certificate_path": str(target),
            "previous_manifest_path": record.get("manifest_path"),
        },
    )
    return target


def import_certificate_from_server_config(import_config: dict[str, Any]) -> Path:
    return import_certificate_from_server(
        str(import_config.get("host", "127.0.0.1")),
        int(import_config.get("port", 8883)),
        import_config.get("import_dir", "certs/brokers"),
        str(import_config.get("alias", "broker_ca")),
        import_config.get("server_name"),
        float(import_config.get("timeout", 10.0)),
    )
