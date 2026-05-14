# Docker Client-Test-System v01.8.7

This directory contains einen einfachen Python-WebSocket-Testclient im Docker-Container.

Start through installer auf `client-test / 192.168.0.3`:

```bash
sudo bash installers/install_client_test_system.sh
```

Manueller Test:

```bash
docker compose --env-file docker/client/.env.client-test -f docker/client/docker-compose.client-test.yml run --rm client-test
```

The test checks:

```text
hello/auth -> subscribe -> command -> reply/event through WebSocket
```
