#!/bin/bash
# First-boot bootstrap for CatClaw VyOS Docker container (runs AFTER vyos-router.service).
# Uses native VyOS 1.4/1.5 `vyos.configsession.ConfigSession` so config migration versions
# always match the exact VyOS Rolling build.
set -eu

MARKER="/config/.catclaw-bootstrapped"

# 1. Generate snakeoil TLS cert if absent (required by nginx / VyOS HTTPS API in OCI containers)
if [ ! -s /etc/ssl/certs/ssl-cert-snakeoil.pem ] || [ ! -s /etc/ssl/private/ssl-cert-snakeoil.key ]; then
  mkdir -p /etc/ssl/certs /etc/ssl/private
  openssl req -x509 -nodes -days 3650 -newkey rsa:2048 \
    -subj "/CN=${VYOS_HOSTNAME:-vyos-r1}" \
    -keyout /etc/ssl/private/ssl-cert-snakeoil.key \
    -out /etc/ssl/certs/ssl-cert-snakeoil.pem >/dev/null 2>&1 || true
  chmod 0640 /etc/ssl/private/ssl-cert-snakeoil.key 2>/dev/null || true
  chgrp ssl-cert /etc/ssl/private/ssl-cert-snakeoil.key 2>/dev/null || true
fi

# 2. Ensure SSH privilege separation dir, host keys, and vyos password are set
mkdir -p /run/sshd && chmod 0755 /run/sshd
ssh-keygen -A >/dev/null 2>&1 || true
if [ -n "${VYOS_PASSWORD:-}" ]; then
  echo "vyos:${VYOS_PASSWORD}" | chpasswd 2>/dev/null || true
else
  echo "vyos:vyos" | chpasswd 2>/dev/null || true
fi

# Ensure container hostname resolves locally so sudo never warns
HN="${VYOS_HOSTNAME:-vyos-r1}"
if ! grep -qw "$HN" /etc/hosts 2>/dev/null; then
  echo "127.0.1.1 $HN" >> /etc/hosts 2>/dev/null || true
fi

# 3. Wait for vyos-router.service to finish mounting /opt/vyatta/config/active, then apply CatClaw defaults
if [ ! -f "$MARKER" ]; then
  for _ in $(seq 1 30); do
    if [ -d /opt/vyatta/config/active ] && systemctl is-active --quiet vyos-router.service vyos-configd.service; then
      break
    fi
    sleep 2
  done
  VYOS_HOSTNAME="$HN" \
  VYOS_API_KEY="${VYOS_API_KEY:-catclaw-lab-api-key-change-me}" \
  VYOS_SYSLOG_HOST="${VYOS_SYSLOG_HOST:-}" \
  sg vyattacfg -c 'python3 - << "PYEOF"
import os, time
from vyos.configsession import ConfigSession, ConfigSessionError

hn = os.environ.get("VYOS_HOSTNAME", "vyos-r1")
api_key = os.environ.get("VYOS_API_KEY", "catclaw-lab-api-key-change-me")
syslog_host = os.environ.get("VYOS_SYSLOG_HOST", "").strip()

last_err = None
for _ in range(20):
    try:
        s = ConfigSession(os.getpid())
        s.set(["system", "host-name", hn])
        s.set(["service", "ssh", "port", "22"])
        s.set(["service", "https", "api", "keys", "id", "catclaw", "key", api_key])
        s.set(["service", "https", "api", "rest"])
        s.set(["service", "https", "allow-client", "address", "0.0.0.0/0"])
        s.set(["service", "lldp", "interface", "all"])
        if syslog_host:
            s.set(["system", "syslog", "remote", syslog_host, "facility", "all", "level", "info"])
        s.commit()
        s.save_config("/config/config.boot")
        last_err = None
        break
    except ConfigSessionError as exc:
        last_err = exc
        time.sleep(2)
if last_err is not None:
    raise last_err
PYEOF'
  touch "$MARKER"
fi
