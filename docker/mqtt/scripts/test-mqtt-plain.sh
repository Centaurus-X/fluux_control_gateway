#!/usr/bin/env bash
set -euo pipefail

HOST="${MQTT_HOST:-192.168.0.31}"
PORT="${MQTT_PORT:-1883}"
TOPIC="${MQTT_TEST_TOPIC:-proxy-gateway/test/plain}"
MESSAGE="${MQTT_TEST_MESSAGE:-plain-test-$(date -Is)}"

echo "Starte MQTT Plain Subscribe-Test auf ${HOST}:${PORT}, Topic ${TOPIC}"
timeout 10s mosquitto_sub -h "${HOST}" -p "${PORT}" -t "${TOPIC}" -C 1 -v &
SUB_PID="$!"
sleep 1
mosquitto_pub -h "${HOST}" -p "${PORT}" -t "${TOPIC}" -m "${MESSAGE}"
wait "${SUB_PID}"
