"use client";
import { useEffect, useState } from "react";

const LINKS = [["Hero", "#top"], ["Hub", "#hub"], ["Upload", "#upload"]] as const;

/** Small liquid-glass nav. Desktop: always visible, top centre. Mobile: appears below the hero so it never covers the acts. */
export default function Nav() {
  const [late, setLate] = useState(false);
  const [active, setActive] = useState("#top");
  useEffect(() => {
    const on = () => {
      const w = document.querySelector<HTMLElement>(".hero-wrap");
      setLate(window.scrollY > (w ? w.offsetHeight - innerHeight : 0) * 0.97);
      const y = window.scrollY + innerHeight * 0.35;
      const at = (id: string) => (document.querySelector(id) as HTMLElement | null)?.getBoundingClientRect().top ?? 1e9;
      setActive(at("#upload") < innerHeight * 0.35 ? "#upload" : at("#hub") < innerHeight * 0.35 ? "#hub" : "#top");
      void y;
    };
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  const go = (e: React.MouseEvent, h: string) => {
    e.preventDefault();
    if (h === "#top") return window.__lenis ? window.__lenis.scrollTo(0, { duration: 1.4 }) : window.scrollTo({ top: 0, behavior: "smooth" });
    window.__lenis ? window.__lenis.scrollTo(h, { duration: 1.4 }) : document.querySelector(h)?.scrollIntoView({ behavior: "smooth" });
  };
  return (
    <nav aria-label="Sections" data-testid="nav" className={`lg fixed z-40 flex gap-0.5 rounded-full p-1 transition-opacity md:left-1/2 md:top-3 md:-translate-x-1/2 md:opacity-100 max-md:bottom-3 max-md:left-1/2 max-md:-translate-x-1/2 ${late ? "opacity-100" : "max-md:pointer-events-none max-md:opacity-0"}`}>
      {LINKS.map(([l, h]) => (
        <a key={h} href={h} onClick={(e) => go(e, h)} aria-current={active === h ? "location" : undefined} className={`t-data min-h-[36px] rounded-full px-4 py-2 text-[11px] font-semibold uppercase tracking-wider ${active === h ? "bg-signal text-black" : "text-mute hover:text-text"}`}>
          {l}
        </a>
      ))}
    </nav>
  );
}
