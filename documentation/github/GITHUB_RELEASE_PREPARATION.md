# GitHub Release Preparation

## Recommended repository name

```text
fluux_proxy_gateway
```

## Commit root

Commit from the project root:

```text
product_proxy_gateway_v01_8_7/
```

Do not commit from `product_proxy/` only.

## Do not commit

```text
_private/
config/production_master_passwords.env
config/preproduction_master_passwords.env
*.env
*.log
certs/brokers/*.pem
certs/brokers/*.key
```

## Recommended first commit

```bash
git add README.md LICENSE.md COMMERCIAL_LICENSE.md PROXY_GATEWAY_RELEASE_MARKER.txt \
  PROJECT_MANIFEST_V01_8_7.json FILE_CHECKSUMS_SHA256_V01_8_7.txt \
  .gitignore .gitattributes pyproject.toml requirements.txt \
  archive config contracts db deployments docker documentation installers product_proxy reports scripts tests

git commit -m "Prepare proxy gateway v01.8.7 preproduction release"
```

## Recommended tag

```bash
git tag -a v01.8.7-preproduction -m "Product Proxy Gateway v01.8.7 preproduction release"
git push origin v01.8.7-preproduction
```

Create the GitHub release as a pre-release.
