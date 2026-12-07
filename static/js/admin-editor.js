// Owner dashboard: create / edit / fork surveys, including the pre-survey review
// settings and share button. Form inputs write straight into `state.data` via
// data-path attributes; only structural changes (add/move/remove/type) re-render.
(function () {
  const { esc, toast } = window.PP;

  const QTYPES = [
    ["single_choice", "Single choice"],
    ["multi_choice", "Multiple choice"],
    ["scale", "Rating scale"],
    ["short_text", "Short text"],
    ["long_text", "Long text"],
  ];
  const ROLE_FLAGS = ["neutral", "unsure", "not_applicable", "declined", "none"];
  const COMMON_Q_KEYS = ["id", "title", "help_text", "required", "private", "explainer_title", "explainer_body", "show_if"];

  let ctx = null;
  let state = null; // { mode: "new"|"edit", slug, data, locked, responseCount, raw: false, rawText, jsonErrors: Set }

  // ── helpers ──────────────────────────────────────────────────────────
  function getPath(obj, path) {
    return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
  }
  function setPath(obj, path, value) {
    const keys = path.split(".");
    const last = keys.pop();
    const target = keys.reduce((o, k) => o[k], obj);
    target[last] = value;
  }
  function slugify(label) {
    return (
      label
        .toLowerCase()
        .normalize("NFKD")
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "")
        .slice(0, 64) || "option"
    );
  }

  function optionsToText(options) {
    return (options || [])
      .map((o) => {
        const flags = [];
        if (o.exclusive) flags.push("exclusive");
        if (o.semantic_role && o.semantic_role !== "substantive") flags.push(o.semantic_role);
        return [o.value, o.label].concat(flags.length ? [flags.join(",")] : []).join(" | ");
      })
      .join("\n");
  }

  // "value | label | flags" per line; a bare line is a label and gets a generated value.
  function textToOptions(text, prev) {
    const byVal = Object.fromEntries((prev || []).map((o) => [o.value, o]));
    return text
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean)
      .map((line) => {
        const parts = line.split("|").map((p) => p.trim());
        const label = parts.length > 1 ? parts[1] || parts[0] : parts[0];
        const value = parts.length > 1 ? parts[0] || slugify(label) : slugify(label);
        const flags = (parts[2] || "").split(",").map((f) => f.trim()).filter(Boolean);
        const opt = { value, label };
        if (byVal[value] && byVal[value].description) opt.description = byVal[value].description;
        if (flags.includes("exclusive")) opt.exclusive = true;
        const role = flags.find((f) => ROLE_FLAGS.includes(f));
        if (role) opt.semantic_role = role;
        return opt;
      });
  }

  function defaultsForType(type) {
    if (type === "single_choice" || type === "multi_choice") {
      return { options: [{ value: "option_1", label: "Option 1" }, { value: "option_2", label: "Option 2" }], allow_other: false };
    }
    if (type === "scale") return { scale_min: 1, scale_max: 5, scale_min_label: "Not at all", scale_max_label: "Very much" };
    return { max_length: type === "short_text" ? 300 : 1500 };
  }

  function nextQuestionId(list, prefix) {
    const ids = new Set(list.map((q) => q.id));
    let n = list.length + 1;
    while (ids.has(`${prefix}${n}`)) n += 1;
    return `${prefix}${n}`;
  }

  function formatError(data) {
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail
        .slice(0, 6)
        .map((d) => `${(d.loc || []).filter((x) => x !== "body").join(".")}: ${String(d.msg || "").replace(/^Value error, /, "")}`)
        .join("\n");
    }
    return (data.detail && data.detail.message) || "Save failed.";
  }

  // ── field builders ───────────────────────────────────────────────────
  function inputField(path, label, { kind = "str", type = "text", textarea = false, rows = 2, span = false, placeholder = "", disabled = false, hint = "" } = {}) {
    const raw = getPath(state.data, path);
    const value = kind === "lines" ? (raw || []).join("\n") : raw == null ? "" : raw;
    const common = `data-path="${esc(path)}" data-kind="${kind}" ${disabled ? "disabled" : ""} placeholder="${esc(placeholder)}"`;
    const control = textarea
      ? `<textarea class="textarea" rows="${rows}" ${common}>${esc(value)}</textarea>`
      : `<input class="input" type="${type}" value="${esc(value)}" ${common} />`;
    return `
      <div class="field-group ${span ? "ed-span" : ""}">
        <label class="field-label">${esc(label)}</label>
        ${control}
        ${hint ? `<div class="subtle" style="font-size:0.8rem;margin-top:0.25rem;">${hint}</div>` : ""}
      </div>`;
  }

  function checkField(path, label, disabled) {
    return `
      <label class="ed-check">
        <input type="checkbox" data-path="${esc(path)}" data-kind="bool" ${getPath(state.data, path) ? "checked" : ""} ${disabled ? "disabled" : ""} />
        <span>${esc(label)}</span>
      </label>`;
  }

  function selectField(path, label, choices, { disabled = false, rerender = false } = {}) {
    const cur = getPath(state.data, path);
    return `
      <div class="field-group">
        <label class="field-label">${esc(label)}</label>
        <select class="select" data-path="${esc(path)}" data-kind="str" ${rerender ? "data-rerender" : ""} ${disabled ? "disabled" : ""}>
          ${choices.map(([v, l]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(l)}</option>`).join("")}
        </select>
      </div>`;
  }

  function questionHtml(q, i, base, total, locked) {
    const p = `${base}.${i}`;
    const dis = locked;
    let typeFields = "";
    if (q.type === "single_choice" || q.type === "multi_choice") {
      typeFields = `
        <div class="field-group ed-span">
          <label class="field-label">Answer options, one per line</label>
          <textarea class="textarea" rows="${Math.min(10, Math.max(3, (q.options || []).length + 1))}" data-path="${esc(p)}" data-kind="opts" ${dis ? "disabled" : ""}>${esc(optionsToText(q.options))}</textarea>
          <div class="subtle" style="font-size:0.8rem;margin-top:0.25rem;">Write <code>value | label</code>, or just a label. An optional third part can be <code>exclusive</code>, <code>none</code>, <code>declined</code>, <code>unsure</code>, <code>neutral</code> or <code>not_applicable</code>, comma-separated.</div>
        </div>
        ${checkField(`${p}.allow_other`, 'Add "Something else (please specify)"', dis)}
        ${q.type === "multi_choice" ? inputField(`${p}.max_select`, "Max selections (blank = no limit)", { kind: "num", type: "number", disabled: dis }) : ""}`;
    } else if (q.type === "scale") {
      typeFields = `
        ${inputField(`${p}.scale_min`, "Lowest number", { kind: "num", type: "number", disabled: dis })}
        ${inputField(`${p}.scale_max`, "Highest number", { kind: "num", type: "number", disabled: dis })}
        ${inputField(`${p}.scale_min_label`, "Label for lowest", { kind: "nullable", disabled: dis })}
        ${inputField(`${p}.scale_max_label`, "Label for highest", { kind: "nullable", disabled: dis })}
        ${inputField(`${p}.scale_mid_label`, "Label for middle (optional)", { kind: "nullable", disabled: dis })}
        ${inputField(`${p}.scale_na_label`, 'Separate "not applicable" button label (optional)', { kind: "nullable", disabled: dis, placeholder: "e.g. I haven't formed an opinion" })}
        ${inputField(`${p}.scale_na_value`, "…and its stored value", { kind: "nullable", disabled: dis, placeholder: "e.g. no_opinion" })}`;
    } else {
      typeFields = `
        ${inputField(`${p}.placeholder`, "Placeholder text (optional)", { kind: "nullable", disabled: dis })}
        ${inputField(`${p}.max_length`, "Max characters", { kind: "num", type: "number", disabled: dis })}`;
    }
    const btn = (action, label, title, off) =>
      `<button type="button" class="btn btn-secondary btn-sm" data-q-action="${action}" data-q-base="${esc(base)}" data-q-idx="${i}" title="${esc(title)}" ${dis || off ? "disabled" : ""}>${label}</button>`;
    return `
      <div class="ed-q">
        <div class="ed-q-head">
          <strong>#${i + 1} · <code>${esc(q.id)}</code>${q.show_if ? ' <span class="badge">conditional</span>' : ""}</strong>
          <div class="btn-row" style="margin:0;gap:0.3rem;">
            ${btn("up", "↑", "Move up", i === 0)}
            ${btn("down", "↓", "Move down", i === total - 1)}
            ${btn("dup", "Duplicate", "Duplicate", false)}
            ${btn("del", "Delete", "Delete question", total <= (base === "questions" ? 1 : 0))}
          </div>
        </div>
        <div class="ed-grid">
          ${inputField(`${p}.title`, "Question", { textarea: true, span: true, disabled: dis })}
          ${inputField(`${p}.id`, "Stable ID (used in data exports)", { disabled: dis })}
          ${selectField(`${p}.type`, "Type", QTYPES, { disabled: dis, rerender: true })}
          ${inputField(`${p}.help_text`, "Help text (optional)", { kind: "nullable", textarea: true, span: true, disabled: dis })}
          <div>${checkField(`${p}.required`, "Required", dis)}</div>
          <div>${checkField(`${p}.private`, "Private (never in public results)", dis)}</div>
          ${typeFields}
          <details class="explainer ed-span">
            <summary>More: explainer and branching</summary>
            <div class="explainer-body ed-grid">
              ${inputField(`${p}.explainer_title`, "Explainer link text", { kind: "nullable", disabled: dis })}
              ${inputField(`${p}.explainer_body`, "Explainer body", { kind: "nullable", textarea: true, disabled: dis })}
              ${inputField(`${p}.show_if`, "Show only if (JSON condition, blank = always)", {
                kind: "json",
                textarea: true,
                rows: 3,
                span: true,
                disabled: dis,
                placeholder: '{"question_id": "q1", "operator": "equals", "values": ["yes"]}',
                hint: "Operators: equals, not_equals, in, not_in, answered, not_answered, plus all / any lists. May only reference earlier questions.",
              })}
            </div>
          </details>
        </div>
      </div>`;
  }

  function questionListHtml(base, locked) {
    const list = getPath(state.data, base) || [];
    return `
      ${list.map((q, i) => questionHtml(q, i, base, list.length, locked)).join("")}
      <button type="button" class="btn btn-secondary btn-sm" data-q-action="add" data-q-base="${esc(base)}" ${locked ? "disabled" : ""}>+ Add question</button>`;
  }

  // ── render ───────────────────────────────────────────────────────────
  function html() {
    if (!state) {
      return `<div class="card muted">Pick a survey from the Surveys tab and click <strong>Edit</strong>, or start a <strong>New survey</strong>.</div>`;
    }
    const d = state.data;
    const isNew = state.mode === "new";
    const head = `
      <div class="card">
        <div class="badge-row">
          <span class="badge badge-accent">${isNew ? "New survey" : "Editing"}</span>
          ${isNew ? "" : `<span class="badge badge-${esc(d.status)}">${esc(d.status)}</span>`}
          ${d.forked_from ? `<span class="badge">forked from /${esc(d.forked_from)}</span>` : ""}
          ${state.locked ? `<span class="badge badge-closed">Questions locked: live responses</span>` : ""}
          ${!isNew && !state.locked && state.pilotCount ? `<span class="badge">${state.pilotCount} pilot response(s)</span>` : ""}
          ${isNew ? "" : `<span class="badge">v${esc(d.schema_version)}</span>`}
        </div>
        <h2>${esc(d.title || "Untitled survey")}</h2>
        ${state.locked ? `<div class="notice notice-warn"><span>🔒</span><div>This survey has live responses, so its questions can't change (otherwise old and new answers wouldn't be comparable). You can still edit the texts below, the review settings and the share button. To change questions, <button type="button" class="btn btn-secondary btn-sm" data-ed="fork">fork it into a new draft</button>.</div></div>` : ""}
        ${!isNew && !state.locked && state.pilotCount ? `<div class="notice notice-info"><span>🧪</span><div>This survey has ${state.pilotCount} pilot (test-run) response(s). You can still change the questions: that's what a pilot is for. If you do, the survey gets a new version number, so each pilot answer stays linked to the wording it saw. Every save is kept in <button type="button" class="btn btn-secondary btn-sm" data-ed="history">History</button>, so you can always go back. Questions lock once the first <em>live</em> response arrives.</div></div>` : ""}
        <div class="btn-row">
          <button type="button" class="btn btn-primary" data-ed="save">${isNew ? "Create survey" : "Save changes"}</button>
          <button type="button" class="btn btn-secondary" data-ed="logic" title="Check who sees each question, using the unsaved questions">Check logic</button>
          <button type="button" class="btn btn-secondary" data-ed="raw">${state.raw ? "Back to form editor" : "Edit raw JSON"}</button>
          ${isNew ? "" : `<button type="button" class="btn btn-secondary" data-ed="history" title="Every saved version; restore any of them">History</button>`}
          ${isNew ? "" : `<a class="btn btn-secondary" href="${esc(window.PP.url(`/s/${encodeURIComponent(state.slug)}`))}" target="_blank">Open survey</a>`}
          ${isNew ? "" : `<a class="btn btn-secondary" href="${esc(window.PP.url(`/s/${encodeURIComponent(state.slug)}/feedback`))}" target="_blank">Open review page</a>`}
        </div>
        <div id="ed-error" class="notice notice-danger" role="alert" style="display:none;white-space:pre-wrap;"></div>
      </div>`;

    if (state.raw) {
      return `${head}
        <div class="card">
          <p class="muted">The complete survey definition, including translations. It's checked when you save.</p>
          <textarea id="ed-raw" class="textarea ed-json" spellcheck="false">${esc(state.rawText)}</textarea>
        </div>`;
    }

    return `${head}
      <div class="card ed-section">
        <h2>Basics</h2>
        <div class="ed-grid">
          ${inputField("title", "Title", { span: true })}
          ${inputField("slug", "URL slug (/s/…)", { disabled: !isNew, placeholder: "my-new-survey", hint: isNew ? "Lowercase letters, numbers and hyphens. Can't be changed later." : "" })}
          ${selectField("status", "Status", [["draft", "Draft (only the review page is public)"], ["open", "Open (collecting responses)"], ["closed", "Closed"]])}
          ${inputField("schema_version", "Questionnaire version")}
          ${selectField("dataset_mode", "Dataset", [["pilot", "Pilot"], ["live", "Live"]])}
          ${inputField("description", "Short description (survey list)", { textarea: true, span: true })}
          ${inputField("disclaimer", "Disclaimer (optional)", { span: true })}
        </div>
      </div>

      <div class="card ed-section">
        <h2>Pre-survey review (feedback mode)</h2>
        <p class="muted">An anonymous page at <code>/s/${esc(d.slug || "…")}/feedback</code>. Reviewers see each question beside a quick "is this a good question?" panel, then answer the whole-survey questions below and can suggest questions of their own. It works while the survey is still a draft.</p>
        ${checkField("feedback.enabled", "Review page is open")}
        <div class="ed-grid">
          ${inputField("feedback.origin_story", "Why this survey exists: the original curiosity, in your own words", { textarea: true, rows: 4, span: true, placeholder: "I kept noticing… and wondered whether…" })}
          ${inputField("feedback.research_question", "The question the survey is trying to answer", { textarea: true, span: true, hint: "Shown at the top while people review, so they can judge each question against it." })}
          ${inputField("feedback.reviewer_note", "Note to reviewers (optional)", { textarea: true, span: true, placeholder: "What kind of feedback is most useful right now?" })}
        </div>
        ${checkField("feedback.allow_proposals", "Let reviewers propose new questions")}
        <h3 style="margin-top:1rem;">Whole-survey review questions</h3>
        <p class="subtle">Asked once at the end of the review. These use the same question types as the survey.</p>
        ${questionListHtml("feedback.overall_questions", false)}
      </div>

      <div class="card ed-section">
        <h2>Share button &amp; early results</h2>
        <p class="muted">Shows a "Know someone who fits?" card after someone finishes, plus a small share button on the intro. Shared links are tagged <code>?source=share-&lt;where the sharer came from&gt;</code>. They carry no per-person ID.</p>
        ${checkField("share.enabled", "Show share button")}
        <div class="ed-grid">
          ${inputField("share.target_group", "Who is the survey trying to reach?", { textarea: true, span: true, placeholder: "e.g. Programmers with ADHD, or anyone who codes and has opinions about AI tools" })}
          ${inputField("share.message", "Prefilled share text", { span: true })}
        </div>
        <h3 style="margin-top:1rem;">Early results by email</h3>
        <p class="muted">Offers "Email me the results" on the thank-you screen. Emails go into a separate list that isn't connected to anyone's answers (no response ID, only the date). You'll find the list under <strong>Early-results list</strong> on the Surveys tab. If you turn this on, update the privacy facts on the front page to mention it.</p>
        ${checkField("share.results_signup", "Offer early results by email")}
      </div>

      <div class="card ed-section">
        <h2>Front page</h2>
        <div class="ed-grid">
          ${inputField("front_page.subtitle", "Subtitle", { span: true })}
          ${inputField("front_page.intro", "Intro", { textarea: true, rows: 3, span: true })}
          ${inputField("front_page.intended_audience", "Who it's for", { textarea: true })}
          ${inputField("front_page.time_estimate", "Time estimate")}
          ${inputField("front_page.what_is_collected", "What is collected", { textarea: true })}
          ${inputField("front_page.who_can_see", "Who can see it", { textarea: true })}
          ${inputField("front_page.privacy_facts", "Privacy facts, one per line", { kind: "lines", textarea: true, rows: 3, span: true })}
          ${inputField("front_page.start_button_label", "Start button label")}
        </div>
      </div>

      <div class="card ed-section">
        <h2>Questions (${(d.questions || []).length})</h2>
        ${Object.keys(d.translations || {}).length ? `<p class="subtle">Translations (${esc(Object.keys(d.translations).map((k) => `${k}: ${d.translations[k].status}`).join(", "))}) are edited in raw JSON. A <em>published</em> translation must cover every question. Forks start with translations as drafts, so you can change questions first and re-publish translations afterwards.</p>` : ""}
        ${questionListHtml("questions", state.locked)}
      </div>

      <div class="card">
        <div class="btn-row" style="margin-top:0;">
          <button type="button" class="btn btn-primary" data-ed="save">${isNew ? "Create survey" : "Save changes"}</button>
        </div>
      </div>`;
  }

  // ── events ───────────────────────────────────────────────────────────
  function readInput(el) {
    const kind = el.dataset.kind;
    const path = el.dataset.path;
    if (kind === "bool") return setPath(state.data, path, el.checked);
    if (kind === "num") {
      const v = el.value.trim();
      return setPath(state.data, path, v === "" ? null : Number(v));
    }
    if (kind === "nullable") return setPath(state.data, path, el.value.trim() ? el.value : null);
    if (kind === "lines") return setPath(state.data, path, el.value.split("\n").map((l) => l.trim()).filter(Boolean));
    if (kind === "opts") {
      const q = getPath(state.data, path);
      q.options = textToOptions(el.value, q.options);
      return;
    }
    if (kind === "json") {
      const txt = el.value.trim();
      try {
        setPath(state.data, path, txt ? JSON.parse(txt) : null);
        state.jsonErrors.delete(path);
        el.style.borderColor = "";
      } catch (_) {
        state.jsonErrors.add(path);
        el.style.borderColor = "var(--danger)";
      }
      return;
    }
    setPath(state.data, path, el.value);
  }

  function onQuestionAction(btn) {
    const base = btn.dataset.qBase;
    const list = getPath(state.data, base);
    const i = Number(btn.dataset.qIdx);
    const action = btn.dataset.qAction;
    if (action === "add") {
      const prefix = base === "questions" ? "q" : "fb_q";
      list.push({ id: nextQuestionId(list, prefix), type: "single_choice", title: "", required: false, private: false, ...defaultsForType("single_choice") });
    } else if (action === "del") {
      if (!confirm(`Delete question "${list[i].id}"?`)) return;
      list.splice(i, 1);
    } else if (action === "dup") {
      const copy = JSON.parse(JSON.stringify(list[i]));
      copy.id = nextQuestionId(list, `${list[i].id}_copy`);
      list.splice(i + 1, 0, copy);
    } else if (action === "up" || action === "down") {
      const j = action === "up" ? i - 1 : i + 1;
      [list[i], list[j]] = [list[j], list[i]];
    }
    ctx.rerender();
  }

  function onTypeChange(path) {
    // path like "questions.3.type": rebuild the question with only fields that make sense for the new type
    const qPath = path.replace(/\.type$/, "");
    const q = getPath(state.data, qPath);
    const kept = Object.fromEntries(COMMON_Q_KEYS.filter((k) => q[k] !== undefined).map((k) => [k, q[k]]));
    setPath(state.data, qPath, { ...kept, type: q.type, ...defaultsForType(q.type) });
    ctx.rerender();
  }

  function wire(container) {
    if (!state) return;
    container.querySelectorAll("[data-path]").forEach((el) => {
      const evt = el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input";
      el.addEventListener(evt, () => {
        readInput(el);
        if (el.hasAttribute("data-rerender")) onTypeChange(el.dataset.path);
      });
    });
    container.querySelectorAll("[data-q-action]").forEach((b) => b.addEventListener("click", () => onQuestionAction(b)));
    container.querySelectorAll('[data-ed="save"]').forEach((b) => b.addEventListener("click", save));
    container.querySelector('[data-ed="fork"]')?.addEventListener("click", () => ctx.fork(state.slug));
    container.querySelectorAll('[data-ed="history"]').forEach((b) => b.addEventListener("click", () => ctx.openHistory(state.slug)));
    container.querySelector('[data-ed="raw"]')?.addEventListener("click", toggleRaw);
    container.querySelector('[data-ed="logic"]')?.addEventListener("click", () => {
      if (state.raw) {
        try {
          state.data = JSON.parse(state.rawText);
        } catch (err) {
          return showError(`That JSON doesn't parse: ${err.message}`);
        }
      }
      window.PPAdminLogic.checkDraft(state.data.title, state.data.questions || []);
    });
    container.querySelector("#ed-raw")?.addEventListener("input", (e) => (state.rawText = e.target.value));
  }

  function showError(msg) {
    const el = document.getElementById("ed-error");
    if (!el) return toast(msg);
    el.textContent = msg;
    el.style.display = msg ? "flex" : "none";
    if (msg) el.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function toggleRaw() {
    if (state.raw) {
      try {
        state.data = JSON.parse(state.rawText);
      } catch (err) {
        return showError(`That JSON doesn't parse: ${err.message}`);
      }
      state.raw = false;
    } else {
      state.rawText = JSON.stringify(state.data, null, 2);
      state.raw = true;
    }
    ctx.rerender();
  }

  async function save() {
    showError("");
    if (state.raw) {
      try {
        state.data = JSON.parse(state.rawText);
      } catch (err) {
        return showError(`That JSON doesn't parse: ${err.message}`);
      }
    }
    if (state.jsonErrors.size) return showError(`Fix the branching JSON in: ${[...state.jsonErrors].join(", ")}`);

    const isNew = state.mode === "new";
    let body = { ...state.data };
    if (!isNew) {
      // Send only the sections that changed: smaller requests, and unchanged
      // questions never trip the "locked after responses" check.
      body = Object.fromEntries(
        Object.entries(body).filter(
          ([k, v]) => k !== "slug" && k !== "forked_from" && JSON.stringify(v) !== JSON.stringify(state.original[k])
        )
      );
      if (!Object.keys(body).length) return toast("No changes to save");
    }
    const res = await ctx.api(isNew ? "/api/surveys" : `/api/surveys/${encodeURIComponent(state.slug)}`, {
      method: isNew ? "POST" : "PUT",
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) return showError(formatError(data));
    if (data.version_bumped) {
      toast(`Questions changed after pilot responses: version ${data.version_bumped.from} → ${data.version_bumped.to}`);
    }
    if (data.translation_warning) {
      const tw = data.translation_warning;
      alert(
        `Saved. Heads-up: the ${tw.locales.join(", ")} translation(s) still show the OLD wording of: ${tw.question_ids.join(", ")}.\n\n` +
        `Update them under "translations" in raw JSON (or ask an AI agent to), or set those translations' status to "draft" so only the updated language is offered.`
      );
    }
    const logic = await window.PPAdminLogic.quickCounts(data.slug);
    if (logic && (logic.errors || logic.warnings)) {
      toast(`${isNew ? "Created" : "Saved"}, but the logic check found ${logic.errors} problem(s) and ${logic.warnings} warning(s). See Logic check.`);
    } else {
      toast(isNew ? "Survey created" : "Saved");
    }
    await ctx.refreshSurveys();
    await open(data.slug);
  }

  async function open(slug) {
    if (!slug) {
      const res = await ctx.api("/api/admin/survey-template");
      const tpl = await res.json();
      state = { mode: "new", slug: null, data: tpl, locked: false, responseCount: 0, raw: false, rawText: "", jsonErrors: new Set() };
    } else {
      const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}`);
      if (!res.ok) return toast("Could not load survey");
      const full = await res.json();
      const keep = [
        "slug", "title", "description", "disclaimer", "schema_version", "dataset_mode", "status", "default_locale",
        "front_page", "results_status_message", "expected_update_date", "min_responses_for_review",
        "small_group_threshold", "max_per_ip_hash", "allow_agent_submissions", "default_crosstab_row",
        "default_crosstab_col", "questions", "translations", "feedback", "share", "forked_from",
      ];
      state = {
        mode: "edit",
        slug,
        data: Object.fromEntries(keep.map((k) => [k, full[k]])),
        original: JSON.parse(JSON.stringify(Object.fromEntries(keep.map((k) => [k, full[k]])))),
        locked: full.questions_locked,
        responseCount: full.response_count,
        pilotCount: full.pilot_response_count,
        raw: false,
        rawText: "",
        jsonErrors: new Set(),
      };
    }
    ctx.setTab("editor");
  }

  window.PPAdminEditor = {
    init(c) {
      ctx = c;
    },
    open,
    html,
    wire,
  };
})();
