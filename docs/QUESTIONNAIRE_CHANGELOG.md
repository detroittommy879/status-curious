# Questionnaire Review & Changelog (`adhd-ai-sentiment`: v2.1.1)

## 1. Study Plan (Author Notes — Kept Off Participant Front Page)

### Intended Respondents & Eligibility
- **Eligible:** Anyone in or around programming/tech, **including**:
  - People with a formal ADHD diagnosis
  - People currently being evaluated or suspecting/self-identifying with ADHD
  - People without ADHD (neurotypical or autistic without ADHD)
  - Daily AI users, occasional users, former AI users who stopped, and people who have never used AI
  - People who prefer not to disclose any health information (all health items are optional)
- **Recruitment Plan:** Post the same neutral invitation to both `r/ADHD_Programmers` (`?source=adhd-programmers`) and general developer communities (`?source=general-dev`). Track only the broad recruitment link tag so subgroup patterns can be checked within and across channels without treating a subreddit link as a diagnosis.

### Neutral Recruitment Blurb (Ready for Pilot / Launch)
> **Title:** Quick community survey: How programmers experience AI tools
>
> I’m running a short community survey (~2–4 minutes, no sign-up) on how people who code experience generative AI tools—including people who like them, dislike them, have mixed feelings, stopped using them, or have never tried them. It also includes optional questions about ADHD and coding preferences. You’re welcome whether or not you have ADHD.
>
> Survey link: `https://<your-host>/surveys/s/adhd-ai-sentiment?source=adhd-programmers` *(use `?source=general-dev` for general dev communities)*
> Permanent results page (summary posted after review): `https://<your-host>/surveys/s/adhd-ai-sentiment/results`

### Primary & Exploratory Questions the Finished Report Aims to Answer
1. **Primary comparison:** Among programmers who code, how do overall generative AI favorability (`ai_sentiment_overall`) and perceived 30-day technical task impact (`ai_task_effect_30d`) vary by ADHD status (`adhd_status`) and by enjoyment of hands-on implementation (`enjoy_implementation`)?
2. **Secondary workflow question:** Which concrete experienced benefits (`ai_experienced_benefits`), coding use cases (`ai_coding_use_cases`), concerns (`ai_concerns`), and workplace pressures (`workplace_ai_pressure`) co-occur with positive vs. negative AI sentiment?
3. **Exploratory subgroup checks (explicitly labeled exploratory; `< 5` suppressed):**
   - How does reported AI favorability vary by self-described ADHD pattern (`adhd_pattern_self_report`) among respondents who report a diagnosis, suspect ADHD or are undergoing evaluation?
   - Do derived ADHD × Autism groups (preserving diagnosis vs. suspected status) show distinct patterns?
   - Among respondents taking ADHD prescription medication in the past 30 days who used AI for coding, do they notice a difference in interest between active vs. inactive medication periods (`adhd_meds_ai_interest`)?

---

## 2. Current v2.1.1 Questions in Order (Routing & Required Status)

| # | Stable ID | Question (Summary) | Who Sees It | Required? |
|---|---|---|---|---|
| 1 | `ai_sentiment_overall` | Overall favorable/unfavorable view of generative AI (1–7 + separate *"I haven’t formed an opinion"*) | Everyone | Yes |
| 2 | `ai_days_30d` | Days used generative AI in past 30 days (`0`, `1–2`, `3–9`, `10–19`, `20–30`) | Everyone | Yes |
| 3 | `ai_ever_used` | Have you ever used a generative AI tool? (`Yes, before` / `No, never`) | Only if `ai_days_30d == "days_0"` | Yes (when shown) |
| 4 | `ai_coding_use_cases` | Coding uses (explain/debug, autocomplete, generate, multi-step agent, exclusive `none_coding`, other) | Anyone who has ever tried AI (30d > 0 OR `yes_former`) | No |
| 5 | `ai_task_effect_30d` | Effect on completing technical tasks in past 30 days (`much_harder`..`much_easier`, separate `varied_too_much` & `no_tech_tasks`) | Only recent 30-day users (`ai_days_30d != "days_0"`) | No |
| 6 | `ai_experienced_benefits` | Concrete benefits personally experienced (start task, resume thread, repetitive work, think through, understand code, non-coding, exclusive `none`, other) | Anyone who has ever tried AI | No |
| 7 | `ai_concerns` | Concerns about generative AI (ethics, environment, review drain, less enjoyable, skill loss, **sidetracked**, workplace pressure, privacy, exclusive `none`, other) | Everyone | No |
| 8 | `coding_role` | Role/activity where most technical work happens (incl. *"I don’t currently do technical work"*) | Everyone | No |
| 9 | `paid_coding` | Do you currently write code as part of paid work? (`Yes` / `No`) | Everyone | No |
| 10 | `enjoy_implementation` | How much do you enjoy writing implementation details yourself? (5-point) | Everyone except `no_tech_work` / `non_coding_tech` | No |
| 11 | `workplace_ai_pressure` | Pressure to use AI in current paid coding work (5-point + `Unsure`) | Only if `paid_coding == "yes"` | No |
| 12 | `adhd_status` | ADHD status (diagnosed, evaluating, suspected, unsure, don’t think so, prefer not to say) | Everyone | No |
| 13 | `adhd_pattern_self_report` | Self-described pattern, based on personal experience or assessment, with a plain-language explainer | If `adhd_status` is diagnosed, suspected or evaluating | No |
| 14 | `adhd_meds_30d` | Prescription ADHD medication taken in past 30 days (`Yes` / `No` / `Prefer not to say`) | If `adhd_status` in `diagnosed`, `suspected`, `evaluating` | No |
| 15 | `adhd_meds_ai_interest` | Interest in AI coding when medication felt active vs. inactive (9 options incl. `not_both`, `couldnt_tell`, `prefer_not`) | Compound `all`: `adhd_meds_30d == "yes"` AND recent 30-day AI user AND did not tick “None of these” for coding use (a blank checklist no longer blocks it), unless they explicitly reported no technical AI use in the last 30 days | No |
| 16 | `autism_status` | Autism status (diagnosed, evaluating, suspected/self-ID, unsure, don’t think so, prefer not to say) | Everyone | No |
| 17 | `other_conditions_text` | Optional private short write-in for other conditions / learning differences (max 200 chars, no leading examples) | Everyone | No (Private) |
| 18 | `country_connection` | Optional private write-in: the country they feel most connected to (max 80 chars), with a "Why ask this?" explainer | Everyone | No (Private) |
| 19 | `closing_comments` | Optional private closing thoughts on AI & coding work (max 2000 chars) | Everyone | No (Private) |

---

## Pilot revision from 2.1.0 to 2.1.1

Made during the pilot. The 3 pilot responses stay tied to v2.1.0.

- `autism_status` gains **`evaluating`** (“Currently being evaluated, without a diagnosis yet”), after a reviewer pointed out it was missing. It matches the ADHD item. In the derived subgroup table, `evaluating` is grouped with suspected/self-identified autism.
- `adhd_pattern_self_report`: the inattentive option now mentions low energy, tiredness and boredom, and the hyperactive option mentions having lots of energy. The explainer says the same. Option values are unchanged, but labels changed, so compare v2.1.0 and v2.1.1 pattern answers with care.
- New optional, private `country_connection` (short text, before `closing_comments`): the country someone feels most connected to, usually where they've lived most of the last few years. It's there to check the impression that people outside the US are less upset about AI. Group answers into broad regions before reporting, and suppress small groups. The response language (`response_locale`) is a second, weaker hint.
- The thank-you screen offers early results by email (`share.results_signup`). Privacy facts updated in all languages.
- Translations reviewed in all three languages: the new option, the revised pattern labels, plus wording fixes (zh-Hans sentiment scale now 正面/负面, the zh-Hans “somewhat” enjoyment level, Spanish title word order and “IP sin procesar”, Hindi “select all that apply”).

## Pilot revision from 2.0.0 to 2.1.0

The form numbers visible questions as people answer. Use the question IDs when comparing feedback from different routes.

- The new ADHD pattern item replaces `adhd_presentation`. A participant can choose inattention, hyperactivity or impulsivity, both, another description, unsure, or prefer not to say. The separate ADHD status item still records whether they report a diagnosis. Keep v2.0 clinician-label responses separate in analysis.
- Each directional medication answer repeats the reference condition. “About the same”, “varied”, “couldn’t tell”, and insufficient experience in both situations have distinct meanings. When describing direction, count only respondents who could make a comparison and show that denominator. The comparison stays hidden if someone explicitly reports no recent technical AI use. The coding-use checklist covers lifetime use, so some recent AI users legitimately reach this item without recent coding use. The item measures recalled interest and cannot establish a medication effect.
- In the pilot, ask participants what “both” refers to in the first item and which situation they had in mind in the second. Include someone who used AI for coding in just one situation and someone who has never used AI. Record actual completion times and review translations with fluent speakers.
- The seed automatically updates an empty survey. If responses already exist, preserve the original instrument and export its data before selecting a version-specific collection and analysis path. The current reporting code evaluates branches with the selected survey definition.

## 3. Before / After Summary Table (v1.0.0 → v2.0.0)

| Area | Before (v1.0.0) | After (v2.0.0) | What This Change Lets Us Learn |
|---|---|---|---|
| **Title & Intro** | *"ADHD & AI: Love It, Hate It..."* — mentioned ADHD presentation & autism hypotheses upfront and promised *"Completely anonymous"* + live results | *"How programmers experience AI tools"* — neutral intro welcoming all groups; explicit concrete privacy facts; hypotheses moved to author notes | Prevents confirmation bias and lets us recruit both ADHD and general developer communities with one shared link (`?source=...`) |
| **Overall Sentiment** | Endpoints labeled *"Strongly hate / anti-AI"* to *"Strongly love / pro-AI"*; forced numeric choice | Neutral *"Very unfavorable"* to *"Very favorable"* + outside-scale *"I haven’t formed an opinion"* | Separates opinion from tribe/identity and keeps uninformed respondents out of the 1–7 numeric mean |
| **Usage & History** | Vague frequency (*"Daily"*, *"A few times a week"*, *"Tried and stopped"*) mixing recency and motivation | Concrete 30-day day buckets (`0`, `1–2`, `3–9`, `10–19`, `20–30`) + conditional *"Have you ever used one?"* | Cleanly separates daily users, light users, former users, and never-users with non-overlapping ranges |
| **Coding Experience** | Single *"how helpful or frustrating"* 1–7 rating for everyone (including never-users!) | Split into `ai_coding_use_cases` (autocomplete vs. agent) + 30-day `ai_task_effect_30d` (recent users only, with separate *"Varied too much"* and *"No technical tasks"*) | Distinguishes autocomplete fans from agent users and separates *"varied"* / *"N/A"* from *"no difference"* |
| **Work & Identity** | Only a role dropdown containing *"Self-taught"* alongside employed engineers | Added `paid_coding`, `enjoy_implementation`, and `workplace_ai_pressure`; removed overlapping *"Self-taught"* option | Tests the hypothesis that enjoying hands-on implementation and workplace mandates drive sentiment across ADHD and non-ADHD devs |
| **ADHD Status & Presentation** | Required `adhd_status` and required `adhd_presentation` (shown to suspected/evaluating users too) | All health items optional with *"Prefer not to say"*; `adhd_presentation` asked **only** of formally diagnosed respondents ("what a clinician told you") with a neutral accessible explainer | Lets participants decline health disclosure cleanly and avoids inviting self-diagnosis from tooltips |
| **Medication** | Asked *"currently taking"* + drug class names | 30-day binary `adhd_meds_30d` (no drug names/doses) + conditional `adhd_meds_ai_interest` gated on recent AI coding | Measures actual 30-day use aligned with the 30-day AI coding comparison without collecting unnecessary medical specifics |
| **Co-occurring Conditions** | Broad fixed checklist (Anxiety, Depression, OCD, Dyslexia, Bipolar, Autism) | Focused `autism_status` (preserving diagnosed vs. suspected) + optional private `other_conditions_text` write-in | Derives exact ADHD × Autism subgroups cleanly while letting unexpected conditions surface without priming |
| **Benefits & Concerns** | *"What do you LIKE/DISLIKE MOST"* (all shown to everyone; non-exclusive *"none"*) | Concrete experienced benefits (only for people who tried AI) + concerns for everyone (adds *"getting sidetracked"*); exclusive *"None of these"*; skips tracked separately | Eliminates double-barreled *"most"* wording and separates explicit *"None"* from skipped checklists |
| **Results & Privacy** | Live counts, live cross-tabs, and public comments shown immediately | Permanent status-only results URL until manual dated snapshot publication; `< 5` small-group suppression; private comments | Prevents premature anchoring, protects small subgroups, and ensures a human checks claims before publication |
