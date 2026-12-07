// Owner dashboard: read anonymous pre-survey reviews: per-question reactions and
// comments, whole-survey answers, proposed questions, and individual submissions.
(function () {
  const { esc, toast } = window.PP;

  const PROBLEM_TAGS = ["unclear", "improve", "missing_option", "too_personal", "pointless"];

  let ctx = null;
  let data = null;
  let slug = null;
  let sortBy = "order"; // "order" | "problems"

  async function open(s) {
    slug = s;
    const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/feedback`);
    data = res.ok ? await res.json() : null;
    ctx.setTab("feedback");
  }

  function problemScore(q) {
    return PROBLEM_TAGS.reduce((n, t) => n + (q.tags[t] || 0), 0);
  }

  function tagChips(q) {
    return Object.entries(q.tags)
      .filter(([, n]) => n > 0)
      .map(([t, n]) => {
        const cls = t === "good" ? "badge-open" : t === "pointless" || t === "unclear" ? "badge-closed" : "badge-accent";
        return `<span class="badge ${cls}">${esc(data.tag_labels[t] || t)}: ${n}</span>`;
      })
      .join("");
  }

  function questionCard(q, idx) {
    const comments = q.comments.length
      ? `<div class="comment-list">${q.comments
          .map(
            (c) =>
              `<div class="comment-card">${esc(c.text)}` +
              (c.seen_title ? `<div class="subtle" style="font-size:0.8rem;margin-top:0.3rem;">They saw an earlier wording: “${esc(c.seen_title)}”</div>` : "") +
              `<div class="comment-meta"><span>${c.tags.map((t) => esc(data.tag_labels[t] || t)).join(" · ") || "no tag"}</span><span>review #${c.feedback_id} · ${esc(c.date)}</span></div></div>`
          )
          .join("")}</div>`
      : "";
    return `
      <div class="card">
        <div class="badge-row">
          ${idx !== null ? `<span class="badge">#${idx + 1}</span>` : `<span class="badge badge-closed">removed from survey</span>`}
          <span class="badge">${q.n_reviewed} reaction(s)</span>
          ${tagChips(q)}
        </div>
        <h3>${esc(q.title)} <span class="subtle">(${esc(q.id)})</span></h3>
        ${comments || (q.n_reviewed ? "" : `<p class="subtle">No feedback on this question yet.</p>`)}
      </div>`;
  }

  function overallCard(q) {
    if (q.breakdown) {
      const rows = q.breakdown
        .map(
          (b) => `
            <div>
              <div class="bar-row-head"><span class="bar-row-label">${esc(b.label)}</span><span class="bar-row-stat">${b.count} (${b.pct}%)</span></div>
              <div class="bar-track"><div class="bar-fill" style="width:${b.pct}%;"></div></div>
            </div>`
        )
        .join("");
      return `<div class="card"><h3>${esc(q.title)}</h3><p class="subtle">${q.n_answered} answered</p><div class="bar-list">${rows}</div></div>`;
    }
    if (q.comments) {
      return `
        <div class="card">
          <h3>${esc(q.title)} <span class="subtle">(${q.n_answered})</span></h3>
          ${
            q.comments.length
              ? `<div class="comment-list">${q.comments
                  .map((c) => `<div class="comment-card">${esc(c.text)}<div class="comment-meta"><span>review #${c.response_id}</span><span>${esc(c.date)}</span></div></div>`)
                  .join("")}</div>`
              : `<p class="subtle">No answers yet.</p>`
          }
        </div>`;
    }
    const mean = q.mean !== undefined && q.mean !== null ? ` · mean ${q.mean}` : "";
    return `<div class="card"><h3>${esc(q.title)}</h3><p class="subtle">${q.n_answered} answered${mean}</p></div>`;
  }

  function html() {
    if (!data) {
      return `<div class="card muted">Pick a survey from the Surveys tab and click <strong>Feedback</strong>.</div>`;
    }
    const reviewUrl = `${window.location.origin}${window.PP.url(`/s/${encodeURIComponent(data.slug)}/feedback`)}`;
    const order = new Map(data.questions.map((q, i) => [q.id, i]));
    const qs = [...data.questions];
    if (sortBy === "problems") qs.sort((a, b) => problemScore(b) - problemScore(a));
    const hiddenCount = data.submissions.filter((s) => s.is_hidden).length;

    return `
      <div class="card">
        <div class="badge-row">
          <span class="badge badge-accent">Pre-survey feedback</span>
          <span class="badge ${data.feedback_enabled ? "badge-open" : "badge-closed"}">Review page ${data.feedback_enabled ? "open" : "closed"}</span>
          <span class="badge">v${esc(data.schema_version)}</span>
        </div>
        <h2>${esc(data.title)}</h2>
        <div class="kpi-grid">
          <div class="kpi-box"><div class="kpi-val">${data.total_reviews}</div><div class="kpi-lbl">Reviews</div></div>
          <div class="kpi-box"><div class="kpi-val">${data.proposals.length}</div><div class="kpi-lbl">Proposed questions</div></div>
          <div class="kpi-box"><div class="kpi-val">${hiddenCount}</div><div class="kpi-lbl">Hidden reviews</div></div>
        </div>
        <div class="btn-row">
          <button type="button" class="btn btn-primary btn-sm" data-fb="toggle">${data.feedback_enabled ? "Close review page" : "Open review page"}</button>
          <button type="button" class="btn btn-secondary btn-sm" data-fb="copy" data-link="${esc(reviewUrl)}">Copy review link</button>
          <a class="btn btn-secondary btn-sm" href="${esc(reviewUrl)}" target="_blank">Open review page</a>
          <button type="button" class="btn btn-secondary btn-sm" data-fb="edit">Edit survey</button>
          <button type="button" class="btn btn-secondary btn-sm" data-fb="download">Download JSON</button>
        </div>
      </div>

      <h2 style="margin:1.5rem 0 0.6rem;">The survey as a whole</h2>
      ${data.overall.map(overallCard).join("") || `<div class="card muted">No whole-survey questions configured.</div>`}

      ${
        data.proposals.length
          ? `<h2 style="margin:1.5rem 0 0.6rem;">Proposed questions</h2>
             <div class="card"><div class="comment-list">${data.proposals
               .map(
                 (p) =>
                   `<div class="comment-card"><strong>${esc(p.text)}</strong>` +
                   (p.why ? `<div style="margin-top:0.35rem;"><span class="subtle">Why:</span> ${esc(p.why)}</div>` : "") +
                   (p.answer_options ? `<div style="margin-top:0.35rem;"><span class="subtle">Options:</span>\n${esc(p.answer_options)}</div>` : "") +
                   `<div class="comment-meta"><span>review #${p.feedback_id}</span><span>${esc(p.date)}</span></div></div>`
               )
               .join("")}</div></div>`
          : ""
      }

      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;margin:1.5rem 0 0.6rem;">
        <h2 style="margin:0;">Question by question</h2>
        <div class="preset-row" style="margin:0;">
          <button type="button" class="chip ${sortBy === "order" ? "active" : ""}" data-fb-sort="order">Survey order</button>
          <button type="button" class="chip ${sortBy === "problems" ? "active" : ""}" data-fb-sort="problems">Most criticized first</button>
        </div>
      </div>
      ${qs.map((q) => questionCard(q, order.get(q.id))).join("")}
      ${data.retired_questions.map((q) => questionCard(q, null)).join("")}

      <h2 style="margin:1.5rem 0 0.6rem;">Individual reviews</h2>
      <div class="card">
        <p class="subtle">Hide spam or joke reviews to leave them out of the summary above. "Trash" removes a review from everything, and you can restore it from the Trash in the Surveys tab.</p>
        ${
          data.submissions.length
            ? `<div class="table-scroll"><table class="ct-table"><thead><tr><th>#</th><th>Date</th><th>Reactions</th><th>Overall</th><th>Proposals</th><th>Source</th><th></th></tr></thead><tbody>
              ${data.submissions
                .map(
                  (s) => `
                    <tr style="${s.is_hidden ? "opacity:0.5;" : ""}">
                      <td>${s.id}${s.duplicate_signal ? ' <span title="Same network as earlier reviews">⚠️</span>' : ""}</td>
                      <td>${esc(String(s.submitted_at).slice(0, 10))}</td>
                      <td>${Object.keys(s.questions).length}</td>
                      <td>${Object.keys(s.overall).length}</td>
                      <td>${s.proposals.length}</td>
                      <td>${esc(s.recruitment_source)}</td>
                      <td style="white-space:nowrap;">
                        <button type="button" class="btn btn-secondary btn-sm" data-fb-hide="${s.id}" data-hidden="${s.is_hidden ? 1 : 0}">${s.is_hidden ? "Unhide" : "Hide"}</button>
                        <button type="button" class="btn btn-danger btn-sm" data-fb-del="${s.id}">Trash</button>
                      </td>
                    </tr>`
                )
                .join("")}
              </tbody></table></div>`
            : `<p class="muted">No reviews yet. Share the review link with people who'd have opinions.</p>`
        }
      </div>
    `;
  }

  function wire(container) {
    if (!data) return;
    container.querySelectorAll("[data-fb-sort]").forEach((b) =>
      b.addEventListener("click", () => {
        sortBy = b.dataset.fbSort;
        ctx.rerender();
      })
    );
    container.querySelector('[data-fb="copy"]')?.addEventListener("click", async (e) => {
      await navigator.clipboard.writeText(e.currentTarget.dataset.link).catch(() => {});
      toast("Review link copied!");
    });
    container.querySelector('[data-fb="edit"]')?.addEventListener("click", () => window.PPAdminEditor.open(slug));
    container.querySelector('[data-fb="download"]')?.addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${slug}-feedback.json`;
      a.click();
      URL.revokeObjectURL(a.href);
    });
    container.querySelector('[data-fb="toggle"]')?.addEventListener("click", async () => {
      const cur = await (await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}`)).json();
      const res = await ctx.api(`/api/surveys/${encodeURIComponent(slug)}`, {
        method: "PUT",
        body: JSON.stringify({ feedback: { ...cur.feedback, enabled: !cur.feedback.enabled } }),
      });
      if (!res.ok) return toast("Could not update");
      toast(cur.feedback.enabled ? "Review page closed" : "Review page opened");
      await ctx.refreshSurveys();
      await open(slug);
    });
    container.querySelectorAll("[data-fb-hide]").forEach((b) =>
      b.addEventListener("click", async () => {
        const hide = b.dataset.hidden !== "1";
        await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/feedback/${b.dataset.fbHide}?is_hidden=${hide}`, { method: "PATCH" });
        await open(slug);
      })
    );
    container.querySelectorAll("[data-fb-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/feedback/${b.dataset.fbDel}`, { method: "DELETE" });
        window.PP.toast(`Review #${b.dataset.fbDel} moved to the trash`);
        await ctx.refreshSurveys();
        await open(slug);
      })
    );
  }

  window.PPAdminFeedback = {
    init(c) {
      ctx = c;
    },
    open,
    html,
    wire,
  };
})();
