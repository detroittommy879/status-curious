(async function () {
  const { url, esc, toast, getSlugFromPath } = window.PP;
  const root = document.getElementById("survey-root");
  const progressCaption = document.getElementById("required-progress");
  const progressFill = document.getElementById("progress-fill");
  const topResultsLink = document.getElementById("top-results-link");
  const topLangSelect = document.getElementById("top-lang-select");

  const slug = getSlugFromPath();
  if (!slug) {
    root.innerHTML = `<div class="card notice notice-danger">Invalid survey URL.</div>`;
    return;
  }

  const DRAFT_TTL_MS = 24 * 60 * 60 * 1000;
  const searchParams = new URLSearchParams(window.location.search);
  const initialLangParam = searchParams.get("lang") || "";
  const recruitmentSource = (searchParams.get("source") || "").trim().toLowerCase() || null;

  let survey = null;
  let currentLocale = "en";
  let phase = "intro"; // "intro" | "form" | "done"
  let answers = {};
  let saveDraftEnabled = false;
  let draftExpiresAt = null;
  let staleDraftNotice = null; // null | "version_changed" | "closed"
  let idempotencyKey = makeUuid();
  let isSubmitting = false;

  function makeUuid() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      const v = c === "x" ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
  }

  function draftStorageKey() {
    return `pp_draft_v2_${slug}`;
  }

  function loadLocalDraft() {
    try {
      const raw = localStorage.getItem(draftStorageKey());
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || !parsed.expires_at || Date.now() > parsed.expires_at) {
        localStorage.removeItem(draftStorageKey());
        return null;
      }
      return parsed;
    } catch (_) {
      return null;
    }
  }

  function persistLocalDraft() {
    if (!saveDraftEnabled || !survey) return;
    const now = Date.now();
    if (!draftExpiresAt || draftExpiresAt < now) {
      draftExpiresAt = now + DRAFT_TTL_MS;
    }
    try {
      localStorage.setItem(
        draftStorageKey(),
        JSON.stringify({
          schema_version: survey.schema_version,
          locale: currentLocale,
          idempotency_key: idempotencyKey,
          saved_at: now,
          expires_at: draftExpiresAt,
          answers,
        })
      );
    } catch (_) {}
  }

  function clearLocalDraft(showToast) {
    saveDraftEnabled = false;
    draftExpiresAt = null;
    try {
      localStorage.removeItem(draftStorageKey());
    } catch (_) {}
    if (showToast) toast(window.t(currentLocale, "draft_cleared"));
  }

  function trBlock() {
    if (!survey) return null;
    return (survey.translations && survey.translations[currentLocale]) || null;
  }

  function localizedTitle() {
    const tr = trBlock();
    return (tr && tr.title) || survey.title;
  }

  function localizedFrontPage() {
    const base = survey.front_page || {};
    const trFp = (trBlock() && trBlock().front_page) || {};
    return {
      subtitle: trFp.subtitle || base.subtitle || survey.description || "",
      intro: trFp.intro || base.intro || "",
      intended_audience: trFp.intended_audience || base.intended_audience || "",
      time_estimate: trFp.time_estimate || base.time_estimate || "",
      what_is_collected: trFp.what_is_collected || base.what_is_collected || "",
      who_can_see: trFp.who_can_see || base.who_can_see || "",
      privacy_facts:
        Array.isArray(trFp.privacy_facts) && trFp.privacy_facts.length
          ? trFp.privacy_facts
          : base.privacy_facts || [],
      start_button_label: trFp.start_button_label || base.start_button_label || window.t(currentLocale, "start_survey"),
    };
  }

  function localizedQ(q) {
    const qt = (trBlock() && trBlock().questions && trBlock().questions[q.id]) || {};
    return {
      ...q,
      title: qt.title || q.title,
      help_text: qt.help_text !== undefined && qt.help_text !== null ? qt.help_text : q.help_text,
      explainer_title: qt.explainer_title || q.explainer_title,
      explainer_body: qt.explainer_body || q.explainer_body,
      other_label: qt.other_label || q.other_label,
      scale_min_label: qt.scale_min_label || q.scale_min_label,
      scale_mid_label: qt.scale_mid_label || q.scale_mid_label,
      scale_max_label: qt.scale_max_label || q.scale_max_label,
      scale_na_label: qt.scale_na_label || q.scale_na_label,
      placeholder: qt.placeholder || q.placeholder,
      options: (q.options || []).map((o) => ({
        ...o,
        label: (qt.options && qt.options[o.value]) || o.label,
        description: (qt.option_descriptions && qt.option_descriptions[o.value]) || o.description,
      })),
    };
  }

  // Shared with tests: see static/js/branching.js (mirror of app/branching.py)
  const { extractValues, evaluateCondition } = window.PPBranching;

  function computeVisibilityAndPruneHidden() {
    const visMap = {};
    const visibleAnswers = {};
    let prunedAny = false;

    for (const q of survey.questions) {
      const vis = evaluateCondition(q.show_if, visibleAnswers);
      visMap[q.id] = vis;
      if (vis) {
        if (answers[q.id] !== undefined) {
          visibleAnswers[q.id] = answers[q.id];
        }
      } else if (answers[q.id] !== undefined) {
        // Item 8: remove hidden answer immediately from live state & saved draft!
        delete answers[q.id];
        prunedAny = true;
      }
    }
    if (prunedAny && saveDraftEnabled) persistLocalDraft();
    return visMap;
  }

  function hasAnswer(q) {
    return extractValues(answers[q.id]).length > 0;
  }

  function resultsShareUrl() {
    const qs = currentLocale && currentLocale !== survey.default_locale ? `?lang=${encodeURIComponent(currentLocale)}` : "";
    return `${window.location.origin}${url(`/s/${encodeURIComponent(survey.slug)}/results`)}${qs}`;
  }

  function shareEnabled() {
    return Boolean(survey && survey.share && survey.share.enabled);
  }

  function shareOpts() {
    return {
      link: window.PP.shareLink(`/s/${encodeURIComponent(survey.slug)}`, recruitmentSource, currentLocale !== survey.default_locale ? currentLocale : ""),
      title: localizedTitle(),
      text: survey.share.message || localizedTitle(),
      copiedMsg: window.t(currentLocale, "share_copied"),
      suggestDone: window.t(currentLocale, "suggest_done"),
      suggestError: window.t(currentLocale, "signup_error"),
      onSuggest: async (text, website) => {
        const res = await fetch(url(`/api/surveys/${encodeURIComponent(survey.slug)}/place-suggestions`), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, website, form_token: survey.form_token }),
        });
        return res.ok;
      },
    };
  }

  function shareCardHtml() {
    if (!shareEnabled()) return "";
    return window.PP.shareCardHtml(survey.share, {
      heading: window.t(currentLocale, "share_heading"),
      lead: window.t(currentLocale, "share_lead"),
      privacy: window.t(currentLocale, "share_privacy"),
      share: window.t(currentLocale, "share_btn"),
      copy: window.t(currentLocale, "share_copy"),
      where: window.t(currentLocale, "share_where"),
      where_any: window.t(currentLocale, "share_where_any"),
      place_group_chat: window.t(currentLocale, "share_place_group_chat"),
      place_email: window.t(currentLocale, "share_place_email"),
      place_other: window.t(currentLocale, "share_place_other"),
      ...(phase === "done"
        ? {
            suggest_label: window.t(currentLocale, "suggest_label"),
            suggest_placeholder: window.t(currentLocale, "suggest_placeholder"),
            suggest_btn: window.t(currentLocale, "suggest_btn"),
            suggest_note: window.t(currentLocale, "suggest_note"),
          }
        : {}),
    });
  }

  function updateUrlLangParam() {
    const u = new URL(window.location.href);
    u.searchParams.set("lang", currentLocale);
    window.history.replaceState({}, "", u.toString());
    document.documentElement.lang = currentLocale;
  }

  function syncTopNav() {
    if (!survey) return;
    const resHref = url(`/s/${encodeURIComponent(survey.slug)}/results?lang=${encodeURIComponent(currentLocale)}`);
    if (topResultsLink) {
      topResultsLink.href = resHref;
      topResultsLink.textContent = window.t(currentLocale, "results_page");
      topResultsLink.style.display = "inline-flex";
    }
    const locales = survey.available_locales || [];
    if (topLangSelect && locales.length > 1) {
      topLangSelect.innerHTML = locales
        .map(
          (l) =>
            `<option value="${esc(l.code)}" ${l.code === currentLocale ? "selected" : ""}>${esc(l.native_label)}</option>`
        )
        .join("");
      topLangSelect.style.display = "inline-flex";
    }
  }

  function renderIntro() {
    phase = "intro";
    progressCaption.hidden = true;
    if (progressFill) progressFill.style.width = "0%";
    const fp = localizedFrontPage();
    const isClosed = survey.status !== "open";
    const resultsHref = url(`/s/${encodeURIComponent(survey.slug)}/results?lang=${encodeURIComponent(currentLocale)}`);

    let noticeHtml = "";
    if (!isClosed && survey.dataset_mode === "pilot") {
      noticeHtml += `
        <div class="notice notice-info notice-pilot">
          <span>🧪</span>
          <div><strong>${esc(window.t(currentLocale, "pilot_notice_title"))}.</strong> ${esc(window.t(currentLocale, "pilot_notice_body"))}</div>
        </div>
      `;
    }
    if (isClosed) {
      noticeHtml += `
        <div class="notice notice-warn">
          <span>⚠️</span>
          <div><strong>${esc(window.t(currentLocale, "survey_closed_title"))}.</strong> ${esc(window.t(currentLocale, "survey_closed_body"))}</div>
        </div>
      `;
    } else if (survey.already_submitted) {
      noticeHtml += `
        <div class="notice notice-info">
          <span>ℹ️</span>
          <div>${esc(window.t(currentLocale, "already_submitted_banner"))}</div>
        </div>
      `;
    }

    if (staleDraftNotice === "version_changed") {
      noticeHtml += `
        <div class="notice notice-warn">
          <span>⚠️</span>
          <div><strong>${esc(window.t(currentLocale, "draft_stale_title"))}.</strong> ${esc(window.t(currentLocale, "draft_stale_body"))}</div>
        </div>
      `;
    } else if (staleDraftNotice === "closed") {
      noticeHtml += `
        <div class="notice notice-warn">
          <span>⚠️</span>
          <div>${esc(window.t(currentLocale, "draft_closed_body"))}</div>
        </div>
      `;
    }

    root.innerHTML = `
      <section class="card hero-card">
        <div class="badge-row">
          <span class="badge ${isClosed ? "badge-closed" : "badge-open"}">${isClosed ? "Closed" : "Open"}</span>
          ${!isClosed && survey.dataset_mode === "pilot" ? `<span class="badge badge-draft">🧪 ${esc(window.t(currentLocale, "pilot_badge"))}</span>` : ""}
          <span class="badge">v${esc(survey.schema_version)}</span>
        </div>
        <h1>${esc(localizedTitle())}</h1>
        ${fp.subtitle ? `<p class="muted" style="font-size:1.02rem;">${esc(fp.subtitle)}</p>` : ""}
        ${fp.intro ? `<p style="margin-top:0.6rem;">${esc(fp.intro)}</p>` : ""}
        ${noticeHtml}

        ${fp.time_estimate ? `<p class="subtle">${esc(fp.time_estimate)}</p>` : ""}
        ${fp.intended_audience || fp.what_is_collected || fp.who_can_see || fp.privacy_facts.length ? `
          <details class="explainer">
            <summary>${esc(window.t(currentLocale, "survey_details"))}</summary>
            <div class="info-grid">
              ${
                fp.intended_audience
                  ? `<div class="info-box"><div class="info-box-title">${esc(window.t(currentLocale, "intended_audience"))}</div><div>${esc(fp.intended_audience)}</div></div>`
                  : ""
              }
              ${
                fp.what_is_collected
                  ? `<div class="info-box"><div class="info-box-title">${esc(window.t(currentLocale, "what_is_collected"))}</div><div>${esc(fp.what_is_collected)}</div></div>`
                  : ""
              }
              ${
                fp.who_can_see
                  ? `<div class="info-box"><div class="info-box-title">${esc(window.t(currentLocale, "who_can_see"))}</div><div>${esc(fp.who_can_see)}</div></div>`
                  : ""
              }
            </div>

            ${
              fp.privacy_facts.length
                ? `
                  <div class="info-box" style="margin-top:0.75rem;">
                    <ul class="privacy-list">
                      ${fp.privacy_facts.map((item) => `<li>${esc(item)}</li>`).join("")}
                    </ul>
                  </div>
                `
                : ""
            }
          </details>
        ` : ""}
        <div class="btn-row" style="margin-top:1.25rem;">
          ${
            !isClosed
              ? `<button id="start-survey-btn" type="button" class="btn btn-primary btn-full btn-full-mobile">${esc(fp.start_button_label)}</button>`
              : ""
          }
          <button id="intro-copy-results" type="button" class="btn btn-secondary btn-full btn-full-mobile">${esc(window.t(currentLocale, "copy_results_link"))}</button>
          <a class="btn btn-secondary btn-full btn-full-mobile" href="${resultsHref}">${esc(window.t(currentLocale, "results_page"))}</a>
          ${shareEnabled() ? `<button id="intro-share-btn" type="button" class="btn btn-secondary btn-full btn-full-mobile">${esc(window.t(currentLocale, "share_short"))}</button>` : ""}
        </div>
      </section>
    `;

    document.getElementById("intro-share-btn")?.addEventListener("click", async () => {
      const o = shareOpts();
      if (typeof navigator.share === "function") {
        navigator.share({ title: o.title, text: o.text, url: o.link }).catch(() => {});
      } else {
        await navigator.clipboard.writeText(`${o.text}\n${o.link}`).catch(() => {});
        toast(o.copiedMsg);
      }
    });

    document.getElementById("start-survey-btn")?.addEventListener("click", () => {
      phase = "form";
      renderForm();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    document.getElementById("intro-copy-results")?.addEventListener("click", async () => {
      const link = resultsShareUrl();
      await navigator.clipboard.writeText(link).catch(() => {});
      toast(window.t(currentLocale, "results_link_copied"));
    });
  }

  function renderQuestionCard(rawQ, index) {
    const q = localizedQ(rawQ);
    const val = answers[q.id];
    const explainerHtml = window.PP.explainerHtml(q);
    const bodyHtml = window.PP.questionBodyHtml(q, val);

    return `
      <section class="card question-card" data-qid="${esc(q.id)}">
        <div class="q-header">
          <span class="q-num">${esc(window.t(currentLocale, "question_n", { n: index + 1 }))}</span>
          ${
            q.required
              ? `<span class="q-req">${esc(window.t(currentLocale, "required"))}</span>`
              : `<span class="q-opt">${esc(window.t(currentLocale, "optional"))}</span>`
          }
        </div>
        <h2 class="q-title" id="title-${esc(q.id)}">${esc(q.title)}</h2>
        ${q.help_text ? `<p class="q-help">${esc(q.help_text)}</p>` : ""}
        ${explainerHtml}
        ${bodyHtml}
        <div class="q-error" data-err="${esc(q.id)}" role="alert" style="display:none;"></div>
      </section>
    `;
  }

  function updateVisibilityAndProgress() {
    const visMap = computeVisibilityAndPruneHidden();
    let visibleIdx = 0;
    let requiredCount = 0;
    let requiredAnswered = 0;

    survey.questions.forEach((q) => {
      const card = document.querySelector(`[data-qid="${CSS.escape(q.id)}"]`);
      if (!card) return;
      const visible = Boolean(visMap[q.id]);
      card.classList.toggle("is-hidden", !visible);

      if (!visible) {
        // Clear any stale DOM inputs inside hidden cards so backtracking looks clean if re-shown
        card.querySelectorAll('input[type="radio"], input[type="checkbox"]').forEach((el) => (el.checked = false));
        card.querySelectorAll('input[type="text"], textarea').forEach((el) => (el.value = ""));
        card.querySelectorAll(".scale-btn, .scale-na-btn").forEach((el) => {
          el.classList.remove("selected");
          el.setAttribute("aria-pressed", "false");
        });
        const ow = card.querySelector(`[data-other-wrap="${CSS.escape(q.id)}"]`);
        if (ow) ow.style.display = "none";
      } else {
        visibleIdx += 1;
        const numEl = card.querySelector(".q-num");
        if (numEl) numEl.textContent = window.t(currentLocale, "question_n", { n: visibleIdx });
        if (q.required) {
          requiredCount += 1;
          if (hasAnswer(q)) requiredAnswered += 1;
        }
      }
    });

    progressCaption.hidden = requiredCount === 0;
    progressCaption.textContent = window.t(currentLocale, "required_progress", { done: requiredAnswered, total: requiredCount });
    const pct = requiredCount ? Math.round((requiredAnswered / requiredCount) * 100) : 0;
    if (progressFill) progressFill.style.width = `${pct}%`;
  }

  function renderDraftBarHint() {
    const hintEl = document.getElementById("draft-bar-hint");
    const clearBtn = document.getElementById("clear-draft-btn");
    if (!hintEl) return;
    if (saveDraftEnabled && draftExpiresAt) {
      const expStr = new Date(draftExpiresAt).toLocaleString(currentLocale, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
      hintEl.textContent = window.t(currentLocale, "save_draft_hint_on", { exp: expStr });
      if (clearBtn) clearBtn.style.display = "inline-flex";
    } else {
      hintEl.textContent = window.t(currentLocale, "save_draft_hint_off");
      if (clearBtn) clearBtn.style.display = "none";
    }
  }

  function renderForm() {
    phase = "form";
    const resultsHref = url(`/s/${encodeURIComponent(survey.slug)}/results?lang=${encodeURIComponent(currentLocale)}`);

    root.innerHTML = `
      <div class="btn-row" style="margin:0 0 0.75rem;justify-content:space-between;align-items:center;">
        <button id="back-intro-btn" type="button" class="btn btn-secondary btn-sm">← ${esc(window.t(currentLocale, "back_to_intro"))}</button>
        <span class="subtle">${esc(localizedTitle())}</span>
      </div>

      <section class="draft-bar" aria-label="Local draft settings">
        <div class="draft-bar-row">
          <label class="draft-toggle">
            <input id="save-draft-toggle" type="checkbox" ${saveDraftEnabled ? "checked" : ""} />
            <span>${esc(window.t(currentLocale, "save_draft_label"))}</span>
          </label>
          <button id="clear-draft-btn" type="button" class="btn btn-secondary btn-sm" style="display:${saveDraftEnabled ? "inline-flex" : "none"};">${esc(window.t(currentLocale, "clear_draft"))}</button>
        </div>
        <div id="draft-bar-hint" class="subtle"></div>
      </section>

      <form id="survey-form" novalidate>
        <div class="hp-field" aria-hidden="true">
          <label for="hp_website">Website</label>
          <input id="hp_website" name="website" type="text" tabindex="-1" autocomplete="off" />
        </div>

        ${survey.questions.map((q, i) => renderQuestionCard(q, i)).join("")}

        <div id="form-error-banner" class="notice notice-danger" role="alert" style="display:none;margin-top:1rem;"></div>

        <section class="card" style="margin-top:1rem;">
          <div class="btn-row" style="margin-top:0;align-items:center;justify-content:space-between;">
            <button id="submit-btn" type="submit" class="btn btn-primary btn-full btn-full-mobile">${esc(window.t(currentLocale, "submit_btn"))}</button>
            <a class="btn btn-secondary btn-full btn-full-mobile" href="${resultsHref}">${esc(window.t(currentLocale, "results_page"))}</a>
          </div>
        </section>
      </form>
    `;

    renderDraftBarHint();

    document.getElementById("back-intro-btn")?.addEventListener("click", () => {
      renderIntro();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    const draftToggle = document.getElementById("save-draft-toggle");
    draftToggle?.addEventListener("change", () => {
      if (draftToggle.checked) {
        saveDraftEnabled = true;
        draftExpiresAt = Date.now() + DRAFT_TTL_MS;
        persistLocalDraft();
      } else {
        clearLocalDraft(false);
      }
      renderDraftBarHint();
    });

    document.getElementById("clear-draft-btn")?.addEventListener("click", () => {
      clearLocalDraft(true);
      if (draftToggle) draftToggle.checked = false;
      renderDraftBarHint();
    });

    wireQuestionInputs();
    updateVisibilityAndProgress();
    wireFormSubmit();
  }

  function wireQuestionInputs() {
    survey.questions.forEach((q) => {
      const card = document.querySelector(`[data-qid="${CSS.escape(q.id)}"]`);
      if (!card) return;

      const clearError = () => {
        card.classList.remove("has-error");
        const errEl = card.querySelector(`[data-err="${CSS.escape(q.id)}"]`);
        if (errEl) {
          errEl.style.display = "none";
          errEl.textContent = "";
        }
      };

      const onChanged = () => {
        clearError();
        updateVisibilityAndProgress();
        if (saveDraftEnabled) persistLocalDraft();
      };

      if (q.type === "single_choice") {
        const otherWrap = card.querySelector(`[data-other-wrap="${CSS.escape(q.id)}"]`);
        const otherInput = card.querySelector(`[data-other-input="${CSS.escape(q.id)}"]`);

        const sync = () => {
          const checked = card.querySelector(`input[name="q_${CSS.escape(q.id)}"]:checked`);
          if (!checked) {
            delete answers[q.id];
            if (otherWrap) otherWrap.style.display = "none";
          } else if (checked.value === "__other__") {
            if (otherWrap) otherWrap.style.display = "block";
            answers[q.id] = { value: "__other__", other_text: (otherInput?.value || "").trim() };
          } else {
            if (otherWrap) otherWrap.style.display = "none";
            answers[q.id] = checked.value;
          }
          onChanged();
        };

        card.querySelectorAll(`input[name="q_${CSS.escape(q.id)}"]`).forEach((inp) => {
          inp.addEventListener("change", () => {
            sync();
            if (inp.value === "__other__" && otherInput) otherInput.focus();
          });
        });
        if (otherInput) otherInput.addEventListener("input", sync);
      } else if (q.type === "multi_choice") {
        const otherWrap = card.querySelector(`[data-other-wrap="${CSS.escape(q.id)}"]`);
        const otherInput = card.querySelector(`[data-other-input="${CSS.escape(q.id)}"]`);
        const checkboxes = Array.from(card.querySelectorAll(`input[name="q_${CSS.escape(q.id)}"]`));

        const sync = (changedInput) => {
          if (changedInput && changedInput.checked) {
            if (changedInput.dataset.exclusive === "1") {
              checkboxes.forEach((cb) => {
                if (cb !== changedInput) cb.checked = false;
              });
            } else {
              checkboxes.forEach((cb) => {
                if (cb.dataset.exclusive === "1") cb.checked = false;
              });
            }
          }

          const checked = checkboxes.filter((cb) => cb.checked).map((cb) => cb.value);
          const hasOther = checked.includes("__other__");
          if (otherWrap) otherWrap.style.display = hasOther ? "block" : "none";

          if (!checked.length) {
            delete answers[q.id];
          } else if (hasOther) {
            answers[q.id] = { values: checked, other_text: (otherInput?.value || "").trim() };
          } else {
            answers[q.id] = checked;
          }
          onChanged();
        };

        checkboxes.forEach((inp) => {
          inp.addEventListener("change", () => {
            sync(inp);
            if (inp.value === "__other__" && inp.checked && otherInput) otherInput.focus();
          });
        });
        if (otherInput) otherInput.addEventListener("input", () => sync(null));
      } else if (q.type === "scale") {
        const btns = card.querySelectorAll(`[data-scale-q="${CSS.escape(q.id)}"]`);
        const naBtn = card.querySelector(`[data-scale-na-q="${CSS.escape(q.id)}"]`);

        btns.forEach((btn) => {
          btn.addEventListener("click", () => {
            const val = Number(btn.dataset.scaleVal);
            answers[q.id] = val;
            btns.forEach((b) => {
              const active = Number(b.dataset.scaleVal) === val;
              b.classList.toggle("selected", active);
              b.setAttribute("aria-pressed", active ? "true" : "false");
            });
            if (naBtn) {
              naBtn.classList.remove("selected");
              naBtn.setAttribute("aria-pressed", "false");
            }
            onChanged();
          });
        });

        if (naBtn) {
          naBtn.addEventListener("click", () => {
            answers[q.id] = naBtn.dataset.scaleNaVal;
            btns.forEach((b) => {
              b.classList.remove("selected");
              b.setAttribute("aria-pressed", "false");
            });
            naBtn.classList.add("selected");
            naBtn.setAttribute("aria-pressed", "true");
            onChanged();
          });
        }
      } else if (q.type === "short_text" || q.type === "long_text") {
        const input = card.querySelector(`[data-text-q="${CSS.escape(q.id)}"]`);
        const counter = card.querySelector(`[data-counter="${CSS.escape(q.id)}"]`);
        if (input) {
          input.addEventListener("input", () => {
            const val = input.value;
            if (val.trim()) answers[q.id] = val;
            else delete answers[q.id];
            if (counter) counter.textContent = `${val.length} / ${q.max_length}`;
            onChanged();
          });
        }
      }
    });
  }

  function signupHtml() {
    if (!(survey.share && survey.share.results_signup)) return "";
    const tt = (k) => esc(window.t(currentLocale, k));
    return `
      <section class="card signup-card">
        <h2>${tt("signup_heading")}</h2>
        <p class="muted">${tt("signup_body")}</p>
        <form id="signup-form" class="signup-form" novalidate>
          <input type="email" id="signup-email" class="input" autocomplete="email" inputmode="email"
                 placeholder="you@example.com" aria-label="${tt("signup_heading")}" maxlength="254" required />
          <input type="text" name="website" tabindex="-1" autocomplete="off" class="hp-field" aria-hidden="true" />
          <button type="submit" class="btn btn-primary">${tt("signup_btn")}</button>
        </form>
        <p id="signup-msg" class="subtle" role="status" aria-live="polite"></p>
      </section>`;
  }

  function wireSignup() {
    const form = document.getElementById("signup-form");
    if (!form) return;
    const msg = document.getElementById("signup-msg");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("signup-email").value.trim();
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email)) {
        msg.textContent = window.t(currentLocale, "signup_invalid");
        return;
      }
      const btn = form.querySelector("button[type=submit]");
      btn.disabled = true;
      try {
        const res = await fetch(url(`/api/surveys/${encodeURIComponent(survey.slug)}/results-signup`), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email,
            locale: currentLocale,
            form_token: survey.form_token,
            website: form.querySelector("[name=website]").value,
          }),
        });
        if (res.ok) {
          form.remove();
          msg.textContent = window.t(currentLocale, "signup_done");
          msg.className = "signup-done";
        } else {
          msg.textContent = window.t(currentLocale, res.status === 422 ? "signup_invalid" : "signup_error");
          btn.disabled = false;
        }
      } catch {
        msg.textContent = window.t(currentLocale, "signup_error");
        btn.disabled = false;
      }
    });
  }

  function renderDoneScreen() {
    phase = "done";
    progressCaption.hidden = true;
    if (progressFill) progressFill.style.width = "100%";
    const resultsHref = url(`/s/${encodeURIComponent(survey.slug)}/results?lang=${encodeURIComponent(currentLocale)}`);

    root.innerHTML = `
      <section class="card hero-card">
        <div class="badge-row">
          <span class="badge badge-open">Saved</span>
        </div>
        <h1>${esc(window.t(currentLocale, "thank_you_title"))}</h1>
        <p class="muted">${esc(window.t(currentLocale, "thank_you_body"))}</p>
        ${survey.dataset_mode === "pilot" ? `<div class="notice notice-info"><span>🧪</span><div>${esc(window.t(currentLocale, "pilot_done_note"))}</div></div>` : ""}
        <div class="btn-row">
          <button id="done-copy-results" type="button" class="btn btn-primary">${esc(window.t(currentLocale, "copy_results_link"))}</button>
          <a class="btn btn-secondary" href="${resultsHref}">${esc(window.t(currentLocale, "results_page"))}</a>
          <a class="btn btn-secondary" href="${url("/")}">${esc(window.t(currentLocale, "all_surveys"))}</a>
        </div>
      </section>
      ${signupHtml()}
      ${shareCardHtml()}
    `;
    window.scrollTo({ top: 0, behavior: "smooth" });
    wireSignup();
    if (shareEnabled()) window.PP.wireShareCard(root, shareOpts());

    document.getElementById("done-copy-results")?.addEventListener("click", async () => {
      const link = resultsShareUrl();
      await navigator.clipboard.writeText(link).catch(() => {});
      toast(window.t(currentLocale, "results_link_copied"));
    });
  }

  function wireFormSubmit() {
    const form = document.getElementById("survey-form");
    const submitBtn = document.getElementById("submit-btn");
    const errBanner = document.getElementById("form-error-banner");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (isSubmitting) return;
      errBanner.style.display = "none";

      const visMap = computeVisibilityAndPruneHidden();
      let firstInvalid = null;
      const payloadAnswers = {};

      for (const q of survey.questions) {
        if (!visMap[q.id]) continue;
        const card = document.querySelector(`[data-qid="${CSS.escape(q.id)}"]`);
        const errEl = card.querySelector(`[data-err="${CSS.escape(q.id)}"]`);
        let msg = "";

        const v = answers[q.id];
        if (q.required && !hasAnswer(q)) {
          msg = window.t(currentLocale, "error_required");
        } else if (
          v &&
          typeof v === "object" &&
          (v.value === "__other__" || (Array.isArray(v.values) && v.values.includes("__other__")))
        ) {
          if (!v.other_text) msg = window.t(currentLocale, "error_other_text");
        }

        if (msg) {
          card.classList.add("has-error");
          errEl.textContent = msg;
          errEl.style.display = "block";
          if (!firstInvalid) firstInvalid = card;
        } else if (v !== undefined) {
          payloadAnswers[q.id] = v;
        }
      }

      if (firstInvalid) {
        firstInvalid.querySelector('input, textarea, .scale-btn')?.focus({ preventScroll: true });
        firstInvalid.scrollIntoView({ behavior: "smooth", block: "center" });
        toast(window.t(currentLocale, "error_check_highlighted"));
        return;
      }

      isSubmitting = true;
      submitBtn.disabled = true;
      submitBtn.textContent = window.t(currentLocale, "submitting");

      try {
        const hpVal = document.getElementById("hp_website")?.value || "";
        const tr = trBlock();
        const resp = await fetch(url(`/api/surveys/${encodeURIComponent(survey.slug)}/responses`), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            answers: payloadAnswers,
            idempotency_key: idempotencyKey,
            schema_version: survey.schema_version,
            response_locale: currentLocale,
            translation_version: (tr && tr.translation_version) || survey.schema_version,
            recruitment_source: recruitmentSource,
            form_token: survey.form_token,
            website: hpVal,
          }),
        });
        const data = await resp.json().catch(() => ({}));

        if (!resp.ok) {
          const detail =
            typeof data.detail === "string"
              ? data.detail
              : data.detail?.message || window.t(currentLocale, "error_network");
          errBanner.textContent = detail;
          errBanner.style.display = "flex";
          errBanner.scrollIntoView({ behavior: "smooth", block: "center" });
          isSubmitting = false;
          submitBtn.disabled = false;
          submitBtn.textContent = window.t(currentLocale, "retry_submit");
          return;
        }

        // Confirmed by server -> clear local draft and show thank-you screen
        clearLocalDraft(false);
        isSubmitting = false;
        renderDoneScreen();
      } catch (_) {
        errBanner.textContent = window.t(currentLocale, "error_network");
        errBanner.style.display = "flex";
        errBanner.scrollIntoView({ behavior: "smooth", block: "center" });
        isSubmitting = false;
        submitBtn.disabled = false;
        submitBtn.textContent = window.t(currentLocale, "retry_submit");
      }
    });
  }

  function switchLocale(nextLocale) {
    if (!survey || nextLocale === currentLocale) return;
    const valid = (survey.available_locales || []).some((l) => l.code === nextLocale);
    if (!valid) return;
    currentLocale = nextLocale;
    updateUrlLangParam();
    syncTopNav();
    if (saveDraftEnabled) persistLocalDraft();
    if (phase === "intro") renderIntro();
    else if (phase === "form") renderForm();
    else renderDoneScreen();
  }

  if (topLangSelect) {
    topLangSelect.addEventListener("change", () => switchLocale(topLangSelect.value));
  }

  // Initial fetch
  try {
    const qs = initialLangParam ? `?lang=${encodeURIComponent(initialLangParam)}` : "";
    const res = await fetch(url(`/api/surveys/${encodeURIComponent(slug)}${qs}`));
    if (res.status === 404) {
      root.innerHTML = `<div class="card"><h1>Survey not found</h1><p class="muted"><a href="${url("/")}">All surveys</a></p></div>`;
      return;
    }
    if (!res.ok) throw new Error("Failed to load survey");
    survey = await res.json();
    currentLocale = survey.resolved_locale || survey.default_locale || "en";
    document.documentElement.lang = currentLocale;

    // Check for any previously saved opt-in local draft
    const saved = loadLocalDraft();
    if (saved) {
      if (survey.status !== "open") {
        staleDraftNotice = "closed";
        clearLocalDraft(false);
      } else if (saved.schema_version !== survey.schema_version) {
        staleDraftNotice = "version_changed";
        clearLocalDraft(false);
      } else {
        answers = saved.answers || {};
        idempotencyKey = saved.idempotency_key || makeUuid();
        saveDraftEnabled = true;
        draftExpiresAt = saved.expires_at;
        if (!initialLangParam && saved.locale) {
          const valid = (survey.available_locales || []).some((l) => l.code === saved.locale);
          if (valid) currentLocale = saved.locale;
        }
      }
    }

    syncTopNav();
    renderIntro();
  } catch (err) {
    root.innerHTML = `<div class="card notice notice-danger">Error loading survey: ${esc(err.message)}</div>`;
  }
})();
