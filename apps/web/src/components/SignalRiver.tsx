"use client";
import { useEffect, useRef } from "react";
import { loadSeismo } from "@/lib/seismo";

/** Ambient "signal river": the real chat / bass lanes flowing left to right behind the hub header. ~30 fps, paused off-screen. */
export default function SignalRiver({ className = "" }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!;
    const ctx = c.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let W = 0, H = 0, seis: Awaited<ReturnType<typeof loadSeismo>> | null = null, raf = 0, visible = false, last = 0;
    const size = () => {
      const r = c.getBoundingClientRect();
      const dpr = Math.min(devicePixelRatio || 1, 1.5);
      W = r.width; H = r.height;
      c.width = W * dpr; c.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const draw = (now: number) => {
      raf = requestAnimationFrame(draw);
      if (!visible || !seis || now - last < 33) return;
      last = now;
      ctx.clearRect(0, 0, W, H);
      const span = 1500, base = (reduce ? 8400 : 8400 + now * 0.012) % (seis.n - span);
      const mid = H * 0.55;
      for (const [arr, dir, rgb, k] of [[seis.chat, -1, "255,91,46", 0.9], [seis.bass, 1, "143,211,255", 0.6]] as const) {
        ctx.beginPath();
        ctx.moveTo(0, mid);
        for (let x = 0; x <= W; x += 3) {
          const i = Math.floor(base + (x / W) * span);
          let m = 0;
          for (let j = 0; j < 4; j++) m = Math.max(m, arr[i + j] || 0);
          ctx.lineTo(x, mid + dir * (m / 255) * H * 0.42 * k);
        }
        ctx.lineTo(W, mid);
        const g = ctx.createLinearGradient(0, mid, 0, mid + dir * H * 0.45);
        g.addColorStop(0, `rgba(${rgb},0.22)`);
        g.addColorStop(1, `rgba(${rgb},0)`);
        ctx.fillStyle = g;
        ctx.fill();
        ctx.strokeStyle = `rgba(${rgb},0.55)`;
        ctx.lineWidth = 1;
        ctx.stroke();
      }
    };
    size();
    const ro = new ResizeObserver(size);
    ro.observe(c);
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(c);
    loadSeismo().then((s) => { seis = s; });
    raf = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); };
  }, []);
  return <canvas ref={ref} className={className} aria-hidden="true" />;
}
