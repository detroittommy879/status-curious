<div align="center">

# Status: Curious

**Open-source surveys & insights.** Self-hosted community surveys that are careful with people's data, and easy for AI agents to run.

One Docker container. One SQLite file. No accounts, no trackers, no live counts leaking before you're ready.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-one%20file-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-one%20container-2496ED?logo=docker&logoColor=white)
![No build step](https://img.shields.io/badge/frontend-no%20build%20step-555)
![Status: beta](https://img.shields.io/badge/status-beta-orange)

<img src="docs/screenshots/home.png" alt="The survey list, with the animated Status: Curious mark" width="820">

</div>

---

## Why this exists

Most survey tools are built for companies surveying customers. Status: Curious is for a person or a small group asking a **community** a real question: "do programmers with ADHD experience AI tools differently?" It's built around doing that honestly:

- **Get the questions right before anyone answers.** People can review each question ("confusing", "options don't fit me", "too personal", "pointless for the goal"), then a test run catches the rest.
- **Don't lose or leak anything.** Every edit is versioned, deletes go to a trash, results are private until you publish a reviewed snapshot, and the app hides small counts. Totals can still give them away.
- **Let an AI agent do the busywork.** Drafting, checking logic, piloting, monitoring and exporting all work over a documented API, with a ready-made [agent skill](./skills/status-curious/SKILL.md).

## Features

**For participants**
- Works on phones, in dark and light themes, in English, 简体中文, हिन्दी and Español
- Plain-language privacy facts up front, and no account or email needed
- A clear **🧪 Test run** notice while a survey is being piloted: those answers won't count
- Optional "save progress on this device", off by default
- Optional "email me the results early" on the thank-you screen. Emails go on a separate list that can't be tied to anyone's answers

**For you, the organizer**
- Form editor *and* raw JSON, with branching ("show this only if…")
- **Pre-survey review page:** anonymous feedback on every question, judged against the one question your survey is trying to answer
- **Logic check:** proves every question can be reached by trying every combination of earlier answers, and explains in plain English who sees what
- **Pilot → live:** test-run answers are kept separate and never mix into real results
- **History, archive and trash:** every save is a version you can restore. Archiving and trashing hide things without deleting them. Permanent deletion is a separate, deliberate step
- **Careful results:** nothing is public until you publish a dated snapshot. Snapshots omit raw free text. Follow the [privacy review](./docs/ANALYZING_RESULTS.md#privacy-review-before-sharing-results) before sharing results. CSV/JSON export for your own analysis
- One tagged link per place you post (`?source=reddit`), to see where responses came from
- "Know someone who fits?" share buttons on the survey list and the thank-you screen. Sharers can say where they're posting, and **Sharing & sources** shows which places brought responses
- Link previews (title, description, image) on Facebook, Discord, Slack, X and chat apps

**For AI agents**
- [`AGENTS.md`](./AGENTS.md) for coding agents working on this repo
- [`skills/status-curious/SKILL.md`](./skills/status-curious/SKILL.md): a skill for creating and running surveys over the API (also linked at `.claude/skills/` for Claude Code)
- OpenAPI at `/surveys/docs`, a plain-text guide at `/surveys/llms.txt`
- Agent submissions are labeled `source: "agent"`, so they can't pass as real people

**Solid underneath**
- Retries can't double-count (idempotency keys), and branching is validated on the server too
- SQLite in WAL mode. A burst test saved 1,000 submissions, 250 arriving at once, with zero errors
- Browser and server branching are tested against each other, and a headless browser test clicks through the real page

## Screenshots

| | |
|---|---|
| <img src="docs/screenshots/survey-intro.png" alt="A survey's start page"><br>**Start page:** a clear 🧪 test-run notice during the pilot | <img src="docs/screenshots/admin-surveys.png" alt="Owner dashboard"><br>**Owner dashboard:** pilot and live counts, one-click actions |
| <img src="docs/screenshots/admin-editor.png" alt="Survey editor"><br>**Editor:** questions stay editable during the pilot; every save is versioned | <img src="docs/screenshots/admin-logic.png" alt="Logic check"><br>**Logic check:** proven, not sampled |
| <img src="docs/screenshots/review-page.png" alt="Pre-survey review page"><br>**Review page:** people critique the questions before launch | <img src="docs/screenshots/admin-feedback.png" alt="Feedback summary"><br>**Feedback summary:** what reviewers said, question by question |
| <img src="docs/screenshots/admin-history.png" alt="History and trash"><br>**History & Trash:** restore any version, any trashed response | <img src="docs/screenshots/results.png" alt="Published results"><br>**Published snapshot:** small groups suppressed automatically |

<p align="center">
  <img src="docs/screenshots/mobile-intro-light.png" alt="Mobile start page, light theme" width="260">
  &nbsp;&nbsp;
  <img src="docs/screenshots/mobile-question-dark.png" alt="Mobile question, dark theme" width="260">
</p>

<sub>Screenshots use synthetic demo data.</sub>

## Quick start

```bash
git clone <this repo> && cd <repo>
./scripts/init-env.sh            # writes .env with random secrets (chmod 600)
docker compose up -d --build     # or: podman compose up -d --build
curl http://127.0.0.1:3777/healthz
```

Open `http://127.0.0.1:3777/surveys/`. The owner dashboard is at `/surveys/admin-surveys`: username `admin-surveys`, key = `ADMIN_API_KEY` from `.env`.

The full walkthrough, from first survey to launch, is in [docs/GETTING_STARTED.md](./docs/GETTING_STARTED.md).

## A survey's life

```
draft ─► review page (optional) ─► open · pilot ─► open · live ─► closed ─► publish snapshot
          people critique            🧪 test run      real data                 reviewed, dated,
          the questions              questions        questions lock            small groups hidden
                                     still editable   (fork to change)
```

At any point: **History** restores an earlier version, **Archive** hides a survey without deleting it, and the **Trash** holds removed responses and reviews until you restore or permanently erase them.

**Why review the numbers?** If six people answered yes or no and five answered yes, hiding the “no” count still tells everyone that one person said no. The [privacy review](./docs/ANALYZING_RESULTS.md#privacy-review-before-sharing-results) explains how to check reports together and when to leave out a breakdown.

## Hosting

Status: Curious needs one long-running process and a disk that survives restarts. Where that works, including free options:

| Where | Cost |
|---|---|
| Your own always-on computer + Cloudflare Tunnel | Free |
| Free cloud VM (Oracle Cloud, Google Cloud `e2-micro`) | Free within limits |
| Any small VPS with Docker | A few $/month |
| Fly.io / Railway / Render **with a volume** | Low |
| Vercel, Netlify, Workers, free "web service" tiers | ❌ data is lost on restart, unless ported |

Step-by-step recipes, a no-Docker setup, and what to change for each host: **[docs/DEPLOYING.md](./docs/DEPLOYING.md)**.

## Using it with an AI agent

Tell your agent to read [`AGENTS.md`](./AGENTS.md), or install the skill:

```bash
# Claude Code picks it up automatically inside this repo. To use it elsewhere:
cp -r skills/status-curious ~/.claude/skills/
```

Then ask in plain words: *"Make a short survey about how remote work is going for my team, check the logic, and open the review page."* The skill covers the whole loop: pinning down the research question, drafting, logic check, review, pilot, going live, monitoring, exporting and publishing. It prefers reversible actions and asks before anything permanent.

## Documentation

| Doc | What's in it |
|---|---|
| [GETTING_STARTED.md](./docs/GETTING_STARTED.md) | Run it, make a survey, get feedback, pilot, launch, undo |
| [SHARING.md](./docs/SHARING.md) | Link previews, tagged links per place, which places bring responses, early results by email |
| [DEPLOYING.md](./docs/DEPLOYING.md) | Hosting options (free and paid), no-Docker setup, checks, backups |
| [HOW_IT_WORKS.md](./docs/HOW_IT_WORKS.md) | Architecture, files, database, concurrency, privacy model |
| [ANALYZING_RESULTS.md](./docs/ANALYZING_RESULTS.md) | Response counts, closing, exporting, analyzing with humans and AI |
| [AUTHOR_GUIDE.md](./docs/AUTHOR_GUIDE.md) | Pilot checklist, publication workflow, proxy modes, backup and restore |
| [SURVEY_REVIEW_SKILL.md](./docs/SURVEY_REVIEW_SKILL.md) | A checklist for reviewing a questionnaire before piloting |
| [AGENTS.md](./AGENTS.md) · [SKILL.md](./skills/status-curious/SKILL.md) · [AGENT_API.md](./AGENT_API.md) | For AI agents: repo guide, survey skill, HTTP API |

## Is this for you?

**Good fit:** community research, hobby or academic pilots, and anyone who wants their data on their own machine. Also anyone who'd like an AI agent to help run surveys properly.

**Probably not:** large organizations needing user accounts, SSO, panels, quotas or complex survey logic (loops, piping, randomization). Mature tools like LimeSurvey or Formbricks fit those better.

## Verify

```bash
./scripts/verify.sh   # schema checks, logic check, pytest, load rehearsal, synthetic report. Disposable DBs only.
```

## Status

**Beta.** It runs real community surveys, but it isn't yet known to be production-reliable. Back up `data/` and check results yourself before publishing them.

## License

[MIT](./LICENSE) © 2026 [detroittommy879](https://github.com/detroittommy879/status-curious). You're free to use, modify and sell this, commercially too. Copies must keep the copyright notice and license text.
