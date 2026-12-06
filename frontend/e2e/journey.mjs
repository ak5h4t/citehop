// M8 browser journey against the real stack: search papers → found_via tags and citation paths →
// optional answer → inspect a cited abstract → explore the knowledge graph → select a node → path
// → SQL panel → dashboard → library, plus 390 px checks. Needs the API, the frontend and the
// LitSearch data. GENERATE=1 adds one real /papers/answer call (Ollama).
// Usage: BASE=http://127.0.0.1:3000 npm run e2e
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = (process.env.BASE ?? "http://127.0.0.1:3000").replace(/\/$/, "");
const OUT = process.env.SHOTS ?? "../.context/e2e";
const QUESTION = process.env.QUESTION ?? "a dataset for multi-hop question answering";
const GENERATE = process.env.GENERATE === "1";
mkdirSync(OUT, { recursive: true });

let failures = 0;
const check = (ok, message) => {
  console.log(ok ? "ok:  " : "FAIL:", message);
  if (!ok) failures++;
};

const browser = await chromium.launch();
const errors = [];
async function page(width, height = 1000) {
  const p = await (await browser.newContext({ viewport: { width, height } })).newPage();
  p.on("pageerror", (e) => errors.push(`${p.url()} ${e.message}`));
  p.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(`${p.url()} ${m.text()}`));
  return p;
}
const overflow = (p) => p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

try {
  // 1. Search retrieves only; every result says how it was found.
  const d = await page(1440);
  let answerCalls = 0;
  d.on("request", (r) => r.url().endsWith("/api/v1/papers/answer") && answerCalls++);
  await d.goto(BASE, { waitUntil: "networkidle" });
  await d.locator("input[name=config][value=E]").check({ force: true }); // CiteHop shows citation paths
  await d.getByRole("search").locator("#q").fill(QUESTION);
  await d.getByRole("button", { name: "Find papers" }).click();
  await d.locator("li[id^=paper-]").first().waitFor({ timeout: 60_000 });
  const cards = await d.locator("li[id^=paper-]").count();
  check(cards > 0 && cards <= 10, `${cards} ranked paper cards`);
  check((await d.getByText("Found via:").count()) === cards, "every card lists how it was found");
  check((await d.getByText("Citation path:").count()) >= 1, "at least one citation path is shown (config E)");
  check(answerCalls === 0, "search does not call the generator");
  await d.screenshot({ path: `${OUT}/search-1440.png`, fullPage: true });

  // 2. Optional answer; a citation opens the stored abstract.
  if (GENERATE) {
    await d.getByRole("button", { name: "Generate answer" }).click();
    const chip = d.locator("section[aria-labelledby=answer-title] span")
      .filter({ hasText: /Answered with citations|Not enough evidence|Answer withheld|Generator unavailable/ }).first();
    await chip.waitFor({ timeout: 240_000 });
    check(answerCalls === 1, `exactly one /papers/answer call (${await chip.innerText()})`);
    const cite = d.getByRole("button", { name: /^Inspect cited abstract S\d$/ }).first();
    if (await cite.count()) {
      await cite.click();
      await d.locator("dialog[open]").waitFor();
      check((await d.locator("dialog[open]").innerText()).includes("Stored abstract"), "citation opens the stored abstract");
      await d.keyboard.press("Escape");
    }
  }

  // 3. Explore the top paper in the knowledge graph.
  const first = await d.locator("li[id^=paper-]").first().getAttribute("id");
  const corpusid = first.replace("paper-", "");
  await d.locator("li[id^=paper-]").first().getByRole("link", { name: "Explore connections" }).click();
  await d.locator(".react-flow__node").first().waitFor({ timeout: 30_000 });
  const nodes = await d.locator(".react-flow__node").count();
  check(nodes > 1, `${nodes} graph nodes around paper ${corpusid}`);
  check((await d.locator(".react-flow__node-author, .react-flow__node-venue").count()) > 0, "author and venue nodes render");
  await d.locator(`.react-flow__node[data-id="paper:${corpusid}"]`).click();
  await d.getByRole("button", { name: "Set as path start" }).click();
  const other = d.locator(".react-flow__node-paper").nth(1);
  await other.click();
  await d.getByRole("button", { name: "Set as path end" }).click();
  await d.getByRole("button", { name: "Find path" }).click();
  await d.locator(".citehop-path-edge").first().waitFor({ state: "attached", timeout: 15_000 }).catch(() => {});
  check((await d.locator(".citehop-path-edge").count()) >= 1, "the path is highlighted on the canvas");
  await d.getByText("SQL behind this view (read-only)").click();
  check((await d.locator("pre").innerText()).includes("JSON_TABLE"), "the SQL panel shows the query");
  await d.screenshot({ path: `${OUT}/graph-1440.png`, fullPage: true });

  // 4. Dashboard reads live counts and saved runs; no generation on page load.
  const callsBefore = answerCalls;
  await d.goto(`${BASE}/dashboard`, { waitUntil: "networkidle" });
  await d.getByText("Meaning search coverage").waitFor();
  check(answerCalls === callsBefore, "dashboard makes no generation call");
  await d.screenshot({ path: `${OUT}/dashboard-1440.png`, fullPage: true });

  // 5. Library list and detail.
  await d.goto(`${BASE}/library`, { waitUntil: "networkidle" });
  await d.getByText("Browse the papers").waitFor();
  await d.goto(`${BASE}/library/${corpusid}`, { waitUntil: "networkidle" });
  await d.getByText("Abstract", { exact: true }).waitFor();
  await d.screenshot({ path: `${OUT}/library-detail-1440.png`, fullPage: true });

  // 6. All four views at 390 px: no page-level horizontal scrolling.
  const m = await page(390, 844);
  for (const [name, path] of [["search", `/?q=${encodeURIComponent(QUESTION)}`], ["library", "/library"], ["graph", `/graph?node=paper:${corpusid}`], ["dashboard", "/dashboard"]]) {
    await m.goto(`${BASE}${path}`, { waitUntil: "networkidle" });
    if (name === "graph") await m.locator(".react-flow__node").first().waitFor();
    if (name === "search") await m.locator("li[id^=paper-]").first().waitFor({ timeout: 60_000 });
    check((await overflow(m)) <= 0, `${name} at 390 px has no horizontal overflow`);
    await m.screenshot({ path: `${OUT}/${name}-390.png`, fullPage: name !== "graph" });
  }
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join(" | ")}` : ""}`);
} finally {
  await browser.close();
}
console.log(failures ? `${failures} check(s) failed` : "journey passed");
process.exitCode = failures ? 1 : 0;
