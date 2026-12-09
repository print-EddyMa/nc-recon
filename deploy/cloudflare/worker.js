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
    if (url.hostname === "www." + CANONICAL) {
      url.hostname = CANONICAL;
      return Response.redirect(url.toString(), 301);
    }
    if (isApi(url.pathname)) return proxy(request, url, env);
    if (url.pathname === "/about" || url.pathname.startsWith("/about/")) {
      return Response.redirect(new URL("/", url).toString(), 301);
    }
    return env.ASSETS.fetch(request);
  },
};

async function proxy(request, url, env) {
  if (!env.NCR_PROXY_SECRET || (!env.API && !env.NCR_API_ORIGIN)) {
    return json(503, "The NC Recon server is not connected yet.");
  }
  const headers = new Headers(request.headers);
  headers.set("X-Ncr-Proxy", env.NCR_PROXY_SECRET);
  // overwritten here, so a visitor cannot pick their own rate-limit identity
  headers.set("X-Ncr-Client-Ip", request.headers.get("cf-connecting-ip") || "");
  const body = request.method === "GET" || request.method === "HEAD" ? undefined : request.body;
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
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
