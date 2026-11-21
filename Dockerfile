# --- build the React app ---
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# --- run FastAPI (also serves the built React app) ---
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY --from=web /web/dist frontend/dist
ENV DATA_DIR=/app/data
WORKDIR /app/backend
EXPOSE 8000
# Optional direct TLS: set SSL_CERTFILE / SSL_KEYFILE (mounted into the container). Normally TLS is done by Caddy (docker-compose.https.yml).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 ${SSL_CERTFILE:+--ssl-certfile $SSL_CERTFILE --ssl-keyfile $SSL_KEYFILE}"]
