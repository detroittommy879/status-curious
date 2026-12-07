# SYNTHETIC Sample Analysis Report (Illustrative Only — Not Real Data)

> **WARNING: 100% SYNTHETIC DATA.** Generated programmatically from `surveys/adhd-ai-sentiment.json` (schema `v2.1.0`) using 36 synthetic responses to prove questionnaire routing, denominators, suppression (`< 5`), and report structure before recruiting real participants.

## 1. Snapshot Metadata & Scope
- **Survey:** `adhd-ai-sentiment` (*How programmers experience AI tools*, schema `v2.1.0`)
- **Synthetic completed responses:** `N = 36`
- **Small-group suppression threshold:** counts `< 5` are suppressed in public tables.
- **Private text:** `other_conditions_text` and `closing_comments` are omitted from public output.
- **Recruitment sources (synthetic):** `adhd-programmers` (21 / 58.3%), `general-dev` (15 / 41.7%)
- **Languages (synthetic):** `en` (13 / 36.1%), `es` (9 / 25.0%), `zh-Hans` (8 / 22.2%), `hi` (6 / 16.7%)

## 2. Persona Routing & Denominator Verification
All 6 required edge-case personas validated cleanly and landed in their exact denominators:
- **Dislikes AI overall (2/7) but finds it useful (`somewhat_easier`):** counted in `ai_sentiment_overall`, `ai_days_30d`, `ai_coding_use_cases`, and `ai_task_effect_30d`.
- **Daily light user (`days_20_30`, autocomplete + debug):** counted in recent-user tasks and coding use cases.
- **Former user (`days_0` + `yes_former`):** shown `ai_ever_used`, `ai_coding_use_cases`, `ai_experienced_benefits`, and `ai_concerns`; skipped `ai_task_effect_30d` (30-day only).
- **Never-user (`days_0` + `no_never`, `no_opinion`):** excluded from `ai_coding_use_cases`, `ai_task_effect_30d`, and `ai_experienced_benefits`; `no_opinion` excluded from numeric 1–7 mean; counted in `ai_concerns`.
- **AI only outside coding (`none_coding` + `no_tech_tasks`):** `no_tech_tasks` reported separately from `no_difference`; excluded from `adhd_meds_ai_interest`.
- **Skips every health question:** completed cleanly; counted as skipped on `adhd_status`/`autism_status` and `not_shown` on diagnosis-gated follow-ups.

## 3. Question Denominators (Showing Eligible vs. Answered vs. Skipped vs. Not Shown)

| Question ID | Eligible | Answered | Skipped | Not Shown | Key Summary |
|---|---:|---:|---:|---:|---|
| `ai_sentiment_overall` | 36 | 36 | 0 | 0 | Mean 4.49/7 (median 5, n_rated=35) |
| `ai_days_30d` | 36 | 36 | 0 | 0 | days_10_19=15 (41.7%); days_20_30=15 (41.7%) |
| `ai_ever_used` | 2 | 2 | 0 | 34 | All small cells suppressed |
| `ai_coding_use_cases` | 35 | 35 | 0 | 1 | explain_debug=32 (91.4%); generate_code=25 (71.4%); agent_multistep=11 (31.4%) |
| `ai_task_effect_30d` | 34 | 34 | 0 | 2 | somewhat_easier=17 (50.0%); much_easier=7 (20.6%); no_difference=5 (14.7%) |
| `ai_experienced_benefits` | 35 | 35 | 0 | 1 | finish_repetitive=24 (68.6%); understand_code=21 (60.0%); start_task=12 (34.3%) |
| `ai_concerns` | 36 | 36 | 0 | 0 | review_drain=21 (58.3%); skill_loss=18 (50.0%); ethics_copyright=10 (27.8%) |
| `coding_role` | 36 | 36 | 0 | 0 | swe=30 (83.3%) |
| `paid_coding` | 36 | 36 | 0 | 0 | yes=35 (97.2%) |
| `enjoy_implementation` | 36 | 36 | 0 | 0 | somewhat=15 (41.7%); quite_a_bit=8 (22.2%); a_great_deal=8 (22.2%) |
| `workplace_ai_pressure` | 35 | 35 | 0 | 1 | some=13 (37.1%); a_little=11 (31.4%); quite_a_bit=9 (25.7%) |
| `adhd_status` | 36 | 35 | 1 | 0 | diagnosed=20 (57.1%); no_adhd=14 (40.0%) |
| `adhd_pattern_self_report` | 21 | 20 | 1 | 15 | inattentive=11 (55.0%); combined=9 (45.0%) |
| `adhd_meds_30d` | 21 | 21 | 0 | 15 | yes=12 (57.1%); no=9 (42.9%) |
| `adhd_meds_ai_interest` | 12 | 12 | 0 | 24 | All small cells suppressed |
| `autism_status` | 36 | 35 | 1 | 0 | not_autistic=25 (71.4%); diagnosed=6 (17.1%) |
| `other_conditions_text` | 36 | 0 | 36 | 0 | Private text omitted from public release |
| `closing_comments` | 36 | 0 | 36 | 0 | Private text omitted from public release |

## 4. Exploratory Subgroup Summary (Synthetic — Small Groups `< 5` Suppressed)

### Derived ADHD × Autism Groups (preserving diagnosis status)

| Group | Count | Share | Overall AI Mean (1–7) |
|---|---:|---:|---:|
| ADHD (diagnosed) + Autism (diagnosed) | 6 | 16.7% | 2.83 (n=6) |
| ADHD (diagnosed) + Autism (suspected/self-ID) | < 5 (suppressed) | — | — |
| ADHD (diagnosed), no autism reported | 11 | 30.6% | 5.64 (n=11) |
| Neither ADHD nor autism reported | 14 | 38.9% | 4.08 (n=13) |
| Partial disclosure / unsure on one item | < 5 (suppressed) | — | — |
| Health questions skipped, unsure, or preferred not to say | < 5 (suppressed) | — | — |

### Exploratory: Self-Described ADHD Pattern × Overall AI Favorability
*(Respondents reporting a diagnosis, suspecting ADHD or undergoing evaluation could describe their experience. Interpret this as self-report.)*

| Presentation | n | Mean (1–7) | Median |
|---|---:|---:|---:|
| Mostly inattention | 11 | 5.36 | 6 |
| Both inattention and hyperactivity or impulsivity | 9 | 3.89 | 3 |

### Exploratory: Enjoyment of Hands-On Implementation × Overall AI Favorability

| Enjoyment of Implementation | n | Mean (1–7) | Median |
|---|---:|---:|---:|
| A little | 5 | 5.4 | 5 |
| Somewhat | 15 | 5.29 | 6.0 |
| Quite a bit | 8 | 4.12 | 4.0 |
| A great deal | 8 | 2.88 | 3.0 |

## 5. Limitations Template (Carried Into Real Published Snapshots)
- Self-selected opt-in community sample; results describe only respondents who chose to participate and do not represent all programmers or all people with ADHD.
- ADHD pattern reflects participants’ own descriptions. Their separately reported diagnosis status provides context.
- Medication comparison reflects remembered differences in interest among respondents who used AI for coding in the past 30 days and took ADHD prescription medication in the past 30 days.
- Any subgroup patterns should be treated as exploratory and hypothesis-generating rather than causal.
