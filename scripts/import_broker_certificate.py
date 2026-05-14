#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

from product_proxy_gateway.broker_cert_import import (
    import_certificate_file,
    import_certificate_from_server,
    normalize_certificate_name,
    write_certificate,
)
from product_proxy_gateway.mqtt_tls import fetch_server_certificate_pem


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import an MQTT/MQTTS broker TLS certificate")
    parser.add_argument("--host", default="", help="Broker host for online TLS certificate import")
    parser.add_argument("--port", type=int, default=8883, help="Broker TLS/MQTTS port")
    parser.add_argument("--server-name", default="", help="Optional SNI server name")
    parser.add_argument("--source-file", default="", help="Local PEM certificate file to import")
    parser.add_argument("--source", default="", help="Alias for --source-file")
    parser.add_argument("--out", default="", help="Direct target PEM path, for example certs/brokers/emqx-root-ca.pem")
    parser.add_argument("--alias", default="broker_ca", help="Target alias when --out is not used")
    parser.add_argument("--broker-profile", default="emqx", help="Profile folder below certificate store when --out is not used")
    parser.add_argument("--store-dir", default="certs/brokers")
    parser.add_argument("--filename", default="", help="Target file name when --out is not used")
    parser.add_argument("--timeout", type=float, default=10.0)
    return parser.parse_args(argv)


def resolve_target_path(args: argparse.Namespace) -> Path:
    if args.out:
        target = Path(args.out).expanduser()
        if target.is_absolute():
            return target.resolve()
        return (PROJECT_ROOT / target).resolve()
    filename = args.filename or normalize_certificate_name(args.alias)
    return (PROJECT_ROOT / args.store_dir / args.broker_profile / filename).resolve()


def import_direct_to_target(pem_text: str, target_path: Path, mode: str) -> dict[str, Any]:
    manifest = write_certificate(target_path, pem_text, True)
    return {"status": "ok", "mode": mode, "target_path": str(manifest["certificate_path"])}


def import_from_args(args: argparse.Namespace) -> dict[str, Any]:
    source_file = args.source_file or args.source
    if args.out:
        target_path = resolve_target_path(args)
        if source_file:
            pem_text = Path(source_file).expanduser().resolve().read_text(encoding="utf-8")
            return import_direct_to_target(pem_text, target_path, "file")
        if not args.host:
            raise ValueError("Either --source-file/--source or --host is required")
        server_name = str(args.server_name or args.host)
        pem_text = fetch_server_certificate_pem(str(args.host), int(args.port), server_name, float(args.timeout))
        result = import_direct_to_target(pem_text, target_path, "server_fetch")
        result.update({"host": str(args.host), "port": int(args.port), "server_name": server_name})
        return result

    if source_file:
        target = import_certificate_file(source_file, PROJECT_ROOT / args.store_dir / args.broker_profile, args.alias)
        return {"status": "ok", "mode": "file", "target_path": str(target)}
    if args.host:
        target = import_certificate_from_server(
            str(args.host),
            int(args.port),
            PROJECT_ROOT / args.store_dir / args.broker_profile,
            args.alias,
            args.server_name or None,
            float(args.timeout),
        )
        return {"status": "ok", "mode": "server_fetch", "target_path": str(target)}
    raise ValueError("Either --source-file/--source or --host is required")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = import_from_args(args)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
