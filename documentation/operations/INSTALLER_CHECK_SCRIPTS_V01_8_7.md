# Installer and Check Scripts v01.8.7

The installer/check scripts are designed to run on Linux hosts with Docker installed.

## Core scripts

```text
installers/create_production_master_passwords.sh
installers/install_postgres_server.sh
installers/install_mqtt_server.sh
installers/install_proxy_server.sh
installers/install_worker_test_system.sh
installers/install_client_test_system.sh
installers/check_postgres_server.sh
installers/check_mqtt_server.sh
installers/check_proxy_server.sh
installers/check_worker_test_system.sh
installers/run_live_e2e_test_engine.sh
```

## Docker access

Scripts automatically use direct `docker` access or fall back to `sudo docker` if the current user is not in the Docker group.

## Critical checks

- PostgreSQL TCP password authentication.
- Proxy-to-PostgreSQL preflight before container start.
- Proxy-to-EMQX MQTTS TLS preflight.
- WebSocket protocol handshake instead of raw TCP port probing.
- Worker presence and client E2E validation.
