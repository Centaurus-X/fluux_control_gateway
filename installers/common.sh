#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_MASTER_PASSWORD_FILE="${PROJECT_ROOT}/config/production_master_passwords.env"
RELEASE_VERSION="v01.8.7"
DRY_RUN="false"
SKIP_DOCKER_INSTALL="false"

log_info() {
  printf '[INFO] %s\n' "$*"
}

log_warn() {
  printf '[WARN] %s\n' "$*" >&2
}

log_error() {
  printf '[ERROR] %s\n' "$*" >&2
}

run_cmd() {
  if [ "${DRY_RUN}" = "true" ]; then
    printf '[DRY-RUN]'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

run_root() {
  if [ "${DRY_RUN}" = "true" ]; then
    printf '[DRY-RUN root]'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  else
    sudo "$@"
  fi
}


# Runs Docker commands robustly.
# Background: production hosts often do not allow the SSH user direct access to the
# Docker group. In that case `docker ...` without sudo is not permitted. This wrapper
# first tries direct Docker access and then falls back cleanly to
# `sudo docker ...`. Installer and check scripts therefore remain usable
# for root and normal SSH users.
docker_cmd() {
  if [ "${DRY_RUN}" = "true" ]; then
    printf '[DRY-RUN docker]'
    local arg=""
    local display_arg=""
    for arg in "$@"; do
      display_arg="${arg}"
      case "${display_arg}" in
        PGPASSWORD=*|*PASSWORD=*|*SECRET=*|*TOKEN=*)
          display_arg="${display_arg%%=*}=***masked***"
          ;;
      esac
      printf ' %q' "${display_arg}"
    done
    printf '\n'
    return 0
  fi
  if ! command -v docker >/dev/null 2>&1; then
    log_error "Docker CLI wurde nicht gefunden."
    return 127
  fi
  if [ "$(id -u)" -eq 0 ]; then
    docker "$@"
    return $?
  fi
  if docker info >/dev/null 2>&1; then
    docker "$@"
    return $?
  fi
  sudo docker "$@"
}

docker_compose_cmd() {
  docker_cmd compose "$@"
}

print_docker_access_hint() {
  if [ "$(id -u)" -eq 0 ]; then
    return 0
  fi
  if docker info >/dev/null 2>&1; then
    return 0
  fi
  log_warn "Direct Docker access is not allowed for user ${USER:-unknown} using sudo docker."
  log_warn "Optional permanent fix: sudo usermod -aG docker \"$USER\" && neu per SSH anmelden."
}

parse_common_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --dry-run)
        DRY_RUN="true"
        shift
        ;;
      --skip-docker-install)
        SKIP_DOCKER_INSTALL="true"
        shift
        ;;
      --master-password-file)
        if [ $# -lt 2 ]; then
          log_error "--master-password-file requires a path"
          exit 2
        fi
        PROXY_GATEWAY_MASTER_PASSWORD_FILE="$2"
        export PROXY_GATEWAY_MASTER_PASSWORD_FILE
        shift 2
        ;;
      --help|-h)
        print_common_help
        exit 0
        ;;
      *)
        log_error "Unbekannter Parameter: $1"
        exit 2
        ;;
    esac
  done
}

print_common_help() {
  cat <<'HELP'
Common options:
  --dry-run                  Befehle anzeigen, aber nichts installieren/starten.
  --skip-docker-install       Skip Docker installation.
  --master-password-file PATH Load central password/topology file.
HELP
}

load_master_passwords() {
  local password_file="${PROXY_GATEWAY_MASTER_PASSWORD_FILE:-${DEFAULT_MASTER_PASSWORD_FILE}}"
  if [ -f "${password_file}" ]; then
    set -a
    # shellcheck disable=SC1090
    . "${password_file}"
    set +a
    log_info "Loaded master password/topology file: ${password_file}"
    return 0
  fi
  log_warn "No master password file found: ${password_file}"
  log_warn "Missing required values will be requested interactively if a TTY is available."
}

read_secret_if_missing() {
  local var_name="$1"
  local prompt_text="$2"
  local fallback_value="${3:-}"
  local current_value="${!var_name:-}"
  if [ -n "${current_value}" ]; then
    return 0
  fi
  if [ -n "${fallback_value}" ]; then
    printf -v "${var_name}" '%s' "${fallback_value}"
    export "${var_name}"
    return 0
  fi
  if [ -t 0 ]; then
    local first=""
    local second=""
    read -r -s -p "${prompt_text}: " first
    printf '\n'
    read -r -s -p "${prompt_text} wiederholen: " second
    printf '\n'
    if [ "${first}" != "${second}" ]; then
      log_error "Input values do not match: ${var_name}"
      exit 3
    fi
    printf -v "${var_name}" '%s' "${first}"
    export "${var_name}"
    return 0
  fi
  log_error "Required value is missing and no TTY is available for input: ${var_name}"
  exit 3
}

read_value_if_missing() {
  local var_name="$1"
  local prompt_text="$2"
  local fallback_value="${3:-}"
  local current_value="${!var_name:-}"
  if [ -n "${current_value}" ]; then
    return 0
  fi
  if [ -n "${fallback_value}" ]; then
    printf -v "${var_name}" '%s' "${fallback_value}"
    export "${var_name}"
    return 0
  fi
  if [ -t 0 ]; then
    local value=""
    read -r -p "${prompt_text}: " value
    printf -v "${var_name}" '%s' "${value}"
    export "${var_name}"
    return 0
  fi
  log_error "Required value is missing and no TTY is available for input: ${var_name}"
  exit 3
}

ensure_python3() {
  if command -v python3 >/dev/null 2>&1; then
    return 0
  fi
  run_root apt-get update
  run_root apt-get install -y python3
}

ensure_docker_engine() {
  if [ "${SKIP_DOCKER_INSTALL}" = "true" ]; then
    log_info "Skipping Docker installation."
    return 0
  fi
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    log_info "Docker Engine and Docker Compose plugin are already available."
    return 0
  fi
  log_info "Installing Docker Engine and Docker Compose plugin from the official Docker APT repository."
  run_root apt-get update
  run_root apt-get install -y ca-certificates curl gnupg lsb-release
  run_root install -m 0755 -d /etc/apt/keyrings
  if [ ! -f /etc/apt/keyrings/docker.asc ]; then
    if [ "${DRY_RUN}" = "true" ]; then
      log_info "Docker GPG key would be written to /etc/apt/keyrings/docker.asc geschrieben."
    else
      curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo tee /etc/apt/keyrings/docker.asc >/dev/null
      sudo chmod a+r /etc/apt/keyrings/docker.asc
    fi
  fi
  local codename="$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")"
  if [ -z "${codename}" ]; then
    codename="$(lsb_release -cs)"
  fi
  local arch="$(dpkg --print-architecture)"
  local repo_line="deb [arch=${arch} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${codename} stable"
  if [ "${DRY_RUN}" = "true" ]; then
    log_info "Docker APT repository would be configured: ${repo_line}"
  else
    printf '%s\n' "${repo_line}" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  fi
  run_root apt-get update
  run_root apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  run_root systemctl enable docker
  run_root systemctl start docker
}

ensure_openssl_cli() {
  if command -v openssl >/dev/null 2>&1; then
    return 0
  fi
  run_root apt-get update
  run_root apt-get install -y openssl ca-certificates
}

compose_up_detached() {
  local env_file="$1"
  local compose_file="$2"
  shift 2
  docker_compose_cmd --env-file "${env_file}" -f "${compose_file}" up -d "$@"
}

compose_build() {
  local env_file="$1"
  local compose_file="$2"
  shift 2
  docker_compose_cmd --env-file "${env_file}" -f "${compose_file}" build "$@"
}

compose_run_rm() {
  local env_file="$1"
  local compose_file="$2"
  shift 2
  docker_compose_cmd --env-file "${env_file}" -f "${compose_file}" run --rm "$@"
}

write_file_atomically() {
  local target_file="$1"
  local temp_file="${target_file}.tmp"
  if [ "${DRY_RUN}" = "true" ]; then
    log_info "File would be written: ${target_file}"
    cat >/dev/null
    return 0
  fi
  mkdir -p "$(dirname "${target_file}")"
  cat > "${temp_file}"
  mv "${temp_file}" "${target_file}"
}

secure_file_for_invoking_user() {
  local target_file="$1"
  local mode="${2:-600}"
  if [ ! -f "${target_file}" ]; then
    return 0
  fi
  if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_UID:-}" ] && [ -n "${SUDO_GID:-}" ]; then
    chown "${SUDO_UID}:${SUDO_GID}" "${target_file}"
  fi
  chmod "${mode}" "${target_file}"
}

mask_secret_for_log() {
  local value="${1:-}"
  if [ -z "${value}" ]; then
    printf '<empty>'
    return 0
  fi
  printf '********'
}


normalize_release_image_var() {
  local var_name="$1"
  local local_image_name="$2"
  local default_image="$3"
  local current_value="${!var_name:-}"
  local image_leaf=""
  local expected_leaf="${local_image_name}:${RELEASE_VERSION}"

  if [ -z "${current_value}" ]; then
    printf -v "${var_name}" '%s' "${default_image}"
    export "${var_name}"
    return 0
  fi

  if [ "${RESPECT_MASTER_IMAGE_TAGS:-false}" = "true" ]; then
    log_info "${var_name} is taken from the master file: ${current_value}"
    return 0
  fi

  image_leaf="${current_value##*/}"
  case "${image_leaf}" in
    "${local_image_name}:"*)
      if [ "${image_leaf}" != "${expected_leaf}" ]; then
        log_warn "${var_name} verweist auf anderes Release (${current_value}); setze auf ${default_image}."
        log_warn "If this is intentional, set RESPECT_MASTER_IMAGE_TAGS=true in the master file."
        printf -v "${var_name}" '%s' "${default_image}"
        export "${var_name}"
      fi
      ;;
  esac
}

show_effective_release_image_var() {
  local var_name="$1"
  local value="${!var_name:-}"
  if [ -n "${value}" ]; then
    log_info "Effektives Image ${var_name}=${value}"
  fi
}

resolve_postgres_login_password() {
  POSTGRES_LOGIN_PASSWORD="${PROXY_POSTGRES_PASSWORD:-${POSTGRES_PASSWORD:-}}"
  if [ -z "${POSTGRES_LOGIN_PASSWORD}" ]; then
    log_error "PostgreSQL login password is missing. Set POSTGRES_PASSWORD or PROXY_POSTGRES_PASSWORD in the master file."
    exit 3
  fi
  if [ -n "${POSTGRES_PASSWORD:-}" ] && [ -n "${PROXY_POSTGRES_PASSWORD:-}" ] && [ "${POSTGRES_PASSWORD}" != "${PROXY_POSTGRES_PASSWORD}" ]; then
    log_warn "POSTGRES_PASSWORD and PROXY_POSTGRES_PASSWORD differ; using PROXY_POSTGRES_PASSWORD as TCP login password."
  fi
  export POSTGRES_LOGIN_PASSWORD
}

sync_postgres_role_password_from_master() {
  local container_name="$1"
  local role_name="$2"
  local database_name="$3"
  local role_password="$4"
  log_info "Synchronizing PostgreSQL role password for TCP login: ${role_name}"
  docker_cmd exec -i "${container_name}" \
    psql -v ON_ERROR_STOP=1 \
      -U "${role_name}" \
      -d "${database_name}" \
      -v role_name="${role_name}" \
      -v role_password="${role_password}" <<'SQL_SYNC_POSTGRES_PASSWORD'
ALTER ROLE :"role_name" WITH LOGIN PASSWORD :'role_password';
SQL_SYNC_POSTGRES_PASSWORD
}

check_postgres_tcp_auth_in_container() {
  local container_name="$1"
  local role_name="$2"
  local database_name="$3"
  local role_password="$4"
  log_info "Checking PostgreSQL TCP password authentication inside the container via 127.0.0.1:5432."
  docker_cmd exec \
    -e PGPASSWORD="${role_password}" \
    "${container_name}" \
    psql \
      -v ON_ERROR_STOP=1 \
      -h 127.0.0.1 \
      -p 5432 \
      -U "${role_name}" \
      -d "${database_name}" \
      -c 'select current_user, current_database(), inet_server_addr(), inet_server_port();'
}

check_postgres_tcp_auth_from_host_with_postgres_image() {
  local postgres_image="$1"
  local postgres_host="$2"
  local postgres_port="$3"
  local postgres_user="$4"
  local postgres_db="$5"
  local postgres_password="$6"
  log_info "Checking PostgreSQL TCP password authentication from the current host to ${postgres_host}:${postgres_port}."
  docker_cmd run --rm --network host \
    -e PGPASSWORD="${postgres_password}" \
    "${postgres_image}" \
    psql \
      -h "${postgres_host}" \
      -p "${postgres_port}" \
      -U "${postgres_user}" \
      -d "${postgres_db}" \
      -v ON_ERROR_STOP=1 \
      -c 'select current_user, current_database(), inet_server_addr(), inet_server_port();'
}

is_ip_address() {
  local value="$1"
  case "${value}" in
    *[!0-9.]*|'') return 1 ;;
    *.*.*.*) return 0 ;;
    *) return 1 ;;
  esac
}

probe_mqtts_endpoint() {
  local host="$1"
  local port="$2"
  local ca_file="$3"
  local output_file="$4"
  local verify_arg="-verify_hostname"

  if [ ! -f "${ca_file}" ]; then
    printf 'TLS CA file is missing: %s\n' "${ca_file}" >"${output_file}"
    return 1
  fi
  ensure_openssl_cli
  if is_ip_address "${host}"; then
    verify_arg="-verify_ip"
  fi
  if openssl s_client \
      -connect "${host}:${port}" \
      -CAfile "${ca_file}" \
      -verify_return_error \
      "${verify_arg}" "${host}" \
      -brief < /dev/null >"${output_file}" 2>&1; then
    grep -q 'Verification: OK' "${output_file}"
    return $?
  fi
  return 1
}

verify_mqtts_endpoint() {
  local host="$1"
  local port="$2"
  local ca_file="$3"
  local label="${4:-MQTTS}"
  log_info "${label}: checking TLS connection ${host}:${port} mit CA ${ca_file}"
  if [ "${DRY_RUN}" = "true" ]; then
    log_info "${label}: TLS preflight would be executed with openssl s_client."
    return 0
  fi
  local output_file="/tmp/proxy_gateway_tls_preflight.log"
  if probe_mqtts_endpoint "${host}" "${port}" "${ca_file}" "${output_file}"; then
    log_info "${label}: TLS-Preflight erfolgreich."
    rm -f "${output_file}"
    return 0
  fi
  log_error "${label}: TLS preflight failed."
  cat "${output_file}" >&2 || true
  rm -f "${output_file}"
  return 1
}

warn_container_health_if_unhealthy() {
  local container_name="$1"
  if [ "${DRY_RUN}" = "true" ]; then
    log_info "Docker health check would be verified: ${container_name}"
    return 0
  fi
  if ! docker_cmd inspect "${container_name}" >/dev/null 2>&1; then
    log_warn "Container not found for health check: ${container_name}"
    return 0
  fi
  local health_status=""
  health_status="$(docker_cmd inspect "${container_name}" --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' 2>/dev/null || true)"
  if [ "${health_status}" = "healthy" ]; then
    log_info "Container Health OK: ${container_name}"
    return 0
  fi
  if [ "${health_status}" = "unhealthy" ]; then
    log_warn "Container Health ist unhealthy: ${container_name}"
    log_warn "Wenn /status und MQTT/MQTTS funktionieren, ist dies meist ein EMQX-Node-Ping-/Healthcheck-Thema."
    docker_cmd inspect "${container_name}" --format '{{json .State.Health}}' 2>/dev/null || true
    return 0
  fi
  log_info "Container ${container_name} Health=${health_status}"
}

wait_for_mqtts_endpoint() {
  local host="$1"
  local port="$2"
  local ca_file="$3"
  local label="${4:-MQTTS}"
  local attempts="${5:-20}"
  local delay_seconds="${6:-3}"
  local attempt=1
  local output_file="/tmp/proxy_gateway_tls_wait_${port}.log"

  if [ "${DRY_RUN}" = "true" ]; then
    log_info "${label}: TLS wait loop would be checked."
    return 0
  fi

  while [ "${attempt}" -le "${attempts}" ]; do
    log_info "${label}: Checking TLS readiness, attempt ${attempt}/${attempts}."
    if probe_mqtts_endpoint "${host}" "${port}" "${ca_file}" "${output_file}"; then
      log_info "${label}: TLS-Preflight erfolgreich."
      rm -f "${output_file}"
      return 0
    fi
    if [ "${attempt}" -lt "${attempts}" ]; then
      log_warn "${label}: TLS is not ready yet, attempt ${attempt}/${attempts}."
      sleep "${delay_seconds}"
    fi
    attempt=$((attempt + 1))
  done

  log_error "${label}: TLS endpoint was not ready after ${attempts} attempts. Last check output:"
  cat "${output_file}" >&2 || true
  rm -f "${output_file}"
  return 1
}

check_proxy_websocket_handshake_in_container() {
  local container_name="$1"
  local websocket_port="${2:-8765}"
  log_info "Checking Proxy WebSocket protocol handshake inside the container: ws://127.0.0.1:${websocket_port}"
  if [ "${DRY_RUN}" = "true" ]; then
    log_info "WebSocket handshake would be checked in the proxy container."
    return 0
  fi
  docker_cmd exec -i "${container_name}" python - "${websocket_port}" <<'PY_CHECK_WEBSOCKET_HANDSHAKE'
import asyncio
import sys

async def run() -> None:
    try:
        import websockets
    except ImportError as exc:
        raise SystemExit(f"websockets package fehlt im Container: {exc}")

    port = sys.argv[1]
    url = f"ws://127.0.0.1:{port}"
    async with websockets.connect(url, open_timeout=5, close_timeout=5):
        print("WebSocket handshake OK")

asyncio.run(run())
PY_CHECK_WEBSOCKET_HANDSHAKE
}

wait_for_container_ready() {
  local container_name="$1"
  local attempts="${2:-40}"
  local delay_seconds="${3:-2}"
  local attempt=1
  if [ "${DRY_RUN}" = "true" ]; then
    log_info "Container readiness would be checked: ${container_name}"
    return 0
  fi
  while [ "${attempt}" -le "${attempts}" ]; do
    if ! docker_cmd inspect "${container_name}" >/dev/null 2>&1; then
      log_warn "Container noch nicht gefunden: ${container_name}, Versuch ${attempt}/${attempts}."
      sleep "${delay_seconds}"
      attempt=$((attempt + 1))
      continue
    fi
    local state_status=""
    local health_status=""
    state_status="$(docker_cmd inspect "${container_name}" --format '{{.State.Status}}' 2>/dev/null || true)"
    health_status="$(docker_cmd inspect "${container_name}" --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' 2>/dev/null || true)"
    if [ "${health_status}" = "healthy" ]; then
      log_info "Container ready: ${container_name} Health=healthy"
      return 0
    fi
    if [ "${health_status}" = "none" ] && [ "${state_status}" = "running" ]; then
      log_info "Container ready: ${container_name} Status=running"
      return 0
    fi
    case "${state_status}" in
      exited|dead)
        log_error "Container ${container_name} ist ${state_status}."
        docker_cmd logs "${container_name}" --tail 200 >&2 || true
        return 1
        ;;
      restarting)
        log_warn "Container ${container_name} ist restarting, Versuch ${attempt}/${attempts}."
        ;;
      *)
        log_info "Container ${container_name} Status=${state_status} Health=${health_status}, Versuch ${attempt}/${attempts}."
        ;;
    esac
    sleep "${delay_seconds}"
    attempt=$((attempt + 1))
  done
  log_error "Container ${container_name} did not become ready in time."
  docker_cmd ps --filter "name=^/${container_name}$" --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' >&2 || true
  docker_cmd logs "${container_name}" --tail 200 >&2 || true
  return 1
}
