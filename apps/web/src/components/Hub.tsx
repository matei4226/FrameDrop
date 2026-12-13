"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import ClipCard from "./ClipCard";
import Analysis from "./Analysis";
import SignalRiver from "./SignalRiver";
import {
  Clip,
  FEATURED,
  OptimizerResult,
  TiktokStatus,
  tiktokAccountName,
  SortKey,
  SortKeys,
  downloadUrl,
  fetchClips,
  fetchTiktokStatus,
  fmtTime,
  getAdminToken,
  patchTags,
  playUrl,
  postMetrics,
  runOptimizer,
  sendTiktokDraft,
  setAdminToken,
  signalFor,
} from "@/lib/api";
import { useScrollLock } from "@/lib/scrollLock";

type Moment = { id: string; variants: Clip[] };

const SORT_LABEL: Record<SortKey, string> = { rank_score: "Rank", hype_score: "Hype", downloads: "Downloads", created_at: "Newest" };

function Pill({ on, onClick, children, testid, group }: { on: boolean; onClick: () => void; children: React.ReactNode; testid?: string; group: string }) {
  return (
    <button
      type="button"
      data-testid={testid}
      aria-pressed={on}
      onClick={onClick}
      className={`t-data relative min-h-[36px] rounded-full px-3.5 text-[11px] font-semibold uppercase tracking-wider transition-colors ${on ? "text-black" : "text-mute hover:text-text"}`}
    >
      {on && <motion.span layoutId={`pill-${group}`} className="absolute inset-0 rounded-full bg-signal" transition={{ type: "spring", stiffness: 400, damping: 34 }} />}
      <span className="relative">{children}</span>
    </button>
  );
}

export default function Hub({ onLoaded }: { onLoaded?: (c: Clip[]) => void }) {
  const [clips, setClips] = useState<Clip[]>([]);
  const [offline, setOffline] = useState(false);
  const [loading, setLoading] = useState(true);
  const [sort, setSort] = useState<SortKey>("rank_score");
  const [source, setSource] = useState("all");
  const [category, setCategory] = useState("all");
  const [emotion, setEmotion] = useState("all");
  const [status, setStatus] = useState("all");
  const [variant, setVariant] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<Clip | null>(null);
  const [why, setWhy] = useState<Clip | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [admin, setAdmin] = useState(false);
  const [askToken, setAskToken] = useState(false);
  const [tt, setTt] = useState<TiktokStatus | null>(null);
  const first = useRef(true);

  const load = useCallback(
    async (s: SortKey) => {
      const r = await fetchClips(s);
      setClips(r.items);
      setOffline(r.offline);
      setLoading(false);
      if (first.current) { first.current = false; onLoaded?.(r.items); }
      return r.items;
    },
    [onLoaded],
  );
  useEffect(() => { load(sort); }, [sort, load]);

  // admin mode: ?admin=1 opens the token prompt; the token lives in sessionStorage only.
  useEffect(() => {
    setAdmin(!!getAdminToken());
    if (new URLSearchParams(location.search).get("admin") === "1" && !getAdminToken()) setAskToken(true);
    const k = (e: KeyboardEvent) => {
      if (e.altKey && e.shiftKey && e.key.toLowerCase() === "t") setAskToken(true);
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  useEffect(() => { fetchTiktokStatus().then(setTt); }, []);

  const categories = useMemo(() => [...new Set(clips.map((c) => c.tags[0]).filter(Boolean))], [clips]);
  const emotions = useMemo(() => [...new Set(clips.map((c) => c.tags[1]).filter(Boolean))], [clips]);
  const statuses = useMemo(() => [...new Set(clips.map((c) => c.status))], [clips]);

  const moments: Moment[] = useMemo(() => {
    const map = new Map<string, Clip[]>();
    for (const c of clips) {
      if (source !== "all" && c.source.id !== source) continue;
      if (category !== "all" && c.tags[0] !== category) continue;
      if (emotion !== "all" && c.tags[1] !== emotion) continue;
      if (status !== "all" && c.status !== status) continue;
      map.set(c.moment_id, [...(map.get(c.moment_id) ?? []), c]);
    }
    return [...map.entries()].map(([id, v]) => ({ id, variants: v.sort((a, b) => a.variant_code.localeCompare(b.variant_code)) }));
  }, [clips, source, category, emotion, status]);

  const updateClip = (c: Clip) => {
    setClips((xs) => xs.map((x) => (x.id === c.id ? { ...x, ...c } : x)));
    setOpen((o) => (o && o.id === c.id ? { ...o, ...c } : o));
  };

  const sel = "t-data min-h-[36px] rounded-full border border-line bg-black/60 px-3 text-[11px] uppercase tracking-wider text-text";

  return (
    <section id="hub" data-testid="hub" className="relative z-20 mx-auto -mt-[100svh] max-w-[88rem] px-4 pb-32 pt-[20svh] md:px-10 motion-reduce:mt-0 motion-reduce:pt-24" style={{ background: "linear-gradient(180deg, transparent 0, #000 22svh)" }}>
      <SignalRiver className="pointer-events-none absolute inset-x-0 top-0 h-72 w-full opacity-70 [mask-image:linear-gradient(180deg,#000,transparent)]" />
      <header className="relative mb-10 flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="t-label mb-3 !text-signal">06 / Hub</p>
          <h2 className="t-h1 text-text">Ranked<br />moments</h2>
          <p className="mt-4 max-w-xl text-sm leading-6 text-mute">
            <span className="t-data text-text">{moments.length}</span> moments, <span className="t-data text-text">{clips.length}</span> clips from {Object.values(FEATURED).map((f) => f.label).join(" and ")}.
            Each moment is cut twice: <b className="text-text">A</b> opens on the hook (18 s), <b className="text-text">B</b> keeps the story (30 s). Hit <b className="text-text">Why</b> on any clip to see the signals behind it.
            {offline && <span className="ml-1 text-infra">Offline fixture: API unreachable.</span>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <TiktokChip s={tt} admin={admin} onAdmin={() => (admin ? (setAdminToken(""), setAdmin(false), window.dispatchEvent(new Event("fd-admin"))) : setAskToken(true))} />
          <button type="button" data-testid="open-optimizer" data-magnetic onClick={() => setDrawer(true)} className="btn btn-signal">
            Optimizer
          </button>
        </div>
      </header>

      <div className="lg lg-refract rim-spin lg-caustic z-30 md:sticky md:top-3 mb-8 flex flex-col gap-3 rounded-2xl p-2.5 md:flex-row md:flex-wrap md:items-center">
        <LayoutGroup id="src">
          <div className="flex flex-wrap gap-0.5" data-testid="source-filter">
            <Pill group="src" testid="src-all" on={source === "all"} onClick={() => setSource("all")}>All</Pill>
            {Object.entries(FEATURED).map(([id, f]) => (
              <Pill group="src" key={id} testid={`src-${id}`} on={source === id} onClick={() => setSource(id)}>{f.label}</Pill>
            ))}
          </div>
        </LayoutGroup>
        <LayoutGroup id="sort">
          <div className="flex flex-wrap gap-0.5 md:ml-auto" data-testid="sort">
            {SortKeys.map((k) => (
              <Pill group="sort" key={k} testid={`sort-${k}`} on={sort === k} onClick={() => setSort(k)}>{SORT_LABEL[k]}</Pill>
            ))}
          </div>
        </LayoutGroup>
        <div className="flex flex-wrap gap-2">
          {([["category", category, setCategory, categories], ["emotion", emotion, setEmotion, emotions], ["status", status, setStatus, statuses]] as const).map(([name, val, set, opts]) => (
            <select key={name} aria-label={name} data-testid={`filter-${name}`} value={val} onChange={(e) => set(e.target.value)} className={sel}>
              <option value="all">all {name}</option>
              {opts.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 md:gap-5 lg:grid-cols-4">
          {Array.from({ length: 8 }, (_, i) => <div key={i} className="lg lg-flat aspect-[9/16] animate-pulse rounded-[20px]" />)}
        </div>
      ) : (
        <motion.div layout data-testid="grid" className="grid grid-cols-2 gap-3 md:grid-cols-3 md:gap-5 lg:grid-cols-4">
          <AnimatePresence initial={false}>
            {moments.map((m, i) => {
              const code = variant[m.id] ?? m.variants[0].variant_code;
              const active = m.variants.find((v) => v.variant_code === code) ?? m.variants[0];
              return (
                <ClipCard key={m.id} rank={i + 1} variants={m.variants} active={active} onVariant={(c) => setVariant((s) => ({ ...s, [m.id]: c }))} onOpen={setOpen} onWhy={setWhy} onDownloaded={() => load(sort)} />
              );
            })}
          </AnimatePresence>
        </motion.div>
      )}

      <AnimatePresence>
        {open && <ClipModal clip={open} admin={admin} suspended={!!why} onWhy={() => setWhy(open)} onClose={() => setOpen(null)} onUpdate={updateClip} />}
      </AnimatePresence>
      <AnimatePresence>
        {why && <Analysis clip={why} siblings={clips.filter((c) => c.moment_id === why.moment_id)} onClose={() => setWhy(null)} />}
      </AnimatePresence>
      <AnimatePresence>{drawer && <OptimizerDrawer clips={clips} onClose={() => setDrawer(false)} reload={() => load(sort)} />}</AnimatePresence>
      <AnimatePresence>
        {askToken && <TokenPrompt onClose={() => setAskToken(false)} onSave={(t) => { setAdminToken(t); setAdmin(!!t); window.dispatchEvent(new Event("fd-admin")); setAskToken(false); fetchTiktokStatus().then(setTt); }} />}
      </AnimatePresence>
    </section>
  );
}

function TiktokChip({ s, admin, onAdmin }: { s: TiktokStatus | null; admin: boolean; onAdmin: () => void }) {
  if (!s && !admin) return null;
  const name = tiktokAccountName(s?.account);
  const state = !s ? "n/a" : !s.configured ? "not configured" : s.paused ? "paused" : s.connected ? "connected" : "configured";
  // public: only the connection state and the auto-draft switch. Admin: account, queue counts and the pause reason in the tooltip.
  const label = `TikTok: ${state}${admin && name ? ` @${name.replace(/^@/, "")}` : ""}${s?.connected && s.auto_draft ? " \u00b7 auto-draft on" : ""}`;
  const q = s?.queue;
  const tip = admin && s
    ? [
        q ? `queue: ${q.queued ?? 0} queued, ${q.uploading ?? 0} uploading, ${q.paused ?? 0} paused, ${q.done ?? 0} done, ${q.failed ?? 0} failed` : "",
        s.paused || s.pause_reason ? `paused: ${s.pause_reason ?? "no reason given"}` : "",
        s.backoff_until ? `retry after ${s.backoff_until}` : "",
      ].filter(Boolean).join("\n")
    : undefined;
  const ok = !!s?.connected && !s?.paused;
  return (
    <div className="flex items-center gap-2" data-testid="tiktok-chip">
      <span title={tip} data-tip={tip} className={`t-data inline-flex min-h-[32px] items-center gap-2 rounded-full border px-3 text-[11px] uppercase tracking-wider ${ok ? "border-signal/60 text-signal" : s?.paused ? "border-infra/70 text-infra" : "border-line text-mute"}`}>
        <i className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-signal shadow-[0_0_8px_#c8ff2e]" : s?.paused ? "bg-infra" : "bg-mute"}`} />
        {label}
        {admin && q && (q.queued || q.uploading || q.failed) ? <span className="text-ice" data-testid="tiktok-queue">/ q{q.queued ?? 0} u{q.uploading ?? 0} f{q.failed ?? 0}</span> : null}
      </span>
      {admin && (
        <button type="button" onClick={onAdmin} className="t-label underline decoration-dotted underline-offset-4 hover:text-text">
          admin: exit
        </button>
      )}
    </div>
  );
}

function TokenPrompt({ onClose, onSave }: { onClose: () => void; onSave: (t: string) => void }) {
  const [v, setV] = useState("");
  useScrollLock();
  return (
    <motion.div data-lenis-prevent className="fixed inset-0 z-[70] flex items-center justify-center overflow-y-auto overscroll-contain bg-black/80 p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
      <motion.form
        role="dialog"
        aria-modal="true"
        aria-label="Admin token"
        className="lg lg-caustic w-full max-w-sm rounded-2xl p-5"
        initial={{ y: 20, scale: 0.97 }}
        animate={{ y: 0, scale: 1 }}
        exit={{ y: 20, opacity: 0 }}
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => { e.preventDefault(); onSave(v.trim()); }}
      >
        <p className="t-label mb-3 !text-signal">Admin mode</p>
        <label htmlFor="admin-token" className="mb-2 block text-sm text-mute">Token (kept in this tab only)</label>
        <input id="admin-token" data-testid="admin-token" autoFocus type="password" value={v} onChange={(e) => setV(e.target.value)} className="t-data mb-4 w-full rounded-xl border border-line bg-black/70 px-3 py-2.5 text-sm" />
        <div className="flex gap-2">
          <button type="submit" className="btn btn-signal">Unlock</button>
          <button type="button" onClick={onClose} className="btn btn-ghost">Cancel</button>
        </div>
      </motion.form>
    </motion.div>
  );
}

function Bar({ label, value, testid, tone = "signal" }: { label: string; value: number; testid?: string; tone?: "signal" | "ice" | "infra" }) {
  const col = tone === "ice" ? "bg-ice" : tone === "infra" ? "bg-infra" : "bg-signal";
  return (
    <div data-testid={testid}>
      <div className="mb-1.5 flex justify-between text-xs">
        <span className="text-mute">{label}</span>
        <span className="t-data text-text">{value.toFixed(2)}</span>
      </div>
      <div className="h-[3px] overflow-hidden rounded-full bg-white/10">
        <motion.div className={`h-full rounded-full ${col}`} initial={{ width: 0 }} animate={{ width: `${Math.min(100, value * 100)}%` }} transition={{ type: "spring", stiffness: 120, damping: 20 }} />
      </div>
    </div>
  );
}

function ClipModal({ clip, admin, suspended, onWhy, onClose, onUpdate }: { clip: Clip; admin: boolean; suspended: boolean; onWhy: () => void; onClose: () => void; onUpdate: (c: Clip) => void }) {
  const sig = signalFor(clip);
  const [tagText, setTagText] = useState(clip.tags.join(", "));
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  useScrollLock();

  useEffect(() => {
    if (suspended) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose, suspended]);

  const saveTags = async () => {
    try {
      onUpdate(await patchTags(clip.id, tagText.split(",").map((t) => t.trim()).filter(Boolean)));
      setMsg("Tags saved");
    } catch (e) {
      setMsg(`Save failed: ${(e as Error).message}`);
    }
  };
  const copy = async (t: string) => {
    try { await navigator.clipboard.writeText(t); setMsg("Copied"); } catch { setMsg("Clipboard unavailable"); }
  };
  const draft = async () => {
    setBusy(true);
    const r = await sendTiktokDraft(clip.id);
    setMsg(r.message);
    setBusy(false);
  };

  return (
    <motion.div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-3 backdrop-blur-sm md:p-6" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} data-testid="modal" data-lenis-prevent>
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-label={clip.hook_text}
        className="lg lg-caustic rim-spin grid max-h-[94vh] w-full max-w-4xl grid-cols-1 gap-6 overflow-y-auto overscroll-contain rounded-[24px] p-4 md:grid-cols-[minmax(0,320px)_1fr] md:p-5"
        initial={{ y: 40, scale: 0.96 }}
        animate={{ y: 0, scale: 1 }}
        exit={{ y: 40, scale: 0.96 }}
        onClick={(e) => e.stopPropagation()}
      >
        <video src={playUrl(clip)} poster={clip.thumb_url} controls autoPlay muted playsInline data-testid="modal-video" className="mx-auto aspect-[9/16] max-h-[70vh] w-full rounded-2xl bg-black object-cover md:max-h-none" />
        <div className="flex flex-col gap-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="t-label !text-signal">{FEATURED[clip.source.id]?.label ?? clip.source.title} / {clip.variant_code} / {clip.id}</p>
              <h3 className="t-h2 mt-2 text-text">{clip.hook_text}</h3>
            </div>
            <button type="button" onClick={onClose} className="t-data -mr-1 -mt-1 grid h-10 w-10 shrink-0 place-items-center rounded-full border border-line text-lg text-mute hover:text-text" aria-label="Close">×</button>
          </div>
          <p className="text-sm leading-6 text-mute">{clip.context_summary}</p>
          <div className="grid grid-cols-3 gap-2">
            {[["rank", clip.rank_score.toFixed(3)], ["hype", clip.hype_score.toFixed(2)], ["peak", fmtTime(clip.peak_sec)]].map(([k, v]) => (
              <div key={k} className="rounded-xl border border-line bg-black/50 p-3">
                <p className="t-label !text-[9px]">{k}</p>
                <p className="t-data mt-1 text-xl font-bold text-text">{v}</p>
              </div>
            ))}
          </div>
          <div className="flex flex-col gap-3" data-testid="signal-breakdown">
            <Bar label="Social: chat + comments" tone="infra" value={sig?.social ?? 0} />
            <Bar label="Audio / text: rms, bass, crowd, ASR" tone="ice" value={sig?.audio_text ?? 0} />
            <p className="t-data text-[11px] text-mute">
              window {fmtTime(clip.start_sec)}-{fmtTime(clip.end_sec)} / peak {fmtTime(clip.peak_sec)}
              {sig ? ` / ${sig.breakdown.comment_ts_refs ?? 0} comment ts refs` : ""}
            </p>
          </div>
          <div className="flex flex-col gap-2">
            <label className="t-label" htmlFor="tags">Tags (comma separated)</label>
            <div className="flex gap-2">
              <input id="tags" data-testid="tag-input" value={tagText} onChange={(e) => setTagText(e.target.value)} className="t-data min-h-[40px] flex-1 rounded-xl border border-line bg-black/70 px-3 text-sm" />
              <button type="button" data-testid="save-tags" onClick={saveTags} className="btn btn-ghost">Save</button>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a href={downloadUrl(clip.id)} download={`${clip.id}.mp4`} data-testid="modal-download" className="btn btn-signal">Download MP4</a>
            <button type="button" data-testid="modal-why" onClick={onWhy} className="btn btn-ghost">Why this clip</button>
            <button type="button" onClick={() => copy(clip.hook_text)} className="btn btn-ghost">Copy hook</button>
            <button type="button" onClick={() => copy(clip.caption_text)} className="btn btn-ghost">Copy caption</button>
            {clip.source.url && (
              <a href={`${clip.source.url}&t=${Math.floor(clip.peak_sec)}s`} target="_blank" rel="noreferrer" className="btn btn-ghost">Source @ {fmtTime(clip.peak_sec)}</a>
            )}
            {admin && (
              <button type="button" data-testid="tiktok-draft" disabled={busy} onClick={draft} className="btn border border-infra text-infra hover:bg-infra/10 disabled:opacity-50">
                {busy ? "Sending..." : "Send to TikTok drafts"}
              </button>
            )}
          </div>
          {msg && <p role="status" className="t-data text-xs text-signal">{msg}</p>}
        </div>
      </motion.div>
    </motion.div>
  );
}

function OptimizerDrawer({ clips, onClose, reload }: { clips: Clip[]; onClose: () => void; reload: () => Promise<Clip[]> }) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<OptimizerResult | null>(null);
  const [err, setErr] = useState("");
  useScrollLock();
  const realIds = useMemo(() => new Set(clips.map((c) => c.id)), [clips]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  const run = async () => {
    setBusy(true);
    setErr("");
    try {
      const pick = [...clips].sort(() => Math.random() - 0.5).slice(0, 2);
      await Promise.all(
        pick.map((c) =>
          postMetrics(c.id, {
            views: 500 + Math.floor(Math.random() * 5000),
            avg_watch_pct: +(0.4 + Math.random() * 0.5).toFixed(2),
            shares: Math.floor(Math.random() * 200),
            likes: Math.floor(Math.random() * 900),
            comments: Math.floor(Math.random() * 120),
          }).catch(() => {}),
        ),
      );
      setRes(await runOptimizer());
      await reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const changes = (res?.rank_changes ?? []).filter((r) => realIds.has(r.clip_id)).slice(0, 8);
  const wmax = res ? Math.max(...Object.values(res.weights)) : 1;

  return (
    <motion.aside
      role="dialog"
      aria-label="Feedback optimizer"
      data-testid="optimizer"
      data-lenis-prevent
      className="lg lg-refract lg-caustic fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col gap-5 overflow-y-auto overscroll-contain rounded-l-[24px] p-6"
      initial={{ x: "100%" }}
      animate={{ x: 0 }}
      exit={{ x: "100%" }}
      transition={{ type: "spring", stiffness: 260, damping: 32 }}
    >
      <div className="flex items-center justify-between">
        <h3 className="t-h2 text-text">Feedback optimizer</h3>
        <button type="button" onClick={onClose} className="grid h-10 w-10 place-items-center rounded-full border border-line text-lg text-mute hover:text-text" aria-label="Close optimizer">×</button>
      </div>
      <p className="text-sm leading-6 text-mute">Feeds simulated engagement to two clips, reweights the scorer and re-ranks the hub. Instant and deterministic, no model calls.</p>
      <button type="button" data-testid="run-optimizer" disabled={busy} onClick={run} className="btn btn-signal self-start disabled:opacity-50">
        {busy ? "Re-ranking..." : "Simulate metrics + re-rank"}
      </button>
      {err && <p className="text-sm text-infra">{err}</p>}
      {res && (
        <div className="flex flex-col gap-4" data-testid="optimizer-result">
          <p className="t-data text-xs text-signal">Weights v{res.previous_version ?? "?"} to v{res.version}</p>
          {Object.entries(res.weights).map(([k, v]) => <Bar key={k} label={k.replace(/_/g, " ")} value={v / wmax} tone="ice" />)}
          <h4 className="t-label mt-2">Rank changes (real clips)</h4>
          <ul className="flex flex-col gap-1.5 text-xs">
            {changes.length === 0 && <li className="text-mute">No rank changes among real clips.</li>}
            {changes.map((r) => (
              <li key={r.clip_id} className="t-data flex justify-between rounded-lg border border-line bg-black/50 px-3 py-2">
                <span>{r.clip_id}</span>
                <span className={r.new_rank < r.old_rank ? "text-signal" : "text-infra"}>{r.old_score.toFixed(3)} to {r.new_score.toFixed(3)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </motion.aside>
  );
}
