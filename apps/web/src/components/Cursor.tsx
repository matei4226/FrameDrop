"use client";
import { useEffect, useRef } from "react";

/** Lerped ring cursor (desktop only) plus magnetic pull on [data-magnetic] elements. The native cursor stays visible. */
export default function Cursor() {
  const ring = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const el = ring.current!;
    let x = -100, y = -100, tx = -100, ty = -100, raf = 0, mag: HTMLElement | null = null;
    const loop = () => {
      x += (tx - x) * 0.22;
      y += (ty - y) * 0.22;
      el.style.transform = `translate3d(${x}px,${y}px,0)`;
      raf = requestAnimationFrame(loop);
    };
    const release = () => {
      if (mag) { mag.style.transform = ""; mag = null; }
    };
    const move = (e: PointerEvent) => {
      tx = e.clientX; ty = e.clientY;
      el.classList.add("on");
      const t = e.target as HTMLElement;
      el.classList.toggle("hot", !!t.closest?.("a,button,select,input,[role=button],[data-magnetic]"));
      const m = t.closest?.("[data-magnetic]") as HTMLElement | null;
      if (m !== mag) release();
      if (m) {
        mag = m;
        const r = m.getBoundingClientRect();
        m.style.transform = `translate(${(e.clientX - (r.left + r.width / 2)) * 0.22}px,${(e.clientY - (r.top + r.height / 2)) * 0.28}px)`;
      }
    };
    const leave = () => { el.classList.remove("on"); release(); };
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
    };
  }, []);
  return <div ref={ring} className="fd-cursor" aria-hidden="true" />;
}
