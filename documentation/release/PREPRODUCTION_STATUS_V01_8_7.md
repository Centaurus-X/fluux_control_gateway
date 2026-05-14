# Pre-Production Status v01.8.7

Product Proxy Gateway v01.8.7 is a GitHub-ready packaging and documentation release derived from the live-tested v01.8.6 system.

## Status statement

```text
Pre-Production Ready: yes
Controlled Production Test Ready: yes
Pilot Production Ready with supervision: yes
Final unattended production-ready: not yet declared
```

## Validated integration scope

The v01.8.6 live test chain validated the following functionality, which v01.8.7 preserves while improving repository structure and documentation:

- PostgreSQL deployment, migration and TCP password authentication.
- EMQX/MQTT deployment with MQTTS certificate verification.
- Proxy container build, start and health check.
- Proxy-to-PostgreSQL preflight authentication.
- Proxy-to-MQTTS TLS preflight.
- WebSocket protocol handshake.
- Dummy Worker presence and command handling.
- Client WebSocket E2E test.
- Runtime v34 integration via proxy worker bridge.

## Honest limitation

This release is ready for supervised production testing, but final unattended production operation still requires the documented hardening work: broker authentication/ACLs, production PKI, backup/restore, monitoring/alerting and long-running soak tests.
