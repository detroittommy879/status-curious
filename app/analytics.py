from __future__ import annotations

import csv
import io
import statistics
from typing import Any

from app.branching import compute_visibility_map
from app.schemas import QuestionSchema


def _extract_choice_values(q: QuestionSchema, raw: Any) -> tuple[list[str], str | None]:
    if raw is None or raw == "":
        return [], None
    if q.type == "single_choice":
        if isinstance(raw, dict):
            v = raw.get("value")
            return ([str(v)] if v else []), raw.get("other_text")
        return [str(raw)], None
    if q.type == "multi_choice":
        if isinstance(raw, dict):
            vals = raw.get("values") or []
            return [str(v) for v in vals], raw.get("other_text")
        if isinstance(raw, list):
            return [str(v) for v in raw], None
    if q.type == "scale":
        if q.scale_na_value and str(raw) == q.scale_na_value:
            return [q.scale_na_value], None
        try:
            return [str(int(raw))], None
        except (TypeError, ValueError):
            return [], None
    return [], None


def _option_label_map(q: QuestionSchema) -> dict[str, str]:
    if q.type in ("single_choice", "multi_choice"):
        m = {o.value: o.label for o in q.options}
        if q.allow_other:
            m["__other__"] = q.other_label or "Other"
        return m
    if q.type == "scale":
        m = {str(n): str(n) for n in range(q.scale_min, q.scale_max + 1)}
        if q.scale_na_value and q.scale_na_label:
            m[q.scale_na_value] = q.scale_na_label
        return m
    return {}


def _maybe_suppress(count: int, denom: int, threshold: int | None) -> dict[str, Any]:
    if threshold is not None and 0 < count < threshold:
        return {"count": None, "pct": None, "suppressed": True}
    pct = round((count / denom) * 100, 1) if denom > 0 else 0.0
    return {"count": count, "pct": pct, "suppressed": False}


def _derive_adhd_autism_group(answers: dict[str, Any]) -> str:
    adhd = answers.get("adhd_status")
    autism = answers.get("autism_status")

    adhd_undisclosed = adhd in (None, "", "prefer_not", "unsure")
    autism_undisclosed = autism in (None, "", "prefer_not", "unsure")

    if adhd_undisclosed and autism_undisclosed:
        return "undisclosed_or_unsure"

    if adhd_undisclosed or autism_undisclosed:
        return "other_or_partial_disclosure"

    # "evaluating" (being assessed, no diagnosis yet) is grouped with suspected/self-identified
    autism_pos = autism in ("diagnosed", "suspected", "evaluating")

    if adhd == "diagnosed" and autism == "diagnosed":
        return "adhd_dx_autism_dx"
    if adhd == "diagnosed" and autism in ("suspected", "evaluating"):
        return "adhd_dx_autism_suspected"
    if adhd == "diagnosed" and not autism_pos:
        return "adhd_dx_only"
    if adhd in ("suspected", "evaluating") and autism_pos:
        return "adhd_suspected_autism_any"
    if adhd in ("suspected", "evaluating") and not autism_pos:
        return "adhd_suspected_only"
    if adhd == "no_adhd" and autism_pos:
        return "autism_only_no_adhd"
    if adhd == "no_adhd" and autism == "not_autistic":
        return "neither_adhd_nor_autism"
    return "other_or_partial_disclosure"


DERIVED_ADHD_AUTISM_LABELS: dict[str, str] = {
    "adhd_dx_autism_dx": "ADHD (diagnosed) + Autism (diagnosed)",
    "adhd_dx_autism_suspected": "ADHD (diagnosed) + Autism (suspected/self-ID/evaluating)",
    "adhd_dx_only": "ADHD (diagnosed), no autism reported",
    "adhd_suspected_autism_any": "ADHD (suspected/evaluating) + Autism (diagnosed, suspected or evaluating)",
    "adhd_suspected_only": "ADHD (suspected/evaluating), no autism reported",
    "autism_only_no_adhd": "Autism (diagnosed, suspected or evaluating), no ADHD",
    "neither_adhd_nor_autism": "Neither ADHD nor autism reported",
    "other_or_partial_disclosure": "Partial disclosure / unsure on one item",
    "undisclosed_or_unsure": "Health questions skipped, unsure, or preferred not to say",
}


def compute_results(
    survey: dict[str, Any],
    responses: list[dict[str, Any]],
    *,
    include_private_text: bool = False,
    suppress_below: int | None = None,
) -> dict[str, Any]:
    """
    Deterministically compute counts, percentages, and exact eligible denominators in code.
    - Distinguishes not_shown (ineligible), shown_skipped, declined/none, and substantive answers.
    - When suppress_below is set (e.g. for public snapshots), suppresses non-zero counts < threshold
      and excludes all private free-text & write-ins.
    """
    total = len(responses)
    questions: list[QuestionSchema] = survey["questions"]

    # Precompute visibility maps per response using the SAME branching engine
    vis_maps = [compute_visibility_map(questions, r["answers"]) for r in responses]

    question_summaries: list[dict[str, Any]] = []

    for q in questions:
        n_eligible = sum(1 for vm in vis_maps if vm.get(q.id, False))
        n_not_shown = total - n_eligible

        if q.type in ("single_choice", "multi_choice"):
            counts: dict[str, int] = {o.value: 0 for o in q.options}
            role_map: dict[str, str] = {o.value: o.semantic_role for o in q.options}
            if q.allow_other:
                counts["__other__"] = 0
                role_map["__other__"] = "substantive"

            n_answered = 0
            n_declined = 0
            n_explicit_none = 0
            other_entries: list[str] = []

            for r, vm in zip(responses, vis_maps):
                if not vm.get(q.id, False):
                    continue
                vals, other_text = _extract_choice_values(q, r["answers"].get(q.id))
                if not vals:
                    continue
                n_answered += 1
                if all(role_map.get(v) == "declined" for v in vals):
                    n_declined += 1
                if all(role_map.get(v) == "none" for v in vals):
                    n_explicit_none += 1
                for v in vals:
                    if v in counts:
                        counts[v] += 1
                if other_text:
                    other_entries.append(other_text)

            n_skipped = n_eligible - n_answered
            breakdown = []
            for o in q.options:
                stat = _maybe_suppress(counts[o.value], n_answered, suppress_below)
                breakdown.append(
                    {
                        "value": o.value,
                        "label": o.label,
                        "semantic_role": o.semantic_role,
                        **stat,
                    }
                )
            if q.allow_other:
                stat = _maybe_suppress(counts["__other__"], n_answered, suppress_below)
                breakdown.append(
                    {
                        "value": "__other__",
                        "label": q.other_label or "Other",
                        "semantic_role": "substantive",
                        **stat,
                    }
                )

            question_summaries.append(
                {
                    "id": q.id,
                    "type": q.type,
                    "title": q.title,
                    "private": q.private,
                    "n_eligible": n_eligible,
                    "n_not_shown": n_not_shown,
                    "n_answered": n_answered,
                    "n_skipped": n_skipped,
                    "n_declined": n_declined,
                    "n_explicit_none": n_explicit_none,
                    "breakdown": breakdown,
                    "other_responses": other_entries[:100] if (include_private_text and not q.private) else [],
                }
            )

        elif q.type == "scale":
            nums: list[int] = []
            dist: dict[int, int] = {n: 0 for n in range(q.scale_min, q.scale_max + 1)}
            na_count = 0
            n_answered = 0

            for r, vm in zip(responses, vis_maps):
                if not vm.get(q.id, False):
                    continue
                val = r["answers"].get(q.id)
                if val is None or val == "":
                    continue
                if q.scale_na_value and str(val) == q.scale_na_value:
                    na_count += 1
                    n_answered += 1
                    continue
                try:
                    n = int(val)
                except (TypeError, ValueError):
                    continue
                if n in dist:
                    dist[n] += 1
                    nums.append(n)
                    n_answered += 1

            n_skipped = n_eligible - n_answered
            n_rated = len(nums)
            can_show_stats = n_rated > 0 and (suppress_below is None or n_rated >= suppress_below)

            question_summaries.append(
                {
                    "id": q.id,
                    "type": q.type,
                    "title": q.title,
                    "scale_min": q.scale_min,
                    "scale_max": q.scale_max,
                    "scale_min_label": q.scale_min_label,
                    "scale_mid_label": q.scale_mid_label,
                    "scale_max_label": q.scale_max_label,
                    "scale_na_value": q.scale_na_value,
                    "scale_na_label": q.scale_na_label,
                    "n_eligible": n_eligible,
                    "n_not_shown": n_not_shown,
                    "n_answered": n_answered,
                    "n_rated": n_rated,
                    "n_na": _maybe_suppress(na_count, n_answered, suppress_below) if q.scale_na_value else None,
                    "n_skipped": n_skipped,
                    "mean": round(statistics.mean(nums), 2) if can_show_stats else None,
                    "median": round(statistics.median(nums), 2) if can_show_stats else None,
                    "distribution": [
                        {
                            "value": n,
                            **_maybe_suppress(dist[n], n_rated, suppress_below),
                        }
                        for n in range(q.scale_min, q.scale_max + 1)
                    ],
                }
            )

        elif q.type in ("short_text", "long_text"):
            entries: list[dict[str, Any]] = []
            for r, vm in zip(responses, vis_maps):
                if not vm.get(q.id, False):
                    continue
                val = r["answers"].get(q.id)
                if val and str(val).strip():
                    entries.append(
                        {
                            "response_id": r["id"],
                            "text": str(val).strip(),
                            "locale": r["response_locale"],
                            "date": str(r["submitted_at"])[:10],
                        }
                    )
            n_answered = len(entries)
            n_skipped = n_eligible - n_answered
            # Never expose private free text in public snapshots!
            expose_text = include_private_text and (suppress_below is None)
            question_summaries.append(
                {
                    "id": q.id,
                    "type": q.type,
                    "title": q.title,
                    "private": q.private,
                    "n_eligible": n_eligible,
                    "n_not_shown": n_not_shown,
                    "n_answered": n_answered,
                    "n_skipped": n_skipped,
                    "comments": entries[:200] if expose_text else [],
                    "private_omitted": not expose_text,
                }
            )

    # Recruitment source & locale distributions
    source_counts: dict[str, int] = {}
    locale_counts: dict[str, int] = {}
    for r in responses:
        src = r.get("recruitment_source") or "direct"
        source_counts[src] = source_counts.get(src, 0) + 1
        loc = r.get("response_locale") or "en"
        locale_counts[loc] = locale_counts.get(loc, 0) + 1

    # Derived ADHD x Autism breakdown if both questions exist
    q_ids = {q.id for q in questions}
    derived_groups: list[dict[str, Any]] = []
    if "adhd_status" in q_ids and "autism_status" in q_ids:
        grp_counts: dict[str, int] = {k: 0 for k in DERIVED_ADHD_AUTISM_LABELS}
        grp_sent: dict[str, list[int]] = {k: [] for k in DERIVED_ADHD_AUTISM_LABELS}
        for r in responses:
            g = _derive_adhd_autism_group(r["answers"])
            grp_counts[g] += 1
            sval = r["answers"].get("ai_sentiment_overall")
            if isinstance(sval, int):
                grp_sent[g].append(sval)
        for k, label in DERIVED_ADHD_AUTISM_LABELS.items():
            cnt = grp_counts[k]
            if cnt == 0:
                continue
            stat = _maybe_suppress(cnt, total, suppress_below)
            nums = grp_sent[k]
            show_mean = len(nums) > 0 and (suppress_below is None or len(nums) >= suppress_below)
            derived_groups.append(
                {
                    "group": k,
                    "label": label,
                    **stat,
                    "ai_sentiment_mean": round(statistics.mean(nums), 2) if show_mean else None,
                    "ai_sentiment_median": round(statistics.median(nums), 2) if show_mean else None,
                    "ai_sentiment_n": len(nums) if show_mean else None,
                }
            )

    crosstab_eligible = [
        {"id": q.id, "title": q.title, "type": q.type}
        for q in questions
        if q.type in ("single_choice", "multi_choice", "scale")
    ]

    # Precompute key exploratory crosstabs when publishing snapshots
    key_crosstabs: list[dict[str, Any]] = []
    pairs_to_try = [
        ("adhd_status", "ai_sentiment_overall"),
        ("adhd_presentation", "ai_sentiment_overall"),
        ("adhd_pattern_self_report", "ai_sentiment_overall"),
        ("autism_status", "ai_sentiment_overall"),
        ("enjoy_implementation", "ai_sentiment_overall"),
        ("workplace_ai_pressure", "ai_sentiment_overall"),
    ]
    for rq, cq in pairs_to_try:
        if rq in q_ids and cq in q_ids:
            key_crosstabs.append(
                compute_crosstab(survey, responses, rq, cq, suppress_below=suppress_below)
            )

    return {
        "total_responses": total,
        "duplicate_signal_count": sum(1 for r in responses if r.get("duplicate_signal")),
        "web_responses": sum(1 for r in responses if r.get("source") == "web"),
        "agent_responses": sum(1 for r in responses if r.get("source") == "agent"),
        "by_recruitment_source": [
            {"source": k, **_maybe_suppress(v, total, suppress_below)}
            for k, v in sorted(source_counts.items(), key=lambda kv: -kv[1])
        ],
        "by_locale": [
            {"locale": k, **_maybe_suppress(v, total, suppress_below)}
            for k, v in sorted(locale_counts.items(), key=lambda kv: -kv[1])
        ],
        "derived_adhd_autism_groups": derived_groups,
        "key_crosstabs": key_crosstabs,
        "crosstab_eligible": crosstab_eligible,
        "questions": question_summaries,
    }


def compute_crosstab(
    survey: dict[str, Any],
    responses: list[dict[str, Any]],
    row_q_id: str,
    col_q_id: str,
    *,
    suppress_below: int | None = None,
) -> dict[str, Any]:
    questions: list[QuestionSchema] = survey["questions"]
    q_map: dict[str, QuestionSchema] = {q.id: q for q in questions}
    if row_q_id not in q_map or col_q_id not in q_map:
        raise ValueError("Invalid question ID for crosstab.")
    row_q = q_map[row_q_id]
    col_q = q_map[col_q_id]

    eligible = ("single_choice", "multi_choice", "scale")
    if row_q.type not in eligible or col_q.type not in eligible:
        raise ValueError("Crosstab requires choice or scale questions.")

    row_labels = _option_label_map(row_q)
    col_labels = _option_label_map(col_q)

    row_keys = list(row_labels.keys())
    col_keys = list(col_labels.keys())

    matrix: dict[str, dict[str, int]] = {rk: {ck: 0 for ck in col_keys} for rk in row_keys}
    row_totals: dict[str, int] = {rk: 0 for rk in row_keys}
    row_scale_vals: dict[str, list[int]] = {rk: [] for rk in row_keys}
    paired_responses = 0

    for r in responses:
        vm = compute_visibility_map(questions, r["answers"])
        if not vm.get(row_q.id, False) or not vm.get(col_q.id, False):
            continue
        r_vals, _ = _extract_choice_values(row_q, r["answers"].get(row_q.id))
        c_vals, _ = _extract_choice_values(col_q, r["answers"].get(col_q.id))
        if not r_vals or not c_vals:
            continue
        paired_responses += 1
        for rv in r_vals:
            if rv not in matrix:
                continue
            row_totals[rv] += 1
            for cv in c_vals:
                if cv in matrix[rv]:
                    matrix[rv][cv] += 1
            if col_q.type == "scale" and c_vals[0] != col_q.scale_na_value:
                try:
                    row_scale_vals[rv].append(int(c_vals[0]))
                except (TypeError, ValueError):
                    pass

    rows_out: list[dict[str, Any]] = []
    for rk in row_keys:
        rt = row_totals[rk]
        suppressed_row = suppress_below is not None and 0 < rt < suppress_below
        cells = []
        for ck in col_keys:
            if suppressed_row:
                cells.append({"col_value": ck, "count": None, "pct": None, "suppressed": True})
            else:
                cells.append({"col_value": ck, **_maybe_suppress(matrix[rk][ck], rt, suppress_below)})

        scale_list = row_scale_vals[rk]
        show_scale = len(scale_list) > 0 and (suppress_below is None or len(scale_list) >= suppress_below)
        rows_out.append(
            {
                "value": rk,
                "label": row_labels[rk],
                "total": None if suppressed_row else rt,
                "suppressed": suppressed_row,
                "mean": round(statistics.mean(scale_list), 2) if show_scale else None,
                "median": round(statistics.median(scale_list), 2) if show_scale else None,
                "rated_n": len(scale_list) if show_scale else None,
                "cells": cells,
            }
        )

    return {
        "row_question": {"id": row_q.id, "title": row_q.title, "type": row_q.type},
        "col_question": {
            "id": col_q.id,
            "title": col_q.title,
            "type": col_q.type,
            "scale_min": col_q.scale_min if col_q.type == "scale" else None,
            "scale_max": col_q.scale_max if col_q.type == "scale" else None,
            "scale_min_label": col_q.scale_min_label if col_q.type == "scale" else None,
            "scale_max_label": col_q.scale_max_label if col_q.type == "scale" else None,
        },
        "paired_responses": paired_responses,
        "small_group_threshold": suppress_below,
        "columns": [{"value": ck, "label": col_labels[ck]} for ck in col_keys],
        "rows": rows_out,
    }


def export_csv(survey: dict[str, Any], responses: list[dict[str, Any]]) -> str:
    """Export completed responses using stable question & answer IDs, Unicode-safe, distinguishing NOT_SHOWN vs SKIPPED."""
    questions: list[QuestionSchema] = survey["questions"]
    buf = io.StringIO()
    writer = csv.writer(buf)

    headers = [
        "response_id",
        "dataset_mode",
        "schema_version",
        "translation_version",
        "response_locale",
        "recruitment_source",
        "source",
        "duplicate_signal",
        "submitted_at",
    ] + [q.id for q in questions]
    writer.writerow(headers)

    for r in responses:
        ans = r["answers"]
        vm = compute_visibility_map(questions, ans)
        row: list[Any] = [
            r["id"],
            r["dataset_mode"],
            r["schema_version"],
            r["translation_version"],
            r["response_locale"],
            r["recruitment_source"],
            r["source"],
            int(bool(r["duplicate_signal"])),
            r["submitted_at"],
        ]
        for q in questions:
            if not vm.get(q.id, False):
                row.append("__NOT_SHOWN__")
                continue
            val = ans.get(q.id)
            if val is None or val == "":
                row.append("__SKIPPED__")
            elif isinstance(val, dict):
                if "values" in val:
                    joined = ";".join(str(x) for x in val["values"])
                    other = val.get("other_text")
                    row.append(f"{joined}|{other}" if other else joined)
                else:
                    other = val.get("other_text")
                    row.append(f"{val.get('value', '')}|{other}" if other else str(val.get("value", "")))
            elif isinstance(val, list):
                row.append(";".join(str(x) for x in val))
            else:
                row.append(str(val))
        writer.writerow(row)

    return buf.getvalue()
