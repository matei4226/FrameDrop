"use client";
import { useEffect } from "react";

let locks = 0; // stacked overlays (clip modal + Why dashboard) share one page lock

/** While an overlay is mounted: stop Lenis (it captures wheel globally) and lock the page's own scroll.
 *  No layout shift because html keeps a stable scrollbar gutter (globals.css). */
export function useScrollLock() {
  useEffect(() => {
    if (++locks === 1) {
      window.__lenis?.stop();
      document.documentElement.style.overflow = "hidden";
    }
    return () => {
      if (--locks === 0) {
        document.documentElement.style.overflow = "";
        window.__lenis?.start();
      }
    };
  }, []);
}
