const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&/<>+=*";

/** Decode effect as a pure function of progress p in 0..1 (so it can be scrubbed by scroll or driven by time).
 *  Characters resolve left to right; unresolved ones flicker through glyphs. Spaces and newlines are kept. */
export function scrambleAt(text: string, p: number, tick = 0): string {
  if (p >= 1) return text;
  if (p <= 0) return text.replace(/[^\s]/g, " ");
  const n = text.length;
  const upto = Math.floor(p * n * 1.15);
  let out = "";
  for (let i = 0; i < n; i++) {
    const ch = text[i];
    if (/\s/.test(ch) || i < upto - 3) out += ch;
    else if (i > upto) out += " ";
    else out += GLYPHS[(i * 7 + tick * 13 + ((i * tick) % 5)) % GLYPHS.length];
  }
  return out;
}

/** Time-driven decode for one element (used on load and hover). Respects reduced motion. */
export function decode(el: HTMLElement, text: string, ms = 700) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    el.textContent = text;
    return () => {};
  }
  const t0 = performance.now();
  let raf = 0;
  const step = (now: number) => {
    const p = Math.min(1, (now - t0) / ms);
    el.textContent = scrambleAt(text, p, Math.floor(now / 45));
    if (p < 1) raf = requestAnimationFrame(step);
  };
  raf = requestAnimationFrame(step);
  return () => {
    cancelAnimationFrame(raf);
    el.textContent = text;
  };
}
