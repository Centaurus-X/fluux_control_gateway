# Production Installer Guide v01.8.7

This guide describes the installer-based rollout for Product Proxy Gateway v01.8.7.

## 1. Prepare the package

```bash
sudo mkdir -p /opt
cd /opt
sudo unzip -o ~/product_proxy_gateway_v01_8_7.zip -d /opt
sudo chown -R "$USER":"$USER" /opt/product_proxy_gateway_v01_8_7
cd /opt/product_proxy_gateway_v01_8_7
```

## 2. Create or upgrade the master file

```bash
bash installers/create_production_master_passwords.sh
```

For an existing deployment, copy the old master file and normalize image tags:

```bash
cp /opt/product_proxy_gateway_v01_8_6/config/production_master_passwords.env \
   /opt/product_proxy_gateway_v01_8_7/config/production_master_passwords.env

bash installers/upgrade_master_file_to_current_release.sh \
  --master-password-file config/production_master_passwords.env
```

## 3. Install PostgreSQL

```bash
sudo bash installers/install_postgres_server.sh \
  --master-password-file config/production_master_passwords.env \
  --skip-docker-install
```

## 4. Install EMQX/MQTT

```bash
sudo bash installers/install_mqtt_server.sh \
  --master-password-file config/production_master_passwords.env \
  --skip-docker-install
```

## 5. Copy broker CA to the proxy host

```bash
mkdir -p certs/brokers
scp USER@192.168.0.31:/opt/product_proxy_gateway_v01_8_7/docker/mqtt/emqx/certs/ca.pem \
  certs/brokers/emqx-root-ca.pem
chmod 644 certs/brokers/emqx-root-ca.pem
```

## 6. Install Proxy

```bash
sudo bash installers/install_proxy_server.sh \
  --master-password-file config/production_master_passwords.env \
  --skip-docker-install
```

## 7. Validate

```bash
bash installers/check_postgres_server.sh --master-password-file config/production_master_passwords.env
bash installers/check_mqtt_server.sh --master-password-file config/production_master_passwords.env
bash installers/check_proxy_server.sh --master-password-file config/production_master_passwords.env
```
