#!/usr/bin/env bash
set -euo pipefail

# Installs the Docker client test system and optionally runs the WebSocket E2E test.
# Target host v01.8.7: 192.168.0.3

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

RUN_TEST="true"
remaining_args=()
while [ $# -gt 0 ]; do
  case "$1" in
    --no-run)
      RUN_TEST="false"
      shift
      ;;
    *)
      remaining_args+=("$1")
      shift
      ;;
  esac
done
parse_common_args "${remaining_args[@]}"
load_master_passwords

read_value_if_missing CLIENT_TEST_HOST "Client Test Host/IP" "192.168.0.3"
read_value_if_missing PROXY_HOST "Proxy Host/IP" "192.168.0.26"
read_value_if_missing TEST_CLIENT_ID "Test Client ID" "engineering_client"
read_value_if_missing TEST_CLIENT_WORKER_ID "Test Worker ID" "worker_fn_01"
read_value_if_missing TEST_CLIENT_AUTH_METHOD "Test Auth Method" "postgres_password"
if [ "${TEST_CLIENT_AUTH_METHOD}" = "postgres_password" ]; then
  read_value_if_missing TEST_CLIENT_USERNAME "Test Client Username" "admin"
  read_secret_if_missing TEST_CLIENT_PASSWORD "Test client password" ""
fi

ensure_docker_engine
print_docker_access_hint
normalize_release_image_var TEST_CLIENT_IMAGE "product-proxy-test-client" "product-proxy-test-client:${RELEASE_VERSION}"
show_effective_release_image_var TEST_CLIENT_IMAGE

CLIENT_ENV_FILE="${PROJECT_ROOT}/docker/client/.env.client-test"
write_file_atomically "${CLIENT_ENV_FILE}" <<EOF_ENV
TZ=${TZ:-Europe/Berlin}
TEST_CLIENT_IMAGE=${TEST_CLIENT_IMAGE}
TEST_CLIENT_CONTAINER_NAME=${TEST_CLIENT_CONTAINER_NAME:-product-proxy-test-client}
TEST_PROXY_WS_URL=ws://${PROXY_HOST}:${PROXY_WEBSOCKET_PORT:-8765}
TEST_CLIENT_ID=${TEST_CLIENT_ID}
TEST_CLIENT_AUTH_METHOD=${TEST_CLIENT_AUTH_METHOD}
TEST_CLIENT_USERNAME=${TEST_CLIENT_USERNAME:-}
TEST_CLIENT_PASSWORD=${TEST_CLIENT_PASSWORD:-}
TEST_CLIENT_DEV_TOKEN=${TEST_CLIENT_DEV_TOKEN:-dev-engineering-token-change-me}
TEST_CLIENT_SESSION_TOKEN=${TEST_CLIENT_SESSION_TOKEN:-}
TEST_CLIENT_WORKER_ID=${TEST_CLIENT_WORKER_ID}
TEST_CLIENT_DOMAIN=${TEST_CLIENT_DOMAIN:-runtime}
TEST_CLIENT_TIMEOUT=${TEST_CLIENT_TIMEOUT:-30}
TEST_CLIENT_COMMAND_VALUE=${TEST_CLIENT_COMMAND_VALUE:-proxy-gateway-${RELEASE_VERSION}-live-test}
EOF_ENV
secure_file_for_invoking_user "${CLIENT_ENV_FILE}" 600
log_info "Client ENV created: ${CLIENT_ENV_FILE}"

compose_file="${PROJECT_ROOT}/docker/client/docker-compose.client-test.yml"
compose_build "${CLIENT_ENV_FILE}" "${compose_file}"
if [ "${RUN_TEST}" = "true" ]; then
  compose_run_rm "${CLIENT_ENV_FILE}" "${compose_file}" client-test
else
  log_info "Client-Test wurde nicht executed. Starte manuell mit:"
  log_info "docker compose --env-file ${CLIENT_ENV_FILE} -f ${compose_file} run --rm client-test"
fi
