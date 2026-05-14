# Proxy Gateway Architecture

Product Proxy Gateway bridges WebSocket clients, MQTT workers, EMQX/MQTTS and PostgreSQL control-plane state.

## High-level flow

```text
Client WebSocket
  -> Proxy WebSocket Gateway
  -> PostgreSQL identity/session/registry/audit
  -> MQTT Bridge
  -> EMQX / MQTTS
  -> Runtime Worker or Dummy Worker
  -> MQTT reply/event/presence/snapshot
  -> Proxy
  -> Client
```

## Main responsibilities

- Authenticate clients through PostgreSQL-backed credentials.
- Track client sessions and connection lifecycle.
- Register proxy and worker presence in PostgreSQL.
- Bridge WebSocket command frames to MQTT worker command topics.
- Route MQTT replies/events/presence/snapshots to WebSocket clients.
- Provide installer-driven deployment for PostgreSQL, EMQX and Proxy.
