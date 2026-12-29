#!/bin/sh
# Entrypoint for CatClaw-VyOS Edge Border container.
set -eu
DATA="${NETCLAW_EDGE_DATA:-/var/lib/netclaw}"
export NETCLAW_TLS_DIR="$DATA/tls"

# Optional private env file mounted in $DATA/edge.env (env vars already set take precedence)
if [ -f "$DATA/edge.env" ]; then
  chmod 0600 "$DATA/edge.env"
  chown 10001:10001 "$DATA/edge.env" 2>/dev/null || true
  set -a
  . "$DATA/edge.env"
  set +a
fi

mkdir -p "$DATA/tls" "$DATA/audit" "$DATA/changes" "$DATA/events" "$DATA/run/secrets"

if [ ! -s "$NETCLAW_TLS_DIR/fullchain.pem" ] || [ ! -s "$NETCLAW_TLS_DIR/privkey.pem" ]; then
  python3 /usr/local/bin/make_selfsigned.py "$NETCLAW_TLS_DIR" "${NETCLAW_EDGE_HOSTNAME:-catclaw-vyos}"
fi

chmod 0700 "$DATA/tls" "$DATA/audit" "$DATA/run/secrets" 2>/dev/null || true
chown -R 10001:10001 "$DATA" 2>/dev/null || true
chmod 0600 "$NETCLAW_TLS_DIR"/privkey.pem 2>/dev/null || true

exec supervisord -c /etc/catclaw/supervisord.conf
