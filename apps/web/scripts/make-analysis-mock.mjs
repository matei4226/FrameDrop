// Builds the offline analysis fixture (shape per docs/contracts/ANALYSIS.md section 1) + PNG assets.
// Used only when GET /api/v1/moments/{id}/analysis is not available. Deterministic, no deps.
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const web = path.resolve(here, "..");
const hero = JSON.parse(fs.readFileSync(path.join(web, "src/data/hero.json"), "utf8"));
const imgDir = path.join(web, "public/mock/analysis");
fs.mkdirSync(imgDir, { recursive: true });

let seed = 1337;
const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const r3 = (x) => Math.round(x * 1000) / 1000;

const crcT = new Uint32Array(256).map((_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = (b) => { let c = 0xffffffff; for (const x of b) c = crcT[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function chunk(type, data) {
  const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
  const td = Buffer.concat([Buffer.from(type), data]);
  const c = Buffer.alloc(4); c.writeUInt32BE(crc(td));
  return Buffer.concat([len, td, c]);
}
function png(w, h, rgb) {
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) { raw[y * (w * 3 + 1)] = 0; rgb.copy(raw, y * (w * 3 + 1) + 1, y * w * 3, (y + 1) * w * 3); }
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw, { level: 9 })), chunk("IEND", Buffer.alloc(0))]);
}

// ---- timeline model (window 96 s, moment centred at peak, drop 3 s after the peak)
const DUR = 96, HOP = 0.25, N = DUR / HOP, PEAK = 48, DROP = 51.5, BPM = 128;
const t = Array.from({ length: N }, (_, i) => r3(i * HOP));
const env = (x, c, w) => Math.exp(-(((x - c) / w) ** 2));
const bandNames = ["sub_bass", "bass", "low_mid", "mid", "high_mid", "presence", "brilliance"];
const bands = Object.fromEntries(bandNames.map((b) => [b, []]));
const rms_db = [], onset = [], centroid = [];
for (const x of t) {
  const build = clamp((x - 30) / 21);
  const post = x >= DROP ? 1 : 0;
  const beat = (x * BPM / 60) % 1;
  const kick = Math.exp(-beat * 6);
  bandNames.forEach((b, k) => {
    const base = [0.55, 0.62, 0.4, 0.38, 0.3, 0.22, 0.16][k];
    const v = base * (0.35 + 0.35 * build + 0.55 * post * (k < 2 ? 1 : 0.7)) + (k < 2 ? 0.25 * kick * (0.4 + post) : 0.05 * kick) + 0.05 * rnd() + 0.2 * env(x, PEAK, 3);
    bands[b].push(r3(clamp(v)));
  });
  rms_db.push(r3(-34 + 20 * (0.3 * build + 0.7 * post) + 5 * kick + 2 * rnd()));
  onset.push(r3(clamp(kick > 0.6 ? 0.5 + 0.5 * rnd() : 0.08 * rnd())));
  centroid.push(Math.round(1400 + 2600 * build + 1200 * post + 300 * rnd()));
}
const beats = []; for (let b = 2.1; b < DUR; b += 60 / BPM) beats.push(r3(b));

// ---- spectrogram (96 mel bins x N), palette: black -> deep blue -> ice -> chartreuse -> white
const stops = [[0, [0, 0, 0]], [0.28, [6, 24, 52]], [0.55, [60, 140, 190]], [0.78, [143, 211, 255]], [0.92, [200, 255, 46]], [1, [255, 255, 235]]];
const cm = (v) => { v = clamp(v); for (let i = 1; i < stops.length; i++) if (v <= stops[i][0]) { const [a, ca] = stops[i - 1], [b, cb] = stops[i]; const f = (v - a) / (b - a); return ca.map((c, k) => Math.round(c + (cb[k] - c) * f)); } return [255, 255, 235]; };
{
  const w = N, h = 96, buf = Buffer.alloc(w * h * 3);
  for (let x = 0; x < w; x++) for (let y = 0; y < h; y++) {
    const f = 1 - y / (h - 1);
    const bandIdx = Math.min(6, Math.floor(Math.pow(f, 0.8) * 7));
    const v = bands[bandNames[bandIdx]][x] * (0.75 + 0.25 * Math.sin(f * 9 + x * 0.05)) * (1 - 0.35 * f) + 0.12 * rnd();
    const c = cm(v * 1.15);
    buf[(y * w + x) * 3] = c[0]; buf[(y * w + x) * 3 + 1] = c[1]; buf[(y * w + x) * 3 + 2] = c[2];
  }
  fs.writeFileSync(path.join(imgDir, "spectrogram.png"), png(w, h, buf));
}

// ---- chat lane (1 s bins) built from real messages near the m017 peak
const ct = Array.from({ length: DUR }, (_, i) => i);
const crate = ct.map((x) => r3(2 + 14 * env(x, PEAK + 1.5, 3.2) + 3 * env(x, PEAK - 9, 4) + rnd() * 1.4));
const hype = ct.map((x) => r3(clamp(0.1 + 0.9 * env(x, PEAK + 1, 4.5) + 0.05 * rnd())));
const flags = hero.flags.filter((f) => !f.text.startsWith("@") && f.text.trim().length > 2);
const top_messages = flags.slice(0, 8).map((f, i) => ({ t_sec: r3(PEAK + f.dt), text: f.text.trim(), author: f.author, score: r3(0.95 - i * 0.07) }));
const comments = [
  { text: "7:41 cand intra lumea in delir, momentul serii", ts_ref_sec: r3(PEAK + 1), like_count: 214 },
  { text: "ascultati drop-ul de la 7:42, nebunie", ts_ref_sec: r3(DROP), like_count: 96 },
  { text: "multimea a facut podeaua sa tremure", ts_ref_sec: r3(PEAK + 6), like_count: 41 },
];

// ---- crowd frames: procedural stage + silhouettes; boxes follow the silhouettes
const FW = 640, FH = 360, nFrames = 14, first = PEAK - 7;
const frames = [];
for (let i = 0; i < nFrames; i++) {
  const ts = first + i;
  const intensity = clamp(0.25 + 0.75 * env(ts, PEAK + 1.5, 5));
  const buf = Buffer.alloc(FW * FH * 3);
  for (let y = 0; y < FH; y++) for (let x = 0; x < FW; x++) {
    const cone = Math.max(0, 1 - Math.abs(x - FW * (0.3 + 0.4 * ((i % 5) / 4))) / (60 + y * 0.9)) * (1 - y / FH) * 70 * intensity;
    const haze = Math.max(0, 1 - Math.abs(y - 150) / 170) * (40 + 70 * intensity);
    const g = 8 + 10 * (y / FH) + cone + haze;
    const o = (y * FW + x) * 3;
    buf[o] = g * 0.85; buf[o + 1] = g * 0.95; buf[o + 2] = g * 1.2;
  }
  const people = Math.round(5 + 9 * intensity + rnd() * 2);
  const boxes = [];
  for (let p = 0; p < people; p++) {
    const row = p % 3, cx = ((p * 97 + i * 13) % 600) + 20, base = 190 + row * 50, sc = 0.7 + row * 0.35;
    const hw = 16 * sc, hh = 19 * sc, sh = 34 * sc, bh = 80 * sc, arms = rnd() > 0.5 && intensity > 0.5 ? 26 * sc : 0;
    const shade = 5 + 4 * row;
    const ell = (ex, ey, rx, ry, col) => { for (let y = Math.max(0, ey - ry | 0); y < Math.min(FH, ey + ry); y++) for (let x = Math.max(0, ex - rx | 0); x < Math.min(FW, ex + rx); x++) if (((x - ex) / rx) ** 2 + ((y - ey) / ry) ** 2 <= 1) { const o = (y * FW + x) * 3; buf[o] = col; buf[o + 1] = col * 1.02; buf[o + 2] = col * 1.1; } };
    ell(cx, base, sh, bh * 0.55, shade); ell(cx, base - bh * 0.55 - hh * 0.6, hw, hh, shade);
    if (arms) { ell(cx - sh * 0.95, base - bh * 0.75 - arms, 5 * sc, arms * 1.3, shade); ell(cx + sh * 0.95, base - bh * 0.75 - arms, 5 * sc, arms * 1.3, shade); }
    const bx = cx - sh, by = base - bh * 0.55 - hh * 1.6 - arms * 0.8;
    boxes.push({ x: Math.max(0, Math.round(bx)), y: Math.max(0, Math.round(by)), w: Math.round(sh * 2), h: Math.round(bh * 1.1 + hh + arms * 0.6), conf: r3(0.55 + 0.4 * rnd()), label: "person" });
  }
  const name = `f_${String(i + 1).padStart(4, "0")}.png`;
  fs.writeFileSync(path.join(imgDir, name), png(FW, FH, buf));
  frames.push({ t_sec: ts, image: `/mock/analysis/${name}`, width: FW, height: FH, boxes, person_count: boxes.length, motion: r3(clamp(0.2 + 0.7 * intensity + 0.08 * rnd())), density: r3(clamp(people / 18)), hype: r3(clamp(0.15 + 0.8 * intensity)) });
}
const peakIdx = frames.reduce((b, f, i) => (f.hype > frames[b].hype ? i : b), 0);

const out = {
  moment_id: "src1_m017", source_id: "src1", version: 1,
  window: { start_sec: 0, end_sec: DUR, peak_sec: PEAK, context_pad_sec: 30 },
  scores: { social: 0.78, audio: 0.64, text: 0.41, visual: 0.58, total: 0.7 },
  why: [
    { signal: "chat_spike", label: "Chat x4.2 vs 5-min baseline", value: 4.2, weight: 0.34, t_sec: PEAK + 1.5 },
    { signal: "bass_drop", label: "Bass drop, sub-bass +9 dB", value: 9.1, weight: 0.27, t_sec: DROP },
    { signal: "crowd_burst", label: "Crowd noise burst, 1.8 s", value: 0.82, weight: 0.17, t_sec: PEAK + 0.5 },
    { signal: "comment_refs", label: "3 timestamped comments", value: 3, weight: 0.12, t_sec: PEAK + 1 },
    { signal: "asr_hit", label: "Transcript keyword hit", value: 0.39, weight: 0.1, t_sec: PEAK },
  ],
  audio: {
    hop_sec: HOP, t, rms_db, onset, spectral_centroid_hz: centroid, bands,
    band_edges_hz: { sub_bass: [20, 60], bass: [60, 250], low_mid: [250, 500], mid: [500, 2000], high_mid: [2000, 4000], presence: [4000, 6000], brilliance: [6000, 16000] },
    spectrogram: { png: "/mock/analysis/spectrogram.png", mel_bins: 96, t0: 0, t1: DUR, fmin: 20, fmax: 16000 },
    bpm: BPM, bpm_confidence: 0.81, beats, drop_sec: DROP, loudness_peak_db: -8.4, key: null,
  },
  chat: { available: true, bin_sec: 1, t: ct, rate: crate, baseline_rate: 3.1, peak_rate: Math.max(...crate), hype, top_messages, comments },
  transcript: [
    { start: PEAK - 4, end: PEAK - 1.2, text: "si acum, ce urmeaza..." },
    { start: PEAK - 1, end: PEAK + 2.4, text: "Beto! Beto! intra pe scena!" },
    { start: PEAK + 3, end: PEAK + 6.5, text: "nu se aude nimic de urlete" },
  ],
  crowd: { available: true, model: "yolo11n", sample_every_sec: 1.0, frames, peak_frame_index: peakIdx },
};
fs.writeFileSync(path.join(web, "src/data/analysis-mock.json"), JSON.stringify(out));
console.log("mock written", frames.length, "frames,", top_messages.length, "msgs");
