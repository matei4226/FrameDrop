import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";

const errors: string[] = [];

async function openHub(page: Page) {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(`console: ${m.text()}`);
  });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.locator("#hub").scrollIntoViewIfNeeded();
  await expect(page.getByTestId("clip-card").first()).toBeVisible({ timeout: 30_000 });
}

test("hub renders both sources, real clips only, no errors", async ({ page }) => {
  await openHub(page);
  const cards = page.getByTestId("clip-card");
  expect(await cards.count()).toBeGreaterThanOrEqual(9);
  await expect(page.locator('[data-testid="clip-card"][data-source="src1"]')).toHaveCount(7);
  await expect(page.locator('[data-testid="clip-card"][data-source="src2"]')).toHaveCount(2);
  expect(await page.locator('[data-clip^="demo"]').count()).toBe(0);
  await expect(page.getByText("Beach, Please! Live").first()).toBeVisible();
  await expect(page.getByText("BuzzHouse Trailer").first()).toBeVisible();
  expect(errors, errors.join("\n")).toEqual([]);
});

test("video plays (modal) for both sources", async ({ page }) => {
  await openHub(page);
  for (const src of ["src1", "src2"]) {
    await page.locator(`[data-testid="clip-card"][data-source="${src}"] button[aria-label^="Open"]`).first().click();
    const v = page.getByTestId("modal-video");
    await expect(v).toBeVisible();
    await expect
      .poll(async () => v.evaluate((el: HTMLVideoElement) => (el.readyState >= 2 ? el.currentTime : 0)), { timeout: 75_000 })
      .toBeGreaterThan(0.3);
    await expect(page.getByTestId("signal-breakdown")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("modal")).toHaveCount(0);
  }
  expect(errors, errors.join("\n")).toEqual([]);
});

test("filter, sort and A/B switch", async ({ page }) => {
  await openHub(page);
  await page.getByTestId("src-src2").click();
  await expect(page.getByTestId("clip-card")).toHaveCount(2);
  await expect(page.locator('[data-testid="clip-card"][data-source="src1"]')).toHaveCount(0);
  await page.getByTestId("src-all").click();
  await expect.poll(() => page.getByTestId("clip-card").count()).toBeGreaterThanOrEqual(9);
  const total = await page.getByTestId("clip-card").count();

  await page.getByTestId("filter-category").selectOption("plot_twist");
  // Exiting cards stay in the DOM briefly during their exit animation.
  await expect.poll(() => page.getByTestId("clip-card").count(), { timeout: 5_000 }).toBeLessThan(total);
  expect(await page.getByTestId("clip-card").count()).toBeGreaterThan(0);
  await page.getByTestId("filter-category").selectOption("all");

  await page.getByTestId("sort-hype_score").click();
  await expect(page.getByTestId("sort-hype_score")).toHaveAttribute("aria-pressed", "true");
  await page.waitForTimeout(800);
  await expect(page.getByTestId("clip-card")).toHaveCount(total);

  const card = page.getByTestId("clip-card").first();
  const moment = await card.getAttribute("data-moment");
  await card.getByTestId("ab-B").click();
  await expect(page.locator(`[data-testid="clip-card"][data-moment="${moment}"]`)).toHaveAttribute("data-clip", `${moment}_B`);
  await page.locator(`[data-testid="clip-card"][data-moment="${moment}"]`).getByTestId("ab-A").click();
  await expect(page.locator(`[data-testid="clip-card"][data-moment="${moment}"]`)).toHaveAttribute("data-clip", `${moment}_A`);
  expect(errors, errors.join("\n")).toEqual([]);
});

test("optimizer re-rank", async ({ page }) => {
  await openHub(page);
  await page.getByTestId("open-optimizer").click();
  await page.getByTestId("run-optimizer").click();
  await expect(page.getByTestId("optimizer-result")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("optimizer-result")).toContainText("Weights v");
  expect(errors, errors.join("\n")).toEqual([]);
});

test("download yields a non-empty mp4", async ({ page }) => {
  await openHub(page);
  const [dl] = await Promise.all([
    page.waitForEvent("download", { timeout: 60_000 }),
    page.getByTestId("download").first().click(),
  ]);
  expect(dl.suggestedFilename()).toMatch(/\.mp4$/);
  const p = await dl.path();
  const size = fs.statSync(p).size;
  expect(size).toBeGreaterThan(100_000);
  const head = fs.readFileSync(p).subarray(4, 8).toString("latin1");
  expect(head).toBe("ftyp");
});

test("hero canvas renders and scroll pin advances through the acts", async ({ page }) => {
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.getByTestId("hero")).toBeVisible();
  await page.waitForTimeout(3200);
  const lit = await page.locator("canvas").first().evaluate((c: HTMLCanvasElement) => {
    const d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 20) n++;
    return n;
  });
  expect(lit).toBeGreaterThan(200);
  await page.evaluate(() => window.scrollTo(0, 5200));
  await page.waitForTimeout(1500);
  await expect(page.locator(".h-frame")).toHaveCSS("opacity", "1");
  await expect(page.getByTestId("enter-hub")).toBeVisible();
});

test("analysis dashboard: spectrogram, crowd boxes, why list (live API or fixture)", async ({ page }) => {
  await openHub(page);
  await page.getByTestId("why").first().click();
  await expect(page.getByTestId("analysis")).toBeVisible();
  await expect(page.getByTestId("analysis-source")).toHaveText(/live analysis|fixture data/, { timeout: 15_000 });
  await expect(page.getByTestId("an-timeline")).toBeVisible();
  await expect(page.getByTestId("trim-A")).toBeAttached();
  const sp = page.getByTestId("spectrogram");
  await expect(sp).toBeVisible();
  await expect.poll(() => sp.evaluate((i: HTMLImageElement) => i.naturalWidth), { timeout: 20_000 }).toBeGreaterThan(50);
  await expect(page.getByTestId("band-lanes")).toBeVisible();
  await expect(page.getByTestId("why-list").locator("li").first()).toBeVisible();
  const frame = page.getByTestId("crowd-frame");
  if (await frame.count()) {
    await expect.poll(() => frame.evaluate((i: HTMLImageElement) => i.naturalWidth), { timeout: 20_000 }).toBeGreaterThan(50);
    expect(await page.getByTestId("crowd-box").count()).toBeGreaterThan(0);
  }
  // scrubbing moves the shared cursor and the video stays in sync
  const tl = page.getByTestId("an-timeline").locator('[role="slider"]');
  const before = await tl.getAttribute("aria-valuenow");
  await tl.focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowLeft");
  expect(await tl.getAttribute("aria-valuenow")).not.toBe(before);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("analysis")).toHaveCount(0);
  expect(errors, errors.join("\n")).toEqual([]);
});

test("analysis falls back to the fixture when the API has none", async ({ page }) => {
  await page.route("**/api/v1/moments/*/analysis", (r) => r.fulfill({ status: 404, contentType: "application/json", body: '{"error":{"code":"analysis_not_found"}}' }));
  await openHub(page);
  await page.getByTestId("why").first().click();
  await expect(page.getByTestId("analysis-source")).toHaveText("fixture data", { timeout: 15_000 });
  const sp = page.getByTestId("spectrogram");
  await expect.poll(() => sp.evaluate((i: HTMLImageElement) => i.naturalWidth), { timeout: 20_000 }).toBeGreaterThan(50);
  await expect.poll(() => page.getByTestId("crowd-box").count(), { timeout: 10_000 }).toBeGreaterThan(3);
  expect(errors.filter((e) => !e.includes("404")), errors.join("\n")).toEqual([]);
});

test("admin mode: token prompt, TikTok draft button, graceful 503", async ({ page }) => {
  await page.route("**/api/v1/clips/*/tiktok-draft", (r) => r.fulfill({ status: 503, contentType: "application/json", body: '{"error":{"code":"tiktok_not_configured","message":"x"}}' }));
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/?admin=1", { waitUntil: "domcontentloaded" });
  await expect(page.getByTestId("admin-token")).toBeVisible();
  await page.getByTestId("admin-token").fill("test-token");
  await page.keyboard.press("Enter");
  expect(await page.evaluate(() => sessionStorage.getItem("fd_admin_token"))).toBe("test-token");
  await page.locator("#hub").scrollIntoViewIfNeeded();
  await page.locator('button[aria-label^="Open"]').first().click();
  await page.getByTestId("tiktok-draft").click();
  await expect(page.getByRole("status")).toContainText(/not configured/i);
  expect(errors).toEqual([]);
});

test("public visitors never see the TikTok draft button", async ({ page }) => {
  await openHub(page);
  await page.locator('button[aria-label^="Open"]').first().click();
  await expect(page.getByTestId("modal")).toBeVisible();
  await expect(page.getByTestId("tiktok-draft")).toHaveCount(0);
});

test("legal pages return 200", async ({ request }) => {
  for (const p of ["/terms", "/privacy"]) {
    const r = await request.get(p);
    expect(r.status()).toBe(200);
    expect(await r.text()).toContain("enachematei9@gmail.com");
  }
});

test("proxy allowlist blocks ingestion routes", async ({ request }) => {
  expect((await request.post("/api/v1/sources", { data: {} })).status()).toBe(403);
  expect((await request.post("/api/v1/sources/src1/signals", { data: {} })).status()).toBe(403);
  expect((await request.get("/health")).status()).toBe(200);
  // TikTok: auth + draft need a token; status is public; analysis is GET only
  expect((await request.get("/api/v1/tiktok/auth")).status()).toBe(403);
  expect((await request.post("/api/v1/clips/src1_m004_A/tiktok-draft", { data: {} })).status()).toBe(403);
  expect((await request.get("/api/v1/tiktok/status")).status()).not.toBe(403);
  expect((await request.post("/api/v1/moments/src1_m004/analysis", { data: {} })).status()).toBe(403);
  expect([200, 404]).toContain((await request.get("/api/v1/moments/src1_m004/analysis")).status());
  expect((await request.post("/api/v1/clips/src1_m004_A/tiktok-draft", { data: {}, headers: { "x-admin-token": "wrong" } })).status()).not.toBe(403);
  const r = await request.get("/api/v1/files/src2/src2_m002/src2_m002_A_v5.mp4", { headers: { Range: "bytes=0-99" } });
  // the Cloudflare edge may answer a cached full body (200) instead of 206; the origin answers 206
  expect([200, 206]).toContain(r.status());
  if (r.status() === 206) expect(r.headers()["content-range"]).toMatch(/^bytes 0-99\//);
});

test("perf: LCP and CLS on first load", async ({ page }) => {
  await page.addInitScript(() => {
    (window as unknown as { __m: { lcp: number; cls: number } }).__m = { lcp: 0, cls: 0 };
    new PerformanceObserver((l) => { for (const e of l.getEntries()) (window as any).__m.lcp = e.startTime; }).observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries() as any[]) if (!e.hadRecentInput) (window as any).__m.cls += e.value; }).observe({ type: "layout-shift", buffered: true });
  });
  await page.goto("/", { waitUntil: "load" });
  await page.waitForTimeout(4000);
  const m = await page.evaluate(() => (window as any).__m);
  fs.mkdirSync(".logs", { recursive: true });
  fs.appendFileSync(".logs/perf.txt", `${process.env.BASE_URL || "local"} LCP=${m.lcp.toFixed(0)}ms CLS=${m.cls.toFixed(4)}\n`);
  console.log("PERF", JSON.stringify(m));
  expect(m.lcp).toBeLessThan(4000);
  expect(m.cls).toBeLessThan(0.1);
});

test("hero act headlines always settle on the final copy", async ({ page }) => {
  const expected = ["10 hours. 61,832 messages.", "Find the second it broke.", "Cut the 18 s that matter.", "16:9 becomes 9:16.", "Hook first. Then the story."];
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);
  const span = await page.evaluate(() => (document.querySelector(".hero-wrap") as HTMLElement).offsetHeight - innerHeight);
  for (const [i, frac] of [[0, 0.02], [1, 0.2], [2, 0.48], [3, 0.68], [4, 0.88]] as const) {
    await page.evaluate((y) => window.scrollTo(0, y), Math.round(span * frac));
    await page.waitForTimeout(1300); // scrub lag + 450 ms decode
    const shown = await page.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>("[class*=act-]")].filter((e) => e.querySelector(".act-t") && +getComputedStyle(e).opacity > 0.9).map((e) => e.querySelector(".act-t")!.textContent!.replace(/\s+/g, " ").trim()),
    );
    expect(shown, `act ${i}`).toEqual([expected[i]]);
  }
});

async function goUpload(page: Page, admin = false) {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  await page.goto(admin ? "/?admin=1" : "/", { waitUntil: "domcontentloaded" });
  if (admin) {
    await page.getByTestId("admin-token").fill("test-token");
    await page.keyboard.press("Enter");
  }
  await page.locator("#upload").scrollIntoViewIfNeeded();
  await expect(page.getByTestId("link-input")).toBeVisible();
}

test("upload: client-side YouTube validation", async ({ page }) => {
  await goUpload(page);
  const input = page.getByTestId("link-input");
  const hint = page.getByTestId("link-hint");
  for (const bad of ["hello", "https://vimeo.com/123", "https://youtube.com/watch?v=short", "https://evil.com/youtube.com/watch?v=arenz7bRflw"]) {
    await input.fill(bad);
    await input.blur();
    await expect(hint).toContainText("Not a YouTube link");
  }
  for (const good of ["https://www.youtube.com/watch?v=arenz7bRflw", "youtu.be/MSBs8UrKWO8", "https://m.youtube.com/live/arenz7bRflw", "https://youtube.com/shorts/MSBs8UrKWO8"]) {
    await input.fill(good);
    await expect(hint).toContainText("Valid YouTube video");
  }
  expect(errors).toEqual([]);
});

test("upload: public submission is queued for review, status polls", async ({ page }) => {
  let polled = 0;
  await page.route("**/api/v1/submissions", (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"id":"sub42","status":"pending_review"}' }));
  await page.route("**/api/v1/submissions/sub42", (r) => { polled++; return r.fulfill({ status: 200, contentType: "application/json", body: '{"id":"sub42","status":"approved"}' }); });
  await goUpload(page);
  await expect(page.getByTestId("link-submit")).toHaveText(/Request a clip run/);
  await page.getByTestId("link-input").fill("https://www.youtube.com/watch?v=arenz7bRflw");
  await page.getByTestId("link-submit").click();
  await expect(page.getByTestId("job-chip")).toContainText("pending review");
  await expect(page.getByTestId("job-chip")).toContainText("approved", { timeout: 9_000 });
  expect(polled).toBeGreaterThan(0);
  expect(errors).toEqual([]);
});

test("upload: missing endpoint (404) fails gracefully", async ({ page }) => {
  await page.route("**/api/v1/submissions", (r) => r.fulfill({ status: 404, contentType: "application/json", body: '{"error":{"code":"not_found"}}' }));
  await goUpload(page);
  await page.getByTestId("link-input").fill("https://youtu.be/MSBs8UrKWO8");
  await page.getByTestId("link-submit").click();
  await expect(page.getByTestId("upload-msg")).toContainText(/not live/i);
  await expect(page.getByTestId("job-chip")).toHaveCount(0);
});

test("upload: public users cannot drop files; admin gets Process now + file upload with progress", async ({ page }) => {
  await goUpload(page);
  await expect(page.getByTestId("file-input")).toBeHidden();
  await expect(page.getByRole("button", { name: "Choose file" })).toBeDisabled();
  await page.route("**/api/v1/sources", (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"id":"src9","status":"queued"}' }));
  await page.route("**/api/v1/sources/upload", (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"id":"src10","status":"queued"}' }));
  await page.route("**/api/v1/sources/src*", (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"id":"src9","status":"processing","stages":[{"name":"ingest","status":"done"},{"name":"detect","status":"running"},{"name":"analyze","status":"pending"}]}' }));
  await goUpload(page, true);
  await expect(page.getByTestId("link-submit")).toHaveText(/Process now/);
  await page.getByTestId("link-input").fill("https://www.youtube.com/watch?v=arenz7bRflw");
  await page.getByTestId("link-submit").click();
  await expect(page.getByTestId("job-chip")).toContainText("queued");
  await expect(page.locator('[data-stage="ingest"][data-status="done"]')).toBeAttached({ timeout: 9_000 });
  await expect(page.locator('[data-stage="detect"][data-status="running"]')).toBeAttached();
  await page.getByTestId("file-input").setInputFiles({ name: "movie.mkv", mimeType: "video/x-matroska", buffer: Buffer.alloc(200_000, 1) });
  await expect(page.getByTestId("file-info")).toContainText("movie.mkv");
  await page.getByTestId("upload-go").click();
  await expect(page.getByTestId("upload-progress")).toHaveAttribute("aria-valuenow", "100", { timeout: 10_000 });
  await expect(page.getByTestId("job-chip")).toContainText("src10");
  await page.getByTestId("file-input").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("x") });
  await expect(page.getByTestId("upload-msg")).toContainText(/Unsupported/);
  expect(errors).toEqual([]);
});

test("nav has Upload anchor that scrolls to the section", async ({ page }) => {
  await page.goto("/", { waitUntil: "load" });
  await expect(page.getByTestId("clip-card").first()).toBeAttached({ timeout: 30_000 });
  await page.waitForTimeout(800);
  await page.getByTestId("nav").getByRole("link", { name: "Upload" }).click();
  await expect(page.getByTestId("link-input")).toBeInViewport({ timeout: 8_000 });
});

test("proxy: submissions JSON-only, ingestion admin-only, signals blocked", async ({ request }) => {
  expect((await request.post("/api/v1/submissions", { data: "url=x", headers: { "content-type": "text/plain" } })).status()).toBe(415);
  expect((await request.post("/api/v1/submissions", { data: { url: "x".repeat(6000) } })).status()).toBe(413);
  expect([200, 202, 400, 404, 422, 429]).toContain((await request.post("/api/v1/submissions", { data: { url: "not a url" } })).status());
  expect((await request.post("/api/v1/sources", { data: { url: "https://youtu.be/MSBs8UrKWO8" } })).status()).toBe(403);
  expect((await request.post("/api/v1/sources/upload", { multipart: { file: { name: "a.mp4", mimeType: "video/mp4", buffer: Buffer.from("x") } } })).status()).toBe(403);
  expect((await request.get("/api/v1/sources/src1")).status()).toBe(403);
  expect((await request.get("/api/v1/submissions")).status()).toBe(403);
  expect((await request.post("/api/v1/submissions/abc/approve", { data: {} })).status()).toBe(403);
  expect((await request.post("/api/v1/submissions/abc/reject", { data: {} })).status()).toBe(403);
  expect((await request.post("/api/v1/sources/src1/signals", { data: {}, headers: { "x-admin-token": "t" } })).status()).toBe(403);
  expect((await request.get("/api/v1/submissions/abc")).status()).not.toBe(403);
  // wrong token passes the proxy and is rejected by the API (never 403 from the proxy)
  expect((await request.post("/api/v1/sources", { data: { url: "https://youtu.be/MSBs8UrKWO8" }, headers: { "x-admin-token": "wrong" } })).status()).not.toBe(403 as number);
});

test("hero: neon playhead sweeps left to right with scroll", async ({ page }) => {
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(3200);
  const span = await page.evaluate(() => (document.querySelector(".hero-wrap") as HTMLElement).offsetHeight - innerHeight);
  const meanX = () =>
    page.locator("canvas").first().evaluate((c: HTMLCanvasElement) => {
      const d = c.getContext("2d")!.getImageData(0, Math.round(c.height * 0.3), c.width, 6).data;
      let sx = 0, n = 0;
      for (let i = 0; i < d.length; i += 4) if (d[i + 1] > 235 && d[i] > 170 && d[i] < 235 && d[i + 2] < 110) { sx += (i / 4) % c.width; n++; }
      return n > 3 ? sx / n / c.width : -1;
    });
  const xs: number[] = [];
  for (const f of [0.02, 0.05, 0.08, 0.11]) {
    await page.evaluate((y) => window.scrollTo(0, y), Math.round(span * f));
    await page.waitForTimeout(1100);
    xs.push(await meanX());
  }
  expect(xs.every((x) => x >= 0), JSON.stringify(xs)).toBe(true);
  for (let i = 1; i < xs.length; i++) expect(xs[i], JSON.stringify(xs)).toBeGreaterThan(xs[i - 1] + 0.03);
});

test("upload: 429 shows retry hint, 422 explains the rejected link", async ({ page }) => {
  let n = 0;
  await page.route("**/api/v1/submissions", (r) => (n++ === 0
    ? r.fulfill({ status: 429, headers: { "retry-after": "30", "content-type": "application/json" }, body: '{"error":{"code":"rate_limited"}}' })
    : r.fulfill({ status: 422, contentType: "application/json", body: '{"error":{"code":"invalid_url"}}' })));
  await goUpload(page);
  await page.getByTestId("link-input").fill("https://youtu.be/MSBs8UrKWO8");
  await page.getByTestId("link-submit").click();
  await expect(page.getByTestId("upload-msg")).toContainText("30 s");
  await page.getByTestId("link-submit").click();
  await expect(page.getByTestId("upload-msg")).toContainText(/only YouTube/i);
});

test("admin review queue: list pending, approve", async ({ page }) => {
  let approved = false;
  await page.route(/\/api\/v1\/submissions\?status=pending_review/, (r) =>
    r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: approved ? [] : [{ id: "s1", url: "https://youtu.be/MSBs8UrKWO8", status: "pending_review", note: "festival set" }] }) }));
  await page.route(/\/api\/v1\/submissions\/s1\/approve/, (r) => { approved = true; return r.fulfill({ status: 200, contentType: "application/json", body: '{"id":"s1","status":"approved"}' }); });
  await goUpload(page, true);
  await expect(page.getByTestId("queue-row")).toHaveCount(1);
  await expect(page.getByTestId("queue-row")).toContainText("festival set");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("queue-row")).toHaveCount(0, { timeout: 8_000 });
});

test("public users never see the review queue", async ({ page }) => {
  await goUpload(page);
  await expect(page.getByTestId("review-queue")).toHaveCount(0);
});

test("TikTok chip: public sees only state, admin sees account, queue and pause reason", async ({ page }) => {
  const pub = { configured: true, connected: true, auto_draft: true, paused: false, queue: { queued: 3, paused: 0, uploading: 1, done: 5, failed: 0 } };
  const adm = { ...pub, paused: true, account: { display_name: "matei", open_id: "x" }, last_uploads: [], pause_reason: "TikTok draft cap, clear drafts in the app", backoff_until: null };
  await page.route("**/api/v1/tiktok/status", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(r.request().headers()["x-admin-token"] ? adm : pub) }));
  await openHub(page);
  const chip = page.getByTestId("tiktok-chip");
  await expect(chip).toContainText("TikTok: connected \u00b7 auto-draft on");
  await expect(chip).not.toContainText("matei");
  await expect(chip).not.toContainText("[object");
  await expect(page.getByTestId("tiktok-queue")).toHaveCount(0);
  await page.evaluate(() => sessionStorage.setItem("fd_admin_token", "t"));
  await page.reload({ waitUntil: "load" });
  const c2 = page.getByTestId("tiktok-chip");
  await expect(c2).toContainText("@matei", { timeout: 15_000 });
  await expect(c2).not.toContainText("[object");
  await expect(c2.locator("span[title]")).toHaveAttribute("title", /queue: 3 queued, 1 uploading.*\n?paused: TikTok draft cap, clear drafts in the app/s);
});

const pageY = (page: Page) => page.evaluate(() => Math.round(window.scrollY));
const top = (page: Page) => page.getByTestId("analysis").evaluate((e) => e.scrollTop);

test("overlays: mouse wheel scrolls the dashboard, not the page; page scroll returns after close", async ({ page }) => {
  await openHub(page);
  await page.locator('button[aria-label^="Open"]').first().click();
  await expect(page.getByTestId("modal")).toBeVisible();
  await page.getByTestId("modal-why").click();
  await expect(page.getByTestId("an-social")).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(1200);
  const y0 = await pageY(page);
  await page.mouse.move(900, 500);
  await page.mouse.wheel(0, 700);
  await expect.poll(() => top(page)).toBeGreaterThan(300);
  for (let i = 0; i < 6; i++) await page.mouse.wheel(0, 2000); // past the end: must not chain to the page
  await page.waitForTimeout(800);
  expect(await pageY(page)).toBe(y0);
  // closing the dashboard leaves the clip modal open: the page stays locked
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("analysis")).toHaveCount(0);
  await page.mouse.wheel(0, 900);
  await page.waitForTimeout(800);
  expect(await pageY(page)).toBe(y0);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("modal")).toHaveCount(0);
  await page.waitForTimeout(400);
  await page.mouse.wheel(0, 600);
  await expect.poll(() => pageY(page), { timeout: 8_000 }).toBeGreaterThan(y0 + 100);
  expect(errors, errors.join("\n")).toEqual([]);
});

test("overlays: touch scroll at 390px stays inside the dashboard", async ({ browser, baseURL }) => {
  const ctx = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage();
  await openHub(page);
  await page.getByTestId("why").first().click();
  await expect(page.getByTestId("an-social")).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(1000);
  const y0 = await pageY(page);
  const cdp = await ctx.newCDPSession(page);
  // raw touch events: Input.synthesizeScrollGesture is a no-op in headless Chromium
  const touch = (type: "touchStart" | "touchMove" | "touchEnd", y = 0) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x: 195, y }] });
  const swipe = async () => {
    await touch("touchStart", 700);
    for (let y = 680; y > 250; y -= 20) await touch("touchMove", y);
    await touch("touchEnd");
    await page.waitForTimeout(150);
  };
  await swipe();
  await expect.poll(() => top(page)).toBeGreaterThan(200);
  for (let i = 0; i < 12; i++) await swipe(); // well past the end
  await page.waitForTimeout(500);
  expect(await pageY(page)).toBe(y0);
  await ctx.close();
});
