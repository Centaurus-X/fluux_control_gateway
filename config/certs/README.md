# Proxy Gateway Certificate Store

Recommended local development layout:

```text
config/certs/brokers/*.pem   # Broker CA certificates or self-signed broker certificates
config/certs/client/*.pem    # Optional proxy client certificates for MQTT mTLS
```

Do not commit production private keys.
