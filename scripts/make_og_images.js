// Renders the link-preview images (1200 × 630 PNG) from static/og/card.html.
//
//   cd tests/e2e && npm install            # once: installs Playwright
//   node ../../scripts/make_og_images.js   # needs a running server; see SURVEYS_URL below
//
// Writes static/og/default.png (brand only) and static/og/<slug>.png for every open survey.
// Survey pages use static/og/<slug>.png when it exists, otherwise default.png.
// Env: SURVEYS_URL (default http://127.0.0.1:3777/surveys), CHROMIUM_PATH (optional),
//      OG_HOST (text in the bottom-right corner, e.g. "surveys.example.com"), OG_VARIANT (neon|aurora|ember|mono)
const path = require("path");
const { chromium } = require(require.resolve("playwright", { paths: [path.join(__dirname, "../tests/e2e"), process.cwd()] }));

const BASE = (process.env.SURVEYS_URL || "http://127.0.0.1:3777/surveys").replace(/\/$/, "");
const OUT = path.join(__dirname, "../static/og");
const HOST = process.env.OG_HOST || "";
const VARIANT = process.env.OG_VARIANT || "neon";

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
  async function render(file, params) {
    const qs = new URLSearchParams({ variant: VARIANT, host: HOST, ...params });
    await page.goto(`${BASE}/static/og/card.html?${qs}`);
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(1600); // let the emblem reach a nice frame
    await page.screenshot({ path: path.join(OUT, file), type: "png" });
    console.log("wrote", file);
  }
  await render("default.png", {});
  const surveys = await (await fetch(`${BASE}/api/surveys`)).json();
  for (const s of surveys.filter((x) => x.status === "open")) {
    const langs = (s.available_locales || []).map((l) => l.native_label).join(" · ");
    await render(`${s.slug}.png`, { title: s.title, kicker: "Quick anonymous survey", foot: langs });
  }
  await browser.close();
})();
