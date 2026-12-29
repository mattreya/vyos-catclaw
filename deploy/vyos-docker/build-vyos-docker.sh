#!/usr/bin/env bash
# Build an official VyOS Rolling OCI/Docker image (`catclaw/vyos:rolling`) from a VyOS Rolling ISO.
#
# Usage:
#   deploy/vyos-docker/build-vyos-docker.sh                      # fetches latest official VyOS rolling ISO from GitHub
#   deploy/vyos-docker/build-vyos-docker.sh --iso /path/to.iso   # uses a local VyOS ISO
#   deploy/vyos-docker/build-vyos-docker.sh --tag catclaw/vyos:rolling
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HERE="$ROOT/deploy/vyos-docker"
CACHE_DIR="$ROOT/.cache/vyos"
TAG="catclaw/vyos:rolling"
ISO_PATH=""

while [ $# -gt 0 ]; do
  case "$1" in
    --iso) ISO_PATH="${2:-}"; shift ;;
    --tag) TAG="${2:-}"; shift ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

mkdir -p "$CACHE_DIR"

if [ -z "$ISO_PATH" ]; then
  echo "==> Querying latest official VyOS rolling nightly release (vyos/vyos-nightly-build)..."
  RELEASE_JSON="$(curl -fsSL -H 'Accept: application/vnd.github+json' https://api.github.com/repos/vyos/vyos-nightly-build/releases/latest)"
  ISO_URL="$(printf '%s' "$RELEASE_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin); assets=[a["browser_download_url"] for a in d.get("assets",[]) if a["name"].endswith(".iso") and ("amd64" in a["name"] or "generic" in a["name"])]; print(assets[0] if assets else next((a["browser_download_url"] for a in d.get("assets",[]) if a["name"].endswith(".iso")), ""))')"
  if [ -z "$ISO_URL" ]; then
    echo "ERROR: Could not locate an amd64 ISO asset in vyos/vyos-nightly-build latest release." >&2
    exit 1
  fi
  ISO_NAME="$(basename "$ISO_URL")"
  ISO_PATH="$CACHE_DIR/$ISO_NAME"
  if [ -f "$ISO_PATH" ]; then
    echo "==> Using cached ISO: $ISO_PATH"
  else
    echo "==> Downloading official VyOS rolling ISO: $ISO_NAME"
    curl -fL --progress-bar -o "${ISO_PATH}.part" "$ISO_URL"
    mv "${ISO_PATH}.part" "$ISO_PATH"
  fi
fi

if [ ! -f "$ISO_PATH" ]; then
  echo "ERROR: ISO not found at $ISO_PATH" >&2
  exit 1
fi

ISO_ABS="$(cd "$(dirname "$ISO_PATH")" && pwd)/$(basename "$ISO_PATH")"
ISO_FILE="$(basename "$ISO_ABS")"
ISO_DIR="$(dirname "$ISO_ABS")"

echo "==> Extracting rootfs from $ISO_FILE and converting to OCI tarball (inside containerized Debian extractor)..."
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

# Use a Debian container with xorriso + squashfs-tools so the host needs zero extra packages or root mounts
docker run --rm \
  -v "$ISO_DIR:/iso:ro" \
  -v "$WORK_DIR:/work" \
  -v "$HERE:/catclaw-assets:ro" \
  debian:bookworm-slim \
  bash -euo pipefail -c '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends xorriso squashfs-tools tar ca-certificates >/dev/null

    echo "  -> Extracting live/filesystem.squashfs from ISO..."
    xorriso -osirrox on -indev "/iso/'"$ISO_FILE"'" -extract /live/filesystem.squashfs /work/filesystem.squashfs 2>/dev/null

    echo "  -> Unpacking squashfs root filesystem..."
    unsquashfs -d /work/rootfs /work/filesystem.squashfs >/dev/null
    rm -f /work/filesystem.squashfs

    echo "  -> Applying VyOS container/OCI cleanups..."
    # Strip kernel, initrd, and hardware firmware (matches official vyos-build iso-to-oci)
    rm -rf /work/rootfs/boot/* /work/rootfs/lib/firmware/* /work/rootfs/usr/lib/firmware/* || true
    # Disable units that hang or fail inside Docker / GNS3 containers (keep console-getty for GNS3 telnet console!)
    for unit in \
      systemd-udevd.service systemd-udev-trigger.service systemd-udevd-kernel.socket systemd-udevd-control.socket \
      getty@tty1.service serial-getty@ttyS0.service \
      auditd.service ModemManager.service systemd-timesyncd.service systemd-resolved.service \
      cloud-init.service cloud-init-local.service cloud-config.service cloud-final.service \
      systemd-remount-fs.service systemd-modules-load.service kdump-tools.service; do
      ln -sf /dev/null "/work/rootfs/etc/systemd/system/${unit}" 2>/dev/null || true
    done
    mkdir -p /work/rootfs/etc/systemd/system/getty.target.wants
    ln -sf /lib/systemd/system/console-getty.service /work/rootfs/etc/systemd/system/getty.target.wants/console-getty.service

    # Make sure /config and CatClaw bootstrap files are installed
    mkdir -p /work/rootfs/opt/catclaw /work/rootfs/config /work/rootfs/usr/local/sbin /work/rootfs/etc/systemd/system/multi-user.target.wants
    cp /catclaw-assets/config.boot.default /work/rootfs/opt/catclaw/config.boot.default
    cp /catclaw-assets/catclaw-vyos-bootstrap.sh /work/rootfs/usr/local/sbin/catclaw-vyos-bootstrap.sh
    chmod 0755 /work/rootfs/usr/local/sbin/catclaw-vyos-bootstrap.sh
    cp /catclaw-assets/catclaw-vyos-bootstrap.service /work/rootfs/etc/systemd/system/catclaw-vyos-bootstrap.service
    ln -sf /etc/systemd/system/catclaw-vyos-bootstrap.service /work/rootfs/etc/systemd/system/multi-user.target.wants/catclaw-vyos-bootstrap.service

    # Note: VyOS manages sshd natively via `set service ssh` (committed by catclaw-vyos-bootstrap.service)

    # Mark container environment for systemd
    echo "docker" > /work/rootfs/etc/debian_chroot || true

    echo "  -> Packaging rootfs.tar..."
    tar -C /work/rootfs -cf /work/vyos-rootfs.tar .
    rm -rf /work/rootfs
  '

echo "==> Importing rootfs into Docker image: $TAG"
docker import \
  --change 'ENV container=docker' \
  --change 'STOPSIGNAL SIGRTMIN+3' \
  --change 'EXPOSE 22/tcp 443/tcp 179/tcp' \
  --change 'VOLUME ["/config"]' \
  --change 'CMD ["/sbin/init"]' \
  "$WORK_DIR/vyos-rootfs.tar" "$TAG"

echo "==> Done! Built Docker image: $TAG"
docker images "$TAG"
