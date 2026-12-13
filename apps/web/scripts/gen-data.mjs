// Copies read-only backend artifacts into src/data at build time.
// - signal breakdown (social vs audio/text) from storage/ingest/<src>/moments.json
// - fallback clips fixture from docs/contracts/sample_clips_response.json
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../../..");
const out = path.resolve(here, "../src/data");
fs.mkdirSync(out, { recursive: true });

const clamp = (x) => Math.max(0, Math.min(1, Number(x) || 0));
const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
const signals = {};
for (const src of ["src1", "src2"]) {
  const p = path.join(root, "storage/ingest", src, "moments.json");
  if (!fs.existsSync(p)) continue;
  for (const m of JSON.parse(fs.readFileSync(p, "utf8"))) {
    const b = m.signal_breakdown || {};
    const social = mean([clamp(b.chat_z), clamp(b.hype), clamp((b.comment_ts_refs || 0) / 10)]);
    const audioText = mean([clamp(b.audio_rms_z), clamp(b.bass_score), clamp(b.crowd_burst), clamp(b.asr_hit)]);
    signals[m.moment_id] = {
      social: +social.toFixed(3),
      audio_text: +audioText.toFixed(3),
      peak_sec: m.peak_sec,
      breakdown: b,
    };
  }
}
fs.writeFileSync(path.join(out, "signals.json"), JSON.stringify(signals, null, 1));

const fx = path.join(root, "docs/contracts/sample_clips_response.json");
if (fs.existsSync(fx)) fs.copyFileSync(fx, path.join(out, "clips.fixture.json"));
console.log(`signals: ${Object.keys(signals).length} moments`);
