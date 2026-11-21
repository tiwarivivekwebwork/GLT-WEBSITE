#!/usr/bin/env bash
# No Docker? Run this (needs Python 3.10+, Node 18+, and MongoDB running on localhost).
set -e
cd "$(dirname "$0")"
(cd frontend && npm install --silent && npm run build)
cd backend
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
# HTTPS without a proxy: set SSL_CERTFILE and SSL_KEYFILE (see scripts/make-dev-cert.sh for a local test certificate)
if [ -n "$SSL_CERTFILE" ] && [ -n "$SSL_KEYFILE" ]; then
  echo "Open https://localhost:8000"
  exec uvicorn app.main:app --port 8000 --ssl-certfile "$SSL_CERTFILE" --ssl-keyfile "$SSL_KEYFILE"
fi
echo "Open http://localhost:8000"
uvicorn app.main:app --port 8000
