#!/usr/bin/env bash
set -euo pipefail

# Installs and starts PostgreSQL for the Proxy Gateway test system.
# Target host v01.8.7: 192.168.0.118
# v01.8.7 korrigiert persistent wiederverwendete Volumes:
# The effective role password is synchronized with the master file after startup
# and then verified through TCP password authentication.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing POSTGRES_HOST "PostgreSQL Host/IP" "192.168.0.118"
read_value_if_missing POSTGRES_DB "PostgreSQL Datenbank" "proxy_gateway_test"
read_value_if_missing POSTGRES_USER "PostgreSQL User" "proxy_gateway_test"
read_secret_if_missing POSTGRES_PASSWORD "PostgreSQL password" ""
read_value_if_missing PREPROD_ADMIN_USERNAME "Preprod Admin User" "admin"
read_secret_if_missing PREPROD_ADMIN_PASSWORD "Preprod admin password" ""
read_value_if_missing PREPROD_ENGINEER_USERNAME "Preprod Engineer User" "engineer"
read_secret_if_missing PREPROD_ENGINEER_PASSWORD "Preprod engineer password" ""
resolve_postgres_login_password

ensure_docker_engine
ensure_python3
print_docker_access_hint

POSTGRES_ENV_FILE="${PROJECT_ROOT}/docker/postgres/.env.postgres-local"
write_file_atomically "${POSTGRES_ENV_FILE}" <<EOF_ENV
TZ=${TZ:-Europe/Berlin}
POSTGRES_IMAGE=${POSTGRES_IMAGE:-postgres:16}
POSTGRES_CONTAINER_NAME=${POSTGRES_CONTAINER_NAME:-postgres-proxy-gateway-preprod}
POSTGRES_DB=${POSTGRES_DB}
POSTGRES_USER=${POSTGRES_USER}
POSTGRES_PASSWORD=${POSTGRES_LOGIN_PASSWORD}
POSTGRES_PORT=${POSTGRES_PORT:-5432}
POSTGRES_DATA_VOLUME=${POSTGRES_DATA_VOLUME:-postgres_proxy_gateway_preprod_data}
EOF_ENV
secure_file_for_invoking_user "${POSTGRES_ENV_FILE}" 600
log_info "PostgreSQL ENV created: ${POSTGRES_ENV_FILE}"

compose_up_detached "${POSTGRES_ENV_FILE}" "${PROJECT_ROOT}/docker/postgres/docker-compose.postgres-local.yml"

if [ "${DRY_RUN}" = "true" ]; then
  log_info "Migrations, role password sync, TCP auth check and user password seeding would be applied in the PostgreSQL container."
  exit 0
fi

container_name="${POSTGRES_CONTAINER_NAME:-postgres-proxy-gateway-preprod}"
log_info "Waiting for PostgreSQL container: ${container_name}"
for _ in $(seq 1 60); do
  if docker_cmd exec "${container_name}" pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

docker_cmd exec "${container_name}" pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"

sync_postgres_role_password_from_master "${container_name}" "${POSTGRES_USER}" "${POSTGRES_DB}" "${POSTGRES_LOGIN_PASSWORD}"
check_postgres_tcp_auth_in_container "${container_name}" "${POSTGRES_USER}" "${POSTGRES_DB}" "${POSTGRES_LOGIN_PASSWORD}"

log_info "Applying Proxy Gateway migrations idempotently in sorted order."
for migration_sql in "${PROJECT_ROOT}"/docker/postgres/init/*.sql; do
  if [ ! -f "${migration_sql}" ]; then
    continue
  fi
  log_info "Migration: ${migration_sql}"
  docker_cmd exec -i "${container_name}" psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" < "${migration_sql}"
done

admin_sql="$(PYTHONPATH="${PROJECT_ROOT}/product_proxy/src" python3 "${PROJECT_ROOT}/scripts/make_set_user_password_sql.py" "${PREPROD_ADMIN_USERNAME}" "${PREPROD_ADMIN_PASSWORD}")"
engineer_sql="$(PYTHONPATH="${PROJECT_ROOT}/product_proxy/src" python3 "${PROJECT_ROOT}/scripts/make_set_user_password_sql.py" "${PREPROD_ENGINEER_USERNAME}" "${PREPROD_ENGINEER_PASSWORD}")"
printf '%s\n%s\n' "${admin_sql}" "${engineer_sql}" | docker_cmd exec -i "${container_name}" psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"

log_info "PostgreSQL test system ready: ${POSTGRES_HOST}:${POSTGRES_PORT:-5432}/${POSTGRES_DB}"
log_info "PostgreSQL TCP login verified for user: ${POSTGRES_USER}"
log_info "Admin login for proxy test: ${PREPROD_ADMIN_USERNAME} / $(mask_secret_for_log "${PREPROD_ADMIN_PASSWORD}")"
