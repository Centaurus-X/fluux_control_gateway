# Proxy Docker Setup pn01

Plain MQTT:

```bash
cd /opt/product_proxy_gateway_v01_8_7
cp docker/proxy/.env.proxy-pn01.example docker/proxy/.env.proxy-pn01
nano docker/proxy/.env.proxy-pn01

docker compose --env-file docker/proxy/.env.proxy-pn01 \
  -f docker/proxy/docker-compose.proxy-pn01.yml \
  up -d --build
```

MQTTS:

```bash
mkdir -p certs/brokers
scp USER@192.168.0.31:/opt/product_proxy_gateway_v01_8_7/docker/mqtt/emqx/certs/ca.pem certs/brokers/emqx-root-ca.pem

docker compose --env-file docker/proxy/.env.proxy-pn01 \
  -f docker/proxy/docker-compose.proxy-pn01.mqtts.yml \
  up -d --build
```

Dummy Worker:

```bash
docker compose -f docker/proxy/docker-compose.dummy-worker.yml up -d --build
```
