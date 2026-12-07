// Owner dashboard: "Logic check": who sees each question, proven by trying every
// combination of earlier answers (app/logic_check.py). Works on a saved survey or on the
// editor's unsaved questions.
(function () {
  const { esc, toast } = window.PP;

  let ctx = null;
  let report = null;
  let label = "";
  let source = null; // { slug } for a saved survey, { draft: true } for unsaved editor state
  let onlyIssues = false;

  async function open(slug) {
    const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/logic-check`);
    if (!res.ok) return toast("Logic check failed");
    report = await res.json();
    label = `${report.title} (/${slug})`;
    source = { slug };
    ctx.setTab("logic");
  }

  async function checkDraft(title, questions) {
    const res = await ctx.api("/api/admin/logic-check", { method: "POST", body: JSON.stringify({ questions }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const d = data.detail;
      return toast(typeof d === "string" ? d : (Array.isArray(d) && d[0] && d[0].msg) || "The questions don't validate yet");
    }
    report = data;
    label = `${title || "Untitled"} (unsaved editor version)`;
    source = { draft: true };
    ctx.setTab("logic");
  }

  // Quick check after saving: returns counts so the editor can mention problems
  async function quickCounts(slug) {
    const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/logic-check`);
    if (!res.ok) return null;
    const r = await res.json();
    return r.summary;
  }

  const LEVEL = {
    error: ["notice-danger", "⛔"],
    warning: ["notice-warn", "⚠️"],
    info: ["notice-info", "ℹ️"],
  };

  function questionCard(q) {
    const worst = q.issues.some((i) => i.level === "error") ? "error" : q.issues.some((i) => i.level === "warning") ? "warning" : null;
    const status = !q.conditional
      ? `<span class="badge">Everyone sees this</span>`
      : !q.reachable
      ? `<span class="badge badge-closed">Nobody can see this</span>`
      : `<span class="badge badge-open">Reachable</span>`;
    const rule = q.conditional
      ? `<div class="logic-rule"><strong>Shown only if</strong><ul>${q.shown_when_parts.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>`
      : "";
    const example = q.conditional && q.example_readable.length
      ? `<details class="logic-example"><summary>Example answers that show it</summary><ul>${q.example_readable
          .map((e) => `<li><span class="subtle">${esc(e.title)}</span><br>→ ${esc(e.answer)}</li>`)
          .join("")}</ul>${q.server_accepts_example ? `<div class="subtle">✓ The server accepts this exact set of answers and shows the question.</div>` : ""}</details>`
      : "";
    const issues = q.issues
      .map((i) => `<div class="notice ${LEVEL[i.level][0]}"><span>${LEVEL[i.level][1]}</span><div>${esc(i.message)}</div></div>`)
      .join("");
    return `
      <div class="card logic-q ${worst ? `logic-${worst}` : ""}">
        <div class="badge-row">
          <span class="badge">Q${q.number}</span>
          ${status}
          ${q.required ? `<span class="badge">required</span>` : `<span class="badge">optional</span>`}
          <span class="subtle" style="font-size:0.8rem;">${esc(q.id)}</span>
        </div>
        <h3>${esc(q.title)}</h3>
        ${rule}${issues}${example}
      </div>`;
  }

  function html() {
    if (!report) {
      return `<div class="card muted">Pick a survey from the Surveys tab and click <strong>Logic check</strong>, or click <strong>Check logic</strong> in the editor to check unsaved changes.</div>`;
    }
    const s = report.summary;
    const verdict = s.errors
      ? `<div class="notice notice-danger"><span>⛔</span><div><strong>${s.errors} problem(s) to fix.</strong> Some questions can never be shown, or an internal check failed.</div></div>`
      : s.warnings
      ? `<div class="notice notice-warn"><span>⚠️</span><div><strong>${s.warnings} warning(s).</strong> Every question can be reached, but some only if people answer questions they're allowed to skip.</div></div>`
      : `<div class="notice notice-success"><span>✅</span><div><strong>Every question can be reached</strong>, and no optional question silently blocks a later one.</div></div>`;
    const qs = onlyIssues ? report.questions.filter((q) => q.issues.length) : report.questions;
    return `
      <div class="card">
        <h2>Logic check: ${esc(label)}</h2>
        ${verdict}
        <p class="subtle">${s.questions} questions, ${s.conditional} with “show only if” rules. ${
          report.exhaustive
            ? "Checked <strong>every combination</strong> of earlier answers that can affect each question (including leaving optional questions blank), so these results are proven, not sampled."
            : "The survey was too large to check every combination; results come from a partial search."
        } Every example was replayed through the server's own answer validator.</p>
        <div class="btn-row">
          <label class="draft-toggle"><input type="checkbox" id="logic-only-issues" ${onlyIssues ? "checked" : ""}/> <span>Only questions with notes</span></label>
          ${source && source.slug ? `<button type="button" class="btn btn-secondary btn-sm" id="logic-rerun">Re-run</button>` : ""}
          ${source && source.slug ? `<a class="btn btn-secondary btn-sm" target="_blank" href="${esc(window.PP.url(`/s/${encodeURIComponent(source.slug)}`))}">Open survey to try a path</a>` : ""}
        </div>
      </div>
      ${qs.map(questionCard).join("") || `<div class="card muted">No notes.</div>`}`;
  }

  function wire(container) {
    container.querySelector("#logic-only-issues")?.addEventListener("change", (e) => {
      onlyIssues = e.target.checked;
      ctx.rerender();
    });
    container.querySelector("#logic-rerun")?.addEventListener("click", () => open(source.slug));
  }

  window.PPAdminLogic = {
    init(c) {
      ctx = c;
    },
    open,
    checkDraft,
    quickCounts,
    html,
    wire,
  };
})();
