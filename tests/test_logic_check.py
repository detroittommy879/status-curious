"""Tests for the survey logic checker (app/logic_check.py)."""
from __future__ import annotations

import itertools
import json
import random
from pathlib import Path

import pytest

from app.branching import compute_visibility_map
from app.logic_check import check_survey
from app.schemas import QuestionSchema, SurveyCreate, validate_and_normalize_answers

ROOT = Path(__file__).resolve().parent.parent


def q(qid, qtype="single_choice", options=("a", "b", "c"), required=False, show_if=None, **kw):
    data = {"id": qid, "type": qtype, "title": f"Question {qid}", "required": required, "show_if": show_if, **kw}
    if qtype in ("single_choice", "multi_choice"):
        data["options"] = [{"value": v, "label": v.upper()} for v in options]
    return QuestionSchema.model_validate(data)


def by_id(report):
    return {x["id"]: x for x in report["questions"]}


@pytest.mark.parametrize("path", sorted((ROOT / "surveys").glob("*.json")), ids=lambda p: p.name)
def test_shipped_surveys_pass_the_logic_check(path):
    survey = SurveyCreate.model_validate(json.loads(path.read_text(encoding="utf-8")))
    report = check_survey(survey.questions)
    assert report["exhaustive"]
    assert report["ok"], [i for i in report["issues"] if i["level"] == "error"]
    assert report["summary"]["warnings"] == 0, [i for i in report["issues"] if i["level"] == "warning"]
    for entry in report["questions"]:
        assert entry["reachable"], entry["id"]
        assert entry["server_accepts_example"], entry["id"]


def test_adhd_medication_followup_reachable_with_coding_checklist_left_blank():
    """Regression: skipping the optional coding-uses checklist used to make this question impossible."""
    survey = SurveyCreate.model_validate(json.loads((ROOT / "surveys/adhd-ai-sentiment.json").read_text()))
    answers = {
        "ai_sentiment_overall": 5,
        "ai_days_30d": "days_20_30",
        "adhd_status": "diagnosed",
        "adhd_meds_30d": "yes",
    }
    assert compute_visibility_map(survey.questions, answers)["adhd_meds_ai_interest"] is True
    answers["ai_coding_use_cases"] = ["none_coding"]
    assert compute_visibility_map(survey.questions, answers)["adhd_meds_ai_interest"] is False


def test_unreachable_question_is_an_error():
    qs = [
        q("q1", required=True),
        q("q2", show_if={"all": [
            {"question_id": "q1", "operator": "equals", "values": ["a"]},
            {"question_id": "q1", "operator": "equals", "values": ["b"]},
        ]}),
    ]
    report = check_survey(qs)
    assert not report["ok"]
    assert by_id(report)["q2"]["reachable"] is False


def test_follow_up_of_required_question_hidden_when_required_answer_impossible():
    # q1 is required, so "not answered" can never be true once q1 is shown
    qs = [q("q1", required=True), q("q2", show_if={"question_id": "q1", "operator": "not_answered"})]
    assert by_id(check_survey(qs))["q2"]["reachable"] is False


def test_rule_that_never_hides_is_a_warning():
    qs = [
        q("q1", required=True),
        q("q2", show_if={"any": [
            {"question_id": "q1", "operator": "answered"},
            {"question_id": "q1", "operator": "not_answered"},
        ]}),
    ]
    entry = by_id(check_survey(qs))["q2"]
    assert entry["always_shown"]
    assert any(i["level"] == "warning" for i in entry["issues"])


def test_optional_checklist_blocking_a_compound_rule_is_a_warning():
    qs = [
        q("uses", "multi_choice", options=("x", "y", "none")),
        q("status", required=True),
        q("follow", show_if={"all": [
            {"question_id": "status", "operator": "equals", "values": ["a"]},
            {"question_id": "uses", "operator": "in", "values": ["x", "y"]},
        ]}),
    ]
    entry = by_id(check_survey(qs))["follow"]
    assert [d["id"] for d in entry["hidden_if_skipped"]] == ["uses"]
    assert any(i["level"] == "warning" for i in entry["issues"])

    # Rewritten as "doesn't include 'none'", a blank checklist no longer blocks it
    qs[2] = q("follow", show_if={"all": [
        {"question_id": "status", "operator": "equals", "values": ["a"]},
        {"question_id": "uses", "operator": "not_in", "values": ["none"]},
    ]})
    entry = by_id(check_survey(qs))["follow"]
    assert entry["hidden_if_skipped"] == []
    assert not any(i["level"] == "warning" for i in entry["issues"])


def test_simple_follow_up_of_optional_single_choice_is_only_a_note():
    qs = [q("status"), q("follow", show_if={"question_id": "status", "operator": "equals", "values": ["a"]})]
    entry = by_id(check_survey(qs))["follow"]
    assert [i["level"] for i in entry["issues"]] == ["info"]


def test_plain_language_description_uses_labels():
    qs = [q("q1"), q("q2", show_if={"question_id": "q1", "operator": "in", "values": ["a", "b"]})]
    text = by_id(check_survey(qs))["q2"]["shown_when"]
    assert "“A”" in text and "“B”" in text and "Question q1" in text


# ---------------------------------------------------------------------------
# Soundness: compare against brute force over EVERY literal answer combination
# ---------------------------------------------------------------------------


def all_literal_answers(question: QuestionSchema):
    """Every possible raw answer, with no equivalence-class shortcuts."""
    out = []
    if question.type == "single_choice":
        out = [o.value for o in question.options]
    elif question.type == "multi_choice":
        values = [o.value for o in question.options]
        exclusive = {o.value for o in question.options if o.exclusive}
        for size in range(1, len(values) + 1):
            for combo in itertools.combinations(values, size):
                if any(v in exclusive for v in combo) and size > 1:
                    continue
                out.append(list(combo))
    out.append(None)  # blank; the validator rejects it where a shown question is required
    return out


def brute_force(questions: list[QuestionSchema]):
    """For every question: can it be shown, and can it be hidden? Uses the server's own validator."""
    shown = {x.id: False for x in questions}
    hidden = {x.id: False for x in questions}
    domains = [all_literal_answers(x) for x in questions]
    for combo in itertools.product(*domains):
        raw = {x.id: a for x, a in zip(questions, combo) if a is not None}
        normalized, errors = validate_and_normalize_answers(questions, raw)
        if errors:
            continue
        # Only count combinations where hidden questions carry no answer (each real path once)
        if normalized != raw:
            continue
        vis = compute_visibility_map(questions, normalized)
        for x in questions:
            if vis[x.id]:
                shown[x.id] = True
            else:
                hidden[x.id] = True
    return shown, hidden


def random_small_survey(rng: random.Random) -> list[QuestionSchema]:
    qs: list[QuestionSchema] = []
    ops = ["equals", "not_equals", "in", "not_in", "answered", "not_answered"]
    for i in range(rng.randint(2, 4)):
        qtype = rng.choice(["single_choice", "multi_choice"])
        options = [f"o{k}" for k in range(rng.randint(2, 4))]
        opts = [{"value": v, "label": v} for v in options]
        if qtype == "multi_choice" and rng.random() < 0.5:
            opts[-1]["exclusive"] = True
        show_if = None
        if qs and rng.random() < 0.8:
            leaves = []
            for _ in range(rng.randint(1, 3)):
                ref = rng.choice(qs)
                op = rng.choice(ops)
                leaf = {"question_id": ref.id, "operator": op}
                if op not in ("answered", "not_answered"):
                    leaf["values"] = rng.sample([o.value for o in ref.options], rng.randint(1, 2))
                leaves.append(leaf)
            show_if = leaves[0] if len(leaves) == 1 else {rng.choice(["all", "any"]): leaves}
        qs.append(QuestionSchema.model_validate({
            "id": f"q{i}", "type": qtype, "title": f"Q{i}", "options": opts,
            "required": rng.random() < 0.3, "show_if": show_if,
        }))
    return qs


def test_checker_matches_brute_force_on_random_surveys():
    rng = random.Random(7)
    for _ in range(250):
        qs = random_small_survey(rng)
        report = by_id(check_survey(qs))
        shown, hidden = brute_force(qs)
        for x in qs:
            entry = report[x.id]
            assert entry["reachable"] == shown[x.id], (x.id, [y.model_dump() for y in qs])
            if x.show_if is not None and shown[x.id]:
                assert entry["always_shown"] == (not hidden[x.id]), (x.id, [y.model_dump() for y in qs])
                assert entry["server_accepts_example"], x.id


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

from tests.test_surveys import _auth_headers, make_client  # noqa: E402,F401


def test_logic_check_endpoints(make_client):
    client = make_client()
    r = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/logic-check")
    assert r.status_code in (401, 403)

    r = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/logic-check", headers=_auth_headers())
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] and body["exhaustive"]
    entry = next(x for x in body["questions"] if x["id"] == "adhd_meds_ai_interest")
    assert entry["reachable"] and entry["example_readable"]

    draft = {"questions": [
        {"id": "q1", "type": "single_choice", "title": "One", "required": True,
         "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]},
        {"id": "q2", "type": "short_text", "title": "Two",
         "show_if": {"all": [{"question_id": "q1", "operator": "equals", "values": ["a"]},
                             {"question_id": "q1", "operator": "equals", "values": ["b"]}]}},
    ]}
    r = client.post("/surveys/api/admin/logic-check", json=draft, headers=_auth_headers())
    assert r.status_code == 200
    assert r.json()["summary"]["errors"] == 1

    # Rules that reference later or unknown questions are rejected before checking
    draft["questions"][1]["show_if"] = {"question_id": "zzz", "operator": "answered"}
    assert client.post("/surveys/api/admin/logic-check", json=draft, headers=_auth_headers()).status_code == 422


def test_review_form_explains_who_sees_conditional_questions(make_client):
    client = make_client()
    form = client.get("/surveys/api/surveys/adhd-ai-sentiment/feedback-form").json()
    by_q = {q["id"]: q for q in form["questions"]}
    assert by_q["ai_sentiment_overall"]["shown_when"] is None
    assert "Formally diagnosed" in by_q["adhd_meds_30d"]["shown_when"]
