(async function () {
  const { url, esc, toast, getSlugFromPath } = window.PP;
  const root = document.getElementById("results-root");
  const takeLink = document.getElementById("take-survey-link");
  const langSelect = document.getElementById("results-lang-select");

  const slug = getSlugFromPath();
  if (!slug) {
    root.innerHTML = `<div class="card notice notice-danger">Invalid results URL.</div>`;
    return;
  }

  const params = new URLSearchParams(window.location.search);
  let currentLocale = params.get("lang") || "";

  function renderSuppressed(threshold) {
    return `<span class="badge">${esc(window.t(currentLocale, "suppressed_label", { n: threshold }))}</span>`;
  }

  function renderPublishedQuestion(q, threshold) {
    const metaLine = window.t(currentLocale, "eligible_meta", {
      answered: q.n_answered,
      eligible: q.n_eligible,
      skipped: q.n_skipped,
      not_shown: q.n_not_shown,
    });

    if (q.type === "scale") {
      const cols = (q.distribution || [])
        .map((d) => {
          const label = d.suppressed ? `< ${threshold}` : `${d.count}`;
          const hPct = d.suppressed || !d.pct ? 4 : Math.max(8, Math.round(d.pct));
          return `
            <div class="hist-col">
              <span class="hist-count">${esc(label)}</span>
              <div class="hist-bar-slot"><div class="hist-bar" style="height:${hPct}%;"></div></div>
              <span class="hist-val">${d.value}</span>
            </div>
          `;
        })
        .join("");

      const naStat = q.n_na
        ? `<p class="subtle" style="margin-top:0.65rem;">${esc(q.scale_na_label)}: ${
            q.n_na.suppressed ? window.t(currentLocale, "suppressed_label", { n: threshold }) : `${q.n_na.count} (${q.n_na.pct}%)`
          }</p>`
        : "";

      return `
        <section class="card">
          <div class="badge-row">
            ${q.mean !== null ? `<span class="badge badge-accent">Mean: ${q.mean} / ${q.scale_max}</span>` : ""}
            ${q.median !== null ? `<span class="badge">Median: ${q.median}</span>` : ""}
            <span class="badge">Rated: ${q.n_rated}</span>
          </div>
          <h2>${esc(q.title)}</h2>
          <p class="subtle">${esc(metaLine)}</p>
          <div class="hist-wrap">${cols}</div>
          <div class="scale-labels">
            <span>${esc(q.scale_min_label || String(q.scale_min))}</span>
            <span>${esc(q.scale_mid_label || "")}</span>
            <span>${esc(q.scale_max_label || String(q.scale_max))}</span>
          </div>
          ${naStat}
        </section>
      `;
    }

    if (q.type === "single_choice" || q.type === "multi_choice") {
      const rows = (q.breakdown || [])
        .map((b) => {
          if (b.suppressed) {
            return `
              <div>
                <div class="bar-row-head">
                  <span class="bar-row-label">${esc(b.label)}</span>
                  <span class="bar-row-stat">${renderSuppressed(threshold)}</span>
                </div>
                <div class="bar-track"><div class="bar-fill" style="width:0%;"></div></div>
              </div>
            `;
          }
          return `
            <div>
              <div class="bar-row-head">
                <span class="bar-row-label">${esc(b.label)}</span>
                <span class="bar-row-stat">${b.count} (${b.pct}%)</span>
              </div>
              <div class="bar-track"><div class="bar-fill" style="width:${b.pct}%;"></div></div>
            </div>
          `;
        })
        .join("");

      return `
        <section class="card">
          <h2>${esc(q.title)}</h2>
          <p class="subtle">${esc(metaLine)}</p>
          <div class="bar-list">${rows}</div>
        </section>
      `;
    }

    return `
      <section class="card">
        <h2>${esc(q.title)}</h2>
        <p class="subtle">${esc(metaLine)}</p>
        <p class="muted" style="margin-top:0.4rem;">${esc(window.t(currentLocale, "private_omitted_note"))}</p>
      </section>
    `;
  }

  async function loadResults(lang) {
    try {
      const qs = lang ? `?lang=${encodeURIComponent(lang)}` : "";
      const res = await fetch(url(`/api/surveys/${encodeURIComponent(slug)}/results${qs}`));
      if (res.status === 404) {
        root.innerHTML = `<div class="card"><h1>Survey not found</h1></div>`;
        return;
      }
      if (!res.ok) throw new Error("Failed to load results status");
      const data = await res.json();
      currentLocale = data.resolved_locale || "en";
      document.documentElement.lang = currentLocale;

      if (takeLink) {
        takeLink.href = url(`/s/${encodeURIComponent(slug)}?lang=${encodeURIComponent(currentLocale)}`);
        takeLink.textContent = window.t(currentLocale, "take_survey");
      }

      const locales = data.available_locales || [];
      if (langSelect && locales.length > 1) {
        langSelect.innerHTML = locales
          .map(
            (l) =>
              `<option value="${esc(l.code)}" ${l.code === currentLocale ? "selected" : ""}>${esc(l.native_label)}</option>`
          )
          .join("");
        langSelect.style.display = "inline-flex";
      }

      const permanentUrl = `${window.location.origin}${url(`/s/${encodeURIComponent(slug)}/results`)}`;

      // UNPUBLISHED: strictly zero live counts, charts, or raw data!
      if (data.publication_status !== "published" || !data.published_snapshot) {
        root.innerHTML = `
          <section class="card hero-card">
            <div class="badge-row">
              <span class="badge badge-accent">${esc(window.t(currentLocale, "results_unpublished_badge"))}</span>
            </div>
            <h1>${esc(data.title)}</h1>
            <p style="margin-top:0.65rem;">${esc(data.results_status_message)}</p>
            ${
              data.expected_update_date
                ? `<div class="notice"><span>📅</span><div><strong>${esc(window.t(currentLocale, "expected_update"))}:</strong> ${esc(data.expected_update_date)}</div></div>`
                : ""
            }
            <div class="btn-row" style="margin-top:1.15rem;">
              <button id="copy-perm-link" type="button" class="btn btn-primary">${esc(window.t(currentLocale, "copy_results_link"))}</button>
              ${
                data.status === "open"
                  ? `<a class="btn btn-secondary" href="${url(`/s/${encodeURIComponent(slug)}?lang=${encodeURIComponent(currentLocale)}`)}">${esc(window.t(currentLocale, "take_survey"))}</a>`
                  : ""
              }
            </div>
          </section>
        `;
        document.getElementById("copy-perm-link")?.addEventListener("click", async () => {
          await navigator.clipboard.writeText(permanentUrl).catch(() => {});
          toast(window.t(currentLocale, "results_link_copied"));
        });
        return;
      }

      // PUBLISHED DATED SNAPSHOT
      const snap = data.published_snapshot;
      const agg = snap.aggregates;
      const thr = snap.small_group_threshold || 5;

      const derivedHtml =
        agg.derived_adhd_autism_groups && agg.derived_adhd_autism_groups.length
          ? `
            <section class="card">
              <div class="badge-row"><span class="badge badge-accent">Exploratory</span></div>
              <h2>${esc(window.t(currentLocale, "exploratory_heading"))}: ADHD &amp; Autism</h2>
              <p class="subtle">${esc(snap.exploratory_note)}</p>
              <div class="table-scroll">
                <table class="ct-table">
                  <thead>
                    <tr>
                      <th>Group</th>
                      <th>Count</th>
                      <th>Share</th>
                      <th>Overall AI Mean (1–7)</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${agg.derived_adhd_autism_groups
                      .map(
                        (g) => `
                        <tr>
                          <td>${esc(g.label)}</td>
                          <td>${g.suppressed ? esc(`< ${thr}`) : g.count}</td>
                          <td>${g.suppressed ? "—" : `${g.pct}%`}</td>
                          <td>${g.ai_sentiment_mean !== null ? `${g.ai_sentiment_mean} (n=${g.ai_sentiment_n})` : "—"}</td>
                        </tr>
                      `
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>
            </section>
          `
          : "";

      root.innerHTML = `
        <section class="card hero-card">
          <div class="badge-row">
            <span class="badge badge-open">${esc(window.t(currentLocale, "results_published_badge"))} #${snap.snapshot_version}</span>
            <span class="badge">Published ${esc(snap.published_at.slice(0, 10))}</span>
            <span class="badge">Schema v${esc(snap.schema_version)}</span>
          </div>
          <h1>${esc(data.title)}</h1>
          <p class="muted">${esc(
            snap.collection_continues
              ? window.t(currentLocale, "collection_open_note")
              : window.t(currentLocale, "collection_closed_note")
          )}</p>

          <div class="kpi-grid">
            <div class="kpi-box">
              <div class="kpi-val">${snap.total_responses}</div>
              <div class="kpi-lbl">Completed responses in snapshot</div>
            </div>
            <div class="kpi-box">
              <div class="kpi-val">${esc((snap.collection_start || "—").slice(0, 10))}</div>
              <div class="kpi-lbl">Window start (UTC)</div>
            </div>
            <div class="kpi-box">
              <div class="kpi-val">${esc((snap.collection_end || "—").slice(0, 10))}</div>
              <div class="kpi-lbl">Window end (UTC)</div>
            </div>
          </div>

          <div class="btn-row">
            <button id="copy-perm-link" type="button" class="btn btn-secondary">${esc(window.t(currentLocale, "copy_results_link"))}</button>
            ${
              data.status === "open"
                ? `<a class="btn btn-primary" href="${url(`/s/${encodeURIComponent(slug)}?lang=${encodeURIComponent(currentLocale)}`)}">${esc(window.t(currentLocale, "take_survey"))}</a>`
                : ""
            }
          </div>
        </section>

        ${
          snap.findings_summary
            ? `
              <section class="card">
                <h2>${esc(window.t(currentLocale, "findings_heading"))}</h2>
                <p style="white-space:pre-wrap;">${esc(snap.findings_summary)}</p>
              </section>
            `
            : ""
        }

        <section class="card">
          <h2>${esc(window.t(currentLocale, "methods_heading"))}</h2>
          <p><strong>Methods:</strong> ${esc(snap.methods_note)}</p>
          <p><strong>Recruitment:</strong> ${esc(snap.recruitment_note)}</p>
          <p><strong>Limitations:</strong> ${esc(snap.limitations_note)}</p>
          <p><strong>Exploratory note:</strong> ${esc(snap.exploratory_note)}</p>
        </section>

        ${derivedHtml}

        ${(agg.questions || []).map((q) => renderPublishedQuestion(q, thr)).join("")}
      `;

      document.getElementById("copy-perm-link")?.addEventListener("click", async () => {
        await navigator.clipboard.writeText(permanentUrl).catch(() => {});
        toast(window.t(currentLocale, "results_link_copied"));
      });
    } catch (err) {
      root.innerHTML = `<div class="card notice notice-danger">Error: ${esc(err.message)}</div>`;
    }
  }

  if (langSelect) {
    langSelect.addEventListener("change", () => {
      const next = langSelect.value;
      const u = new URL(window.location.href);
      u.searchParams.set("lang", next);
      window.history.replaceState({}, "", u.toString());
      loadResults(next);
    });
  }

  loadResults(currentLocale);
})();
