# NC Recon on Cloudflare

https://ncrecon.com runs on Cloudflare: the domain, DNS, the website and the
private way in to the NC Recon server on the host computer.

```
visitor -> ncrecon.com (Cloudflare Worker) -> Workers VPC -> tunnel "ncrecon" -> server on the host (127.0.0.1:8100)
           home page, app at /app/,           binding API    (cloudflared,       token, rate limits, audit
           API paths passed on                               outbound only)
```

- `worker.js` serves the built front end (static assets) and passes the API
  paths (`/ops`, `/areas`, `/assess`, `/catalog`, `/events`, `/feed`, `/tiles`,
  `/health`) to the server through the `API` binding, a Workers VPC service
  that points at `127.0.0.1:8100` through the tunnel. `www.ncrecon.com`
  redirects to `ncrecon.com`.
- The server has no public address. The Worker still adds the proxy secret
  (`X-Ncr-Proxy`) and the visitor's address (`X-Ncr-Client-Ip`), which the
  server checks and rate-limits on.
- The front end stays up when the host computer is off; the app then says the
  server is unreachable.

## One-time setup (done 2026-12-08)

```sh
npx wrangler login
npx wrangler tunnel create ncrecon
npx wrangler vpc service create ncrecon-api --type http --tunnel-id <tunnel id> --ipv4 127.0.0.1 --http-port 8100
```

`~/ncrecon-live/.env` then holds, besides the server secrets:

```
NCR_TUNNEL_TOKEN=<the tunnel's run token>      # secret: never commit or print it
NCR_VPC_SERVICE_ID=<the VPC service id>
NCR_CLIENT_IP_HEADER=x-ncr-client-ip
```

The Worker's copy of the proxy secret is a Worker secret
(`wrangler secret put NCR_PROXY_SECRET`), never written to a published file.

## Running it

```sh
deploy/home/live.sh start      # server + tunnel; the site address never changes, so no redeploy
deploy/home/live.sh status
deploy/home/live.sh stop
NCR_FORCE_BUILD=1 deploy/home/live.sh start   # after a front-end change: rebuild and publish
deploy/home/live.sh publish                   # publish the current build again
```

`build_front.py` writes `~/ncrecon-live/site/wrangler.jsonc` beside the built
`dist`; `publish` runs `wrangler deploy` from there.
