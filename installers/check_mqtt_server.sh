#!/usr/bin/env bash
set -euo pipefail

# Checks EMQX/MQTT/MQTTS for the Proxy Gateway.
# Das Skript nutzt automatisch docker oder sudo docker.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing MQTT_HOST "MQTT Host/IP" "192.168.0.31"
read_value_if_missing EMQX_CONTAINER_NAME "EMQX Container" "emqx-mqtt01"
read_value_if_missing EMQX_MQTT_PORT "EMQX MQTT Port" "1883"
read_value_if_missing EMQX_MQTTS_PORT "EMQX MQTTS Port" "8883"
read_value_if_missing EMQX_DASHBOARD_PORT "EMQX Dashboard Port" "18083"

MQTT_CA_FILE="${PROJECT_ROOT}/docker/mqtt/emqx/certs/ca.pem"

print_docker_access_hint

log_info "Docker-Containerstatus EMQX"
docker_cmd ps --filter "name=^/${EMQX_CONTAINER_NAME}$" \
  --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'

wait_for_container_ready "${EMQX_CONTAINER_NAME}" 20 2

log_info "Docker-Health EMQX"
docker_cmd inspect "${EMQX_CONTAINER_NAME}" \
  --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}'

log_info "Portstatus MQTT/MQTTS/Dashboard"
run_root sh -c "ss -ltnp | grep -E '(:${EMQX_MQTT_PORT}|:${EMQX_MQTTS_PORT}|:${EMQX_DASHBOARD_PORT})' || true"

log_info "Dashboard HTTP-Header"
if [ "${DRY_RUN}" = "true" ]; then
  log_info "Dashboard HTTP headers would be checked with curl."
else
  curl -I --max-time 10 "http://${MQTT_HOST}:${EMQX_DASHBOARD_PORT}" || true
fi

log_info "MQTTS TLS-Preflight"
verify_mqtts_endpoint "${MQTT_HOST}" "${EMQX_MQTTS_PORT}" "${MQTT_CA_FILE}" "EMQX Broker MQTTS"

log_info "EMQX Logs, letzte 120 Zeilen"
docker_cmd logs "${EMQX_CONTAINER_NAME}" --tail 120

log_info "MQTT/EMQX check completed successfully."
