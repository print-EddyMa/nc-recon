# NC Recon from this computer

https://ncrecon.com is a Cloudflare Worker that serves the home page and the
app (`/app/`) and passes every data request to the NC Recon server on this
computer through a private tunnel. The Worker, tunnel and one-time setup are in
[`deploy/cloudflare/README.md`](../cloudflare/README.md).

The site works only while this computer is on, awake and online. When it is
off, the front end still loads, and the app says the assessment service is
unreachable.

## Commands

```sh
deploy/home/live.sh setup    # once: ~/ncrecon-live with a copy of the assessments and new secrets
deploy/home/live.sh start    # server + tunnel + front end
deploy/home/live.sh status
deploy/home/live.sh backup   # now; also runs by itself every 6 hours while the server is up
deploy/home/live.sh stop
```

Backups go to `~/ncrecon-live/backups` and the last 28 are kept. They are on the same
disk as the data. Set `NCR_BACKUP_DIR` in `~/ncrecon-live/.env` to a folder on another
disk so that losing this computer does not lose the visits.

`~/ncrecon-live/.env` holds the secrets. Never commit it or share it:

- `TERRATRIAGE_TOKEN`: the responder token. Paste it into the app under
  Responder access to see building-level data. Anyone with it sees
  building-level data.
- `NCR_OWNER_SECRET`: signs owner-record links.
- `NCR_PROXY_SECRET`: the Worker adds it to every request it passes through. The
  server refuses any request without it, so nobody can use the tunnel address to
  get around the site.

The start script refuses to run without the token and the proxy secret, or with
`NCR_DEV_OPEN=1`.

## Data

This server uses its own copy of the assessments in `~/ncrecon-live/data`. It
never shares a data folder with a development server. It reads raw imagery from
`pipeline/data/raw`. To publish a newer assessment, copy its files from
`pipeline/data/output/ops` into `~/ncrecon-live/data/output/ops`, or run the
assessment through the live site.

## Publishing a change

```sh
deploy/home/live.sh stop
NCR_FORCE_BUILD=1 deploy/home/live.sh start    # builds the front end, starts the server, publishes
```

`build_front.py` builds the app the way the Dockerfile does and leaves out the
same local-only files (imagery tiles, building-level GeoJSON, the pitch demo
and the intro). For an always-on host, see `docs/ops/DEPLOYMENT.md`.
