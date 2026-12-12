---
name: status-curious
description: "Create, review, launch, monitor and analyze community surveys on a self-hosted Status: Curious server through its HTTP API. Use when a human wants to make a survey, change its questions, pilot it, go live, check responses, undo a mistake (history, archive, trash), or publish results with Status: Curious."
---

# Running surveys with Status: Curious

Status: Curious is a self-hosted survey server (FastAPI + one SQLite file). You drive it over HTTP with the owner's API key. A human owns every survey: you draft, check and explain, and **they decide** what goes live and what gets published.

## Before you start

You need the server URL and the admin key.

```bash
export PP=https://surveys.example.com/surveys     # or http://127.0.0.1:3777/surveys locally
export KEY=...                                      # ADMIN_API_KEY from the server's .env
curl -s -H "X-API-Key: $KEY" "$PP/api/admin/verify"   # {"ok": true, ...}
```

Don't print the key into chat or logs. If there's no server yet, follow `docs/GETTING_STARTED.md` (Docker) or `docs/DEPLOYING.md` (other hosts).

The full API reference is at `$PP/llms.txt`, with OpenAPI at `$PP/openapi.json`. `surveys/adhd-ai-sentiment.json` is a complete example survey with branching and translations.

## The workflow

### 1. Pin down the goal first

Ask the human two things and write them into `feedback.origin_story` and `feedback.research_question`:
- What curiosity started this?
- What's the **one question** the survey should answer?

Every question you draft should help answer it. If one doesn't, say so.

### 2. Draft as a `draft`

```bash
curl -s -X POST "$PP/api/surveys" -H "X-API-Key: $KEY" -H "Content-Type: application/json" -d @survey.json
```

Minimal `survey.json`:

```json
{
  "slug": "remote-work-2027",
  "title": "How remote work is going",
  "description": "Five minutes, anonymous.",
  "status": "draft",
  "dataset_mode": "pilot",
  "schema_version": "1.0.0",
  "front_page": {
    "intro": "Why this survey exists, in plain words.",
    "intended_audience": "People who work remotely at least one day a week.",
    "time_estimate": "About 3 minutes",
    "what_is_collected": "Your answers. No name, email or IP address.",
    "who_can_see": "Only the organizer sees individual answers. Public results are summaries with small groups hidden.",
    "privacy_facts": ["No account needed", "Free-text answers are never published"]
  },
  "feedback": { "enabled": true, "origin_story": "...", "research_question": "..." },
  "questions": [
    { "id": "days_remote", "type": "single_choice", "required": true,
      "title": "In a typical week, how many days do you work remotely?",
      "options": [
        {"value": "d1_2", "label": "1–2 days"}, {"value": "d3_4", "label": "3–4 days"},
        {"value": "d5", "label": "Every working day"}
      ] },
    { "id": "satisfaction", "type": "scale", "scale_min": 1, "scale_max": 7,
      "scale_min_label": "Very unhappy", "scale_max_label": "Very happy",
      "title": "How happy are you with your current setup?" },
    { "id": "why_unhappy", "type": "long_text", "private": true,
      "title": "What would make it better?",
      "show_if": { "question_id": "satisfaction", "operator": "in", "values": ["1", "2", "3"] } }
  ]
}
```

Question types: `single_choice`, `multi_choice` (`min_select`/`max_select`, `allow_other`), `scale` (`scale_min`..`scale_max`, optional `scale_na_value` + `scale_na_label`), `short_text`, `long_text`. Options can be `"exclusive": true` (e.g. "None of these").

Branching (`show_if`) may only refer to **earlier** questions. A leaf is `{question_id, operator, values}` with operators `equals`, `not_equals`, `in`, `not_in`, `answered`, `not_answered`. Combine leaves with `{"all": [...]}` or `{"any": [...]}`.

Rules that save trouble later:
- IDs (`id`, option `value`) are permanent once there's data. Use short, meaningful snake_case.
- Mark sensitive or free-text questions `"private": true`. Structured answers can still appear in aggregates. Check the proposed public JSON before sharing results.
- Offer a way out on sensitive questions ("Prefer not to say").

### 3. Check the logic, every time questions change

```bash
curl -s -H "X-API-Key: $KEY" "$PP/api/admin/surveys/<slug>/logic-check"
```

Fix every `error` (a question nobody can reach). Explain every `warning` to the human in plain words. The usual one: an optional question that, left blank, silently hides a later question. Fix it by making that question required, or by using `not_in [...]` instead of `in [...]`.

Then review the wording with the checklist in `docs/SURVEY_REVIEW_SKILL.md` and talk the findings through with the human.

### 4. Get feedback (optional, recommended)

With `feedback.enabled: true`, people can review the questions at `$PP/s/<slug>/feedback`, even while it's a draft. Summarize what comes in:

```bash
curl -s -H "X-API-Key: $KEY" "$PP/api/admin/surveys/<slug>/feedback"
```

### 5. Pilot

```bash
curl -s -X PUT "$PP/api/surveys/<slug>" -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"status": "open", "dataset_mode": "pilot"}'
```

Pilot participants see a "🧪 Test run" notice saying their answers won't count in the final results. Read their answers together with the human:

```bash
curl -s -H "X-API-Key: $KEY" "$PP/api/admin/surveys/<slug>/responses?dataset_mode=pilot"
```

**Questions can still change during the pilot.** If pilot responses exist, the save bumps `schema_version` (the response includes `version_bumped`). If translated questions changed, it includes `translation_warning`. Tell the human which languages now show old wording, and update those translations or set them to `"status": "draft"`.

### 6. Go live, only when the human says so

```bash
curl -s -X PUT "$PP/api/surveys/<slug>" -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"dataset_mode": "live"}'
```

Explain before you do it: pilot answers stay separate and aren't counted, and **questions lock at the first live response** (after that, a change needs a fork: `POST $PP/api/admin/surveys/<slug>/fork` with `{"new_slug": "..."}`). Suggest one link per place they'll post: `$PP/s/<slug>?source=<channel>`.

### 7. Monitor, close, publish

- Progress: `GET $PP/api/admin/surveys/<slug>` (`live_response_count`), or `GET …/review?dataset_mode=live` for aggregates.
- Close: `PUT … {"status": "closed"}`.
- Export for analysis: `GET …/export?format=csv&dataset_mode=live` (or `json`). Follow `docs/ANALYZING_RESULTS.md`.
- **Before any release, including results emails**, follow the [privacy review](../../docs/ANALYZING_RESULTS.md#privacy-review-before-sharing-results). Ask several models independently to infer hidden counts from the proposed public material, including JSON, percentages, totals and previous releases. Six answers and five visible in one of two categories reveal the hidden one. Use approved environments only. Keep raw responses, write-ins and email lists out of prompts.
- Have a human check the findings. Withhold risky breakdowns and repeat the review. Stop if any risk remains unresolved or the exact output cannot be checked. Only publish the version the owner explicitly approves.
- `POST …/snapshots` with `{"dataset_mode": "live", "findings_summary": "..."}` publishes immediately. Never use it to preview results.

### Early results by email (optional)

With `share.results_signup: true`, the thank-you screen offers "Email me the results". When results are ready, fetch `GET …/results-signups`, give the human the list to email (BCC), then delete it with `DELETE …/results-signups` once they confirm it's sent: participants were told it would be deleted. Also make sure a privacy fact on the front page mentions the sign-up.

## Undo: history, archive, trash

Prefer reversible actions, and tell the human how to undo what you did.

| Need | Call | Undo |
|---|---|---|
| See or roll back an earlier version | `GET …/revisions`, `GET …/revisions/<n>` | `POST …/revisions/<n>/restore` (adds a new version; the current one stays in history) |
| Remove a survey | `DELETE $PP/api/surveys/<slug>` (archives it) | `POST …/<slug>/restore` |
| Remove a junk response | `DELETE …/responses/<id>` (trash) | `POST …/responses/<id>/restore` |
| Remove a junk review | `DELETE …/feedback/<id>` (trash) | `POST …/feedback/<id>/restore` |

`?purge=true` erases something already archived or trashed **for good**. Only use it when the human explicitly asks (for example, a participant asked for their data to be removed), and say exactly what will be lost first.

## Never

- Submit fake responses to a live survey. Submissions with the admin key are recorded as `source: "agent"`. Use them only on throwaway test surveys.
- Paste free-text answers into public places: commits, issues, published summaries, or chat meant for others. Quote them only to the owner.
- Change questions or IDs on a survey with live data. Fork instead.
- Experiment on the live database. Start a separate server with `DATABASE_PATH=/tmp/test.db`.
