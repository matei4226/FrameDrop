import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const OUT = path.resolve(__dirname, "../../storage/qa/tmp/final");
const errors: string[] = [];

async function openHub(page: Page) {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.locator("#hub").scrollIntoViewIfNeeded();
  await expect(page.getByTestId("clip-card").first()).toBeVisible({ timeout: 45_000 });
}

test("homepage loads, no console errors, screenshots", async ({ page }) => {
  await openHub(page);
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${OUT}/home-1440.png`, fullPage: false });
  await page.locator("#hub").screenshot({ path: `${OUT}/hub-1440.png` });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(800);
  await page.locator("#hub").scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${OUT}/home-390.png` });
  const cards = await page.getByTestId("clip-card").count();
  console.log("CARDS", cards, "SRC", ["src1", "src2", "src3", "src4"].map(async () => 0).length);
  expect(cards).toBeGreaterThanOrEqual(15);
  expect(errors, errors.join("\n")).toEqual([]);
});

for (const src of ["src1", "src2", "src3", "src4"]) {
  test(`play + why dashboard + A/B for ${src}`, async ({ page }) => {
    await openHub(page);
    const card = page.locator(`[data-testid="clip-card"][data-source="${src}"]`).first();
    await card.scrollIntoViewIfNeeded();
    await expect(card).toBeVisible();
    const clipId = await card.getAttribute("data-clip");
    const momentId = clipId!.replace(/_[AB]$/, "");
    // play
    await card.locator('button[aria-label^="Open"]').click();
    const v = page.getByTestId("modal-video");
    await expect(v).toBeVisible();
    await expect.poll(async () => v.evaluate((el: HTMLVideoElement) => (el.readyState >= 2 ? el.currentTime : 0)), { timeout: 90_000 }).toBeGreaterThan(0.3);
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("modal")).toHaveCount(0);
    // why
    const an = await (await page.request.get(`/api/v1/moments/${momentId}/analysis`)).json();
    await card.getByTestId("why").click();
    const dlg = page.getByTestId("analysis");
    await expect(dlg).toBeVisible({ timeout: 30_000 });
    const sp = dlg.getByTestId("spectrogram");
    await expect(sp).toBeVisible({ timeout: 30_000 });
    await expect.poll(() => sp.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0), { timeout: 30_000 }).toBe(true);
    await expect(dlg.getByTestId("an-why")).toBeVisible();
    const hasBoxes = an.crowd.available && an.crowd.frames.some((f: any) => f.boxes.length > 0);
    console.log(`${src} ${momentId} crowd.available=${an.crowd.available} boxesInData=${hasBoxes}`);
    await page.waitForTimeout(1500);
    if (an.crowd.available) {
      await expect(dlg.getByTestId("crowd-frame").first()).toBeVisible();
      if (hasBoxes) {
        const n = await dlg.getByTestId("crowd-box").count();
        console.log(`${src} crowd-box DOM count`, n);
        expect(n, "at least one crowd box drawn").toBeGreaterThan(0);
      }
    } else {
      await expect(dlg.getByTestId("an-crowd")).toBeVisible();
    }
    // A/B toggle
    const a = dlg.getByTestId("an-ab-A"), b = dlg.getByTestId("an-ab-B");
    await expect(a).toBeVisible();
    const pa = await a.getAttribute("aria-pressed");
    const other = pa === "true" ? b : a;
    await other.click();
    await expect(other).toHaveAttribute("aria-pressed", "true");
    await dlg.screenshot({ path: `${OUT}/why-${src}-1440.png` });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${OUT}/why-${src}-390.png` });
    expect(errors, errors.join("\n")).toEqual([]);
  });
}

test("card A/B toggle + one download yields mp4", async ({ page }) => {
  await openHub(page);
  const card = page.locator('[data-testid="clip-card"][data-source="src2"]').first();
  await card.scrollIntoViewIfNeeded();
  const before = await card.getByTestId("rank-score").innerText();
  const bBtn = card.getByTestId("ab-B");
  await bBtn.click();
  await expect(bBtn).toHaveAttribute("aria-pressed", "true");
  const clipId = await card.getAttribute("data-clip");
  console.log("card A/B ok, rank", before, "->", await card.getByTestId("rank-score").innerText(), clipId);
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 120_000 }), card.getByTestId("download").click()]);
  const file = `${OUT}/download.mp4`;
  await dl.saveAs(file);
  const buf = fs.readFileSync(file);
  console.log("DOWNLOAD", dl.suggestedFilename(), buf.length, buf.subarray(4, 8).toString());
  expect(buf.length).toBeGreaterThan(100_000);
  expect(buf.subarray(4, 8).toString()).toBe("ftyp");
});

