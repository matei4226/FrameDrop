"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "motion/react";
import { Analysis as AnalysisT, Clip, CrowdFrame, fetchAnalysis, fmtTime, playUrl } from "@/lib/api";
import { useScrollLock } from "@/lib/scrollLock";

/* ------------------------------------------------------------------ helpers */
const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const mmss = (s: number) => {
  const v = Math.max(0, s);
  return `${String(Math.floor(v / 60)).padStart(2, "0")}:${(v % 60).toFixed(1).padStart(4, "0")}`;
};
const ramp = (v: number): [number, number, number] => {
  // black -> deep blue -> ice -> chartreuse (heat lanes)
  v = clamp(v);
  const s: Array<[number, [number, number, number]]> = [[0, [2, 4, 8]], [0.35, [8, 36, 66]], [0.7, [143, 211, 255]], [1, [200, 255, 46]]];
  for (let i = 1; i < s.length; i++)
    if (v <= s[i][0]) {
      const [a, ca] = s[i - 1], [b, cb] = s[i], f = (v - a) / (b - a);
      return [0, 1, 2].map((k) => Math.round(ca[k] + (cb[k] - ca[k]) * f)) as [number, number, number];
    }
  return s[3][1];
};

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current!;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(el);
    setW(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

type XFn = (s: number) => number;
type Win = [number, number];

/** A time-aligned row: label gutter + plot area sharing one x scale and one cursor line across the whole dashboard. */
function Row({ label, sub, gutter, h, win, t, children, testid }: { label: string; sub?: string; gutter?: React.ReactNode; h: number; win: Win; t: number; children: (W: number, x: XFn) => React.ReactNode; testid?: string }) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const x: XFn = (s) => ((s - win[0]) / (win[1] - win[0])) * W;
  const cx = clamp(x(t), 0, W);
  return (
    <div className="flex" data-testid={testid}>
      <div className="w-14 shrink-0 pr-2 pt-0.5 text-right sm:w-[4.5rem]">
        {gutter ?? (
          <>
            <p className="t-label !text-[9px] !text-text/80">{label}</p>
            {sub && <p className="t-label !text-[8px] !tracking-wider">{sub}</p>}
          </>
        )}
      </div>
      <div ref={ref} className="relative flex-1 overflow-hidden border-l border-line" style={{ height: h }}>
        {W > 0 && children(W, x)}
        <div className="pointer-events-none absolute inset-y-0 left-0 w-px bg-signal shadow-[0_0_8px_#c8ff2e]" style={{ transform: `translateX(${cx}px)` }} />
      </div>
    </div>
  );
}

function Grid({ W, h, win, x, labels = false }: { W: number; h: number; win: Win; x: XFn; labels?: boolean }) {
  const span = win[1] - win[0];
  const step = span > 150 ? 30 : span > 70 ? 10 : 5;
  const ticks: number[] = [];
  for (let s = Math.ceil(win[0] / step) * step; s < win[1]; s += step) ticks.push(s);
  return (
    <svg width={W} height={h} className="pointer-events-none absolute inset-0" aria-hidden="true">
      {ticks.map((s) => (
        <g key={s}>
          <line x1={x(s)} x2={x(s)} y1={0} y2={h} stroke="rgba(236,238,230,0.07)" />
          {labels && <text x={x(s) + 3} y={h - 4} fill="rgba(236,238,230,0.45)" fontSize="9" fontFamily="var(--f-mono)">{fmtTime(s)}</text>}
        </g>
      ))}
    </svg>
  );
}

function Panel({ title, tag, tagMuted = false, children, className = "", testid }: { title: string; tag?: string; tagMuted?: boolean; children: React.ReactNode; className?: string; testid?: string }) {
  return (
    <section className={`ops p-3 md:p-4 ${className}`} data-testid={testid}>
      <header className="mb-3 flex items-baseline justify-between gap-3">
        <h3 className="t-label !text-text">{title}</h3>
        {tag && <span className={`t-label !text-[9px] ${tagMuted ? "" : "!text-signal"}`}>{tag}</span>}
      </header>
      {children}
    </section>
  );
}

function Stat({ k, v, tone = "text" }: { k: string; v: string; tone?: "text" | "signal" | "infra" | "ice" | "mute" }) {
  const c = { text: "text-text", signal: "text-signal", infra: "text-infra", ice: "text-ice", mute: "text-mute !text-sm !font-medium" }[tone];
  return (
    <div className="min-w-[76px] border-l border-line pl-3">
      <p className="t-label !text-[9px]">{k}</p>
      <p className={`t-data mt-0.5 text-lg font-bold ${c}`}>{v}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ timeline header */
function Timeline({ a, win, t, onScrub, ranges, playing }: { a: AnalysisT; win: Win; t: number; onScrub: (s: number) => void; ranges: Array<{ code: string; r: Win }>; playing: boolean }) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const H = 134;
  const x: XFn = (s) => ((s - win[0]) / (win[1] - win[0])) * W;
  const peak = a.window.peak_sec;
  const drag = useRef(false);
  const at = (e: React.PointerEvent) => {
    const r = ref.current!.getBoundingClientRect();
    return win[0] + clamp((e.clientX - r.left) / r.width) * (win[1] - win[0]);
  };
  const rate = a.chat?.rate ?? [], ct = a.chat?.t ?? [];
  const rmax = Math.max(1, ...rate);
  const rms = a.audio?.rms_db ?? [], at_ = a.audio?.t ?? [];
  const rmin = Math.min(...rms, -60), rmx = Math.max(...rms, -5);
  const chatPath = ct.length ? `M${x(ct[0])},64 ` + ct.map((s, i) => `L${x(s)},${64 - (rate[i] / rmax) * 56}`).join(" ") + ` L${x(ct[ct.length - 1])},64 Z` : "";
  const rmsPath = at_.length ? at_.map((s, i) => `${i ? "L" : "M"}${x(s)},${64 - ((rms[i] - rmin) / (rmx - rmin || 1)) * 50}`).join(" ") : "";
  return (
    <div className="flex" data-testid="an-timeline">
      <div className="w-14 shrink-0 pr-2 pt-0.5 text-right sm:w-[4.5rem]">
        <p className="t-label !text-[9px] !text-text/80">Window</p>
        <p className="t-label !text-[8px]">{Math.round(win[1] - win[0])}s</p>
      </div>
      <div
        ref={ref}
        role="slider"
        tabIndex={0}
        aria-label="Timeline scrubber"
        aria-valuemin={Math.round(win[0])}
        aria-valuemax={Math.round(win[1])}
        aria-valuenow={Math.round(t)}
        aria-valuetext={fmtTime(t)}
        className="relative flex-1 cursor-ew-resize touch-none select-none overflow-hidden border-l border-line"
        style={{ height: H }}
        onPointerDown={(e) => { drag.current = true; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); onScrub(at(e)); }}
        onPointerMove={(e) => drag.current && onScrub(at(e))}
        onPointerUp={() => (drag.current = false)}
        onKeyDown={(e) => {
          if (e.key === "ArrowRight") onScrub(Math.min(win[1], t + (e.shiftKey ? 5 : 1)));
          if (e.key === "ArrowLeft") onScrub(Math.max(win[0], t - (e.shiftKey ? 5 : 1)));
        }}
      >
        {W > 0 && (
          <>
            <Grid W={W} h={H} win={win} x={x} labels />
            <svg width={W} height={H} className="absolute inset-0" aria-hidden="true">
              <defs>
                <linearGradient id="an-chat" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ff5b2e" stopOpacity="0.55" /><stop offset="1" stopColor="#ff5b2e" stopOpacity="0.02" /></linearGradient>
              </defs>
              {chatPath && <path d={chatPath} fill="url(#an-chat)" stroke="#ff5b2e" strokeWidth="1" />}
              {rmsPath && <path d={rmsPath} fill="none" stroke="#8fd3ff" strokeWidth="1.2" opacity="0.9" />}
              {/* peak marker */}
              <line x1={x(peak)} x2={x(peak)} y1={0} y2={72} stroke="#c8ff2e" strokeDasharray="3 3" />
              <path d={`M${x(peak)},4 l5,6 l-5,6 l-5,-6z`} fill="#c8ff2e" />
              <text x={x(peak) + 9} y={14} fill="#c8ff2e" fontSize="10" fontFamily="var(--f-mono)">PEAK</text>
              {/* clip trims */}
              {ranges.map((rg, i) => (
                <g key={rg.code} data-testid={`trim-${rg.code}`}>
                  <rect x={x(rg.r[0])} y={H - 46 + i * 14} width={Math.max(2, x(rg.r[1]) - x(rg.r[0]))} height={10} fill={rg.code === "A" ? "rgba(200,255,46,0.22)" : "rgba(143,211,255,0.16)"} stroke={rg.code === "A" ? "#c8ff2e" : "#8fd3ff"} strokeWidth="1" />
                  <text x={x(rg.r[0]) + 4} y={H - 38 + i * 14} fill={rg.code === "A" ? "#c8ff2e" : "#8fd3ff"} fontSize="8" fontFamily="var(--f-mono)">{rg.code} TRIM {Math.round(rg.r[1] - rg.r[0])}s</text>
                </g>
              ))}
            </svg>
          </>
        )}
        <div className="pointer-events-none absolute inset-y-0 left-0 w-px bg-signal shadow-[0_0_8px_#c8ff2e]" style={{ transform: `translateX(${clamp(x(t), 0, W)}px)` }}>
          <span className="t-data absolute -top-0 left-1 whitespace-nowrap bg-black/80 px-1 text-[9px] text-signal">{fmtTime(t)}{playing ? " >" : ""}</span>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ audio */
const BANDS = ["brilliance", "presence", "high_mid", "mid", "low_mid", "bass", "sub_bass"];
function BandLanes({ a, W, x, h }: { a: NonNullable<AnalysisT["audio"]>; W: number; x: XFn; h: number }) {
  const cv = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = cv.current!;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    c.width = W * dpr;
    c.height = h * dpr;
    const ctx = c.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, h);
    const lane = h / BANDS.length;
    const rng = (arr: number[]) => { let lo = 1, hi = 0; for (const v of arr) { if (v < lo) lo = v; if (v > hi) hi = v; } return [lo, Math.max(hi - lo, 0.05)]; };
    const cw = Math.max(1, (a.hop_sec / 1) * (x(1) - x(0))) + 0.6;
    BANDS.forEach((b, r) => {
      const arr = a.bands[b] || [];
      const [lo, sp] = rng(arr);
      arr.forEach((v, i) => {
        const [R, G, B] = ramp(((v - lo) / sp) ** 1.6);
        ctx.fillStyle = `rgb(${R},${G},${B})`;
        ctx.fillRect(x(a.t[i]), r * lane + 1, cw, lane - 2);
      });
    });
  }, [a, W, x, h]);
  return <canvas ref={cv} data-testid="band-lanes" style={{ width: W, height: h }} className="absolute inset-0" />;
}

function AudioPanel({ a, win, t }: { a: NonNullable<AnalysisT["audio"]>; win: Win; t: number }) {
  const sp = a.spectrogram;
  const rmin = Math.min(...a.rms_db), rmx = Math.max(...a.rms_db);
  const hz = (b: string) => a.band_edges_hz?.[b];
  return (
    <Panel title="Audio / spectrum" tag={`${a.bpm ? Math.round(a.bpm) : "--"} BPM`} testid="an-audio">
      <div className="mb-4 flex flex-wrap gap-x-5 gap-y-3">
        <Stat k="BPM" v={a.bpm ? a.bpm.toFixed(0) : "n/a"} tone="ice" />
        <Stat k="Loudness peak" v={`${a.loudness_peak_db.toFixed(1)} dB`} />
        <Stat k="Drop" v={a.drop_sec != null ? fmtTime(a.drop_sec) : "none"} tone="infra" />
        {a.bpm_confidence != null && <Stat k="BPM conf." v={a.bpm_confidence.toFixed(2)} />}
        {a.key && <Stat k="Key" v={a.key} />}
      </div>
      <div className="mb-2 flex gap-4 pl-14 sm:pl-[4.5rem]">
        {[["spectrogram", "bg-ice"], ["rms dB", "bg-text"], ["drop", "bg-infra"], ["beat grid", "bg-ice/50"]].map(([k, c]) => (
          <span key={k} className="t-label flex items-center gap-1.5 !text-[9px]"><i className={`h-1.5 w-3 ${c}`} />{k}</span>
        ))}
      </div>
      <div className="flex flex-col gap-1.5">
        <Row label="Spec" sub="mel 96 + rms" h={124} win={win} t={t}>
          {(W, x) => (
            <>
              <div className="absolute inset-0 bg-black" />
              {sp && (
                // eslint-disable-next-line @next/next/no-img-element
                <img data-testid="spectrogram" src={sp.png} alt="Mel spectrogram of the moment" className="absolute top-0 h-full max-w-none [filter:grayscale(1)_sepia(1)_hue-rotate(160deg)_saturate(2.4)_brightness(1.15)_contrast(1.1)]" style={{ left: x(sp.t0), width: x(sp.t1) - x(sp.t0) }} />
              )}
              <Grid W={W} h={124} win={win} x={x} />
              <svg width={W} height={124} className="absolute inset-0" aria-hidden="true">
                <path d={a.t.map((s, i) => `${i ? "L" : "M"}${x(s)},${112 - ((a.rms_db[i] - rmin) / (rmx - rmin || 1)) * 96}`).join(" ")} fill="none" stroke="#eceee6" strokeWidth="1.2" opacity="0.9" />
                {a.drop_sec != null && (
                  <g data-testid="drop-marker">
                    <line x1={x(a.drop_sec)} x2={x(a.drop_sec)} y1={0} y2={124} stroke="#ff5b2e" strokeWidth="1.5" strokeDasharray="4 3" />
                    <rect x={x(a.drop_sec) + 3} y={3} width={32} height={14} fill="rgba(0,0,0,0.8)" />
                    <text x={x(a.drop_sec) + 7} y={14} fill="#ff5b2e" fontSize="10" fontFamily="var(--f-mono)">DROP</text>
                  </g>
                )}
              </svg>
            </>
          )}
        </Row>
        <Row
          label="Bands"
          h={98}
          win={win}
          t={t}
          gutter={
            <div className="flex h-[98px] flex-col" aria-label="Frequency bands">
              {BANDS.map((b) => (
                <span key={b} title={hz(b) ? `${hz(b)![0]}-${hz(b)![1]} Hz` : b} className="t-data flex flex-1 items-center justify-end text-[8px] leading-none text-mute">{b.replace("_", " ")}</span>
              ))}
            </div>
          }
        >
          {(W, x) => (
            <>
              <BandLanes a={a} W={W} x={x} h={98} />

            </>
          )}
        </Row>
        <Row label="Beats" sub="onsets" h={34} win={win} t={t}>
          {(W, x) => (
            <svg width={W} height={34} className="absolute inset-0" aria-hidden="true">
              {a.beats.map((b, i) => (
                <line key={i} data-testid="beat" x1={x(b)} x2={x(b)} y1={0} y2={i % 4 === 0 ? 34 : 14} stroke="#8fd3ff" strokeOpacity={i % 4 === 0 ? 0.85 : 0.4} />
              ))}
              {a.t.map((s, i) => (a.onset[i] > 0.5 ? <rect key={i} x={x(s)} y={34 - a.onset[i] * 18} width={2} height={a.onset[i] * 18} fill="#ff5b2e" opacity="0.8" /> : null))}
            </svg>
          )}
        </Row>
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------------------ social */
function SocialPanel({ c, win, t, seek }: { c: NonNullable<AnalysisT["chat"]>; win: Win; t: number; seek: (s: number) => void }) {
  const rmax = Math.max(1, c.peak_rate, ...c.rate);
  const msgs = [...c.top_messages].sort((p, q) => p.t_sec - q.t_sec);
  const mult = c.baseline_rate ? c.peak_rate / c.baseline_rate : 0;
  const burst = mult >= 1.5;
  return (
    <Panel title="Social / chat" tag={!c.available ? "no chat" : burst ? `x${mult.toFixed(1)} vs baseline` : "no chat burst"} tagMuted={!burst} testid="an-social">
      {!c.available ? (
        <p className="t-data text-xs text-mute">No chat for this source (local file or no replay).</p>
      ) : (
        <>
          <div className="mb-3 flex flex-wrap gap-x-5 gap-y-3">
            <Stat k="Peak rate" v={`${c.peak_rate.toFixed(1)}/s`} tone={burst ? "infra" : "text"} />
            <Stat k="Baseline" v={`${c.baseline_rate.toFixed(1)}/s`} />
            <Stat k="Spike" v={burst ? `x${mult.toFixed(1)}` : "no burst"} tone={burst ? "signal" : "mute"} />
          </div>
          <Row label="Rate" sub="msg/s" h={110} win={win} t={t}>
            {(W, x) => (
              <>
                <Grid W={W} h={110} win={win} x={x} />
                <svg width={W} height={110} className="absolute inset-0" aria-hidden="true">
                  <defs><linearGradient id="an-rate" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ff5b2e" stopOpacity="0.5" /><stop offset="1" stopColor="#ff5b2e" stopOpacity="0" /></linearGradient></defs>
                  <path d={`M${x(c.t[0])},110 ` + c.t.map((s, i) => `L${x(s)},${106 - (c.rate[i] / rmax) * 96}`).join(" ") + ` L${x(c.t[c.t.length - 1])},110 Z`} fill="url(#an-rate)" stroke="#ff5b2e" strokeWidth="1.2" />
                  <line x1={0} x2={W} y1={106 - (c.baseline_rate / rmax) * 96} y2={106 - (c.baseline_rate / rmax) * 96} stroke="#eceee6" strokeOpacity="0.5" strokeDasharray="4 4" />
                  <text x={6} y={106 - (c.baseline_rate / rmax) * 96 - 4} fill="rgba(236,238,230,0.7)" fontSize="9" fontFamily="var(--f-mono)">baseline {c.baseline_rate.toFixed(1)}</text>
                  <path d={c.t.map((s, i) => `${i ? "L" : "M"}${x(s)},${106 - (c.hype[i] ?? 0) * 96}`).join(" ")} fill="none" stroke="#c8ff2e" strokeWidth="1.2" strokeDasharray="1 0" opacity="0.9" />
                  <text x={W - 44} y={12} fill="#c8ff2e" fontSize="9" fontFamily="var(--f-mono)">hype</text>
                  {msgs.map((m, i) => (
                    <g key={i}><line x1={x(m.t_sec)} x2={x(m.t_sec)} y1={96} y2={110} stroke="#eceee6" strokeOpacity="0.7" /><circle cx={x(m.t_sec)} cy={94} r={2.5} fill="#eceee6" /></g>
                  ))}
                </svg>
              </>
            )}
          </Row>
          <div className="mt-3 grid gap-4 md:grid-cols-2">
            <div>
              <p className="t-label mb-2 !text-[9px]">Top messages / by time</p>
              <ul data-lenis-prevent className="flex max-h-44 flex-col gap-1 overflow-y-auto overscroll-contain pr-1" data-testid="chat-ticker">
                {msgs.map((m, i) => {
                  const on = Math.abs(m.t_sec - t) < 2.5;
                  return (
                    <li key={i}>
                      <button type="button" onClick={() => seek(m.t_sec)} className={`t-data flex w-full items-baseline gap-2 rounded px-2 py-1 text-left text-[11px] ${on ? "bg-signal/15 text-signal" : "text-text hover:bg-white/5"}`}>
                        <span className="shrink-0 text-mute">{fmtTime(m.t_sec)}</span>
                        <span className="truncate">{m.text}</span>
                      </button>
                    </li>
                  );
                })}
                {msgs.length === 0 && <li className="t-data text-xs text-mute">none</li>}
              </ul>
            </div>
            <div>
              <p className="t-label mb-2 !text-[9px]">Timestamped comments</p>
              <ul data-lenis-prevent className="flex max-h-44 flex-col gap-1 overflow-y-auto overscroll-contain pr-1" data-testid="comments">
                {c.comments.map((m, i) => (
                  <li key={i}>
                    <button type="button" onClick={() => seek(m.ts_ref_sec)} className="t-data flex w-full items-baseline gap-2 rounded px-2 py-1 text-left text-[11px] text-text hover:bg-white/5">
                      <span className="shrink-0 text-ice">@{fmtTime(m.ts_ref_sec)}</span>
                      <span className="line-clamp-2">{m.text}</span>
                      <span className="ml-auto shrink-0 text-mute">{m.like_count}</span>
                    </button>
                  </li>
                ))}
                {c.comments.length === 0 && <li className="t-data text-xs text-mute">none</li>}
              </ul>
            </div>
          </div>
        </>
      )}
    </Panel>
  );
}

/* ------------------------------------------------------------------ crowd */
function Gauge({ label, value, color }: { label: string; value: number; color: string }) {
  const L = Math.PI * 34;
  return (
    <div className="text-center">
      <svg viewBox="0 0 80 50" className="mx-auto w-20" aria-hidden="true">
        <path d="M6 44 A34 34 0 0 1 74 44" fill="none" stroke="rgba(236,238,230,0.12)" strokeWidth="4" strokeLinecap="round" />
        <path d="M6 44 A34 34 0 0 1 74 44" fill="none" stroke={color} strokeWidth="4" strokeLinecap="round" strokeDasharray={L} strokeDashoffset={L * (1 - clamp(value))} style={{ filter: `drop-shadow(0 0 4px ${color})`, transition: "stroke-dashoffset .25s" }} />
        <text x="40" y="42" textAnchor="middle" fill="#eceee6" fontSize="14" fontWeight="700" fontFamily="var(--f-mono)">{value.toFixed(2)}</text>
      </svg>
      <p className="t-label !text-[9px]">{label}</p>
    </div>
  );
}

function Bracket({ b, fw, fh }: { b: CrowdFrame["boxes"][number]; fw: number; fh: number }) {
  const L = Math.min(b.w, b.h) * 0.24;
  const fs = fw / 56;
  const { x, y, w, h } = b;
  return (
    <g data-testid="crowd-box">
      <path d={`M${x},${y + L} V${y} H${x + L} M${x + w - L},${y} H${x + w} V${y + L} M${x + w},${y + h - L} V${y + h} H${x + w - L} M${x + L},${y + h} H${x} V${y + h - L}`} fill="none" stroke="#c8ff2e" strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
      <rect x={x} y={Math.max(0, y - fs * 1.5)} width={fs * 6.4} height={fs * 1.4} fill="rgba(0,0,0,0.75)" />
      <text x={x + fs * 0.3} y={Math.max(0, y - fs * 1.5) + fs * 1.05} fill="#c8ff2e" fontSize={fs} fontFamily="var(--f-mono)">{b.label} {b.conf.toFixed(2)}</text>
    </g>
  );
}

function CrowdPanel({ c, t, seek }: { c: NonNullable<AnalysisT["crowd"]>; t: number; seek: (s: number) => void }) {
  const frames = c.frames;
  const idx = useMemo(() => {
    let best = 0;
    frames.forEach((f, i) => { if (Math.abs(f.t_sec - t) < Math.abs(frames[best].t_sec - t)) best = i; });
    return best;
  }, [frames, t]);
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = strip.current?.children[idx] as HTMLElement | undefined;
    if (el && strip.current) strip.current.scrollTo({ left: el.offsetLeft - strip.current.clientWidth / 2 + el.clientWidth / 2, behavior: "smooth" });
  }, [idx]);
  if (!c.available || frames.length === 0)
    return (
      <Panel title="Crowd / vision" tag="unavailable" testid="an-crowd">
        <p className="t-data text-xs text-mute">No video frames for this source (audio only). Crowd detection is skipped.</p>
      </Panel>
    );
  const f = frames[idx];
  const hmax = Math.max(0.01, ...frames.map((x) => x.hype));
  return (
    <Panel title="Crowd / vision" tag={`${c.model} / ${c.sample_every_sec}s`} testid="an-crowd">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="relative overflow-hidden border border-line bg-black" style={{ aspectRatio: `${f.width} / ${f.height}` }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img data-testid="crowd-frame" src={f.image} alt={`Frame at ${fmtTime(f.t_sec)} with ${f.person_count} detected people`} className="absolute inset-0 h-full w-full object-cover" />
          <svg viewBox={`0 0 ${f.width} ${f.height}`} className="absolute inset-0 h-full w-full" aria-hidden="true">
            {f.boxes.map((b, i) => <Bracket key={`${idx}-${i}`} b={b} fw={f.width} fh={f.height} />)}
          </svg>
          <span className="t-data absolute bottom-2 left-2 bg-black/70 px-1.5 py-0.5 text-[10px] text-signal">{fmtTime(f.t_sec)} / frame {idx + 1}/{frames.length}</span>
          <span className="t-data absolute bottom-2 right-2 bg-black/70 px-1.5 py-0.5 text-[10px] text-text" data-testid="person-count">{f.person_count} people</span>
        </div>
        <div className="flex flex-col justify-between gap-4">
          <div className="flex items-end gap-4">
            <div>
              <p className="t-label !text-[9px]">People</p>
              <p className="t-data bloom text-5xl font-bold leading-none text-signal">{f.person_count}</p>
            </div>
            <div className="ml-auto grid grid-cols-3 gap-1">
              <Gauge label="motion" value={f.motion} color="#8fd3ff" />
              <Gauge label="density" value={f.density} color="#eceee6" />
              <Gauge label="hype" value={f.hype} color="#ff5b2e" />
            </div>
          </div>
          <div>
            <p className="t-label mb-1.5 !text-[9px]">Hype per frame</p>
            <div className="flex h-16 items-end gap-[3px]" data-testid="frame-hype">
              {frames.map((fr, i) => (
                <button key={i} type="button" aria-label={`Frame ${i + 1} hype ${fr.hype.toFixed(2)}`} onClick={() => seek(fr.t_sec)} className="group flex h-full flex-1 items-end">
                  <i className={`block w-full ${i === idx ? "bg-signal shadow-[0_0_8px_#c8ff2e]" : i === c.peak_frame_index ? "bg-infra" : "bg-white/25 group-hover:bg-white/50"}`} style={{ height: `${Math.max(6, (fr.hype / hmax) * 100)}%` }} />
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
      <div ref={strip} className="mt-4 flex gap-1.5 overflow-x-auto pb-1" data-testid="filmstrip">
        {frames.map((fr, i) => (
          <button key={i} type="button" onClick={() => seek(fr.t_sec)} aria-label={`Seek to ${fmtTime(fr.t_sec)}`} className={`relative h-[54px] w-24 shrink-0 overflow-hidden border ${i === idx ? "border-signal shadow-[0_0_10px_rgba(200,255,46,0.5)]" : "border-line opacity-70 hover:opacity-100"}`}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={fr.image} alt="" loading="lazy" className="h-full w-full object-cover" />
            <span className="t-data absolute bottom-0 right-0 bg-black/80 px-1 text-[8px] text-text">{fr.person_count}</span>
          </button>
        ))}
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------------------ why */
function WhyPanel({ a, seek }: { a: AnalysisT; seek: (s: number) => void }) {
  const why = [...a.why].sort((p, q) => q.weight - p.weight);
  const wmax = Math.max(0.01, ...why.map((w) => w.weight));
  const sc = a.scores;
  return (
    <Panel title="Why it was cut" tag={`total ${sc.total.toFixed(2)}`} testid="an-why">
      <div className="mb-4 grid grid-cols-2 gap-x-2 gap-y-3 sm:grid-cols-4 lg:grid-cols-2">
        {([["social", sc.social, "text-infra"], ["audio", sc.audio, "text-ice"], ["text", sc.text, "text-text"], ["visual", sc.visual, "text-signal"]] as const).map(([k, v, c]) => (
          <div key={k} className="border-l border-line pl-2" data-testid={`score-${k}`}>
            <p className="t-label !text-[9px]">{k}</p>
            <p className={`t-data text-xl font-bold ${c}`}>{v.toFixed(2)}</p>
          </div>
        ))}
      </div>
      <ol className="flex flex-col gap-2.5" data-testid="why-list">
        {why.map((w, i) => (
          <li key={w.signal + i}>
            <button type="button" onClick={() => seek(w.t_sec)} className="block w-full text-left">
              <div className="flex items-baseline gap-2 text-xs">
                <span className="t-data w-4 text-mute">{i + 1}</span>
                <span className="flex-1 text-text">{w.label}</span>
                <span className="t-data text-mute">@{fmtTime(w.t_sec)}</span>
              </div>
              <div className="mt-1 flex items-center gap-2 pl-6">
                <div className="h-[4px] flex-1 bg-white/10">
                  <motion.div className="h-full bg-signal" initial={{ width: 0 }} animate={{ width: `${(w.weight / wmax) * 100}%` }} transition={{ type: "spring", stiffness: 120, damping: 20, delay: i * 0.05 }} />
                </div>
                <span className="t-data w-28 shrink-0 whitespace-nowrap text-right text-[10px] text-mute">w {w.weight.toFixed(2)} / v {Number(w.value).toFixed(2)}</span>
              </div>
            </button>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

/* ------------------------------------------------------------------ container */
export default function Analysis({ clip, siblings, onClose }: { clip: Clip; siblings: Clip[]; onClose: () => void }) {
  const [state, setState] = useState<{ data: AnalysisT; live: boolean } | null>(null);
  const [code, setCode] = useState(clip.variant_code);
  const [t, setT] = useState(clip.peak_sec);
  const [playing, setPlaying] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  useScrollLock();
  const variants = siblings.length ? siblings : [clip];
  const cur = variants.find((v) => v.variant_code === code) ?? clip;

  useEffect(() => {
    let off = false;
    fetchAnalysis(clip).then((r) => !off && (setState(r), setT(r.data.window.peak_sec)));
    return () => { off = true; };
  }, [clip]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  // video -> cursor sync (~12 Hz while playing)
  useEffect(() => {
    const v = video.current;
    if (!v) return;
    const id = setInterval(() => { if (!v.paused && !v.seeking) setT(cur.start_sec + v.currentTime); }, 80);
    const on = () => setPlaying(true), off = () => setPlaying(false);
    v.addEventListener("play", on); v.addEventListener("pause", off);
    return () => { clearInterval(id); v.removeEventListener("play", on); v.removeEventListener("pause", off); };
  }, [cur]);

  // cursor -> video (only inside the clip)
  const seek = useCallback((s: number) => {
    setT(s);
    const v = video.current;
    if (v && s >= cur.start_sec && s <= cur.start_sec + cur.duration_sec) v.currentTime = s - cur.start_sec;
  }, [cur]);

  const a = state?.data;
  const win: Win = a ? [a.window.start_sec, a.window.end_sec] : [clip.start_sec - 30, clip.end_sec + 30];
  const ranges = variants.map((v) => ({ code: v.variant_code, r: [v.start_sec, v.start_sec + v.duration_sec] as Win }));

  return (
    <motion.div
      role="dialog"
      aria-modal="true"
      aria-label="Why this clip: signal analysis"
      data-testid="analysis"
      data-lenis-prevent
      className="fixed inset-0 z-[60] overflow-y-auto overscroll-contain bg-black"
      initial={{ opacity: 0, scale: 1.015 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.28 }}
    >
      <div className="pointer-events-none fixed inset-0 bg-[linear-gradient(rgba(236,238,230,0.035)_1px,transparent_1px),linear-gradient(90deg,rgba(236,238,230,0.035)_1px,transparent_1px)] bg-[size:48px_48px]" />
      <div className="relative mx-auto max-w-[96rem] p-3 md:p-6">
        <header className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line pb-3">
          <div>
            <p className="t-label !text-signal">Signal analysis</p>
            <h2 className="t-h2 mt-1 text-text">{clip.moment_id}</h2>
          </div>
          <div className="t-data hidden gap-5 text-[11px] text-mute sm:flex">
            <span>peak <b className="text-text">{fmtTime(clip.peak_sec)}</b></span>
            <span>window <b className="text-text">{a ? `${fmtTime(a.window.start_sec)}-${fmtTime(a.window.end_sec)}` : "..."}</b></span>
            <span>source <b className="text-text">{clip.source.title}</b></span>
          </div>
          <span data-testid="analysis-source" className={`t-label rounded-full border px-2.5 py-1 !text-[9px] ${state?.live ? "border-signal/60 !text-signal" : "border-infra/60 !text-infra"}`}>
            {!state ? "loading" : state.live ? "live analysis" : "fixture data"}
          </span>
          <button type="button" autoFocus onClick={onClose} data-testid="analysis-close" className="btn btn-ghost ml-auto">Close <span aria-hidden="true">esc</span></button>
        </header>

        {!a ? (
          <p className="t-data py-24 text-center text-sm text-mute">Loading signals...</p>
        ) : (
          <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
            <aside className="flex flex-col gap-4 lg:sticky lg:top-4 lg:self-start">
              <div className="ops p-2">
                <video ref={video} key={cur.id} src={playUrl(cur)} poster={cur.thumb_url} controls muted playsInline loop data-testid="an-video" className="mx-auto aspect-[9/16] max-h-[40vh] w-full bg-black object-cover lg:max-h-none" />
                <div className="mt-2 flex items-center justify-between gap-2">
                  <div className="flex rounded-full border border-line p-0.5" role="group" aria-label="Variant">
                    {variants.map((v) => (
                      <button key={v.variant_code} type="button" data-testid={`an-ab-${v.variant_code}`} aria-pressed={v.variant_code === code} onClick={() => setCode(v.variant_code)} className={`t-data min-h-[32px] min-w-[44px] rounded-full px-3 text-xs font-bold ${v.variant_code === code ? "bg-signal text-black" : "text-mute"}`}>
                        {v.variant_code}
                      </button>
                    ))}
                  </div>
                  <p className="t-data text-[10px] text-mute">{cur.duration_sec.toFixed(0)}s / rank {cur.rank_score.toFixed(3)}</p>
                </div>
                <p className="mt-2 text-[12px] leading-5 text-text">{cur.hook_text}</p>
              </div>
              <WhyPanel a={a} seek={seek} />
            </aside>

            <div className="flex min-w-0 flex-col gap-4">
              <Panel title="Timeline" tag="scrub to inspect" testid="an-tl">
                <Timeline a={a} win={win} t={t} onScrub={seek} ranges={ranges} playing={playing} />
                <div className="mt-2 flex gap-4 pl-14 sm:pl-[4.5rem]">
                  {[["chat rate", "bg-infra"], ["rms dB", "bg-ice"], ["peak", "bg-signal"]].map(([k, c]) => (
                    <span key={k} className="t-label flex items-center gap-1.5 !text-[9px]"><i className={`h-1.5 w-3 ${c}`} />{k}</span>
                  ))}
                </div>
              </Panel>
              {a.audio && <AudioPanel a={a.audio} win={win} t={t} />}
              {a.chat && <SocialPanel c={a.chat} win={win} t={t} seek={seek} />}
              <CrowdPanel c={a.crowd ?? { available: false, model: "", sample_every_sec: 1, frames: [], peak_frame_index: 0 }} t={t} seek={seek} />
              {a.transcript && a.transcript.length > 0 && (
                <Panel title="Transcript" tag="ASR">
                  <ul className="flex flex-col gap-1">
                    {a.transcript.map((s, i) => (
                      <li key={i} className={`t-data flex gap-3 text-[11px] ${t >= s.start && t <= s.end ? "text-signal" : "text-mute"}`}>
                        <span className="shrink-0">{fmtTime(s.start)}</span>
                        <span>{s.text}</span>
                      </li>
                    ))}
                  </ul>
                </Panel>
              )}
            </div>
          </div>
        )}
      </div>
    </motion.div>
  );
}
