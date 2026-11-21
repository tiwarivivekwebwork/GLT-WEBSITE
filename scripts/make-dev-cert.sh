#!/usr/bin/env bash
# Creates a self-signed TLS certificate for LOCAL testing only (browsers will warn). Production: use Caddy (docker-compose.https.yml).
set -e
cd "$(dirname "$0")/.."
mkdir -p certs
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -keyout certs/dev.key -out certs/dev.crt \
  -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
echo "Now run:  SSL_CERTFILE=certs/dev.crt SSL_KEYFILE=certs/dev.key ./start.sh"
