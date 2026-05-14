from __future__ import annotations

import json
import shutil
import socket
import ssl
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TLS_VERSION_MAP: dict[str, Any] = {
    "tls": ssl.PROTOCOL_TLS_CLIENT,
    "tls_client": ssl.PROTOCOL_TLS_CLIENT,
    "tlsv1_2": ssl.PROTOCOL_TLS_CLIENT,
    "tls1_2": ssl.PROTOCOL_TLS_CLIENT,
    "tlsv1_3": ssl.PROTOCOL_TLS_CLIENT,
    "tls1_3": ssl.PROTOCOL_TLS_CLIENT,
}

OPTIONAL_TLS_CONFIG_KEYS = [
    "ca_cert_file",
    "client_cert_file",
    "client_key_file",
    "client_key_password",
    "ciphers",
]

OPTIONAL_TLS_SET_ARGUMENT_KEYS = {
    "certfile",
    "keyfile",
    "ciphers",
    "keyfile_password",
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_optional_tls_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if stripped.lower() in {"none", "null", "nil"}:
            return None
        return stripped
    return value


def normalize_mqtt_tls_config_values(tls_config: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(tls_config)
    for key in OPTIONAL_TLS_CONFIG_KEYS:
        normalized[key] = normalize_optional_tls_value(normalized.get(key))
    return normalized


def normalize_tls_set_arguments(tls_args: dict[str, Any]) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    for key, value in tls_args.items():
        normalized_value = normalize_optional_tls_value(value)
        if key in OPTIONAL_TLS_SET_ARGUMENT_KEYS and normalized_value is None:
            continue
        normalized[key] = normalized_value
    return normalized


def is_mqtt_tls_enabled(config: dict[str, Any]) -> bool:
    mqtt_config = config.get("mqtt", {})
    tls_config = mqtt_config.get("tls", {}) or {}
    transport_security = str(
        mqtt_config.get("transport_security", mqtt_config.get("transport", mqtt_config.get("scheme", "")))
    ).lower()
    if transport_security in {"mqtts", "tls", "ssl"}:
        return True
    return bool(tls_config.get("enabled", False))


def get_mqtt_tls_config(config: dict[str, Any]) -> dict[str, Any]:
    mqtt_config = config.get("mqtt", {})
    raw_tls_config = mqtt_config.get("tls", {}) or {}
    tls_config = dict(raw_tls_config) if isinstance(raw_tls_config, dict) else {}
    tls_config.setdefault("enabled", False)
    tls_config.setdefault("verify_server_certificate", tls_config.get("verify_server_cert", True))
    tls_config.setdefault("check_hostname", tls_config.get("verify_hostname", True))
    tls_config.setdefault("allow_insecure", tls_config.get("insecure_skip_verify", False))
    tls_config.setdefault("ca_cert_file", tls_config.get("ca_file") or tls_config.get("ca_cert_path"))
    tls_config.setdefault("client_cert_file", tls_config.get("client_cert_path"))
    tls_config.setdefault("client_key_file", tls_config.get("client_key_path"))
    tls_config.setdefault("client_key_password", None)
    tls_config.setdefault("tls_version", "tls_client")
    tls_config.setdefault("ciphers", None)
    return normalize_mqtt_tls_config_values(tls_config)


def resolve_path(path_value: Any) -> str | None:
    normalized = normalize_optional_tls_value(path_value)
    if normalized is None:
        return None
    return str(Path(str(normalized)).expanduser().resolve())


def require_existing_file(path_value: Any, field_name: str) -> str:
    resolved_value = resolve_path(path_value)
    if not resolved_value:
        raise ValueError(f"MQTTS TLS field is required: {field_name}")
    path = Path(resolved_value)
    if not path.exists() or not path.is_file():
        raise ValueError(f"MQTTS TLS file does not exist for {field_name}: {path}")
    return str(path)


def resolve_optional_existing_file(path_value: Any, field_name: str) -> str | None:
    if normalize_optional_tls_value(path_value) is None:
        return None
    return require_existing_file(path_value, field_name)


def resolve_tls_version(tls_version_name: Any) -> Any:
    key = str(tls_version_name or "tls_client").strip().lower().replace("-", "_").replace(".", "_")
    return TLS_VERSION_MAP.get(key, ssl.PROTOCOL_TLS_CLIENT)


def validate_mqtt_tls_config(config: dict[str, Any]) -> dict[str, Any]:
    tls_config = get_mqtt_tls_config(config)
    if not is_mqtt_tls_enabled(config):
        tls_config["enabled"] = False
        return tls_config

    tls_config["enabled"] = True
    verify_server = bool(tls_config.get("verify_server_certificate", True))
    allow_insecure = bool(tls_config.get("allow_insecure", False))

    import_config = tls_config.get("broker_certificate_import", {})
    pending_import = False
    if isinstance(import_config, dict) and import_config.get("enabled", False):
        pending_import = bool(import_config.get("source_path") or import_config.get("fetch_from_server", False))

    if verify_server and not allow_insecure:
        try:
            tls_config["ca_cert_file"] = require_existing_file(tls_config.get("ca_cert_file"), "mqtt.tls.ca_cert_file")
        except ValueError:
            if not pending_import:
                raise
            tls_config["ca_cert_file"] = resolve_path(tls_config.get("ca_cert_file"))
    else:
        tls_config["ca_cert_file"] = resolve_optional_existing_file(tls_config.get("ca_cert_file"), "mqtt.tls.ca_cert_file")

    tls_config["client_cert_file"] = resolve_optional_existing_file(
        tls_config.get("client_cert_file"),
        "mqtt.tls.client_cert_file",
    )
    tls_config["client_key_file"] = resolve_optional_existing_file(
        tls_config.get("client_key_file"),
        "mqtt.tls.client_key_file",
    )

    if tls_config.get("client_cert_file") and not tls_config.get("client_key_file"):
        raise ValueError("mqtt.tls.client_key_file is required when client_cert_file is configured")
    if tls_config.get("client_key_file") and not tls_config.get("client_cert_file"):
        raise ValueError("mqtt.tls.client_cert_file is required when client_key_file is configured")

    tls_config["cert_reqs"] = ssl.CERT_REQUIRED if verify_server and not allow_insecure else ssl.CERT_NONE
    tls_config["tls_version_resolved"] = resolve_tls_version(tls_config.get("tls_version"))
    return tls_config


def build_tls_set_arguments(config: dict[str, Any]) -> dict[str, Any]:
    tls_config = validate_mqtt_tls_config(config)
    if not tls_config.get("enabled", False):
        return {}
    return normalize_tls_set_arguments(
        {
            "ca_certs": tls_config.get("ca_cert_file"),
            "certfile": tls_config.get("client_cert_file"),
            "keyfile": tls_config.get("client_key_file"),
            "cert_reqs": tls_config.get("cert_reqs", ssl.CERT_REQUIRED),
            "tls_version": tls_config.get("tls_version_resolved", ssl.PROTOCOL_TLS_CLIENT),
            "ciphers": tls_config.get("ciphers"),
            "keyfile_password": tls_config.get("client_key_password"),
        }
    )


def get_default_mqtt_port(config: dict[str, Any]) -> int:
    mqtt_config = config.get("mqtt", {})
    if is_mqtt_tls_enabled(config):
        return int(mqtt_config.get("secure_port") or mqtt_config.get("port") or 8883)
    if mqtt_config.get("port") is not None:
        return int(mqtt_config.get("port"))
    return 1883


def validate_pem_certificate_text(text: str) -> list[str]:
    errors: list[str] = []
    if "-----BEGIN CERTIFICATE-----" not in str(text):
        errors.append("PEM certificate begin marker missing")
    if "-----END CERTIFICATE-----" not in str(text):
        errors.append("PEM certificate end marker missing")
    return errors


def write_certificate_manifest(target_path: Path) -> Path:
    manifest = {
        "certificate_path": str(target_path),
        "imported_at": utc_now_iso(),
    }
    manifest_path = target_path.with_suffix(target_path.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path


def fetch_server_certificate_pem(host: str, port: int, server_name: str | None = None, timeout: float = 10.0) -> str:
    context = ssl.create_default_context()
    connection = socket.create_connection((host, int(port)), timeout=timeout)
    try:
        tls_connection = context.wrap_socket(connection, server_hostname=server_name or host)
        try:
            der_cert = tls_connection.getpeercert(binary_form=True)
            if not der_cert:
                raise ValueError("Broker did not provide a TLS certificate")
            return ssl.DER_cert_to_PEM_cert(der_cert)
        finally:
            tls_connection.close()
    finally:
        try:
            connection.close()
        except OSError:
            pass


def fetch_broker_certificate_pem(host: str, port: int = 8883, server_name: str | None = None, timeout: float = 10.0) -> str:
    return fetch_server_certificate_pem(host, port, server_name, timeout)


def import_broker_certificate_from_pem(pem_text: str, destination: str | Path) -> str:
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized = str(pem_text).strip() + "\n"
    errors = validate_pem_certificate_text(normalized)
    if errors:
        raise ValueError("Imported broker certificate must be PEM encoded: " + "; ".join(errors))
    target.write_text(normalized, encoding="utf-8")
    write_certificate_manifest(target)
    return str(target)


def import_broker_certificate_from_file(source: str | Path, destination: str | Path) -> str:
    source_path = Path(source).expanduser().resolve()
    if not source_path.exists() or not source_path.is_file():
        raise ValueError(f"Source certificate file does not exist: {source_path}")
    pem_text = source_path.read_text(encoding="utf-8")
    errors = validate_pem_certificate_text(pem_text)
    if errors:
        raise ValueError("Imported broker certificate must be PEM encoded: " + "; ".join(errors))
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, target)
    write_certificate_manifest(target)
    return str(target)


def prepare_broker_certificate_import(config: dict[str, Any]) -> dict[str, Any]:
    tls_config = get_mqtt_tls_config(config)
    import_config = tls_config.get("broker_certificate_import", {})
    if not isinstance(import_config, dict) or not import_config.get("enabled", False):
        return {"imported": False}
    import_dir = Path(str(import_config.get("import_dir", "certs/brokers"))).expanduser().resolve()
    alias = str(import_config.get("alias", "broker_ca"))
    source_path = import_config.get("source_path")
    target = import_dir / (alias if alias.endswith(".pem") else alias + ".pem")
    if source_path:
        target_path = import_broker_certificate_from_file(source_path, target)
        tls_config["ca_cert_file"] = target_path
        config.setdefault("mqtt", {}).setdefault("tls", {})["ca_cert_file"] = target_path
        return {"imported": True, "mode": "file", "target_path": target_path}
    if import_config.get("fetch_from_server", False):
        host = str(import_config.get("host") or config.get("mqtt", {}).get("host", "127.0.0.1"))
        port = int(import_config.get("port") or config.get("mqtt", {}).get("port", 8883))
        server_name = import_config.get("server_name") or import_config.get("server_hostname") or host
        pem_text = fetch_server_certificate_pem(host, port, str(server_name), float(import_config.get("timeout", 10.0)))
        target_path = import_broker_certificate_from_pem(pem_text, target)
        tls_config["ca_cert_file"] = target_path
        config.setdefault("mqtt", {}).setdefault("tls", {})["ca_cert_file"] = target_path
        return {"imported": True, "mode": "server_fetch", "target_path": target_path}
    return {"imported": False, "reason": "no source configured"}


def configure_mqtt_client_tls(client: Any, config: dict[str, Any]) -> bool:
    if not is_mqtt_tls_enabled(config):
        return False
    prepare_broker_certificate_import(config)
    tls_config = get_mqtt_tls_config(config)
    tls_args = normalize_tls_set_arguments(build_tls_set_arguments(config))
    client.tls_set(**tls_args)
    allow_insecure = bool(tls_config.get("allow_insecure", False))
    check_hostname = bool(tls_config.get("check_hostname", True))
    if hasattr(client, "tls_insecure_set"):
        client.tls_insecure_set(bool(allow_insecure or not check_hostname))
    return True
