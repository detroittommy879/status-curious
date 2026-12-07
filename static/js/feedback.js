// Pre-survey review mode: each question on the left (as participants would see it),
// a quick "is this a good question?" panel on the right, then whole-survey feedback
// and optional proposed questions. Answers typed on the left are never sent.
(async function () {
  const { url, esc, toast, getSlugFromPath } = window.PP;
  const root = document.getElementById("feedback-root");
  const progressCaption = document.getElementById("required-progress");
  const progressFill = document.getElementById("progress-fill");
  const goalStrip = document.getElementById("fb-goal-strip");

  const TAGS = [
    { id: "good", label: "👍 Good as-is" },
    { id: "unclear", label: "🤔 Confusing" },
    { id: "improve", label: "✏️ Could be more useful" },
    { id: "missing_option", label: "🧩 Options don't fit me" },
    { id: "too_personal", label: "🙈 Too personal" },
    { id: "pointless", label: "🗑️ Pointless for the goal" },
  ];
  const MAX_PROPOSALS = 8;
  const PREVIEW_PREFIX = "preview__";

  const slug = getSlugFromPath();
  const recruitmentSource = (new URLSearchParams(window.location.search).get("source") || "").trim().toLowerCase() || null;
  const idempotencyKey =
    window.crypto && typeof window.crypto.randomUUID === "function"
      ? window.crypto.randomUUID()
      : `fb-${Date.now()}-${Math.random().toString(36).slice(2)}`;

  let form = null;
  // { [questionId]: { tags: string[], comment: string } }
  const qFeedback = {};
  let proposalCount = 1;
  let dirty = false;
  let submitting = false;

  window.addEventListener("beforeunload", (e) => {
    if (dirty && !submitting) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  function goalBlockHtml() {
    const q = form.feedback.research_question;
    return q ? `<blockquote class="fb-goal">${esc(q)}</blockquote>` : "";
  }

  // One-line reminder of the goal inside the sticky header while reviewing; tap to expand
  function showGoalStrip(visible) {
    const q = form.feedback.research_question;
    goalStrip.hidden = !(visible && q);
    if (goalStrip.hidden) return;
    goalStrip.innerHTML = `<span class="fb-goal-label">Goal</span> <span>${esc(q)}</span>`;
    goalStrip.title = "Show the whole question";
    goalStrip.classList.remove("expanded");
    goalStrip.setAttribute("aria-expanded", "false");
  }
  goalStrip.addEventListener("click", () => {
    const open = goalStrip.classList.toggle("expanded");
    goalStrip.setAttribute("aria-expanded", open ? "true" : "false");
  });

  function renderIntro() {
    const fb = form.feedback;
    progressCaption.hidden = true;
    showGoalStrip(false);
    root.innerHTML = `
      <section class="card hero-card fb-intro">
        <div class="badge-row">
          <span class="badge badge-accent">Review mode</span>
          <span class="badge ${form.status === "open" && form.dataset_mode !== "pilot" ? "badge-open" : "badge-draft"}">${form.status === "draft" ? "Not live yet" : form.status === "closed" ? "Survey is closed" : form.dataset_mode === "pilot" ? "🧪 Survey is in a test run" : "Survey is live"}</span>
          <span class="badge">${form.questions.length} questions</span>
        </div>
        <h1>Help improve: ${esc(form.title)}</h1>
        <p class="muted">This is not the survey itself. It's a quick, anonymous review of its questions, so the real survey asks the right things in the right way.</p>

        ${fb.origin_story ? `<h2 class="fb-h">Why this survey exists</h2><p>${esc(fb.origin_story)}</p>` : ""}
        ${fb.research_question ? `<h2 class="fb-h">The question it's trying to answer</h2>${goalBlockHtml()}` : ""}
        ${fb.reviewer_note ? `<p class="fb-note">${esc(fb.reviewer_note)}</p>` : ""}

        <h2 class="fb-h">How this works</h2>
        <ul class="privacy-list">
          <li>Each question is shown on the left the way participants will see it. You can click through it to get a feel for it, but <strong>nothing you answer on the left is saved</strong>.</li>
          <li>On the right, give a quick reaction: good as-is, confusing, options don't fit you, too personal, or pointless. Add a note if you'd change something.</li>
          <li>At the end, say whether the survey as a whole will answer the question above${fb.allow_proposals ? ", and suggest questions of your own" : ""}.</li>
          <li>Everything is optional. React to two questions or to all of them.</li>
        </ul>

        <details class="explainer">
          <summary>Is this really anonymous?</summary>
          <div class="explainer-body">No name, email or account is asked for. Your review is stored separately from survey answers, and only the survey owner reads it. Like the survey, it stores a one-way keyed network hash only to flag possible duplicates. It never stores your IP address. Please don't put identifying details in your comments.</div>
        </details>

        <div class="btn-row" style="margin-top:1.25rem;">
          <button id="fb-start" type="button" class="btn btn-primary btn-full btn-full-mobile">Start review</button>
          ${form.survey_url ? `<a class="btn btn-secondary btn-full btn-full-mobile" href="${esc(form.survey_url)}">Take the real survey instead</a>` : ""}
        </div>
      </section>
    `;
    document.getElementById("fb-start").addEventListener("click", () => {
      renderReview();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  function previewQuestionHtml(q, index) {
    const pq = { ...q, id: `${PREVIEW_PREFIX}${q.id}` };
    const st = qFeedback[q.id] || { tags: [], comment: "" };
    const chips = TAGS.map(
      (t) =>
        `<button type="button" class="chip fb-chip ${st.tags.includes(t.id) ? "active" : ""}" data-fb-tag="${esc(t.id)}" aria-pressed="${st.tags.includes(t.id)}">${esc(t.label)}</button>`
    ).join("");
    return `
      <div class="fb-row" data-fb-qid="${esc(q.id)}">
        <section class="card question-card fb-question" aria-label="Question ${index + 1} preview">
          <div class="q-header">
            <span class="q-num">Question ${index + 1} of ${form.questions.length}</span>
            ${q.required ? `<span class="q-req">Required</span>` : `<span class="q-opt">Optional</span>`}
            ${q.show_if ? `<span class="q-opt">Only shown to some people</span>` : ""}
          </div>
          <h2 class="q-title" id="title-${esc(pq.id)}">${esc(q.title)}</h2>
          ${q.shown_when ? `<details class="subtle fb-shown-when"><summary>Who is asked this?</summary>Only people where ${esc(q.shown_when)}</details>` : ""}
          ${q.help_text ? `<p class="q-help">${esc(q.help_text)}</p>` : ""}
          ${window.PP.explainerHtml(q)}
          ${window.PP.questionBodyHtml(pq, undefined)}
        </section>
        <aside class="card fb-panel" aria-label="Your feedback on question ${index + 1}">
          <div class="fb-panel-title">Is this a good question?</div>
          <div class="fb-chips" role="group" aria-label="Quick reactions">${chips}</div>
          <label class="field-label fb-comment-label" for="fb-c-${esc(q.id)}">What would you change? <span class="subtle">(optional)</span></label>
          <textarea id="fb-c-${esc(q.id)}" class="textarea fb-comment" data-fb-comment maxlength="1500" rows="3" placeholder="A clearer wording, a missing answer option, or why it doesn't help the goal…">${esc(st.comment)}</textarea>
        </aside>
      </div>
    `;
  }

  function overallQuestionHtml(q) {
    return `
      <div class="fb-overall-q" data-overall-qid="${esc(q.id)}">
        <h3 class="q-title" id="title-${esc(q.id)}">${esc(q.title)}${q.required ? ` <span class="q-req">Required</span>` : ""}</h3>
        ${q.help_text ? `<p class="q-help">${esc(q.help_text)}</p>` : ""}
        ${window.PP.questionBodyHtml(q, undefined)}
        <div class="q-error" data-err="${esc(q.id)}" role="alert" style="display:none;"></div>
      </div>
    `;
  }

  function proposalHtml(i) {
    return `
      <div class="fb-proposal" data-proposal="${i}">
        <div class="field-group">
          <label class="field-label" for="prop-text-${i}">Proposed question ${i + 1}</label>
          <input id="prop-text-${i}" class="input" data-prop="text" maxlength="400" placeholder="e.g. How long have you been programming?" />
        </div>
        <div class="field-group">
          <label class="field-label" for="prop-why-${i}">What would it help find out? <span class="subtle">(optional)</span></label>
          <textarea id="prop-why-${i}" class="textarea" data-prop="why" rows="2" maxlength="800"></textarea>
        </div>
        <div class="field-group">
          <label class="field-label" for="prop-opts-${i}">Answer options, if you have some in mind <span class="subtle">(optional)</span></label>
          <textarea id="prop-opts-${i}" class="textarea" data-prop="answer_options" rows="2" maxlength="600" placeholder="One per line"></textarea>
        </div>
      </div>
    `;
  }

  function renderReview() {
    const fb = form.feedback;
    showGoalStrip(true);
    root.innerHTML = `
      <div class="fb-columns-head" aria-hidden="true">
        <span>The question <span class="subtle">(try it out; answers aren't saved)</span></span>
        <span>Your feedback</span>
      </div>
      <form id="fb-form" novalidate>
        <div class="hp-field" aria-hidden="true">
          <label for="hp_website">Website</label>
          <input id="hp_website" name="website" type="text" tabindex="-1" autocomplete="off" />
        </div>

        ${form.questions.map((q, i) => previewQuestionHtml(q, i)).join("")}

        ${
          fb.overall_questions.length
            ? `<section class="card fb-overall" id="fb-overall">
                <h2>The survey as a whole</h2>
                ${fb.research_question ? `<p class="muted">Keep the original question in mind:</p>${goalBlockHtml()}` : ""}
                ${fb.overall_questions.map(overallQuestionHtml).join("")}
              </section>`
            : ""
        }

        ${
          fb.allow_proposals
            ? `<section class="card" id="fb-proposals">
                <h2>Propose a question <span class="subtle" style="font-weight:400;">(optional)</span></h2>
                <p class="muted">Is there a question you'd ask instead, or in addition? Write it the way you'd want to see it.</p>
                <div id="fb-proposal-list">${proposalHtml(0)}</div>
                <button type="button" id="fb-add-proposal" class="btn btn-secondary btn-sm">+ Add another question</button>
              </section>`
            : ""
        }

        <div id="fb-error" class="notice notice-danger" role="alert" style="display:none;margin-top:1rem;"></div>
        <section class="card" style="margin-top:1rem;">
          <p class="subtle">Your feedback is sent anonymously, only to the survey owner.</p>
          <div class="btn-row" style="margin-top:0;">
            <button id="fb-submit" type="submit" class="btn btn-primary btn-full btn-full-mobile">Send feedback</button>
          </div>
        </section>
      </form>
    `;
    wireReview();
    updateProgress();
  }

  function updateProgress() {
    const total = form.questions.length;
    const done = form.questions.filter((q) => {
      const st = qFeedback[q.id];
      return st && (st.tags.length || st.comment.trim());
    }).length;
    progressCaption.hidden = false;
    progressCaption.textContent = `Reacted to ${done} of ${total} questions (all optional)`;
    if (progressFill) progressFill.style.width = `${total ? Math.round((done / total) * 100) : 0}%`;
  }

  // Minimal behaviour for rendered question controls (scale buttons, "other" text, exclusive options)
  function wireControls(container) {
    container.addEventListener("click", (e) => {
      const scaleBtn = e.target.closest(".scale-btn, .scale-na-btn");
      if (!scaleBtn) return;
      const wrap = scaleBtn.closest(".scale-wrap");
      wrap.querySelectorAll(".scale-btn, .scale-na-btn").forEach((b) => {
        const on = b === scaleBtn && !b.classList.contains("selected");
        b.classList.toggle("selected", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
    });
    container.addEventListener("change", (e) => {
      const inp = e.target;
      if (!(inp instanceof HTMLInputElement) || !inp.name.startsWith("q_")) return;
      const group = Array.from(container.querySelectorAll(`input[name="${CSS.escape(inp.name)}"]`));
      if (inp.type === "checkbox" && inp.checked) {
        group.forEach((cb) => {
          if (cb !== inp && (inp.dataset.exclusive === "1" || cb.dataset.exclusive === "1")) cb.checked = false;
        });
      }
      const qid = inp.name.slice(2);
      const otherWrap = container.querySelector(`[data-other-wrap="${CSS.escape(qid)}"]`);
      if (otherWrap) otherWrap.style.display = group.some((x) => x.value === "__other__" && x.checked) ? "block" : "none";
    });
  }

  function wireReview() {
    const formEl = document.getElementById("fb-form");
    wireControls(formEl);

    formEl.querySelectorAll(".fb-row").forEach((row) => {
      const qid = row.dataset.fbQid;
      const st = (qFeedback[qid] = qFeedback[qid] || { tags: [], comment: "" });
      row.querySelectorAll("[data-fb-tag]").forEach((chip) => {
        chip.addEventListener("click", () => {
          const tag = chip.dataset.fbTag;
          if (st.tags.includes(tag)) {
            st.tags = st.tags.filter((t) => t !== tag);
          } else if (tag === "good") {
            st.tags = ["good"];
          } else {
            st.tags = st.tags.filter((t) => t !== "good").concat(tag);
          }
          row.querySelectorAll("[data-fb-tag]").forEach((c) => {
            const on = st.tags.includes(c.dataset.fbTag);
            c.classList.toggle("active", on);
            c.setAttribute("aria-pressed", on ? "true" : "false");
          });
          row.classList.toggle("fb-has-input", Boolean(st.tags.length || st.comment.trim()));
          dirty = true;
          updateProgress();
          if (tag !== "good" && st.tags.includes(tag)) row.querySelector("[data-fb-comment]")?.focus({ preventScroll: true });
        });
      });
      row.querySelector("[data-fb-comment]").addEventListener("input", (e) => {
        st.comment = e.target.value;
        row.classList.toggle("fb-has-input", Boolean(st.tags.length || st.comment.trim()));
        dirty = true;
        updateProgress();
      });
    });

    document.getElementById("fb-add-proposal")?.addEventListener("click", (e) => {
      if (proposalCount >= MAX_PROPOSALS) return;
      document.getElementById("fb-proposal-list").insertAdjacentHTML("beforeend", proposalHtml(proposalCount));
      document.getElementById(`prop-text-${proposalCount}`).focus();
      proposalCount += 1;
      if (proposalCount >= MAX_PROPOSALS) e.currentTarget.hidden = true;
    });

    formEl.addEventListener("input", () => (dirty = true));
    formEl.addEventListener("submit", onSubmit);
  }

  function collectOverallAnswer(q, el) {
    if (q.type === "single_choice") {
      const c = el.querySelector(`input[name="q_${CSS.escape(q.id)}"]:checked`);
      if (!c) return undefined;
      if (c.value === "__other__") return { value: "__other__", other_text: (el.querySelector("[data-other-input]")?.value || "").trim() };
      return c.value;
    }
    if (q.type === "multi_choice") {
      const vals = Array.from(el.querySelectorAll(`input[name="q_${CSS.escape(q.id)}"]:checked`)).map((c) => c.value);
      if (!vals.length) return undefined;
      if (vals.includes("__other__")) return { values: vals, other_text: (el.querySelector("[data-other-input]")?.value || "").trim() };
      return vals;
    }
    if (q.type === "scale") {
      const sel = el.querySelector(".scale-btn.selected");
      if (sel) return Number(sel.dataset.scaleVal);
      const na = el.querySelector(".scale-na-btn.selected");
      return na ? na.dataset.scaleNaVal : undefined;
    }
    const txt = (el.querySelector("[data-text-q]")?.value || "").trim();
    return txt || undefined;
  }

  async function onSubmit(e) {
    e.preventDefault();
    if (submitting) return;
    const errBanner = document.getElementById("fb-error");
    errBanner.style.display = "none";

    const overall = {};
    let firstInvalid = null;
    for (const q of form.feedback.overall_questions) {
      const el = document.querySelector(`[data-overall-qid="${CSS.escape(q.id)}"]`);
      const errEl = el.querySelector(`[data-err="${CSS.escape(q.id)}"]`);
      const v = collectOverallAnswer(q, el);
      errEl.style.display = "none";
      if (v === undefined && q.required) {
        errEl.textContent = "This one is required.";
        errEl.style.display = "block";
        firstInvalid = firstInvalid || el;
      } else if (v !== undefined) {
        overall[q.id] = v;
      }
    }
    if (firstInvalid) {
      firstInvalid.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    const questions = {};
    for (const [qid, st] of Object.entries(qFeedback)) {
      if (st.tags.length || st.comment.trim()) questions[qid] = { tags: st.tags, comment: st.comment.trim() || null };
    }
    const proposals = Array.from(document.querySelectorAll(".fb-proposal"))
      .map((p) => {
        const get = (k) => (p.querySelector(`[data-prop="${k}"]`)?.value || "").trim();
        return { text: get("text"), why: get("why") || null, answer_options: get("answer_options") || null };
      })
      .filter((p) => p.text);

    if (!Object.keys(questions).length && !Object.keys(overall).length && !proposals.length) {
      errBanner.textContent = "There's nothing to send yet. React to at least one question, or answer one of the overall questions.";
      errBanner.style.display = "flex";
      errBanner.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    const btn = document.getElementById("fb-submit");
    submitting = true;
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      const resp = await fetch(url(`/api/surveys/${encodeURIComponent(form.slug)}/feedback`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          questions,
          overall,
          proposals,
          idempotency_key: idempotencyKey,
          schema_version: form.schema_version,
          recruitment_source: recruitmentSource,
          form_token: form.form_token,
          website: document.getElementById("hp_website")?.value || "",
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        const detail = typeof data.detail === "string" ? data.detail : data.detail?.message || "Couldn't send. Please try again.";
        throw new Error(detail);
      }
      dirty = false;
      renderDone();
    } catch (err) {
      errBanner.textContent = `${err.message} Your feedback is still here.`;
      errBanner.style.display = "flex";
      errBanner.scrollIntoView({ behavior: "smooth", block: "center" });
      btn.disabled = false;
      btn.textContent = "Try sending again";
    } finally {
      submitting = false;
    }
  }

  function renderDone() {
    progressCaption.hidden = true;
    showGoalStrip(false);
    if (progressFill) progressFill.style.width = "100%";
    const share = form.share || {};
    root.innerHTML = `
      <section class="card hero-card">
        <div class="badge-row"><span class="badge badge-open">Sent</span></div>
        <h1>Thank you!</h1>
        <p class="muted">Your feedback was saved anonymously. The owner reads every review before the survey is finalized.</p>
        <div class="btn-row">
          ${form.survey_url ? `<a class="btn btn-primary" href="${esc(form.survey_url)}">Take the real survey</a>` : ""}
          <a class="btn btn-secondary" href="${url("/")}">All surveys</a>
        </div>
      </section>
      ${
        share.enabled
          ? window.PP.shareCardHtml(
              { target_group: share.target_group },
              {
                heading: "Know someone with opinions about this?",
                lead: "The survey is for:",
                privacy: "This shares the review page. The link only says it was shared. Nothing in it identifies you.",
                share: "Share…",
                copy: "Copy review link",
              }
            )
          : ""
      }
    `;
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (share.enabled) {
      window.PP.wireShareCard(root, {
        link: window.PP.shareLink(`/s/${encodeURIComponent(form.slug)}/feedback`, recruitmentSource, ""),
        title: `Help improve: ${form.title}`,
        text: `Anonymous review of a survey before it goes live: ${form.title}`,
        copiedMsg: "Link copied!",
      });
    }
  }

  try {
    const res = await fetch(url(`/api/surveys/${encodeURIComponent(slug)}/feedback-form`));
    if (res.status === 404) {
      root.innerHTML = `<div class="card"><h1>Not open for feedback</h1><p class="muted">This survey isn't accepting reviews right now. <a href="${url("/")}">All surveys</a></p></div>`;
      return;
    }
    if (!res.ok) throw new Error("Failed to load");
    form = await res.json();
    document.title = `Help improve: ${form.title}`;
    renderIntro();
  } catch (err) {
    root.innerHTML = `<div class="card notice notice-danger">Error loading review: ${esc(err.message)}</div>`;
  }
})();
