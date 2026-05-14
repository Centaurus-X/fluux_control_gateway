#!/usr/bin/env bash
set -euo pipefail

# Entfernt alte lokale Testcontainer und optional Testvolumes.
# Das Skript nutzt automatisch docker oder sudo docker.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

REMOVE_VOLUMES="false"

print_help() {
  cat <<'HELP'
Usage:
  bash installers/cleanup_docker_tests.sh [--remove-volumes] [--dry-run]

Optionen:
  --remove-volumes  Also removes known test/preproduction volumes.
  --dry-run         Shows Docker commands without executing them.
  -h, --help        Hilfe anzeigen.
HELP
}

while [ $# -gt 0 ]; do
  case "$1" in
    --remove-volumes)
      REMOVE_VOLUMES="true"
      shift
      ;;
    --dry-run)
      DRY_RUN="true"
      shift
      ;;
    --help|-h)
      print_help
      exit 0
      ;;
    *)
      log_error "Unbekannter Parameter: $1"
      print_help >&2
      exit 2
      ;;
  esac
done

print_docker_access_hint

containers=(
  emqx-mqtt01
  hivemq-mqtt01
  postgres-proxy-gateway-preprod
  postgres-proxy-gateway-local
  product-proxy-gateway-pn01
  product-proxy-dummy-worker-fn01
  product-proxy-test-client
)

volumes=(
  emqx_mqtt01_preprod_data
  emqx_mqtt01_preprod_log
  emqx_mqtt01_data
  emqx_mqtt01_log
  hivemq_mqtt01_preprod_data
  hivemq_mqtt01_preprod_log
  postgres_proxy_gateway_preprod_data
  postgres_proxy_gateway_test_data
  postgres_proxy_gateway_data
)

log_info "Stoppe und entferne bekannte Proxy-Gateway-Testcontainer."
for container_name in "${containers[@]}"; do
  if [ "${DRY_RUN}" = "true" ]; then
    docker_cmd rm -f "${container_name}"
    continue
  fi
  if docker_cmd rm -f "${container_name}" >/dev/null 2>&1; then
    log_info "Container entfernt: ${container_name}"
  else
    log_info "Container is not present or already removed: ${container_name}"
  fi
done

log_info "Bereinige ungenutzte Docker-Netzwerke."
docker_cmd network prune -f

if [ "${REMOVE_VOLUMES}" = "true" ]; then
  log_warn "Entferne bekannte Test-/Preproduction-Volumes. Daten gehen dabei verloren."
  for volume_name in "${volumes[@]}"; do
    if [ "${DRY_RUN}" = "true" ]; then
      docker_cmd volume rm "${volume_name}"
      continue
    fi
    if docker_cmd volume rm "${volume_name}" >/dev/null 2>&1; then
      log_info "Volume entfernt: ${volume_name}"
    else
      log_info "Volume nicht vorhanden oder noch in Benutzung: ${volume_name}"
    fi
  done
else
  log_info "Volumes were intentionally not removed. Use --remove-volumes for a fresh data state."
fi

log_info "Docker-Testbereinigung completed."
