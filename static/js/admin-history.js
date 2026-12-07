// Owner dashboard: "History & Trash" tab.
// Every saved version of a survey (restore any of them), plus trashed responses and reviews.
// Nothing here deletes data unless the owner explicitly chooses "Delete forever" on something
// that is already in the trash.
(function () {
  const { esc, toast } = window.PP;
  let ctx = null;
  let slug = null;
  let revisions = [];
  let trash = { responses: [], feedback: [] };
  let viewing = null; // { revision, definition }

  async function open(s) {
    slug = s;
    viewing = null;
    const [r1, r2] = await Promise.all([
      ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/revisions`),
      ctx.api(`/api/admin/surveys/${encodeURIComponent(slug)}/trash`),
    ]);
    if (!r1.ok) return toast("Could not load history");
    revisions = (await r1.json()).revisions;
    trash = r2.ok ? await r2.json() : { responses: [], feedback: [] };
    ctx.setTab("history");
  }

  function answersPreview(answers) {
    const entries = Object.entries(answers || {});
    return entries
      .slice(0, 6)
      .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`)
      .join(" · ") + (entries.length > 6 ? ` · … (${entries.length} answers)` : "");
  }

  function html() {
    if (!slug) {
      return `<div class="card muted">Pick a survey from the Surveys tab and click <strong>History</strong>.</div>`;
    }
    const revRows = revisions
      .map(
        (r, i) => `
        <tr>
          <td>#${r.revision}${i === 0 ? ' <span class="badge badge-open">current</span>' : ""}</td>
          <td>${esc(String(r.created_at).replace("T", " ").slice(0, 16))}</td>
          <td>v${esc(r.schema_version)}</td>
          <td>${r.question_count}</td>
          <td>${esc(r.note)}</td>
          <td style="white-space:nowrap;">
            <button type="button" class="btn btn-secondary btn-sm" data-rev-view="${r.revision}">View</button>
            ${i === 0 ? "" : `<button type="button" class="btn btn-secondary btn-sm" data-rev-restore="${r.revision}">Restore</button>`}
          </td>
        </tr>`
      )
      .join("");

    const respRows = trash.responses
      .map(
        (r) => `
        <tr>
          <td>#${r.id}</td>
          <td>${esc(r.dataset_mode)}</td>
          <td class="nowrap">${esc(String(r.submitted_at).slice(0, 10))}</td>
          <td class="cell-answers">${esc(answersPreview(r.answers))}</td>
          <td style="white-space:nowrap;">
            <button type="button" class="btn btn-secondary btn-sm" data-resp-restore="${r.id}">Restore</button>
            <button type="button" class="btn btn-danger btn-sm" data-resp-purge="${r.id}">Delete forever</button>
          </td>
        </tr>`
      )
      .join("");

    const fbRows = trash.feedback
      .map(
        (f) => `
        <tr>
          <td>#${f.id}</td>
          <td>${esc(String(f.submitted_at).slice(0, 10))}</td>
          <td>${Object.keys(f.questions).length} reaction(s), ${f.proposals.length} proposal(s)</td>
          <td style="white-space:nowrap;">
            <button type="button" class="btn btn-secondary btn-sm" data-fb-restore="${f.id}">Restore</button>
            <button type="button" class="btn btn-danger btn-sm" data-fb-purge="${f.id}">Delete forever</button>
          </td>
        </tr>`
      )
      .join("");

    return `
      <div class="card">
        <div class="badge-row"><span class="badge badge-accent">History &amp; Trash</span><span class="badge">/${esc(slug)}</span></div>
        <h2>Version history</h2>
        <p class="muted">Every save is kept. <strong>Restore</strong> brings back that version's questions, texts and settings as a <em>new</em> version, so nothing in between is lost. It doesn't change whether the survey is open or closed, or pilot or live. Questions that are locked by live responses stay locked.</p>
        <div class="table-scroll"><table class="ct-table">
          <thead><tr><th>Version</th><th>Saved (UTC)</th><th>Schema</th><th>Questions</th><th>What happened</th><th></th></tr></thead>
          <tbody>${revRows}</tbody>
        </table></div>
        ${
          viewing
            ? `<h3 style="margin-top:1rem;">Version #${viewing.revision} (v${esc(viewing.schema_version)})</h3>
               <ol class="subtle">${viewing.definition.questions.map((q) => `<li><code>${esc(q.id)}</code>: ${esc(q.title)}</li>`).join("")}</ol>
               <details><summary>Full definition (JSON)</summary><pre class="code-block" style="max-height:420px;overflow:auto;">${esc(JSON.stringify(viewing.definition, null, 2))}</pre></details>`
            : ""
        }
      </div>

      <div class="card">
        <h2>Trash</h2>
        <p class="muted">Trashed responses and reviews are left out of every count, export and snapshot, but they're kept. Restore puts one back. <strong>Delete forever</strong> is the only thing that really erases data (for example, when a participant asks for their answers to be removed).</p>
        <h3>Responses (${trash.responses.length})</h3>
        ${
          respRows
            ? `<div class="table-scroll"><table class="ct-table records"><thead><tr><th>#</th><th>Dataset</th><th>Date</th><th>Answers</th><th></th></tr></thead><tbody>${respRows}</tbody></table></div>`
            : `<p class="subtle">Empty.</p>`
        }
        <h3>Reviews (${trash.feedback.length})</h3>
        ${
          fbRows
            ? `<div class="table-scroll"><table class="ct-table records"><thead><tr><th>#</th><th>Date</th><th>Content</th><th></th></tr></thead><tbody>${fbRows}</tbody></table></div>`
            : `<p class="subtle">Empty.</p>`
        }
      </div>
    `;
  }

  async function act(path, method, okMsg) {
    const res = await ctx.api(path, { method });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const d = data.detail;
      toast(typeof d === "string" ? d : "That didn't work");
      return false;
    }
    if (okMsg) toast(okMsg);
    await ctx.refreshSurveys();
    await open(slug);
    return data;
  }

  function wire(container) {
    const base = `/api/admin/surveys/${encodeURIComponent(slug)}`;
    container.querySelectorAll("[data-rev-view]").forEach((b) =>
      b.addEventListener("click", async () => {
        const res = await ctx.api(`${base}/revisions/${b.dataset.revView}`);
        if (!res.ok) return toast("Could not load that version");
        const rev = await res.json();
        viewing = { revision: rev.revision, schema_version: rev.schema_version, definition: rev.definition };
        ctx.rerender();
      })
    );
    container.querySelectorAll("[data-rev-restore]").forEach((b) =>
      b.addEventListener("click", async () => {
        const n = b.dataset.revRestore;
        if (!confirm(`Restore version #${n}? The current version stays in the history, so you can undo this.`)) return;
        const data = await act(`${base}/revisions/${n}/restore`, "POST", `Restored version #${n}`);
        if (data && data.translation_warning) {
          alert(`Heads-up: the ${data.translation_warning.locales.join(", ")} translation(s) may not match the restored wording of: ${data.translation_warning.question_ids.join(", ")}.`);
        }
      })
    );
    container.querySelectorAll("[data-resp-restore]").forEach((b) =>
      b.addEventListener("click", () => act(`${base}/responses/${b.dataset.respRestore}/restore`, "POST", "Response restored"))
    );
    container.querySelectorAll("[data-resp-purge]").forEach((b) =>
      b.addEventListener("click", () => {
        if (!confirm(`Permanently erase response #${b.dataset.respPurge}? This can't be undone.`)) return;
        act(`${base}/responses/${b.dataset.respPurge}?purge=true`, "DELETE", "Response erased");
      })
    );
    container.querySelectorAll("[data-fb-restore]").forEach((b) =>
      b.addEventListener("click", () => act(`${base}/feedback/${b.dataset.fbRestore}/restore`, "POST", "Review restored"))
    );
    container.querySelectorAll("[data-fb-purge]").forEach((b) =>
      b.addEventListener("click", () => {
        if (!confirm(`Permanently erase review #${b.dataset.fbPurge}? This can't be undone.`)) return;
        act(`${base}/feedback/${b.dataset.fbPurge}?purge=true`, "DELETE", "Review erased");
      })
    );
  }

  window.PPAdminHistory = {
    init(c) {
      ctx = c;
    },
    open,
    html,
    wire,
  };
})();
