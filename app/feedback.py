"""Owner-side summary of anonymous pre-survey reviews (question-quality feedback)."""
from __future__ import annotations

from typing import Any

from app.analytics import compute_results
from app.schemas import FEEDBACK_TAGS, FeedbackSubmissionRequest, validate_and_normalize_answers


def normalize_feedback_submission(
    survey: dict[str, Any], payload: FeedbackSubmissionRequest
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[str]]:
    """
    Validate a review against the current survey and return (per_question, overall, proposals, errors).
    Each per-question entry records the title the reviewer saw, so feedback stays readable after edits.
    """
    errors: list[str] = []
    titles = {q.id: q.title for q in survey["questions"]}

    unknown = [qid for qid in payload.questions if qid not in titles]
    if unknown:
        errors.append(f"Unknown question ID(s): {', '.join(unknown[:5])}")

    per_question: dict[str, Any] = {}
    for qid, item in payload.questions.items():
        if qid in titles and not item.is_empty():
            per_question[qid] = {"tags": item.tags, "comment": item.comment, "seen_title": titles[qid]}

    overall: dict[str, Any] = {}
    if payload.overall:
        overall, overall_errors = validate_and_normalize_answers(
            survey["feedback"].overall_questions, payload.overall
        )
        errors.extend(overall_errors)

    proposals: list[dict[str, Any]] = []
    if payload.proposals:
        if not survey["feedback"].allow_proposals:
            errors.append("Proposing new questions is turned off for this survey.")
        proposals = [
            {k: (v.strip() if isinstance(v, str) else v) for k, v in p.model_dump().items() if v}
            for p in payload.proposals
        ]

    if not errors and not (per_question or overall or proposals):
        errors.append("There is no feedback to send yet. React to a question or answer one of the overall questions.")
    return per_question, overall, proposals, errors


def summarize_feedback(survey: dict[str, Any], submissions: list[dict[str, Any]]) -> dict[str, Any]:
    current_ids = {q.id for q in survey["questions"]}

    def blank_question(qid: str, title: str, qtype: str | None) -> dict[str, Any]:
        return {
            "id": qid,
            "title": title,
            "type": qtype,
            "n_reviewed": 0,
            "tags": {tag: 0 for tag in FEEDBACK_TAGS},
            "comments": [],
        }

    per_q: dict[str, dict[str, Any]] = {
        q.id: blank_question(q.id, q.title, q.type) for q in survey["questions"]
    }
    retired: dict[str, dict[str, Any]] = {}
    proposals: list[dict[str, Any]] = []

    for sub in submissions:
        for qid, item in (sub.get("questions") or {}).items():
            bucket = per_q.get(qid)
            if bucket is None:
                bucket = retired.setdefault(qid, blank_question(qid, item.get("seen_title") or qid, None))
            bucket["n_reviewed"] += 1
            for tag in item.get("tags") or []:
                if tag in bucket["tags"]:
                    bucket["tags"][tag] += 1
            if item.get("comment"):
                seen = item.get("seen_title") or ""
                bucket["comments"].append(
                    {
                        "feedback_id": sub["id"],
                        "text": item["comment"],
                        "tags": item.get("tags") or [],
                        # Only surfaced when the question was reworded after this review
                        "seen_title": seen if qid in current_ids and seen != bucket["title"] else None,
                        "date": str(sub["submitted_at"])[:10],
                    }
                )
        for p in sub.get("proposals") or []:
            proposals.append({**p, "feedback_id": sub["id"], "date": str(sub["submitted_at"])[:10]})

    overall_questions = survey["feedback"].overall_questions
    overall = compute_results(
        {"questions": overall_questions},
        [
            {
                "id": s["id"],
                "answers": s.get("overall") or {},
                "response_locale": "en",
                "submitted_at": s["submitted_at"],
                "recruitment_source": s.get("recruitment_source"),
            }
            for s in submissions
        ],
        include_private_text=True,
        suppress_below=None,
    )["questions"] if overall_questions else []

    return {
        "slug": survey["slug"],
        "title": survey["title"],
        "schema_version": survey["schema_version"],
        "total_reviews": len(submissions),
        "tag_labels": FEEDBACK_TAGS,
        "questions": list(per_q.values()),
        "retired_questions": list(retired.values()),
        "overall": overall,
        "proposals": proposals,
    }
