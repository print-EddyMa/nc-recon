"""Build the public front end for a home-hosted NC Recon (deploy/home/README.md).

    pipeline/.venv/bin/python deploy/home/build_front.py --api https://x.trycloudflare.com --out ~/ncrecon-live/site

Writes <out>/dist (the short home page at /, the web app at /app/, built
same-origin) and <out>/netlify.toml, which proxies the API paths to the server on
this computer through the tunnel and adds the proxy secret header the server
checks (NCR_PROXY_SECRET). netlify.toml sits outside the published folder, so
the secret and the tunnel address are never served.

The app is built the way the Dockerfile builds it, and the same local-only
files the Docker build leaves out (.dockerignore) are left out here: imagery
tiles, building-level GeoJSON, the pitch demo and the intro.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WEB = os.path.join(ROOT, "web")
SITE = os.path.join(ROOT, "site")
sys.path.insert(0, os.path.join(ROOT, "pipeline", "src"))

# every top-level path the API answers on (pipeline/server.py and the /ops routers)
API_PATHS = ("/ops", "/areas", "/assess", "/catalog", "/events", "/feed", "/tiles", "/health")
# local-only material that must never be published (mirrors .dockerignore)
LOCAL_ONLY = ("tiles", "demo", "intro")


def build_app(dist: str, everything: bool = False) -> None:
    """The app at /app/ (built with that base); with `everything` the pitch
    demo and intro are built too, at the site root (/demo.html, /intro.html)."""
    app = os.path.join(dist, "app")
    vite = os.path.join(WEB, "node_modules", ".bin", "vite")
    env = dict(os.environ, VITE_SAME_ORIGIN="1")
    env.pop("VITE_API_URL", None)
    env.pop("VITE_BASE", None)
    shutil.rmtree(dist, ignore_errors=True)
    if everything:
        # NCR_PUBLIC_READ=1: the pitch demo and intro, with their imagery
        subprocess.run([vite, "build", "--config", "vite.demo.config.ts", "--outDir", dist, "--emptyOutDir"],
                       cwd=WEB, env=env, check=True, stdout=subprocess.DEVNULL)
        for name in ("tiles", "data"):          # /tiles is proxied to the server; data belongs to the app
            shutil.rmtree(os.path.join(dist, name), ignore_errors=True)
    subprocess.run([vite, "build", "--outDir", app, "--emptyOutDir"],
                   cwd=WEB, env={**env, "VITE_BASE": "/app/"}, check=True, stdout=subprocess.DEVNULL)
    # /tiles is proxied to the server, so static copies would never be served
    shutil.rmtree(os.path.join(app, "tiles"), ignore_errors=True)
    if everything:
        return
    for name in LOCAL_ONLY:
        shutil.rmtree(os.path.join(app, name), ignore_errors=True)
    data = os.path.join(app, "data")
    for f in os.listdir(data) if os.path.isdir(data) else []:
        if f.endswith(".geojson"):                      # building-level calls stay private
            os.remove(os.path.join(data, f))


def add_home(dist: str) -> None:
    """The home page (web/home/) at /, with its pictures, fonts and mark."""
    web = os.path.join(dist, "assets", "web")
    os.makedirs(os.path.join(web, "fonts"), exist_ok=True)
    vite = os.path.join(WEB, "node_modules", ".bin", "vite")
    subprocess.run([vite, "build", "--config", "vite.home.config.ts", "--outDir", dist],
                   cwd=WEB, check=True, stdout=subprocess.DEVNULL)
    shutil.copy(os.path.join(SITE, "logo.svg"), dist)
    # search engines: crawl rules (the API paths stay out) and the page list
    for f in ("robots.txt", "sitemap.xml"):
        shutil.copy(os.path.join(SITE, f), dist)
    # the demo video page (/video/): its mp4 is built locally and git-ignored
    vid = os.path.join(SITE, "video")
    if os.path.isdir(vid):
        shutil.copytree(vid, os.path.join(dist, "video"), dirs_exist_ok=True)
    # the looping app clips on the home page's Before / During / After cards
    # and the pictures of its drawings (site/assets/home_art.py)
    for d in ("clips", "home"):
        shutil.copytree(os.path.join(SITE, "assets", "web", d), os.path.join(web, d), dirs_exist_ok=True)
    for f in ("dem.json", "post.webp", "chip_pre.jpg", "chip_post.jpg",
              "fonts/source-serif-4-latin-opsz-normal.woff2", "fonts/OFL-SourceSerif4.txt", "fonts/archivo-latin-standard-normal.woff2",
              "fonts/ibm-plex-mono-latin-500-normal.woff2", "fonts/OFL-Archivo.txt", "fonts/OFL-IBM-Plex-Mono.txt"):
        shutil.copy(os.path.join(SITE, "assets", "web", f), os.path.join(web, f))
    og = os.path.join(WEB, "public", "og-image.png")
    if os.path.exists(og):
        shutil.copy(og, dist)


def write_headers(dist: str) -> None:
    from terratriage.ops import guard

    h = guard.security_headers(os.path.join(dist, "app"))
    csp = h.pop("Content-Security-Policy")
    lines = ["/*"] + [f"  {k}: {v}" for k, v in h.items()]
    # the app's strict policy goes on the app document
    for path in ("/app/", "/app/index.html"):
        lines += [path, f"  Content-Security-Policy: {csp}"]
    # the home page and the video page run only their own inline scripts (by
    # hash) and load only this site, plus Bing's news thumbnails on the home page
    for folder, paths in ((dist, ("/", "/index.html")), (os.path.join(dist, "video"), ("/video/", "/video/index.html"))):
        if not os.path.exists(os.path.join(folder, "index.html")):
            continue
        hashes = " ".join(guard.inline_script_hashes(folder))
        # Cloudflare Web Analytics, which Cloudflare adds to pages itself, may run on these two only
        page = ("default-src 'self'; script-src 'self' https://static.cloudflareinsights.com " + hashes + "; style-src 'self' 'unsafe-inline'; "
                "font-src 'self'; img-src 'self' data:" + (" https://www.bing.com" if folder == dist else "") +
                "; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
                "form-action 'self'; object-src 'none'; upgrade-insecure-requests")
        for path in paths:
            lines += [path, f"  Content-Security-Policy: {page}"]
    with open(os.path.join(dist, "_headers"), "w") as fh:
        fh.write("\n".join(lines) + "\n")


def write_netlify_toml(out: str, api: str, secret: str) -> None:
    api = api.rstrip("/")
    rules = []
    for p in API_PATHS:
        for frm, to in ((p, f"{api}{p}"), (f"{p}/*", f"{api}{p}/:splat")):
            rules.append(f'[[redirects]]\n  from = "{frm}"\n  to = "{to}"\n  status = 200\n  force = true\n'
                         f'  headers = {{X-Ncr-Proxy = "{secret}"}}\n')
    # the old launch page and the app's old address
    rules.append('[[redirects]]\n  from = "/about/*"\n  to = "/"\n  status = 301\n')
    rules.append('[[redirects]]\n  from = "/about"\n  to = "/"\n  status = 301\n')
    toml = '[build]\n  publish = "dist"\n  command = ""\n\n' + "\n".join(rules)
    path = os.path.join(out, "netlify.toml")
    with open(path, "w") as fh:
        fh.write(toml)
    os.chmod(path, 0o600)


def write_wrangler(out: str, api: str) -> None:
    """Cloudflare: <out>/wrangler.jsonc for the Worker (deploy/cloudflare/worker.js)
    that serves dist at ncrecon.com and passes API paths to `api`. The proxy
    secret is a Worker secret (wrangler secret put), never written here."""
    import json

    cfg = {
        "name": os.environ.get("NCR_WORKER_NAME", "ncrecon"),
        "main": os.path.join(ROOT, "deploy", "cloudflare", "worker.js"),
        "compatibility_date": "2026-12-01",
        "workers_dev": False,
        "routes": [{"pattern": d, "custom_domain": True}
                   for d in os.environ.get("NCR_SITE_DOMAINS", "ncrecon.com,www.ncrecon.com").split(",") if d],
        # every request goes through the Worker: www redirect, API proxy, then assets
        "assets": {"directory": "./dist", "binding": "ASSETS", "run_worker_first": True},
        "vars": {"NCR_API_ORIGIN": api.rstrip("/")},
        "observability": {"enabled": True},
    }
    # Workers VPC: the server is reached through the tunnel with no public address
    vpc = os.environ.get("NCR_VPC_SERVICE_ID", "").strip()
    if vpc:
        port = os.environ.get("NCR_LIVE_PORT", "8100")
        cfg["vpc_services"] = [{"binding": "API", "service_id": vpc}]
        cfg["vars"] = {"NCR_VPC_ORIGIN": f"http://127.0.0.1:{port}"}
    with open(os.path.join(out, "wrangler.jsonc"), "w") as fh:
        json.dump(cfg, fh, indent=2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True, help="public tunnel URL of the server on this computer")
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip-build", action="store_true", help="reuse <out>/dist; only rewrite the host config")
    ap.add_argument("--target", choices=("cloudflare", "netlify"), default=os.environ.get("NCR_FRONT_TARGET", "cloudflare"),
                    help="cloudflare: wrangler.jsonc for the Worker; netlify: netlify.toml")
    a = ap.parse_args()
    secret = os.environ.get("NCR_PROXY_SECRET", "").strip()
    if not secret:
        sys.exit("NCR_PROXY_SECRET is not set: refusing to publish a proxy the server would not check")
    out = os.path.expanduser(a.out)
    dist = os.path.join(out, "dist")
    os.makedirs(out, exist_ok=True)
    everything = os.environ.get("NCR_PUBLIC_READ", "").strip() == "1"
    if not a.skip_build or not os.path.isdir(dist):
        build_app(dist, everything)
        add_home(dist)
        write_headers(dist)
    if a.target == "netlify":
        write_netlify_toml(out, a.api, secret)
    else:
        write_wrangler(out, a.api)
        nt = os.path.join(out, "netlify.toml")
        if os.path.exists(nt):
            os.remove(nt)
    leaks = [os.path.join(r, f) for r, _, fs in os.walk(dist) for f in fs if f.endswith(".geojson")
             and os.path.basename(r) == "data"]
    if leaks and not everything:
        sys.exit(f"building-level files would be published: {leaks}")
    print(f"front end ready in {out} (API {a.api})")


if __name__ == "__main__":
    main()
