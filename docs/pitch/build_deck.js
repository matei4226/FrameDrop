const pptxgen = require("pptxgenjs");
const sharp = require("sharp");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const fi = require("react-icons/fi");
const { applyTheme } = require("C:/Users/enach/.claude/skills/synced/66fb67aa-91f9-4422-b77e-12097993a42d_d22ed7bb-8d9f-4b67-8c4f-421ece13259c/pptx/scripts/apply_theme.js");

const OUT = "m:/Hackstage/docs/pitch/FrameDrop_Pitch_Deck.pptx";
const SH = "m:/Hackstage/apps/web/.logs/shots/";
const FIN = "m:/Hackstage/storage/qa/tmp/final/";

// FrameDrop site palette
const K = { bg: "000000", card: "0B0B0F", line: "1E1F26", text: "ECEEE6", muted: "8E948A", dim: "5C6159",
  acid: "C8FF2E", infra: "FF5B2E", ice: "8FD3FF" };
const THEME = { name: "FrameDrop", headFontFace: "Bahnschrift", bodyFontFace: "Segoe UI",
  colors: { dk1: "000000", lt1: "ECEEE6", dk2: "0B0B0F", lt2: "8E948A", accent1: "C8FF2E", accent2: "FF5B2E",
    accent3: "8FD3FF", accent4: "1E1F26", accent5: "5C6159", accent6: "FFFFFF", hlink: "C8FF2E", folHlink: "8FD3FF" } };
const MONO = "Consolas";
const W = 13.333;

const icon = async (Comp, color, px = 256) => {
  const svg = renderToStaticMarkup(React.createElement(Comp, { color: "#" + color, size: px, strokeWidth: 1.6 }));
  const buf = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
};
const LOGO_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#000"/><g fill="none" stroke="#C8FF2E" stroke-width="3.5" stroke-linecap="square"><path d="M18 14v-4h6M40 10h6v4M46 50v4h-6M24 54h-6v-4"/></g><path d="M10 34h12l4-6 5 20 5-30 4 16h14" fill="none" stroke="#ECEEE6" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/><circle cx="36" cy="18" r="3.4" fill="#FF5B2E"/></svg>`;
const band = async (p, top, height) => { const m = await sharp(p).metadata(); const b = await sharp(p).extract({ left: 0, top: Math.round(m.height * top), width: m.width, height: Math.round(m.height * height) }).png().toBuffer(); return "image/png;base64," + b.toString("base64"); };
const topCrop = async (p, ratio) => { const m = await sharp(p).metadata(); const h = Math.min(m.height, Math.round(m.width / ratio)); const b = await sharp(p).extract({ left: 0, top: 0, width: m.width, height: h }).png().toBuffer(); return "image/png;base64," + b.toString("base64"); };
const imgSize = async (p) => { const m = await sharp(p).metadata(); return { w: m.width, h: m.height }; };

(async () => {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE";
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  pres.title = "FrameDrop - Hackstage 2026";
  pres.author = "FrameDrop";
  const C = pres.SchemeColor;
  const logo = "image/png;base64," + (await sharp(Buffer.from(LOGO_SVG)).resize(256, 256).png().toBuffer()).toString("base64");

  pres.defineSlideMaster({ title: "FD", background: { color: K.bg }, objects: [] });

  const spaced = (t) => t.split("").join(" ");
  const header = (s, num, label) => {
    s.addText([{ text: num + "  ", options: { color: K.acid, bold: true } }, { text: spaced(label.toUpperCase()), options: { color: K.muted, bold: true } }],
      { x: 0.6, y: 0.42, w: 8.5, h: 0.4, fontFace: MONO, fontSize: 15, margin: 0, isTextBox: true, objectName: "section_label" });
    s.addImage({ data: logo, x: 10.55, y: 0.36, w: 0.48, h: 0.48, objectName: "logo_mark" });
    s.addText([{ text: "FRAME", options: { color: K.text } }, { text: "DROP", options: { color: K.acid } }],
      { x: 11.1, y: 0.37, w: 1.7, h: 0.46, fontFace: "Bahnschrift", bold: true, fontSize: 20, margin: 0, valign: "middle", isTextBox: true, objectName: "logo_word" });
    s.addShape(pres.shapes.LINE, { x: 0.6, y: 0.98, w: W - 1.2, h: 0, line: { color: K.line, width: 0.75 }, objectName: "header_rule" });
    s.addShape(pres.shapes.LINE, { x: 0.6, y: 0.98, w: 1.65, h: 0, line: { color: K.acid, width: 2.25 }, objectName: "header_accent" });
  };
  const title = (s, t, sub, subColor = K.ice) => {
    s.addText(t, { x: 0.6, y: 1.25, w: 12.1, h: 0.85, fontFace: "Bahnschrift", bold: true, fontSize: 40, color: C.background1, margin: 0, valign: "top", isTextBox: true, objectName: "title" });
    if (sub) s.addText(sub, { x: 0.6, y: 2.08, w: 12.1, h: 0.5, fontSize: 22, color: subColor, margin: 0, isTextBox: true, objectName: "subtitle" });
  };
  const tagline = (s, t, color = K.infra, y = 6.78) =>
    s.addText(t, { x: 0.6, y, w: W - 1.2, h: 0.4, fontSize: 15, italic: true, color, align: "center", margin: 0, isTextBox: true, objectName: "tagline" });
  const card = (s, x, y, w, h, accent, name) => {
    s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: K.card }, line: { color: K.line, width: 0.75 }, objectName: name });
    if (accent) s.addShape(pres.shapes.RECTANGLE, { x, y, w, h: 0.05, fill: { color: accent }, line: { color: accent, width: 0 }, objectName: name + "_top" });
  };
  const shot = async (s, path, x, y, w, name, border = K.line) => {
    const { w: iw, h: ih } = await imgSize(path);
    const h = w * ih / iw;
    s.addShape(pres.shapes.RECTANGLE, { x: x - 0.04, y: y - 0.04, w: w + 0.08, h: h + 0.08, fill: { color: K.card }, line: { color: border, width: 1 }, objectName: name + "_frame" });
    s.addImage({ path, x, y, w, h, objectName: name, altText: name });
    return h;
  };
  const crop = async (s, path, x, y, w, h, name, transparency = 0) => {
    const { w: iw, h: ih } = await imgSize(path);
    const r = w / h, ir = iw / ih;
    const sizing = ir > r ? { type: "cover", w, h } : { type: "cover", w, h };
    s.addImage({ path, x, y, w, h, sizing, transparency, objectName: name, altText: name });
  };

  // ============ 1. COVER ============
  pres.addSection({ title: "Cover" });
  let s = pres.addSlide({ masterName: "FD", sectionTitle: "Cover" });
  s.addImage({ data: await band(SH + "d-act0.png", 0.15, 0.45), x: 0, y: 0.9, w: W, h: W * (0.45 * 900 / 1440) , transparency: 70, objectName: "cover_seismograph", altText: "seismograph of chat and bass" });
  s.addText(spaced("HACKSTAGE 2026") + "   ·   " + spaced("LIVE"), { x: 0.6, y: 0.45, w: 7, h: 0.35, fontFace: MONO, fontSize: 13, color: K.muted, margin: 0, isTextBox: true });
  s.addText(spaced("v1.0  ·  framedrop.online"), { x: 7.2, y: 0.45, w: 5.55, h: 0.35, fontFace: MONO, fontSize: 13, color: K.muted, align: "right", margin: 0, isTextBox: true });
  s.addImage({ data: logo, x: 1.75, y: 1.62, w: 1.3, h: 1.3, objectName: "cover_mark" });
  s.addText([{ text: "FRAME", options: { color: K.text } }, { text: "DROP", options: { color: K.acid } }],
    { x: 3.25, y: 1.45, w: 8.6, h: 1.6, fontFace: "Bahnschrift", bold: true, fontSize: 96, charSpacing: 1, margin: 0, valign: "middle", isTextBox: true, objectName: "cover_wordmark" });
  s.addText("The autonomous clip & distribution engine for live media.", { x: 0.6, y: 3.35, w: W - 1.2, h: 0.5, fontSize: 24, color: C.background1, align: "center", margin: 0, isTextBox: true });
  s.addText("Detect. Cut. Rank. Ship.", { x: 0.6, y: 3.95, w: W - 1.2, h: 0.65, fontFace: "Bahnschrift", bold: true, fontSize: 34, color: K.acid, align: "center", margin: 0, isTextBox: true });
  s.addText("From a 10-hour livestream to TikTok drafts, with no editor.", { x: 0.6, y: 4.62, w: W - 1.2, h: 0.4, fontSize: 16, italic: true, color: K.infra, align: "center", margin: 0, isTextBox: true });
  s.addShape(pres.shapes.LINE, { x: 2.0, y: 5.25, w: W - 4.0, h: 0, line: { color: K.line, width: 0.75 } });
  const cs = [["61,832", "chat messages read"], ["10h 15m", "of livestream analysed"], ["30", "9:16 clips shipped"], ["5", "drafts sent to TikTok"]];
  cs.forEach(([n, l], i) => {
    const x = 2.0 + i * ((W - 4.0) / 4);
    s.addText([{ text: n, options: { fontFace: MONO, bold: true, fontSize: 28, color: C.background1, breakLine: true } }, { text: l, options: { fontSize: 13, color: K.muted } }],
      { x, y: 5.38, w: (W - 4.0) / 4, h: 0.95, align: "center", margin: 0, valign: "middle", isTextBox: true, objectName: `cover_stat${i}` });
  });
  s.addShape(pres.shapes.LINE, { x: 2.0, y: 6.45, w: W - 4.0, h: 0, line: { color: K.line, width: 0.75 } });
  // corner brackets (the logo motif)
  [[0.45, 6.55, 0], [W - 1.05, 6.55, 1]].forEach(([x, y, r], i) => {
    s.addShape(pres.shapes.LINE, { x: r ? x + 0.6 : x, y, w: 0, h: 0.55, line: { color: K.acid, width: 1.5 }, objectName: `bracket_v${i}` });
    s.addShape(pres.shapes.LINE, { x, y: y + 0.55, w: 0.6, h: 0, line: { color: K.acid, width: 1.5 }, objectName: `bracket_h${i}` });
  });
  s.addText(spaced("PITCH  ·  HACKSTAGE"), { x: 0.6, y: 6.75, w: W - 1.2, h: 0.35, fontFace: MONO, fontSize: 12, bold: true, color: K.dim, align: "center", margin: 0, isTextBox: true });
  s.addNotes("FrameDrop is an autonomous clip and distribution engine for live media. It read 61,832 chat messages and a 10-hour festival livestream, found the moments that matter, cut them into 30 vertical clips and already sent drafts to TikTok - with no editor in the loop. Detect, cut, rank, ship.");

  // ============ 2. PROBLEM ============
  pres.addSection({ title: "Problem" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Problem" });
  header(s, "01", "The problem");
  title(s, "The best moment is gone before anyone clips it.", "Live media is too long, too loud and too fast for humans.", K.muted);
  const probs = [
    [fi.FiClock, "Too Long", "A festival day is 10+ hours of VOD. Nobody scrubs it all.", K.acid],
    [fi.FiMessageSquare, "Too Loud", "61,832 chat messages, comments and crowd noise - all at once.", K.infra],
    [fi.FiTrendingDown, "Too Late", "Clips ship days later. Nothing learns from what got shared.", K.ice],
  ];
  for (const [i, [Ic, h, b, col]] of probs.entries()) {
    const x = 0.6 + i * 4.1;
    card(s, x, 3.05, 3.9, 2.95, col, `prob${i}`);
    s.addText(h, { x: x + 0.4, y: 3.4, w: 2.4, h: 0.6, fontFace: "Bahnschrift", bold: true, fontSize: 26, color: C.background1, margin: 0, isTextBox: true });
    s.addImage({ data: await icon(Ic, col), x: x + 3.0, y: 3.38, w: 0.62, h: 0.62, objectName: `prob${i}_icon` });
    s.addText(b, { x: x + 0.4, y: 4.45, w: 3.2, h: 1.3, fontSize: 16, color: "C9CCC4", margin: 0, valign: "top", isTextBox: true });
  }
  tagline(s, "The internet does not lack footage. It lacks an editor that never sleeps.");
  s.addNotes("Festivals, labels and studios sit on hours of footage. The moment that would go viral is buried in a 10-hour VOD and tens of thousands of chat messages. Clipping is manual: it is too long to watch, too loud to read, and too late when it finally ships - and nothing learns from what actually got shared.");

  // ============ 3. PRODUCT ============
  pres.addSection({ title: "Product" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Product" });
  header(s, "02", "The product");
  title(s, "FrameDrop is not a clipping tool.", "It is an autonomous clip & distribution engine.");
  const steps = [
    [fi.FiRadio, "Listens", "Chat, comments, audio, speech and crowd - on one timeline", K.acid],
    [fi.FiCpu, "Understands", "Peaks scored and de-duplicated with NMS", K.ice],
    [fi.FiScissors, "Cuts", "A/B 9:16 clips with grounded hooks and live captions", K.infra],
    [fi.FiSend, "Ships", "Ranked hub, 1-click download, auto-sent to TikTok drafts", K.acid],
  ];
  for (const [i, [Ic, h, b, col]] of steps.entries()) {
    const x = 0.6 + i * 3.1;
    card(s, x, 2.95, 2.9, 3.25, col, `step${i}`);
    s.addText(h, { x: x + 0.3, y: 3.25, w: 1.95, h: 0.55, fontFace: "Bahnschrift", bold: true, fontSize: 21, color: C.background1, margin: 0, isTextBox: true });
    s.addImage({ data: await icon(Ic, col), x: x + 2.28, y: 3.28, w: 0.42, h: 0.42, objectName: `step${i}_icon` });
    s.addShape(pres.shapes.LINE, { x: x + 0.3, y: 4.05, w: 0.5, h: 0, line: { color: col, width: 2 } });
    s.addText(b, { x: x + 0.3, y: 4.3, w: 2.35, h: 1.7, fontSize: 16, color: "C9CCC4", margin: 0, valign: "top", isTextBox: true });
    if (i < 3) s.addText("›", { x: x + 2.9, y: 4.3, w: 0.2, h: 0.5, fontSize: 28, bold: true, color: K.acid, align: "center", margin: 0, isTextBox: true });
  }
  tagline(s, "A festival. A label. A film studio. Paste a link - get ranked viral clips in your TikTok drafts.");
  s.addNotes("FrameDrop listens to every signal around a moment, understands which peaks matter, cuts two vertical variants with hooks grounded in what was actually said, and ships them: a ranked public hub with one-click download, plus automatic delivery to TikTok drafts.");

  // ============ 4. PROOF ============
  pres.addSection({ title: "Proof" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Proof" });
  header(s, "03", "The proof");
  s.addText("We ran it on real live media this weekend.", { x: 0.6, y: 1.25, w: 12.1, h: 0.85, fontFace: "Bahnschrift", bold: true, fontSize: 40, color: C.background1, margin: 0, valign: "top", isTextBox: true });
  s.addText("Beach, Please! festival · BuzzHouse trailer & film · INNA music video", { x: 0.6, y: 2.08, w: 7.4, h: 0.4, fontSize: 17, color: K.ice, margin: 0, isTextBox: true });
  const tiles = [
    ["Chat messages", "61,832", "read second by second"], ["Livestream", "10h 15m", "Beach, Please! Day 1"], ["Clips shipped", "30", "A/B 9:16, 4 sources"],
    ["Peak chat spike", "x11.8", "vs 5-min baseline"], ["Crowd boxes", "1,621", "YOLO11 person detections"], ["Trailer peak", "0:58", "viewer hot window 1:00-1:30"],
    ["TikTok drafts", "5", "delivered via official API"], ["Public checks", "148/148", "proxy + API QA pass"], ["Page load", "432 ms", "LCP on framedrop.online"],
  ];
  tiles.forEach(([l, v, sub], i) => {
    const c = i % 3, r = Math.floor(i / 3);
    const x = 0.6 + c * 2.5, y = 2.95 + r * 1.27;
    card(s, x, y, 2.38, 1.15, [K.acid, K.infra, K.ice][c], `tile${i}`);
    s.addText(spaced(l.toUpperCase()), { x: x + 0.18, y: y + 0.13, w: 2.1, h: 0.25, fontFace: MONO, fontSize: 8.5, color: K.muted, margin: 0, isTextBox: true });
    s.addText(v, { x: x + 0.18, y: y + 0.36, w: 2.1, h: 0.48, fontFace: MONO, bold: true, fontSize: 24, color: C.background1, margin: 0, isTextBox: true });
    s.addText(sub, { x: x + 0.18, y: y + 0.83, w: 2.1, h: 0.25, fontSize: 10, italic: true, color: K.muted, margin: 0, isTextBox: true });
  });
  s.addText("Chat spike vs baseline - festival moments", { x: 8.35, y: 2.95, w: 4.4, h: 0.35, fontSize: 13, bold: true, color: C.background1, align: "center", margin: 0, isTextBox: true });
  s.addChart(pres.charts.BAR, [{ name: "Chat x baseline", labels: ["Vanilla", "Prettifun", "Minelli", "04:04", "Xavier", "Nemzzz", "Albert NBN"], values: [6.6, 2.5, 7.5, 11.2, 3.8, 11.8, 6.5] }], {
    x: 8.3, y: 3.3, w: 4.5, h: 3.35, barDir: "col", chartColors: [K.acid],
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0\"x\"", dataLabelColor: K.text, dataLabelFontSize: 10, dataLabelFontFace: "+mn-lt",
    catAxisLabelColor: K.muted, catAxisLabelFontSize: 9, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
    valAxisHidden: true, valAxisMaxVal: 14, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false, barGapWidthPct: 45,
    objectName: "chat_spike_chart",
  });
  s.addText(spaced("Every clip has an inspectable Why panel  ·  every number comes from the live system"), { x: 0.6, y: 6.85, w: W - 1.2, h: 0.3, fontSize: 10, color: K.dim, align: "center", margin: 0, isTextBox: true });
  s.addNotes("This is not a mockup. This weekend FrameDrop read 61,832 chat messages from a 10-hour Beach, Please! livestream, found chat spikes up to 11.8 times the baseline, detected 1,621 people in crowd frames, and shipped 30 clips. On the BuzzHouse trailer it found the peak at 0:58, inside the window viewers watched most. Five drafts are already in a TikTok inbox, and the public site passes every QA check.");

  // ============ 5. WHY THIS CLIP ============
  pres.addSection({ title: "Explainability" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Explainability" });
  header(s, "04", "Why this clip");
  title(s, "Every clip explains itself.", "A tactical dashboard behind each cut - not a black box.");
  s.addShape(pres.shapes.RECTANGLE, { x: 0.56, y: 2.81, w: 7.68, h: 3.88, fill: { color: K.card }, line: { color: K.acid, width: 1 }, objectName: "why_frame" });
  s.addImage({ data: await topCrop(FIN + "why-src1-1440.png", 7.6 / 3.8), x: 0.6, y: 2.85, w: 7.6, h: 3.8, objectName: "why_dashboard", altText: "Why this clip dashboard" });
  const hh = 3.8;
  const callouts = [
    [K.acid, "Timeline", "Peak marker, A/B trims, scrub-synced video"],
    [K.ice, "Audio", "Spectrogram, 7 bands, BPM 123, bass drop at 4:04:24"],
    [K.infra, "Social", "Chat 10.4/s vs 0.9/s baseline: x11.2"],
    [K.acid, "Crowd", "YOLO11 boxes, motion and density per frame"],
  ];
  callouts.forEach(([col, h, b], i) => {
    const y = 2.85 + i * 1.0;
    card(s, 8.55, y, 4.2, 0.86, null, `call${i}`);
    s.addShape(pres.shapes.OVAL, { x: 8.75, y: y + 0.3, w: 0.26, h: 0.26, fill: { color: col }, line: { color: col } });
    s.addText([{ text: h, options: { bold: true, fontSize: 15, color: C.background1, breakLine: true } }, { text: b, options: { fontSize: 12, color: "C9CCC4" } }],
      { x: 9.15, y: y + 0.07, w: 3.5, h: 0.72, margin: 0, valign: "middle", isTextBox: true });
  });
  tagline(s, "Judges, artists and editors can see exactly why a moment was cut.", K.infra, 6.92);
  s.addNotes("Open any clip and you get a Palantir-style Why panel: the timeline with the peak and both trims, the spectrogram and seven frequency bands with BPM and the bass drop, chat rate against its five-minute baseline, and YOLO person boxes on the crowd frames. Every cut is explainable.");

  // ============ 6. HOW IT WORKS ============
  pres.addSection({ title: "How it works" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "How it works" });
  header(s, "05", "How it works");
  title(s, "Open-source primitives. Custom judgment.", "Where the differentiation lives: selection, grounding, ranking.");
  const pipe = [
    ["INGEST", "yt-dlp VOD + live chat + comments on one t_sec timeline. FFmpeg audio. faster-whisper words.", K.ice],
    ["SCORE + NMS", "Chat z-score, hype, bass and crowd bursts, speech, YOLO11 vision. Rolling windows, non-max suppression.", K.acid],
    ["HOOK + RENDER", "Local Qwen hooks grounded in transcript and chat - no invented facts. ASS captions, 1080x1920.", K.infra],
    ["LEARN + SHIP", "Downloads and metrics re-weight signals. Throttled TikTok drafts queue.", K.acid],
  ];
  pipe.forEach(([h, b, col], i) => {
    const x = 0.6 + i * 3.1;
    card(s, x, 2.95, 2.9, 2.75, col, `pipe${i}`);
    s.addText(String(i + 1).padStart(2, "0"), { x: x + 0.3, y: 3.18, w: 1, h: 0.5, fontFace: MONO, bold: true, fontSize: 24, color: col, margin: 0, isTextBox: true });
    s.addText(spaced(h), { x: x + 0.3, y: 3.75, w: 2.5, h: 0.35, fontFace: MONO, bold: true, fontSize: 12, color: C.background1, margin: 0, isTextBox: true });
    s.addText(b, { x: x + 0.3, y: 4.2, w: 2.4, h: 1.4, fontSize: 13.5, color: "C9CCC4", margin: 0, valign: "top", isTextBox: true });
    if (i < 3) s.addText("›", { x: x + 2.9, y: 4.0, w: 0.2, h: 0.5, fontSize: 28, bold: true, color: K.acid, align: "center", margin: 0, isTextBox: true });
  });
  const stack = ["yt-dlp", "FFmpeg", "faster-whisper", "librosa", "YOLO11", "Ollama · Qwen", "FastAPI", "Next.js", "GSAP", "Cloudflare"];
  stack.forEach((t, i) => {
    const x = 0.6 + i * 1.218;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 6.0, w: 1.12, h: 0.42, rectRadius: 0.21, fill: { color: K.card }, line: { color: K.line, width: 0.75 } });
    s.addText(t, { x, y: 6.0, w: 1.12, h: 0.42, fontSize: 10, color: C.background1, align: "center", valign: "middle", margin: 0, isTextBox: true });
  });
  tagline(s, "We built the judgment, not the plumbing.");
  s.addNotes("We did not reinvent primitives: yt-dlp, FFmpeg, faster-whisper, librosa, YOLO and a local Qwen model do the heavy lifting. Our code is the judgment: aligning every signal on one timeline, scoring and non-max suppression, grounding hooks so the model never invents facts, and the learning loop plus a throttled TikTok drafts queue.");

  // ============ 7. TRY IT LIVE ============
  pres.addSection({ title: "Live" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Live" });
  header(s, "06", "Try it live");
  title(s, "Scan it. It is running right now.", null);
  card(s, 0.6, 2.35, 3.9, 3.9, K.acid, "qr_card");
  s.addImage({ path: "m:/Hackstage/docs/pitch/qr_framedrop.png", x: 0.9, y: 2.65, w: 3.3, h: 3.3, objectName: "qr_code", altText: "QR code to https://framedrop.online" });
  s.addText("framedrop.online", { x: 0.6, y: 6.35, w: 3.9, h: 0.5, fontFace: MONO, bold: true, fontSize: 22, color: K.acid, align: "center", margin: 0, isTextBox: true });
  const hh2 = await shot(s, SH + "d-act2.png", 4.95, 2.35, 7.8, "hero_shot", K.line);
  const feats = ["Playhead sweeps 10 h of real chat and bass", "Zooms into the spike, 16:9 morphs to 9:16", "Open Why, toggle A/B, download, upload a link"];
  feats.forEach((t, i) => s.addText([{ text: "›  ", options: { color: K.acid, bold: true } }, { text: t, options: { color: "C9CCC4" } }],
    { x: 4.95, y: 2.35 + hh2 + 0.25 + i * 0.36, w: 7.8, h: 0.34, fontSize: 14, margin: 0, isTextBox: true }));
  s.addNotes("This is live at framedrop.online - scan the QR code. Scroll the first screen: a neon playhead sweeps the real 10-hour stream, locks onto the spike and the frame morphs from 16:9 to 9:16. Open any clip's Why panel, toggle A and B, download it, or paste your own YouTube link.");

  // ============ 8. WHO PAYS ============
  pres.addSection({ title: "Business" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Business" });
  header(s, "07", "Business model / Moats");
  title(s, "Every fan becomes a distributor.", "And the ranking gets smarter with every share.");
  s.addText(spaced("WHO PAYS"), { x: 0.6, y: 2.85, w: 6, h: 0.35, fontFace: MONO, bold: true, fontSize: 14, color: K.ice, margin: 0, isTextBox: true });
  s.addText(spaced("THREE COMPOUNDING MOATS"), { x: 6.95, y: 2.85, w: 5.8, h: 0.35, fontFace: MONO, bold: true, fontSize: 14, color: K.infra, margin: 0, isTextBox: true });
  const pays = [["FESTIVALS & EVENTS", "Per-stream SaaS", "Clips of every set within minutes of the drop."], ["LABELS & ARTISTS", "Per-clip + analytics", "Fan-ready 9:16 cuts that point back to the release."], ["FILM STUDIOS", "Campaign licence", "Trailer and film moments ranked by real attention."]];
  const moats = [[fi.FiLayers, "Multimodal timeline", "Chat, audio, speech and vision aligned to the second."], [fi.FiRepeat, "Feedback data loop", "Downloads and shares retrain what gets cut next."], [fi.FiShield, "Grounded generation", "Hooks never invent facts - safe for brands."]];
  for (const [i, [k, h, b]] of pays.entries()) {
    const y = 3.35 + i * 1.12;
    card(s, 0.6, y, 6.0, 0.98, null, `pay${i}`);
    s.addText([{ text: spaced(k), options: { fontFace: MONO, fontSize: 9, color: K.ice, breakLine: true } }, { text: h, options: { bold: true, fontSize: 17, color: K.text, breakLine: true } }, { text: b, options: { fontSize: 12, color: K.muted } }],
      { x: 0.85, y: y + 0.06, w: 5.6, h: 0.88, margin: 0, valign: "middle", isTextBox: true });
  }
  for (const [i, [Ic, h, b]] of moats.entries()) {
    const y = 3.35 + i * 1.12;
    card(s, 6.95, y, 5.8, 0.98, null, `moat${i}`);
    s.addText([{ text: h, options: { bold: true, fontSize: 17, color: K.text, breakLine: true } }, { text: b, options: { fontSize: 12, color: K.muted } }],
      { x: 7.2, y: y + 0.08, w: 4.6, h: 0.84, margin: 0, valign: "middle", isTextBox: true });
    s.addImage({ data: await icon(Ic, K.infra), x: 12.05, y: y + 0.22, w: 0.54, h: 0.54, objectName: `moat${i}_icon` });
  }
  tagline(s, "We only win when the clip travels - and every share makes the next cut smarter.");
  s.addNotes("Festivals pay per stream, labels and artists per clip plus analytics, studios per campaign. The moats compound: a multimodal timeline nobody else aligns to the second, a feedback loop where every download and share improves the next cut, and grounded generation that never invents facts - which brands require.");

  // ============ 9. ROADMAP ============
  pres.addSection({ title: "Roadmap" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Roadmap" });
  header(s, "08", "The destination");
  title(s, "Livestream VODs are the proving ground.", "The destination is every live moment, everywhere.");
  const road = [
    ["SHIPPED", K.acid, "Multimodal peaks · A/B 9:16 · Why panel · YOLO crowd vision · TikTok drafts · public upload"],
    ["NEXT", K.ice, "Real-time clipping while the stream is still live · direct publish to TikTok, Reels, Shorts"],
    ["THEN", K.text, "Learned ranker on real engagement · creator & label dashboards · multi-language hooks"],
    ["LATER", K.infra, "Sports, esports, concerts, TV - any live feed, clipped and distributed in seconds"],
  ];
  road.forEach(([k, col, t], i) => {
    const y = 2.95 + i * 0.86;
    card(s, 0.6, y, W - 1.2, 0.74, null, `road${i}`);
    s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y, w: 0.06, h: 0.74, fill: { color: col }, line: { color: col, width: 0 } });
    s.addText(spaced(k), { x: 0.9, y, w: 1.9, h: 0.74, fontFace: MONO, bold: true, fontSize: 15, color: col, valign: "middle", margin: 0, isTextBox: true });
    s.addShape(pres.shapes.LINE, { x: 2.9, y: y + 0.17, w: 0, h: 0.4, line: { color: K.line, width: 0.75 } });
    s.addText(t, { x: 3.1, y, w: 9.4, h: 0.74, fontSize: 15, color: K.text, valign: "middle", margin: 0, isTextBox: true });
  });
  tagline(s, "At full scale: every live moment clipped, explained and distributed - while the crowd is still cheering.");
  s.addNotes("This weekend we shipped multimodal peak detection, A/B vertical clips, the Why panel, crowd vision, TikTok drafts and public upload. Next: clipping while the stream is still live and direct publishing to TikTok, Reels and Shorts. Then a learned ranker on real engagement. Later: any live feed - sports, esports, concerts, TV.");

  // ============ 10. CLOSE ============
  pres.addSection({ title: "Close" });
  s = pres.addSlide({ masterName: "FD", sectionTitle: "Close" });
  s.addImage({ data: await band(SH + "d-act0.png", 0.15, 0.45), x: 0, y: 1.8, w: W, h: W * (0.45 * 900 / 1440), transparency: 82, objectName: "close_bg", altText: "seismograph" });
  s.addImage({ data: logo, x: 5.92, y: 1.0, w: 1.5, h: 1.5, objectName: "close_mark" });
  s.addText("The crowd already chose the moment.", { x: 0.6, y: 2.85, w: W - 1.2, h: 0.8, fontFace: "Bahnschrift", bold: true, fontSize: 40, color: C.background1, align: "center", margin: 0, isTextBox: true });
  s.addText("FrameDrop ships it.", { x: 0.6, y: 3.6, w: W - 1.2, h: 0.8, fontFace: "Bahnschrift", bold: true, fontSize: 40, color: K.acid, align: "center", margin: 0, isTextBox: true });
  s.addImage({ path: "m:/Hackstage/docs/pitch/qr_framedrop.png", x: 5.92, y: 4.65, w: 1.5, h: 1.5, objectName: "close_qr", altText: "QR code to https://framedrop.online" });
  s.addText("framedrop.online", { x: 0.6, y: 6.25, w: W - 1.2, h: 0.5, fontFace: MONO, bold: true, fontSize: 22, color: K.text, align: "center", margin: 0, isTextBox: true });
  s.addText("Try it now.", { x: 0.6, y: 6.75, w: W - 1.2, h: 0.4, fontSize: 15, italic: true, color: K.infra, align: "center", margin: 0, isTextBox: true });
  s.addNotes("The crowd already chose the moment - in chat, in the bass drop, in the people jumping. FrameDrop finds it, explains it, cuts it and ships it. Try it now at framedrop.online.");

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote " + OUT);
})().catch((e) => { console.error(e); process.exit(1); });

