# Directory Structure

The public GitHub repository should be committed from the project root, not from `product_proxy/` only.

```text
product_proxy_gateway_v01_8_7/
├─ README.md
├─ LICENSE.md
├─ COMMERCIAL_LICENSE.md
├─ PROXY_GATEWAY_RELEASE_MARKER.txt
├─ PROJECT_MANIFEST_V01_8_7.json
├─ FILE_CHECKSUMS_SHA256_V01_8_7.txt
├─ archive/
├─ config/
├─ contracts/
├─ db/
├─ deployments/
├─ docker/
├─ documentation/
├─ installers/
├─ product_proxy/
├─ reports/
├─ scripts/
├─ tests/
└─ _private/        # local-only, ignored by Git
```

`product_proxy/` contains the Python implementation only. The root project is required for deployment because installers, Docker Compose assets, PostgreSQL migrations, contracts and documentation live outside the Python package.

`_private/` contains local historical material and must not be committed.
