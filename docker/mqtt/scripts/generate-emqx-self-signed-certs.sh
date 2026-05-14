#!/usr/bin/env bash
set -euo pipefail

BROKER_IP="${BROKER_IP:-192.168.0.31}"
BROKER_DNS="${BROKER_DNS:-mqtt01}"
OUT_DIR="${OUT_DIR:-$(cd "$(dirname "$0")/.." && pwd)/emqx/certs}"
VALID_DAYS="${VALID_DAYS:-3650}"
FORCE_CERT_REGEN="${FORCE_CERT_REGEN:-false}"

mkdir -p "${OUT_DIR}"

if [ "${FORCE_CERT_REGEN}" != "true" ] \
  && [ -f "${OUT_DIR}/ca.pem" ] \
  && [ -f "${OUT_DIR}/server.pem" ] \
  && [ -f "${OUT_DIR}/server.key" ]; then
  chmod 600 "${OUT_DIR}/ca.key" 2>/dev/null || true
  chmod 644 "${OUT_DIR}/ca.pem" "${OUT_DIR}/server.pem" "${OUT_DIR}/server.key"
  echo "Vorhandene Zertifikate werden verwendet: ${OUT_DIR}"
  echo "Copy CA for Proxy/Worker: ${OUT_DIR}/ca.pem"
  exit 0
fi

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

cat > "${TMP_DIR}/server.ext" <<EOF_EXT
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[alt_names]
DNS.1 = ${BROKER_DNS}
DNS.2 = localhost
IP.1 = ${BROKER_IP}
IP.2 = 127.0.0.1
EOF_EXT

openssl genrsa -out "${OUT_DIR}/ca.key" 4096
openssl req -x509 -new -nodes -key "${OUT_DIR}/ca.key" -sha256 -days "${VALID_DAYS}" \
  -subj "/CN=Proxy Gateway EMQX Test Root CA" \
  -out "${OUT_DIR}/ca.pem"

openssl genrsa -out "${OUT_DIR}/server.key" 4096
openssl req -new -key "${OUT_DIR}/server.key" \
  -subj "/CN=${BROKER_DNS}" \
  -out "${TMP_DIR}/server.csr"

openssl x509 -req -in "${TMP_DIR}/server.csr" \
  -CA "${OUT_DIR}/ca.pem" -CAkey "${OUT_DIR}/ca.key" -CAcreateserial \
  -out "${OUT_DIR}/server.pem" -days "${VALID_DAYS}" -sha256 \
  -extfile "${TMP_DIR}/server.ext"

chmod 600 "${OUT_DIR}/ca.key"
# EMQX does not necessarily run as root in the container. For pre-production the server key must be readable.
# Production sollte Docker Secrets, UID/GID oder ein dediziertes Zertifikatsvolume nutzen.
chmod 644 "${OUT_DIR}/ca.pem" "${OUT_DIR}/server.pem" "${OUT_DIR}/server.key"

echo "Certificates created in: ${OUT_DIR}"
echo "Import/copy CA for Proxy: ${OUT_DIR}/ca.pem"
