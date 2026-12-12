# Author Guide: Running, Piloting, and Publishing Surveys

## 1. Workflow for Creating the Next Survey
1. Draft your study goal first:
   - Intended respondents and who is eligible (including edge cases).
   - 2–3 concrete questions the finished report should answer.
   - Recruitment channels (`?source=<channel>`) and a neutral invitation blurb.
2. Review your draft questionnaire with [`docs/SURVEY_REVIEW_SKILL.md`](./SURVEY_REVIEW_SKILL.md) before writing JSON.
3. Author a versioned JSON file in `surveys/<slug>.json` (or POST via `POST /surveys/api/surveys`):
   - Set `schema_version: "1.0.0"` and `dataset_mode: "pilot"`.
   - Use stable snake_case IDs for questions and options (never rename an ID after collecting responses; bump `schema_version` if questions change).
   - Define branching (`show_if`) referencing **only earlier questions** and valid option IDs.
   - Add complete translations in `translations` (`en`, `zh-Hans`, `hi`, `es`, etc.) — incomplete published locales are automatically rejected on save.
4. Run the single verification command:
   ```bash
   ./scripts/verify.sh
   ```

## 2. Pilot Checklist (Keep Pilot Separate from Real Dataset!)
Before public launch:
- [ ] Confirm `dataset_mode` is `"pilot"` in `/surveys/admin-surveys`.
- [ ] Recruit 4–8 pilot testers (including at least one fluent speaker per non-English locale if launching multilingual) and ask them to:
  - Time their completion from Start to Submit (update `front_page.time_estimate` based on actual pilot times).
  - Explain 3–4 questions and scale endpoints back in their own words (especially `ai_sentiment_overall`, `ai_task_effect_30d`, `adhd_pattern_self_report`, and `adhd_meds_ai_interest`).
  - Test on a narrow phone screen (~360px), with enlarged browser text (150–200%), and by keyboard only (`Tab`, `Space`, `Enter`).
- [ ] Check `/surveys/admin-surveys` → **Review & Publish** (Pilot dataset) and export CSV to inspect denominators and branching behavior.
- [ ] Revise any confusing wording (bump `schema_version` e.g. `2.0.1` or `2.1.0` if structure changes).
- [ ] When ready for real launch: switch `dataset_mode` from **`pilot` → `live`** in `/surveys/admin-surveys`! Pilot rows remain archived under `dataset_mode="pilot"` and never mix into the `"live"` dataset.

## 3. Manual Publication Workflow
1. While collecting, `/surveys/s/<slug>/results` shows ONLY the status message and optional expected update date (zero live counts/charts).
2. Once `min_responses_for_review` is reached, `/surveys/admin-surveys` flags **Ready for review** (the public page remains untouched).
3. Review the aggregates, shared-IP `duplicate_signal` sensitivity check, and private free-text write-ins in `/surveys/admin-surveys`.
4. Optionally group private `other_conditions_text` write-ins with AI assistance — always review the original phrase alongside any proposed label and keep ambiguous items uncoded.
5. Complete the [privacy review](./ANALYZING_RESULTS.md#privacy-review-before-sharing-results) before sharing any results. Ask several models independently to look for recoverable counts. Check their findings by hand, omit risky details and review the revised release. Keep the ADHD pilot unpublished until the public output addresses that risk.
6. Only after the owner approves the exact output, click **Publish Dated Snapshot** with a human-checked summary, explicit `collection_continues` flag, and small-group suppression threshold (`>= 5`).

## 4. Proxy & Cloudflare-Optional Deployment
- Verify whether your domain is proxied by Cloudflare (`dig +short <host>` and `ps aux | grep cloudflared`).
- Configure `PROXY_MODE` in `.env`:
  - `PROXY_MODE=cloudflare` — behind Cloudflare (optionally plus Apache/Nginx), e.g. Cloudflare edge → `cloudflared` tunnel → reverse proxy → `127.0.0.1:3777`.
  - `PROXY_MODE=reverse_proxy` — behind Apache/Nginx/Caddy **without Cloudflare** (trusts `X-Forwarded-For` / `X-Real-IP` only from `TRUSTED_PROXY_IPS`).
  - `PROXY_MODE=direct` — exposed directly without any proxy (ignores all forwarded headers).
- Keep privacy copy aligned with your actual server logs! Your reverse proxy probably logs IP, time, path and user agent; write the real retention period into the survey's `privacy_facts`. The app's own uvicorn access log is disabled (`--no-access-log`).

## 5. Backup & Restore
```bash
# Live consistent SQLite backup (WAL-safe)
sqlite3 ./data/surveys.db ".backup './data/surveys-backup-$(date +%F).db'"

# Restore into a fresh location (stop container first)
docker compose down
cp ./data/surveys-backup-YYYY-MM-DD.db ./data/surveys.db
docker compose up -d
```
