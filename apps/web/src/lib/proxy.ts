// Single-origin proxy to the FastAPI backend with a strict method+path allowlist.
// The public tunnel exposes ONLY these routes; POST /sources and /signals are never forwarded.
const BACKEND = (process.env.BACKEND_URL || "http://localhost:8000").replace(/\/+$/, "");

const ID = "[A-Za-z0-9_\\-]+";
const RULES: Array<{ methods: string[]; re: RegExp }> = [
  { methods: ["GET"], re: new RegExp(`^/api/v1/clips/?$`) },
  { methods: ["GET"], re: new RegExp(`^/api/v1/clips/${ID}/?$`) },
  { methods: ["GET"], re: new RegExp(`^/api/v1/clips/${ID}/download/?$`) },
  { methods: ["PATCH"], re: new RegExp(`^/api/v1/clips/${ID}/tags/?$`) },
  { methods: ["POST"], re: new RegExp(`^/api/v1/clips/${ID}/metrics/?$`) },
  { methods: ["POST"], re: new RegExp(`^/api/v1/optimizer/run/?$`) },
  { methods: ["GET", "HEAD"], re: /^\/api\/v1\/files\/[A-Za-z0-9_\-./]+$/ },
  { methods: ["GET"], re: /^\/health\/?$/ },
  { methods: ["GET"], re: new RegExp(`^/api/v1/moments/${ID}/analysis/?$`) },
  // TikTok: status and callback are public; auth and tiktok-draft are listed in ADMIN_RULES (token required).
  { methods: ["GET"], re: /^\/api\/v1\/tiktok\/(status|callback)\/?$/ },
  // public link submissions (queued for review). JSON only and tiny: enforced in proxy().
  { methods: ["POST"], re: /^\/api\/v1\/submissions\/?$/ },
  { methods: ["GET"], re: new RegExp(`^/api/v1/submissions/${ID}/?$`) },
];
const ADMIN_RULES: Array<{ methods: string[]; re: RegExp }> = [
  { methods: ["GET"], re: /^\/api\/v1\/tiktok\/auth\/?$/ },
  { methods: ["POST"], re: new RegExp(`^/api/v1/clips/${ID}/tiktok-draft/?$`) },
  // ingestion is admin-only. /signals is never listed, so it stays blocked.
  { methods: ["GET"], re: /^\/api\/v1\/submissions\/?$/ },
  { methods: ["POST"], re: new RegExp(`^/api/v1/submissions/${ID}/(approve|reject)/?$`) },
  { methods: ["POST"], re: /^\/api\/v1\/sources\/?$/ },
  { methods: ["POST"], re: /^\/api\/v1\/sources\/upload\/?$/ },
  { methods: ["GET"], re: new RegExp(`^/api/v1/sources/${ID}/?$`) },
];
const MAX_UPLOAD = 4 * 1024 ** 3; // 4 GiB
const MAX_SUBMISSION_BODY = 4096;

/** `hasToken` = request carries a non-empty X-Admin-Token header or ?token= query. The backend still validates it. */
export function isAllowed(method: string, path: string, hasToken = false): boolean {
  if (path.includes("..")) return false;
  if (RULES.some((r) => r.methods.includes(method) && r.re.test(path))) return true;
  return hasToken && ADMIN_RULES.some((r) => r.methods.includes(method) && r.re.test(path));
}

const PASS_REQ = ["x-admin-token", "cf-connecting-ip", "x-forwarded-for", "range", "content-type", "accept", "if-none-match", "if-modified-since", "if-range"];
const PASS_RES = [
  "content-type",
  "content-length",
  "content-range",
  "accept-ranges",
  "content-disposition",
  "etag",
  "last-modified",
  "cache-control",
  "location",
  "retry-after",
];

const ORIGINS = [BACKEND, "http://localhost:8000", "http://127.0.0.1:8000"];

export function rewriteMediaUrls(text: string): string {
  let out = text;
  for (const o of ORIGINS) out = out.split(o + "/api/v1/files/").join("/api/v1/files/");
  return out;
}

function forbidden(method: string, path: string) {
  return Response.json(
    { error: { code: "forbidden", message: `${method} ${path} is not exposed by this proxy` } },
    { status: 403 },
  );
}

export async function proxy(req: Request, path: string): Promise<Response> {
  const method = req.method.toUpperCase();
  const url = new URL(req.url);
  const hasToken = !!(req.headers.get("x-admin-token") || url.searchParams.get("token"));
  if (!isAllowed(method, path, hasToken)) return forbidden(method, path);

  const target = BACKEND + path + url.search;
  const headers = new Headers();
  for (const h of PASS_REQ) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  // keep per-client rate limiting meaningful behind the tunnel: pass the visitor IP through
  const fwd = req.headers.get("cf-connecting-ip") || req.headers.get("x-forwarded-for");
  if (fwd) { headers.set("cf-connecting-ip", fwd.split(",")[0].trim()); headers.set("x-forwarded-for", fwd); }
  const init: RequestInit & { duplex?: string } = { method, headers, redirect: "manual", cache: "no-store" };
  if (method === "POST" && /^\/api\/v1\/sources\/upload\/?$/.test(path)) {
    // large multipart: stream it through untouched, never buffer in memory
    const len = Number(req.headers.get("content-length") || 0);
    if (!len || len > MAX_UPLOAD) {
      return Response.json({ error: { code: "payload_too_large", message: "Upload must declare a size up to 4 GB" } }, { status: 413 });
    }
    headers.set("content-length", String(len));
    init.body = req.body;
    init.duplex = "half";
  } else if (method === "POST" && /^\/api\/v1\/submissions\/?$/.test(path)) {
    if (!(req.headers.get("content-type") || "").includes("application/json"))
      return Response.json({ error: { code: "unsupported_media_type", message: "JSON only" } }, { status: 415 });
    const body = await req.text();
    if (body.length > MAX_SUBMISSION_BODY)
      return Response.json({ error: { code: "payload_too_large", message: "Body too large" } }, { status: 413 });
    init.body = body;
  } else if (method === "POST" || method === "PATCH") {
    init.body = await req.text();
  }

  let up: Response;
  try {
    up = await fetch(target, init);
  } catch {
    return Response.json(
      { error: { code: "backend_unreachable", message: "API backend is unreachable" } },
      { status: 502 },
    );
  }

  const out = new Headers();
  for (const h of PASS_RES) {
    const v = up.headers.get(h);
    if (v) out.set(h, v);
  }
  const ct = up.headers.get("content-type") || "";
  if (ct.includes("application/json") && method !== "HEAD") {
    const body = rewriteMediaUrls(await up.text());
    out.delete("content-length");
    out.set("cache-control", "no-store");
    return new Response(body, { status: up.status, headers: out });
  }
  // Stream media/binary bodies untouched (Range/206 supported by backend).
  return new Response(method === "HEAD" ? null : up.body, { status: up.status, headers: out });
}
