import { chromium } from "@playwright/test";
const b = await chromium.launch();
const p = await b.newPage();
await p.goto(process.env.BASE_URL || "http://localhost:3000"); await p.waitForTimeout(1500);
console.log(JSON.stringify(await p.evaluate(async () => {
  await document.fonts.ready;
  const loaded = [...document.fonts].filter(f=>f.status==="loaded").map(f=>f.family.replace(/"/g,""));
  const h = document.querySelector("h1"), h2=document.querySelector("h2");
  return { loaded:[...new Set(loaded)], h1: getComputedStyle(h).fontFamily.slice(0,80), h2: getComputedStyle(h2).fontFamily.slice(0,80),
   bodyFam: getComputedStyle(document.body).fontFamily.slice(0,80),
   check: ["Bricolage Grotesque","Inter Tight","JetBrains Mono"].map(f=>document.fonts.check(`16px "${f}"`)) };
})));
await b.close();
