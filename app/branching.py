from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ConditionSchema(BaseModel):
    """Declarative branching condition supporting leaf rules, `all`, and `any`."""

    question_id: str | None = Field(default=None, min_length=1, max_length=48)
    operator: Literal["equals", "not_equals", "in", "not_in", "answered", "not_answered"] | None = None
    values: list[str] = Field(default_factory=list, max_length=30)
    all: list["ConditionSchema"] | None = None
    any: list["ConditionSchema"] | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> "ConditionSchema":
        has_all = self.all is not None
        has_any = self.any is not None
        has_leaf = self.question_id is not None

        kind_count = sum([has_all, has_any, has_leaf])
        if kind_count != 1:
            raise ValueError("Condition must specify exactly one of: (question_id+operator), 'all', or 'any'")

        if has_all and len(self.all or []) == 0:
            raise ValueError("'all' condition list cannot be empty")
        if has_any and len(self.any or []) == 0:
            raise ValueError("'any' condition list cannot be empty")
        if has_leaf:
            if not self.operator:
                raise ValueError("Leaf condition requires 'operator'")
            if self.operator in ("equals", "not_equals", "in", "not_in") and not self.values:
                raise ValueError(f"Operator '{self.operator}' requires non-empty 'values'")
        return self


ConditionSchema.model_rebuild()


def extract_answer_values(val: Any) -> set[str]:
    """Normalize a stored/in-progress answer value to a set of string IDs for branching checks."""
    if val is None or val == "":
        return set()
    if isinstance(val, list):
        return {str(x) for x in val if x is not None and str(x) != ""}
    if isinstance(val, dict):
        if "values" in val and isinstance(val["values"], list):
            return {str(x) for x in val["values"] if x is not None and str(x) != ""}
        if val.get("value") is not None and str(val.get("value")) != "":
            return {str(val["value"])}
        return set()
    return {str(val)}


def evaluate_condition(cond: ConditionSchema | None, answers: dict[str, Any]) -> bool:
    """Evaluate a declarative branching condition against current normalized answers."""
    if cond is None:
        return True
    if cond.all is not None:
        return all(evaluate_condition(c, answers) for c in cond.all)
    if cond.any is not None:
        return any(evaluate_condition(c, answers) for c in cond.any)

    assert cond.question_id is not None
    dep_values = extract_answer_values(answers.get(cond.question_id))
    targets = {str(v) for v in cond.values}

    op = cond.operator
    if op == "answered":
        return bool(dep_values)
    if op == "not_answered":
        return not bool(dep_values)
    if op == "equals":
        return bool(dep_values) and len(dep_values) == 1 and dep_values.issubset(targets)
    if op == "not_equals":
        return not (bool(dep_values) and dep_values.issubset(targets))
    if op == "in":
        return bool(dep_values & targets)
    if op == "not_in":
        return not bool(dep_values & targets)
    return True


def _allowed_values_for_question(q: Any) -> set[str] | None:
    """Return the set of valid answer IDs for choice/scale questions, or None for free-text."""
    if q.type in ("single_choice", "multi_choice"):
        allowed = {o.value for o in q.options}
        if q.allow_other:
            allowed.add("__other__")
        return allowed
    if q.type == "scale":
        allowed = {str(n) for n in range(q.scale_min, q.scale_max + 1)}
        if q.scale_na_value:
            allowed.add(q.scale_na_value)
        return allowed
    return None


def validate_condition_references(
    cond: ConditionSchema,
    current_qid: str,
    earlier_questions: dict[str, Any],
) -> None:
    """Ensure conditions refer ONLY to earlier questions and valid answer IDs."""
    if cond.all is not None:
        for child in cond.all:
            validate_condition_references(child, current_qid, earlier_questions)
        return
    if cond.any is not None:
        for child in cond.any:
            validate_condition_references(child, current_qid, earlier_questions)
        return

    assert cond.question_id is not None
    ref_id = cond.question_id
    if ref_id == current_qid:
        raise ValueError(f"Question '{current_qid}' cannot reference itself in show_if")
    if ref_id not in earlier_questions:
        raise ValueError(
            f"Question '{current_qid}' show_if references '{ref_id}', which is not an earlier question"
        )
    ref_q = earlier_questions[ref_id]
    allowed = _allowed_values_for_question(ref_q)
    if allowed is not None and cond.values:
        bad = [v for v in cond.values if v not in allowed]
        if bad:
            raise ValueError(
                f"Question '{current_qid}' show_if references unknown answer ID(s) {bad} for '{ref_id}'"
            )


def validate_branching_rules(questions: list[Any]) -> None:
    """Validate all question branching conditions across an ordered question list."""
    earlier: dict[str, Any] = {}
    for q in questions:
        if q.show_if is not None:
            validate_condition_references(q.show_if, q.id, earlier)
        earlier[q.id] = q


def compute_visibility_map(questions: list[Any], answers: dict[str, Any]) -> dict[str, bool]:
    """Compute visibility of every question in declaration order, ignoring hidden answers."""
    visible_answers: dict[str, Any] = {}
    vis_map: dict[str, bool] = {}
    for q in questions:
        vis = evaluate_condition(q.show_if, visible_answers)
        vis_map[q.id] = vis
        if vis and q.id in answers:
            visible_answers[q.id] = answers[q.id]
    return vis_map


def strip_hidden_answers(questions: list[Any], answers: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of answers containing ONLY keys for questions that are visible."""
    vis_map = compute_visibility_map(questions, answers)
    return {q.id: answers[q.id] for q in questions if vis_map.get(q.id) and q.id in answers}
