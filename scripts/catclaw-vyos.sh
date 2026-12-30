#!/usr/bin/env bash
# Convenience launcher for CatClaw-VyOS Docker lab & tests.
# Usage:
#   scripts/catclaw-vyos.sh build [--iso /path/to/vyos.iso]
#   scripts/catclaw-vyos.sh start-gns3  # start catclaw-edge using .env against your GNS3 VyOS router
#   scripts/catclaw-vyos.sh up          # start full local docker-compose lab (vyos-r1 + catclaw-edge)
#   scripts/catclaw-vyos.sh down
#   scripts/catclaw-vyos.sh test
#   scripts/catclaw-vyos.sh live-test
#   scripts/catclaw-vyos.sh cli         # open VyOS CLI inside vyos-r1 container
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

cmd="${1:-help}"
shift || true

case "$cmd" in
  build)
    "$ROOT/deploy/vyos-docker/build-vyos-docker.sh" "$@"
    "$ROOT/deploy/vyos-edge/build.sh"
    ;;
  start-gns3)
    if [ ! -f "$ROOT/.env" ]; then
      echo "Missing $ROOT/.env — copy .env.example to .env first." >&2
      exit 1
    fi
    chmod 600 "$ROOT/.env"
    docker rm -f catclaw-edge 2>/dev/null || true
    docker run -d --name catclaw-edge --restart unless-stopped \
      --add-host=host.docker.internal:host-gateway \
      --env-file "$ROOT/.env" \
      -p 8443:8443 -p 8765:8765 -p 8766:8766 \
      catclaw/vyos-edge:latest
    echo "CatClaw-VyOS Edge started -> https://127.0.0.1:8443/ (login: vyos / vyos)"
    echo "MCP servers -> vyos-edge: http://127.0.0.1:8765/mcp | CCNP_MCP: http://127.0.0.1:8766/mcp"
    ;;
  up)
    docker compose up -d
    echo "Dashboard: https://127.0.0.1:8443/edge (login: vyos / vyos)"
    echo "VyOS SSH:  ssh -p 2222 vyos@127.0.0.1"
    ;;
  down)
    docker compose down
    ;;
  test)
    python3 -m unittest discover -s tests/vyos_edge -v
    ;;
  live-test)
    python3 tests/vyos_edge/live_smoke_test.py
    ;;
  cli)
    docker exec -it catclaw-vyos-r1 su - vyos
    ;;
  *)
    sed -n '2,9p' "$0"
    ;;
esac
