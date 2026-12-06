// Screenshots for the README, taken from the running app (API on :8000, frontend on :3000).
// Usage: BASE=http://127.0.0.1:3000 npm run readme-shots   → docs/images/*.png
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = (process.env.BASE ?? "http://127.0.0.1:3000").replace(/\/$/, "");
const OUT = process.env.OUT ?? "../docs/images";
const QUESTION = process.env.QUESTION ?? "a dataset for multi-hop question answering";
mkdirSync(OUT, { recursive: true });

// Hide the Next.js dev badge and the caret so shots look like production.
const CLEAN = "nextjs-portal{display:none!important} *{caret-color:transparent!important}";

const browser = await chromium.launch();
async function page(width, height, scale = 2) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale, colorScheme: "dark" });
  const p = await context.newPage();
  p.on("load", () => p.addStyleTag({ content: CLEAN }).catch(() => {}));
  return p;
}
const settle = (p, ms = 600) => p.waitForTimeout(ms);
const shot = async (target, name, options = {}) => {
  const p = typeof target.page === "function" ? target.page() : target;
  await p.addStyleTag({ content: CLEAN });
  await settle(p);
  await target.screenshot({ path: `${OUT}/${name}.png`, ...options });
  console.log("saved", name);
};

try {
  // 1. Home: the hero and the search composer.
  const d = await page(1440, 900);
  await d.goto(BASE, { waitUntil: "networkidle" });
  await shot(d, "home");

  // 2. Search results: found_via tags, citation path, legend.
  await d.locator("input[name=config][value=E]").check({ force: true }); // CiteHop shows citation paths
  await d.getByRole("search").locator("#q").fill(QUESTION);
  await d.getByRole("button", { name: "Find papers" }).click();
  await d.locator("li[id^=paper-]").first().waitFor({ timeout: 90_000 });
  const withPath = d.locator("li[id^=paper-]").filter({ hasText: "Citation path:" }).first();
  const target = (await withPath.count()) ? withPath : d.locator("li[id^=paper-]").first();
  await target.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await shot(d, "search-results");

  // 3. Knowledge graph around the top paper: 2 hops, then a highlighted path at 1 hop.
  const first = await d.locator("li[id^=paper-]").first().getAttribute("id");
  const corpusid = first.replace("paper-", "");
  await d.locator("li[id^=paper-]").first().getByRole("link", { name: "Explore connections" }).click();
  await d.locator(".react-flow__node").first().waitFor({ timeout: 30_000 });
  await settle(d, 1500);
  const toolbar = d.getByRole("button", { name: "Reset layout" });
  const frame = async () => {
    await toolbar.evaluate((el) => el.scrollIntoView({ block: "start" }));
    await d.mouse.wheel(0, -40);
  };
  await d.getByLabel("Depth").selectOption("2");
  await d.waitForFunction(() => document.querySelectorAll(".react-flow__node").length > 20, null, { timeout: 30_000 }).catch(() => {});
  await settle(d, 2500);
  await d.setViewportSize({ width: 1680, height: 1100 });
  await settle(d, 800);
  const canvas = d.locator(".react-flow").first();
  await canvas.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await d.getByRole("button", { name: /fit view/i }).click().catch(() => {});
  await settle(d, 600);
  await d.getByRole("button", { name: /zoom in/i }).click().catch(() => {});
  await settle(d, 800);
  await shot(canvas, "graph");
  await d.setViewportSize({ width: 1440, height: 900 });
  await d.getByLabel("Depth").selectOption("1");
  await d.waitForFunction(() => document.querySelectorAll(".react-flow__node").length < 20, null, { timeout: 30_000 }).catch(() => {});
  await settle(d, 2000);
  await d.locator(`.react-flow__node[data-id="paper:${corpusid}"]`).click();
  await d.getByRole("button", { name: "Set as path start" }).click();
  await d.locator(".react-flow__node-paper").nth(1).click();
  await d.getByRole("button", { name: "Set as path end" }).click();
  await d.getByRole("button", { name: "Find path" }).click();
  await d.locator(".citehop-path-edge").first().waitFor({ state: "attached", timeout: 15_000 }).catch(() => {});
  await frame();
  await shot(d, "graph-path");

  // 4. A paper page from the library.
  await d.goto(`${BASE}/library/${corpusid}`, { waitUntil: "networkidle" });
  await shot(d, "paper");

  // 5. Dashboard: the test split table (wider, so the latency column fits).
  await d.setViewportSize({ width: 1680, height: 1000 });
  await d.goto(`${BASE}/dashboard`, { waitUntil: "networkidle" });
  await d.getByText("LitSearch evaluation").first().evaluate((el) => el.scrollIntoView({ block: "start" }));
  await d.mouse.wheel(0, -24);
  await shot(d, "dashboard");

  // 6. Phone: search at 390 px.
  const m = await page(390, 844, 3);
  await m.goto(`${BASE}/?q=${encodeURIComponent(QUESTION)}`, { waitUntil: "networkidle" });
  await m.locator("li[id^=paper-]").first().waitFor({ timeout: 90_000 });
  await m.getByText(/ranked papers/).first().evaluate((el) => el.scrollIntoView({ block: "start" }));
  await m.mouse.wheel(0, -16);
  await shot(m, "mobile");
} finally {
  await browser.close();
}
