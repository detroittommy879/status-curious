(async function () {
  const { url, esc } = window.PP;
  const listEl = document.getElementById("survey-list");

  try {
    const res = await fetch(url("/api/surveys"));
    if (!res.ok) throw new Error("Failed to load surveys");
    const surveys = await res.json();

    if (!surveys.length) {
      listEl.innerHTML = `
        <div class="card">
          <h2>No active surveys yet</h2>
          <p class="muted">Create a survey in the <a href="${url("/admin-surveys")}">Owner Dashboard</a> or via the Agent API.</p>
        </div>
      `;
      return;
    }

    listEl.innerHTML = surveys
      .map((s) => {
        const isDraft = s.status === "draft";
        const badgeClass = isDraft ? "badge-draft" : s.status === "open" ? "badge-open" : "badge-closed";
        const statusLabel = isDraft ? "In the making" : s.status === "open" ? "Open" : "Closed";
        const surveyHref = url(`/s/${encodeURIComponent(s.slug)}`);
        const resultsHref = url(`/s/${encodeURIComponent(s.slug)}/results`);
        const langs = (s.available_locales || []).map((l) => l.native_label).join(" · ");
        return `
          <article class="card survey-card">
            <div>
              <div class="badge-row">
                <span class="badge ${badgeClass}">${statusLabel}</span>
                ${s.status === "open" && s.dataset_mode === "pilot" ? `<span class="badge badge-draft" title="Answers help test the survey and won't be counted in the final results">🧪 Test run</span>` : ""}
                ${langs ? `<span class="badge">${esc(langs)}</span>` : ""}
                ${isDraft ? "" : `<span class="badge">${s.has_published_snapshot ? "Summary published" : "Results pending review"}</span>`}
                ${s.feedback_enabled ? `<span class="badge badge-accent">Feedback wanted</span>` : ""}
              </div>
              <h2><a href="${surveyHref}" style="color:inherit;">${esc(s.title)}</a></h2>
              <p class="muted">${esc(s.description || "")}</p>
            </div>
            <div class="btn-row" style="margin-top:0.25rem;">
              ${isDraft ? "" : `<a class="btn btn-primary" href="${surveyHref}">${s.status === "open" ? "Open survey" : "View survey"}</a>`}
              ${s.feedback_url ? `<a class="btn ${isDraft ? "btn-primary" : "btn-secondary"}" href="${esc(s.feedback_url)}">Review the questions</a>` : ""}
              ${isDraft ? "" : `<a class="btn btn-secondary" href="${resultsHref}">Results status</a>`}
            </div>
            ${s.share ? `
            <div class="index-share">
              <div>
                <strong>Know someone who fits?</strong>
                ${s.share.target_group ? `<span class="subtle">${esc(s.share.target_group)}</span>` : ""}
              </div>
              <div class="btn-row">
                <button type="button" class="btn btn-secondary btn-sm" data-share-native data-slug="${esc(s.slug)}" hidden>Share…</button>
                <button type="button" class="btn btn-secondary btn-sm" data-share-copy data-slug="${esc(s.slug)}">Copy link to share</button>
              </div>
            </div>` : ""}
          </article>
        `;
      })
      .join("");

    // Share buttons: the native share sheet on phones, copy-to-clipboard everywhere.
    // Links are tagged ?source=share-index so you can see how many came from here.
    const bySlug = Object.fromEntries(surveys.map((s) => [s.slug, s]));
    const shareData = (slug) => {
      const s = bySlug[slug];
      const link = window.PP.shareLink(`/s/${encodeURIComponent(slug)}`, "index");
      return { title: s.title, text: (s.share && s.share.message) || s.title, link };
    };
    listEl.querySelectorAll("[data-share-native]").forEach((b) => {
      if (typeof navigator.share !== "function") return;
      b.hidden = false;
      b.addEventListener("click", () => {
        const d = shareData(b.dataset.slug);
        navigator.share({ title: d.title, text: d.text, url: d.link }).catch(() => {});
      });
    });
    listEl.querySelectorAll("[data-share-copy]").forEach((b) =>
      b.addEventListener("click", async () => {
        const d = shareData(b.dataset.slug);
        await navigator.clipboard.writeText(`${d.text}\n${d.link}`).catch(() => {});
        window.PP.toast("Link copied. Paste it wherever you like.");
      })
    );
  } catch (err) {
    listEl.innerHTML = `<div class="card notice notice-danger">Could not load surveys: ${esc(err.message)}</div>`;
  }
})();
