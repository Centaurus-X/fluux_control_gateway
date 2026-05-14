#!/usr/bin/env bash
set -euo pipefail

# Installiert und startet den Docker Dummy Worker auf fn01.
# Target host v01.8.7: 192.168.0.80

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing WORKER_TEST_HOST "Worker Test Host/IP" "192.168.0.80"
read_value_if_missing MQTT_HOST "MQTT Broker Host/IP" "192.168.0.31"
read_value_if_missing TEST_WORKER_ID "Test Worker ID" "worker_fn_01"

ensure_docker_engine
print_docker_access_hint
normalize_release_image_var TEST_WORKER_IMAGE "product-proxy-dummy-worker" "product-proxy-dummy-worker:${RELEASE_VERSION}"
show_effective_release_image_var TEST_WORKER_IMAGE

WORKER_ENV_FILE="${PROJECT_ROOT}/docker/worker/.env.worker-test"
write_file_atomically "${WORKER_ENV_FILE}" <<EOF_ENV
TZ=${TZ:-Europe/Berlin}
TEST_WORKER_IMAGE=${TEST_WORKER_IMAGE}
TEST_WORKER_CONTAINER_NAME=${TEST_WORKER_CONTAINER_NAME:-product-proxy-dummy-worker-fn01}
TEST_WORKER_ID=${TEST_WORKER_ID}
TEST_WORKER_MQTT_HOST=${MQTT_HOST}
TEST_WORKER_MQTT_PORT=${EMQX_MQTT_PORT:-1883}
TEST_WORKER_MQTTS_PORT=${EMQX_MQTTS_PORT:-8883}
TEST_WORKER_USE_MQTTS=${TEST_WORKER_USE_MQTTS:-false}
TEST_WORKER_CA_FILE=/app/certs/brokers/emqx-root-ca.pem
TEST_WORKER_EVENT_INTERVAL=${TEST_WORKER_EVENT_INTERVAL:-5}
TEST_WORKER_RUNTIME_VERSION=${TEST_WORKER_RUNTIME_VERSION:-dummy-${RELEASE_VERSION}}
WORKER_MQTT_USERNAME=${WORKER_MQTT_USERNAME:-}
WORKER_MQTT_PASSWORD=${WORKER_MQTT_PASSWORD:-}
EOF_ENV
secure_file_for_invoking_user "${WORKER_ENV_FILE}" 600
log_info "Worker ENV created: ${WORKER_ENV_FILE}"


compose_file="${PROJECT_ROOT}/docker/worker/docker-compose.worker-test.yml"
if [ "${TEST_WORKER_USE_MQTTS:-false}" = "true" ]; then
  compose_file="${PROJECT_ROOT}/docker/worker/docker-compose.worker-test.mqtts.yml"
  ca_file="${PROJECT_ROOT}/certs/brokers/emqx-root-ca.pem"
  if [ ! -f "${ca_file}" ]; then
    if [ "${DRY_RUN}" = "true" ]; then
      log_info "TEST_WORKER_USE_MQTTS=true; broker CA would be required before a real start: ${ca_file}"
    else
      log_error "TEST_WORKER_USE_MQTTS=true, aber certs/brokers/emqx-root-ca.pem fehlt."
      exit 12
    fi
  else
    verify_mqtts_endpoint "${MQTT_HOST}" "${EMQX_MQTTS_PORT:-8883}" "${ca_file}" "Worker->EMQX MQTTS"
  fi
fi
compose_build "${WORKER_ENV_FILE}" "${compose_file}"
compose_up_detached "${WORKER_ENV_FILE}" "${compose_file}"
warn_container_health_if_unhealthy "${TEST_WORKER_CONTAINER_NAME:-product-proxy-dummy-worker-fn01}"

log_info "Dummy Worker gestartet: ${TEST_WORKER_ID} -> MQTT ${MQTT_HOST}"
