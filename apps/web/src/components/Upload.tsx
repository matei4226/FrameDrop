"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { CallResult, JobState, SubmissionRow, decideSubmission, getAdminToken, getSource, getSubmission, listSubmissions, parseYoutube, processNow, submitLink, uploadFile } from "@/lib/api";

const ACCEPT = [".mp4", ".mov", ".mkv"];
const MAX = 4 * 1024 ** 3;
const DONE = /^(done|ready|complete|completed|processed|rejected|failed|error)$/i;

function Chip({ job, kind }: { job: JobState; kind: string }) {
  const s = job.status.toLowerCase();
  const tone = /rejected|failed|error/.test(s) ? "border-infra text-infra" : /done|ready|complete|processed/.test(s) ? "border-signal text-signal" : "border-ice/60 text-ice";
  return (
    <div className="flex flex-wrap items-center gap-3" data-testid="job-chip" role="status">
      <span className={`t-data inline-flex min-h-[32px] items-center gap-2 rounded-full border px-3 text-[11px] uppercase tracking-wider ${tone}`}>
        <i className={`h-1.5 w-1.5 rounded-full bg-current ${DONE.test(s) ? "" : "animate-pulse"}`} />
        {kind} {job.id ? `#${job.id}` : ""} / {job.status.replace(/_/g, " ")}
      </span>
      {job.message && <span className="t-data text-xs text-mute">{job.message}</span>}
    </div>
  );
}

const STAGES = ["ingest", "detect", "analyze", "render", "register"];
function Stages({ stages }: { stages?: JobState["stages"] }) {
  const by = new Map((stages ?? []).map((s) => [s.name, s.status]));
  return (
    <ol className="mt-3 grid grid-cols-5 gap-1.5" data-testid="stages" aria-label="Processing stages">
      {STAGES.map((n) => {
        const st = by.get(n) ?? "pending";
        const bar = st === "done" ? "bg-signal" : st === "running" ? "bg-ice animate-pulse" : st === "failed" ? "bg-infra" : "bg-white/10";
        return (
          <li key={n} data-stage={n} data-status={st}>
            <i className={`block h-[3px] rounded-full ${bar}`} />
            <span className={`t-label mt-1.5 block !text-[9px] ${st === "pending" ? "" : "!text-text"}`}>{n}</span>
          </li>
        );
      })}
    </ol>
  );
}

function ReviewQueue({ onTrack }: { onTrack: (j: JobState) => void }) {
  const [rows, setRows] = useState<SubmissionRow[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback(async () => {
    const r = await listSubmissions("pending_review");
    setRows(r.rows);
    setNote(r.message ?? "");
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 10_000);
    return () => clearInterval(t);
  }, [load]);
  const act = async (id: string, v: "approve" | "reject") => {
    setBusy(id);
    const r = await decideSubmission(id, v);
    setBusy("");
    if (!r.ok) setNote(r.message);
    else if (v === "approve" && r.job?.source_id) onTrack({ id: r.job.source_id, status: r.job.status });
    load();
  };
  return (
    <div className="ops p-4 md:p-5" data-testid="review-queue">
      <div className="mb-3 flex items-baseline justify-between">
        <h3 className="t-label !text-text">Review queue <span className="text-signal">{rows.length}</span></h3>
        <button type="button" onClick={load} className="t-label hover:text-signal">refresh</button>
      </div>
      {note && <p className="t-data mb-2 text-xs text-mute">{note}</p>}
      {rows.length === 0 && !note && <p className="t-data text-xs text-mute">No pending submissions.</p>}
      <ul className="flex flex-col gap-2">
        {rows.map((r) => (
          <li key={r.id} data-testid="queue-row" className="flex flex-wrap items-center gap-3 border-t border-line pt-2">
            <span className="t-data min-w-0 flex-1 truncate text-xs text-text" title={r.url}>{r.url ?? r.id}{r.note ? <span className="text-mute"> / {r.note}</span> : null}</span>
            <button type="button" disabled={busy === r.id} onClick={() => act(r.id, "approve")} data-testid="approve" className="btn btn-signal !min-h-[34px] disabled:opacity-50">Approve</button>
            <button type="button" disabled={busy === r.id} onClick={() => act(r.id, "reject")} data-testid="reject" className="btn btn-ghost !min-h-[34px] disabled:opacity-50">Reject</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function Upload({ admin }: { admin: boolean }) {
  const [url, setUrl] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [job, setJob] = useState<{ job: JobState; kind: "submission" | "source" } | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const parsed = parseYoutube(url);
  const invalid = touched && url.trim() !== "" && !parsed;

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  // status poll: every 4 s, up to ~10 min, stops on a terminal state or when the endpoint is missing
  const poll = useCallback((kind: "submission" | "source", id: string, n = 0) => {
    if (!id || n > 150) return;
    timer.current = setTimeout(async () => {
      const r = await (kind === "source" ? getSource(id) : getSubmission(id));
      if (r.ok && r.job) {
        setJob({ job: { ...r.job, id: r.job.id || id }, kind });
        if (DONE.test(r.job.status)) return;
      } else if (r.unavailable) return;
      poll(kind, id, n + 1);
    }, 4000);
  }, []);

  const finish = (r: CallResult, kind: "submission" | "source") => {
    setBusy(false);
    setMsg(r.ok ? "" : r.message);
    if (r.ok && r.job) {
      setJob({ job: r.job, kind });
      poll(kind, r.job.id);
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    setMsg("");
    if (!parsed) return;
    setBusy(true);
    setJob(null);
    finish(await (admin ? processNow(parsed.url) : submitLink(parsed.url)), admin ? "source" : "submission");
  };

  const pick = (f?: File | null) => {
    setMsg("");
    if (!f) return;
    const ext = f.name.toLowerCase().slice(f.name.lastIndexOf("."));
    if (!ACCEPT.includes(ext)) return setMsg(`Unsupported file type. Use ${ACCEPT.join(", ")}.`);
    if (f.size > MAX) return setMsg("File is larger than 4 GB.");
    setFile(f);
    setProgress(0);
  };

  const upload = async () => {
    if (!file) return;
    setBusy(true);
    setMsg("");
    setJob(null);
    setProgress(0.01);
    const r = await uploadFile(file, setProgress);
    if (r.ok) setProgress(1);
    finish(r, "source");
  };

  return (
    <section id="upload" data-testid="upload" className="relative z-20 mx-auto max-w-[88rem] px-4 pb-28 pt-8 md:px-10">
      <div className="grid gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <header>
          <p className="t-label mb-3 !text-signal">07 / Upload</p>
          <h2 className="t-h1 text-text">Bring your<br />own stream</h2>
          <p className="mt-4 max-w-md text-sm leading-6 text-mute">
            Paste a YouTube video or livestream replay. FrameDrop reads chat, audio, transcript and crowd, finds the peaks and cuts ranked 9:16 clips.
            {admin ? " Admin mode: processing starts immediately." : " Public requests are queued for review before anything runs."}
          </p>
          <ul className="t-data mt-6 flex flex-col gap-2 text-[11px] text-mute">
            <li><span className="text-signal">01</span> link in</li>
            <li><span className="text-signal">02</span> signals out: chat, audio, text, crowd</li>
            <li><span className="text-signal">03</span> ranked clips with A/B hooks and a why-panel</li>
          </ul>
        </header>

        <div className="flex flex-col gap-5">
          <form onSubmit={submit} noValidate className="lg lg-caustic rim-spin rounded-[24px] p-4 md:p-6" data-testid="link-form">
            <label htmlFor="yt-url" className="t-label mb-3 block !text-text">Stream or video link</label>
            <div className="flex flex-col gap-3 md:flex-row">
              <input
                id="yt-url"
                data-testid="link-input"
                value={url}
                onChange={(e) => { setUrl(e.target.value); setMsg(""); }}
                onBlur={() => setTouched(true)}
                inputMode="url"
                autoComplete="off"
                spellCheck={false}
                placeholder="https://www.youtube.com/watch?v=..."
                aria-invalid={invalid}
                aria-describedby="yt-hint"
                className={`t-data min-h-[52px] flex-1 rounded-2xl border bg-black/70 px-4 text-sm text-text placeholder:text-mute/70 ${invalid ? "border-infra" : parsed ? "border-signal/70" : "border-line"}`}
              />
              <button type="submit" data-testid="link-submit" data-magnetic disabled={busy} className="btn btn-signal min-h-[52px] justify-center disabled:opacity-50">
                {busy ? "Sending..." : admin ? "Process now" : "Request a clip run"}
              </button>
            </div>
            <p id="yt-hint" data-testid="link-hint" className={`t-data mt-3 min-h-[1.25rem] text-[11px] ${invalid ? "text-infra" : parsed ? "text-signal" : "text-mute"}`}>
              {invalid ? "Not a YouTube link. Use youtube.com/watch?v=..., /live/..., /shorts/... or youtu.be/..." : parsed ? `Valid YouTube video ${parsed.id}` : "youtube.com and youtu.be links, public videos and livestream replays"}
            </p>
            {job && (
              <div className="mt-3">
                <Chip job={job.job} kind={job.kind} />
                {job.kind === "source" && <Stages stages={job.job.stages} />}
              </div>
            )}
            {msg && <p role="alert" data-testid="upload-msg" className="t-data mt-3 text-xs text-infra">{msg}</p>}
          </form>

          <div
            data-testid="dropzone"
            onDragOver={(e) => { if (admin) { e.preventDefault(); setDrag(true); } }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); if (admin) pick(e.dataTransfer.files?.[0]); }}
            className={`relative rounded-[24px] border border-dashed p-5 transition-colors md:p-7 ${admin ? (drag ? "border-signal bg-signal/10" : "border-line hover:border-signal/60") : "border-line opacity-70"}`}
          >
            <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
              <div>
                <p className="t-label !text-text">Or drop a file</p>
                <p className="mt-1.5 text-sm text-mute">
                  {admin ? "mp4, mov or mkv, up to 4 GB. Audio, transcript and crowd signals only (no chat)." : "Local file upload is admin only. Share a link above instead."}
                </p>
              </div>
              <div className="flex items-center gap-3">
                <input ref={input} data-testid="file-input" type="file" accept={ACCEPT.join(",")} hidden onChange={(e) => pick(e.target.files?.[0])} />
                <button type="button" disabled={!admin || busy} onClick={() => input.current?.click()} className="btn btn-ghost disabled:opacity-40">Choose file</button>
                {admin && file && <button type="button" data-testid="upload-go" disabled={busy} onClick={upload} className="btn btn-signal disabled:opacity-50">Upload</button>}
              </div>
            </div>
            {file && (
              <div className="mt-4" data-testid="file-info">
                <p className="t-data flex justify-between text-[11px] text-mute"><span className="truncate pr-3">{file.name}</span><span>{(file.size / 1024 ** 2).toFixed(1)} MB</span></p>
                <div className="mt-2 h-[3px] overflow-hidden rounded-full bg-white/10" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)} data-testid="upload-progress">
                  <motion.div className="h-full rounded-full bg-signal shadow-[0_0_10px_#c8ff2e]" animate={{ width: `${progress * 100}%` }} transition={{ ease: "linear", duration: 0.2 }} />
                </div>
                <p className="t-data mt-1.5 text-right text-[10px] text-mute">{Math.round(progress * 100)}%</p>
              </div>
            )}
          </div>
          {admin && <ReviewQueue onTrack={(j) => { setJob({ job: j, kind: "source" }); poll("source", j.id); }} />}
          {!admin && !getAdminToken() && <p className="t-label !text-[9px]">Admin? Open this page with ?admin=1.</p>}
        </div>
      </div>
    </section>
  );
}
