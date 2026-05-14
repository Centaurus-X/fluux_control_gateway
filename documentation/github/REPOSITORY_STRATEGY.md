# Repository Strategy

Product Proxy Gateway is released as an independent repository.

## Public repository contents

The public repository should contain the full project root, not only `product_proxy/`.

Reason: deployment and operation require Docker Compose assets, PostgreSQL migrations, installer scripts, configuration templates, contracts, reports and documentation outside the Python package.

## Separate repositories

Recommended repository split:

```text
fluux_control_runtime       Runtime worker package.
fluux_proxy_gateway         Proxy, PostgreSQL, EMQX/MQTT and test client/worker deployment package.
fluux_modbus_simulation     Modbus simulation server.
fluux_master                Future master instance repository.
```

The master instance may later consume or orchestrate the proxy repository, but it should not be hidden inside the runtime repository.

## Private material

Local development history and old rollout notes are kept under `_private/`. This directory is ignored by Git and must not be published.
