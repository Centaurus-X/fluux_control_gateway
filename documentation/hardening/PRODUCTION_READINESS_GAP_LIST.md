# Production Readiness Gap List

Product Proxy Gateway v01.8.7 is pre-production ready and suitable for controlled production testing. The following gaps must be closed before declaring final unattended production readiness.

## P1 - Security and access control

- Enable MQTT broker authentication.
- Define and enforce MQTT topic ACLs for proxy, runtime workers and clients.
- Replace test/self-signed TLS material with a production certificate/PKI strategy.
- Define certificate rotation and expiry monitoring.
- Review PostgreSQL credentials and secret handling.

## P1 - Operations

- Define PostgreSQL backup and restore procedures.
- Test restore from backup.
- Add monitoring and alerting for Proxy, PostgreSQL, EMQX and runtime workers.
- Add centralized log shipping or structured log collection.
- Define production environment metadata instead of test/preproduction labels.

## P2 - Resilience

- Add longer soak tests with MQTT restart, proxy restart and network interruptions.
- Add unattended recovery checks for stale PostgreSQL connections.
- Add production-grade dead-letter and replay policy validation.

## P2 - Fieldbus and runtime integration

- Validate all intended runtime workers.
- Validate the complete Modbus/fieldbus matrix.
- Disable or isolate non-simulated fieldbus targets during partial simulation tests.
