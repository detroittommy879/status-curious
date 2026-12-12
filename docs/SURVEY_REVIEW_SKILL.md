---
name: survey-questionnaire-review
description: "Structured pre-pilot review for Status: Curious questionnaires. Maps every question to an intended finding, identifies respondents who cannot answer accurately, flags wording/branching/translation risks, and proposes the smallest useful edit."
---

# Survey Questionnaire Review Skill

When asked to review a draft survey (Markdown or JSON schema) before a pilot:

## 1. Inventory the Current Draft
Produce a compact table showing every question in exact order:
- `#`, `id`, prompt, who sees it (`show_if` condition), required vs. optional, and whether it is private free-text.

## 2. Map Every Question to an Intended Finding
For each question, state the concrete report claim or table it feeds.
- Flag any question that has **no clear use** in the planned report and recommend cutting it.
- Confirm the survey states 2–3 primary questions upfront (kept in author notes, not leading participants on the front page).

## 3. Eligibility & Persona Stress Test
Check whether **every eligible group** can finish honestly without picking a misleading answer:
- Daily users, occasional users, former users, never-users
- People who dislike a tool overall yet find it useful (or vice versa)
- People who don't fit the core subgroup (e.g. non-ADHD, non-coding tech, non-paid coders)
- People who want to skip sensitive/health questions completely

## 4. Question Quality Audit
Check every item for:
- **Leading or identity-loaded language** (e.g. *"anti-AI"* / *"pro-AI"*, *"how great is..."*)
- **Double-barreled items** (two questions bundled into one)
- **Overlapping or vague ranges / missing time windows** (prefer concrete windows like *"past 30 days"*)
- **Conflated non-substantive states** — distinguish *neutral midpoint*, *unsure / varied*, *not applicable*, *explicit none* (exclusive on multi-select), *prefer not to say*, and *skipped*
- **Unfounded self-diagnosis** — do not ask respondents to diagnose themselves from a tooltip; distinguish clinician-told assessments from lived experience
- **Branching safety** — verify `show_if` references ONLY earlier questions and valid option IDs, and confirm backtracking strips hidden answers

## 5. Multilingual & Translation Risk Check
For every target locale:
- Verify scale direction and midpoint neutrality match the source language.
- Flag idioms, clinical jargon, or role labels that shift meaning across cultures.
- Verify zero missing strings before marking a locale `status: "published"`.

## 6. Privacy & Publication Safety Check
- Verify front-page privacy copy matches real app + reverse-proxy + hosting logs (never over-promise *"completely anonymous"* if HTTP access logs retain IPs).
- Verify free-text / health write-ins are marked `private: true` and excluded from public snapshots.
- Verify small-group suppression (`small_group_threshold >= 5`) and manual snapshot publication are enabled. Test with synthetic responses where one group is very small. Plan a separate [privacy review](./ANALYZING_RESULTS.md#privacy-review-before-sharing-results) of the actual output before sharing it.

## 7. Output Format
1. Question inventory table.
2. Before/after edit table proposing the **smallest useful edit** per issue and explaining what each edit lets us learn.
3. List of edge-case synthetic personas to include in pre-pilot verification.
