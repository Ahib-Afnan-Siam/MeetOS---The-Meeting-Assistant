# Ubuntu Server Deployment Guide

This document explains how to deploy the full project on an Ubuntu server, including:

- backend deployment
- frontend deployment
- Nginx reverse proxy
- systemd services
- which IPs/domains must be changed
- where backend and frontend configuration must be changed
- how Google Chrome authentication works in production

This guide is written for the current codebase, not as a generic template.

## Recommended Production Architecture

Recommended layout for this project:

- Ubuntu server runs the backend FastAPI app on `127.0.0.1:8000`
- Ubuntu server serves the built frontend with Nginx
- Nginx listens on `80/443` and forwards API traffic to the backend
- Frontend calls the API through the same origin using `VITE_API_URL=/`
- Google Chrome + Playwright run on the server for meeting automation
- Chrome authentication state is stored persistently under `backend/auth/`
- Oracle, HRIS, OpenRouter, and DigitalOcean Spaces stay as external dependencies

Why this is the best fit for the current code:

- the frontend already supports same-origin deployment via `VITE_API_URL=/`
- the backend already exposes FastAPI on a configurable host/port
- the backend already includes SSE support and sends `X-Accel-Buffering: no` for Nginx
- same-origin avoids extra CORS complexity

## Important Reality About "Which IP Do We Change?"

In this project, you usually do **not** hardcode your server public IP inside backend source files.

The values you normally change are:

- public domain or public IP in Nginx and DNS
- frontend API base URL in `frontend/.env`
- backend bind host/port in `backend/.env`
- Oracle database host in `backend/.env`
- optional Chrome CDP endpoint in `backend/.env`

What usually stays unchanged:

- `SPACES_ENDPOINT` if you still use the same DigitalOcean region
- `HRIS_API_URL` if the HRIS server stays the same
- source code defaults, unless you want stricter production hardening

## Files You Must Know

These are the most important deployment-sensitive files in this repo:

- `backend/.env`
- `backend/.env.example`
- `backend/app/infrastructure/config.py`
- `backend/app/api/dashboard_api.py`
- `backend/app/infrastructure/auth/google_auth.py`
- `frontend/.env`
- `frontend/.env.example`
- `frontend/src/config.ts`
- `frontend/vite.config.js`

## Production Variables Map

Use this table as the main reference for "what do I change and where?"

| Purpose | File | Variable / place | What to set in production |
|---|---|---|---|
| Backend listen host | `backend/.env` | `API_HOST` | `127.0.0.1` when behind Nginx on the same server |
| Backend listen port | `backend/.env` | `API_PORT` | Usually `8000` |
| Frontend API base | `frontend/.env` | `VITE_API_URL` | `/` for same-origin, or `https://api.your-domain.com` for split-origin |
| Oracle DB host | `backend/.env` | `ORACLE_HOST` | Your Oracle server IP or hostname |
| Oracle DB service | `backend/.env` | `ORACLE_SERVICE` | Your Oracle service name |
| Oracle credentials | `backend/.env` | `ORACLE_USER`, `ORACLE_PASSWORD` | Real production credentials |
| Object storage | `backend/.env` | `SPACES_ACCESS_KEY`, `SPACES_SECRET_KEY`, `SPACES_BUCKET`, `SPACES_ENDPOINT` | Real DigitalOcean Spaces values |
| JWT secret | `backend/.env` | `JWT_SECRET_KEY` | A long random secret, not the example value |
| HRIS endpoint | `backend/.env` | `HRIS_API_URL` | Keep current value unless your HRIS base URL changes |
| OpenRouter | `backend/.env` | `OPENROUTER_*` | Real production values |
| Chrome auth state file | `backend/.env` or defaults | `GOOGLE_STORAGE_STATE` | Persistent path on server |
| Chrome profile dir | `backend/.env` or defaults | `CHROME_USER_DATA_DIR` | Persistent path on server |
| Chrome connection mode | `backend/.env` | `BROWSER_CONNECT_MODE` | `persistent` or `cdp` |
| Chrome remote debug URL | `backend/.env` | `CDP_ENDPOINT` | `http://127.0.0.1:9222` if using CDP mode locally on server |
| Public domain / IP | Nginx config | `server_name` and DNS | Your real public domain or server public IP |

## Backend Deployment

### 1. Install system packages

Run on Ubuntu:

```bash
sudo apt update
sudo apt install -y \
  python3 \
  python3-venv \
  python3-dev \
  build-essential \
  portaudio19-dev \
  ffmpeg \
  curl \
  unzip \
  git \
  nginx \
  xvfb \
  dbus-x11 \
  fonts-noto \
  fonts-noto-cjk \
  fonts-noto-color-emoji
```

Notes:

- `python3-venv` is needed for the backend virtual environment
- `python3-dev` and `portaudio19-dev` help `pyaudio` build correctly
- `ffmpeg` is commonly needed for audio/media handling
- `xvfb` and `dbus-x11` help when Chrome must run on a headless server
- Noto fonts help PDF rendering and non-English text shaping

### 2. Create deployment directories

Example layout:

```bash
sudo mkdir -p /opt/meeting-ai
sudo chown -R $USER:$USER /opt/meeting-ai
cd /opt/meeting-ai
git clone <your-repository-url> app
cd app
```

### 3. Set up backend Python environment

```bash
cd /opt/meeting-ai/app/backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python -m playwright install --with-deps chrome
```

### 4. Create backend `.env`

Copy the example file:

```bash
cd /opt/meeting-ai/app/backend
cp .env.example .env
```

Then edit `backend/.env`.

Recommended production baseline:

```env
ENVIRONMENT=production

API_HOST=127.0.0.1
API_PORT=8000

STORAGE_BACKEND=oracle

ORACLE_HOST=YOUR_ORACLE_HOST
ORACLE_PORT=1521
ORACLE_SERVICE=YOUR_ORACLE_SERVICE
ORACLE_USER=YOUR_ORACLE_USER
ORACLE_PASSWORD=YOUR_ORACLE_PASSWORD

SPACES_ACCESS_KEY=YOUR_SPACES_ACCESS_KEY
SPACES_SECRET_KEY=YOUR_SPACES_SECRET_KEY
SPACES_BUCKET=YOUR_BUCKET
SPACES_ENDPOINT=https://sgp1.digitaloceanspaces.com
SPACES_KEY_PREFIX=meeting-ai

OPENROUTER_API_KEY=YOUR_OPENROUTER_KEY
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=meta-llama/llama-3.1-8b-instruct:free

JWT_SECRET_KEY=CHANGE_THIS_TO_A_LONG_RANDOM_SECRET
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=10080

HRIS_API_URL=http://hrisapi.prangroup.com:8083/v1/Login/UserValidationAp
HRIS_AUTH_HEADER=YOUR_HRIS_AUTH_HEADER
HRIS_S_KEY=YOUR_HRIS_S_KEY
BYPASS_HRIS_VALIDATION=false

BROWSER_CONNECT_MODE=persistent
BROWSER_CHANNEL=chrome
HEADLESS=true
GOOGLE_STORAGE_STATE=/opt/meeting-ai/app/backend/auth/storage_state.json
CHROME_USER_DATA_DIR=/opt/meeting-ai/app/backend/auth/chrome_profile
CDP_ENDPOINT=http://127.0.0.1:9222

LOG_LEVEL=INFO
WATCHDOG_ENABLED=true
```

Important:

- do not keep the example `JWT_SECRET_KEY`
- use absolute paths for Chrome auth files on the server
- if you use Oracle in production, set `STORAGE_BACKEND=oracle`
- if you keep file storage, then set `STORAGE_BACKEND=file` and make sure the storage path is persistent

### 5. Backend runtime command

The app starts from:

```bash
cd /opt/meeting-ai/app/backend
source .venv/bin/activate
python main.py
```

The backend reads configuration from:

- `backend/.env`
- `backend/app/infrastructure/config.py`

The backend bind address comes from:

- `API_HOST`
- `API_PORT`

## Frontend Deployment

### 1. Install Node.js

Use Node 20 or newer.

Example:

```bash
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
```

### 2. Install dependencies and build

```bash
cd /opt/meeting-ai/app/frontend
npm install
cp .env.example .env
```

Edit `frontend/.env`.

For recommended same-origin production:

```env
VITE_API_URL=/
```

Then build:

```bash
npm run build
```

This creates:

- `frontend/dist/`

### 3. What to change in frontend

Production-sensitive frontend locations:

- `frontend/.env`
- `frontend/src/config.ts`
- `frontend/vite.config.js`

What each one means:

- `frontend/.env`
  - This is the main production change point
  - Set `VITE_API_URL=/` if Nginx serves frontend and proxies backend from the same domain
  - Set `VITE_API_URL=https://api.your-domain.com` if frontend and backend use different domains

- `frontend/src/config.ts`
  - Current fallback is `http://localhost:8000`
  - If `VITE_API_URL` is set correctly, you usually do not need to edit this file
  - You may still update the fallback to avoid accidental localhost behavior in forgotten builds

- `frontend/vite.config.js`
  - This is mainly for local development
  - It does not control the built production app
  - You usually do not need to change it for deployment unless your local dev backend URL changes

## Backend Code Changes You Should Consider For Production

### 1. Tighten CORS if frontend and backend use different origins

Current backend CORS is very open in `backend/app/api/dashboard_api.py`:

- `allow_origins=["*"]`

That is acceptable for local development, but not ideal for production.

If you deploy frontend and backend on different origins, change it to your real frontend origin, for example:

```python
allow_origins=["https://app.your-domain.com"]
```

If you deploy same-origin through Nginx with `VITE_API_URL=/`, you can keep browser traffic on one origin and avoid most CORS complexity.

### 2. Review backend host binding

Recommended:

- use `API_HOST=127.0.0.1` if Nginx and backend run on the same server
- use `API_HOST=0.0.0.0` only if you intentionally want the backend directly reachable from the network

### 3. Do not rely on localhost defaults in production

Examples of development defaults in code:

- frontend fallback API URL is `http://localhost:8000`
- backend default CDP endpoint is `http://localhost:9222`

In production, always set the real values through `.env`.

## Nginx Setup

### Recommended same-origin Nginx layout

This is the cleanest production setup for this project:

- frontend served from `/`
- backend proxied from `/auth`, `/health`, `/meetings`, `/sessions`, `/analytics`, `/reports`, and other API routes

Create:

`/etc/nginx/sites-available/meeting-ai`

Example config:

```nginx
server {
    listen 80;
    server_name your-domain.com;

    root /opt/meeting-ai/app/frontend/dist;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /auth/ {
        proxy_pass http://127.0.0.1:8000/auth/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /health {
        proxy_pass http://127.0.0.1:8000/health;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /config/ {
        proxy_pass http://127.0.0.1:8000/config/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /meetings {
        proxy_pass http://127.0.0.1:8000/meetings;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /meetings/ {
        proxy_pass http://127.0.0.1:8000/meetings/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /sessions {
        proxy_pass http://127.0.0.1:8000/sessions;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /sessions/ {
        proxy_pass http://127.0.0.1:8000/sessions/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600;
    }

    location /analytics {
        proxy_pass http://127.0.0.1:8000/analytics;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /analytics/ {
        proxy_pass http://127.0.0.1:8000/analytics/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /reports {
        proxy_pass http://127.0.0.1:8000/reports;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /reports/ {
        proxy_pass http://127.0.0.1:8000/reports/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable it:

```bash
sudo ln -s /etc/nginx/sites-available/meeting-ai /etc/nginx/sites-enabled/meeting-ai
sudo nginx -t
sudo systemctl restart nginx
```

Then add SSL:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

## Backend systemd Service

Create:

`/etc/systemd/system/meeting-ai-backend.service`

```ini
[Unit]
Description=Meeting AI Backend
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/opt/meeting-ai/app/backend
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/meeting-ai/app/backend/.venv/bin/python main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable meeting-ai-backend
sudo systemctl start meeting-ai-backend
sudo systemctl status meeting-ai-backend
```

View logs:

```bash
journalctl -u meeting-ai-backend -f
```

## Google Chrome Authentication Service

This project does **not** use a normal Google OAuth web callback flow.

Instead, it uses:

- a real Chrome browser
- Playwright automation
- a persisted logged-in Chrome profile
- optionally a persisted `storage_state.json`

This is required because Google often blocks sign-in on obviously automated browsers.

### How the current code works

The code supports three modes:

- `persistent`
  - recommended default
  - you log in once manually using a real Chrome profile
  - the app reuses copies of that profile for each meeting session

- `cdp`
  - most robust
  - the app attaches to a Chrome instance you launched yourself with `--remote-debugging-port`

- `launch`
  - least reliable
  - Playwright launches a fresh browser context with `storage_state.json`
  - Google often rejects this mode

### Recommended production choice

Use one of these:

- `persistent` if you can log in once on the Ubuntu server and preserve `backend/auth/chrome_profile`
- `cdp` if you want a dedicated Chrome service that is always running and already authenticated

### Important persisted paths

These files/directories must survive redeployments:

- `backend/auth/chrome_profile`
- `backend/auth/storage_state.json`

If you delete them, the bot may lose Google sign-in and start failing to join meetings.

### One-time Google login on the server

From the backend directory:

```bash
source .venv/bin/activate
python -m app.infrastructure.auth.google_auth
```

This command:

- opens a real Chrome window
- lets a human sign in manually
- stores session state in the Chrome profile
- exports `storage_state.json`

### Problem on a headless Ubuntu server

If your server has no desktop session, the one-time login step cannot open a visible Chrome window by itself.

You have three practical options:

#### Option A: temporary desktop or VNC session

Install a lightweight desktop or VNC, SSH into the server with X forwarding or remote desktop, then run:

```bash
python -m app.infrastructure.auth.google_auth
```

This is usually the simplest first-time setup.

#### Option B: use CDP mode with a dedicated Chrome service

Launch Chrome on the server with remote debugging enabled and a persistent user-data directory.

Create:

`/etc/systemd/system/meeting-ai-chrome.service`

Example:

```ini
[Unit]
Description=Meeting AI Chrome CDP
After=network.target

[Service]
User=ubuntu
Environment=DISPLAY=:99
ExecStart=/usr/bin/xvfb-run -a /usr/bin/google-chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/opt/meeting-ai/chrome-cdp-profile \
  --no-first-run \
  --no-default-browser-check
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Then in `backend/.env`:

```env
BROWSER_CONNECT_MODE=cdp
CDP_ENDPOINT=http://127.0.0.1:9222
HEADLESS=true
```

After Chrome starts, connect to the server display or remote desktop once, sign in to Google in that Chrome profile, and keep the profile persistent.

#### Option C: run persistent mode with a server-side profile

Use:

```env
BROWSER_CONNECT_MODE=persistent
CHROME_USER_DATA_DIR=/opt/meeting-ai/app/backend/auth/chrome_profile
GOOGLE_STORAGE_STATE=/opt/meeting-ai/app/backend/auth/storage_state.json
```

Then log in once using a visible session on the server.

### What to change for Google Chrome auth

Main production-sensitive values:

- `BROWSER_CONNECT_MODE`
- `BROWSER_CHANNEL`
- `HEADLESS`
- `CHROME_USER_DATA_DIR`
- `GOOGLE_STORAGE_STATE`
- `CDP_ENDPOINT`

Main code files involved:

- `backend/app/infrastructure/auth/google_auth.py`
- `backend/app/services/automation/playwright_bot.py`
- `backend/app/infrastructure/config.py`

Usually you do **not** need to edit those Python files. You mainly set the correct environment variables and preserve the auth directories.

## What Must Change In Backend

This is the practical checklist for backend changes:

### Always change

- `backend/.env`
  - `ENVIRONMENT=production`
  - `API_HOST=127.0.0.1`
  - `API_PORT=8000`
  - `JWT_SECRET_KEY`
  - `ORACLE_*`
  - `SPACES_*`
  - `OPENROUTER_*`
  - `HRIS_*`
  - `BROWSER_CONNECT_MODE`
  - `CHROME_USER_DATA_DIR`
  - `GOOGLE_STORAGE_STATE`
  - `CDP_ENDPOINT` if using CDP

### Change if you want stronger production security

- `backend/app/api/dashboard_api.py`
  - replace `allow_origins=["*"]` with your real frontend origin if frontend and backend are on different origins

### Usually do not change

- `backend/main.py`
- `backend/app/infrastructure/auth/google_auth.py`
- `backend/app/services/automation/playwright_bot.py`

You normally configure production using `.env`, not by changing Python code.

## What Must Change In Frontend

This is the practical checklist for frontend changes:

### Always change

- `frontend/.env`
  - set `VITE_API_URL=/` for same-origin deployment
  - or set `VITE_API_URL=https://api.your-domain.com` for split-origin deployment

### Optional change

- `frontend/src/config.ts`
  - current fallback is localhost
  - not required if `.env` is always present during build
  - can be changed for safer production defaults

### Usually do not change

- `frontend/vite.config.js`
  - this is mostly a development server concern

## Split-Origin Deployment Notes

If you use:

- frontend at `https://app.your-domain.com`
- backend at `https://api.your-domain.com`

then do this:

1. set `frontend/.env`:

```env
VITE_API_URL=https://api.your-domain.com
```

2. tighten backend CORS in `backend/app/api/dashboard_api.py`:

```python
allow_origins=["https://app.your-domain.com"]
```

3. keep HTTPS enabled on both

4. make sure SSE routes are proxied with buffering disabled

Because the frontend uses `EventSource`, the backend already supports an `event_token` query parameter flow for SSE authentication. That part is already designed correctly for production browser behavior.

## IP / Domain Replacement Cheatsheet

Use this section when you are changing from local machine to Ubuntu server.

### Case 1: one server, one domain, recommended

Example:

- server public IP: `203.0.113.10`
- public domain: `meet.example.com`
- backend internal listen: `127.0.0.1:8000`

Change:

- DNS: point `meet.example.com` to `203.0.113.10`
- Nginx `server_name`: `meet.example.com`
- `frontend/.env`: `VITE_API_URL=/`
- `backend/.env`: `API_HOST=127.0.0.1`

Do not put `203.0.113.10` into backend source code.

### Case 2: same server, no domain, public IP only

Example:

- public server IP: `203.0.113.10`

Change:

- Nginx `server_name`: `203.0.113.10` or `_`
- frontend can still use `VITE_API_URL=/`
- backend still uses `API_HOST=127.0.0.1`

Again, the public IP belongs in Nginx and DNS, not inside app logic.

### Case 3: frontend and backend on separate domains

Example:

- frontend: `https://app.example.com`
- backend: `https://api.example.com`

Change:

- `frontend/.env`: `VITE_API_URL=https://api.example.com`
- backend CORS: `allow_origins=["https://app.example.com"]`
- Nginx or reverse proxy on both sides

### Case 4: Oracle database on another server

Example:

- Oracle host: `10.0.0.25`

Change:

- `backend/.env`:

```env
ORACLE_HOST=10.0.0.25
ORACLE_PORT=1521
ORACLE_SERVICE=YOUR_SERVICE
```

### Case 5: Chrome CDP on same server

Change:

- `backend/.env`:

```env
CDP_ENDPOINT=http://127.0.0.1:9222
```

### Case 6: DigitalOcean Spaces

If you still use Singapore Spaces, keep:

```env
SPACES_ENDPOINT=https://sgp1.digitaloceanspaces.com
```

You only change `SPACES_ENDPOINT` if:

- you move to another region
- you move to another S3-compatible provider

## Suggested Deployment Order

Follow this exact order:

1. prepare Ubuntu server
2. clone repo
3. install Python, Node, Nginx, Chrome dependencies
4. install backend dependencies
5. install Playwright Chrome
6. create backend `.env`
7. create frontend `.env`
8. build frontend
9. configure Nginx
10. configure backend systemd service
11. perform one-time Google Chrome authentication setup
12. start backend service
13. restart Nginx
14. verify login, dashboard, SSE, meeting join, transcript, and reports

## Verification Checklist

After deployment, verify these in order:

### Backend

- `curl http://127.0.0.1:8000/health` returns `200`
- systemd backend service stays up
- Oracle connection works
- HRIS validation works
- JWT login works

### Frontend

- main page loads from Nginx
- login works
- dashboard can load meetings
- no browser CORS errors

### SSE

- live updates connect successfully
- `EventSource` does not return `401`
- Nginx does not buffer SSE responses

### Chrome automation

- Chrome auth profile exists
- bot account is still signed in
- a test Google Meet can be joined
- captions can be read

### Reports and storage

- Markdown report generation works
- PDF generation works
- object storage upload works if enabled

## Recommended Final Production Choices

If you want the safest deployment path for this codebase on Ubuntu, use:

- Nginx on `80/443`
- backend on `127.0.0.1:8000`
- frontend built with `VITE_API_URL=/`
- `API_HOST=127.0.0.1`
- `BROWSER_CONNECT_MODE=persistent` or `cdp`
- persistent Chrome auth files under `backend/auth/`
- HTTPS with Certbot
- Oracle/Spaces/OpenRouter/HRIS configured in `backend/.env`

## Short Answer: What Do We Actually Change?

If you want the shortest possible checklist, change these:

### Backend

- `backend/.env`
  - `ENVIRONMENT`
  - `API_HOST`
  - `API_PORT`
  - `ORACLE_*`
  - `SPACES_*`
  - `OPENROUTER_*`
  - `JWT_SECRET_KEY`
  - `HRIS_*`
  - `BROWSER_CONNECT_MODE`
  - `CHROME_USER_DATA_DIR`
  - `GOOGLE_STORAGE_STATE`
  - `CDP_ENDPOINT`

### Frontend

- `frontend/.env`
  - `VITE_API_URL=/` or `https://api.your-domain.com`

### Reverse proxy / public IP

- Nginx `server_name`
- DNS record pointing your domain to the Ubuntu server public IP

### Optional code hardening

- `backend/app/api/dashboard_api.py`
  - replace `allow_origins=["*"]` with your real frontend origin

### Google Chrome auth

- install Chrome through Playwright
- run one-time Google login on the server
- preserve `backend/auth/chrome_profile`
- preserve `backend/auth/storage_state.json`

