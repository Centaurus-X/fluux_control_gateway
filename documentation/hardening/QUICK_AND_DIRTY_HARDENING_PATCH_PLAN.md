# Quick and Dirty Hardening Patch Plan

This document describes a pragmatic follow-up patch sequence for later production hardening. It is intentionally not applied in v01.8.7 to avoid changing today's validated deployment behavior.

## 1. MQTT authentication and ACLs

- Add dedicated EMQX users for proxy and workers.
- Disable anonymous broker access.
- Add ACL rules:
  - Proxy may subscribe to worker events/replies/presence/snapshots.
  - Proxy may publish commands.
  - Workers may subscribe only to their command topics.
  - Workers may publish only their own presence/events/replies/snapshots.

## 2. Production PKI

- Replace generated test CA with a production CA.
- Issue broker certificates with stable SANs for IP and DNS.
- Add certificate expiry checks to installer/check scripts.
- Document certificate rotation.

## 3. PostgreSQL backup and restore

- Add `pg_dump` backup script.
- Add restore verification script.
- Add scheduled backup documentation.
- Add restore test to the acceptance checklist.

## 4. Monitoring and alerting

- Add container health monitoring.
- Track EMQX listener availability.
- Track Proxy WebSocket handshake and MQTT connection state.
- Track PostgreSQL TCP auth and registry updates.
- Add alerts for stale worker presence.

## 5. Runtime/Proxy resilience

- Add optional Proxy PostgreSQL reconnect loop.
- Add replay-safe pending request persistence if required.
- Extend the live E2E engine with timed soak checks.

## 6. Environment metadata cleanup

- Add `PROXY_ENVIRONMENT=preproduction|production`.
- Store environment consistently in proxy metadata.
- Avoid claiming production in test or preproduction runs.
