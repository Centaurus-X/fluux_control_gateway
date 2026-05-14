#!/usr/bin/env bash
set -euo pipefail

# Installiert und startet den EMQX MQTT/MQTTS Broker auf mqtt01.
# Target host v01.8.7: 192.168.0.31

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing MQTT_HOST "MQTT Host/IP" "192.168.0.31"
read_value_if_missing MQTT_DNS "MQTT DNS/SAN Name" "mqtt01"
read_value_if_missing EMQX_HOSTNAME "EMQX Container Hostname" "mqtt01"
read_secret_if_missing EMQX_DASHBOARD_PASSWORD "EMQX dashboard password" ""
read_secret_if_missing EMQX_NODE_COOKIE "EMQX Node Cookie" ""

ensure_docker_engine
run_root apt-get update
run_root apt-get install -y openssl iproute2 curl

MQTT_ENV_FILE="${PROJECT_ROOT}/docker/mqtt/.env.emqx"
write_file_atomically "${MQTT_ENV_FILE}" <<EOF_ENV
TZ=${TZ:-Europe/Berlin}
EMQX_IMAGE=${EMQX_IMAGE:-emqx/emqx:6.0.0}
EMQX_CONTAINER_NAME=${EMQX_CONTAINER_NAME:-emqx-mqtt01}
EMQX_HOSTNAME=${EMQX_HOSTNAME:-mqtt01}
EMQX_HOST=${EMQX_HOST:-mqtt01}
EMQX_NODE_NAME=${EMQX_NODE_NAME:-emqx@mqtt01}
EMQX_NODE_COOKIE=${EMQX_NODE_COOKIE}
EMQX_DASHBOARD_USERNAME=${EMQX_DASHBOARD_USERNAME:-admin}
EMQX_DASHBOARD_PASSWORD=${EMQX_DASHBOARD_PASSWORD}
EMQX_MQTT_PORT=${EMQX_MQTT_PORT:-1883}
EMQX_MQTTS_PORT=${EMQX_MQTTS_PORT:-8883}
EMQX_DASHBOARD_PORT=${EMQX_DASHBOARD_PORT:-18083}
EMQX_WS_PORT=${EMQX_WS_PORT:-8083}
EMQX_WSS_PORT=${EMQX_WSS_PORT:-8084}
EMQX_DATA_VOLUME=${EMQX_DATA_VOLUME:-emqx_mqtt01_preprod_data}
EMQX_LOG_VOLUME=${EMQX_LOG_VOLUME:-emqx_mqtt01_preprod_log}
EMQX_NETWORK_NAME=${EMQX_NETWORK_NAME:-emqx_mqtt01_preprod_net}
EOF_ENV
secure_file_for_invoking_user "${MQTT_ENV_FILE}" 600
log_info "EMQX ENV created: ${MQTT_ENV_FILE}"

if [ -x "${PROJECT_ROOT}/docker/mqtt/scripts/disable-mosquitto-for-emqx.sh" ]; then
  log_info "Disabling any existing Mosquitto service if present."
  run_root bash "${PROJECT_ROOT}/docker/mqtt/scripts/disable-mosquitto-for-emqx.sh"
fi

log_info "Creating test certificates for MQTTS if not already present."
if [ "${DRY_RUN}" = "true" ]; then
  log_info "Certificate script would run with BROKER_IP=${MQTT_HOST} BROKER_DNS=${MQTT_DNS} executed."
else
  BROKER_IP="${MQTT_HOST}" BROKER_DNS="${MQTT_DNS}" bash "${PROJECT_ROOT}/docker/mqtt/scripts/generate-emqx-self-signed-certs.sh"
fi

compose_up_detached "${MQTT_ENV_FILE}" "${PROJECT_ROOT}/docker/mqtt/docker-compose.emqx.yml" --force-recreate

if [ "${DRY_RUN}" != "true" ]; then
  log_info "Waiting briefly for EMQX listeners."
  sleep 10
  wait_for_mqtts_endpoint "${MQTT_HOST}" "${EMQX_MQTTS_PORT:-8883}" "${PROJECT_ROOT}/docker/mqtt/emqx/certs/ca.pem" "EMQX Broker MQTTS" 20 3
  warn_container_health_if_unhealthy "${EMQX_CONTAINER_NAME:-emqx-mqtt01}"
fi


log_info "MQTT broker started. Dashboard: http://${MQTT_HOST}:${EMQX_DASHBOARD_PORT:-18083}"
log_info "MQTT plain: ${MQTT_HOST}:${EMQX_MQTT_PORT:-1883}; MQTTS: ${MQTT_HOST}:${EMQX_MQTTS_PORT:-8883}"
