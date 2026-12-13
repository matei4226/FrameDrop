// Screenshot every hero act + the dashboard at 1440 and 390. usage: BASE_URL=... OUT=dir node e2e/shots.mjs
import { chromium } from "@playwright/test";
import fs from "node:fs";
const base = process.env.BASE_URL || "http://localhost:3100";
const out = process.env.OUT || ".logs/shots";
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
for (const [name, vp, mobile] of [["d", { width: 1440, height: 900 }, false], ["m", { width: 390, height: 844 }, true]]) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, hasTouch: mobile, isMobile: mobile });
  const page = await ctx.newPage();
  const errs = [];
  page.on("pageerror", (e) => errs.push(e.message));
  page.on("console", (m) => m.type() === "error" && errs.push(m.text()));
  await page.goto(base, { waitUntil: "load" });
  await page.waitForTimeout(3500);
  await page.screenshot({ path: `${out}/${name}-act0.png` });
  const pts = [[0.2, "act1"], [0.43, "act2"], [0.52, "act3iso"], [0.6, "act3"], [0.7, "act4a"], [0.8, "act4b"], [0.9, "act5"], [0.985, "act5b"]];
  const pinLen = await page.evaluate(() => document.querySelector('.hero-wrap').offsetHeight - innerHeight);
  for (const [p, label] of pts) {
    await page.evaluate((y) => window.scrollTo(0, y), Math.round(pinLen * p));
    await page.waitForTimeout(1600);
    await page.screenshot({ path: `${out}/${name}-${label}.png` });
  }
  await page.evaluate((y) => window.scrollTo(0, y), pinLen + 200);
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${out}/${name}-hub.png` });
  await page.evaluate(() => document.querySelector("#upload").scrollIntoView());
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${out}/${name}-upload.png` });
  const ap = await ctx.newPage();
  await ap.route(/\/api\/v1\/submissions\?status=/, (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: [{ id: "s1", url: "https://www.youtube.com/watch?v=arenz7bRflw", status: "pending_review", note: "festival set" }, { id: "s2", url: "https://youtu.be/MSBs8UrKWO8", status: "pending_review" }] }) }));
  await ap.route("**/api/v1/sources", (r) => r.fulfill({ status: 201, contentType: "application/json", body: '{"id":"src5","status":"processing","stages":[{"name":"ingest","status":"done"},{"name":"detect","status":"running"}]}' }));
  await ap.goto(base + "/?admin=1", { waitUntil: "load" });
  await ap.getByTestId("admin-token").fill("demo");
  await ap.keyboard.press("Enter");
  await ap.evaluate(() => document.querySelector("#upload").scrollIntoView());
  await ap.getByTestId("link-input").fill("https://www.youtube.com/watch?v=arenz7bRflw");
  await ap.getByTestId("link-submit").click();
  await ap.waitForTimeout(1500);
  await ap.screenshot({ path: `${out}/${name}-upload-admin.png` });
  await ap.close();
  await page.locator('[data-testid=why]').first().click();
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${out}/${name}-analysis.png` });
  await page.evaluate(() => document.querySelector('[data-testid=analysis]').scrollTo(0, 700));
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${out}/${name}-analysis2.png` });
  await page.evaluate(() => document.querySelector('[data-testid=analysis]').scrollTo(0, 1500));
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${out}/${name}-analysis3.png` });
  console.log(name, "pinLen", pinLen, "errors", JSON.stringify(errs));
  await ctx.close();
}
await browser.close();
