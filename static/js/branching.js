// Branching (show_if) evaluation for the browser: an exact mirror of app/branching.py.
// tests/test_branching_parity.py runs thousands of generated cases through both
// implementations under Node and fails if they ever disagree.
(function (root) {
  function extractValues(val) {
    if (val === undefined || val === null || val === "") return [];
    const keep = (x) => x !== undefined && x !== null && String(x) !== "";
    if (Array.isArray(val)) return [...new Set(val.filter(keep).map(String))];
    if (typeof val === "object") {
      if (Array.isArray(val.values)) return [...new Set(val.values.filter(keep).map(String))];
      if (keep(val.value)) return [String(val.value)];
      return [];
    }
    return [String(val)];
  }

  function evaluateCondition(cond, ansMap) {
    if (!cond) return true;
    if (Array.isArray(cond.all)) return cond.all.every((c) => evaluateCondition(c, ansMap));
    if (Array.isArray(cond.any)) return cond.any.some((c) => evaluateCondition(c, ansMap));

    const dep = extractValues(ansMap[cond.question_id]);
    const targets = new Set((cond.values || []).map(String));
    switch (cond.operator) {
      case "answered":
        return dep.length > 0;
      case "not_answered":
        return dep.length === 0;
      case "equals":
        return dep.length === 1 && targets.has(dep[0]);
      case "not_equals":
        return !(dep.length > 0 && dep.every((x) => targets.has(x)));
      case "in":
        return dep.some((x) => targets.has(x));
      case "not_in":
        return !dep.some((x) => targets.has(x));
      default:
        return true;
    }
  }

  // Visibility of every question in order; answers to hidden questions are ignored downstream.
  function computeVisibility(questions, answers) {
    const visible = {};
    const visibleAnswers = {};
    for (const q of questions) {
      const vis = evaluateCondition(q.show_if, visibleAnswers);
      visible[q.id] = vis;
      if (vis && answers[q.id] !== undefined) visibleAnswers[q.id] = answers[q.id];
    }
    return visible;
  }

  const api = { extractValues, evaluateCondition, computeVisibility };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.PPBranching = api;
})(typeof window !== "undefined" ? window : globalThis);
