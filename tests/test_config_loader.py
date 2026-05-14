from product_proxy_gateway.config_loader import expand_env_value


def test_expand_env_value_uses_supplied_env_mapping():
    config = {
        "postgres": {
            "password": "${PROXY_POSTGRES_PASSWORD}",
            "fallback": "${MISSING_VALUE:-fallback-value}",
        }
    }
    expanded = expand_env_value(config, {"PROXY_POSTGRES_PASSWORD": "secret"})
    assert expanded["postgres"]["password"] == "secret"
    assert expanded["postgres"]["fallback"] == "fallback-value"
