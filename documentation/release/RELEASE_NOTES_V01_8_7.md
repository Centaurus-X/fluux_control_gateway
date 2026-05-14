# Release Notes v01.8.7

v01.8.7 is a minimal-invasive GitHub preparation release for Product Proxy Gateway.

## Main changes

- Repository prepared as a standalone public GitHub project.
- Public documentation moved to `documentation/`.
- Historical rollout and development documents moved to `_private/development_history/`.
- Dual license model added: `GPL-3.0-or-later OR Commercial License`.
- `.gitignore` and `.gitattributes` added for public repository hygiene.
- Release marker added: `PROXY_GATEWAY_RELEASE_MARKER.txt`.
- Public release, hardening, operations and GitHub documentation added.
- Version strings, Docker image defaults and master-file templates updated to `v01.8.7`.

## Functional scope

No intentional protocol or runtime behavior change was introduced. The release is designed to preserve the validated v01.8.6 behavior and improve package structure for publication.

## Compatibility

The package remains compatible with the established multi-VM rollout topology:

```text
PostgreSQL  -> 192.168.0.118
MQTT/EMQX   -> 192.168.0.31
Proxy pn01  -> 192.168.0.26
Worker      -> 192.168.0.80
Client      -> 192.168.0.3
```
