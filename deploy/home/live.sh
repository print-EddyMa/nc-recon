#!/bin/sh
# Run NC Recon from this computer, public at ncrecon.com through Cloudflare (deploy/home/README.md).
#
#   deploy/home/live.sh setup    once: data folder, secrets
#   deploy/home/live.sh start    server + tunnel; publishes with NCR_FORCE_BUILD=1
#   deploy/home/live.sh stop
#   deploy/home/live.sh status
#   deploy/home/live.sh backup   now; also runs by itself every 6 hours while the server is up
set -eu

REPO=$(cd "$(dirname "$0")/../.." && pwd)
LIVE=${NCR_LIVE_DIR:-$HOME/ncrecon-live}
PORT=${NCR_LIVE_PORT:-8100}
PY="$REPO/pipeline/.venv/bin/python"
RUN="$LIVE/run"

load_env() {
  [ -f "$LIVE/.env" ] || { echo "run '$0 setup' first"; exit 1; }
  set -a; . "$LIVE/.env"; set +a
  # the tunnel makes this server public: never without the token and the proxy check
  [ -n "${TERRATRIAGE_TOKEN:-}" ] || { echo "TERRATRIAGE_TOKEN missing in $LIVE/.env"; exit 1; }
  [ -n "${NCR_PROXY_SECRET:-}" ] || { echo "NCR_PROXY_SECRET missing in $LIVE/.env"; exit 1; }
  [ "${NCR_DEV_OPEN:-}" != "1" ] || { echo "NCR_DEV_OPEN=1 must never be public"; exit 1; }
}

# where this server keeps its data; the backup reads the same places
live_paths() {
  export NCR_OPS_REGISTRY="$LIVE/data/ops_registry.yaml" NCR_OPS_OUT="$LIVE/data/output/ops" \
    NCR_OPS_CACHE="$LIVE/data/cache" NCR_JOBS_FILE="$LIVE/data/jobs.json" \
    NCR_LABELS_DIR="$LIVE/data/labels" NCR_TRUTH_DIR="$LIVE/data/truth" NCR_AUDIT_LOG="$LIVE/data/audit.log" \
    NCR_FIELD_DIR="$LIVE/data/field" NCR_COUNT_DIR="$LIVE/data/count" NCR_BASELINE_DIR="$LIVE/data/baseline" \
    NCR_RECOVERY_DIR="$LIVE/data/recovery" NCR_KEYS_FILE="$LIVE/data/keys.json" \
    NCR_CORPUS_DIR="$LIVE/data/corpus" NCR_RAW_DIR="$REPO/pipeline/data/raw"
}

alive() { [ -f "$RUN/$1.pid" ] && kill -0 "$(cat "$RUN/$1.pid")" 2>/dev/null; }

case "${1:-}" in
setup)
  mkdir -p "$LIVE/data/output/ops" "$LIVE/data/labels" "$LIVE/data/truth" "$LIVE/data/cache" \
           "$LIVE/data/field" "$LIVE/data/baseline" "$LIVE/data/recovery" "$LIVE/data/corpus" "$RUN" "$LIVE/site"
  chmod 700 "$LIVE"
  # a copy of the assessments, so this server never shares a data folder with a dev server
  if [ ! -f "$LIVE/data/ops_registry.yaml" ]; then
    cp "$REPO/pipeline/data/ops_registry.yaml" "$LIVE/data/"
    cp -R "$REPO/pipeline/data/output/ops/." "$LIVE/data/output/ops/"
    echo "copied assessments from pipeline/data"
  fi
  if [ ! -f "$LIVE/.env" ]; then
    umask 077
    gen() { "$PY" -c "import secrets; print(secrets.token_urlsafe(32))"; }
    cat > "$LIVE/.env" <<EOF
# NC Recon on this computer. Keep private. The responder token goes into
# the app under Responder access; anyone with it sees building-level data.
TERRATRIAGE_TOKEN=$(gen)
NCR_OWNER_SECRET=$(gen)
NCR_PROXY_SECRET=$(gen)
NCR_CLIENT_IP_HEADER=x-ncr-client-ip
EOF
    echo "wrote $LIVE/.env (secrets; never commit or share it)"
  fi
  ;;
start)
  load_env
  mkdir -p "$RUN"
  if ! alive server; then
    cd "$REPO/pipeline"
    live_paths
    HOST=127.0.0.1 PORT=$PORT \
      nohup "$PY" server.py </dev/null >"$RUN/server.log" 2>&1 &
    echo $! >"$RUN/server.pid"
    cd "$REPO"
    # keep the Mac awake (on power) while the server runs
    nohup caffeinate -s -w "$(cat "$RUN/server.pid")" </dev/null >/dev/null 2>&1 &
    # a backup now and every 6 hours, for as long as this server runs
    nohup "$REPO/deploy/home/live.sh" backups "$(cat "$RUN/server.pid")" </dev/null >"$RUN/backup.log" 2>&1 &
  fi
  i=0; until curl -fs "http://127.0.0.1:$PORT/health" >/dev/null; do
    i=$((i+1)); [ $i -lt 60 ] || { echo "server did not start: $RUN/server.log"; exit 1; }; sleep 1; done
  # Cloudflare (deploy/cloudflare/README.md): a named tunnel run by its token;
  # the ncrecon.com Worker reaches this server through it by a Workers VPC
  # binding, so the server has no public address and the site never changes
  if [ -n "${NCR_TUNNEL_TOKEN:-}" ]; then
    if ! alive tunnel; then
      : >"$RUN/tunnel.log"
      # the token goes by environment, never on the command line (ps would show it)
      TUNNEL_TOKEN="$NCR_TUNNEL_TOKEN" nohup cloudflared tunnel --no-autoupdate run \
        </dev/null >"$RUN/tunnel.log" 2>&1 &
      echo $! >"$RUN/tunnel.pid"
    fi
    i=0; until grep -q "Registered tunnel connection" "$RUN/tunnel.log"; do
      i=$((i+1)); [ $i -lt 60 ] || { echo "tunnel did not connect: $RUN/tunnel.log"; exit 1; }; sleep 1; done
    URL="https://${NCR_SITE_HOST:-ncrecon.com}"
    PREV=$(cat "$RUN/tunnel.url" 2>/dev/null || true)
  # a named tunnel with a public hostname (NCR_TUNNEL_NAME + NCR_API_HOST)
  elif [ -n "${NCR_TUNNEL_NAME:-}" ] && [ -n "${NCR_API_HOST:-}" ]; then
    if ! alive tunnel; then
      : >"$RUN/tunnel.log"
      nohup cloudflared tunnel --no-autoupdate run --url "http://127.0.0.1:$PORT" "$NCR_TUNNEL_NAME" \
        </dev/null >"$RUN/tunnel.log" 2>&1 &
      echo $! >"$RUN/tunnel.pid"
    fi
    URL="https://$NCR_API_HOST"
    i=0; until curl -fs "$URL/health" >/dev/null; do
      i=$((i+1)); [ $i -lt 60 ] || { echo "tunnel did not start: $RUN/tunnel.log"; exit 1; }; sleep 1; done
    PREV=$(cat "$RUN/tunnel.url" 2>/dev/null || true)
  else
    if ! alive tunnel; then
      : >"$RUN/tunnel.log"
      nohup cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" </dev/null >"$RUN/tunnel.log" 2>&1 &
      echo $! >"$RUN/tunnel.pid"
    fi
    i=0; URL=""; until [ -n "$URL" ]; do
      URL=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$RUN/tunnel.log" | head -1 || true)
      i=$((i+1)); [ $i -lt 60 ] || { echo "tunnel did not start: $RUN/tunnel.log"; exit 1; }; sleep 1; done
    PREV=""
  fi
  echo "$URL" >"$RUN/tunnel.url"
  if [ "$URL" = "$PREV" ] && [ -z "${NCR_FORCE_BUILD:-}" ]; then
    echo "live: server :$PORT, tunnel $URL (address unchanged; the published site needs no redeploy)"
    exit 0
  fi
  "$PY" "$REPO/deploy/home/build_front.py" --api "$URL" --out "$LIVE/site" ${NCR_SKIP_BUILD:+--skip-build}
  "$0" publish
  echo "live: server :$PORT, tunnel $URL"
  ;;
publish)
  # the Cloudflare Worker at ncrecon.com (needs 'npx wrangler login' once)
  load_env
  [ -f "$LIVE/site/wrangler.jsonc" ] || { echo "build first: NCR_FORCE_BUILD=1 $0 start"; exit 1; }
  (cd "$LIVE/site" && npx -y wrangler@4 deploy)
  printf %s "$NCR_PROXY_SECRET" | (cd "$LIVE/site" && npx -y wrangler@4 secret put NCR_PROXY_SECRET >/dev/null)
  echo "published ncrecon.com"
  ;;
stop)
  for p in tunnel server; do
    if alive $p; then kill "$(cat "$RUN/$p.pid")" && echo "stopped $p"; fi
    rm -f "$RUN/$p.pid"
  done
  ;;
backup)
  # visits, photos, counts, reports, keys and assessments. NCR_BACKUP_DIR in
  # .env can point at another disk: a copy on this one does not survive this one.
  if [ -f "$LIVE/.env" ]; then set -a; . "$LIVE/.env"; set +a; fi
  B=${NCR_BACKUP_DIR:-$LIVE/backups}
  mkdir -p "$B"; chmod 700 "$B"
  OUT="$B/ncrecon-backup-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
  live_paths
  "$PY" "$REPO/pipeline/scripts/run.py" ops-backup --out "$OUT"
  "$PY" -c 'import sys,tarfile; t=tarfile.open(sys.argv[1]); print("[backup] read back", sum(1 for _ in t), "files")' "$OUT"
  # keep the last 28 (a week); only files this command named
  ls -1t "$B"/ncrecon-backup-*.tar.gz | tail -n +29 | while IFS= read -r f; do rm -f -- "$f"; done
  ;;
backups)
  while kill -0 "$2" 2>/dev/null; do
    "$REPO/deploy/home/live.sh" backup || echo "backup failed $(date -u +%FT%TZ)"
    i=0; while [ $i -lt 360 ] && kill -0 "$2" 2>/dev/null; do sleep 60; i=$((i+1)); done
  done
  ;;
status)
  for p in server tunnel; do if alive $p; then echo "$p: running"; else echo "$p: stopped"; fi; done
  [ -f "$RUN/tunnel.url" ] && echo "tunnel: $(cat "$RUN/tunnel.url")"
  if [ -f "$LIVE/.env" ]; then set -a; . "$LIVE/.env"; set +a; fi
  echo "last backup: $(ls -1t "${NCR_BACKUP_DIR:-$LIVE/backups}"/ncrecon-backup-*.tar.gz 2>/dev/null | head -1 || true)"
  ;;
*)
  echo "usage: $0 setup|start|publish|stop|status"; exit 2
  ;;
esac
