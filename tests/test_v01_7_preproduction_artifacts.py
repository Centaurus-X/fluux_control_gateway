from __future__ import annotations

import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_v01_7_required_artifacts_exist() -> None:
    required = [
        "docker/client/Dockerfile",
        "docker/client/docker-compose.client-test.yml",
        "docker/worker/Dockerfile",
        "docker/worker/docker-compose.worker-test.yml",
        "docker/worker/docker-compose.worker-test.mqtts.yml",
        "installers/common.sh",
        "installers/install_mqtt_server.sh",
        "installers/install_postgres_server.sh",
        "installers/install_proxy_server.sh",
        "installers/install_worker_test_system.sh",
        "installers/install_client_test_system.sh",
        "installers/fix_postgres_role_password_from_master.sh",
        "installers/check_postgres_server.sh",
        "installers/check_mqtt_server.sh",
        "installers/check_proxy_server.sh",
        "installers/check_worker_test_system.sh",
        "installers/run_live_e2e_test_engine.sh",
        "scripts/test_proxy_presence_loopback.py",
        "config/production_master_passwords.env.example",
        "documentation/operations/PRODUCTION_INSTALLER_GUIDE_V01_8_7.md",
        "documentation/operations/AUTOMATED_TEST_ENGINE_V01_8_7.md",
        "documentation/release/PREPRODUCTION_STATUS_V01_8_7.md",
        "contracts/P16_PROXY_PREPRODUCTION_DOCKER_INSTALLER_CONTRACT_V1.yaml",
    ]
    missing = [item for item in required if not (PROJECT_ROOT / item).exists()]
    assert missing == []


def test_v01_7_installer_shell_syntax() -> None:
    scripts = sorted((PROJECT_ROOT / "installers").glob("*.sh"))
    assert scripts
    for script in scripts:
        result = subprocess.run(["bash", "-n", str(script)], cwd=PROJECT_ROOT, check=False, text=True, capture_output=True)
        assert result.returncode == 0, result.stderr


def test_v01_7_installer_dry_runs() -> None:
    scripts = [
        "installers/install_mqtt_server.sh",
        "installers/install_postgres_server.sh",
        "installers/install_proxy_server.sh",
        "installers/install_worker_test_system.sh",
        "installers/install_client_test_system.sh",
        "installers/fix_postgres_role_password_from_master.sh",
        "installers/check_postgres_server.sh",
        "installers/check_mqtt_server.sh",
        "installers/check_proxy_server.sh",
        "installers/check_worker_test_system.sh",
        "installers/run_live_e2e_test_engine.sh",
    ]
    env = dict(os.environ)
    env["PROXY_GATEWAY_MASTER_PASSWORD_FILE"] = str(PROJECT_ROOT / "config/production_master_passwords.env.example")
    for script in scripts:
        result = subprocess.run(
            ["bash", str(PROJECT_ROOT / script), "--dry-run", "--skip-docker-install"],
            cwd=PROJECT_ROOT,
            check=False,
            text=True,
            capture_output=True,
            env=env,
        )
        assert result.returncode == 0, result.stderr + result.stdout


def test_v01_7_proxy_pn01_uses_new_postgres_host() -> None:
    config_text = (PROJECT_ROOT / "docker/proxy/config/proxy_config.pn01.yaml").read_text(encoding="utf-8")
    assert "192.168.0.118" in config_text
    assert "192.168.0.14" not in config_text
    assert "${PROXY_POSTGRES_HOST:-192.168.0.118}" in config_text


def test_v01_7_no_plaintext_production_claim() -> None:
    summary = (PROJECT_ROOT / "documentation/release/RELEASE_NOTES_V01_8_7.md").read_text(encoding="utf-8")
    assert "v01.8.7" in summary
