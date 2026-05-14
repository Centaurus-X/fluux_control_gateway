#!/usr/bin/env sh
set -eu
export PYTHONPATH="$(pwd)/product_proxy/src"
export PROXY_MQTT_USERNAME=""
export PROXY_MQTT_PASSWORD=""
export PROXY_POSTGRES_PASSWORD="proxy_gateway_dev_password"
python -m product_proxy_gateway.main --config config/proxy_config.yaml
