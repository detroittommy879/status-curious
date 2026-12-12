# How it works

## Overview

```
browser ──► (your proxy / Cloudflare) ──► uvicorn (1 process, FastAPI) ──► data/surveys.db (SQLite, WAL)
                                             │
                                             └── static/ (plain HTML + JS, no build step)
```

- **Backend:** Python 3.11, FastAPI and Pydantic. Everything lives in `app/`.
- **Frontend:** hand-written HTML/CSS/JS in `static/`. Pages are served with a few placeholders filled in (`__BASE_PATH__` etc.). There's no bundler or framework.
- **Storage:** one SQLite file. Survey definitions are stored as JSON inside it. `surveys/*.json` only seeds new surveys at startup.

## Files

| Path | Role |
|---|---|
| `app/main.py` | All routes: pages, public API, feedback API, owner/agent API, request-size limit, security headers |
| `app/schemas.py` | Pydantic models: survey definition, question types, feedback and share settings, submission validation (`validate_and_normalize_answers`) |
| `app/db.py` | SQLite schema, additive migrations, every query (`Database` class) |
| `app/branching.py` | `show_if` rules: evaluation and validation. The browser copy is `static/js/branching.js`; a parity test keeps them identical |
| `app/logic_check.py` | Proves which questions can be shown, and to whom (see below) |
| `app/analytics.py` | Counts, denominators, crosstabs, CSV export, snapshot aggregates with small-group suppression |
| `app/feedback.py` | Validates review submissions and builds the owner's feedback summary |
| `app/security.py` | Rate limiter, client-IP resolution per `PROXY_MODE`, keyed network hash, signed form tokens, admin auth |
| `app/seed.py` | Loads `surveys/*.json` at startup |
| `app/config.py` | Settings from environment / `.env` |
| `static/js/survey.js` | Participant survey flow |
| `static/js/feedback.js` | Review (pre-survey feedback) page |
| `static/js/ui-common.js` | Question rendering and share card shared by the two pages above |
| `static/js/admin*.js` | Owner dashboard: list, editor, feedback viewer, review and publish |
| `static/js/i18n.js` | Interface strings in en / zh-Hans / hi / es |
| `surveys/*.json` | Survey definitions (example: `adhd-ai-sentiment.json`) |
| `tests/` | pytest suite (`./scripts/verify.sh` runs it all) |

## Data model (SQLite)

| Table | One row per | Notes |
|---|---|---|
| `surveys` | survey | Definition columns plus `questions_json`, `translations_json`, `feedback_json`, `share_json`, `forked_from` |
| `responses` | completed submission | `answers_json` keyed by question ID, `schema_version`, `response_locale`, `recruitment_source`, `dataset_mode` (`pilot`/`live`), `duplicate_signal`, `is_hidden`. `UNIQUE(survey_id, idempotency_key)` |
| `feedback_submissions` | review from the feedback page | Per-question tags and comments (with the wording the reviewer saw), whole-survey answers, proposed questions. Never mixed with `responses` |
| `published_snapshots` | public results release | Frozen, suppressed aggregates. The public results page only ever reads this table |
| `results_signups` | "email me the results" sign-up | Email, language and date only. No response ID, IP hash or time of day, so it can't be matched to answers. Really deleted (no trash): emails are personal data |
| `place_suggestions` | "know a community?" suggestion | Free text from the thank-you screen. Owner only |
| `survey_revisions` | saved version of a survey | Append-only. The full definition JSON after every create, save, fork or restore, with a note. Restoring adds a new row |

**Soft delete.** `surveys`, `responses` and `feedback_submissions` have a `deleted_at` column. Archiving a survey or trashing a response or review sets it; every query leaves those rows out unless it asks for them. Rows are only physically removed by an explicit purge (`DELETE …?purge=true`) of something already archived or trashed.

Answers are stored as stable option IDs (`"days_10_19"`), not display labels, so translations and rewording don't break analysis.

Schema changes are **additive only**. `Database.init_db()` adds missing columns and tables on startup, so updating the code never needs a manual migration and never drops data.

## Will SQLite cope if lots of people submit at once?

Yes, for anything a community survey will see. Here's why:

- **WAL mode** lets readers and the single writer work at the same time.
- Each submission is one tiny `BEGIN IMMEDIATE` transaction (a few milliseconds). Concurrent writers **wait in line** (`busy_timeout` 5 s, connection timeout 10 s) instead of failing.
- **Measured:** a burst of 1,000 submissions, 250 arriving simultaneously, on a small ARM VM: **1,000 saved, 0 errors**, about 55 saves per second. Under that extreme burst, the slowest request took 9 s. A busy Reddit post produces maybe a few submissions per second at peak.
- If a save ever *did* fail, the participant sees "your response was NOT saved" with their answers still on screen. Retrying is safe because the idempotency key stops double-counting.

Keep **one uvicorn process** (the default). Rate limiting is held in memory per process, and one process is plenty for SQLite anyway.

Back up while running, without stopping anything:

```bash
sqlite3 data/surveys.db ".backup 'data/surveys-backup-$(date +%F).db'"
```

## How do I know the branching works?

There are three layers, from strongest to most realistic:

1. **Logic check (a proof, for your survey).** A `show_if` rule can only test whether an earlier answer includes particular options. So every possible answer falls into a few groups: each option a rule mentions, "some option no rule mentions", and "left blank". `app/logic_check.py` tries every combination of those groups for every question. Because nothing else can affect a rule, this covers every way anyone could fill in the survey. It reports:
   - **errors:** a question nobody can ever see;
   - **warnings:** an optional question that, left blank, makes a later question impossible to reach; a rule that never hides anything;
   - **notes:** normal follow-ups, and very strict rules;
   - for each conditional question, a plain-English "shown only if", plus an example set of answers that shows it. That example is replayed through the server's own validator.

   Run it with `python -m app.logic_check surveys/*.json`, open dashboard → **Logic check**, use the editor's **Check logic** button (it checks unsaved changes), or call `GET /api/admin/surveys/<slug>/logic-check`. `verify.sh` runs it on every survey file. A test compares it with plain brute force (every literal answer combination) on hundreds of random surveys.
2. **Browser = server.** `tests/test_branching_parity.py` runs thousands of generated surveys and answers through both the Python and the JavaScript rule evaluators, and fails on any difference.
3. **The real page.** `tests/e2e/browser_paths.js` drives the actual survey page in a headless browser. It enters each proven example path, then clicks randomly (including changing and clearing answers). After every step, the questions on screen must match the rules. See `tests/e2e/README.md`.

None of this checks whether a question is *worded* well or worth asking. That's what the review page is for.

## Privacy model

- No accounts, names or emails. Raw IP addresses are never stored. A per-survey keyed hash of the network is kept only to *flag* possible duplicates, not to block them by default.
- Public snapshots omit raw free text. Structured answers can still contribute to aggregates even when the question is marked `private`.
- Public results exist only after the owner publishes a snapshot by hand. The app hides small positive counts (default threshold 5). Totals or earlier releases can reveal them. Follow the [privacy review](./ANALYZING_RESULTS.md#privacy-review-before-sharing-results) before sharing results.
- Shared links carry a channel tag (`share-<source>`), never a per-person ID.
- Your reverse proxy probably logs IPs. Say so in the survey's privacy facts.

## Survey lifecycle

```
draft ──(review page optional)──► open: pilot ──► open: live ──► closed ──► publish snapshot(s)
  ▲                       questions editable  │   questions lock at the first live response
  └─────────── fork (new draft) ◄─────────────┘

any state ──archive──► archived ──restore──► back where it was      (purge = gone for good)
```

Editing questions while pilot responses exist bumps `schema_version`, so every response stays tied to the wording it answered. Every save is a revision you can restore.
