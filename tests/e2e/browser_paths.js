#!/usr/bin/env node
// End-to-end branching check in a real browser. Nothing is submitted.
//
// 1. Proven paths: for every question, the logic checker's example answers (which the server
//    has already accepted) are entered on the real survey page. Every question card's
//    shown/hidden state must match what the server computed for those answers.
// 2. Random clicking: many random sequences of clicks, including changing and clearing earlier
//    answers. After every click, what's on screen must match the branching rules applied to the
//    answers that are on screen, and hidden questions must hold no answers.
//
// Usage (see tests/e2e/README.md):
//   SURVEYS_URL=http://127.0.0.1:3777/surveys ADMIN_API_KEY=... node tests/e2e/browser_paths.js <slug> [random-runs]
const path = require("path");
const { chromium } = require("playwright");

const BASE = (process.env.SURVEYS_URL || "http://127.0.0.1:3777/surveys").replace(/\/$/, "");
const KEY = process.env.ADMIN_API_KEY;
const USER = process.env.ADMIN_USER || "admin-surveys";
const slug = process.argv[2];
const RANDOM_RUNS = Number(process.argv[3] || 40);
const STEPS = 25;
const { computeVisibility } = require(path.join(__dirname, "../../static/js/branching.js"));

if (!slug || !KEY) {
  console.error("usage: ADMIN_API_KEY=... [SURVEYS_URL=...] node tests/e2e/browser_paths.js <slug> [random-runs]");
  process.exit(2);
}

async function getJSON(p, admin) {
  const res = await fetch(BASE + p, { headers: admin ? { "X-API-Key": KEY, "X-Admin-User": USER } : {} });
  if (!res.ok) throw new Error(`${p}: HTTP ${res.status}`);
  return res.json();
}

async function openForm(browser) {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${BASE}/s/${encodeURIComponent(slug)}?lang=en&source=e2e-test`);
  await page.click("#start-survey-btn");
  await page.waitForSelector("#survey-form");
  return { page, errors };
}

// Read the answers currently on screen, in the same shape the page submits
function readScreen(page) {
  return page.evaluate(() => {
    const out = { answers: {}, hidden: {}, hiddenWithAnswer: [] };
    document.querySelectorAll("[data-qid]").forEach((card) => {
      const id = card.dataset.qid;
      const hidden = card.classList.contains("is-hidden");
      out.hidden[id] = hidden;
      const radios = [...card.querySelectorAll('input[type="radio"]:checked')].map((i) => i.value);
      const boxes = [...card.querySelectorAll('input[type="checkbox"]:checked')].map((i) => i.value);
      const scale = card.querySelector(".scale-btn.selected, .scale-na-btn.selected");
      const text = [...card.querySelectorAll("textarea, input.input:not([data-other-input])")].map((i) => i.value.trim()).filter(Boolean);
      let ans;
      if (radios.length) ans = radios[0];
      else if (boxes.length) ans = boxes;
      else if (scale) ans = scale.dataset.scaleVal !== undefined ? Number(scale.dataset.scaleVal) : scale.dataset.scaleNaVal;
      else if (text.length) ans = text[0];
      if (ans !== undefined) {
        out.answers[id] = ans;
        if (hidden) out.hiddenWithAnswer.push(id);
      }
    });
    return out;
  });
}

async function enter(page, q, ans) {
  const card = page.locator(`[data-qid="${q.id}"]`);
  if (q.type === "single_choice" || q.type === "multi_choice") {
    const values = Array.isArray(ans) ? ans : ans && typeof ans === "object" ? ans.values || [ans.value] : [ans];
    for (const v of values) await card.locator(`input[value="${v}"]`).evaluate((el) => el.checked || el.click());
    if (values.includes("__other__")) await card.locator("[data-other-input]").fill("example");
  } else if (q.type === "scale") {
    if (typeof ans === "number") await card.locator(`[data-scale-val="${ans}"]`).click();
    else await card.locator(".scale-na-btn").click();
  } else {
    await card.locator("textarea, input.input").first().fill(String(ans));
  }
}

function diff(a, b) {
  return Object.keys(a).filter((k) => a[k] !== b[k]);
}

(async () => {
  const survey = await getJSON(`/api/surveys/${encodeURIComponent(slug)}?lang=en`);
  const report = await getJSON(`/api/admin/surveys/${encodeURIComponent(slug)}/logic-check`, true);
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
  const failures = [];

  // 1. Proven example paths
  let checked = 0;
  for (const entry of report.questions) {
    if (!entry.example_submission) continue;
    const { page, errors } = await openForm(browser);
    for (const q of survey.questions) {
      if (q.id in entry.example_submission) await enter(page, q, entry.example_submission[q.id]);
    }
    const screen = await readScreen(page);
    const expectedHidden = Object.fromEntries(survey.questions.map((q) => [q.id, !entry.visible_in_example.includes(q.id)]));
    const wrong = diff(expectedHidden, screen.hidden);
    if (wrong.length || errors.length) failures.push({ kind: "example path", for: entry.id, wrong, errors });
    checked += 1;
    await page.close();
  }
  console.log(`Proven paths: ${checked} checked, ${failures.length} mismatches`);

  // 2. Random clicking, including changing earlier answers
  let seed = 12345;
  const rand = (n) => {
    // mulberry32: small, repeatable pseudo-random numbers
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return Math.floor((((t ^ (t >>> 14)) >>> 0) / 4294967296) * n);
  };
  let steps = 0;
  const before = failures.length;
  for (let run = 0; run < RANDOM_RUNS; run++) {
    const { page, errors } = await openForm(browser);
    for (let s = 0; s < STEPS; s++) {
      const visible = await page.locator("[data-qid]:not(.is-hidden)").evaluateAll((els) => els.map((e) => e.dataset.qid));
      const pick = visible[rand(visible.length)];
      const q = survey.questions.find((x) => x.id === pick);
      if (!q) throw new Error(`no question for ${pick} (visible: ${visible.join(",")})`);
      const card = page.locator(`[data-qid="${q.id}"]`);
      if (q.type === "single_choice" || q.type === "multi_choice") {
        const inputs = card.locator("input[type=radio], input[type=checkbox]");
        const i = rand(await inputs.count());
        const input = inputs.nth(i);
        // A real click on the input (as clicking its label does): toggles checkboxes, selects radios
        await input.evaluate((el) => el.click());
        if ((await input.getAttribute("value")) === "__other__" && (await input.isChecked())) {
          await card.locator("[data-other-input]").fill("x");
        }
      } else if (q.type === "scale") {
        const btns = card.locator(".scale-btn, .scale-na-btn");
        await btns.nth(rand(await btns.count())).click();
      } else {
        await card.locator("textarea, input.input").first().fill(rand(3) ? "x" : "");
      }
      const screen = await readScreen(page);
      const expected = computeVisibility(survey.questions, screen.answers);
      const expectedHidden = Object.fromEntries(Object.entries(expected).map(([k, v]) => [k, !v]));
      const wrong = diff(expectedHidden, screen.hidden);
      if (wrong.length || screen.hiddenWithAnswer.length || errors.length) {
        failures.push({ kind: "random clicks", run, step: s, wrong, hiddenWithAnswer: screen.hiddenWithAnswer, answers: screen.answers, errors });
        break;
      }
      steps += 1;
    }
    await page.close();
  }
  console.log(`Random clicking: ${RANDOM_RUNS} runs, ${steps} clicks checked, ${failures.length - before} mismatches`);

  await browser.close();
  if (failures.length) {
    console.error(JSON.stringify(failures.slice(0, 5), null, 2));
    process.exit(1);
  }
  console.log("OK: the page shows exactly the questions the rules say it should.");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
