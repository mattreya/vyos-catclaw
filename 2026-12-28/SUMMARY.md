# CatClaw-VyOS Build & Port Summary — 2026-12-28

## Overview

Ported **NetClaw `v2.21.2`** (specifically its **CatClaw Edge Border** architecture originally built for Cisco Catalyst 9300 / IOS-XE / IOx) into **CatClaw-VyOS (`v2.21.2-vyos.1`)**: a lean, VyOS-native network engineering agent paired with an official **VyOS Rolling ISO-to-Docker router image** and **GNS3 Docker appliance templates**.

---

## Key Changes Implemented

### 1. Repository Refactor & Vendor Pruning
- Branched cleanly from upstream `automateyournetwork/netclaw` tag `v2.21.2`.
- Removed Cisco-hardware-specific and non-VyOS vendor stacks (`catalyst-edge-mcp` IOS-XE/IOx/NETCONF/gNMI/pyATS/CDP/STP/TDR modules, ~58 unrelated vendor MCP servers, mobile/VS Code/historical spec artifacts).
- Retained and aligned core lab & telemetry MCP servers: `vyos-edge-mcp`, `gns3-mcp-server`, `multivendor-cli-mcp`, `syslog-mcp`, `snmptrap-mcp`, `packet-buddy-mcp`, and `topology-diagram-mcp`.
- Replaced legacy Cisco skills with VyOS-native and GNS3 skills (`vyos-overview`, `vyos-routing`, `vyos-firewall-nat`, `vyos-config-change`, `vyos-gns3-lab`, plus 5 `gns3-*` skills).

### 2. Native VyOS Edge Border (`mcp-servers/vyos-edge-mcp/`)
- **Dual Transport (`device.py`, `vyos_api.py`):**
  - Primary fast path via **VyOS HTTPS REST API** (`/show`, `/retrieve`, `/configure`, `/config-file`).
  - Automatic fallback via non-interactive SSH (`vyatta-op-cmd-wrapper` for read-only operational commands and native VyOS 1.4/1.5 `vyos.configsession.ConfigSession` for transactional configuration commits, snapshots, and rollbacks).
- **VyOS Authentication (`auth.py`):** Maps VyOS SSH group membership (`vyattacfg` / `sudo` / `root` → privilege 15 `approver`, standard operator → privilege 1 `read-only`).
- **VyOS Policy Guardrails (`policy.py`):**
  - Blocks destructive commands (`reboot`, `poweroff`, `shutdown`, `delete system image`, `reset`, shell metacharacters).
  - Flags protected management paths (`system login`, `service ssh`, `service https`, `eth0`, `vrf name mgmt`).
  - Enforces allow-listed `show ...` commands, validated `set`/`delete`/`comment` lines, and bounded `ping`/`traceroute` diagnostics.
- **Transactional Change Engine (`change_engine.py`, `cli_change.py`):** Full **Propose → Approve → Snapshot (`/config/config.boot`) → Apply → Verify (`show configuration commands`) → Rollback** workflow with hash-chained audit logging.
- **Native VyOS/FRR Parsers & Dashboard Cards (`vyos_parse.py`, `listeners.py`, `ext_*.py`):**
  - Replaced Cisco IOS-XE RESTCONF/gNMI with `VyosPoller`.
  - Added and ported dashboard cards: `ext_system.py`, `ext_protocols.py` (FRR BGP/OSPF/IS-IS + LLDP), `ext_vrf.py`, `ext_firewall_nat.py` (nftables + NAT), `ext_time.py` (chrony), and `ext_identity.py`.
- **Built-in Tool-Calling AI Chat (`chat_gateway.py`, `chat_app.py`):**
  - Added direct OpenAI-compatible LLM support for **Google Gemini API** (`GEMINI_API_KEY`, e.g., `gemini-3.5-flash-lite`), **local Ollama** (`llama3.2:latest`), or any OpenAI-compatible API, with a built-in live VyOS tool-calling loop (`vyos_facts`, `vyos_show`, `vyos_ping`, `vyos_change_propose`) — while retaining OpenClaw gateway compatibility.
- **Browser & TLS Fixes (`edge_app_main.py`, `make_selfsigned.py`, `server.py`):**
  - Fixed upstream `NameRedirect` middleware so localhost/IP browser sessions do not 307-redirect to unresolvable self-signed hostnames.
  - Added `localhost` and `127.0.0.1` SAN entries to generated self-signed certificates.
  - Enabled configurable `NETCLAW_EDGE_MCP_HOST` (`0.0.0.0` default in container) for host FastMCP connectivity on `:8765/mcp`.

### 3. Official VyOS Rolling ISO-to-Docker Image & GNS3 Packaging
- **ISO-to-OCI Builder (`deploy/vyos-docker/build-vyos-docker.sh`):**
  - Downloads the latest official VyOS Rolling nightly ISO (`vyos/vyos-nightly-build`) or uses `--iso <path>`.
  - Extracts `live/filesystem.squashfs` inside a containerized Debian extractor (`xorriso` + `squashfs-tools`) — zero extra host dependencies.
  - Configured for modern Linux **cgroup v2** (`systemd` `/sbin/init`, no `/sys/fs/cgroup` anonymous volume shadowing, `console-getty.service` enabled for interactive GNS3 telnet console `vyos login:` prompts, `auditd.service` masked).
  - First-boot bootstrap (`catclaw-vyos-bootstrap.sh` + `catclaw-vyos-bootstrap.service`) creates `/run/sshd`, generates the nginx snakeoil TLS certificate, and commits SSH (`:22`), VyOS HTTPS REST API (`:443`), and LLDP via `vyos.configsession.ConfigSession` with boot-lock retry handling.
- **GNS3 Appliance Templates & Docker Lab:**
  - `deploy/vyos-docker/vyos-catclaw.gns3a` (`VyOS-Rolling-CatClaw`, 8 adapters `eth0`–`eth7`)
  - `deploy/vyos-edge/catclaw-edge.gns3a` (`CatClaw-VyOS-Edge`)
  - `docker-compose.yml` & `scripts/catclaw-vyos.sh` (`build`, `start-gns3`, `up`, `down`, `test`, `live-test`, `cli`)

---

## Verification Evidence

| Suite | Target | Result |
|---|---|---|
| Offline Unit Tests (`tests/vyos_edge/`) | Parsers, policy guardrails, API line conversion, poller, change engine + rollback, card registry | **12/12 passed** |
| Cold-Boot Docker Compose Smoke Test (`live_smoke_test.py`) | `catclaw/vyos:rolling` (`VyOS 2026.12.24-0014-rolling`) + `catclaw/vyos-edge:latest` | **6/6 stages passed** (health, SSH auth, interfaces/counters, all 6 cards, ping/errors, live apply/verify/rollback) |
| Live GNS3 Verification | Multi-node GNS3 topology (`VyOS-Rolling-CatClaw-1` & `VyOS-Rolling-CatClaw-2` behind GNS3 NAT) | **All 6 stages passed** (9 interfaces `eth0`–`eth7` + `lo`, interactive telnet console, live change + rollback) |
| Live AI Chat Verification (`/api/chat`) | Google Gemini (`gemini-3.5-flash-lite`) & local Ollama (`llama3.2:latest`) against live GNS3 `vyos-r1` | **Passed** — live `vyos_facts()` and `vyos_show(show interfaces)` executed against GNS3 `vyos-r1` |
