import { chromium } from "@playwright/test";
import fs from "node:fs";
const svg = fs.readFileSync("src/app/icon.svg", "utf8");
const b = await chromium.launch();
const render = async (size) => {
  const p = await b.newPage({ viewport: { width: size, height: size } });
  await p.setContent(`<body style="margin:0;background:transparent">${svg.replace("<svg ", `<svg width="${size}" height="${size}" `)}</body>`);
  const buf = await p.screenshot({ omitBackground: true, clip: { x: 0, y: 0, width: size, height: size } });
  await p.close(); return buf;
};
fs.writeFileSync("src/app/apple-icon.png", await render(180));
fs.writeFileSync("public/icon-512.png", await render(512));
const sizes = [16, 32, 48], pngs = [];
for (const s of sizes) { const x = await render(s); pngs.push(x); fs.writeFileSync(`.logs/fav-${s}.png`, x); }
const head = Buffer.alloc(6); head.writeUInt16LE(1, 2); head.writeUInt16LE(sizes.length, 4);
let off = 6 + 16 * sizes.length; const dirs = [];
sizes.forEach((s, i) => { const d = Buffer.alloc(16); d[0] = s; d[1] = s; d.writeUInt16LE(1, 4); d.writeUInt16LE(32, 6); d.writeUInt32LE(pngs[i].length, 8); d.writeUInt32LE(off, 12); off += pngs[i].length; dirs.push(d); });
fs.writeFileSync("public/favicon.ico", Buffer.concat([head, ...dirs, ...pngs]));
// OG card using the site's loaded fonts
const p = await b.newPage({ viewport: { width: 1200, height: 630 } });
await p.goto(process.env.BASE_URL || "http://localhost:3000"); await p.waitForTimeout(1500);
await p.evaluate((svgs) => {
  const pts = Array.from({ length: 120 }, (_, i) => { const x = i * 10; const spike = Math.exp(-(((i - 78) / 2.2) ** 2)) * 150 + Math.exp(-(((i - 30) / 1.6) ** 2)) * 60; return [x, 330 - spike - 14 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.5))]; });
  const line = pts.map((q, i) => (i ? "L" : "M") + q[0] + "," + q[1]).join(" ");
  document.documentElement.style.cssText = "background:#000";
  document.body.innerHTML = `<div style="width:1200px;height:630px;position:relative;overflow:hidden;background:#000;color:#eceee6;font-family:var(--f-display),sans-serif;padding:64px 72px;box-sizing:border-box">
  <svg width="1200" height="630" style="position:absolute;inset:0"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff5b2e" stop-opacity=".55"/><stop offset="1" stop-color="#ff5b2e" stop-opacity="0"/></linearGradient></defs>
  <g transform="translate(0,150)"><path d="${line} L1190,380 L0,380 Z" fill="url(#g)"/><path d="${line}" fill="none" stroke="#ff5b2e" stroke-width="2"/><line x1="780" x2="780" y1="0" y2="420" stroke="#c8ff2e" stroke-width="2"/></g></svg>
  <div style="position:relative;display:flex;align-items:center;gap:16px"><div style="width:60px;height:60px">${svgs.replace("<svg ", '<svg width="60" height="60" ')}</div><span style="font-size:46px;font-weight:800;text-transform:uppercase;letter-spacing:1px">Frame<span style="color:#c8ff2e">Drop</span></span></div>
  <h1 style="position:absolute;left:72px;bottom:64px;font-size:112px;line-height:.9;font-weight:800;text-transform:uppercase;margin:0;max-width:760px">The second<br>the stream<br>lost it.</h1>
  <p style="position:absolute;left:72px;top:140px;font-family:var(--f-mono),monospace;font-size:18px;color:#c8ff2e;letter-spacing:5px;margin:0">CHAT + AUDIO + CROWD / RANKED 9:16 / WHY</p>
  <div style="position:absolute;right:84px;top:60px;width:210px;height:373px;border:2px solid #c8ff2e;box-shadow:0 0 40px rgba(200,255,46,.35)"></div></div>`;
}, svg);
await p.screenshot({ path: "public/og.png" });
await b.close();
