"use client";
import { useEffect, useRef } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import Logo from "./Logo";
import { Clip } from "@/lib/api";
import { drawSeismo, HERO, hms, loadSeismo, Seismo, View } from "@/lib/seismo";
import { scrambleAt } from "@/lib/scramble";

gsap.registerPlugin(ScrollTrigger, useGSAP);

const ACTS = [
  { n: "01 / CAPTURE", t: "10 hours.\n61,832 messages.", s: "One livestream, read second by second. Chat rate in infrared, bass energy in ice." },
  { n: "02 / LOCATE", t: "Find the second\nit broke.", s: "20 candidate peaks. One of them is a crowd roar at 07:41:01." },
  { n: "03 / ISOLATE", t: "Cut the 18 s\nthat matter.", s: "Real chat from that exact second, pinned to the timeline." },
  { n: "04 / REFRAME", t: "16:9 becomes\n9:16.", s: "The widescreen frame collapses to a vertical cut, ready to post." },
  { n: "05 / DROP", t: "Hook first.\nThen the story.", s: "Variant A opens on the hook (18 s). Variant B keeps the context (30 s)." },
];
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const ease = (k: number) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);

export default function Hero({ clips }: { clips: Clip[] }) {
  const root = useRef<HTMLDivElement>(null);
  const cv = useRef<HTMLCanvasElement>(null);
  const seismo = useRef<Seismo | null>(null);
  const clipA = clips.find((c) => c.moment_id === HERO.moment && c.variant_code === "A") ?? clips[0];
  const hookText = clipA?.hook_text ?? "";
  const win: [number, number] = clipA ? [clipA.start_sec, clipA.start_sec + clipA.duration_sec] : [HERO.peak - 6, HERO.peak + 12];
  const thumb = clipA?.thumb_url;

  useGSAP(
    () => {
      const el = root.current!;
      const canvas = cv.current!;
      const ctx = canvas.getContext("2d")!;
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const q = (s: string) => el.querySelector<HTMLElement>(s)!;
      const P = { intro: reduce ? 1 : 0, z: 0, gain: 0, markers: 0, iso: 0, flags: 0, sweep: 0 };
      const HK = { v: 0 }; // hook decode is time-driven (600 ms), never scroll-scrubbed
      const acts = ACTS.map((a, i) => ({ el: q(`.act-${i} .act-t`), text: a.t, p: 1, last: "" }));
      const hud = q(".h-hud");
      const hookEl = q(".h-hook-t");
      let dpr = 1, W = 0, H = 0, lastHud = "", lastHook = "";

      const size = () => {
        const r = canvas.getBoundingClientRect();
        dpr = Math.min(window.devicePixelRatio || 1, W > 700 ? 2 : 1.75);
        W = r.width; H = r.height;
        canvas.width = Math.round(W * dpr);
        canvas.height = Math.round(H * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      };

      const draw = () => {
        if (!seismo.current || !W) return;
        const N = HERO.n;
        const z = ease(P.z);
        const span = Math.exp(lerp(Math.log(N), Math.log(110), z));
        const f = lerp(HERO.peak / N, 0.5, z);
        const t0 = HERO.peak - f * span;
        const v: View = { t0, t1: t0 + span, reveal: P.intro, gain: z, markers: P.markers, iso: P.iso, flags: P.flags, sweep: P.sweep, win, peak: HERO.peak, time: performance.now() };
        drawSeismo(ctx, W, H, seismo.current, v, W < 700);
        const k = Math.min(1, P.intro);
        const txt = `AUDIO  ${String(Math.round(N * k)).padStart(5, "0")} s\nCHAT   ${String(Math.round(HERO.chat_total * k)).padStart(5, "0")} msg\nVIEW   ${hms(t0 + span / 2)}\nSPAN   ${span > 600 ? hms(span) : span.toFixed(0) + " s"}`;
        if (txt !== lastHud) { hud.textContent = txt; lastHud = txt; }
        const now = Math.floor(performance.now() / 45);
        for (const a of acts) {
          if (a.p > 0 && a.p < 1) { const s = scrambleAt(a.text, a.p, now); if (s !== a.last) { a.el.textContent = s; a.last = s; } }
          else if (a.last !== a.text) { a.el.textContent = a.text; a.last = a.text; }
        }
        const h = scrambleAt(hookText, HK.v, now);
        if (h !== lastHook) { hookEl.textContent = h; lastHook = h; }
      };

      size();
      const ro = new ResizeObserver(() => { size(); draw(); });
      ro.observe(canvas);
      loadSeismo().then((s) => { seismo.current = s; draw(); });

      const frame = q(".h-frame");
      const clip = q(".h-clip");
      const SIDE = ((1 - (9 / 16) / (16 / 9)) / 2) * 100; // 34.18%: a 9:16 window inside a 16:9 box
      const fs = () => Math.min(window.innerWidth < 768 ? 2.7 : 2.4, ((window.innerWidth < 768 ? 0.56 : 0.66) * window.innerHeight) / frame.offsetHeight);

      gsap.set(frame, { xPercent: -50, yPercent: -50, scale: 0.12, opacity: 0 });
      gsap.set(".h-ab,.h-score,.h-cta", { opacity: 0, y: 16 });
      gsap.set([1, 2, 3, 4].map((i) => `.act-${i}`), { opacity: 0, y: 24 });
      gsap.set(clip, { clipPath: "inset(0% 0% 0% 0% round 0px)" });

      if (!reduce) {
        // time-driven intro: the sonar sweep reads the whole stream
        gsap.to(P, { intro: 1, duration: 2.6, ease: "power2.inOut", delay: 0.2, onUpdate: draw });
        const a0 = acts[0];
        a0.p = 0;
        gsap.to(a0, { p: 1, duration: 0.5, delay: 0.4, ease: "none", onUpdate: draw });
      }

      const tl = gsap.timeline({
        defaults: { ease: "none" },
        onUpdate: () => {
          // safety net for deep links / restored scroll positions where boundary callbacks are skipped
          const u = tl.progress() * 100;
          if (u > 82 && HK.v < 1 && !gsap.isTweening(HK)) HK.v = 1;
          if (u < 76 && HK.v > 0 && !gsap.isTweening(HK)) HK.v = 0;
          draw();
        },
        scrollTrigger: reduce
          ? undefined
          : { trigger: el, start: "top top", end: "bottom bottom", scrub: 0.6, invalidateOnRefresh: true }, // CSS sticky holds the stage: no pin-spacer, no layout shift
      });
      // Decode is time-driven: crossing an act boundary starts a 450 ms decode that always settles on the final copy.
      const forward = () => tl.scrollTrigger?.direction !== -1;
      const actIn = (i: number, at: number) => {
        tl.to(`.act-${i}`, { opacity: 1, y: 0, duration: 3, ease: "power2.out" }, at);
        tl.call(() => {
          gsap.killTweensOf(acts[i]);
          if (forward()) { acts[i].p = 0; gsap.to(acts[i], { p: 1, duration: 0.45, ease: "none", onUpdate: draw, onComplete: draw }); }
          else acts[i].p = 1;
          draw();
        }, undefined, at);
      };
      const actOut = (i: number, at: number) => tl.to(`.act-${i}`, { opacity: 0, y: -20, duration: 3, ease: "power2.in" }, at);

      tl.to(".h-cue", { opacity: 0, duration: 3 }, 0);
      tl.to(P, { sweep: 1, duration: 14, ease: "none" }, 0); // the neon playhead travels through the stream
      tl.to(P, { markers: 1, duration: 8 }, 6);
      actOut(0, 10);
      actIn(1, 13);
      tl.to(P, { z: 1, duration: 28 }, 13);
      actOut(1, 38);
      actIn(2, 41);
      tl.to(P, { flags: 1, duration: 8 }, 40);
      tl.to(P, { iso: 1, duration: 7 }, 46);
      actOut(2, 55);
      // the frame emerges from the peak and the chart recedes
      tl.to(cv.current, { opacity: 0.16, duration: 10 }, 56);
      tl.to(frame, { scale: 1, opacity: 1, duration: 10, ease: "power3.out" }, 56);
      actIn(3, 58);
      tl.to(clip, { clipPath: `inset(0% ${SIDE}% 0% ${SIDE}% round 14px)`, duration: 9, ease: "power2.inOut" }, 67);
      tl.to(".h-cl", { x: () => (frame.offsetWidth * SIDE) / 100, duration: 9, ease: "power2.inOut" }, 67);
      tl.to(".h-cr", { x: () => -(frame.offsetWidth * SIDE) / 100, duration: 9, ease: "power2.inOut" }, 67);
      tl.to(".h-ratio", { opacity: 0, duration: 3 }, 66);
      actOut(3, 77);
      tl.to(frame, { scale: () => fs(), duration: 12, ease: "power2.inOut" }, 76);
      actIn(4, 79);
      tl.call(() => {
        gsap.killTweensOf(HK);
        if (forward()) gsap.to(HK, { v: 1, duration: 0.6, ease: "none", onUpdate: draw, onComplete: draw });
        else HK.v = 0;
        draw();
      }, undefined, 78);
      tl.to(".h-ab,.h-score", { opacity: 1, y: 0, duration: 3, stagger: 1 }, 84);
      tl.to(".h-cta", { opacity: 1, y: 0, duration: 3 }, 86);
      tl.to(".h-stage", { opacity: 0, scale: 0.97, duration: 7, ease: "power1.in" }, 92);
      tl.set({}, {}, 100);

      if (reduce) {
        Object.assign(P, { z: 1, gain: 1, markers: 1, iso: 1, flags: 1, sweep: 1 });
        HK.v = 1;
        tl.progress(0.94);
        acts.forEach((a) => (a.p = 1));
        gsap.set(".h-stage", { opacity: 1, scale: 1 });
      }
      draw();
      const onFonts = () => { size(); draw(); };
      document.fonts?.ready.then(onFonts);
      return () => { ro.disconnect(); };
    },
    { scope: root, dependencies: [thumb, hookText] },
  );

  useEffect(() => {
    const t = setTimeout(() => ScrollTrigger.refresh(), 800);
    return () => clearTimeout(t);
  }, [thumb]);

  return (
    <div ref={root} className="hero-wrap">
    <section data-testid="hero" className="sticky top-0 h-[100svh] overflow-hidden bg-black motion-reduce:static">
      <div className="h-stage absolute inset-0 will-change-[opacity,transform]">
        <canvas ref={cv} className="absolute inset-x-0 top-0 h-[74%] w-full will-change-[opacity]" aria-label="Seismograph of a 10 hour livestream: chat rate above, bass energy below" role="img" />
        <div className="scanlines pointer-events-none absolute inset-0" />
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_70%_60%_at_50%_45%,transparent,rgba(0,0,0,0.85))]" />

        <header className="absolute inset-x-0 top-0 z-20 flex items-start justify-between px-5 pt-5 md:px-10 md:pt-7">
          <Logo small />
          <pre className="h-hud t-data m-0 text-right text-[10px] leading-4 tracking-wider text-mute md:text-[11px]" aria-hidden="true" />
        </header>

        {/* the stream frame: 16:9 -> 9:16 */}
        <div className="h-frame absolute left-1/2 top-[44%] z-10 aspect-video w-[min(960px,92vw)] will-change-transform [container-type:size]">
          <div className="h-clip absolute inset-0 overflow-hidden bg-ink">
            {thumb && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={thumb} alt="" aria-hidden="true" fetchPriority="low" decoding="async" className="absolute inset-0 h-full w-full scale-[1.7] object-cover opacity-25 blur-2xl" />
            )}
            <div className="absolute inset-y-0 left-1/2 aspect-[9/16] -translate-x-1/2 overflow-hidden bg-ink">
              {thumb && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={thumb} alt="" fetchPriority="low" decoding="async" className="h-full w-full object-cover" />
              )}
              <div className="absolute inset-0 bg-gradient-to-t from-black via-black/10 to-transparent" />
              <p className="t-label absolute left-[6%] top-[4cqh] !text-[1.7cqw] !text-signal">A / FAST HOOK / 0:18</p>
              <p className="h-hook-t absolute inset-x-[6%] bottom-[7cqh] m-0 whitespace-pre-wrap font-display font-extrabold uppercase leading-[0.95] text-text" style={{ fontSize: "3.3cqw" }} />
            </div>
            <div className="h-ratio t-label absolute left-3 top-3 !text-[1.5cqw] !text-text">
              <span className="mr-2 inline-block h-[1.4cqw] w-[1.4cqw] animate-pulse rounded-full bg-infra" /> LIVE 16:9 / {hms(HERO.peak)}
            </div>
          </div>
          {["tl", "bl"].map((k) => <i key={k} className={`h-cl absolute left-0 h-[8cqh] w-[8cqh] border-signal ${k === "tl" ? "top-0 border-l-2 border-t-2" : "bottom-0 border-b-2 border-l-2"}`} />)}
          {["tr", "br"].map((k) => <i key={k} className={`h-cr absolute right-0 h-[8cqh] w-[8cqh] border-signal ${k === "tr" ? "top-0 border-r-2 border-t-2" : "bottom-0 border-b-2 border-r-2"}`} />)}
        </div>

        {/* act captions */}
        {ACTS.map((a, i) => (
          <div key={a.n} className={`act-${i} pointer-events-none absolute inset-x-5 bottom-[4%] z-20 md:inset-x-10 md:bottom-[5%] md:max-w-[40rem]`}>
            <p className="t-label mb-2 !text-signal">{a.n}</p>
            <h1 className="act-t t-h1 m-0 whitespace-pre-line text-text" style={{ fontSize: "clamp(2.1rem, 4.9vw, 4.4rem)" }} aria-label={a.t.replace("\n", " ")}>
              {a.t}
            </h1>
            <p className="mt-3 max-w-md text-[13px] leading-5 text-mute md:text-sm">{a.s}</p>
          </div>
        ))}

        <div className="h-ab absolute bottom-[7%] right-5 z-20 hidden gap-2 md:flex md:right-10">
          <span className="t-label rounded-full border border-signal/60 px-3 py-1.5 !text-signal">A fast hook 18 s</span>
          <span className="t-label rounded-full border border-line px-3 py-1.5">B story 30 s</span>
        </div>
        <p className="h-score t-data absolute right-5 top-[14%] z-20 m-0 hidden text-right text-xs text-mute md:right-10 md:block">
          <span className="t-label block">Rank score</span>
          <span className="bloom text-3xl font-bold text-signal">{(clipA?.rank_score ?? 0).toFixed(3)}</span>
        </p>
        <div className="h-cta absolute inset-x-0 bottom-[3%] z-30 flex justify-center">
          <button
            type="button"
            data-testid="enter-hub"
            data-magnetic
            className="btn btn-signal"
            onClick={() => (window.__lenis ? window.__lenis.scrollTo("#hub", { duration: 1.6 }) : document.getElementById("hub")?.scrollIntoView({ behavior: "smooth" }))}
          >
            Enter the hub <span aria-hidden="true">↓</span>
          </button>
        </div>
      </div>
      <div className="h-cue t-label pointer-events-none absolute bottom-4 left-1/2 z-30 hidden -translate-x-1/2 items-center gap-2 md:flex">
        scroll <span className="inline-block h-6 w-px animate-pulse bg-signal" />
      </div>
    </section>
    </div>
  );
}
