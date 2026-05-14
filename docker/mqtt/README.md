# MQTT Broker Docker Setup

Recommended for v01.8.7: EMQX als Referenzbroker.

```bash
cd docker/mqtt
cp .env.emqx.example .env.emqx
BROKER_IP=192.168.0.31 BROKER_DNS=mqtt01 scripts/generate-emqx-self-signed-certs.sh
docker compose --env-file .env.emqx -f docker-compose.emqx.yml up -d
```

Mosquitto Broker-Service vorher deaktivieren:

```bash
sudo scripts/disable-mosquitto-for-emqx.sh
```

Plain Test:

```bash
MQTT_HOST=192.168.0.31 MQTT_PORT=1883 scripts/test-mqtt-plain.sh
```

MQTTS Test:

```bash
MQTT_HOST=192.168.0.31 MQTT_PORT=8883 MQTT_CA_FILE=emqx/certs/ca.pem scripts/test-mqtts.sh
```
