from types import SimpleNamespace

import ssl

import pytest

from product_proxy_gateway.mqtt_tls import (
    configure_mqtt_client_tls,
    get_default_mqtt_port,
    import_broker_certificate_from_pem,
    is_mqtt_tls_enabled,
    validate_mqtt_tls_config,
)


def make_fake_mqtt_client():
    calls = {"tls_set": None, "tls_insecure_set": None}

    def tls_set(**kwargs):
        calls["tls_set"] = kwargs

    def tls_insecure_set(value):
        calls["tls_insecure_set"] = value

    return SimpleNamespace(tls_set=tls_set, tls_insecure_set=tls_insecure_set, calls=calls)


def test_mqtt_tls_disabled_by_default():
    config = {"mqtt": {}}
    assert is_mqtt_tls_enabled(config) is False
    assert get_default_mqtt_port(config) == 1883


def test_mqtt_tls_config_requires_ca_when_verification_enabled(tmp_path):
    config = {
        "mqtt": {
            "transport_security": "mqtts",
            "tls": {"enabled": True, "verify_server_certificate": True, "ca_cert_file": str(tmp_path / "missing.pem")},
        }
    }
    with pytest.raises(ValueError):
        validate_mqtt_tls_config(config)


def test_import_broker_certificate_from_pem(tmp_path):
    pem = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"
    target = tmp_path / "broker-ca.pem"
    result = import_broker_certificate_from_pem(pem, target)
    assert result == str(target.resolve())
    assert target.read_text(encoding="utf-8").startswith("-----BEGIN CERTIFICATE-----")


def test_configure_mqtt_client_tls_sets_paho_tls(tmp_path):
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    client = make_fake_mqtt_client()
    config = {
        "mqtt": {
            "transport_security": "mqtts",
            "tls": {
                "enabled": True,
                "verify_server_certificate": True,
                "check_hostname": True,
                "ca_cert_file": str(ca_file),
            },
        }
    }
    configured = configure_mqtt_client_tls(client, config)
    assert configured is True
    assert client.calls["tls_set"]["ca_certs"] == str(ca_file.resolve())
    assert client.calls["tls_set"]["cert_reqs"] == ssl.CERT_REQUIRED
    assert client.calls["tls_insecure_set"] is False


def test_mqtts_prefers_secure_port_when_plain_port_is_configured(tmp_path):
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    config = {
        "mqtt": {
            "transport_security": "mqtts",
            "port": 1883,
            "secure_port": 8883,
            "tls": {"enabled": True, "ca_cert_file": str(ca_file)},
        }
    }
    assert get_default_mqtt_port(config) == 8883

from product_proxy_gateway.mqtt_tls import build_tls_set_arguments, normalize_optional_tls_value


def test_empty_tls_cipher_is_removed_before_paho_tls_set(tmp_path):
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    config = {
        "mqtt": {
            "transport_security": "mqtts",
            "tls": {
                "enabled": True,
                "verify_server_certificate": True,
                "ca_cert_file": str(ca_file),
                "ciphers": "",
            },
        }
    }
    tls_args = build_tls_set_arguments(config)
    assert "ciphers" not in tls_args


def test_null_string_tls_cipher_is_normalized_to_none():
    assert normalize_optional_tls_value("null") is None
    assert normalize_optional_tls_value("none") is None
    assert normalize_optional_tls_value("   ") is None
