# Deploying to Railway (free plan for the demo, paid plan afterwards)

> 🇪🇸 Versión en español: [DESPLIEGUE_RAILWAY.md](DESPLIEGUE_RAILWAY.md)

Runs CHK Profit (backend + frontend) on Railway with no server to manage. Meant for **showing it to management on the free
plan** and, if approved, moving to a paid plan without redoing anything. A free always-on alternative that takes more manual
work: [DESPLIEGUE_ORACLE.md](DESPLIEGUE_ORACLE.md) (Spanish).

> Railway's limits and button names change. Confirm the current plan at https://railway.com/pricing.
> This guide reflects a real deployment done in December 2026 (project `chk-profit`, environment `production`).

## 0. What happens when the project goes to sleep (and how data catches up)

With **Serverless** enabled (or on plans that force it), a service with no traffic sleeps and **wakes on the next visit**.
On wake, the backend starts from scratch and the code itself recovers what was missed:

1. The scheduler waits `CHK_AUTO_SYNC_START_DELAY_SECONDS` (90 s by default; we use **10** on Railway).
2. It runs a **startup** pass over every configured source, ignoring the 6-hour interval
   (unless the last run was less than 10 minutes ago).
3. It re-reads the **whole gap** since the last successful sync: up to 365 days for TikTok Shop and 180 for TikTok Ads and
   Walmart, plus 2 days of overlap (`catch_up_days` in `backend/app/sync_jobs.py`). No manual load is needed.

For the demo: the first visit after a sleep loads slowly and new data appears 1–2 minutes later. With **Serverless off**
(the default) this does not happen, but credit is consumed while the service is running.

## 1. Requirements

- A https://railway.com account and the repo on GitHub (private is fine).
- **A recent Railway CLI.** An old 4.x could not see the project or create anything. Install the latest:
  `npm install -g @railway/cli@latest`, then check with `railway --version`.
- Your `backend\.env` and `frontend\.env.local` with production values.

## 2. Create the project and services

1. Sign in with `railway login` in an **interactive terminal** (without one it answers
   "Cannot login in non-interactive mode").
2. Create the empty project `chk-profit`. If the CLI refuses, do it in the dashboard (**New Project → Empty Project**).
3. Link it: `railway link -p <PROJECT-ID> -e production`.
4. Create both services with their non-secret variables:
   ```bash
   railway add -s backend  -v PORT=8000 -v RAILWAY_RUN_UID=0 -v CHK_AUTO_SYNC_START_DELAY_SECONDS=10
   railway add -s frontend -v BACKEND_URL=http://backend.railway.internal:8000 -v 'NGINX_RESOLVER=[fd12::10]'
   ```
   The names `backend` and `frontend` matter: they form the internal address `backend.railway.internal`.
5. **Backend volume** at `/data` (in Git Bash on Windows prefix `MSYS_NO_PATHCONV=1`, otherwise `/data` is rewritten into a
   Windows path):
   ```bash
   railway service link backend
   MSYS_NO_PATHCONV=1 railway volume add -m /data
   ```
6. **Public domain for the frontend only:** `railway domain -s frontend`. The backend stays private.

## 3. Environment variables

**Backend** (everything in `backend\.env` plus the ones below). Do not define `CHK_AUTH_REQUIRED`. `CHK_DATABASE_URL` must be
Supabase's *Session pooler* (port 5432).

| Variable | Value | Why |
|---|---|---|
| `PORT` | `8000` | Backend port |
| `RAILWAY_RUN_UID` | `0` | Railway volumes mount as root; without this the app cannot write to `/data` |
| `CHK_AUTO_SYNC_START_DELAY_SECONDS` | `10` | Sync soon after waking up |
| `TIKTOK_ORGANIC_TOKENS_FILE` | `/data/tiktok_organic_tokens.json` | **Required:** without it the TikTok Organic token lives on the container disk and is lost on every deploy |
| `TTS_CREATOR_TOKENS_FILE` | `/data/tokens_creator.json` | Same for the Creator token |

`TTS_TOKENS_FILE` (TikTok Shop) already points to `/data` from the Dockerfile.

**Frontend:** `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` (only the *publishable* key; they end up inside the
browser JavaScript), plus `BACKEND_URL` and `NGINX_RESOLVER=[fd12::10]` (verified: the `/api` proxy works with that resolver).

**Uploading them without exposing them:** paste the contents of `backend\.env` into the service's *Raw Editor* (Variables
tab), or use the CLI with a script that reads the file at run time
(`railway variables --service backend --skip-deploys --set K=V ...`) and never prints values. After uploading, the dashboard
shows an "Apply N changes" banner: the next deploy applies them.

## 4. Deploy

With the CLI (uploads local code; it does not need to be on GitHub):
```bash
railway up backend  --path-as-root -s backend  -d
railway up frontend --path-as-root -s frontend -d
```
Alternative: connect the GitHub repo to each service (Root Directory `backend` and `frontend`). Check status with
`railway service list`. Verify `https://YOUR-DOMAIN/api/health` (it should answer `{"status":"ok"}`).

**What failed the first time:** the backend build was rejected with *"docker VOLUME is not supported, use Railway Volumes"*.
Railway does not accept the Dockerfile `VOLUME` instruction; it is already removed from `backend/Dockerfile`.

## 5. After the first deploy

1. **Supabase → Authentication → URL Configuration:** *Site URL* = the Railway domain, and add it to *Redirect URLs*.
2. **TikTok Organic:** authorization works by **pasting the URL**. In the app, click authorize, accept on TikTok, and TikTok
   redirects to the URL registered in the portal (`TIKTOK_ORGANIC_PROD_REDIRECT_URI`). Even if that page is blank or shows an
   error, copy the **full URL** from the address bar and paste it into the app. The portal redirect does not need changing.
   Make sure `TIKTOK_ORGANIC_ENV` is what you want (`production` only if TikTok already approved the app; otherwise `sandbox`).
3. **TikTok Shop:** re-authorize from its connection screen. Tokens rotate and are not copied between environments.
4. **Serverless:** service → Settings → *Serverless*. Off = it never sleeps. Check it on the backend **and** the frontend.
5. **Test persistence:** `railway service redeploy -s backend -y`, then confirm TikTok Organic is still connected.

## 6. What changes on the paid plan (for the proposal)

| | Trial / free plan | Paid plan |
|---|---|---|
| Always-on services | While credit lasts | Yes |
| Scheduled sync and email/Slack digest | Stop if the service sleeps | Continuous |
| First access | Possible cold start + 1–2 min | Immediate, data up to date |
| Custom domain | No | Yes |
| Resources per service | Low limits | Adjustable to need |

The trial showed **30 days or $4.98** (whichever comes first). Two services running 24/7 can exhaust the credit sooner; check
*Usage*. Prices and caps: https://railway.com/pricing.

## Troubleshooting

| Symptom | What to check |
|---|---|
| The CLI cannot see or create the project | Update the CLI (`npm i -g @railway/cli@latest`) |
| `Cannot login in non-interactive mode` | Run `railway login` in a normal terminal |
| `railway volume add` says "Mount path must start with /" | Use `MSYS_NO_PATHCONV=1` in Git Bash |
| `railway volume add` crashes with a `panic` | Link the service first: `railway service link backend` |
| Backend build: "docker VOLUME is not supported" | Remove `VOLUME` from the Dockerfile |
| Frontend returns 502 on `/api` | `BACKEND_URL` (exact service name and port 8000) and `NGINX_RESOLVER` |
| TikTok Organic disconnects after a deploy | `TIKTOK_ORGANIC_TOKENS_FILE=/data/...` is missing |
| TikTok Shop: `98001004 Invalid parameters` | No tokens in the volume: re-authorize |
| Login fails | Supabase *Site URL* and *Redirect URLs*; `SUPABASE_URL` on the backend |
| Stale data after waking up | Wait 1–2 min; check backend logs and sync status |
