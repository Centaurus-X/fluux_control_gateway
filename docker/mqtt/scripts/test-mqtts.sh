#!/usr/bin/env bash
set -euo pipefail

HOST="${MQTT_HOST:-192.168.0.31}"
PORT="${MQTT_PORT:-8883}"
CA_FILE="${MQTT_CA_FILE:-$(cd "$(dirname "$0")/.." && pwd)/emqx/certs/ca.pem}"
TOPIC="${MQTT_TEST_TOPIC:-proxy-gateway/test/mqtts}"
MESSAGE="${MQTT_TEST_MESSAGE:-mqtts-test-$(date -Is)}"

echo "Starte MQTTS Subscribe-Test auf ${HOST}:${PORT}, Topic ${TOPIC}"
timeout 10s mosquitto_sub -h "${HOST}" -p "${PORT}" --cafile "${CA_FILE}" -t "${TOPIC}" -C 1 -v &
SUB_PID="$!"
sleep 1
mosquitto_pub -h "${HOST}" -p "${PORT}" --cafile "${CA_FILE}" -t "${TOPIC}" -m "${MESSAGE}"
wait "${SUB_PID}"
