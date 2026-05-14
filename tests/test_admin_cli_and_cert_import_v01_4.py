from pathlib import Path

from product_proxy_gateway.admin_cli import (
    make_insert_worker_sql,
    make_revoke_user_sessions_sql,
    make_user_password_sql,
)
from product_proxy_gateway.broker_cert_import import (
    import_certificate_file,
    normalize_certificate_name,
    validate_pem_certificate_text,
)


def test_admin_cli_sql_helpers():
    password_sql = make_user_password_sql("engineer", "pbkdf2-sha256-v1$hash")
    worker_sql = make_insert_worker_sql("worker_fn_01", "Worker FN 01")
    revoke_sql = make_revoke_user_sessions_sql("user_engineering")
    assert "session_version = session_version + 1" in password_sql
    assert "proxy_gateway.workers" in worker_sql
    assert "worker_fn_01" in worker_sql
    assert "user_engineering" in revoke_sql


def test_broker_certificate_import_writes_manifest(tmp_path: Path):
    source = tmp_path / "source.pem"
    source.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    target = import_certificate_file(source, tmp_path / "imported", "EMQX Local CA")
    assert target.name == "emqx_local_ca.pem"
    assert target.exists()
    assert target.with_suffix(target.suffix + ".manifest.json").exists()


def test_broker_certificate_validation_rejects_plain_text():
    assert normalize_certificate_name("HiveMQ Local CA") == "hivemq_local_ca.pem"
    assert validate_pem_certificate_text("not a certificate")
