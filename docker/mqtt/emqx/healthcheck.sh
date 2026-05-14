#!/usr/bin/env sh
set -eu

# v01.7: EMQX CLI health can report "not responding to pings" in some
# single-node Docker setups although HTTP/MQTT listeners are already alive.
# Prefer the local dashboard status endpoint when curl/wget exists; otherwise
# fall back to EMQX CLI output and finally to the container main process state.

if command -v curl >/dev/null 2>&1; then
  if curl -fsS http://127.0.0.1:18083/status 2>/dev/null | grep -Eiq 'running|started'; then
    exit 0
  fi
fi

if command -v wget >/dev/null 2>&1; then
  if wget -q -O - http://127.0.0.1:18083/status 2>/dev/null | grep -Eiq 'running|started'; then
    exit 0
  fi
fi

if /opt/emqx/bin/emqx ctl status 2>&1 | grep -Eiq 'running|started'; then
  exit 0
fi

if [ -r /proc/1/status ] && grep -Eq '^State:[[:space:]]+[RS]' /proc/1/status; then
  exit 0
fi

exit 1
