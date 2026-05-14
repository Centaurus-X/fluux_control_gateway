# PostgreSQL Docker / pg01 Setup

For the real test environment, the existing server pg01 / 192.168.0.118 is preferred.

Template for pg01:

```text
scripts/prepare-pg01-database.sql.template
scripts/pg01-pg-hba.example.conf
```

Lokaler Fallback:

```bash
cd docker/postgres
cp .env.postgres-local.example .env.postgres-local
docker compose --env-file .env.postgres-local -f docker-compose.postgres-local.yml up -d
```

Die SQL-Migrationen liegen unter:

```text
init/001_proxy_gateway_schema.sql
init/002_proxy_gateway_identity_and_credentials.sql
```
