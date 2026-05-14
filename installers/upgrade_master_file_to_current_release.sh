#!/usr/bin/env bash
set -euo pipefail

# Updates release-bound image tags in an existing master file.
# Useful when upgrading from v01.8.1/v01.8.4 to this release without regenerating secrets.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"

master_file="${PROXY_GATEWAY_MASTER_PASSWORD_FILE:-${DEFAULT_MASTER_PASSWORD_FILE}}"
if [ ! -f "${master_file}" ]; then
  log_error "Master file not found: ${master_file}"
  exit 2
fi

if [ "${DRY_RUN}" = "true" ]; then
  log_info "Master file would be updated to current release images: ${master_file}"
  log_info "PROXY_IMAGE=product-proxy-gateway:${RELEASE_VERSION}"
  log_info "TEST_WORKER_IMAGE=product-proxy-dummy-worker:${RELEASE_VERSION}"
  log_info "TEST_CLIENT_IMAGE=product-proxy-test-client:${RELEASE_VERSION}"
  log_info "TEST_WORKER_RUNTIME_VERSION=dummy-${RELEASE_VERSION}"
  log_info "TEST_CLIENT_COMMAND_VALUE=proxy-gateway-${RELEASE_VERSION}-live-test"
  exit 0
fi

backup_file="${master_file}.bak.$(date +%Y%m%d_%H%M%S)"
cp "${master_file}" "${backup_file}"

set_or_append_var() {
  local key="$1"
  local value="$2"
  if grep -qE "^${key}=" "${master_file}"; then
    sed -i -E "s#^${key}=.*#${key}=${value}#" "${master_file}"
  else
    printf '\n%s=%s\n' "${key}" "${value}" >>"${master_file}"
  fi
}

set_or_append_var PROXY_IMAGE "product-proxy-gateway:${RELEASE_VERSION}"
set_or_append_var TEST_WORKER_IMAGE "product-proxy-dummy-worker:${RELEASE_VERSION}"
set_or_append_var TEST_CLIENT_IMAGE "product-proxy-test-client:${RELEASE_VERSION}"
set_or_append_var TEST_WORKER_RUNTIME_VERSION "dummy-${RELEASE_VERSION}"
set_or_append_var TEST_CLIENT_COMMAND_VALUE "proxy-gateway-${RELEASE_VERSION}-live-test"

chmod 600 "${master_file}"
log_info "Master file updated: ${master_file}"
log_info "Backup created: ${backup_file}"
