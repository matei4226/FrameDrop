import hero from "@/data/hero.json";

export type Seismo = { n: number; chat: Uint8Array; rms: Uint8Array; bass: Uint8Array };
export const HERO = hero as {
  n: number;
  moment: string;
  peak: number;
  chat_total: number;
  peak_chat: number;
  peak_db: number;
  markers: Array<{ id: string; peak: number; hype: number; clip: boolean }>;
  flags: Array<{ dt: number; text: string; author: string }>;
};

const b64 = (s: string) => {
  const bin = atob(s);
  const a = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
  return a;
};

/** Deterministic stand-in used only if /data/seismo.json cannot be fetched. */
function synth(): Seismo {
  const n = HERO.n;
  const mk = (k: number) => {
    const a = new Uint8Array(n);
    for (let i = 0; i < n; i++) {
      let v = 40 + 30 * Math.sin(i / (900 + k * 300)) ** 2 + 18 * Math.sin(i * 0.05 + k);
      for (const m of HERO.markers) v += 170 * Math.exp(-(((i - m.peak) / (20 + k * 6)) ** 2));
      a[i] = Math.max(0, Math.min(255, v));
    }
    return a;
  };
  return { n, chat: mk(0), rms: mk(1), bass: mk(2) };
}

let cache: Promise<Seismo> | null = null;
export function loadSeismo(): Promise<Seismo> {
  if (!cache) {
    cache = fetch("/data/seismo.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d) => ({ n: d.n as number, chat: b64(d.lanes.chat), rms: b64(d.lanes.rms), bass: b64(d.lanes.bass) }))
      .catch(() => synth());
  }
  return cache;
}

export const hms = (sec: number) => {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
};

export type View = {
  t0: number;
  t1: number;
  reveal: number; // 0..1 of view width drawn (sonar sweep)
  gain: number; // 0 = global scale, 1 = auto-gain to the visible window
  markers: number; // 0..1 marker pop-in
  iso: number; // 0..1 dim outside the clip window
  flags: number; // 0..1 chat flags
  win: [number, number];
  peak: number;
  time: number;
  sweep: number; // 0..1 scroll-scrubbed playhead travelling from t=0 to the peak
};

const C = { signal: "200,255,46", infra: "255,91,46", ice: "143,211,255", text: "236,238,230" };
const STEPS = [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200];

export function drawSeismo(ctx: CanvasRenderingContext2D, W: number, H: number, s: Seismo, v: View, compact: boolean) {
  ctx.clearRect(0, 0, W, H);
  const span = v.t1 - v.t0;
  const top = H * 0.17;
  const bot = H * 0.83;
  const mid = (top + bot) / 2;
  const amp = (bot - top) / 2;
  const X = (t: number) => ((t - v.t0) / span) * W;
  const rx = v.reveal * W;

  // grid
  const want = span / (W / (compact ? 90 : 130));
  const step = STEPS.find((x) => x >= want) ?? 7200;
  ctx.font = `${compact ? 9 : 10}px var(--f-mono), monospace`;
  ctx.textBaseline = "alphabetic";
  for (let t = Math.ceil(v.t0 / step) * step; t < v.t1; t += step) {
    const x = X(t);
    if (x > rx) break;
    ctx.fillStyle = `rgba(${C.text},0.07)`;
    ctx.fillRect(Math.round(x), top - 14, 1, bot - top + 28);
    ctx.fillStyle = `rgba(${C.text},0.42)`;
    ctx.fillText(hms(t), x + 4, bot + 26);
  }
  ctx.fillStyle = `rgba(${C.text},0.13)`;
  ctx.fillRect(0, Math.round(mid), Math.min(W, rx), 1);

  // aggregate to pixel columns
  const colW = compact ? 2 : 2;
  const cols = Math.ceil(Math.min(W, rx) / colW);
  const a0 = Math.max(0, Math.floor(v.t0)), a1 = Math.min(s.n - 1, Math.ceil(v.t1));
  let gmax = 0.001;
  const cc = new Float32Array(cols), bb = new Float32Array(cols), rr = new Float32Array(cols);
  for (let c = 0; c < cols; c++) {
    const ta = v.t0 + (c * colW / W) * span;
    const tb = v.t0 + (((c + 1) * colW) / W) * span;
    const i0 = Math.max(a0, Math.floor(ta)), i1 = Math.min(a1, Math.max(i0, Math.ceil(tb) - 1));
    if (i0 > a1 || i1 < a0) continue;
    let mc = 0, mb = 0, mr = 0;
    if ((colW / W) * span < 1) {
      // zoomed past 1 sample per column: interpolate instead of stepping
      const tt = (ta + tb) / 2 - 0.5, i = Math.floor(tt), f = tt - i;
      const at = (arr: Uint8Array) => (arr[Math.max(0, i)] ?? 0) * (1 - f) + (arr[Math.min(s.n - 1, i + 1)] ?? 0) * f;
      mc = at(s.chat); mb = at(s.bass); mr = at(s.rms);
    } else
      for (let i = i0; i <= i1; i++) {
        if (s.chat[i] > mc) mc = s.chat[i];
        if (s.bass[i] > mb) mb = s.bass[i];
        if (s.rms[i] > mr) mr = s.rms[i];
      }
    cc[c] = mc / 255; bb[c] = (mb / 255) ** 2.2; rr[c] = mr / 255;
    if (cc[c] > gmax) gmax = cc[c];
  }
  const g = 1 + (1 / Math.max(0.35, gmax) - 1) * v.gain;
  const shape = (x: number) => Math.min(1, x * g);

  // chat (infrared, up) and bass (ice, down)
  const fill = (arr: Float32Array, dir: number, rgb: string, a0_: number) => {
    const gr = ctx.createLinearGradient(0, mid, 0, mid + dir * amp);
    gr.addColorStop(0, `rgba(${rgb},${a0_})`);
    gr.addColorStop(1, `rgba(${rgb},0.02)`);
    ctx.beginPath();
    ctx.moveTo(0, mid);
    for (let c = 0; c < cols; c++) ctx.lineTo(c * colW, mid + dir * shape(arr[c]) * amp * 0.95);
    ctx.lineTo(cols * colW, mid);
    ctx.closePath();
    ctx.fillStyle = gr;
    ctx.fill();
    ctx.beginPath();
    for (let c = 0; c < cols; c++) {
      const y = mid + dir * shape(arr[c]) * amp * 0.95;
      c ? ctx.lineTo(c * colW, y) : ctx.moveTo(c * colW, y);
    }
    ctx.strokeStyle = `rgba(${rgb},0.95)`;
    ctx.lineWidth = 1.1;
    ctx.stroke();
  };
  fill(cc, -1, C.infra, 0.55);
  fill(bb, 1, C.ice, 0.32);
  // rms trace (the seismograph needle)
  ctx.beginPath();
  for (let c = 0; c < cols; c++) {
    const j = (Math.sin(c * 12.9898 + v.time * 0.001) * 43758.5453) % 1;
    const y = mid + (rr[c] - 0.45) * amp * 0.5 * shape(1) + j * 1.2;
    c ? ctx.lineTo(c * colW, y) : ctx.moveTo(c * colW, y);
  }
  ctx.strokeStyle = `rgba(${C.text},0.75)`;
  ctx.lineWidth = 1;
  ctx.stroke();

  // markers
  if (v.markers > 0) {
    ctx.font = `${compact ? 9 : 10}px var(--f-mono), monospace`;
    HERO.markers.forEach((m, i) => {
      const x = X(m.peak);
      if (x < -20 || x > W + 20 || x > rx) return;
      const isHero = m.id === HERO.moment;
      const a = Math.min(1, Math.max(0, v.markers * 1.6 - (i / HERO.markers.length) * 0.6));
      const h = (isHero ? 1 : 0.55) * (bot - top) * 0.5 * a;
      ctx.fillStyle = isHero ? `rgba(${C.signal},${a})` : `rgba(${C.text},${a * (m.clip ? 0.55 : 0.22)})`;
      ctx.fillRect(Math.round(x), top - 6 - h * 0.1, 1, bot - top + 12);
      ctx.beginPath();
      ctx.moveTo(x, top - 14 * a);
      ctx.lineTo(x + 4, top - 7 * a);
      ctx.lineTo(x, top);
      ctx.lineTo(x - 4, top - 7 * a);
      ctx.closePath();
      ctx.fill();
      if (span < 9000 || isHero) {
        ctx.fillStyle = isHero ? `rgba(${C.signal},${a})` : `rgba(${C.text},${a * 0.55})`;
        ctx.fillText(m.id.replace("src1_", "").toUpperCase(), x + 7, top - 8);
      }
    });
  }

  // peak line + glow
  const px = X(v.peak);
  if (v.markers > 0 && px > 0 && px < W) {
    const gl = ctx.createLinearGradient(px - 40, 0, px + 40, 0);
    gl.addColorStop(0, "rgba(200,255,46,0)");
    gl.addColorStop(0.5, `rgba(${C.signal},${0.16 * v.markers})`);
    gl.addColorStop(1, "rgba(200,255,46,0)");
    ctx.fillStyle = gl;
    ctx.fillRect(px - 40, top - 20, 80, bot - top + 40);
  }

  // scroll-scrubbed playhead: sweeps left to right through the stream, then locks onto the peak
  if (v.sweep > 0 && v.sweep < 1) {
    const pt = v.peak * v.sweep, hx = X(pt);
    ctx.fillStyle = `rgba(0,0,0,${0.38 * (1 - v.sweep)})`;
    ctx.fillRect(Math.max(0, hx), 0, Math.max(0, W - hx), H);
    const tr = ctx.createLinearGradient(hx - 180, 0, hx, 0);
    tr.addColorStop(0, "rgba(200,255,46,0)");
    tr.addColorStop(1, "rgba(200,255,46,0.2)");
    ctx.fillStyle = tr;
    ctx.fillRect(hx - 180, top - 18, 180, bot - top + 36);
    ctx.fillStyle = `rgb(${C.signal})`;
    ctx.shadowColor = "rgba(200,255,46,0.9)";
    ctx.shadowBlur = 12;
    ctx.fillRect(Math.round(hx) - 1, top - 30, 2, bot - top + 60);
    ctx.shadowBlur = 0;
    ctx.font = `${compact ? 9 : 10}px var(--f-mono), monospace`;
    const lbl = hms(pt);
    const lw = ctx.measureText(lbl).width + 10;
    ctx.fillStyle = "rgba(0,0,0,0.85)";
    ctx.fillRect(Math.min(W - lw - 2, hx + 6), bot + 34, lw, 16);
    ctx.fillStyle = `rgb(${C.signal})`;
    ctx.fillText(lbl, Math.min(W - lw + 3, hx + 11), bot + 46);
  }

  // isolate: dim outside the clip window, bracket it
  if (v.iso > 0) {
    const x0 = X(v.win[0]), x1 = X(v.win[1]);
    ctx.fillStyle = `rgba(0,0,0,${0.78 * v.iso})`;
    ctx.fillRect(0, 0, Math.max(0, x0), H);
    ctx.fillRect(Math.min(W, x1), 0, W, H);
    ctx.strokeStyle = `rgba(${C.signal},${v.iso})`;
    ctx.lineWidth = 1.5;
    const L = 18 * v.iso, y0 = top - 20, y1 = bot + 20;
    for (const [bx, dx] of [[x0, 1], [x1, -1]] as const) {
      ctx.beginPath();
      ctx.moveTo(bx + dx * L, y0); ctx.lineTo(bx, y0); ctx.lineTo(bx, y0 + L);
      ctx.moveTo(bx + dx * L, y1); ctx.lineTo(bx, y1); ctx.lineTo(bx, y1 - L);
      ctx.stroke();
    }
    ctx.fillStyle = `rgba(${C.signal},${v.iso})`;
    ctx.font = `${compact ? 9 : 11}px var(--f-mono), monospace`;
    ctx.fillText(`A ${(v.win[1] - v.win[0]).toFixed(0)}s`, x0 + 6, y1 - 6);
  }

  // chat flags: legible infrared chips with the timestamp, packed into rows above the chart
  if (v.flags > 0) {
    const fs = compact ? 10 : 11;
    ctx.font = `${fs}px var(--f-mono), monospace`;
    const h = compact ? 18 : 22;
    const rows = compact ? 3 : 4;
    const ends: number[] = new Array(rows).fill(-1e9);
    const list = HERO.flags.filter((f) => f.text.trim().length > 2 && !f.text.trim().startsWith("@"));
    list.forEach((f, i) => {
      const k = Math.min(1, Math.max(0, v.flags * 1.8 - i / list.length));
      if (k <= 0) return;
      const x = X(v.peak + f.dt);
      const stamp = hms(v.peak + f.dt).slice(3);
      const txt = f.text.trim().slice(0, 24);
      const w = ctx.measureText(`${stamp}  ${txt}`).width + 16;
      const x0 = Math.min(Math.max(8, x), W - w - 8);
      const row = ends.findIndex((e) => e < x0 - 6);
      if (row < 0 || x0 < 0 || x > W) return;
      ends[row] = x0 + w;
      const y = top - 20 - row * (h + 4) + (1 - k) * 8;
      ctx.globalAlpha = k;
      ctx.strokeStyle = `rgba(${C.infra},0.35)`;
      ctx.beginPath(); ctx.moveTo(Math.round(x) + 0.5, y + h); ctx.lineTo(Math.round(x) + 0.5, top - 2); ctx.stroke();
      ctx.fillStyle = "rgba(255,91,46,0.2)";
      ctx.strokeStyle = "rgba(255,91,46,0.55)";
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x0, y, w, h, h / 2); else ctx.rect(x0, y, w, h);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "rgba(255,150,120,0.75)";
      ctx.fillText(stamp, x0 + 8, y + h / 2 + fs * 0.35);
      ctx.fillStyle = "rgb(255,122,85)";
      ctx.fillText(txt, x0 + 8 + ctx.measureText(stamp + "  ").width, y + h / 2 + fs * 0.35);
      ctx.globalAlpha = 1;
    });
  }

  // sonar sweep
  if (v.reveal < 0.995) {
    const gr = ctx.createLinearGradient(rx - 160, 0, rx, 0);
    gr.addColorStop(0, "rgba(200,255,46,0)");
    gr.addColorStop(1, "rgba(200,255,46,0.22)");
    ctx.fillStyle = gr;
    ctx.fillRect(Math.max(0, rx - 160), top - 20, Math.min(160, rx), bot - top + 40);
    ctx.fillStyle = `rgb(${C.signal})`;
    ctx.fillRect(Math.round(rx), top - 24, 1.5, bot - top + 48);
  }
}
