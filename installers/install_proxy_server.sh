#!/usr/bin/env bash
set -euo pipefail

# Installiert und startet das Proxy Gateway auf pn01.
# Target host v01.8.7: 192.168.0.26
# v01.8.7 aborts before startup if Proxy->PostgreSQL TCP auth fails.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing PROXY_HOST "Proxy Host/IP" "192.168.0.26"
read_value_if_missing MQTT_HOST "MQTT Broker Host/IP" "192.168.0.31"
read_value_if_missing POSTGRES_HOST "PostgreSQL Host/IP" "192.168.0.118"
read_value_if_missing POSTGRES_DB "PostgreSQL DB" "proxy_gateway_test"
read_value_if_missing POSTGRES_USER "PostgreSQL User" "proxy_gateway_test"
read_value_if_missing POSTGRES_PORT "PostgreSQL Port" "5432"
read_secret_if_missing POSTGRES_PASSWORD "PostgreSQL password" ""

PROXY_POSTGRES_HOST="${PROXY_POSTGRES_HOST:-${POSTGRES_HOST}}"
PROXY_POSTGRES_DB="${PROXY_POSTGRES_DB:-${POSTGRES_DB}}"
PROXY_POSTGRES_USER="${PROXY_POSTGRES_USER:-${POSTGRES_USER}}"
export PROXY_POSTGRES_HOST PROXY_POSTGRES_DB PROXY_POSTGRES_USER
read_secret_if_missing PROXY_POSTGRES_PASSWORD "Proxy PostgreSQL password" "${POSTGRES_PASSWORD}"

ensure_docker_engine
print_docker_access_hint
normalize_release_image_var PROXY_IMAGE "product-proxy-gateway" "product-proxy-gateway:${RELEASE_VERSION}"
show_effective_release_image_var PROXY_IMAGE

PROXY_ENV_FILE="${PROJECT_ROOT}/docker/proxy/.env.proxy-pn01"
write_file_atomically "${PROXY_ENV_FILE}" <<EOF_ENV
TZ=${TZ:-Europe/Berlin}
PROXY_IMAGE=${PROXY_IMAGE}
PROXY_CONTAINER_NAME=${PROXY_CONTAINER_NAME:-product-proxy-gateway-pn01}
PROXY_WEBSOCKET_PORT=${PROXY_WEBSOCKET_PORT:-8765}
PROXY_MQTT_HOST=${MQTT_HOST}
PROXY_MQTTS_PORT=${EMQX_MQTTS_PORT:-8883}
PROXY_MQTT_TLS_SERVER_NAME=${PROXY_MQTT_TLS_SERVER_NAME:-${MQTT_HOST}}
PROXY_MQTT_USERNAME=${PROXY_MQTT_USERNAME:-}
PROXY_MQTT_PASSWORD=${PROXY_MQTT_PASSWORD:-}
PROXY_POSTGRES_HOST=${PROXY_POSTGRES_HOST}
PROXY_POSTGRES_DB=${PROXY_POSTGRES_DB}
PROXY_POSTGRES_USER=${PROXY_POSTGRES_USER}
PROXY_POSTGRES_PASSWORD=${PROXY_POSTGRES_PASSWORD}
PROXY_LDAP_BIND_DN=${PROXY_LDAP_BIND_DN:-}
PROXY_LDAP_BIND_PASSWORD=${PROXY_LDAP_BIND_PASSWORD:-}
PROXY_MQTT_CLIENT_CERT_FILE=${PROXY_MQTT_CLIENT_CERT_FILE:-}
PROXY_MQTT_CLIENT_KEY_FILE=${PROXY_MQTT_CLIENT_KEY_FILE:-}
PROXY_MQTT_CLIENT_KEY_PASSWORD=${PROXY_MQTT_CLIENT_KEY_PASSWORD:-}
PROXY_MQTT_TLS_CIPHERS=${PROXY_MQTT_TLS_CIPHERS:-}
EOF_ENV
secure_file_for_invoking_user "${PROXY_ENV_FILE}" 600
log_info "Proxy ENV created: ${PROXY_ENV_FILE}"

use_mqtts="${PROXY_USE_MQTTS:-false}"
compose_file="${PROJECT_ROOT}/docker/proxy/docker-compose.proxy-pn01.yml"
if [ "${use_mqtts}" = "true" ]; then
  compose_file="${PROJECT_ROOT}/docker/proxy/docker-compose.proxy-pn01.mqtts.yml"
  ca_file="${PROJECT_ROOT}/certs/brokers/emqx-root-ca.pem"
  if [ ! -f "${ca_file}" ]; then
    if [ "${DRY_RUN}" = "true" ]; then
      log_info "MQTTS ist aktiv; broker CA would be required before a real start: ${ca_file}"
    else
      log_error "MQTTS ist aktiv, aber certs/brokers/emqx-root-ca.pem fehlt."
      log_error "Kopiere die CA von mqtt01 oder nutze scripts/import_broker_certificate.py vor dem Start."
      exit 12
    fi
  else
    verify_mqtts_endpoint "${MQTT_HOST}" "${EMQX_MQTTS_PORT:-8883}" "${ca_file}" "Proxy->EMQX MQTTS"
  fi
fi

log_info "Proxy->PostgreSQL: checking TCP password authentication before build and container startup."
if ! check_postgres_tcp_auth_from_host_with_postgres_image \
  "${POSTGRES_CLIENT_IMAGE:-${POSTGRES_IMAGE:-postgres:16}}" \
  "${PROXY_POSTGRES_HOST}" \
  "${POSTGRES_PORT:-5432}" \
  "${PROXY_POSTGRES_USER}" \
  "${PROXY_POSTGRES_DB}" \
  "${PROXY_POSTGRES_PASSWORD}"; then
  log_error "Proxy->PostgreSQL TCP auth failed. The DB role password probably does not match the master file."
  log_error "Run on the PostgreSQL VM: bash installers/fix_postgres_role_password_from_master.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  exit 21
fi

compose_build "${PROXY_ENV_FILE}" "${compose_file}"
compose_up_detached "${PROXY_ENV_FILE}" "${compose_file}"
wait_for_container_ready "${PROXY_CONTAINER_NAME:-product-proxy-gateway-pn01}" 40 2

log_info "Proxy Gateway started: ws://${PROXY_HOST}:${PROXY_WEBSOCKET_PORT:-8765}"
