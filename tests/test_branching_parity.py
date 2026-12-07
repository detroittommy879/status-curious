"""
The participant's browser decides which questions to show (static/js/branching.js); the server
decides which answers to keep and which questions are required (app/branching.py). If the two
ever disagree, people see questions the server ignores, or can't submit. This test runs the
same generated surveys and answers through both and requires identical visibility.

Needs Node.js; skipped if `node` isn't installed.
"""
from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.branching import ConditionSchema, compute_visibility_map
from app.logic_check import _Search
from app.schemas import SurveyCreate

ROOT = Path(__file__).resolve().parent.parent
def _working_node() -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    try:
        subprocess.run([node, "--version"], capture_output=True, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return node


NODE = _working_node()
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not available to run static/js/branching.js")

OPS = ["equals", "not_equals", "in", "not_in", "answered", "not_answered"]
ALPHABET = ["a", "b", "c", "d"]


def random_condition(rng: random.Random, earlier: list[str], depth: int = 0) -> dict:
    if depth < 2 and rng.random() < 0.3:
        key = rng.choice(["all", "any"])
        return {key: [random_condition(rng, earlier, depth + 1) for _ in range(rng.randint(1, 3))]}
    op = rng.choice(OPS)
    cond = {"question_id": rng.choice(earlier), "operator": op}
    if op not in ("answered", "not_answered"):
        cond["values"] = rng.sample(ALPHABET, rng.randint(1, 3))
    return cond


def random_answer(rng: random.Random):
    pick = lambda: rng.choice(ALPHABET)  # noqa: E731
    return rng.choice(
        [
            pick(),
            pick(),
            "",
            None,
            [],
            [pick()],
            [pick(), pick()],
            [pick(), pick(), pick()],
            [pick(), None, ""],
            {"value": pick()},
            {"value": "__other__", "other_text": "x"},
            {"value": None},
            {"values": [pick(), "__other__"], "other_text": "x"},
            {"values": []},
            rng.randint(0, 5),
        ]
    )


def run_node(cases: list[dict]) -> list[dict]:
    script = (
        "const b = require(process.argv[1]);"
        "const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "process.stdout.write(JSON.stringify(cases.map(c => b.computeVisibility(c.questions, c.answers))));"
    )
    out = subprocess.run(
        [NODE, "-e", script, str(ROOT / "static/js/branching.js")],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(out.stdout)


def python_visibility(questions: list[dict], answers: dict) -> dict:
    qs = [
        SimpleNamespace(id=q["id"], show_if=ConditionSchema.model_validate(q["show_if"]) if q["show_if"] else None)
        for q in questions
    ]
    return compute_visibility_map(qs, answers)


def test_python_and_browser_agree_on_random_surveys():
    rng = random.Random(20261206)
    cases = []
    for _ in range(4000):
        n = rng.randint(2, 7)
        questions = []
        for i in range(n):
            ids = [q["id"] for q in questions]
            show_if = random_condition(rng, ids) if ids and rng.random() < 0.7 else None
            questions.append({"id": f"q{i}", "show_if": show_if})
        answers = {q["id"]: random_answer(rng) for q in questions if rng.random() < 0.85}
        cases.append({"questions": questions, "answers": answers})

    js = run_node(cases)
    mismatches = []
    for case, js_vis in zip(cases, js):
        py_vis = python_visibility(case["questions"], case["answers"])
        if py_vis != js_vis:
            mismatches.append({"case": case, "python": py_vis, "browser": js_vis})
    assert not mismatches, json.dumps(mismatches[:3], indent=1)


@pytest.mark.parametrize("path", sorted((ROOT / "surveys").glob("*.json")), ids=lambda p: p.name)
def test_python_and_browser_agree_on_real_survey(path):
    """Every answer class of every question, sampled into many full answer sets, for each shipped survey."""
    survey = SurveyCreate.model_validate(json.loads(path.read_text(encoding="utf-8")))
    questions = [q.model_dump(mode="json") for q in survey.questions]
    search = _Search(survey.questions)
    rng = random.Random(path.name)
    cases = []
    for _ in range(3000):
        answers = {}
        for q in survey.questions:
            ans = rng.choice(search.classes[q.id])
            if ans is not None:
                answers[q.id] = ans
        cases.append({"questions": [{"id": q["id"], "show_if": q["show_if"]} for q in questions], "answers": answers})

    js = run_node(cases)
    for case, js_vis in zip(cases, js):
        assert python_visibility(case["questions"], case["answers"]) == js_vis, case["answers"]
