#!/usr/bin/env bash
set -euo pipefail
COMPOSE_FILE="${COMPOSE_FILE:-docker/proxy/docker-compose.proxy-pn01.yml}"
ENV_FILE="${ENV_FILE:-docker/proxy/.env.proxy-pn01}"
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" run --rm proxy-gateway \
  python -m product_proxy_gateway.main --config config/proxy_config.yaml --check-config
