from __future__ import annotations

import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_text(relative_path: str) -> str:
    return (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")


def test_v01_8_7_required_hardening_artifacts_exist() -> None:
    required = [
        "installers/fix_postgres_role_password_from_master.sh",
        "installers/create_production_master_passwords.sh",
        "installers/check_postgres_server.sh",
        "installers/check_mqtt_server.sh",
        "installers/check_proxy_server.sh",
        "installers/check_worker_test_system.sh",
        "installers/run_live_e2e_test_engine.sh",
        "installers/cleanup_docker_tests.sh",
        "scripts/test_proxy_presence_loopback.py",
        "documentation/diagnostics/PACKAGE_DIAGNOSIS_V01_8_7.md",
        "documentation/operations/INSTALLER_CHECK_SCRIPTS_V01_8_7.md",
        "documentation/operations/AUTOMATED_TEST_ENGINE_V01_8_7.md",
    ]
    missing = [item for item in required if not (PROJECT_ROOT / item).exists()]
    assert missing == []


def test_v01_8_7_postgres_installer_syncs_role_password_and_checks_tcp_auth() -> None:
    text = read_text("installers/install_postgres_server.sh")
    assert "resolve_postgres_login_password" in text
    assert "sync_postgres_role_password_from_master" in text
    assert "check_postgres_tcp_auth_in_container" in text
    assert "POSTGRES_LOGIN_PASSWORD" in text


def test_v01_8_7_proxy_installer_preflights_postgres_tcp_auth() -> None:
    text = read_text("installers/install_proxy_server.sh")
    assert "Proxy->PostgreSQL" in text and "check_postgres_tcp_auth_from_host_with_postgres_image" in text
    assert "check_postgres_tcp_auth_from_host_with_postgres_image" in text
    assert "POSTGRES_CLIENT_IMAGE" in text
    assert "fix_postgres_role_password_from_master.sh" in text
    assert text.index("check_postgres_tcp_auth_from_host_with_postgres_image") < text.index("compose_build")


def test_v01_8_7_check_scripts_cover_tcp_auth_and_masked_env() -> None:
    common = read_text("installers/common.sh")
    postgres_check = read_text("installers/check_postgres_server.sh")
    proxy_check = read_text("installers/check_proxy_server.sh")
    assert "check_postgres_tcp_auth_in_container" in postgres_check
    assert "check_postgres_tcp_auth_from_host_with_postgres_image" in proxy_check
    assert "***masked***" in proxy_check
    assert "PGPASSWORD=*" in common


def test_v01_8_7_all_installer_and_check_scripts_dry_run() -> None:
    scripts = [
        "installers/install_mqtt_server.sh",
        "installers/install_postgres_server.sh",
        "installers/install_proxy_server.sh",
        "installers/install_worker_test_system.sh",
        "installers/install_client_test_system.sh",
        "installers/check_postgres_server.sh",
        "installers/check_mqtt_server.sh",
        "installers/check_proxy_server.sh",
        "installers/check_worker_test_system.sh",
        "installers/run_live_e2e_test_engine.sh",
        "installers/fix_postgres_role_password_from_master.sh",
        "installers/cleanup_docker_tests.sh",
    ]
    env = dict(os.environ)
    env["PROXY_GATEWAY_MASTER_PASSWORD_FILE"] = str(PROJECT_ROOT / "config/production_master_passwords.env.example")
    for script in scripts:
        args = ["bash", str(PROJECT_ROOT / script), "--dry-run"]
        if "cleanup" not in script:
            args.append("--skip-docker-install")
        result = subprocess.run(
            args,
            cwd=PROJECT_ROOT,
            check=False,
            text=True,
            capture_output=True,
            env=env,
        )
        assert result.returncode == 0, f"{script}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"



def test_v01_8_7_master_password_script_replaces_placeholders_without_plain_output() -> None:
    text = read_text("installers/create_production_master_passwords.sh")
    assert "CHANGE_ME_STRONG_POSTGRES_PASSWORD" in text
    assert "POSTGRES_PASSWORD and PROXY_POSTGRES_PASSWORD" in text
    assert "chmod 600" in text

    result = subprocess.run(
        ["bash", str(PROJECT_ROOT / "installers/create_production_master_passwords.sh"), "--dry-run"],
        cwd=PROJECT_ROOT,
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert "***" not in result.stdout
    assert "CHANGE_ME" not in result.stdout

def test_v01_8_7_loopback_script_compiles() -> None:
    script = PROJECT_ROOT / "scripts/test_proxy_presence_loopback.py"
    result = subprocess.run(
        ["python3", "-m", "py_compile", str(script)],
        cwd=PROJECT_ROOT,
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_v01_8_7_worker_and_client_labels_are_release_consistent() -> None:
    worker = read_text("scripts/dummy_worker.py")
    client = read_text("scripts/test_proxy_websocket_client.py")
    worker_compose = read_text("docker/worker/docker-compose.worker-test.mqtts.yml")
    client_compose = read_text("docker/client/docker-compose.client-test.yml")
    master_template = read_text("config/production_master_passwords.env.example")

    assert "dummy-v01.8.7" in worker
    assert "dummy-v01.7" not in worker
    assert "proxy-gateway-v01.8.7-live-test" in client
    assert "proxy-gateway-v01.7-live-test" not in client
    assert "--runtime-version" in worker_compose
    assert "--command-value" in client_compose
    assert "TEST_WORKER_RUNTIME_VERSION=dummy-v01.8.7" in master_template
    assert "TEST_CLIENT_COMMAND_VALUE=proxy-gateway-v01.8.7-live-test" in master_template


def test_v01_8_7_live_test_engine_is_documented_and_dry_runs() -> None:
    engine = read_text("installers/run_live_e2e_test_engine.sh")
    docs = read_text("documentation/operations/AUTOMATED_TEST_ENGINE_V01_8_7.md")
    assert "--with-restart-tests" in engine
    assert "--with-postgres-restart" in engine
    assert "run_client_e2e" in engine
    assert "Client E2E" in docs

    result = subprocess.run(
        [
            "bash",
            str(PROJECT_ROOT / "installers/run_live_e2e_test_engine.sh"),
            "--dry-run",
            "--master-password-file",
            str(PROJECT_ROOT / "config/production_master_passwords.env.example"),
            "--with-restart-tests",
            "--with-postgres-restart",
        ],
        cwd=PROJECT_ROOT,
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "[DRY-RUN ssh]" in result.stdout
