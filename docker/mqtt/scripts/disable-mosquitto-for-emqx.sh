#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run as root/sudo."
  exit 1
fi

echo "Checking existing Mosquitto service ..."
if systemctl list-unit-files | grep -q '^mosquitto\.service'; then
  systemctl stop mosquitto || true
  systemctl disable mosquitto || true
  systemctl mask mosquitto || true
  echo "Mosquitto was stopped, disabled and masked."
else
  echo "No mosquitto.service found."
fi

echo "Checking occupied MQTT ports ..."
ss -ltnp | grep -E ':(1883|8883|8083|8084|18083)\b' || true

echo "Note: mosquitto-clients may remain installed; only the broker service is disabled."
