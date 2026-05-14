from pathlib import Path
from types import SimpleNamespace

import yaml

from product_proxy_gateway.config_loader import load_config
from product_proxy_gateway.mqtt_tls import build_tls_set_arguments, configure_mqtt_client_tls

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def make_fake_mqtt_client() -> SimpleNamespace:
    calls = {"tls_set": None, "tls_insecure_set": None}

    def tls_set(**kwargs):
        calls["tls_set"] = kwargs

    def tls_insecure_set(value):
        calls["tls_insecure_set"] = value

    return SimpleNamespace(tls_set=tls_set, tls_insecure_set=tls_insecure_set, calls=calls)


def test_v01_7_proxy_mqtts_configs_use_null_ciphers() -> None:
    paths = [
        PROJECT_ROOT / "config/proxy_config.yaml",
        PROJECT_ROOT / "config/proxy_config.mqtts.example.yaml",
        PROJECT_ROOT / "docker/proxy/config/proxy_config.pn01.yaml",
        PROJECT_ROOT / "docker/proxy/config/proxy_config.pn01.mqtts.yaml",
    ]
    for path in paths:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert config["mqtt"]["tls"]["ciphers"] is None


def test_v01_7_empty_cipher_is_not_passed_to_paho(tmp_path) -> None:
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    config = {
        "mqtt": {
            "transport_security": "mqtts",
            "tls": {
                "enabled": True,
                "verify_server_certificate": True,
                "check_hostname": True,
                "ca_cert_file": str(ca_file),
                "ciphers": "",
            },
        }
    }
    arguments = build_tls_set_arguments(config)
    assert "ciphers" not in arguments
    client = make_fake_mqtt_client()
    assert configure_mqtt_client_tls(client, config) is True
    assert "ciphers" not in client.calls["tls_set"]


def test_v01_7_emqx_compose_has_hostname_healthcheck_and_pinned_image() -> None:
    compose_text = (PROJECT_ROOT / "docker/mqtt/docker-compose.emqx.yml").read_text(encoding="utf-8")
    assert "emqx/emqx:latest" not in compose_text
    assert "hostname: ${EMQX_HOSTNAME:-mqtt01}" in compose_text
    assert "healthcheck.sh" in compose_text
    assert "EMQX_NODE__NAME" in compose_text


def test_v01_7_certificate_generator_sets_server_key_readable() -> None:
    script_text = (PROJECT_ROOT / "docker/mqtt/scripts/generate-emqx-self-signed-certs.sh").read_text(encoding="utf-8")
    assert '"${OUT_DIR}/server.key"' in script_text and 'chmod 644' in script_text
    assert 'chmod 600 "${OUT_DIR}/ca.key"' in script_text


def test_v01_7_contract_registry_contains_p17() -> None:
    registry = yaml.safe_load((PROJECT_ROOT / "contracts/contract_registry_proxy.yaml").read_text(encoding="utf-8"))
    assert registry["contract_registry"]["contracts"]["P17"]["status"] == "active"


def test_v01_7_loads_pn01_mqtts_config_with_null_cipher() -> None:
    config = load_config(PROJECT_ROOT / "docker/proxy/config/proxy_config.pn01.mqtts.yaml")
    assert config["mqtt"]["tls"]["ciphers"] is None
