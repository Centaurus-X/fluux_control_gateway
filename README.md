# Product Proxy Gateway v01.8.7

Product Proxy Gateway is the MQTT/WebSocket edge gateway used to bridge clients, MQTT workers, PostgreSQL-based control-plane state, and EMQX/MQTTS broker infrastructure.

## Release status

```text
Package marker: v01.8.7
Status: Pre-Production Ready
Controlled production test: Ready
Unattended final production: Not yet declared
```

This repository is prepared as a public GitHub release package. It contains the proxy gateway source code, Docker deployment assets, installer/check scripts, PostgreSQL migrations, MQTT/EMQX deployment assets, test client/worker artifacts, formal proxy contracts, and release documentation.

## Validated live chain

```text
Client
  -> WebSocket
  -> Product Proxy Gateway v01.8.7
  -> PostgreSQL registry/auth/audit
  -> MQTTS / EMQX
  -> Runtime worker or dummy worker
  -> MQTT reply/event
  -> Proxy
  -> Client
```

v01.8.7 is a GitHub-optimized packaging release derived from the validated v01.8.6 live rollout. Runtime v34 is released separately in its own repository.

## Architecture

![Proxy Gateway Architecture](documentation/architecture/proxy_gateway_architecture.svg)

Additional architecture artifacts:

- [Architecture documentation](documentation/architecture/PROXY_GATEWAY_ARCHITECTURE.md)
- [Mermaid source](documentation/architecture/proxy_gateway_architecture.mmd)

## Repository layout

```text
config/          Runtime and installer configuration templates.
contracts/       Public proxy gateway contracts.
db/              PostgreSQL reference files and migrations.
deployments/     Reference deployment templates.
docker/          Docker Compose assets for proxy, MQTT, PostgreSQL, worker and client tests.
documentation/   Public release, rollout, hardening and GitHub documentation.
installers/      Production/pre-production rollout and validation scripts.
product_proxy/   Python proxy gateway implementation.
reports/         Acceptance and diagnostic reports.
scripts/         Runtime helper scripts and test clients/workers.
tests/           Regression tests.
archive/         Public archive notes only; binary/private archives are not committed.
_private/        Local-only development history; ignored by Git.
```

## Quick installer rollout

Create or upgrade the master topology/password file:

```bash
bash installers/create_production_master_passwords.sh
```

Install PostgreSQL on the PostgreSQL host:

```bash
sudo bash installers/install_postgres_server.sh \
  --master-password-file config/production_master_passwords.env \
  --skip-docker-install
```

Install EMQX/MQTT on the MQTT host:

```bash
sudo bash installers/install_mqtt_server.sh \
  --master-password-file config/production_master_passwords.env \
  --skip-docker-install
```

Install the proxy on the proxy host:

```bash
sudo bash installers/install_proxy_server.sh \
  --master-password-file config/production_master_passwords.env \
  --skip-docker-install
```

Run operational checks:

```bash
bash installers/check_postgres_server.sh --master-password-file config/production_master_passwords.env
bash installers/check_mqtt_server.sh --master-password-file config/production_master_passwords.env
bash installers/check_proxy_server.sh --master-password-file config/production_master_passwords.env
bash installers/check_worker_test_system.sh --master-password-file config/production_master_passwords.env
```

## Automated live E2E test engine

```bash
bash installers/run_live_e2e_test_engine.sh \
  --remote-user USER \
  --master-password-file config/production_master_passwords.env
```

With restart checks:

```bash
bash installers/run_live_e2e_test_engine.sh \
  --remote-user USER \
  --master-password-file config/production_master_passwords.env \
  --with-restart-tests \
  --with-postgres-restart
```

## Production readiness note

This release is ready for controlled production testing and supervised pilot operation. It is not yet declared final unattended production-ready. Remaining hardening work is documented in:

- [Production readiness gap list](documentation/hardening/PRODUCTION_READINESS_GAP_LIST.md)
- [Quick hardening patch plan](documentation/hardening/QUICK_AND_DIRTY_HARDENING_PATCH_PLAN.md)

## License

Dual license:

```text
GPL-3.0-or-later OR Commercial License
```

See [LICENSE.md](LICENSE.md) and [COMMERCIAL_LICENSE.md](COMMERCIAL_LICENSE.md).
