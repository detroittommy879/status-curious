# Getting started

From nothing to a running survey you can share. It takes about 10 minutes if you already have Docker or Podman.

> Beta software. Back up `data/` and check results before you publish them.

## 1. Run it

### Docker

```bash
git clone <this repo> surveys && cd surveys
./scripts/init-env.sh              # creates .env with random secrets and your UID/GID
docker compose up -d --build
curl http://127.0.0.1:3777/healthz # {"status":"ok","db":true}
```

### Podman

The same `docker-compose.yml` works with `podman compose up -d --build` (Podman 4.7+) or `podman-compose up -d --build`.

Rootless Podman maps container users differently. If the container can't write the database (`unable to open database file` in `podman logs status-curious`), give `./data` to the container user:

```bash
mkdir -p data && podman unshare chown -R 1001:1001 data
```

### Without containers (development)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
DATABASE_PATH=./data/surveys.db SEED_DIR=./surveys ADMIN_API_KEY=dev PROXY_MODE=direct \
  uvicorn app.main:app --reload --port 3777
```

### Where things are

| Thing | Location |
|---|---|
| Settings and secrets | `.env` (never commit it; `.gitignore` already excludes it) |
| Database (all responses) | `data/surveys.db` (plus `-wal`/`-shm` files while running) |
| Survey definitions loaded at startup | `surveys/*.json` |
| Logs | `docker compose logs -f` (answers and secrets are never logged) |

## 2. Open the pages

With the default `BASE_PATH=/surveys` and `PORT=3777`:

| Page | URL |
|---|---|
| Survey list | `http://127.0.0.1:3777/surveys/` |
| A survey | `/surveys/s/<slug>` (add `?source=<channel>` to tag where people came from) |
| Review (feedback) page | `/surveys/s/<slug>/feedback` |
| Public results status | `/surveys/s/<slug>/results` |
| Owner dashboard | `/surveys/admin-surveys`, username `admin-surveys`, key = `ADMIN_API_KEY` from `.env` |
| API docs | `/surveys/docs` and `/surveys/llms.txt` |

## 3. Make a survey

**In the dashboard (easiest):** Surveys → **+ New survey**. Fill in the title and slug, then write your questions: single or multiple choice, 1–N scales, or short or long text. Each question can have help text, an explainer, and an optional "show only if" rule based on earlier answers. Save. New surveys start as **draft**, so nobody can take them yet.

**As a file:** copy `surveys/adhd-ai-sentiment.json`, change `slug`, the questions and the texts, and restart the container. Files in `surveys/` are loaded on startup. An existing survey is only replaced from its file while it has zero responses *and* you've bumped `schema_version`.

Write down two things before writing questions. They feed the review page, and they keep the survey honest:

1. **Why this survey exists:** the curiosity that started it, in your own words.
2. **The question it's trying to answer:** one or two sentences. Every question in the survey should help answer it.

### Check the logic

If any question has a "show only if" rule, open **Logic check** (on the survey card, or **Check logic** in the editor for unsaved changes). It tries every combination of earlier answers and shows, in plain English, who sees each question. It flags questions nobody can reach, and optional questions that hide a later question when someone leaves them blank. Fix the red items, and read the yellow ones.

## 4. Get feedback on the questions first (recommended)

In the editor, open **Pre-survey review**, tick *Review page is open*, fill in the two texts above, and save. Share `/surveys/s/<slug>/feedback` with people in your target group. Each reviewer sees:

- every question on the left, exactly as participants will see it (anything they answer there is not saved),
- a panel on the right: 👍 good as-is, 🤔 confusing, ✏️ could be more useful, 🧩 options don't fit me, 🙈 too personal, 🗑️ pointless for the goal, plus a comment box,
- at the end: "will these questions answer the original question?", length, what's missing, open comments, and "propose a question".

Read the results under **Feedback** in the dashboard ("Most criticized first" is a good starting view). Revise, and repeat if needed. The review page works while the survey is still a draft.

## 5. Launch

1. In the editor, set **Status → Open**. Keep **Dataset → Pilot** for your first handful of testers. While in pilot, participants see a "🧪 Test run" badge and a notice that their answers won't be counted in the final results.
2. Optionally turn on the **Share button**, and describe who the survey is for. Shared links are tagged `?source=share-<channel>`.
3. Make one link per place you post with **Copy link with ?source=…**, e.g. `/surveys/s/<slug>?source=reddit-xyz`.
4. When the pilot looks right, switch **Dataset → Live** (the **Switch to live mode** button). Pilot answers are kept separately and never mix into live data, exports or snapshots. The test-run notice disappears.

### Changing questions

- **During the pilot** you can still edit questions; that's what a pilot is for. If pilot responses already exist, saving gives the survey a new version number (`2.1.0` → `2.1.1`), so each pilot answer stays tied to the wording it saw. If the survey has translations, the editor warns you which languages still show the old wording.
- **Once the first live response arrives**, the questions lock (otherwise early and late answers wouldn't be comparable). To change them, **Fork** the survey into a new draft and launch that as the next version.

### Undo, history and the trash

Nothing you do in the dashboard deletes data outright:

- **History:** every save is kept. **History & Trash → Restore** brings back any earlier version as a new version (the one you're leaving stays in the list).
- **Archive** hides a survey everywhere, with its responses and reviews. Restore it from *Archived surveys* at the bottom of the Surveys tab.
- **Trash:** responses (Review & Publish → Individual responses) and reviews (Feedback) go to the trash first. They're left out of counts, exports and snapshots, and can be restored.
- **Delete forever** only works on something already archived or trashed. Use it when someone asks for their data to be removed.

## 6. Put it on the internet

The container only listens on `127.0.0.1:3777`. Put a reverse proxy or tunnel in front of it, and set `PROXY_MODE` so rate limits see real client IPs:

| You have | `PROXY_MODE` |
|---|---|
| Nothing in front (local testing) | `direct` |
| Nginx / Caddy / Apache on the same machine | `reverse_proxy` |
| Cloudflare (proxied DNS or `cloudflared` tunnel), with or without a proxy behind it | `cloudflare` |

Caddy example (handles HTTPS automatically):

```
surveys.example.com {
    reverse_proxy 127.0.0.1:3777
}
```

Update the survey's privacy facts so they describe what *your* proxy logs. Most proxies record IP addresses for some number of days.

## 7. Check it's working

```bash
./scripts/verify.sh   # full test suite on throwaway databases
```

Then read [ANALYZING_RESULTS.md](./ANALYZING_RESULTS.md) for checking response counts and wrapping up.
