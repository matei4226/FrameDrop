"use client";
import { useEffect, useMemo, useState } from "react";
import Hero from "./Hero";
import Hub from "./Hub";
import Logo from "./Logo";
import SmoothScroll from "./SmoothScroll";
import Cursor from "./Cursor";
import Nav from "./Nav";
import Upload from "./Upload";
import { Clip, fixtureClips, getAdminToken } from "@/lib/api";

export default function Home() {
  const fx = useMemo(() => fixtureClips(), []);
  const [live, setLive] = useState<Clip[] | null>(null);
  const [admin, setAdmin] = useState(false);
  useEffect(() => {
    const sync = () => setAdmin(!!getAdminToken());
    sync();
    window.addEventListener("fd-admin", sync);
    return () => window.removeEventListener("fd-admin", sync);
  }, []);
  return (
    <main id="top">
      <SmoothScroll />
      <Nav />
      <Cursor />
      <Hero clips={live && live.length ? live : fx} />
      <Hub onLoaded={setLive} />
      <Upload admin={admin} />
      <footer className="mx-auto flex max-w-[88rem] flex-col items-start justify-between gap-4 border-t border-line px-5 py-10 md:flex-row md:items-center md:px-10">
        <Logo small />
        <span className="t-label">Chat + audio + transcript + crowd. Every clip explains itself.</span>
        <nav className="flex gap-5" aria-label="Legal"><a className="t-label hover:text-signal" href="/terms">Terms</a><a className="t-label hover:text-signal" href="/privacy">Privacy</a></nav>
      </footer>
    </main>
  );
}
