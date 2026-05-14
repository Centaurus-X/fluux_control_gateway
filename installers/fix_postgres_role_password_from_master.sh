#!/usr/bin/env bash
set -euo pipefail

# Repariert PostgreSQL-TCP-Login nach wiederverwendetem persistentem Docker-Volume.
# Hintergrund: POSTGRES_PASSWORD wird vom offiziellen Postgres-Image nur beim ersten
# Initialisieren des Datenverzeichnisses angewendet. Bei altem Volume kann die
# The master file may already contain a new password while the DB role still
# uses the old password.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "${SCRIPT_DIR}/common.sh"

parse_common_args "$@"
load_master_passwords

read_value_if_missing POSTGRES_DB "PostgreSQL Datenbank" "proxy_gateway_test"
read_value_if_missing POSTGRES_USER "PostgreSQL User" "proxy_gateway_test"
read_secret_if_missing POSTGRES_PASSWORD "PostgreSQL password" ""
read_value_if_missing POSTGRES_CONTAINER_NAME "PostgreSQL Container" "postgres-proxy-gateway-preprod"
resolve_postgres_login_password

ensure_docker_engine
print_docker_access_hint

container_name="${POSTGRES_CONTAINER_NAME}"
log_info "Checking PostgreSQL container: ${container_name}"
docker_cmd exec "${container_name}" pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"

sync_postgres_role_password_from_master "${container_name}" "${POSTGRES_USER}" "${POSTGRES_DB}" "${POSTGRES_LOGIN_PASSWORD}"
check_postgres_tcp_auth_in_container "${container_name}" "${POSTGRES_USER}" "${POSTGRES_DB}" "${POSTGRES_LOGIN_PASSWORD}"

log_info "PostgreSQL role password was successfully synchronized with the master file."
