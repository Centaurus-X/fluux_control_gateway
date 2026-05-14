#!/usr/bin/env bash
set -euo pipefail

# Checks the Docker dummy worker test system on the worker host.
# Target host v01.8.7: 192.168.0.80

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing MQTT_HOST "MQTT Broker Host/IP" "192.168.0.31"
read_value_if_missing TEST_WORKER_CONTAINER_NAME "Worker Container Name" "product-proxy-dummy-worker-fn01"
read_value_if_missing TEST_WORKER_IMAGE "Worker Docker Image" "product-proxy-dummy-worker:${RELEASE_VERSION}"
read_value_if_missing TEST_WORKER_ID "Test Worker ID" "worker_fn_01"

ensure_docker_engine
print_docker_access_hint
normalize_release_image_var TEST_WORKER_IMAGE "product-proxy-dummy-worker" "product-proxy-dummy-worker:${RELEASE_VERSION}"
show_effective_release_image_var TEST_WORKER_IMAGE

log_info "Docker-Containerstatus Dummy Worker"
docker_cmd ps --filter "name=^/${TEST_WORKER_CONTAINER_NAME}$" --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'

if [ "${DRY_RUN}" != "true" ]; then
  if ! docker_cmd inspect "${TEST_WORKER_CONTAINER_NAME}" >/dev/null 2>&1; then
    log_error "Dummy-Worker-Container nicht gefunden: ${TEST_WORKER_CONTAINER_NAME}"
    exit 20
  fi
  state_status="$(docker_cmd inspect "${TEST_WORKER_CONTAINER_NAME}" --format '{{.State.Status}}' 2>/dev/null || true)"
  image_name="$(docker_cmd inspect "${TEST_WORKER_CONTAINER_NAME}" --format '{{.Config.Image}}' 2>/dev/null || true)"
  if [ "${state_status}" != "running" ]; then
    log_error "Dummy Worker is not running: Status=${state_status}"
    docker_cmd logs "${TEST_WORKER_CONTAINER_NAME}" --tail 200 >&2 || true
    exit 21
  fi
  if [ "${image_name}" != "${TEST_WORKER_IMAGE}" ]; then
    log_warn "Dummy Worker Image weicht ab: Ist=${image_name}; Erwartet=${TEST_WORKER_IMAGE}"
  else
    log_info "Dummy Worker Image OK: ${image_name}"
  fi
fi

if [ "${TEST_WORKER_USE_MQTTS:-false}" = "true" ]; then
  ca_file="${PROJECT_ROOT}/certs/brokers/emqx-root-ca.pem"
  if [ -f "${ca_file}" ]; then
    verify_mqtts_endpoint "${MQTT_HOST}" "${EMQX_MQTTS_PORT:-8883}" "${ca_file}" "Worker->EMQX MQTTS"
  else
    log_warn "TEST_WORKER_USE_MQTTS=true, aber Broker-CA fehlt lokal: ${ca_file}"
  fi
fi

log_info "Dummy Worker Logs, letzte 120 Zeilen"
docker_cmd logs "${TEST_WORKER_CONTAINER_NAME}" --tail 120 || true

log_info "Dummy worker check completed: ${TEST_WORKER_ID}"
