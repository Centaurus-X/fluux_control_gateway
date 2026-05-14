#!/usr/bin/env bash
set -euo pipefail

# Checks PostgreSQL for the Proxy Gateway.
# v01.8.7 explicitly checks TCP password authentication.
# No password output. The script automatically uses docker or sudo docker.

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

run_psql() {
  local sql="$1"
  docker_cmd exec "${POSTGRES_CONTAINER_NAME}" \
    psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -c "${sql}"
}

run_psql_tuples() {
  local sql="$1"
  docker_cmd exec "${POSTGRES_CONTAINER_NAME}" \
    psql -v ON_ERROR_STOP=1 -At -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -c "${sql}"
}

log_info "Docker-Containerstatus PostgreSQL"
docker_cmd ps --filter "name=^/${POSTGRES_CONTAINER_NAME}$" \
  --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'

wait_for_container_ready "${POSTGRES_CONTAINER_NAME}" 10 2

log_info "Docker-Health PostgreSQL"
docker_cmd inspect "${POSTGRES_CONTAINER_NAME}" \
  --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}'

log_info "pg_isready"
docker_cmd exec "${POSTGRES_CONTAINER_NAME}" \
  pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"

check_postgres_tcp_auth_in_container "${POSTGRES_CONTAINER_NAME}" "${POSTGRES_USER}" "${POSTGRES_DB}" "${POSTGRES_LOGIN_PASSWORD}"

log_info "Schema-Tabellen proxy_gateway"
run_psql '\dt proxy_gateway.*'

if [ "${DRY_RUN}" = "true" ]; then
  log_info "Dry run completed; required SQL table validation was not executed."
  exit 0
fi

log_info "Checking required tables"
missing_tables="$(
  run_psql_tuples "
    with required(table_name) as (
      values
        ('users'),
        ('roles'),
        ('user_roles'),
        ('sessions'),
        ('acl_rules'),
        ('audit_log'),
        ('proxies'),
        ('workers'),
        ('clients'),
        ('client_connections')
    )
    select required.table_name
    from required
    left join information_schema.tables existing
      on existing.table_schema = 'proxy_gateway'
     and existing.table_name = required.table_name
    where existing.table_name is null
    order by required.table_name;
  "
)"

if [ -n "${missing_tables}" ]; then
  log_error "Fehlende PostgreSQL-Pflichttabellen:"
  printf '%s\n' "${missing_tables}" >&2
  exit 20
fi

log_info "Tabellenbeschreibung proxy_gateway.proxies"
run_psql '\d proxy_gateway.proxies'

log_info "Tabellenbeschreibung proxy_gateway.workers"
run_psql '\d proxy_gateway.workers'

log_info "Tabellenbeschreibung proxy_gateway.client_connections"
run_psql '\d proxy_gateway.client_connections'

log_info "Current proxy registry entries"
run_psql "select proxy_id, status, last_seen_at, metadata_json from proxy_gateway.proxies order by last_seen_at desc nulls last limit 20;"

log_info "Current worker registry entries"
run_psql "select worker_id, status, last_seen_at, capabilities_json, last_presence_json from proxy_gateway.workers order by last_seen_at desc nulls last limit 20;"

log_info "Current client connection entries"
run_psql "select session_id, client_id, proxy_id, connected, connected_at, disconnected_at, last_seen_at from proxy_gateway.client_connections order by last_seen_at desc nulls last limit 20;"

log_info "PostgreSQL check completed successfully."
