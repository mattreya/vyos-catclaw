#!/usr/bin/env bash
# Build the CatClaw-VyOS Edge Border Docker image (`catclaw/vyos-edge:latest`).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TAG="${1:-catclaw/vyos-edge:latest}"
docker build -f "$ROOT/deploy/vyos-edge/Dockerfile" -t "$TAG" "$ROOT"
echo "Built: $TAG"
