# Status: Curious — AI Agent API Guide (v2)

Base URL: `{{BASE_URL}}`
OpenAPI Schema: `{{BASE_URL}}/openapi.json`
Interactive Docs: `{{BASE_URL}}/docs`
Owner Dashboard: `{{BASE_URL}}/admin-surveys` (username: `admin-surveys`)

## Authentication
Admin & Agent endpoints accept:
- `X-API-Key: <ADMIN_API_KEY>` (or `Authorization: Bearer <ADMIN_API_KEY>`)
- Optional `X-Admin-User: admin-surveys` (enforced by dashboard login)

## Public Endpoints (No Auth — Zero Live Counts Exposed)
- `GET {{BASE_URL}}/api/surveys` — list open/closed surveys, plus drafts whose review page is open (no live counts)
- `GET {{BASE_URL}}/api/surveys/{slug}?lang=en|zh-Hans|hi|es` — localized survey schema & front page
- `POST {{BASE_URL}}/api/surveys/{slug}/responses` — submit completed response (`idempotency_key` required for web)
- `GET {{BASE_URL}}/api/surveys/{slug}/results?lang=en|zh-Hans|hi|es` — status-only before manual publication; dated suppressed snapshot after publication
- `GET {{BASE_URL}}/api/surveys/{slug}/feedback-form` — pre-survey review form: every question (including branched ones), the owner's origin story and research question, and the whole-survey review questions. `404` unless the survey's `feedback.enabled` is true (works for drafts).
- `POST {{BASE_URL}}/api/surveys/{slug}/feedback` — anonymous review: `{"questions": {"<question_id>": {"tags": ["unclear", ...], "comment": "..."}}, "overall": {...answers to overall questions...}, "proposals": [{"text": "...", "why": "...", "answer_options": "..."}], "idempotency_key": "...", "form_token": "..."}`. Tags: `good` (alone), `unclear`, `improve`, `missing_option`, `too_personal`, `pointless`. Stored separately from responses.

## Owner / Agent Endpoints (`X-API-Key` Required)
- `POST {{BASE_URL}}/api/surveys` — create a versioned, multilingual survey (validates branching references & locale completeness)
- `PUT {{BASE_URL}}/api/surveys/{slug}` — update schema, status (`open`|`closed`|`draft`), `dataset_mode` (`pilot`|`live`), `feedback` (review-mode settings) or `share` (share button; `share.results_signup: true` also offers "email me the results" on the thank-you screen). Once a survey has any **live** response, changing `questions` returns `409`; fork instead. While only pilot responses exist, question edits are allowed: the response then includes `version_bumped` (`{"from","to"}`) and, if translated questions changed, `translation_warning` (`{"locales","question_ids"}`). Every save is recorded as a revision.
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/results-signups` — the early-results email list (`count`, `signups[{id,email,locale,created_on}]`). It is stored apart from responses and can't be joined to them. `DELETE …/results-signups/{id}` or `DELETE …/results-signups` (all) really deletes. Do it once results are sent, as participants are promised. Public sign-up: `POST /api/surveys/{slug}/results-signup` with `{email, locale, form_token}`.
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/sharing` — responses per `?source=` tag (`sources[{source,pilot,live}]`, trashed ones excluded) and places participants suggested (`suggestions[{id,text,created_on}]`, free text: owner only). `DELETE …/place-suggestions/{id}` removes one. See `docs/SHARING.md`.
- `DELETE {{BASE_URL}}/api/surveys/{slug}` — **archives** the survey (hidden everywhere, nothing deleted). `?purge=true` permanently deletes an already-archived survey with all its data
- `POST {{BASE_URL}}/api/admin/surveys/{slug}/restore` — un-archive. `GET {{BASE_URL}}/api/admin/archived-surveys` lists archived surveys
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/revisions` — version history (newest first); `GET …/revisions/{n}` returns the full definition; `POST …/revisions/{n}/restore` brings back that version's content as a new revision (status and pilot/live mode unchanged; locked questions stay locked)
- `POST {{BASE_URL}}/api/admin/surveys/{slug}/fork` — `{"new_slug": "...", "title": "optional"}` copies the definition (not responses or reviews) into a new `draft`; translations are copied as `draft` so questions can change before they are re-published
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/feedback` — review summary: per-question tag counts and comments (with the wording each reviewer saw), whole-survey answers, proposed questions, and individual submissions
- `PATCH|DELETE {{BASE_URL}}/api/admin/surveys/{slug}/feedback/{id}` — hide (`?is_hidden=true`) or move a review to the trash; `POST …/feedback/{id}/restore`; `DELETE …?purge=true` erases a trashed review
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/trash` — trashed responses and reviews
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/logic-check` — proves which questions can be shown by trying every combination of earlier answers. Per question: plain-English `shown_when`, `reachable`, `always_shown`, `hidden_if_skipped` (optional questions whose blank answer makes it unreachable), example answers accepted by the server, and `issues` (`error`/`warning`/`info`). Run it after every change to questions or `show_if`
- `POST {{BASE_URL}}/api/admin/logic-check` — the same check for unsaved questions: `{"questions": [...]}`
- `GET {{BASE_URL}}/api/admin/survey-template` — defaults for a new survey, including the starter whole-survey review questions
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/review?dataset_mode=pilot|live` — review aggregates, denominators, `ready_for_review`, duplicate signals, and private write-ins
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/crosstab?row_q=...&col_q=...&dataset_mode=pilot|live`
- `POST {{BASE_URL}}/api/admin/surveys/{slug}/snapshots` — **publishes immediately**. Complete the [privacy review](./docs/ANALYZING_RESULTS.md#privacy-review-before-sharing-results) and obtain owner approval first. Automatic suppression of small counts can leave enough information to reconstruct them.
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/export?format=csv|json&dataset_mode=pilot|live`
- `GET {{BASE_URL}}/api/admin/surveys/{slug}/responses?dataset_mode=pilot|live` — individual responses (owner only; includes hidden, excludes trashed)
- `PATCH {{BASE_URL}}/api/admin/surveys/{slug}/responses/{id}?is_hidden=true|false` — hide from results; `DELETE` moves it to the trash; `POST …/responses/{id}/restore`; `DELETE …?purge=true` erases a trashed response
