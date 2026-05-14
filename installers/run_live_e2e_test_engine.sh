#!/usr/bin/env bash
set -euo pipefail

# Multi-VM test engine for the Product Proxy Gateway live test.
# Runs check scripts and the client E2E test through SSH on the target hosts.
# Requirement: the release directory and production_master_passwords.env
# must exist on all participating hosts at the same path.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

REMOTE_USER="${USER:-}"
REMOTE_ROOT="/opt/product_proxy_gateway_v01_8_7"
RUN_BASE_CHECKS="true"
RUN_CLIENT_TEST="true"
RUN_RESTART_TESTS="false"
RUN_POSTGRES_RESTART="false"
SSH_OPTIONS="-o BatchMode=no -o StrictHostKeyChecking=accept-new"

print_engine_help() {
  cat <<'HELP'
Live E2E Test Engine v01.8.7

Additional options:
  --remote-user USER        SSH user for all target hosts. Default: current user.
  --remote-root PATH        Release-Pfad auf allen Target hosts. Default: /opt/product_proxy_gateway_v01_8_7.
  --skip-base-checks        Skip PostgreSQL/MQTT/Proxy/Worker checks.
  --skip-client-test        Skip client end-to-end test.
  --with-restart-tests      Run proxy, worker and MQTT restart tests followed by a client test.
  --with-postgres-restart   Test PostgreSQL restart plus controlled proxy restart.
  --ssh-options TEXT        Override SSH options.

Common options:
  --dry-run
  --skip-docker-install
  --master-password-file PATH
HELP
}

engine_args=()
while [ $# -gt 0 ]; do
  case "$1" in
    --remote-user)
      REMOTE_USER="$2"
      shift 2
      ;;
    --remote-root)
      REMOTE_ROOT="$2"
      shift 2
      ;;
    --skip-base-checks)
      RUN_BASE_CHECKS="false"
      shift
      ;;
    --skip-client-test)
      RUN_CLIENT_TEST="false"
      shift
      ;;
    --with-restart-tests)
      RUN_RESTART_TESTS="true"
      shift
      ;;
    --with-postgres-restart)
      RUN_POSTGRES_RESTART="true"
      shift
      ;;
    --ssh-options)
      SSH_OPTIONS="$2"
      shift 2
      ;;
    --help|-h)
      print_engine_help
      exit 0
      ;;
    *)
      engine_args+=("$1")
      shift
      ;;
  esac
done

parse_common_args "${engine_args[@]}"
load_master_passwords

read_value_if_missing POSTGRES_HOST "PostgreSQL Host/IP" "192.168.0.118"
read_value_if_missing MQTT_HOST "MQTT Broker Host/IP" "192.168.0.31"
read_value_if_missing PROXY_HOST "Proxy Host/IP" "192.168.0.26"
read_value_if_missing WORKER_TEST_HOST "Worker Test Host/IP" "192.168.0.80"
read_value_if_missing CLIENT_TEST_HOST "Client Test Host/IP" "192.168.0.3"
read_value_if_missing POSTGRES_CONTAINER_NAME "PostgreSQL Container Name" "postgres-proxy-gateway-preprod"
read_value_if_missing EMQX_CONTAINER_NAME "EMQX Container Name" "emqx-mqtt01"
read_value_if_missing PROXY_CONTAINER_NAME "Proxy Container Name" "product-proxy-gateway-pn01"
read_value_if_missing TEST_WORKER_CONTAINER_NAME "Worker Container Name" "product-proxy-dummy-worker-fn01"

ssh_target() {
  local host="$1"
  if [ -n "${REMOTE_USER}" ]; then
    printf '%s@%s' "${REMOTE_USER}" "${host}"
  else
    printf '%s' "${host}"
  fi
}

remote_run() {
  local label="$1"
  local host="$2"
  local command_text="$3"
  local target=""
  local remote_command=""
  local quoted_remote_command=""
  target="$(ssh_target "${host}")"
  printf -v remote_command 'cd %q && %s' "${REMOTE_ROOT}" "${command_text}"
  quoted_remote_command="$(printf '%q' "${remote_command}")"
  log_info "${label}: ${target}"
  if [ "${DRY_RUN}" = "true" ]; then
    printf '[DRY-RUN ssh] %s %s bash -lc %s\n' "${SSH_OPTIONS}" "${target}" "${quoted_remote_command}"
    return 0
  fi
  # shellcheck disable=SC2086
  ssh ${SSH_OPTIONS} "${target}" "bash -lc ${quoted_remote_command}"
}

remote_docker_restart_command() {
  local container_name="$1"
  printf 'if docker info >/dev/null 2>&1; then docker restart %q; else sudo docker restart %q; fi' "${container_name}" "${container_name}"
}

run_client_e2e() {
  local log_name="$1"
  remote_run "Client E2E ${log_name}" "${CLIENT_TEST_HOST}" \
    "set -o pipefail; sudo bash installers/install_client_test_system.sh --master-password-file config/production_master_passwords.env --skip-docker-install | tee ${log_name}; exit \${PIPESTATUS[0]}"
}

log_info "Live E2E Test Engine starts for ${RELEASE_VERSION}."
log_info "Hosts: PG=${POSTGRES_HOST}, MQTT=${MQTT_HOST}, Proxy=${PROXY_HOST}, Worker=${WORKER_TEST_HOST}, Client=${CLIENT_TEST_HOST}"

if [ "${RUN_BASE_CHECKS}" = "true" ]; then
  remote_run "PostgreSQL Check" "${POSTGRES_HOST}" \
    "bash installers/check_postgres_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  remote_run "MQTT Check" "${MQTT_HOST}" \
    "bash installers/check_mqtt_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  remote_run "Proxy Check" "${PROXY_HOST}" \
    "bash installers/check_proxy_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  remote_run "Worker Check" "${WORKER_TEST_HOST}" \
    "bash installers/check_worker_test_system.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
fi

if [ "${RUN_CLIENT_TEST}" = "true" ]; then
  run_client_e2e "client_e2e_${RELEASE_VERSION}.log"
fi

if [ "${RUN_RESTART_TESTS}" = "true" ]; then
  remote_run "Proxy Restart + Check" "${PROXY_HOST}" \
    "$(remote_docker_restart_command "${PROXY_CONTAINER_NAME}"); sleep 15; bash installers/check_proxy_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  run_client_e2e "client_e2e_after_proxy_restart_${RELEASE_VERSION}.log"

  remote_run "Worker Restart + Check" "${WORKER_TEST_HOST}" \
    "$(remote_docker_restart_command "${TEST_WORKER_CONTAINER_NAME}"); sleep 15; bash installers/check_worker_test_system.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  run_client_e2e "client_e2e_after_worker_restart_${RELEASE_VERSION}.log"

  remote_run "MQTT Restart + Check" "${MQTT_HOST}" \
    "$(remote_docker_restart_command "${EMQX_CONTAINER_NAME}"); sleep 30; bash installers/check_mqtt_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  remote_run "Proxy Check nach MQTT Restart" "${PROXY_HOST}" \
    "bash installers/check_proxy_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  remote_run "Worker Check nach MQTT Restart" "${WORKER_TEST_HOST}" \
    "bash installers/check_worker_test_system.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  run_client_e2e "client_e2e_after_mqtt_restart_${RELEASE_VERSION}.log"
fi

if [ "${RUN_POSTGRES_RESTART}" = "true" ]; then
  remote_run "PostgreSQL Restart + Check" "${POSTGRES_HOST}" \
    "$(remote_docker_restart_command "${POSTGRES_CONTAINER_NAME}"); sleep 20; bash installers/check_postgres_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  remote_run "Kontrollierter Proxy Restart nach PostgreSQL Restart" "${PROXY_HOST}" \
    "$(remote_docker_restart_command "${PROXY_CONTAINER_NAME}"); sleep 15; bash installers/check_proxy_server.sh --master-password-file config/production_master_passwords.env --skip-docker-install"
  run_client_e2e "client_e2e_after_postgres_restart_${RELEASE_VERSION}.log"
fi

log_info "Live E2E Test Engine completed."
