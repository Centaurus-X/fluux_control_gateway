#!/usr/bin/env bash
set -euo pipefail

# Checks proxy pn01 against Docker, MQTT/MQTTS, PostgreSQL TCP auth and basic logs.
# Das Skript nutzt automatisch docker oder sudo docker.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing PROXY_HOST "Proxy Host/IP" "192.168.0.26"
read_value_if_missing MQTT_HOST "MQTT Broker Host/IP" "192.168.0.31"
read_value_if_missing EMQX_MQTTS_PORT "EMQX MQTTS Port" "8883"
read_value_if_missing PROXY_WEBSOCKET_PORT "Proxy WebSocket Port" "8765"
read_value_if_missing PROXY_CONTAINER_NAME "Proxy Container" "product-proxy-gateway-pn01"
read_value_if_missing POSTGRES_HOST "PostgreSQL Host/IP" "192.168.0.118"
read_value_if_missing POSTGRES_PORT "PostgreSQL Port" "5432"
read_value_if_missing POSTGRES_DB "PostgreSQL DB" "proxy_gateway_test"
read_value_if_missing POSTGRES_USER "PostgreSQL User" "proxy_gateway_test"
read_secret_if_missing POSTGRES_PASSWORD "PostgreSQL password" ""

PROXY_POSTGRES_HOST="${PROXY_POSTGRES_HOST:-${POSTGRES_HOST}}"
PROXY_POSTGRES_DB="${PROXY_POSTGRES_DB:-${POSTGRES_DB}}"
PROXY_POSTGRES_USER="${PROXY_POSTGRES_USER:-${POSTGRES_USER}}"
read_secret_if_missing PROXY_POSTGRES_PASSWORD "Proxy PostgreSQL password" "${POSTGRES_PASSWORD}"

PROXY_CA_FILE="${PROJECT_ROOT}/certs/brokers/emqx-root-ca.pem"
PROXY_ENV_FILE="${PROJECT_ROOT}/docker/proxy/.env.proxy-pn01"

ensure_docker_engine
print_docker_access_hint
normalize_release_image_var PROXY_IMAGE "product-proxy-gateway" "product-proxy-gateway:${RELEASE_VERSION}"

log_info "Docker-Containerstatus Proxy"
docker_cmd ps --filter "name=^/${PROXY_CONTAINER_NAME}$" \
  --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'

log_info "Docker-Health Proxy"
docker_cmd inspect "${PROXY_CONTAINER_NAME}" \
  --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}'

log_info "Proxy ENV-Auszug, Secrets maskiert"
run_root sh -c "if [ -f '${PROXY_ENV_FILE}' ]; then grep -E '^(PROXY_POSTGRES_HOST|PROXY_POSTGRES_DB|PROXY_POSTGRES_USER|PROXY_POSTGRES_PASSWORD|PROXY_MQTT_HOST|PROXY_MQTTS_PORT|PROXY_MQTT_TLS_SERVER_NAME)=' '${PROXY_ENV_FILE}' | sed -E 's/(PROXY_POSTGRES_PASSWORD=).*/\\1***masked***/'; else echo 'Proxy ENV fehlt: ${PROXY_ENV_FILE}'; fi"

if [ "${PROXY_USE_MQTTS:-false}" = "true" ]; then
  log_info "Proxy->EMQX MQTTS TLS-Preflight"
  verify_mqtts_endpoint "${MQTT_HOST}" "${EMQX_MQTTS_PORT}" "${PROXY_CA_FILE}" "Proxy->EMQX MQTTS"
fi

check_postgres_tcp_auth_from_host_with_postgres_image \
  "${POSTGRES_IMAGE:-postgres:16}" \
  "${PROXY_POSTGRES_HOST}" \
  "${POSTGRES_PORT}" \
  "${PROXY_POSTGRES_USER}" \
  "${PROXY_POSTGRES_DB}" \
  "${PROXY_POSTGRES_PASSWORD}"

log_info "Proxy-Portstatus"
run_root sh -c "ss -ltnp | grep -E '(:${PROXY_WEBSOCKET_PORT})' || true"

log_info "Proxy WebSocket-Protokoll-Handshake"
check_proxy_websocket_handshake_in_container "${PROXY_CONTAINER_NAME}" "${PROXY_WEBSOCKET_PORT}"

log_info "Proxy Logs, letzte 200 Zeilen"
docker_cmd logs "${PROXY_CONTAINER_NAME}" --tail 200

log_info "Proxy check completed. Expected WebSocket endpoint: ws://${PROXY_HOST}:${PROXY_WEBSOCKET_PORT}"
