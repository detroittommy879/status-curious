# Checking responses and analyzing results

## How many responses do I have?

- **Dashboard:** `/surveys/admin-surveys` → Surveys. Each card shows pilot and live counts, review count, and "Ready for review" once `min_responses_for_review` is reached.
- **API** (handy for agents and scripts):
  ```bash
  curl -s -H "X-API-Key: $ADMIN_API_KEY" http://127.0.0.1:3777/surveys/api/surveys \
    | python3 -c "import json,sys; [print(s['slug'], 'pilot', s['pilot_response_count'], 'live', s['live_response_count'], 'reviews', s['feedback_count']) for s in json.load(sys.stdin)]"
  ```
- **SQLite directly** (read-only queries are safe while it runs):
  ```bash
  sqlite3 data/surveys.db "SELECT s.slug, r.dataset_mode, r.recruitment_source, COUNT(*)
    FROM responses r JOIN surveys s ON s.id = r.survey_id WHERE r.is_hidden = 0
    GROUP BY 1, 2, 3 ORDER BY 1, 2, 4 DESC;"
  ```

The public results page never shows live counts. That's deliberate: early numbers shown to new participants can sway what they answer.

## Deciding it's done

There's no single right moment. Common signals:

- You hit the target you set (`min_responses_for_review`), or new responses have slowed to a trickle.
- The subgroups you care about each have enough people. Anything under about 5 gets suppressed in public output, and under about 20 is shaky for comparisons.

Then:

1. **Back up:** `sqlite3 data/surveys.db ".backup 'data/final-$(date +%F).db'"`.
2. **Close** the survey (dashboard → *Close survey*). The link still works but shows that it's closed.
3. **Export:** dashboard → Review & Publish → *Download CSV / JSON*, or
   `GET /surveys/api/admin/surveys/<slug>/export?format=csv&dataset_mode=live`.
   Also save the survey definition (`GET /surveys/api/admin/surveys/<slug>`) next to the export. It maps option IDs to labels and records exactly what was asked.

## Analyzing (with humans and AI agents)

This part is up to you. There are many reasonable ways to analyze and present survey data, and you should try what fits your question. A typical pass looks something like:

1. **Clean up.** Decide what to do with rows flagged `duplicate_signal`: check the results with and without them, and don't silently drop them. Separate `pilot` from `live`. Hide obvious junk in the dashboard rather than deleting it.
2. **Describe.** Counts and percentages per question, using the right denominator: people who were *shown* the question, not everyone. The dashboard's review view already reports eligible, answered, skipped and not shown for each question.
3. **Answer the research question.** Compare the groups it's about, e.g. sentiment by ADHD status, with crosstabs (dashboard → Review, or `GET /api/admin/surveys/<slug>/crosstab?row_q=…&col_q=…`). Report group sizes alongside every percentage.
4. **Read the free text.** An AI agent can propose themes for open-ended answers. A human should check every theme against the original quotes and leave ambiguous answers uncoded. Free text stays private. Quote it publicly only with care and never verbatim when it could identify someone.
5. **Be honest about the sample.** It's opt-in and recruited from specific communities (`recruitment_source` shows which). Say that it describes these respondents, not everyone.
6. **Visualize.** Simple horizontal bar charts with counts and percentages work for most questions. Diverging bars suit agree/disagree scales, and small multiples suit group comparisons. An agent can produce these from the CSV with pandas/matplotlib, a notebook, or a small HTML page.
7. **Publish (optional).** Dashboard → Review & Publish → *Publish dated snapshot*, with a short human-written summary. Snapshots suppress groups under the threshold and leave out all free text.

> ⚠️ **Known gap:** suppression works per cell, so a hidden count can sometimes be recovered by subtraction from totals shown elsewhere (see [PILOT_REVIEW.md](./PILOT_REVIEW.md)). Until that's fixed, check health and other sensitive subgroup tables by hand before publishing them, or don't publish them.

### A prompt you can give an AI agent

> Read `AGENTS.md` and `docs/ANALYZING_RESULTS.md`. Using the exported `<slug>-live.csv` and the survey definition JSON, describe each question with correct denominators, then compare groups for our research question: "<question>". Flag small groups (n < 20) and anything that looks like duplicate or junk responses. Propose 3–5 charts. Draft a plain-language summary that states the sample's limitations. Don't quote free text verbatim.

## Pre-survey reviews

Review-page feedback is separate from responses: dashboard → **Feedback**, or `GET /surveys/api/admin/surveys/<slug>/feedback`. Use it to revise the survey (or a fork) before launch. It isn't survey data and doesn't belong in the results.
