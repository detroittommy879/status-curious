# Deploying Status: Curious

This page covers where you can host Status: Curious, including free options, and what to change for each. It's written so an AI coding agent can follow it for you: point yours at this file and say where you want to host.

> **Prices and free tiers change.** Everything below was checked in **December 2026**. Before you rely on a free tier, open the provider's current pricing page.

## What Status: Curious needs

Three things. Any host that gives you all three works:

1. **One long-running process.** That's `uvicorn app.main:app` with one worker. Rate limits are kept in memory, and SQLite allows one writer at a time. Don't run several copies side by side.
2. **A disk that survives restarts.** All data (surveys, responses, history) lives in one SQLite file, `DATABASE_PATH`. If the disk gets wiped on restart or redeploy, **your responses are gone**.
3. **HTTPS in front**, and the right `PROXY_MODE`, so rate limits see each visitor's real IP (see [Check the client IP](#check-the-client-ip)).

Serverless hosts (Vercel, Netlify Functions, Cloudflare Workers, AWS Lambda) fail 1 and 2: there's no lasting process and no lasting disk. So do free "web service" tiers that wipe the disk when they sleep. Status: Curious won't keep data on them without the changes in [Porting to serverless](#porting-to-serverless).

## Options at a glance

| Where | Cost | Data survives restarts? | Good for |
|---|---|---|---|
| **A computer you already have** (home server, old laptop, Raspberry Pi) + **Cloudflare Tunnel** | Free (a domain costs ~$10/yr; a quick tunnel needs none, but its URL is random and temporary) | ✅ | The cheapest real option. The machine must stay on. |
| **Free cloud VM:** Oracle Cloud Always Free (Arm), Google Cloud free tier (`e2-micro`, US regions) | Free within the limits | ✅ | Free and always on. Signup asks for a card. Oracle reportedly cut its free Arm allowance to 2 CPUs / 12 GB in mid-2026, and new instances often fail with "out of capacity". Status: Curious only needs ~256 MB of RAM. |
| **Small paid VPS** (any provider) | A few dollars a month | ✅ | The simplest reliable setup: Docker + Caddy, exactly like [GETTING_STARTED.md](./GETTING_STARTED.md). |
| **Platform with a persistent volume:** Fly.io, Railway, Render (paid) | Low; Fly.io announced a free plan in Nov 2026, so check its terms | ✅ only with a volume attached | No server to manage. Needs a few changes (below). |
| Render free, Hugging Face Spaces free, Vercel, Netlify, Cloudflare Workers | Free | ❌ | Not without [porting](#porting-to-serverless). Data is lost on restart, sleep or redeploy. |

**Recommendation:** if you have a machine that stays on, use **Cloudflare Tunnel** (recipe B). Otherwise use a **free or cheap VM with Docker** (recipe A).

---

## Recipe A: any Linux VM with Docker (Oracle, Google Cloud, any VPS)

1. Create the VM (Ubuntu or Debian is fine). Open ports 80 and 443 in the provider's firewall or security list. Oracle also needs them opened in the VM's own `iptables`.
2. Install Docker and Git, clone the repo, then:
   ```bash
   ./scripts/init-env.sh
   docker compose up -d --build
   curl http://127.0.0.1:3777/healthz
   ```
3. Install [Caddy](https://caddyserver.com/) for automatic HTTPS. Point a DNS name at the VM and add this to `/etc/caddy/Caddyfile`:
   ```
   surveys.example.com {
       reverse_proxy 127.0.0.1:3777
   }
   ```
4. Set `PROXY_MODE=reverse_proxy` in `.env`, then `docker compose up -d`.
5. [Check the client IP](#check-the-client-ip), then set up [backups](#backups).

On Arm VMs (Oracle Ampere) the image builds natively; nothing changes.

## Recipe B: your own machine + Cloudflare Tunnel (free)

No open ports and no public IP needed. Cloudflare connects to your machine from the inside.

1. Run Status: Curious with Docker (recipe A, steps 2) or without it (recipe C).
2. Install `cloudflared`.
   - **Quick test, no account:** `cloudflared tunnel --url http://127.0.0.1:3777` prints a random `*.trycloudflare.com` URL. It's fine for a pilot, but the URL changes every time and comes with no uptime promise.
   - **Your own domain (free Cloudflare account, domain using Cloudflare DNS):**
     ```bash
     cloudflared tunnel login
     cloudflared tunnel create surveys
     cloudflared tunnel route dns surveys surveys.example.com
     ```
     Then `~/.cloudflared/config.yml`:
     ```yaml
     tunnel: surveys
     credentials-file: /home/YOU/.cloudflared/<tunnel-id>.json
     ingress:
       - hostname: surveys.example.com
         service: http://127.0.0.1:3777
       - service: http_status:404
     ```
     Then `sudo cloudflared service install` so it starts on boot.
3. Set `PROXY_MODE=cloudflare` in `.env` and restart Status: Curious.
4. [Check the client IP](#check-the-client-ip).

## Recipe C: without Docker (plain Python)

For hosts where Docker isn't available or wanted: a VM, a home server, or a "VPS-like" host with shell access.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
./scripts/init-env.sh                       # writes .env with random secrets
mkdir -p data
DATABASE_PATH=./data/surveys.db SEED_DIR=./surveys \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 3777 --workers 1 --no-access-log
```

Python 3.11 or newer. Settings come from `.env` in the working directory or from environment variables. `DATABASE_PATH` and `SEED_DIR` default to the Docker paths (`/app/...`), so **always set them** outside Docker.

To keep it running, use a systemd unit (`/etc/systemd/system/status-curious.service`):

```ini
[Unit]
Description=Status: Curious surveys
After=network.target

[Service]
User=surveys
WorkingDirectory=/srv/status-curious
Environment=DATABASE_PATH=/srv/status-curious/data/surveys.db
Environment=SEED_DIR=/srv/status-curious/surveys
ExecStart=/srv/status-curious/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 3777 --workers 1 --no-access-log
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now status-curious
```

Then put Caddy (recipe A, step 3) or a tunnel (recipe B) in front.

## Recipe D: a platform with a persistent volume (Fly.io, Railway, Render paid)

> **Outline, not tested end to end.** The same rules apply on each platform. Have your agent follow them and run the checks at the end.

What to configure on any of these platforms:

| Setting | Value |
|---|---|
| Build | The repo's `Dockerfile` |
| Internal port | `8000` |
| Instances | **Exactly 1.** Turn off autoscaling and multi-region |
| Volume | Mount a persistent volume at `/app/data`; 1 GB is plenty |
| Environment | `DATABASE_PATH=/app/data/surveys.db`, `SEED_DIR=/app/surveys`, `PROXY_MODE=reverse_proxy`, `BASE_PATH=/surveys` |
| Secrets | `ADMIN_API_KEY`, `DEDUP_HMAC_SECRET`, `FORM_TOKEN_SECRET`: long random strings (`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`). **If they're unset, the app makes random ones at every start**: your admin key changes and form tokens break on each restart |
| Health check | `GET /healthz` |

Two things commonly go wrong:

- **Volume permissions.** The image runs as user `1001` (`APP_UID`/`APP_GID` build args), and some platforms mount volumes owned by root. If startup fails with `unable to open database file`, either build with the UID the platform uses, or add a start command that `chown`s `/app/data` before dropping privileges. Don't run as root permanently.
- **Sleeping machines.** Letting the platform stop the machine when idle is fine: data is on the volume and the next request wakes it. The first visitor waits a few seconds. Never let it start a *second* machine.

Fly.io sketch (`fly.toml`); check the field names against Fly's current docs:

```toml
app = "my-surveys"
primary_region = "iad"

[env]
  DATABASE_PATH = "/app/data/surveys.db"
  SEED_DIR = "/app/surveys"
  PROXY_MODE = "reverse_proxy"

[[mounts]]
  source = "status_curious_data"
  destination = "/app/data"

[http_service]
  internal_port = 8000
  force_https = true
  auto_stop_machines = "stop"
  auto_start_machines = true
  min_machines_running = 0
```

```bash
fly volumes create status_curious_data --size 1
fly secrets set ADMIN_API_KEY=... DEDUP_HMAC_SECRET=... FORM_TOKEN_SECRET=...
fly deploy && fly scale count 1
```

---

## Check the client IP

Rate limits and duplicate flags key on each visitor's IP. If `PROXY_MODE` doesn't match your setup, the app sees your proxy's IP for everyone. Then all visitors share one rate limit (10 submissions a minute **for the whole site**).

After deploying, from your own computer:

```bash
curl -s -H "X-API-Key: $ADMIN_API_KEY" https://surveys.example.com/surveys/api/admin/verify
```

`client_ip_seen` should be **your** public IP (compare with `curl ifconfig.me`). If it shows a private address (`10.x`, `172.16–31.x`, `192.168.x`, `fdaa:…`) or the proxy's address:

- behind Cloudflare: `PROXY_MODE=cloudflare`;
- behind another proxy or platform: `PROXY_MODE=reverse_proxy`, and make sure `TRUSTED_PROXY_IPS` includes the address shown as `connected_from`.

## Backups

Everything is in one file. Copy it while the app runs:

```bash
sqlite3 data/surveys.db ".backup 'data/backup-$(date +%F).db'"
```

On a platform, run that inside the machine (`fly ssh console`, etc.) and download the file. Do this before every upgrade and on a schedule while a survey is live.

## Porting to serverless

To run on Vercel, Netlify, Cloudflare Workers or Lambda, an agent would need to change three things:

1. **Storage (`app/db.py`).** All SQL lives in this one file. Swap local SQLite for a hosted SQLite-compatible database: Turso/libSQL (works from Vercel/Lambda), or Cloudflare D1 (Workers only; free-tier daily read/write caps have been enforced since Sept 2026). Keep transactions short. The idempotency and "BEGIN IMMEDIATE" logic needs an equivalent.
2. **Rate limits (`app/security.py`).** They're in-memory, so each serverless instance would have its own count. Move them to a shared store (Redis/Upstash, Workers KV, D1), or rely on the platform's rate limiting.
3. **Startup work (`app/main.py`, `app/seed.py`).** Seeding from `surveys/*.json` and migrations run at startup. On serverless that happens on every cold start, so make them a one-off deploy step.

That's a real project, not a config change. Run `./scripts/verify.sh` after porting: the tests use the same `Database` interface.
