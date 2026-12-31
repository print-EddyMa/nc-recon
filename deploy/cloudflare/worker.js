// NC Recon on Cloudflare (deploy/cloudflare/README.md).
//
// ncrecon.com is this Worker: it serves the built front end (static assets:
// the home page at /, the app at /app/) and passes every API path to the NC
// Recon server on the host computer. The server is reached through a Cloudflare
// tunnel by a Workers VPC binding (API), so it has no public address at all;
// NCR_API_ORIGIN (a public tunnel hostname) is the fallback when there is no
// binding. It adds the proxy secret the server checks, so nobody can
// use the tunnel address to get around the site, and the visitor's address for
// the server's rate limits. The front end stays up when the server is off.

const API_PATHS = ["/ops", "/areas", "/assess", "/catalog", "/events", "/feed", "/tiles", "/health"];
const CANONICAL = "ncrecon.com";

const isApi = (path) => API_PATHS.some((p) => path === p || path.startsWith(p + "/"));

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // one address per page, or search engines file the others as duplicates:
    // http and www go to https://ncrecon.com in a single permanent step
    const ours = url.hostname === CANONICAL || url.hostname === "www." + CANONICAL;
    if (ours && (url.protocol === "http:" || url.hostname !== CANONICAL)) {
      url.protocol = "https:";
      url.hostname = CANONICAL;
      const reading = request.method === "GET" || request.method === "HEAD";
      return Response.redirect(url.toString(), reading ? 301 : 308);
    }
    if (isApi(url.pathname)) return proxy(request, url, env);
    if (url.pathname === "/about" || url.pathname.startsWith("/about/")) {
      return Response.redirect(new URL("/", url).toString(), 301);
    }
    const res = await env.ASSETS.fetch(request);
    // /app to /app/, /index.html to /: the asset server calls these temporary
    if (res.status === 307 && res.headers.get("location")) {
      const to = new URL(res.headers.get("location"), url);
      to.search = url.search;
      return Response.redirect(to.toString(), 301);
    }
    if (url.pathname.endsWith(".mp4")) return part(request, res, (env.NCR_FILMS || {})[url.pathname]);
    if (!/^\/(app\/assets|assets\/home)\//.test(url.pathname)) return res;
    // built files carry a hash in their name, so a browser may keep them for
    // good; a miss (seconds after publishing) must never be remembered. A rule
    // in _headers cannot tell the two apart.
    const out = new Response(res.body, res);
    if (res.ok || res.status === 304) out.headers.set("cache-control", "public, max-age=31536000, immutable");
    else out.headers.set("cache-control", "no-store");
    return out;
  },
};

// iPhones ask for a film in pieces and will not play one from a server that
// always sends the whole file, which is what the asset server does.
function part(request, res, known) {
  const size = Number(known || res.headers.get("content-length"));   // the build writes the sizes down
  if (res.status !== 200 || !size) return res;
  const headers = new Headers(res.headers);
  headers.set("accept-ranges", "bytes");
  const m = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get("range") || "");
  const same = request.headers.get("if-range");   // "the rest, if it is still the same file"
  if (request.method !== "GET" || !res.body || !m || (!m[1] && !m[2]) || (same && same !== res.headers.get("etag"))) {
    return new Response(res.body, { status: 200, headers });
  }
  const from = m[1] ? Number(m[1]) : Math.max(0, size - Number(m[2]));
  const to = m[1] && m[2] ? Math.min(Number(m[2]), size - 1) : size - 1;
  if (from >= size || from > to) {
    res.body.cancel();
    return new Response(null, { status: 416, headers: { "content-range": `bytes */${size}` } });
  }
  headers.set("content-range", `bytes ${from}-${to}/${size}`);
  headers.set("content-length", String(to - from + 1));
  const reader = res.body.getReader();
  let at = 0;
  const body = new ReadableStream({
    async pull(out) {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) return out.close();
        const a = Math.max(0, from - at), b = Math.min(value.length, to + 1 - at);
        at += value.length;
        if (b > a) out.enqueue(value.subarray(a, b));
        if (at > to) {
          out.close();
          return reader.cancel();
        }
        if (b > a) return;
      }
    },
    cancel: (why) => reader.cancel(why),
  });
  if (typeof FixedLengthStream === "undefined") return new Response(body, { status: 206, headers });
  // Cloudflare drops a content-length it cannot be sure of; this stream is sure of it
  const sized = new FixedLengthStream(to - from + 1);
  body.pipeTo(sized.writable).catch(() => {});   // the visitor may leave halfway
  return new Response(sized.readable, { status: 206, headers });
}

const METHODS = new Set(["GET", "HEAD", "POST", "DELETE", "OPTIONS"]);
const MAX_BODY = 17 * 1024 * 1024;   // one photo; the server checks again

async function proxy(request, url, env) {
  if (!METHODS.has(request.method)) return json(405, "That is not something this service does.");
  const reading = request.method === "GET" || request.method === "HEAD";
  if (!reading) {
    // changes come from this site's own pages: another site cannot make a
    // visitor's browser file reports or start runs here
    const origin = request.headers.get("origin");
    if (origin && origin !== url.origin) return json(403, "Changes can only be made from " + CANONICAL + ".");
    if (request.headers.get("sec-fetch-site") === "cross-site") return json(403, "Changes can only be made from " + CANONICAL + ".");
    if (Number(request.headers.get("content-length") || 0) > MAX_BODY) return json(413, "The upload is too large.");
  }
  if (!env.NCR_PROXY_SECRET || (!env.API && !env.NCR_API_ORIGIN)) {
    return json(503, "The NC Recon server is not connected yet.");
  }
  const headers = new Headers(request.headers);
  headers.set("X-Ncr-Proxy", env.NCR_PROXY_SECRET);
  // overwritten here, so a visitor cannot pick their own rate-limit identity
  headers.set("X-Ncr-Client-Ip", request.headers.get("cf-connecting-ip") || "");
  const body = reading ? undefined : request.body;
  try {
    const init = { method: request.method, headers, body, redirect: "manual" };
    if (env.API) return await env.API.fetch(new URL(url.pathname + url.search, env.NCR_VPC_ORIGIN), init);
    return await fetch(new URL(url.pathname + url.search, env.NCR_API_ORIGIN), init);
  } catch {
    return json(502, "The NC Recon server is unreachable. The computer that runs it may be off.");
  }
}

function json(status, detail) {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff" },
  });
}
