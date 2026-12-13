import Link from "next/link";
import Logo from "./Logo";

export const CONTACT = "enachematei9@gmail.com";

export default function LegalPage({ label, title, updated, children }: { label: string; title: string; updated: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-3xl px-5 py-10 md:px-8 md:py-16">
      <nav className="mb-14 flex items-center justify-between">
        <Link href="/" aria-label="FrameDrop home"><Logo small /></Link>
        <Link href="/" className="t-label hover:text-signal">Back to hub</Link>
      </nav>
      <p className="t-label mb-3 !text-signal">{label}</p>
      <h1 className="t-h1 text-text">{title}</h1>
      <p className="t-data mt-4 text-xs text-mute">Last updated {updated}</p>
      <div className="mt-10 flex flex-col gap-9 text-[15px] leading-7 text-text/90 [&_h2]:t-h2 [&_h2]:mb-3 [&_h2]:text-text [&_a]:text-signal [&_a]:underline [&_a]:underline-offset-4 [&_ul]:list-disc [&_ul]:pl-5 [&_li]:mb-1.5">
        {children}
      </div>
      <footer className="mt-16 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
        <span className="t-label">Contact: <a className="text-signal" href={`mailto:${CONTACT}`}>{CONTACT}</a></span>
        <span className="flex gap-5"><Link className="t-label hover:text-signal" href="/terms">Terms</Link><Link className="t-label hover:text-signal" href="/privacy">Privacy</Link></span>
      </footer>
    </main>
  );
}
