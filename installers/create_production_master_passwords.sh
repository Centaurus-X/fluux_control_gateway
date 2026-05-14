#!/usr/bin/env bash
set -euo pipefail

# Erstellt config/production_master_passwords.env aus dem v01.8.7-Template.
# Das Skript ersetzt alle CHANGE_ME-Platzhalter durch starke Zufallswerte.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMPLATE_FILE="${PROJECT_ROOT}/config/production_master_passwords.env.example"
OUTPUT_FILE="${PROJECT_ROOT}/config/production_master_passwords.env"
FORCE="false"
DRY_RUN="false"

log_info() {
  printf '[INFO] %s\n' "$*"
}

log_error() {
  printf '[ERROR] %s\n' "$*" >&2
}

print_help() {
  cat <<'HELP'
Creates a production master file with strong random values.

Optionen:
  --output PATH   Target path. Default: config/production_master_passwords.env
  --force         Overwrite an existing target file.
  --dry-run       Only show what would be generated.
  --help, -h      Hilfe anzeigen.
HELP
}

while [ $# -gt 0 ]; do
  case "$1" in
    --output)
      if [ $# -lt 2 ]; then
        log_error "--output requires a path."
        exit 2
      fi
      OUTPUT_FILE="$2"
      shift 2
      ;;
    --force)
      FORCE="true"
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
      exit 2
      ;;
  esac
done

if [ ! -f "${TEMPLATE_FILE}" ]; then
  log_error "Template fehlt: ${TEMPLATE_FILE}"
  exit 1
fi

if ! command -v openssl >/dev/null 2>&1; then
  log_error "openssl wurde nicht gefunden. Bitte installieren: sudo apt-get install -y openssl"
  exit 1
fi

if [ -f "${OUTPUT_FILE}" ] && [ "${FORCE}" != "true" ]; then
  log_error "Target file already exists: ${OUTPUT_FILE}"
  log_error "Use --force to overwrite."
  exit 4
fi

pg_pass="$(openssl rand -hex 32)"
admin_pass="$(openssl rand -hex 32)"
engineer_pass="$(openssl rand -hex 32)"
emqx_pass="$(openssl rand -hex 32)"
emqx_cookie="$(openssl rand -hex 32)"

if [ "${DRY_RUN}" = "true" ]; then
  log_info "Production master file would be created: ${OUTPUT_FILE}"
  log_info "POSTGRES_PASSWORD and PROXY_POSTGRES_PASSWORD would be set identically."
  log_info "PREPROD_ADMIN_PASSWORD, PREPROD_ENGINEER_PASSWORD, EMQX_DASHBOARD_PASSWORD and EMQX_NODE_COOKIE would be replaced."
  exit 0
fi

tmp_file="${OUTPUT_FILE}.tmp"
mkdir -p "$(dirname "${OUTPUT_FILE}")"
cp "${TEMPLATE_FILE}" "${tmp_file}"

sed -i "s/CHANGE_ME_STRONG_POSTGRES_PASSWORD/${pg_pass}/g" "${tmp_file}"
sed -i "s/CHANGE_ME_STRONG_ADMIN_PASSWORD/${admin_pass}/g" "${tmp_file}"
sed -i "s/CHANGE_ME_STRONG_ENGINEER_PASSWORD/${engineer_pass}/g" "${tmp_file}"
sed -i "s/CHANGE_ME_STRONG_EMQX_DASHBOARD_PASSWORD/${emqx_pass}/g" "${tmp_file}"
sed -i "s/CHANGE_ME_LONG_RANDOM_EMQX_COOKIE/${emqx_cookie}/g" "${tmp_file}"

if grep -q 'CHANGE_ME_' "${tmp_file}"; then
  rm -f "${tmp_file}"
  log_error "Nicht alle CHANGE_ME-Platzhalter wurden ersetzt."
  exit 5
fi

mv "${tmp_file}" "${OUTPUT_FILE}"
chmod 600 "${OUTPUT_FILE}"

log_info "Production master file created: ${OUTPUT_FILE}"
log_info "File mode: 600"
log_info "POSTGRES_PASSWORD und PROXY_POSTGRES_PASSWORD wurden synchron gesetzt."
log_info "Next step: copy the file to the MQTT and Proxy hosts."
