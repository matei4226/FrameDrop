/** Mark: a portrait 9:16 frame (corner brackets) cut by a seismic spike whose peak is the "drop". */
export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" rx="14" fill="#000" />
      <g fill="none" stroke="#C8FF2E" strokeWidth="3.5" strokeLinecap="square">
        <path d="M18 14v-4h6M40 10h6v4M46 50v4h-6M24 54h-6v-4" transform="translate(0 0)" />
      </g>
      <path d="M10 34h12l4-6 5 20 5-30 4 16h14" fill="none" stroke="#ECEEE6" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx="36" cy="18" r="3.4" fill="#FF5B2E" />
    </svg>
  );
}

export default function Logo({ className = "", small = false }: { className?: string; small?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`} aria-label="FrameDrop">
      <LogoMark size={small ? 28 : 36} />
      <span className={`font-display font-extrabold uppercase leading-none tracking-[0.02em] text-text ${small ? "text-xl" : "text-2xl"}`}>
        Frame<span className="text-signal">Drop</span>
      </span>
    </span>
  );
}
