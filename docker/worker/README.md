# Docker Worker-Test-System v01.8.7

This directory contains the minimal worker test system for the pre-production test chain.

```text
Dummy Worker -> MQTT/MQTTS Broker -> Proxy Gateway -> WebSocket Client
```

Start through installer:

```bash
sudo bash installers/install_worker_test_system.sh
```

Manueller Start:

```bash
docker compose --env-file docker/worker/.env.worker-test -f docker/worker/docker-compose.worker-test.yml up -d --build
```

Der Dummy Worker publiziert Presence und Runtime-Events und beantwortet Commands auf:

```text
worker/{worker_id}/command/+
```
