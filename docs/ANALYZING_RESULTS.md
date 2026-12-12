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
3. **Answer the research question.** Compare the groups it's about, e.g. sentiment by ADHD status, with crosstabs (dashboard → Review, or `GET /api/admin/surveys/<slug>/crosstab?row_q=…&col_q=…`). Record the denominator for each percentage in your private analysis. Check whether sharing it would reveal a small count.
4. **Read the free text.** An AI agent can propose themes for open-ended answers. A human should check every theme against the original quotes and leave ambiguous answers uncoded. Free text stays private. Share only broad themes that pass the privacy review.
5. **Be honest about the sample.** It's opt-in and recruited from specific communities (`recruitment_source` shows which). Say that it describes these respondents, not everyone.
6. **Visualize.** Simple horizontal bar charts with counts and percentages work for most questions. Diverging bars suit agree/disagree scales, and small multiples suit group comparisons. An agent can produce these from the CSV with pandas/matplotlib, a notebook, or a small HTML page.
7. **Review before sharing.** Complete the [privacy review](#privacy-review-before-sharing-results) below. If the owner approves the exact snapshot, use Dashboard → Review & Publish → *Publish dated snapshot*.

### A prompt for private analysis in an approved environment

> Read `AGENTS.md` and `docs/ANALYZING_RESULTS.md`. Using the exported `<slug>-live.csv` and the survey definition JSON, describe each question with correct denominators, then compare groups for our research question: "<question>". Flag small groups (n < 20) and anything that looks like duplicate or junk responses. Propose 3–5 charts. Draft a plain-language summary that states the sample's limitations. Don't quote free text verbatim.

## Privacy review before sharing results

Review every release, including early results emails, screenshots, reports and later updates. A private code repository does not limit who can read a published survey snapshot.

### Why hiding one number can fail

Suppose six people each picked exactly one of two answers to a health question. This is a fictional example.

| Answer | What the reader sees |
|---|---:|
| Yes | 5 |
| No | Hidden |
| Total who answered | 6 |

Anyone can work out **6 − 5 = 1**. That reveals a count. Someone who already knows how five people answered might also infer the sixth person's answer. Even if you remove the total here, another chart or a percentage may give it away. If a later report adds just one person, comparing the two reports can reveal their answer too.

### Review checklist

1. **Prepare the exact proposed release privately.** Fix the response cutoff, dataset, filters, threshold and wording. Include the proposed public JSON, charts, labels, tables, download files, email copy and earlier releases a reader could combine. The admin review contains different data. `POST …/snapshots` publishes immediately. Never publish to get a preview. If you cannot check what the endpoint will expose, hold the snapshot.
2. **Keep participant data out of review prompts.** Use only models and environments the owner has approved for the material. Give reviewers the minimum proposed public output needed, with no raw responses, write-ins, signup addresses, identifiers or secrets. Even unpublished aggregates can be sensitive. For outside tools, use synthetic examples that preserve the arithmetic. Check the real release privately. Keep review notes out of Git and public chats.
3. **Ask several models to review independently.** Give each a fresh context and the prompt below before sharing other reviewers’ findings. Have one focus on arithmetic, another on connections across tables and releases, and another on clues in wording, charts and files. If reviewers are unavailable, tell the owner which checks remain open. Model agreement cannot establish safety.
4. **Have a human check every finding and repeat the arithmetic.** Look at totals, percentages, averages, row and column margins, eligible/answered/skipped counts and follow-up questions that imply an earlier answer. Check rare combinations of health, work, language, recruitment source and timing. Look for groups where everyone has the same sensitive answer. Inspect the underlying JSON even when the page hides a chart.
5. **Remove risky details from the release.** Withhold another count or total so subtraction no longer works (complementary suppression), combine meaningful categories, omit a breakdown entirely, or wait for more responses. Remove identifying descriptions. Keep the original responses intact. If the built-in snapshot would still expose the detail, leave it unpublished. Consider a separately reviewed summary instead.
6. **Repeat the review after edits or new responses.** Check all formats together again. Privately record the version reviewed, remaining concerns, changes and the owner's decision. Hold anything unresolved. Only share the exact version the owner approves. If the survey is still collecting responses, confirm the underlying data has not changed before publishing.

### Prompt for each independent reviewer

> Review this proposed release as a reader who can also see earlier reports. Can you recover a hidden count, narrow it to a small range, or infer a sensitive answer from a combination of details? Check the math, linked tables, changes over time and the underlying data supplied with the charts. For each concern, name the relevant fields, show the reasoning, and suggest what to withhold. Use fictional labels and do not identify or contact participants. List anything you could not verify. Do not publish anything.

For the original pilot finding, see [Pilot review](./PILOT_REVIEW.md).

## Pre-survey reviews

Review-page feedback is separate from responses: dashboard → **Feedback**, or `GET /surveys/api/admin/surveys/<slug>/feedback`. Use it to revise the survey (or a fork) before launch. It isn't survey data and doesn't belong in the results.
