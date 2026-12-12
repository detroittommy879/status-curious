# AGENTS.md: guide for AI coding agents

Status: Curious is a small self-hosted survey platform: FastAPI, one SQLite file, a plain HTML/JS frontend, and one Docker container. It's **beta**, so verify your changes with tests and don't assume production hardening.

## Orient yourself

| Need | Read |
|---|---|
| What exists and where | [docs/HOW_IT_WORKS.md](./docs/HOW_IT_WORKS.md) (file map, DB tables, concurrency, privacy model) |
| Running it / making a survey | [docs/GETTING_STARTED.md](./docs/GETTING_STARTED.md) |
| Response counts, closing, export, analysis | [docs/ANALYZING_RESULTS.md](./docs/ANALYZING_RESULTS.md) |
| HTTP API | [AGENT_API.md](./AGENT_API.md), live at `/surveys/docs` (OpenAPI) and `/surveys/llms.txt` |
| Reviewing a questionnaire's quality | [docs/SURVEY_REVIEW_SKILL.md](./docs/SURVEY_REVIEW_SKILL.md) |
| Creating and running surveys over the API (agent skill) | [skills/status-curious/SKILL.md](./skills/status-curious/SKILL.md) |
| Hosting somewhere other than Docker on your own machine | [docs/DEPLOYING.md](./docs/DEPLOYING.md) |
| A complete example survey | `surveys/adhd-ai-sentiment.json` |

Key code: routes in `app/main.py`, models and validation in `app/schemas.py`, all SQL in `app/db.py`. Branching lives in `app/branching.py` (server) and `static/js/branching.js` (browser). The two must behave identically, and `tests/test_branching_parity.py` fails if they don't. `app/logic_check.py` proves which questions can be shown (see below).

## Helping a human get going

When someone asks "how do I use this?", walk them through it in this order, and do the commands for them where you can:

1. **Run it:** `./scripts/init-env.sh && docker compose up -d --build` (Podman: `podman compose …`), then `curl http://127.0.0.1:3777/healthz`.
2. **Log in:** `http://127.0.0.1:3777/surveys/admin-surveys`, username `admin-surveys`, key = `ADMIN_API_KEY` in `.env`. Tell them where the key is; don't paste the secret into chat logs unless they ask.
3. **Pin down the goal before the questions:** ask them (a) what curiosity started this and (b) the one question the survey should answer. These go into Editor → Pre-survey review.
4. **Draft questions:** either in the dashboard editor, or by writing JSON and `POST /surveys/api/surveys` with header `X-API-Key`. Start as `status: "draft"`. Run the review checklist in `docs/SURVEY_REVIEW_SKILL.md` over the draft and discuss the findings with them.
5. **Check the logic, every time questions or `show_if` rules change:** `python -m app.logic_check surveys/<file>.json`, or `GET /surveys/api/admin/surveys/<slug>/logic-check` (dashboard → Logic check). Fix every error. Explain every warning to the human in plain words. A typical warning: an optional checklist left blank silently hides a later question (fix: make it required, or use `not_in ["none_option"]` instead of `in [...]`). For extra assurance, run the browser check in `tests/e2e/README.md`.
6. **Collect feedback:** turn on the review page and share `/surveys/s/<slug>/feedback`. Summarize what comes in via `GET /surveys/api/admin/surveys/<slug>/feedback`.
7. **Launch:** status `open`, dataset `pilot` for a few testers (they see a "test run" notice), then `live`. One `?source=<channel>` link per place they post. Before going live, read the pilot responses with them (`GET …/responses?dataset_mode=pilot`) and fix questions while it's still allowed.
8. **Monitor and finish:** see `docs/ANALYZING_RESULTS.md`.

## Rules that protect data and participants

- **Never commit** `.env`, `data/`, `*.db`, exports, or `*.local.md` files. They hold secrets, responses or deployment details. `.gitignore` covers them; don't weaken it.
- **Questions lock at the first live response.** The API returns `409`; fork instead (`POST /surveys/api/admin/surveys/<slug>/fork`). During the pilot, edits are allowed and bump `schema_version` automatically. Never rename question or option IDs that have data. If the response includes `translation_warning`, tell the human which languages still show old wording.
- **Prefer reversible actions.** `DELETE` on a survey archives it, and on a response or review moves it to the trash; both can be restored. Every save is a revision (`GET …/revisions`, `POST …/revisions/<n>/restore`). Only use `?purge=true` (permanent) when the human explicitly asks, and say what will be lost first.
- **Don't touch the live database** for experiments. Tests and `scripts/verify.sh` use throwaway databases. To try something, start a separate container with `DATABASE_PATH=/tmp/x.db`.
- **Schema changes must be additive** (new nullable or defaulted columns, added in `Database.init_db()`), so existing deployments upgrade on restart.
- **Free text is private.** Don't put free-text answers into public snapshots, commits, issues or chat summaries meant for publishing. Quote it only to the owner.
- **Keep one uvicorn process.** Rate limits are in-memory and SQLite has one writer.
- Agent submissions (`POST …/responses` with the admin key) are recorded as `source: "agent"`. Never use them to fabricate real-looking data in a live survey.

## Analyzing results with a human

Export CSV/JSON and the survey definition, then follow the outline in `docs/ANALYZING_RESULTS.md`: clean up, describe with correct denominators, compare the groups in the research question, theme free text with a human checking every theme, state sample limitations, then visualize. That outline is a starting point. Choose the analysis and presentation that best fit their question, and offer alternatives.

**Before sharing any results**, follow the [privacy review](./docs/ANALYZING_RESULTS.md#privacy-review-before-sharing-results), including for emails and updated reports. Have several models independently try to infer hidden answers from the proposed release and earlier reports. Keep participant records out of prompts. A human must check the findings. Withhold risky details, repeat the checks and get the owner's approval for the exact version. If the full public output cannot be checked, do not publish.

## Before you finish a change

```bash
./scripts/verify.sh        # schema checks + logic check + pytest + load rehearsal + synthetic report
```

If you change branching, change `app/branching.py` and `static/js/branching.js` together. The parity test needs Node.js; `verify.sh` borrows the host's `node` when running in Docker.

If Python deps aren't installed locally, `verify.sh` runs inside the Docker image automatically. Add tests in `tests/` for new behavior. For UI changes, load the page in a browser at about 360 px wide as well as desktop width.
