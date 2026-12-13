import fixture from "@/data/clips.fixture.json";
import signalsData from "@/data/signals.json";

export type Source = {
  id: string;
  title: string;
  channel?: string;
  url?: string;
  source_type?: string;
  duration_sec?: number;
};

export type Clip = {
  id: string;
  moment_id: string;
  variant_code: "A" | "B" | string;
  hook_text: string;
  caption_text: string;
  tags: string[];
  status: string;
  rank_score: number;
  hype_score: number;
  thumb_url: string;
  video_url: string;
  preview_url?: string | null;
  analysis_url?: string | null;
  signal_breakdown?: Record<string, number> | null;
  download_count: number;
  duration_sec: number;
  created_at: string;
  start_sec: number;
  end_sec: number;
  peak_sec: number;
  context_summary: string;
  is_demo: boolean;
  source: Source;
};

export type ClipsResponse = { items: Clip[]; next_cursor: string | null; total: number };

export type SignalInfo = { social: number; audio_text: number; peak_sec: number; breakdown: Record<string, number> };
export const SIGNALS = signalsData as unknown as Record<string, SignalInfo>;

export type OptimizerResult = {
  version: number;
  previous_version?: number;
  weights: Record<string, number>;
  previous_weights?: Record<string, number>;
  rank_changes: Array<{ clip_id: string; old_rank: number; new_rank: number; old_score: number; new_score: number }>;
};

export const SortKeys = ["rank_score", "hype_score", "downloads", "created_at"] as const;
export type SortKey = (typeof SortKeys)[number];

export const FEATURED: Record<string, { label: string; kind: string }> = {
  src1: { label: "Beach, Please! Live", kind: "Festival livestream · 10 h" },
  src2: { label: "BuzzHouse Trailer", kind: "Movie trailer" },
  src3: { label: "Global Records", kind: "Music video" },
  src4: { label: "BuzzHouse: The Movie", kind: "Feature film" },
};

const BASE = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/+$/, "");

/** Strip absolute backend origins so media always loads through the same-origin proxy. */
export function sameOrigin(u: string): string {
  if (!u) return u;
  return u.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000(?=\/)/, BASE);
}

function normalize(c: Clip): Clip {
  return {
    ...c,
    video_url: sameOrigin(c.video_url),
    thumb_url: sameOrigin(c.thumb_url),
    preview_url: c.preview_url ? sameOrigin(c.preview_url) : null,
  };
}

export function realOnly(items: Clip[]): Clip[] {
  return items.filter((c) => !c.is_demo && !c.id.startsWith("demo"));
}

export async function fetchClips(sort: SortKey): Promise<{ items: Clip[]; offline: boolean }> {
  try {
    const r = await fetch(`${BASE}/api/v1/clips?include_demo=false&limit=100&sort_by=${sort}`, { cache: "no-store" });
    if (!r.ok) throw new Error(String(r.status));
    const d = (await r.json()) as ClipsResponse;
    return { items: realOnly(d.items).map(normalize), offline: false };
  } catch {
    const items = realOnly((fixture as unknown as ClipsResponse).items).map(normalize);
    return { items: sortLocal(items, sort), offline: true };
  }
}

export function sortLocal(items: Clip[], sort: SortKey): Clip[] {
  const key = (c: Clip) =>
    sort === "downloads" ? c.download_count : sort === "created_at" ? Date.parse(c.created_at) : c[sort];
  return [...items].sort((a, b) => key(b) - key(a));
}

export async function patchTags(id: string, tags: string[]): Promise<Clip> {
  const r = await fetch(`${BASE}/api/v1/clips/${id}/tags`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ tags }),
  });
  if (!r.ok) throw new Error(`tags ${r.status}`);
  return normalize((await r.json()) as Clip);
}

export async function postMetrics(id: string, body: Record<string, unknown>): Promise<void> {
  const r = await fetch(`${BASE}/api/v1/clips/${id}/metrics`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`metrics ${r.status}`);
}

export async function runOptimizer(): Promise<OptimizerResult> {
  const r = await fetch(`${BASE}/api/v1/optimizer/run`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ simulate: true }),
  });
  if (!r.ok) throw new Error(`optimizer ${r.status}`);
  return (await r.json()) as OptimizerResult;
}

export function downloadUrl(id: string): string {
  return `${BASE}/api/v1/clips/${id}/download`;
}

export function fmtTime(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(r).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export const CATEGORIES = ["punchline", "plot_twist", "crowd_roar", "drop", "hype", "funny", "shock", "wholesome", "intense"];

/** In-page playback URL: 540x960 preview, falling back to the full MP4. */
export function playUrl(c: Clip): string {
  return c.preview_url || c.video_url;
}

/** Signal info: API signal_breakdown first, build-time data as fallback. */
export function signalFor(c: Clip): SignalInfo | undefined {
  const fb = SIGNALS[c.moment_id];
  const b = c.signal_breakdown;
  if (!b) return fb;
  const avg = (xs: number[]) => xs.reduce((a, v) => a + v, 0) / xs.length;
  return {
    social: fb?.social ?? Math.min(1, b.chat_z ?? 0),
    audio_text: fb?.audio_text ?? avg([b.audio_rms_z ?? 0, b.bass_score ?? 0, b.crowd_burst ?? 0, b.asr_hit ?? 0]),
    peak_sec: fb?.peak_sec ?? c.peak_sec,
    breakdown: b,
  };
}

/* ------------------------------------------------------------------ analysis (docs/contracts/ANALYSIS.md) */
import analysisMock from "@/data/analysis-mock.json";

export type CrowdBox = { x: number; y: number; w: number; h: number; conf: number; label: string };
export type CrowdFrame = {
  t_sec: number;
  image: string;
  width: number;
  height: number;
  boxes: CrowdBox[];
  person_count: number;
  motion: number;
  density: number;
  hype: number;
};
export type Analysis = {
  moment_id: string;
  source_id: string;
  version: number;
  window: { start_sec: number; end_sec: number; peak_sec: number; context_pad_sec: number };
  scores: { social: number; audio: number; text: number; visual: number; total: number };
  why: Array<{ signal: string; label: string; value: number; weight: number; t_sec: number }>;
  audio?: {
    hop_sec: number;
    t: number[];
    rms_db: number[];
    onset: number[];
    spectral_centroid_hz?: number[];
    bands: Record<string, number[]>;
    band_edges_hz?: Record<string, [number, number]>;
    spectrogram?: { png: string; mel_bins: number; t0: number; t1: number; fmin: number; fmax: number };
    bpm: number;
    bpm_confidence?: number;
    beats: number[];
    drop_sec: number | null;
    loudness_peak_db: number;
    key?: string | null;
  };
  chat?: {
    available: boolean;
    bin_sec: number;
    t: number[];
    rate: number[];
    baseline_rate: number;
    peak_rate: number;
    hype: number[];
    top_messages: Array<{ t_sec: number; text: string; author: string; score: number }>;
    comments: Array<{ text: string; ts_ref_sec: number; like_count: number }>;
  };
  transcript?: Array<{ start: number; end: number; text: string }>;
  crowd?: { available: boolean; model: string; sample_every_sec: number; frames: CrowdFrame[]; peak_frame_index: number };
};

function fixImages(a: Analysis): Analysis {
  const o = { ...a };
  if (o.audio?.spectrogram) o.audio = { ...o.audio, spectrogram: { ...o.audio.spectrogram, png: sameOrigin(o.audio.spectrogram.png) } };
  if (o.crowd) o.crowd = { ...o.crowd, frames: (o.crowd.frames || []).map((f) => ({ ...f, image: sameOrigin(f.image) })) };
  return o;
}

/** Shift the offline fixture onto the requested moment's timeline so overlays line up with the real clip. */
function adaptMock(c: Clip): Analysis {
  const m = JSON.parse(JSON.stringify(analysisMock)) as Analysis;
  const d = c.peak_sec - m.window.peak_sec;
  const sh = (x: number) => +(x + d).toFixed(3);
  m.moment_id = c.moment_id;
  m.source_id = c.source.id;
  m.window = { ...m.window, start_sec: sh(m.window.start_sec), end_sec: sh(m.window.end_sec), peak_sec: c.peak_sec };
  m.why = m.why.map((w) => ({ ...w, t_sec: sh(w.t_sec) }));
  if (m.audio) {
    m.audio.t = m.audio.t.map(sh);
    m.audio.beats = m.audio.beats.map(sh);
    if (m.audio.drop_sec != null) m.audio.drop_sec = sh(m.audio.drop_sec);
    if (m.audio.spectrogram) m.audio.spectrogram = { ...m.audio.spectrogram, t0: sh(m.audio.spectrogram.t0), t1: sh(m.audio.spectrogram.t1) };
  }
  if (m.chat) {
    m.chat.t = m.chat.t.map(sh);
    m.chat.top_messages = m.chat.top_messages.map((x) => ({ ...x, t_sec: sh(x.t_sec) }));
    m.chat.comments = m.chat.comments.map((x) => ({ ...x, ts_ref_sec: sh(x.ts_ref_sec) }));
  }
  m.transcript = m.transcript?.map((x) => ({ ...x, start: sh(x.start), end: sh(x.end) }));
  if (m.crowd) m.crowd.frames = m.crowd.frames.map((f) => ({ ...f, t_sec: sh(f.t_sec) }));
  return m;
}

/** Live API first (200 = real analysis); fixture fallback keeps the dashboard working before/without the files. */
export async function fetchAnalysis(c: Clip): Promise<{ data: Analysis; live: boolean }> {
  try {
    const r = await fetch(`${BASE}/api/v1/moments/${c.moment_id}/analysis`, { cache: "no-store" });
    if (r.ok) return { data: fixImages((await r.json()) as Analysis), live: true };
  } catch {
    /* fall through to the fixture */
  }
  return { data: fixImages(adaptMock(c)), live: false };
}

/* ------------------------------------------------------------------ TikTok drafts + admin mode */
export type TiktokQueue = { queued?: number; paused?: number; uploading?: number; done?: number; failed?: number };
export type TiktokStatus = {
  configured: boolean;
  connected: boolean;
  auto_draft?: boolean;
  paused?: boolean;
  queue?: TiktokQueue;
  // admin only (X-Admin-Token): account is an object
  account?: { display_name?: string; [k: string]: unknown } | string | null;
  last_uploads?: Array<Record<string, unknown>>;
  pause_reason?: string | null;
  backoff_until?: string | null;
};

export function tiktokAccountName(a: TiktokStatus["account"]): string {
  if (!a) return "";
  return typeof a === "string" ? a : String(a.display_name ?? a.username ?? "");
}

const TOKEN_KEY = "fd_admin_token";
export const getAdminToken = (): string => (typeof window === "undefined" ? "" : sessionStorage.getItem(TOKEN_KEY) || "");
export const setAdminToken = (t: string) => (t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY));

/** null = endpoint not shipped (404) or unreachable: the UI hides the chip instead of erroring. */
export async function fetchTiktokStatus(): Promise<TiktokStatus | null> {
  try {
    const tok = getAdminToken();
    const r = await fetch(`${BASE}/api/v1/tiktok/status`, { cache: "no-store", headers: tok ? { "x-admin-token": tok } : undefined });
    if (!r.ok) return null;
    return (await r.json()) as TiktokStatus;
  } catch {
    return null;
  }
}

export async function sendTiktokDraft(id: string): Promise<{ ok: boolean; message: string }> {
  try {
    const r = await fetch(`${BASE}/api/v1/clips/${id}/tiktok-draft`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-admin-token": getAdminToken() },
      body: "{}",
    });
    if (r.status === 503) return { ok: false, message: "TikTok is not configured yet (credentials missing on the server)." };
    if (r.status === 404 || r.status === 501) return { ok: false, message: "TikTok drafts are not enabled on this server yet." };
    if (r.status === 401 || r.status === 403) return { ok: false, message: "Admin token rejected." };
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, message: d?.error?.message || `TikTok draft failed (${r.status})` };
    return { ok: true, message: d?.status ? `Draft ${d.status}` : "Sent to TikTok drafts" };
  } catch {
    return { ok: false, message: "API unreachable" };
  }
}

export const tiktokAuthUrl = () => `${BASE}/api/v1/tiktok/auth?token=${encodeURIComponent(getAdminToken())}`;

/** Offline fixture clips (normalised); also the first paint for the hero before the API answers. */
export function fixtureClips(): Clip[] {
  return realOnly((fixture as unknown as ClipsResponse).items).map(normalize);
}

/* ------------------------------------------------------------------ link submissions + admin ingestion */
/** Accepts youtube.com (www, m, music) watch/live/shorts/embed URLs and youtu.be short links. Returns the video id or null. */
export function parseYoutube(raw: string): { id: string; url: string } | null {
  let u: URL;
  try {
    u = new URL(raw.trim().match(/^https?:\/\//i) ? raw.trim() : `https://${raw.trim()}`);
  } catch {
    return null;
  }
  const host = u.hostname.replace(/^(www|m|music)\./, "");
  let id = "";
  if (host === "youtu.be") id = u.pathname.slice(1).split("/")[0];
  else if (host === "youtube.com") {
    if (u.pathname === "/watch") id = u.searchParams.get("v") || "";
    else {
      const m = u.pathname.match(/^\/(live|shorts|embed)\/([A-Za-z0-9_-]{11})/);
      if (m) id = m[2];
    }
  }
  return /^[A-Za-z0-9_-]{11}$/.test(id) ? { id, url: u.toString() } : null;
}

export type Stage = { name: string; status: string };
export type JobState = { id: string; status: string; message?: string; source_id?: string; stages?: Stage[] };
export type CallResult = { ok: boolean; unavailable?: boolean; job?: JobState; message: string };

const jobFrom = (d: Record<string, unknown>): JobState => ({
  id: String(d.id ?? d.source_id ?? d.submission_id ?? ""),
  status: String(d.status ?? "queued"),
  message: typeof d.message === "string" ? d.message : typeof d.error === "string" ? d.error : undefined,
  source_id: typeof d.source_id === "string" ? d.source_id : undefined,
  stages: Array.isArray(d.stages) ? (d.stages as Stage[]) : undefined,
});

async function call(path: string, init: RequestInit): Promise<CallResult> {
  try {
    const r = await fetch(`${BASE}${path}`, init);
    if (r.status === 404 || r.status === 501) return { ok: false, unavailable: true, message: "This service is not live on the server yet. Try again soon." };
    if (r.status === 401 || r.status === 403) return { ok: false, message: "Admin token rejected." };
    if (r.status === 429) {
      const s = Number(r.headers.get("retry-after"));
      return { ok: false, message: s > 0 ? `Too many requests. Try again in ${s < 90 ? `${Math.ceil(s)} s` : `${Math.ceil(s / 60)} min`}.` : "Too many requests. Wait a minute and retry." };
    }
    if (r.status === 422) {
      const d = await r.json().catch(() => ({}));
      return { ok: false, message: d?.error?.code === "invalid_url" ? "That link was rejected: only YouTube video or livestream URLs are accepted." : d?.error?.message || "Invalid request." };
    }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, message: d?.error?.message || `Request failed (${r.status})` };
    return { ok: true, job: jobFrom(d), message: "ok" };
  } catch {
    return { ok: false, unavailable: true, message: "API unreachable" };
  }
}

export const submitLink = (url: string) =>
  call("/api/v1/submissions", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ url }) });
export const getSubmission = (id: string) => call(`/api/v1/submissions/${encodeURIComponent(id)}`, { cache: "no-store" });
export const processNow = (url: string) =>
  call("/api/v1/sources", { method: "POST", headers: { "content-type": "application/json", "x-admin-token": getAdminToken() }, body: JSON.stringify({ url }) });
export const getSource = (id: string) => call(`/api/v1/sources/${encodeURIComponent(id)}`, { cache: "no-store", headers: { "x-admin-token": getAdminToken() } });

/** Multipart upload with progress (XHR, because fetch has no upload progress). */
export function uploadFile(file: File, onProgress: (p: number) => void): Promise<CallResult> {
  return new Promise((resolve) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    fd.append("title", file.name.replace(/\.[^.]+$/, ""));
    const x = new XMLHttpRequest();
    x.open("POST", `${BASE}/api/v1/sources/upload`);
    x.setRequestHeader("x-admin-token", getAdminToken());
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onerror = () => resolve({ ok: false, unavailable: true, message: "Upload failed: connection lost" });
    x.onload = () => {
      let d: Record<string, any> = {};
      try { d = JSON.parse(x.responseText); } catch { /* not json */ }
      if (x.status === 404 || x.status === 501) return resolve({ ok: false, unavailable: true, message: "File upload is not live on the server yet." });
      if (x.status === 401 || x.status === 403) return resolve({ ok: false, message: "Admin token rejected." });
      if (x.status === 413) return resolve({ ok: false, message: "File too large (limit 4 GB)." });
      if (x.status >= 400) return resolve({ ok: false, message: d?.error?.message || `Upload failed (${x.status})` });
      resolve({ ok: true, job: jobFrom(d), message: "ok" });
    };
    x.send(fd);
  });
}

export type SubmissionRow = { id: string; url?: string; note?: string; status: string; created_at?: string; source_id?: string };
export async function listSubmissions(status = "pending_review"): Promise<{ rows: SubmissionRow[]; unavailable?: boolean; message?: string }> {
  try {
    const r = await fetch(`${BASE}/api/v1/submissions?status=${encodeURIComponent(status)}`, { cache: "no-store", headers: { "x-admin-token": getAdminToken() } });
    if (r.status === 404 || r.status === 501) return { rows: [], unavailable: true, message: "Review queue is not live yet." };
    if (r.status === 401 || r.status === 403) return { rows: [], message: "Admin token rejected." };
    const d = await r.json().catch(() => ({}));
    const rows = (Array.isArray(d) ? d : d.items || d.submissions || []) as SubmissionRow[];
    return { rows };
  } catch {
    return { rows: [], unavailable: true, message: "API unreachable" };
  }
}
export const decideSubmission = (id: string, verdict: "approve" | "reject") =>
  call(`/api/v1/submissions/${encodeURIComponent(id)}/${verdict}`, { method: "POST", headers: { "content-type": "application/json", "x-admin-token": getAdminToken() }, body: "{}" });
