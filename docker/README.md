# Docker Artefakte - Product Proxy Gateway v01.8.7

This directory contains Docker artifacts for the pre-production test environment.

```text
docker/mqtt       EMQX/HiveMQ Broker Deployment
docker/postgres   PostgreSQL Testserver/Fallback
docker/proxy      Proxy Container + pn01 Configs
docker/worker     Dummy Worker Testsystem
docker/client     Python WebSocket Client Testsystem
```

Installer:

```text
installers/install_mqtt_server.sh
installers/install_postgres_server.sh
installers/install_proxy_server.sh
installers/install_worker_test_system.sh
installers/install_client_test_system.sh
```

The detailed guide is available in:

```text
docs/Preproduction_Deployment_Guide_v01_7.md
docs/Docker_Client_Worker_Test_Systems_v01_7.md
docs/Installer_Scripts_v01_7.md
```
