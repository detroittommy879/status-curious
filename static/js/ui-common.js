// Shared participant-facing UI pieces: question controls (used by the survey and the
// feedback-review page) and the optional "share with someone who fits" card.
(function () {
  const { esc, url, toast } = window.PP;

  function explainerHtml(q) {
    return (
      q.explainer_title && q.explainer_body
        ? `
          <details class="explainer">
            <summary>${esc(q.explainer_title)}</summary>
            <div class="explainer-body">${esc(q.explainer_body)}</div>
          </details>
        `
        : ""
    );
  }

  // Inputs for one (already localized) question. `val` is the current answer, if any.
  function questionBodyHtml(q, val) {
    if (q.type === "single_choice") {
      const selectedVal = typeof val === "object" && val !== null ? val.value : val;
      const otherText = typeof val === "object" && val !== null ? val.other_text || "" : "";
      const opts = q.options
        .map(
          (o) => `
          <label class="option-item">
            <input type="radio" name="q_${esc(q.id)}" value="${esc(o.value)}" ${selectedVal === o.value ? "checked" : ""} />
            <span class="option-text">
              <span class="option-label">${esc(o.label)}</span>
              ${o.description ? `<span class="option-desc">${esc(o.description)}</span>` : ""}
            </span>
          </label>
        `
        )
        .join("");
      const otherHtml = q.allow_other
        ? `
          <label class="option-item">
            <input type="radio" name="q_${esc(q.id)}" value="__other__" ${selectedVal === "__other__" ? "checked" : ""} />
            <span class="option-text">
              <span class="option-label">${esc(q.other_label || "Something else")}</span>
            </span>
          </label>
          <div class="other-input-wrap" data-other-wrap="${esc(q.id)}" style="display:${selectedVal === "__other__" ? "block" : "none"};">
            <input type="text" class="input" aria-label="${esc(q.other_label || "Something else")}" data-other-input="${esc(q.id)}" maxlength="300" value="${esc(otherText)}" placeholder="…" />
          </div>
        `
        : "";
      return `<div class="option-list" role="group" aria-labelledby="title-${esc(q.id)}">${opts}${otherHtml}</div>`;
    } else if (q.type === "multi_choice") {
      const selectedArr = Array.isArray(val) ? val : val && Array.isArray(val.values) ? val.values : [];
      const otherText = val && typeof val === "object" && !Array.isArray(val) ? val.other_text || "" : "";
      const opts = q.options
        .map(
          (o) => `
          <label class="option-item">
            <input type="checkbox" name="q_${esc(q.id)}" value="${esc(o.value)}" data-exclusive="${o.exclusive ? "1" : "0"}" ${selectedArr.includes(o.value) ? "checked" : ""} />
            <span class="option-text">
              <span class="option-label">${esc(o.label)}</span>
              ${o.description ? `<span class="option-desc">${esc(o.description)}</span>` : ""}
            </span>
          </label>
        `
        )
        .join("");
      const otherHtml = q.allow_other
        ? `
          <label class="option-item">
            <input type="checkbox" name="q_${esc(q.id)}" value="__other__" data-exclusive="0" ${selectedArr.includes("__other__") ? "checked" : ""} />
            <span class="option-text">
              <span class="option-label">${esc(q.other_label || "Something else")}</span>
            </span>
          </label>
          <div class="other-input-wrap" data-other-wrap="${esc(q.id)}" style="display:${selectedArr.includes("__other__") ? "block" : "none"};">
            <input type="text" class="input" aria-label="${esc(q.other_label || "Something else")}" data-other-input="${esc(q.id)}" maxlength="300" value="${esc(otherText)}" placeholder="…" />
          </div>
        `
        : "";
      return `<div class="option-list" role="group" aria-labelledby="title-${esc(q.id)}">${opts}${otherHtml}</div>`;
    } else if (q.type === "scale") {
      const btns = [];
      for (let n = q.scale_min; n <= q.scale_max; n++) {
        const isSel = val === n;
        const anchor = n === q.scale_min ? q.scale_min_label
          : n === q.scale_max ? q.scale_max_label
          : n === (q.scale_min + q.scale_max) / 2 ? q.scale_mid_label : "";
        btns.push(
          `<button type="button" class="scale-btn ${isSel ? "selected" : ""}" data-scale-q="${esc(q.id)}" data-scale-val="${n}" aria-label="${esc(anchor ? `${n} — ${anchor}` : String(n))}" aria-pressed="${isSel ? "true" : "false"}">${n}</button>`
        );
      }
      const naHtml =
        q.scale_na_value && q.scale_na_label
          ? `
            <div class="scale-na-wrap">
              <button type="button" class="scale-na-btn ${val === q.scale_na_value ? "selected" : ""}" data-scale-na-q="${esc(q.id)}" data-scale-na-val="${esc(q.scale_na_value)}" aria-pressed="${val === q.scale_na_value ? "true" : "false"}">
                ${esc(q.scale_na_label)}
              </button>
            </div>
          `
          : "";
      return `
        <div class="scale-wrap">
          <div class="scale-grid" role="group" aria-label="${esc(q.title)}">${btns.join("")}</div>
          <div class="scale-labels">
            <span>${esc(q.scale_min_label || String(q.scale_min))}</span>
            <span>${esc(q.scale_mid_label || "")}</span>
            <span>${esc(q.scale_max_label || String(q.scale_max))}</span>
          </div>
          ${naHtml}
        </div>
      `;
    } else if (q.type === "short_text") {
      const strVal = typeof val === "string" ? val : "";
      return `
        <input type="text" class="input" aria-labelledby="title-${esc(q.id)}" data-text-q="${esc(q.id)}" maxlength="${q.max_length}" value="${esc(strVal)}" placeholder="${esc(q.placeholder || "")}" />
        <div class="char-counter" data-counter="${esc(q.id)}">${strVal.length} / ${q.max_length}</div>
      `;
    } else if (q.type === "long_text") {
      const strVal = typeof val === "string" ? val : "";
      return `
        <textarea class="textarea" aria-labelledby="title-${esc(q.id)}" data-text-q="${esc(q.id)}" maxlength="${q.max_length}" placeholder="${esc(q.placeholder || "")}">${esc(strVal)}</textarea>
        <div class="char-counter" data-counter="${esc(q.id)}">${strVal.length} / ${q.max_length}</div>
      `;
    }
    return "";
  }

  // Recruitment tag for links shared by participants. Keeps the channel the sharer came
  // from (share-adhd-programmers) without any per-person referral ID, so shares can be
  // counted per channel but never traced back to the person who shared.
  function shareSourceTag(currentSource) {
    const cur = (currentSource || "").toLowerCase();
    if (!cur || cur === "direct") return "share";
    if (cur === "share" || cur.startsWith("share-")) return cur;
    return `share-${cur}`.slice(0, 48).replace(/[-_]+$/, "");
  }

  function shareLink(path, currentSource, lang) {
    const u = new URL(`${window.location.origin}${url(path)}`);
    u.searchParams.set("source", shareSourceTag(currentSource));
    if (lang) u.searchParams.set("lang", lang);
    return u.toString();
  }

  // Places a sharer can pick. The link then carries ?source=share-<place>, so the owner can see
  // which places bring responses. Brand names aren't translated; the last three come from labels.
  const SHARE_PLACES = [
    ["reddit", "Reddit"], ["discord", "Discord"], ["facebook", "Facebook"], ["x", "X / Twitter"],
    ["linkedin", "LinkedIn"], ["mastodon", "Mastodon"], ["bluesky", "Bluesky"], ["hackernews", "Hacker News"],
    ["slack", "Slack"], ["group-chat", null], ["email", null], ["other", null],
  ];

  // share: { target_group, message }
  // labels: { heading, lead, privacy, share, copy } and optionally
  //   where, where_any, place_group_chat, place_email, place_other   (the "where are you sharing it?" picker)
  //   suggest_label, suggest_placeholder, suggest_btn, suggest_note  (the "know a community?" box)
  function shareCardHtml(share, labels) {
    const own = { "group-chat": labels.place_group_chat, email: labels.place_email, other: labels.place_other };
    const picker = labels.where
      ? `<label class="share-where">
          <span>${esc(labels.where)}</span>
          <select class="input" data-share-where>
            <option value="">${esc(labels.where_any)}</option>
            ${SHARE_PLACES.map(([v, l]) => `<option value="${v}">${esc(l || own[v] || v)}</option>`).join("")}
          </select>
        </label>`
      : "";
    const suggest = labels.suggest_label
      ? `<form class="share-suggest" data-suggest novalidate>
          <label for="suggest-text">${esc(labels.suggest_label)}</label>
          <div class="signup-form">
            <input id="suggest-text" class="input" maxlength="200" placeholder="${esc(labels.suggest_placeholder)}" />
            <input type="text" name="website" tabindex="-1" autocomplete="off" class="hp-field" aria-hidden="true" />
            <button type="submit" class="btn btn-secondary">${esc(labels.suggest_btn)}</button>
          </div>
          <p class="subtle" data-suggest-msg role="status" aria-live="polite">${esc(labels.suggest_note)}</p>
        </form>`
      : "";
    return `
      <section class="card share-card" aria-label="${esc(labels.heading)}">
        <h2>${esc(labels.heading)}</h2>
        ${share.target_group ? `<p class="muted">${esc(labels.lead)}</p><p class="share-target">${esc(share.target_group)}</p>` : ""}
        ${picker}
        <div class="btn-row">
          <button type="button" class="btn btn-primary" data-share-native hidden>${esc(labels.share)}</button>
          <button type="button" class="btn btn-secondary" data-share-copy>${esc(labels.copy)}</button>
        </div>
        <p class="subtle">${esc(labels.privacy)}</p>
        ${suggest}
      </section>
    `;
  }

  // onSuggest(text) -> Promise<boolean>; suggestDone / suggestError: messages
  function wireShareCard(container, { link, title, text, copiedMsg, onSuggest, suggestDone, suggestError }) {
    const where = container.querySelector("[data-share-where]");
    const currentLink = () => {
      if (!where || !where.value) return link;
      const u = new URL(link);
      u.searchParams.set("source", `share-${where.value}`);
      return u.toString();
    };
    const nativeBtn = container.querySelector("[data-share-native]");
    if (nativeBtn && typeof navigator.share === "function") {
      nativeBtn.hidden = false;
      nativeBtn.addEventListener("click", () => {
        navigator.share({ title, text, url: currentLink() }).catch(() => {});
      });
    }
    container.querySelector("[data-share-copy]")?.addEventListener("click", async () => {
      const l = currentLink();
      const full = text ? `${text}\n${l}` : l;
      await navigator.clipboard.writeText(full).catch(() => {});
      toast(copiedMsg);
    });
    const form = container.querySelector("[data-suggest]");
    if (form && onSuggest) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const input = form.querySelector("#suggest-text");
        const msg = form.querySelector("[data-suggest-msg]");
        const val = input.value.trim();
        if (val.length < 2) return input.focus();
        const btn = form.querySelector("button[type=submit]");
        btn.disabled = true;
        const ok = await onSuggest(val, form.querySelector("[name=website]").value).catch(() => false);
        if (ok) {
          input.value = "";
          msg.textContent = suggestDone;
          msg.className = "signup-done";
        } else {
          msg.textContent = suggestError;
        }
        btn.disabled = false;
      });
    }
  }

  Object.assign(window.PP, {
    explainerHtml,
    questionBodyHtml,
    shareSourceTag,
    shareLink,
    shareCardHtml,
    wireShareCard,
  });
})();
