"use client";
import { useEffect, useRef, useState } from "react";
import { motion, useMotionValue, useSpring, useTransform, useReducedMotion } from "motion/react";
import { Clip, FEATURED, downloadUrl, playUrl } from "@/lib/api";
import { decode } from "@/lib/scramble";

type Props = {
  variants: Clip[];
  active: Clip;
  rank: number;
  onVariant: (code: string) => void;
  onOpen: (c: Clip) => void;
  onWhy: (c: Clip) => void;
  onDownloaded: () => void;
};

/** 10 segment meter: chartreuse for the first 6, infrared above (hot). */
function Meter({ value }: { value: number }) {
  const on = Math.round(Math.min(1, value) * 10);
  return (
    <div className="flex flex-col-reverse gap-[3px]" aria-hidden="true">
      {Array.from({ length: 10 }, (_, i) => (
        <i key={i} className={`block h-[5px] w-[14px] rounded-[1px] ${i < on ? (i > 6 ? "bg-infra shadow-[0_0_8px_rgba(255,91,46,0.8)]" : "bg-signal shadow-[0_0_8px_rgba(200,255,46,0.5)]") : "bg-white/10"}`} />
      ))}
    </div>
  );
}

export default function ClipCard({ variants, active, rank, onVariant, onOpen, onWhy, onDownloaded }: Props) {
  const reduce = useReducedMotion();
  const vid = useRef<HTMLVideoElement>(null);
  const hookRef = useRef<HTMLParagraphElement>(null);
  const card = useRef<HTMLElement>(null);
  const [hover, setHover] = useState(false);
  const mx = useMotionValue(0);
  const my = useMotionValue(0);
  const rx = useSpring(useTransform(my, [-0.5, 0.5], [6, -6]), { stiffness: 220, damping: 22 });
  const ry = useSpring(useTransform(mx, [-0.5, 0.5], [-8, 8]), { stiffness: 220, damping: 22 });

  useEffect(() => {
    if (hookRef.current) return decode(hookRef.current, active.hook_text, 520);
  }, [active.id, active.hook_text]);

  const enter = () => {
    setHover(true);
    vid.current?.play().catch(() => {});
    if (hookRef.current) decode(hookRef.current, active.hook_text, 420);
  };
  const leave = () => {
    setHover(false);
    mx.set(0);
    my.set(0);
    vid.current?.pause();
  };

  return (
    <motion.article
      ref={card}
      layout
      data-testid="clip-card"
      data-moment={active.moment_id}
      data-source={active.source.id}
      data-clip={active.id}
      initial={{ opacity: 0, y: 28 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.92 }}
      transition={{ layout: { type: "spring", stiffness: 260, damping: 30 }, opacity: { duration: 0.35 } }}
      style={reduce ? undefined : { rotateX: rx, rotateY: ry, transformPerspective: 1000 }}
      onPointerMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
        e.currentTarget.style.setProperty("--mx", `${px * 100}%`);
        e.currentTarget.style.setProperty("--my", `${py * 100}%`);
        if (!reduce && e.pointerType === "mouse") { mx.set(px - 0.5); my.set(py - 0.5); }
      }}
      onMouseEnter={enter}
      onMouseLeave={leave}
      className="lg lg-flat group relative flex flex-col overflow-hidden rounded-[20px]"
    >
      <button type="button" onClick={() => onOpen(active)} className="relative block aspect-[9/16] w-full overflow-hidden bg-ink text-left" aria-label={`Open ${active.hook_text}`}>
        <video key={active.id} ref={vid} src={playUrl(active)} poster={active.thumb_url} muted loop playsInline preload="none" data-testid="card-video" className="absolute inset-0 h-full w-full object-cover" />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black via-black/25 to-transparent" />
        {/* specular highlight follows the pointer */}
        <div className="pointer-events-none absolute inset-0 opacity-0 mix-blend-screen transition-opacity duration-300 group-hover:opacity-100" style={{ background: "radial-gradient(280px circle at var(--mx,50%) var(--my,30%), rgba(255,255,255,0.22), rgba(143,211,255,0.08) 35%, transparent 60%)" }} />
        <span className="t-data absolute left-3 top-2 text-[2.6rem] font-extrabold leading-none text-transparent [-webkit-text-stroke:1px_rgba(236,238,230,0.75)]">{String(rank).padStart(2, "0")}</span>
        <span className="t-label absolute left-3 top-[3.6rem] max-w-[70%] !text-[9px] !text-text/80">{FEATURED[active.source.id]?.label ?? active.source.title}</span>
        <div className="absolute right-3 top-3"><Meter value={active.hype_score} /></div>
        <div className="pointer-events-none absolute inset-x-3 bottom-3">
          <p ref={hookRef} data-testid="hook" className="font-display text-[1.65rem] font-extrabold uppercase leading-[0.95] text-text md:text-[1.8rem]">{active.hook_text}</p>
          <p className="t-label mt-2 !text-[9px]">
            {active.variant_code === "A" ? "A / fast hook" : "B / story"} / {Math.round(active.duration_sec)}s{hover ? " / playing" : ""}
          </p>
        </div>
      </button>

      <div className="flex flex-col gap-3 p-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex rounded-full border border-line bg-black/50 p-0.5" role="group" aria-label="A/B variant">
            {variants.map((v) => (
              <button
                key={v.variant_code}
                type="button"
                data-testid={`ab-${v.variant_code}`}
                aria-pressed={v.variant_code === active.variant_code}
                onClick={() => onVariant(v.variant_code)}
                className={`t-data relative min-h-[32px] min-w-[40px] rounded-full px-3 text-xs font-bold ${v.variant_code === active.variant_code ? "text-black" : "text-mute hover:text-text"}`}
              >
                {v.variant_code === active.variant_code && <motion.span layoutId={`ab-${active.moment_id}`} className="absolute inset-0 rounded-full bg-signal" />}
                <span className="relative">{v.variant_code}</span>
              </button>
            ))}
          </div>
          <div className="t-data flex gap-3 text-[11px] text-mute">
            <span>rank <b className="text-text" data-testid="rank-score">{active.rank_score.toFixed(3)}</b></span>
            <span>hype <b className="text-text">{active.hype_score.toFixed(2)}</b></span>
          </div>
        </div>
        <div className="flex gap-2">
          <a href={downloadUrl(active.id)} download={`${active.id}.mp4`} data-testid="download" data-magnetic onClick={() => setTimeout(onDownloaded, 1500)} className="btn btn-signal flex-1 justify-center !px-3">
            MP4 <span className="opacity-70">{active.download_count}</span>
          </a>
          <button type="button" data-testid="why" data-magnetic onClick={() => onWhy(active)} className="btn btn-ghost flex-1 justify-center !px-3">
            Why <span aria-hidden="true">▸</span>
          </button>
        </div>
        <div className="flex flex-wrap gap-1">
          {active.tags.map((t) => (
            <span key={t} className="t-data rounded-full border border-line px-2 py-0.5 text-[10px] text-mute">{t}</span>
          ))}
        </div>
      </div>
    </motion.article>
  );
}
