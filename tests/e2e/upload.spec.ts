import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const OUT = path.resolve(__dirname, "../../storage/qa/tmp/final");

test("public Upload flow: pending_review, non-YouTube rejected, admin hidden", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  const up = page.getByTestId("upload");
  await up.scrollIntoViewIfNeeded();
  await expect(up).toBeVisible({ timeout: 45_000 });
  // admin controls hidden
  await expect(page.getByTestId("review-queue")).toHaveCount(0);
  await expect(page.getByTestId("upload-go")).toHaveCount(0);
  await expect(page.getByTestId("admin-token")).toHaveCount(0);
  await expect(page.getByTestId("tiktok-draft")).toHaveCount(0);
  await expect(page.getByTestId("link-submit")).toHaveText(/Request a clip run/);
  await expect(page.getByRole("button", { name: "Choose file" })).toBeDisabled();
  // non-YouTube rejected client side, and no POST is made
  let posts = 0;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/api/v1/submissions")) posts++; });
  await page.getByTestId("link-input").fill("https://vimeo.com/12345");
  await page.getByTestId("link-input").blur();
  await expect(page.getByTestId("link-hint")).toContainText("Not a YouTube link");
  await page.getByTestId("link-submit").click();
  await page.waitForTimeout(800);
  expect(posts).toBe(0);
  // server side also rejects a non-YouTube URL (invalid request, nothing stored)
  const bad = await page.request.post("/api/v1/submissions", { data: { url: "https://vimeo.com/12345" } });
  console.log("non-youtube POST status", bad.status(), (await bad.text()).slice(0, 120));
  expect([400, 422]).toContain(bad.status());
  // valid YouTube -> pending_review
  await page.getByTestId("link-input").fill("https://www.youtube.com/watch?v=arenz7bRflw");
  const respP = page.waitForResponse((r) => r.url().includes("/api/v1/submissions") && r.request().method() === "POST");
  await page.getByTestId("link-submit").click();
  const resp = await respP;
  const body = await resp.text();
  console.log("SUBMISSION", resp.status(), body.slice(0, 300));
  expect(resp.status()).toBeLessThan(300);
  expect(body).toContain("pending_review");
  await expect(page.getByTestId("job-chip")).toContainText(/pending/i, { timeout: 15_000 });
  await up.screenshot({ path: `${OUT}/upload-1440.png` });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(600);
  await up.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${OUT}/upload-390.png` });
  expect(errors, errors.join("\n")).toEqual([]);
});
