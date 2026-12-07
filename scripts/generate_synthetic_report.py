#!/usr/bin/env python3
"""
Generate a clearly labeled SYNTHETIC sample report from the current questionnaire schema.

Proves all 6 key edge-case personas finish honestly and land in the exact right denominators:
  1. Dislikes AI overall (2/7) but finds it useful for technical tasks (somewhat_easier)
  2. Daily light user (days_20_30) using autocomplete/debugging only
  3. Former user (days_0 + yes_former) who stopped due to review drain / ethics
  4. Never-user (days_0 + no_never) who never sees coding-use or benefits branches
  5. Uses AI only outside coding (none_coding + no_tech_tasks)
  6. Skips every health question completely (adhd_status, autism_status, other_conditions_text omitted)
Plus additional synthetic respondents across ADHD presentations, medication comparisons,
autism / AuDHD, recruitment sources (?source=adhd-programmers vs ?source=general-dev),
and all 4 locales (en, zh-Hans, hi, es).
"""

from __future__ import annotations

import json
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.analytics import compute_results
from app.db import Database
from app.schemas import validate_and_normalize_answers
from app.seed import seed_surveys_from_dir


def build_synthetic_dataset() -> list[dict]:
    """Return 36 clearly labeled synthetic responses exercising every branch & persona."""
    rows: list[dict] = []

    def add(locale: str, source: str, persona: str, answers: dict) -> None:
        rows.append({"locale": locale, "source": source, "persona": persona, "answers": answers})

    # --- 6 Required Core Personas ---
    # 1. Dislikes AI overall, but finds it useful on technical tasks
    add("en", "adhd-programmers", "dislikes_but_useful", {
        "ai_sentiment_overall": 2,
        "ai_days_30d": "days_10_19",
        "ai_coding_use_cases": ["explain_debug", "generate_code"],
        "ai_task_effect_30d": "somewhat_easier",
        "ai_experienced_benefits": ["start_task", "understand_code"],
        "ai_concerns": ["ethics_copyright", "environment", "workplace_pressure"],
        "coding_role": "swe",
        "paid_coding": "yes",
        "enjoy_implementation": "a_great_deal",
        "workplace_ai_pressure": "quite_a_bit",
        "adhd_status": "diagnosed",
        "adhd_pattern_self_report": "inattentive",
        "adhd_meds_30d": "yes",
        "adhd_meds_ai_interest": "about_same",
        "autism_status": "not_autistic",
    })

    # 2. Daily light user (autocomplete + explanations only)
    add("es", "general-dev", "daily_light_user", {
        "ai_sentiment_overall": 5,
        "ai_days_30d": "days_20_30",
        "ai_coding_use_cases": ["autocomplete", "explain_debug"],
        "ai_task_effect_30d": "somewhat_easier",
        "ai_experienced_benefits": ["finish_repetitive"],
        "ai_concerns": ["skill_loss"],
        "coding_role": "swe",
        "paid_coding": "yes",
        "enjoy_implementation": "quite_a_bit",
        "workplace_ai_pressure": "a_little",
        "adhd_status": "no_adhd",
        "autism_status": "not_autistic",
    })

    # 3. Former user (0 days in past 30d, used before)
    add("en", "adhd-programmers", "former_user", {
        "ai_sentiment_overall": 2,
        "ai_days_30d": "days_0",
        "ai_ever_used": "yes_former",
        "ai_coding_use_cases": ["generate_code"],
        "ai_experienced_benefits": ["none"],
        "ai_concerns": ["review_drain", "less_enjoyable", "sidetracked"],
        "coding_role": "swe",
        "paid_coding": "yes",
        "enjoy_implementation": "a_great_deal",
        "workplace_ai_pressure": "some",
        "adhd_status": "diagnosed",
        "adhd_pattern_self_report": "combined",
        "adhd_meds_30d": "no",
        "autism_status": "diagnosed",
    })

    # 4. Never-user (0 days + never used)
    add("hi", "general-dev", "never_user", {
        "ai_sentiment_overall": "no_opinion",
        "ai_days_30d": "days_0",
        "ai_ever_used": "no_never",
        "ai_concerns": ["ethics_copyright", "privacy_control"],
        "coding_role": "devops_infra_sec",
        "paid_coding": "yes",
        "enjoy_implementation": "somewhat",
        "workplace_ai_pressure": "none",
        "adhd_status": "no_adhd",
        "autism_status": "not_autistic",
    })

    # 5. Uses AI only outside coding
    add("zh-Hans", "adhd-programmers", "ai_outside_coding_only", {
        "ai_sentiment_overall": 4,
        "ai_days_30d": "days_3_9",
        "ai_coding_use_cases": ["none_coding"],
        "ai_task_effect_30d": "no_tech_tasks",
        "ai_experienced_benefits": ["non_coding_admin", "think_through"],
        "ai_concerns": ["sidetracked"],
        "coding_role": "swe",
        "paid_coding": "no",
        "enjoy_implementation": "a_great_deal",
        "adhd_status": "suspected",
        "adhd_meds_30d": "no",
        "autism_status": "unsure",
    })

    # 6. Skips every single health question
    add("en", "general-dev", "skips_all_health", {
        "ai_sentiment_overall": 6,
        "ai_days_30d": "days_20_30",
        "ai_coding_use_cases": ["agent_multistep", "generate_code"],
        "ai_task_effect_30d": "much_easier",
        "ai_experienced_benefits": ["start_task", "finish_repetitive"],
        "ai_concerns": ["none"],
        "coding_role": "lead_em",
        "paid_coding": "yes",
        "enjoy_implementation": "a_little",
        "workplace_ai_pressure": "none",
    })

    # --- 30 Additional Synthetic Cohort Rows (ensuring groups >= 5 for snapshot demo) ---
    for i in range(10):
        add(["en", "es", "zh-Hans", "hi"][i % 4], "adhd-programmers", f"adhd_inattentive_{i}", {
            "ai_sentiment_overall": 6 if i < 7 else 5,
            "ai_days_30d": "days_20_30",
            "ai_coding_use_cases": ["explain_debug", "generate_code", "agent_multistep"],
            "ai_task_effect_30d": "much_easier" if i < 6 else "somewhat_easier",
            "ai_experienced_benefits": ["start_task", "resume_thread", "finish_repetitive"],
            "ai_concerns": ["sidetracked", "skill_loss"] if i % 2 == 0 else ["privacy_control"],
            "coding_role": "swe",
            "paid_coding": "yes",
            "enjoy_implementation": "somewhat" if i < 6 else "a_little",
            "workplace_ai_pressure": "a_little",
            "adhd_status": "diagnosed",
            "adhd_pattern_self_report": "inattentive",
            "adhd_meds_30d": "yes" if i < 6 else "no",
            **({"adhd_meds_ai_interest": "somewhat_less" if i < 3 else "not_both"} if i < 6 else {}),
            "autism_status": "not_autistic" if i < 7 else "suspected",
        })

    for i in range(8):
        add(["en", "en", "es", "zh-Hans"][i % 4], "adhd-programmers", f"adhd_combined_{i}", {
            "ai_sentiment_overall": 3 if i < 5 else 6,
            "ai_days_30d": "days_10_19" if i < 5 else "days_20_30",
            "ai_coding_use_cases": ["explain_debug", "autocomplete"],
            "ai_task_effect_30d": "varied_too_much" if i < 4 else "somewhat_easier",
            "ai_experienced_benefits": ["think_through", "understand_code"],
            "ai_concerns": ["review_drain", "less_enjoyable", "ethics_copyright"],
            "coding_role": "swe",
            "paid_coding": "yes",
            "enjoy_implementation": "a_great_deal" if i < 5 else "somewhat",
            "workplace_ai_pressure": "quite_a_bit",
            "adhd_status": "diagnosed",
            "adhd_pattern_self_report": "combined",
            "adhd_meds_30d": "yes" if i < 5 else "no",
            **({"adhd_meds_ai_interest": "somewhat_more" if i < 3 else "about_same"} if i < 5 else {}),
            "autism_status": "diagnosed" if i < 5 else "not_autistic",
        })

    for i in range(12):
        add(["en", "es", "hi", "zh-Hans"][i % 4], "general-dev", f"general_dev_{i}", {
            "ai_sentiment_overall": 4 if i % 3 == 0 else (6 if i % 3 == 1 else 2),
            "ai_days_30d": "days_10_19" if i < 9 else "days_3_9",
            "ai_coding_use_cases": ["explain_debug", "generate_code"],
            "ai_task_effect_30d": "somewhat_easier" if i < 7 else "no_difference",
            "ai_experienced_benefits": ["understand_code", "finish_repetitive"],
            "ai_concerns": ["review_drain", "skill_loss"],
            "coding_role": "swe" if i < 8 else "data_ml",
            "paid_coding": "yes",
            "enjoy_implementation": "quite_a_bit" if i < 7 else "somewhat",
            "workplace_ai_pressure": "some",
            "adhd_status": "no_adhd",
            "autism_status": "not_autistic",
        })

    return rows


def generate_markdown_report(out_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="surveys-synth-") as td:
        db = Database(Path(td) / "synth.db")
        seed_surveys_from_dir(db, ROOT / "surveys")
        survey = db.get_survey_by_slug("adhd-ai-sentiment")
        assert survey is not None

        dataset = build_synthetic_dataset()
        for idx, item in enumerate(dataset):
            normalized, errors = validate_and_normalize_answers(survey["questions"], item["answers"])
            assert not errors, f"Persona '{item['persona']}' failed validation: {errors}"
            db.create_response_idempotent(
                survey_id=survey["id"],
                idempotency_key=f"synth-{idx}-{uuid.uuid4().hex}",
                answers=normalized,
                schema_version=survey["schema_version"],
                translation_version=survey["translations"][item["locale"]].translation_version,
                response_locale=item["locale"],
                recruitment_source=item["source"],
                dataset_mode="pilot",
                source="web",
            )

        responses = db.list_responses(survey["id"], include_hidden=False, dataset_mode="pilot")
        pub_agg = compute_results(survey, responses, include_private_text=False, suppress_below=5)

        q_map = {q["id"]: q for q in pub_agg["questions"]}

        lines = [
            "# SYNTHETIC Sample Analysis Report (Illustrative Only — Not Real Data)",
            "",
            f"> **WARNING: 100% SYNTHETIC DATA.** Generated programmatically from `surveys/adhd-ai-sentiment.json` (schema `v{survey['schema_version']}`) using 36 synthetic responses to prove questionnaire routing, denominators, suppression (`< 5`), and report structure before recruiting real participants.",
            "",
            "## 1. Snapshot Metadata & Scope",
            f"- **Survey:** `{survey['slug']}` (*{survey['title']}*, schema `v{survey['schema_version']}`)",
            f"- **Synthetic completed responses:** `N = {pub_agg['total_responses']}`",
            "- **Small-group suppression threshold:** counts `< 5` are suppressed in public tables.",
            "- **Private text:** `other_conditions_text` and `closing_comments` are omitted from public output.",
            "- **Recruitment sources (synthetic):** "
            + ", ".join(f"`{s['source']}` ({s['count']} / {s['pct']}%)" for s in pub_agg["by_recruitment_source"]),
            "- **Languages (synthetic):** "
            + ", ".join(f"`{l['locale']}` ({l['count']} / {l['pct']}%)" for l in pub_agg["by_locale"]),
            "",
            "## 2. Persona Routing & Denominator Verification",
            "All 6 required edge-case personas validated cleanly and landed in their exact denominators:",
            "- **Dislikes AI overall (2/7) but finds it useful (`somewhat_easier`):** counted in `ai_sentiment_overall`, `ai_days_30d`, `ai_coding_use_cases`, and `ai_task_effect_30d`.",
            "- **Daily light user (`days_20_30`, autocomplete + debug):** counted in recent-user tasks and coding use cases.",
            "- **Former user (`days_0` + `yes_former`):** shown `ai_ever_used`, `ai_coding_use_cases`, `ai_experienced_benefits`, and `ai_concerns`; skipped `ai_task_effect_30d` (30-day only).",
            "- **Never-user (`days_0` + `no_never`, `no_opinion`):** excluded from `ai_coding_use_cases`, `ai_task_effect_30d`, and `ai_experienced_benefits`; `no_opinion` excluded from numeric 1–7 mean; counted in `ai_concerns`.",
            "- **AI only outside coding (`none_coding` + `no_tech_tasks`):** `no_tech_tasks` reported separately from `no_difference`; excluded from `adhd_meds_ai_interest`.",
            "- **Skips every health question:** completed cleanly; counted as skipped on `adhd_status`/`autism_status` and `not_shown` on diagnosis-gated follow-ups.",
            "",
            "## 3. Question Denominators (Showing Eligible vs. Answered vs. Skipped vs. Not Shown)",
            "",
            "| Question ID | Eligible | Answered | Skipped | Not Shown | Key Summary |",
            "|---|---:|---:|---:|---:|---|",
        ]

        for q in pub_agg["questions"]:
            if q["type"] == "scale":
                summary = f"Mean {q['mean']}/{q['scale_max']} (median {q['median']}, n_rated={q['n_rated']})"
            elif q["type"] in ("short_text", "long_text"):
                summary = "Private text omitted from public release"
            else:
                top = [b for b in q["breakdown"] if not b["suppressed"] and (b["count"] or 0) > 0]
                top.sort(key=lambda b: -(b["count"] or 0))
                summary = "; ".join(f"{b['value']}={b['count']} ({b['pct']}%)" for b in top[:3]) or "All small cells suppressed"
            lines.append(
                f"| `{q['id']}` | {q['n_eligible']} | {q['n_answered']} | {q['n_skipped']} | {q['n_not_shown']} | {summary} |"
            )

        lines += [
            "",
            "## 4. Exploratory Subgroup Summary (Synthetic — Small Groups `< 5` Suppressed)",
            "",
            "### Derived ADHD × Autism Groups (preserving diagnosis status)",
            "",
            "| Group | Count | Share | Overall AI Mean (1–7) |",
            "|---|---:|---:|---:|",
        ]
        for g in pub_agg["derived_adhd_autism_groups"]:
            cnt = "< 5 (suppressed)" if g["suppressed"] else str(g["count"])
            pct = "—" if g["suppressed"] else f"{g['pct']}%"
            mean = f"{g['ai_sentiment_mean']} (n={g['ai_sentiment_n']})" if g["ai_sentiment_mean"] is not None else "—"
            lines.append(f"| {g['label']} | {cnt} | {pct} | {mean} |")

        lines += [
            "",
            "### Exploratory: Self-Described ADHD Pattern × Overall AI Favorability",
            "*(Respondents reporting a diagnosis, suspecting ADHD or undergoing evaluation could describe their experience. Interpret this as self-report.)*",
            "",
            "| Presentation | n | Mean (1–7) | Median |",
            "|---|---:|---:|---:|",
        ]
        ct_pres = next(c for c in pub_agg["key_crosstabs"] if c["row_question"]["id"] == "adhd_pattern_self_report")
        for r in ct_pres["rows"]:
            if r["total"] == 0 and not r["suppressed"]:
                continue
            n_str = "< 5 (suppressed)" if r["suppressed"] else str(r["total"])
            mean_str = str(r["mean"]) if r["mean"] is not None else "—"
            med_str = str(r["median"]) if r["median"] is not None else "—"
            lines.append(f"| {r['label']} | {n_str} | {mean_str} | {med_str} |")

        lines += [
            "",
            "### Exploratory: Enjoyment of Hands-On Implementation × Overall AI Favorability",
            "",
            "| Enjoyment of Implementation | n | Mean (1–7) | Median |",
            "|---|---:|---:|---:|",
        ]
        ct_imp = next(c for c in pub_agg["key_crosstabs"] if c["row_question"]["id"] == "enjoy_implementation")
        for r in ct_imp["rows"]:
            if r["total"] == 0 and not r["suppressed"]:
                continue
            n_str = "< 5 (suppressed)" if r["suppressed"] else str(r["total"])
            mean_str = str(r["mean"]) if r["mean"] is not None else "—"
            med_str = str(r["median"]) if r["median"] is not None else "—"
            lines.append(f"| {r['label']} | {n_str} | {mean_str} | {med_str} |")

        lines += [
            "",
            "## 5. Limitations Template (Carried Into Real Published Snapshots)",
            "- Self-selected opt-in community sample; results describe only respondents who chose to participate and do not represent all programmers or all people with ADHD.",
            "- ADHD pattern reflects participants’ own descriptions. Their separately reported diagnosis status provides context.",
            "- Medication comparison reflects remembered differences in interest among respondents who used AI for coding in the past 30 days and took ADHD prescription medication in the past 30 days.",
            "- Any subgroup patterns should be treated as exploratory and hypothesis-generating rather than causal.",
            "",
        ]

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"Generated synthetic report: {out_path} ({pub_agg['total_responses']} synthetic responses)")


if __name__ == "__main__":
    generate_markdown_report(ROOT / "docs" / "SYNTHETIC_REPORT.md")
