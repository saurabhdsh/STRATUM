# STRATUM AI — Deployment Guide

This guide covers a single Linux VM (Ubuntu 24.04 or similar) with managed PostgreSQL. **It has not been executed against a real production environment.** Treat it as a verified-locally recipe that still needs your organization's review.

Local development is covered in [README.md](README.md). The local commands (`scripts/setup.sh`, `scripts/dev.sh`) were verified on macOS.

## 1. Prerequisites

- **Managed PostgreSQL 16+** with the `vector` (pgvector) and `pg_trgm` extensions enabled. Require TLS (`sslmode=require` or `verify-full`). Create a dedicated DB user that owns the `stratum` database.
- **VM:** Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20+ (needed only to build the frontend), and nginx or Caddy for TLS termination.
- **Persistent disk** for uploads (`STRATUM_STORAGE_DIR`). Back it up together with the database.

## 2. Build

```bash
git clone <repo> /opt/stratum && cd /opt/stratum
cd backend && uv sync --frozen && cd ..
cd frontend && npm ci && npm run build && cd ..      # static assets in frontend/dist
```

## 3. Configure

Create `/opt/stratum/.env` from `.env.example`. Set file mode `600`, owned by the service user.

```
STRATUM_ENVIRONMENT=production
STRATUM_DATABASE_URL=postgresql+psycopg://stratum:<password>@<host>:5432/stratum?sslmode=require
STRATUM_JWT_SECRET=<python -c 'import secrets;print(secrets.token_urlsafe(48))'>
STRATUM_CORS_ORIGINS=["https://stratum.example.com"]
STRATUM_STORAGE_DIR=/var/lib/stratum/storage
STRATUM_BOOTSTRAP_ADMIN_EMAIL=<admin email>          # first start only; unset afterwards
STRATUM_BOOTSTRAP_ADMIN_PASSWORD=<>= 14 chars>
# Optional AI provider (see README). Keep STRATUM_LLM_ALLOW_CONFIDENTIAL=false unless approved.
```

The backend **refuses to start** in production if any of these is true:
- the JWT secret is the dev default or shorter than 32 characters;
- CORS lists localhost;
- the database URL points at localhost without `sslmode`;
- the bootstrap password is short.

API docs are hidden in production unless `STRATUM_EXPOSE_API_DOCS=true`. Prefer a secrets manager over a file where available; the app reads standard environment variables.

## 4. Migrate

```bash
cd /opt/stratum/backend && uv run alembic upgrade head
```

Run this on every deploy, before restarting the service. Migrations are kept in `backend/alembic/versions`.

## 5. Process supervision (systemd)

`/etc/systemd/system/stratum-api.service`:

```ini
[Unit]
Description=STRATUM AI API
After=network-online.target

[Service]
User=stratum
WorkingDirectory=/opt/stratum/backend
EnvironmentFile=/opt/stratum/.env
Environment=STRATUM_RUN_WORKER=false
ExecStart=/opt/stratum/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers
Restart=always
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/var/lib/stratum

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/stratum-worker.service` runs the durable background worker (agent workflows and schedules) as **one** separate process:

```ini
[Service]
User=stratum
WorkingDirectory=/opt/stratum/backend
EnvironmentFile=/opt/stratum/.env
ExecStart=/opt/stratum/backend/.venv/bin/python -m app.worker_main
Restart=always
```

Jobs are claimed with `SELECT … FOR UPDATE SKIP LOCKED`, so running more than one worker is safe. Scheduled workflows only run while a worker is up. With `--workers > 1`, note that the rate limiter is per process (see KNOWN_LIMITATIONS); enforce limits at the proxy as well.

## 6. Reverse proxy & TLS (nginx)

```nginx
server {
  listen 443 ssl http2;
  server_name stratum.example.com;
  ssl_certificate     /etc/letsencrypt/live/stratum.example.com/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/stratum.example.com/privkey.pem;
  client_max_body_size 60m;                       # >= STRATUM_MAX_UPLOAD_MB
  root /opt/stratum/frontend/dist;
  location / { try_files $uri /index.html; }
  location /api/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;                          # Server-Sent Events (agent progress)
    proxy_read_timeout 3600s;
    limit_req zone=stratum burst=20 nodelay;      # define limit_req_zone in http{}
  }
}
server { listen 80; server_name stratum.example.com; return 301 https://$host$request_uri; }
```

## 7. Backup & restore

- **Database:** use the managed service's point-in-time recovery, plus a nightly logical dump: `pg_dump -Fc "$URL" > stratum-$(date +%F).dump`. Restore with `pg_restore -d <new-db> stratum-YYYY-MM-DD.dump`, then run `alembic upgrade head`.
- **Uploads:** snapshot `STRATUM_STORAGE_DIR` at the same time. Documents reference `storage_key` and `sha256`, so integrity can be verified after a restore.
- **Test restores** regularly. Restores have not been exercised in this repository.

## 8. Observability

- Each API response carries an `x-correlation-id`. Error bodies and audit rows include the same ID, so the two can be joined.
- Logs go to stdout and stderr (journald). Ship them to your log platform, and never enable request-body logging.
- For health, `GET /api/v1/health` is the liveness check. Monitor `background_jobs` (pending age), `agent_runs` (failed/partial counts) and `model_usage` (cost) with SQL or a dashboard.
- Audit: `GET /api/v1/admin/audit`.

## 9. Encryption at rest

Encryption at rest is provided by the managed PostgreSQL (enable storage encryption) and by an encrypted volume for `STRATUM_STORAGE_DIR`. STRATUM does not add application-level encryption.

## 10. Upgrades

```bash
git pull && (cd backend && uv sync --frozen && uv run alembic upgrade head) && (cd frontend && npm ci && npm run build)
sudo systemctl restart stratum-api stratum-worker
```

## Azure VM (same server as SEAL)

This path is for `rapid-build-dev-server` (`azureuser`, public IP `20.127.186.132`). It has **not** been executed against that VM from this repository. It follows the SEAL pull/setup pattern and uses the same Azure Cognitive Services resource.

SEAL already serves `http://20.127.186.132:3000`. STRATUM therefore defaults to UI port **3010** and API port **8010**. The API stays on localhost; the Vite dev server proxies `/api`. Open inbound TCP **3010** on `rapid-build-dev-server-nsg`.

STRATUM does not require Docker. PostgreSQL + pgvector run on the VM. Because the database is local and the UI is plain HTTP, `scripts/setup_azure.sh` sets `STRATUM_ENVIRONMENT=development`. The production startup guard (managed Postgres TLS, non-localhost CORS, no localhost database) remains in force for `STRATUM_ENVIRONMENT=production`.

```bash
ssh azureuser@20.127.186.132
git clone https://github.com/saurabhdsh/STRATUM.git
cd STRATUM
bash scripts/setup_azure.sh   # installs uv when missing, starts host Postgres, and verifies the stratum login
nano .env   # paste the same OPENAI_API_KEY used by SEAL
bash scripts/test_azure_llm.sh
bash scripts/start_azure.sh   # detaches; closing SSH does not stop STRATUM
```

Cognitive Services values (key stays in `.env` only):

```
STRATUM_LLM_DEFAULT_PROVIDER=openai_compatible
OPENAI_API_KEY=
OPENAI_BASE_URL=https://exxondemofdr.cognitiveservices.azure.com/openai/v1
OPENAI_MODEL=gpt-5-mini
STRATUM_LLM_ALLOW_CONFIDENTIAL=false
```

`OPENAI_BASE_URL` must include `/openai/v1`. `gpt-5-mini` is the deployment name on this resource. `scripts/test_azure_llm.sh` posts a PONG check and never prints the key.

LLM steps that would send account data stay blocked until `STRATUM_LLM_ALLOW_CONFIDENTIAL=true` is set after approval. Failed model calls are recorded as failures; STRATUM does not invent a substitute response.

## Remaining production requirements

These are not done; see KNOWN_LIMITATIONS:
- an enterprise SSO (OIDC) adapter;
- a real malware-scanning integration;
- a shared rate limiter;
- a retention policy job;
- a CRM write adapter (only if authorized);
- load testing.
