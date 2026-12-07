(function () {
  const { url, esc, toast } = window.PP;
  const authCard = document.getElementById("auth-card");
  const adminApp = document.getElementById("admin-app");
  const authForm = document.getElementById("auth-form");
  const authError = document.getElementById("auth-error");
  const logoutBtn = document.getElementById("logout-btn");

  const defaultUsername = (window.__APP_CONFIG__ && window.__APP_CONFIG__.adminUsername) || "admin-surveys";
  let adminUser = sessionStorage.getItem("pp_admin_user") || localStorage.getItem("pp_admin_user") || defaultUsername;
  let apiKey = sessionStorage.getItem("pp_admin_key") || localStorage.getItem("pp_admin_key") || "";

  let activeTab = "surveys";
  let surveysCache = [];
  let archivedCache = [];
  let reviewResponses = [];
  let reviewSlug = null;
  let reviewMode = "pilot";
  let reviewData = null;

  function authHeaders(extra = {}) {
    return {
      "X-Admin-User": adminUser,
      "X-API-Key": apiKey,
      ...extra,
    };
  }

  // Shared context for the editor & feedback modules
  const ctx = {
    api(path, opts = {}) {
      return fetch(url(path), {
        ...opts,
        headers: authHeaders(opts.body ? { "Content-Type": "application/json" } : {}),
      });
    },
    refreshSurveys: () => refreshSurveys(),
    openHistory: (slug) => window.PPAdminHistory.open(slug),
    rerender: () => renderAdmin(),
    setTab(tab) {
      activeTab = tab;
      renderAdmin();
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    async fork(slug) {
      const newSlug = (prompt(`Fork "${slug}" into a new draft survey.\nNew URL slug:`, `${slug}-v2`) || "").trim();
      if (!newSlug) return;
      const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/fork`, {
        method: "POST",
        body: JSON.stringify({ new_slug: newSlug }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const d = data.detail;
        return toast(typeof d === "string" ? d : (Array.isArray(d) && d[0] && d[0].msg) || "Fork failed");
      }
      toast(`Forked into /${data.slug} (draft)`);
      await refreshSurveys();
      await window.PPAdminEditor.open(data.slug);
    },
  };
  window.PPAdminEditor.init(ctx);
  window.PPAdminFeedback.init(ctx);
  window.PPAdminLogic.init(ctx);
  window.PPAdminHistory.init(ctx);

  async function verifyCredentials(user, key) {
    const res = await fetch(url("/api/admin/verify"), {
      headers: { "X-Admin-User": user, "X-API-Key": key },
    });
    return res.ok;
  }

  async function unlock(user, key, remember) {
    const ok = await verifyCredentials(user, key);
    if (!ok) {
      authError.textContent = "Invalid username or API key. Check ADMIN_USERNAME and ADMIN_API_KEY in .env.";
      authError.style.display = "block";
      return false;
    }
    adminUser = user;
    apiKey = key;
    sessionStorage.setItem("pp_admin_user", user);
    sessionStorage.setItem("pp_admin_key", key);
    if (remember) {
      localStorage.setItem("pp_admin_user", user);
      localStorage.setItem("pp_admin_key", key);
    }
    authCard.style.display = "none";
    adminApp.style.display = "block";
    logoutBtn.style.display = "inline-flex";
    await refreshSurveys();
    renderAdmin();
    return true;
  }

  logoutBtn.addEventListener("click", () => {
    apiKey = "";
    sessionStorage.removeItem("pp_admin_key");
    sessionStorage.removeItem("pp_admin_user");
    localStorage.removeItem("pp_admin_key");
    localStorage.removeItem("pp_admin_user");
    adminApp.style.display = "none";
    authCard.style.display = "block";
    logoutBtn.style.display = "none";
    document.getElementById("api-key-input").value = "";
  });

  authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.style.display = "none";
    const user = document.getElementById("admin-username-input").value.trim();
    const key = document.getElementById("api-key-input").value.trim();
    const remember = document.getElementById("remember-key").checked;
    await unlock(user, key, remember);
  });

  async function refreshSurveys() {
    const [res, arch] = await Promise.all([
      fetch(url("/api/surveys"), { headers: authHeaders() }),
      fetch(url("/api/admin/archived-surveys"), { headers: authHeaders() }),
    ]);
    if (res.ok) surveysCache = await res.json();
    if (arch.ok) archivedCache = await arch.json();
  }

  async function openReview(slug, mode) {
    reviewSlug = slug;
    reviewMode = mode || "pilot";
    activeTab = "review";
    const res = await fetch(
      url(`/api/admin/surveys/${encodeURIComponent(slug)}/review?dataset_mode=${encodeURIComponent(reviewMode)}`),
      { headers: authHeaders() }
    );
    reviewData = res.ok ? await res.json() : null;
    const rr = await fetch(
      url(`/api/admin/surveys/${encodeURIComponent(slug)}/responses?dataset_mode=${encodeURIComponent(reviewMode)}`),
      { headers: authHeaders() }
    );
    reviewResponses = rr.ok ? (await rr.json()).responses : [];
    renderAdmin();
  }

  function renderSurveysTab() {
    const origin = window.location.origin;
    const newBtn = `
      <div class="btn-row" style="margin:0 0 1rem;">
        <button type="button" class="btn btn-primary" data-new-survey>+ New survey</button>
      </div>`;
    return newBtn + surveysCache
      .map((s) => {
        const baseSurveyUrl = `${origin}${url(`/s/${encodeURIComponent(s.slug)}`)}`;
        const resUrl = url(`/s/${encodeURIComponent(s.slug)}/results`);
        return `
          <div class="card">
            <div class="badge-row">
              <span class="badge badge-${esc(s.status)}">${esc(s.status)}</span>
              <span class="badge badge-accent">Mode: ${esc(s.dataset_mode)}</span>
              <span class="badge">v${esc(s.schema_version)}</span>
              <span class="badge" title="Test-run responses. Kept separately and left out of live results.">Pilot: ${s.pilot_response_count}</span>
              <span class="badge">Live: ${s.live_response_count}</span>
              ${s.ready_for_review ? `<span class="badge badge-open">Ready for review</span>` : ""}
              ${s.feedback_enabled ? `<span class="badge badge-accent">Review page open · ${s.feedback_count} review(s)</span>` : s.feedback_count ? `<span class="badge">${s.feedback_count} review(s)</span>` : ""}
              ${s.share_enabled ? `<span class="badge">Share button on</span>` : ""}
              ${s.results_signup_enabled || s.results_signup_count ? `<span class="badge" title="People who asked to get the results by email">📬 ${s.results_signup_count} want results</span>` : ""}
              ${s.forked_from ? `<span class="badge">forked from /${esc(s.forked_from)}</span>` : ""}
              <span class="badge">${s.has_published_snapshot ? "Snapshot published" : "Unpublished"}</span>
            </div>
            <h3>${esc(s.title)} <span class="subtle">(/${esc(s.slug)})</span></h3>
            <p class="subtle">${esc(s.description || "")}</p>
            <div class="btn-row">
              <button type="button" class="btn btn-primary btn-sm" data-edit="${esc(s.slug)}">Edit</button>
              <button type="button" class="btn btn-secondary btn-sm" data-fork="${esc(s.slug)}">Fork</button>
              <button type="button" class="btn btn-secondary btn-sm" data-feedback="${esc(s.slug)}">Feedback (${s.feedback_count})</button>
              <button type="button" class="btn btn-secondary btn-sm" data-logic="${esc(s.slug)}">Logic check</button>
              <button type="button" class="btn btn-secondary btn-sm" data-review="${esc(s.slug)}" data-mode="${esc(s.dataset_mode)}">Review &amp; Publish</button>
              <a class="btn btn-secondary btn-sm" href="${url(`/s/${encodeURIComponent(s.slug)}`)}">Open Form</a>
              <a class="btn btn-secondary btn-sm" href="${resUrl}">Public Results Page</a>
              <button type="button" class="btn btn-secondary btn-sm" data-toggle-mode="${esc(s.slug)}" data-cur-mode="${esc(s.dataset_mode)}">
                Switch to ${s.dataset_mode === "pilot" ? "live" : "pilot"} mode
              </button>
              <button type="button" class="btn btn-secondary btn-sm" data-toggle-status="${esc(s.slug)}" data-cur="${esc(s.status)}">
                ${s.status === "open" ? "Close survey" : s.status === "draft" ? "Open for responses" : "Reopen survey"}
              </button>
              <button type="button" class="btn btn-secondary btn-sm" data-sharing="${esc(s.slug)}" data-url="${esc(baseSurveyUrl)}" title="Links per place you post, and which places brought responses">Sharing &amp; sources</button>
              ${s.feedback_enabled ? `<button type="button" class="btn btn-secondary btn-sm" data-copy="${esc(`${baseSurveyUrl}/feedback`)}">Copy review link</button>` : ""}
              ${s.results_signup_enabled || s.results_signup_count ? `<button type="button" class="btn btn-secondary btn-sm" data-signups="${esc(s.slug)}">Early-results list (${s.results_signup_count})</button>` : ""}
              <button type="button" class="btn btn-secondary btn-sm" data-history="${esc(s.slug)}" title="Every saved version, and trashed responses/reviews">History &amp; Trash</button>
              <button type="button" class="btn btn-danger btn-sm" data-archive="${esc(s.slug)}" title="Hide it everywhere. Nothing is deleted; you can restore it.">Archive</button>
            </div>
          </div>
        `;
      })
      .join("") + archivedHtml();
  }

  // Sharing & sources: one tagged link per place, responses counted per tag, and places
  // participants suggested on the thank-you screen.
  const OWNER_PLACES = ["reddit", "discord", "facebook", "x", "linkedin", "mastodon", "bluesky", "hackernews", "newsletter", "email"];
  async function openSharing(slug, surveyUrl) {
    const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/sharing`);
    if (!res.ok) return toast("Could not load sharing data");
    const data = await res.json();
    document.getElementById("sharing-dialog")?.remove();
    const dlg = document.createElement("dialog");
    dlg.id = "sharing-dialog";
    dlg.className = "card pp-dialog";
    const label = (src) =>
      src === "direct" ? "direct <span class=\"subtle\">(no tag)</span>"
      : src.startsWith("share-") ? `${esc(src)} <span class="subtle">(shared by a participant)</span>`
      : esc(src);
    const srcRows = data.sources
      .map((r) => `<tr><td>${label(r.source)}</td><td>${r.pilot}</td><td><strong>${r.live}</strong></td></tr>`)
      .join("");
    const sugRows = data.suggestions
      .map((g) => `<tr><td>${esc(g.text)}</td><td class="nowrap">${esc(g.created_on)}</td>
        <td><button type="button" class="btn btn-secondary btn-sm" data-del-sug="${g.id}">Delete</button></td></tr>`)
      .join("");
    dlg.innerHTML = `
      <h2>Sharing &amp; sources · /${esc(slug)}</h2>
      <h3>Copy a link for where you're posting</h3>
      <p class="muted">Each link carries <code>?source=&lt;place&gt;</code>, so the table below shows which places bring responses. Nothing in it identifies anyone.</p>
      <div class="btn-row">
        ${OWNER_PLACES.map((p) => `<button type="button" class="btn btn-secondary btn-sm" data-copy-place="${p}">${p}</button>`).join("")}
        <button type="button" class="btn btn-secondary btn-sm" data-copy-place="">Other…</button>
      </div>
      <h3 style="margin-top:1.2rem;">Where responses came from</h3>
      ${srcRows
        ? `<div class="table-scroll"><table class="ct-table"><thead><tr><th>Source tag</th><th>Pilot</th><th>Live</th></tr></thead><tbody>${srcRows}</tbody></table></div>
           <p class="subtle">Tip: be specific when you post in several places of one kind (<code>reddit-adhdprogrammers</code>, <code>reddit-experienceddevs</code>). Trashed responses aren't counted.</p>`
        : `<p class="subtle">No responses yet.</p>`}
      <h3 style="margin-top:1.2rem;">Places participants suggested (${data.suggestions.length})</h3>
      ${sugRows
        ? `<div class="table-scroll"><table class="ct-table records"><thead><tr><th>Suggestion</th><th>Date</th><th></th></tr></thead><tbody>${sugRows}</tbody></table></div>
           <p class="subtle">Free text from participants. Check a community's rules on surveys before posting there.</p>`
        : `<p class="subtle">None yet. They're asked on the thank-you screen when the share button is on.</p>`}
      <div class="btn-row" style="margin-top:1rem;"><button type="button" class="btn btn-secondary btn-sm" data-close>Close</button></div>`;
    document.body.appendChild(dlg);
    dlg.showModal();
    dlg.querySelector("[data-close]").addEventListener("click", () => dlg.close());
    dlg.addEventListener("close", () => dlg.remove());
    dlg.querySelectorAll("[data-copy-place]").forEach((b) =>
      b.addEventListener("click", async () => {
        let place = b.dataset.copyPlace;
        if (!place) {
          place = (prompt("Tag for this place (letters, numbers, dashes), e.g. reddit-adhdprogrammers:") || "").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "");
          if (!place) return;
        }
        const link = `${surveyUrl}?source=${encodeURIComponent(place)}`;
        await navigator.clipboard.writeText(link).catch(() => {});
        toast(`Copied ${link}`);
      })
    );
    dlg.querySelectorAll("[data-del-sug]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Delete this suggestion?")) return;
        await ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/place-suggestions/${b.dataset.delSug}`, { method: "DELETE" });
        dlg.close();
        await openSharing(slug, surveyUrl);
      })
    );
  }

  // Early-results email list: a dialog with copy-all and real deletion (emails are personal data).
  async function openSignups(slug) {
    const base = `/api/admin/surveys/${encodeURIComponent(slug)}/results-signups`;
    const res = await ctx.api(base);
    if (!res.ok) return toast("Could not load the list");
    const data = await res.json();
    document.getElementById("signups-dialog")?.remove();
    const dlg = document.createElement("dialog");
    dlg.id = "signups-dialog";
    dlg.className = "card pp-dialog";
    const rows = data.signups
      .map(
        (r) => `<tr><td>${esc(r.email)}</td><td>${esc(r.locale || "")}</td><td class="nowrap">${esc(r.created_on)}</td>
          <td><button type="button" class="btn btn-secondary btn-sm" data-del-signup="${r.id}">Delete</button></td></tr>`
      )
      .join("");
    dlg.innerHTML = `
      <h2>Early-results list · /${esc(slug)}</h2>
      <p class="muted">${data.count} ${data.count === 1 ? "person wants" : "people want"} the results by email. This list isn't connected to anyone's answers. You promised to delete it once results are sent, so use <strong>Delete all</strong> after emailing.</p>
      ${data.enabled ? "" : `<p class="notice notice-info">Sign-up is turned off for this survey (Edit → Share button &amp; early results).</p>`}
      ${rows ? `<div class="table-scroll"><table class="ct-table records"><thead><tr><th>Email</th><th>Language</th><th>Date</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` : `<p class="subtle">Nobody yet.</p>`}
      <div class="btn-row" style="margin-top:1rem;">
        ${rows ? `<button type="button" class="btn btn-primary btn-sm" data-copy-signups>Copy all emails (for BCC)</button>
        <button type="button" class="btn btn-danger btn-sm" data-del-all-signups>Delete all</button>` : ""}
        <button type="button" class="btn btn-secondary btn-sm" data-close>Close</button>
      </div>`;
    document.body.appendChild(dlg);
    dlg.showModal();
    const reload = async () => { dlg.close(); await refreshSurveys(); renderAdmin(); await openSignups(slug); };
    dlg.querySelector("[data-close]").addEventListener("click", () => dlg.close());
    dlg.addEventListener("close", () => dlg.remove());
    dlg.querySelector("[data-copy-signups]")?.addEventListener("click", async () => {
      await navigator.clipboard.writeText(data.signups.map((r) => r.email).join(", ")).catch(() => {});
      toast(`Copied ${data.count} email(s). Paste them into BCC.`);
    });
    dlg.querySelector("[data-del-all-signups]")?.addEventListener("click", async () => {
      if (!confirm(`Permanently delete all ${data.count} email(s) on this list? This can't be undone.`)) return;
      await ctx.api(base, { method: "DELETE" });
      toast("List deleted");
      await reload();
    });
    dlg.querySelectorAll("[data-del-signup]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Permanently delete this email?")) return;
        await ctx.api(`${base}/${b.dataset.delSignup}`, { method: "DELETE" });
        await reload();
      })
    );
  }

  function archivedHtml() {
    if (!archivedCache.length) return "";
    return `
      <details class="card">
        <summary><strong>Archived surveys (${archivedCache.length})</strong> <span class="subtle">· hidden everywhere, nothing deleted</span></summary>
        <div class="table-scroll" style="margin-top:0.8rem;"><table class="ct-table">
          <thead><tr><th>Survey</th><th>Responses</th><th>Reviews</th><th>Archived</th><th></th></tr></thead>
          <tbody>${archivedCache
            .map(
              (a) => `<tr>
                <td>${esc(a.title)} <span class="subtle">(/${esc(a.slug)})</span></td>
                <td>${a.response_count}</td>
                <td>${a.feedback_count}</td>
                <td>${esc(String(a.archived_at).slice(0, 10))}</td>
                <td style="white-space:nowrap;">
                  <button type="button" class="btn btn-secondary btn-sm" data-unarchive="${esc(a.slug)}">Restore</button>
                  <button type="button" class="btn btn-danger btn-sm" data-purge="${esc(a.slug)}">Delete forever</button>
                </td>
              </tr>`
            )
            .join("")}</tbody>
        </table></div>
      </details>`;
  }

  function responsesTableHtml() {
    if (!reviewResponses.length) return "";
    const preview = (answers) => {
      const e = Object.entries(answers || {});
      return e.map(([k, v]) => `<code>${esc(k)}</code>&nbsp;${esc(Array.isArray(v) ? v.join(", ") : String(v))}`).join("<br>");
    };
    return `
      <div class="card">
        <h2>Individual responses (${esc(reviewData.dataset_mode)}, ${reviewResponses.length})</h2>
        <p class="subtle">Owner-only. <strong>Hide</strong> leaves a response out of results but keeps it listed here. <strong>Trash</strong> takes it out of everything; restore it from History &amp; Trash.</p>
        <div class="table-scroll"><table class="ct-table records">
          <thead><tr><th>#</th><th></th><th>Date</th><th>Version</th><th>Lang</th><th>Source</th><th>Answers</th></tr></thead>
          <tbody>${reviewResponses
            .map(
              (r) => `<tr style="${r.is_hidden ? "opacity:0.5;" : ""}">
                <td>${r.id}${r.duplicate_signal ? ' <span title="Same network as an earlier response">⚠️</span>' : ""}</td>
                <td class="nowrap">
                  <button type="button" class="btn btn-secondary btn-sm" data-resp-hide="${r.id}" data-hidden="${r.is_hidden ? 1 : 0}">${r.is_hidden ? "Unhide" : "Hide"}</button>
                  <button type="button" class="btn btn-danger btn-sm" data-resp-trash="${r.id}">Trash</button>
                </td>
                <td class="nowrap">${esc(String(r.submitted_at).replace("T", " ").slice(0, 16))}</td>
                <td class="nowrap">v${esc(r.schema_version)}</td>
                <td>${esc(r.response_locale)}</td>
                <td>${esc(r.recruitment_source)}${r.source === "agent" ? " (agent)" : ""}</td>
                <td class="cell-answers">${preview(r.answers)}</td>
              </tr>`
            )
            .join("")}</tbody>
        </table></div>
      </div>`;
  }

  function renderReviewTab() {
    if (!reviewData) {
      return `<div class="card muted">Pick a survey from the Surveys tab and click <strong>Review &amp; Publish</strong>.</div>`;
    }
    const agg = reviewData.aggregates;
    const csvHref = url(
      `/api/admin/surveys/${encodeURIComponent(reviewData.slug)}/export?format=csv&dataset_mode=${encodeURIComponent(reviewData.dataset_mode)}`
    );
    const jsonHref = url(
      `/api/admin/surveys/${encodeURIComponent(reviewData.slug)}/export?format=json&dataset_mode=${encodeURIComponent(reviewData.dataset_mode)}`
    );

    const textCards = agg.questions
      .filter((q) => q.type === "short_text" || q.type === "long_text")
      .map(
        (q) => `
          <div class="card">
            <h3>Private responses: ${esc(q.title)} (${q.n_answered})</h3>
            ${
              q.comments && q.comments.length
                ? `<div class="comment-list">${q.comments
                    .map(
                      (c) =>
                        `<div class="comment-card">${esc(c.text)}<div class="comment-meta"><span>#${c.response_id} · ${esc(c.locale)}</span><span>${esc(c.date)}</span></div></div>`
                    )
                    .join("")}</div>`
                : `<p class="subtle">No entries yet.</p>`
            }
          </div>
        `
      )
      .join("");

    return `
      <div class="card">
        <div class="badge-row">
          <span class="badge badge-accent">Owner-only Review</span>
          <span class="badge">Dataset: ${esc(reviewData.dataset_mode)}</span>
          ${reviewData.ready_for_review ? `<span class="badge badge-open">Threshold met (${reviewData.min_responses_for_review})</span>` : ""}
        </div>
        <h2>${esc(reviewData.title)}</h2>

        <div class="btn-row">
          <button type="button" class="btn ${reviewMode === "pilot" ? "btn-primary" : "btn-secondary"} btn-sm" data-switch-mode="pilot">Pilot dataset (${reviewData.pilot_response_count})</button>
          <button type="button" class="btn ${reviewMode === "live" ? "btn-primary" : "btn-secondary"} btn-sm" data-switch-mode="live">Live dataset (${reviewData.live_response_count})</button>
          <button type="button" class="btn btn-secondary btn-sm" id="dl-csv-btn" data-href="${esc(csvHref)}">Download CSV</button>
          <button type="button" class="btn btn-secondary btn-sm" id="dl-json-btn" data-href="${esc(jsonHref)}">Download JSON</button>
        </div>

        <div class="kpi-grid">
          <div class="kpi-box"><div class="kpi-val">${agg.total_responses}</div><div class="kpi-lbl">Completed (${esc(reviewData.dataset_mode)})</div></div>
          <div class="kpi-box"><div class="kpi-val">${agg.duplicate_signal_count}</div><div class="kpi-lbl">Shared-IP quality signals</div></div>
          <div class="kpi-box"><div class="kpi-val">${reviewData.latest_published_snapshot ? `#${reviewData.latest_published_snapshot.snapshot_version}` : "None"}</div><div class="kpi-lbl">Published snapshot</div></div>
        </div>
      </div>

      <div class="card">
        <h2>Publish Dated Public Snapshot</h2>
        <p class="muted">Publishes a manually reviewed, dated snapshot to the public results URL. Small groups (&lt; threshold) are automatically suppressed and all private free-text &amp; health write-ins are omitted.</p>
        <div class="builder-row">
          <div class="field-group">
            <label class="field-label">Small-group suppression threshold</label>
            <input id="pub-threshold" class="input" type="number" min="2" max="50" value="5" />
          </div>
          <div class="field-group" style="justify-content:center;">
            <label style="display:flex;align-items:center;gap:0.45rem;cursor:pointer;">
              <input id="pub-continues" type="checkbox" checked />
              <span class="field-label" style="margin:0;">Collection continues after this snapshot</span>
            </label>
            <label style="display:flex;align-items:center;gap:0.45rem;cursor:pointer;">
              <input id="pub-excl-dup" type="checkbox" />
              <span class="field-label" style="margin:0;">Exclude shared-IP duplicate quality signals</span>
            </label>
          </div>
        </div>
        <div class="field-group">
          <label class="field-label">Human-reviewed findings summary (optional)</label>
          <textarea id="pub-summary" class="textarea" placeholder="Write key takeaways verified against the aggregate counts…"></textarea>
        </div>
        <div class="btn-row">
          <button id="publish-snapshot-btn" type="button" class="btn btn-primary">Publish Dated Snapshot (${esc(reviewData.dataset_mode)})</button>
        </div>
      </div>

      ${textCards}
      ${responsesTableHtml()}
    `;
  }

  function renderAgentTab() {
    const baseFull = `${window.location.origin}${url("")}`;
    return `
      <div class="card">
        <h2>AI Agent API &amp; OpenAPI</h2>
        <p class="muted">Point agents at <code>${esc(baseFull)}/llms.txt</code> or <code>${esc(baseFull)}/openapi.json</code> using header <code>X-API-Key</code>.</p>
        <div class="btn-row">
          <a class="btn btn-secondary btn-sm" href="${url("/llms.txt")}" target="_blank">Open llms.txt</a>
          <a class="btn btn-secondary btn-sm" href="${url("/docs")}" target="_blank">Open Swagger UI</a>
        </div>
      </div>
    `;
  }

  async function downloadAuthed(href, filename) {
    const res = await fetch(href, { headers: authHeaders() });
    if (!res.ok) return toast("Download failed");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function renderAdmin() {
    adminApp.innerHTML = `
      <div class="tabs">
        <button type="button" class="tab-btn ${activeTab === "surveys" ? "active" : ""}" data-tab="surveys">Surveys (${surveysCache.length})</button>
        <button type="button" class="tab-btn ${activeTab === "editor" ? "active" : ""}" data-tab="editor">Editor</button>
        <button type="button" class="tab-btn ${activeTab === "feedback" ? "active" : ""}" data-tab="feedback">Feedback</button>
        <button type="button" class="tab-btn ${activeTab === "logic" ? "active" : ""}" data-tab="logic">Logic check</button>
        <button type="button" class="tab-btn ${activeTab === "review" ? "active" : ""}" data-tab="review">Review &amp; Publish</button>
        <button type="button" class="tab-btn ${activeTab === "history" ? "active" : ""}" data-tab="history">History &amp; Trash</button>
        <button type="button" class="tab-btn ${activeTab === "agent" ? "active" : ""}" data-tab="agent">Agent API</button>
      </div>
      <div>${
        activeTab === "surveys"
          ? renderSurveysTab()
          : activeTab === "editor"
          ? window.PPAdminEditor.html()
          : activeTab === "feedback"
          ? window.PPAdminFeedback.html()
          : activeTab === "logic"
          ? window.PPAdminLogic.html()
          : activeTab === "review"
          ? renderReviewTab()
          : activeTab === "history"
          ? window.PPAdminHistory.html()
          : renderAgentTab()
      }</div>
    `;
    if (activeTab === "editor") window.PPAdminEditor.wire(adminApp);
    if (activeTab === "feedback") window.PPAdminFeedback.wire(adminApp);
    if (activeTab === "logic") window.PPAdminLogic.wire(adminApp);
    if (activeTab === "history") window.PPAdminHistory.wire(adminApp);

    adminApp.querySelector("[data-new-survey]")?.addEventListener("click", () => window.PPAdminEditor.open(null));
    adminApp.querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => window.PPAdminEditor.open(b.dataset.edit))
    );
    adminApp.querySelectorAll("[data-fork]").forEach((b) => b.addEventListener("click", () => ctx.fork(b.dataset.fork)));
    adminApp.querySelectorAll("[data-feedback]").forEach((b) =>
      b.addEventListener("click", () => window.PPAdminFeedback.open(b.dataset.feedback))
    );
    adminApp.querySelectorAll("[data-logic]").forEach((b) =>
      b.addEventListener("click", () => window.PPAdminLogic.open(b.dataset.logic))
    );
    adminApp.querySelectorAll("[data-sharing]").forEach((b) =>
      b.addEventListener("click", () => openSharing(b.dataset.sharing, b.dataset.url))
    );
    adminApp.querySelectorAll("[data-signups]").forEach((b) =>
      b.addEventListener("click", () => openSignups(b.dataset.signups))
    );
    adminApp.querySelectorAll("[data-history]").forEach((b) =>
      b.addEventListener("click", () => window.PPAdminHistory.open(b.dataset.history))
    );
    adminApp.querySelectorAll("[data-archive]").forEach((b) =>
      b.addEventListener("click", async () => {
        const slug = b.dataset.archive;
        if (!confirm(`Archive "${slug}"?\n\nIt disappears from the public site and this list. Its responses, reviews and history are kept, and you can restore it from "Archived surveys" at the bottom of this page.`)) return;
        const res = await ctx.api(`/api/surveys/${encodeURIComponent(slug)}`, { method: "DELETE" });
        toast(res.ok ? `Archived /${slug}` : "Archive failed");
        await refreshSurveys();
        renderAdmin();
      })
    );
    adminApp.querySelectorAll("[data-unarchive]").forEach((b) =>
      b.addEventListener("click", async () => {
        const res = await ctx.api(`/api/admin/surveys/${encodeURIComponent(b.dataset.unarchive)}/restore`, { method: "POST" });
        toast(res.ok ? `Restored /${b.dataset.unarchive}` : "Restore failed");
        await refreshSurveys();
        renderAdmin();
      })
    );
    adminApp.querySelectorAll("[data-purge]").forEach((b) =>
      b.addEventListener("click", async () => {
        const slug = b.dataset.purge;
        if (prompt(`This PERMANENTLY erases "${slug}" with all its responses, reviews, snapshots and history. It can't be undone.\nType the slug to confirm:`) !== slug) return;
        const res = await ctx.api(`/api/surveys/${encodeURIComponent(slug)}?purge=true`, { method: "DELETE" });
        toast(res.ok ? "Erased" : "Erase failed");
        await refreshSurveys();
        renderAdmin();
      })
    );
    adminApp.querySelectorAll("[data-resp-hide]").forEach((b) =>
      b.addEventListener("click", async () => {
        const hide = b.dataset.hidden !== "1";
        await ctx.api(`/api/admin/surveys/${encodeURIComponent(reviewSlug)}/responses/${b.dataset.respHide}?is_hidden=${hide}`, { method: "PATCH" });
        await refreshSurveys();
        await openReview(reviewSlug, reviewMode);
      })
    );
    adminApp.querySelectorAll("[data-resp-trash]").forEach((b) =>
      b.addEventListener("click", async () => {
        await ctx.api(`/api/admin/surveys/${encodeURIComponent(reviewSlug)}/responses/${b.dataset.respTrash}`, { method: "DELETE" });
        toast(`Response #${b.dataset.respTrash} moved to the trash`);
        await refreshSurveys();
        await openReview(reviewSlug, reviewMode);
      })
    );

    adminApp.querySelectorAll("[data-tab]").forEach((btn) =>
      btn.addEventListener("click", () => {
        activeTab = btn.dataset.tab;
        renderAdmin();
      })
    );

    adminApp.querySelectorAll("[data-review]").forEach((b) =>
      b.addEventListener("click", () => openReview(b.dataset.review, b.dataset.mode))
    );

    adminApp.querySelectorAll("[data-copy]").forEach((b) =>
      b.addEventListener("click", async () => {
        await navigator.clipboard.writeText(b.dataset.copy).catch(() => {});
        toast("Link copied!");
      })
    );

    adminApp.querySelectorAll("[data-toggle-status]").forEach((b) =>
      b.addEventListener("click", async () => {
        const next = b.dataset.cur === "open" ? "closed" : "open";
        await fetch(url(`/api/surveys/${encodeURIComponent(b.dataset.toggleStatus)}`), {
          method: "PUT",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ status: next }),
        });
        toast(`Survey marked ${next}`);
        await refreshSurveys();
        renderAdmin();
      })
    );

    adminApp.querySelectorAll("[data-toggle-mode]").forEach((b) =>
      b.addEventListener("click", async () => {
        const next = b.dataset.curMode === "pilot" ? "live" : "pilot";
        const msg =
          next === "live"
            ? `Go live with "${b.dataset.toggleMode}"?\n\nFrom now on, new responses count as real (live) data. Earlier pilot responses are kept separately and are NOT included in live results, exports or snapshots.\n\nOnce the first live response arrives, the questions lock (fork to change them). The "test run" notice disappears from the survey page.`
            : `Switch "${b.dataset.toggleMode}" back to pilot?\n\nNew responses will be stored as test-run data and participants will see a "test run" notice. Existing live responses are kept and stay live.`;
        if (!confirm(msg)) return;
        await fetch(url(`/api/surveys/${encodeURIComponent(b.dataset.toggleMode)}`), {
          method: "PUT",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ dataset_mode: next }),
        });
        toast(`Switched to ${next} dataset mode`);
        await refreshSurveys();
        renderAdmin();
      })
    );

    adminApp.querySelectorAll("[data-switch-mode]").forEach((b) =>
      b.addEventListener("click", () => openReview(reviewSlug, b.dataset.switchMode))
    );

    document.getElementById("dl-csv-btn")?.addEventListener("click", (e) => {
      downloadAuthed(e.currentTarget.dataset.href, `${reviewData.slug}-${reviewData.dataset_mode}.csv`);
    });
    document.getElementById("dl-json-btn")?.addEventListener("click", (e) => {
      downloadAuthed(e.currentTarget.dataset.href, `${reviewData.slug}-${reviewData.dataset_mode}.json`);
    });

    document.getElementById("publish-snapshot-btn")?.addEventListener("click", async () => {
      if (!confirm(`Publish a public dated snapshot for "${reviewData.slug}" (${reviewData.dataset_mode})?`)) return;
      const body = {
        dataset_mode: reviewData.dataset_mode,
        small_group_threshold: Number(document.getElementById("pub-threshold").value) || 5,
        collection_continues: document.getElementById("pub-continues").checked,
        exclude_duplicate_signals: document.getElementById("pub-excl-dup").checked,
        findings_summary: document.getElementById("pub-summary").value.trim() || null,
      };
      const res = await fetch(url(`/api/admin/surveys/${encodeURIComponent(reviewData.slug)}/snapshots`), {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(body),
      });
      if (!res.ok) return toast("Publish failed");
      toast("Dated snapshot published!");
      await refreshSurveys();
      await openReview(reviewData.slug, reviewData.dataset_mode);
    });
  }

  if (apiKey) {
    unlock(adminUser, apiKey, false);
  }
})();
