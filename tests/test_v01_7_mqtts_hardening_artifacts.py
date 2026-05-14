from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_text(relative_path: str) -> str:
    return (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")


def test_v01_7_emqx_compose_has_hostname_version_pin_and_health_fallback():
    text = read_text("docker/mqtt/docker-compose.emqx.yml")
    assert "emqx/emqx:6.0.0" in text
    assert "hostname: ${EMQX_HOSTNAME:-mqtt01}" in text
    assert "aliases:" in text
    assert "/opt/emqx/etc/healthcheck.sh" in text
    health_text = read_text("docker/mqtt/emqx/healthcheck.sh")
    assert "http://127.0.0.1:18083/status" in health_text


def test_v01_7_proxy_mqtts_config_uses_null_ciphers():
    config = yaml.safe_load(read_text("docker/proxy/config/proxy_config.pn01.mqtts.yaml"))
    assert config["mqtt"]["transport_security"] == "mqtts"
    assert config["mqtt"]["tls"]["ciphers"] is None


def test_v01_7_certificate_generator_sets_server_key_container_readable():
    text = read_text("docker/mqtt/scripts/generate-emqx-self-signed-certs.sh")
    assert '"${OUT_DIR}/server.key"' in text and 'chmod 644' in text
    assert 'chmod 600 "${OUT_DIR}/ca.key"' in text


def test_v01_7_installers_include_mqtts_preflight():
    proxy_text = read_text("installers/install_proxy_server.sh")
    worker_text = read_text("installers/install_worker_test_system.sh")
    mqtt_text = read_text("installers/install_mqtt_server.sh")
    assert "verify_mqtts_endpoint" in proxy_text
    assert "verify_mqtts_endpoint" in worker_text
    assert "wait_for_mqtts_endpoint" in mqtt_text


def test_v01_7_contract_registry_contains_p17_inside_contracts():
    registry = yaml.safe_load(read_text("contracts/contract_registry_proxy.yaml"))
    contracts = registry["contract_registry"]["contracts"]
    assert "P17" in contracts
    assert contracts["P17"]["introduced_in"] == "v01.7"
