# Automated Live E2E Test Engine v01.8.7

The Client E2E capable live test engine orchestrates checks across the PostgreSQL, MQTT, Proxy, Worker and Client hosts via SSH.

## Basic run

```bash
bash installers/run_live_e2e_test_engine.sh \
  --remote-user USER \
  --master-password-file config/production_master_passwords.env
```

## With restart paths

```bash
bash installers/run_live_e2e_test_engine.sh \
  --remote-user USER \
  --master-password-file config/production_master_passwords.env \
  --with-restart-tests \
  --with-postgres-restart
```

## Dry run

```bash
bash installers/run_live_e2e_test_engine.sh \
  --dry-run \
  --remote-user USER \
  --master-password-file config/production_master_passwords.env \
  --with-restart-tests \
  --with-postgres-restart
```
