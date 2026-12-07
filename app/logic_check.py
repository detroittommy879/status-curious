"""
Survey logic checker: proves, by exhaustive search, which questions can actually be shown.

Branching (`show_if`) only ever tests whether an earlier answer contains particular option IDs,
so every possible answer to a question falls into a small number of equivalence classes:
each option a rule mentions, one representative of "any option no rule mentions", and
"skipped" when the question is optional. Searching every combination of those classes is
therefore a complete search of every way someone could fill in the survey, as far as one
question's visibility is concerned. When the search finishes (`exhaustive: true`) its
answers are proofs, not samples:

- `reachable: false` means no participant can ever see the question.
- `hidden_if_skipped` lists optional questions that, if left blank, make the question impossible to reach.
- `always_shown` means the rule never hides anything.

Every example path is also replayed through the server's own submission validator, so the
example answers are ones the server would accept.

Run it from the command line:  python -m app.logic_check surveys/my-survey.json
"""
from __future__ import annotations

import itertools
import json
import sys
from typing import Any, Iterable

from app.branching import ConditionSchema, compute_visibility_map, evaluate_condition
from app.schemas import QuestionSchema, validate_and_normalize_answers

SKIP = None  # marker for "left blank"
EXAMPLE_TEXT = "example"
MAX_ATOMS = 10  # multi_choice options tracked individually (2**10 subsets)
SEARCH_BUDGET = 500_000  # leaf evaluations per question before giving up on exhaustiveness


# ---------------------------------------------------------------------------
# Condition helpers
# ---------------------------------------------------------------------------


def _leaves(cond: ConditionSchema | None) -> Iterable[ConditionSchema]:
    if cond is None:
        return
    if cond.all is not None:
        for c in cond.all:
            yield from _leaves(c)
    elif cond.any is not None:
        for c in cond.any:
            yield from _leaves(c)
    else:
        yield cond


def _short(text: str, n: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _label(q: QuestionSchema | None, value: str) -> str:
    if q is None:
        return value
    if value == "__other__":
        return q.other_label or "Other"
    for o in q.options:
        if o.value == value:
            return o.label
    if q.type == "scale" and value == q.scale_na_value:
        return q.scale_na_label or value
    return value


def describe_condition(cond: ConditionSchema | None, by_id: dict[str, QuestionSchema], depth: int = 0) -> str:
    """Plain-English description of a show_if rule, using option labels."""
    if cond is None:
        return "Always shown"
    if cond.all is not None or cond.any is not None:
        parts = [describe_condition(c, by_id, depth + 1) for c in (cond.all or cond.any or [])]
        joined = (" AND " if cond.all is not None else " OR ").join(parts)
        return f"({joined})" if depth > 0 and len(parts) > 1 else joined

    q = by_id.get(cond.question_id or "")
    name = f"“{_short(q.title if q else cond.question_id or '?', 60)}”"
    labels = [f"“{_short(_label(q, v), 50)}”" for v in cond.values]
    listed = labels[0] if len(labels) == 1 else "one of " + ", ".join(labels)
    multi = q is not None and q.type == "multi_choice"
    op = cond.operator
    if op == "answered":
        return f"{name} is answered"
    if op == "not_answered":
        return f"{name} is left blank"
    if op == "equals":
        return f"{name} is only {listed}" if multi else f"{name} is {listed}"
    if op == "not_equals":
        return f"{name} is not {listed} (blank counts as “not”)"
    if op == "in":
        return f"{name} includes {listed if len(labels) == 1 else 'any of ' + ', '.join(labels)}" if multi else f"{name} is {listed}"
    if op == "not_in":
        return f"{name} includes none of {', '.join(labels)} (blank counts as “none”)"
    return f"{name} {op} {listed}"


def top_level_parts(cond: ConditionSchema | None, by_id: dict[str, QuestionSchema]) -> list[str]:
    if cond is None:
        return []
    if cond.all is not None:
        return [describe_condition(c, by_id, 1) for c in cond.all]
    return [describe_condition(cond, by_id)]


# ---------------------------------------------------------------------------
# Answer equivalence classes
# ---------------------------------------------------------------------------


def _mentioned_values(questions: list[QuestionSchema]) -> dict[str, set[str]]:
    mentioned: dict[str, set[str]] = {}
    for q in questions:
        for leaf in _leaves(q.show_if):
            mentioned.setdefault(leaf.question_id or "", set()).update(leaf.values)
    return mentioned


def answer_classes(q: QuestionSchema, mentioned: set[str]) -> tuple[list[Any], bool]:
    """
    One representative raw answer (in submission format) per equivalence class.
    Returns (answers, complete); complete is False if the class list had to be truncated.
    """
    out: list[Any] = []
    complete = True
    if q.type == "single_choice":
        values = [o.value for o in q.options] + (["__other__"] if q.allow_other else [])
        reps = [v for v in values if v in mentioned]
        unmentioned = [v for v in values if v not in mentioned]
        reps += unmentioned[:1]
        out = [{"value": v, "other_text": EXAMPLE_TEXT} if v == "__other__" else v for v in reps]
    elif q.type == "multi_choice":
        values = [o.value for o in q.options] + (["__other__"] if q.allow_other else [])
        exclusive = {o.value for o in q.options if o.exclusive}
        atoms = [v for v in values if v in mentioned]
        unmentioned = [v for v in values if v not in mentioned]
        # One unmentioned non-exclusive option and one unmentioned exclusive option (if any) stand in for the rest
        atoms += [v for v in unmentioned if v not in exclusive][:1] + [v for v in unmentioned if v in exclusive][:1]
        if len(atoms) > MAX_ATOMS:
            atoms, complete = atoms[:MAX_ATOMS], False
        padding = [v for v in unmentioned if v not in exclusive and v not in atoms]
        for size in range(1, len(atoms) + 1):
            for combo in itertools.combinations(atoms, size):
                picked = list(combo)
                if any(v in exclusive for v in picked) and len(picked) > 1:
                    continue
                if q.max_select is not None and len(picked) > q.max_select:
                    continue
                if q.min_select is not None and len(picked) < q.min_select:
                    need = q.min_select - len(picked)
                    if need > len(padding) or any(v in exclusive for v in picked):
                        continue
                    picked = picked + padding[:need]
                out.append({"values": picked, "other_text": EXAMPLE_TEXT} if "__other__" in picked else picked)
    elif q.type == "scale":
        nums = [str(n) for n in range(q.scale_min, q.scale_max + 1)]
        reps = [v for v in nums if v in mentioned]
        reps += [v for v in nums if v not in mentioned][:1]
        out = [int(v) for v in reps]
        if q.scale_na_value:
            out.append(q.scale_na_value)
    else:  # short_text / long_text: only answered vs blank matters
        out = [EXAMPLE_TEXT]
    if not q.required:
        out.append(SKIP)
    return out, complete


def readable_answer(q: QuestionSchema, ans: Any) -> str:
    if ans is SKIP:
        return "(left blank)"
    if isinstance(ans, dict):
        vals = ans.get("values") if "values" in ans else [ans.get("value")]
    elif isinstance(ans, list):
        vals = ans
    else:
        vals = [ans]
    return ", ".join(_label(q, str(v)) for v in vals)


def default_answer(q: QuestionSchema) -> Any:
    """A simple valid answer, used to fill required questions that don't affect the question under test."""
    if q.type == "single_choice":
        return q.options[0].value if q.options else {"value": "__other__", "other_text": EXAMPLE_TEXT}
    if q.type == "multi_choice":
        need = max(q.min_select or 1, 1)
        plain = [o.value for o in q.options if not o.exclusive]
        return plain[:need] if len(plain) >= need else [q.options[0].value]
    if q.type == "scale":
        return q.scale_min
    return EXAMPLE_TEXT


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _dependencies(q: QuestionSchema, by_id: dict[str, QuestionSchema]) -> set[str]:
    deps: set[str] = set()
    stack = [q]
    while stack:
        cur = stack.pop()
        for leaf in _leaves(cur.show_if):
            ref = leaf.question_id or ""
            if ref in by_id and ref not in deps:
                deps.add(ref)
                stack.append(by_id[ref])
    return deps


class _Search:
    def __init__(self, questions: list[QuestionSchema]):
        self.questions = questions
        self.by_id = {q.id: q for q in questions}
        mentioned = _mentioned_values(questions)
        self.classes: dict[str, list[Any]] = {}
        self.complete = True
        for q in questions:
            cls, ok = answer_classes(q, mentioned.get(q.id, set()))
            self.classes[q.id] = cls
            self.complete &= ok

    def explore(self, target: QuestionSchema, forced_skip: str | None = None) -> dict[str, Any]:
        """
        Walk every combination of answer classes for the target's dependencies, in survey order.
        Hidden dependencies have no answer, so they don't branch the search.
        """
        dep_ids = _dependencies(target, self.by_id)
        order = [q for q in self.questions if q.id in dep_ids]
        found_shown: dict[str, Any] | None = None
        found_hidden = False
        leaves = 0
        exhaustive = self.complete

        def walk(i: int, raw: dict[str, Any], visible_answers: dict[str, Any]) -> bool:
            nonlocal found_shown, found_hidden, leaves, exhaustive
            if i == len(order):
                leaves += 1
                if evaluate_condition(target.show_if, visible_answers):
                    if found_shown is None:
                        found_shown = dict(raw)
                else:
                    found_hidden = True
                if leaves >= SEARCH_BUDGET:
                    exhaustive = False
                    return True
                # Stop early once both outcomes are known
                return found_shown is not None and found_hidden
            q = order[i]
            if not evaluate_condition(q.show_if, visible_answers):
                return walk(i + 1, raw, visible_answers)
            options = [SKIP] if q.id == forced_skip else self.classes[q.id]
            if q.id == forced_skip and q.required:
                options = []  # a visible required question can't be skipped; this path is impossible
            for ans in options:
                raw[q.id] = ans
                if ans is SKIP:
                    stop = walk(i + 1, raw, visible_answers)
                else:
                    visible_answers[q.id] = ans
                    stop = walk(i + 1, raw, visible_answers)
                    del visible_answers[q.id]
                del raw[q.id]
                if stop:
                    return True
            return False

        walk(0, {}, {})
        return {"shown_example": found_shown, "can_be_hidden": found_hidden, "exhaustive": exhaustive}

    def full_submission(self, partial: dict[str, Any]) -> dict[str, Any]:
        """Extend the dependency answers with defaults for every other visible required question."""
        out: dict[str, Any] = {}
        visible_answers: dict[str, Any] = {}
        for q in self.questions:
            if not evaluate_condition(q.show_if, visible_answers):
                continue
            if q.id in partial:
                ans = partial[q.id]
            elif q.required:
                ans = default_answer(q)
            else:
                continue
            if ans is SKIP:
                continue
            out[q.id] = ans
            visible_answers[q.id] = ans
        return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def check_survey(questions: list[QuestionSchema]) -> dict[str, Any]:
    search = _Search(questions)
    by_id = search.by_id
    report_questions: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    all_exhaustive = True

    for idx, q in enumerate(questions, start=1):
        entry: dict[str, Any] = {
            "id": q.id,
            "number": idx,
            "title": q.title,
            "type": q.type,
            "required": q.required,
            "conditional": q.show_if is not None,
            "shown_when": describe_condition(q.show_if, by_id),
            "shown_when_parts": top_level_parts(q.show_if, by_id),
            "reachable": True,
            "always_shown": q.show_if is None,
            "hidden_if_skipped": [],
            "example_path": {},
            "example_readable": [],
            "example_submission": None,
            "visible_in_example": [],
            "server_accepts_example": None,
            "exhaustive": True,
            "issues": [],
        }

        def add(level: str, message: str) -> None:
            item = {"level": level, "question_id": q.id, "message": message}
            entry["issues"].append(item)
            issues.append(item)

        result = search.explore(q)
        entry["exhaustive"] = result["exhaustive"]
        all_exhaustive &= result["exhaustive"]

        if q.show_if is not None:
            entry["reachable"] = result["shown_example"] is not None
            entry["always_shown"] = not result["can_be_hidden"]
            if not entry["reachable"]:
                add("error", "No combination of earlier answers shows this question. Nobody will ever see it.")
            elif entry["always_shown"]:
                add("warning", "The rule never hides this question, so it does nothing. Check it says what you meant.")

        example = result["shown_example"] if result["shown_example"] is not None else ({} if q.show_if is None else None)
        if example is not None:
            entry["example_path"] = {k: v for k, v in example.items() if v is not SKIP}
            entry["example_readable"] = [
                {"id": k, "title": by_id[k].title, "answer": readable_answer(by_id[k], example.get(k))}
                for k in [x.id for x in questions if x.id in example]
            ]
            submission = search.full_submission(example)
            entry["example_submission"] = submission
            vis = compute_visibility_map(questions, submission)
            entry["visible_in_example"] = [qid for qid, shown in vis.items() if shown]
            _, errors = validate_and_normalize_answers(questions, submission)
            entry["server_accepts_example"] = not errors and vis.get(q.id, False)
            if not entry["server_accepts_example"]:
                add("error", f"Internal check failed: the example path was rejected or hid the question ({'; '.join(errors)[:300]}).")

        if q.show_if is not None and entry["reachable"]:
            for dep_id in [d.id for d in questions if d.id in _dependencies(q, by_id)]:
                dep = by_id[dep_id]
                if dep.required:
                    continue
                if search.explore(q, forced_skip=dep_id)["shown_example"] is None:
                    entry["hidden_if_skipped"].append({"id": dep.id, "title": dep.title})
            # Skipping a single-answer gate ("ADHD status?") hiding its follow-ups is expected.
            # A checklist ("which of these have you used?") that people often leave blank silently
            # blocking a rule with "includes any of …" is the classic trap, so that is a warning.
            for d in entry["hidden_if_skipped"]:
                d["expected"] = by_id[d["id"]].type != "multi_choice"
            surprising = [d for d in entry["hidden_if_skipped"] if not d["expected"]]
            expected = [d for d in entry["hidden_if_skipped"] if d["expected"]]
            if surprising:
                names = ", ".join(f"“{_short(d['title'], 60)}”" for d in surprising)
                add(
                    "warning",
                    f"Anyone who leaves {names} blank (optional) can never see this question, even if every "
                    "other answer fits. Make that question required, or change this rule so a blank answer "
                    "doesn't block it (e.g. “does not include ‘None of these’” instead of “includes any of …”).",
                )
            if expected:
                names = ", ".join(f"“{_short(d['title'], 60)}”" for d in expected)
                add("info", f"People who skip {names} won't see this follow-up (usually intended).")

            n_conditions = sum(1 for _ in _leaves(q.show_if))
            if n_conditions >= 3:
                add("info", f"This rule combines {n_conditions} conditions, so it may be seen by few people. Check it isn't stricter than you meant.")

        if not entry["exhaustive"]:
            add("info", "The survey is too large to search completely for this question; results come from a partial search.")
        report_questions.append(entry)

    counts = {lvl: sum(1 for i in issues if i["level"] == lvl) for lvl in ("error", "warning", "info")}
    return {
        "ok": counts["error"] == 0,
        "exhaustive": all_exhaustive,
        "summary": {
            "questions": len(questions),
            "conditional": sum(1 for q in questions if q.show_if is not None),
            "errors": counts["error"],
            "warnings": counts["warning"],
            "info": counts["info"],
        },
        "issues": issues,
        "questions": report_questions,
    }


def format_report(report: dict[str, Any], title: str = "") -> str:
    lines = []
    s = report["summary"]
    head = f"Logic check{': ' + title if title else ''}"
    lines.append(head)
    lines.append("=" * len(head))
    lines.append(
        f"{s['questions']} questions, {s['conditional']} conditional · "
        f"{s['errors']} errors, {s['warnings']} warnings, {s['info']} notes · "
        f"{'exhaustive (every answer combination checked)' if report['exhaustive'] else 'PARTIAL search'}"
    )
    for q in report["questions"]:
        if not q["conditional"] and not q["issues"]:
            continue
        mark = "✗" if any(i["level"] == "error" for i in q["issues"]) else "!" if any(i["level"] == "warning" for i in q["issues"]) else "✓"
        lines.append("")
        lines.append(f"{mark} Q{q['number']} {q['id']}: {_short(q['title'], 90)}")
        if q["conditional"]:
            lines.append("    Shown only if:")
            for part in q["shown_when_parts"]:
                lines.append(f"      • {part}")
        if q["conditional"] and q["example_readable"]:
            lines.append("    Example answers that show it:")
            for ex in q["example_readable"]:
                lines.append(f"      - {_short(ex['title'], 60)} → {ex['answer']}")
        for issue in q["issues"]:
            lines.append(f"    [{issue['level'].upper()}] {issue['message']}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    from app.schemas import SurveyCreate

    if len(argv) < 2:
        print("usage: python -m app.logic_check surveys/<file>.json [...]", file=sys.stderr)
        return 2
    worst = 0
    for path in argv[1:]:
        with open(path, encoding="utf-8") as f:
            survey = SurveyCreate.model_validate(json.load(f))
        report = check_survey(survey.questions)
        print(format_report(report, f"{survey.slug} ({path})"))
        print()
        if not report["ok"]:
            worst = 1
    return worst


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
