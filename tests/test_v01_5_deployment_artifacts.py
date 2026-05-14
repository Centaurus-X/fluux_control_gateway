from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_v01_7_docker_artifacts_exist():
    required = [
        "docker/mqtt/docker-compose.emqx.yml",
        "docker/mqtt/docker-compose.hivemq.yml",
        "docker/mqtt/emqx/emqx.conf",
        "docker/postgres/docker-compose.postgres-local.yml",
        "docker/proxy/Dockerfile",
        "docker/proxy/docker-compose.proxy-pn01.yml",
        "docker/proxy/docker-compose.proxy-pn01.mqtts.yml",
        "docker/proxy/config/proxy_config.pn01.yaml",
        "docker/proxy/config/proxy_config.pn01.mqtts.yaml",
        "documentation/operations/PRODUCTION_INSTALLER_GUIDE_V01_8_7.md",
        "documentation/operations/AUTOMATED_TEST_ENGINE_V01_8_7.md",
        "contracts/P15_PROXY_DOCKER_LIVE_TEST_CONTRACT_V1.yaml",
    ]
    for relpath in required:
        assert (PROJECT_ROOT / relpath).exists(), relpath


def test_v01_7_proxy_mqtts_config_uses_tls_and_secure_port():
    config_path = PROJECT_ROOT / "docker/proxy/config/proxy_config.pn01.mqtts.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert config["mqtt"]["transport_security"] == "mqtts"
    assert config["mqtt"]["secure_port"] == 8883
    assert config["mqtt"]["tls"]["enabled"] is True
    assert config["mqtt"]["tls"]["ca_cert_file"] == "certs/brokers/emqx-root-ca.pem"


def test_v01_7_contract_registry_contains_p15():
    registry_path = PROJECT_ROOT / "contracts/contract_registry_proxy.yaml"
    registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    assert registry["contract_registry"]["contracts"]["P15"]["status"] == "active"
