# CatClaw-VyOS

**CatClaw-VyOS (`v2.21.2-vyos.2`)** is a VyOS-native port of [NetClaw `v2.21.2`](https://github.com/automateyournetwork/netclaw/releases/tag/v2.21.2)'s CatClaw Edge Border, rebuilt from Cisco Catalyst 9300 (IOS-XE / IOx) for **VyOS Rolling (1.4 / 1.5)** with an official **VyOS Rolling ISO-to-Docker router image**, **GNS3 Docker appliance templates**, **multi-router fleet control**, a standalone **`CCNP_MCP` CCNP/CCIE lab & grading MCP server**, and built-in **live VyOS AI chat** (Google Gemini API, local Ollama, or OpenClaw).

> See [2026-12-29/SUMMARY.md](2026-12-29/SUMMARY.md) (latest) and [2026-12-28/SUMMARY.md](2026-12-28/SUMMARY.md) for full release & verification summaries.

---

## What's New in `v2.21.2-vyos.2` (`CCNP_MCP` & Multi-Router Fleet)

- **Standalone `CCNP_MCP` Server ([mcp-servers/ccnp-mcp/](mcp-servers/ccnp-mcp/README.md)):** Self-contained FastMCP server (`stdio` or streamable HTTP on `:8766/mcp`, zero coupling to the rest of CatClaw) containing:
  - **15 VyOS 1.5 CCNP ENCOR (350-401), ENARSI (300-410) & CCIE-Bridge Labs:** OSPF single/multi-area/stub/BFD, eBGP, iBGP Route Reflector, BGP path selection & communities, OSPF↔BGP redistribution, VRF-Lite + inter-VRF leaking, PBR, VyOS 1.5 NAT/PAT, stateful nftables firewall, GRE overlay, Telemetry (Syslog/NetFlow/SNMP), IPv6/OSPFv3, and MPLS LDP L3VPN.
  - **6 ENARSI Break-Fix TSHOOT Tickets:** Fault injection (`tshoot-01` through `tshoot-06`) with hidden root causes and automated pass/fail verification.
  - **Automated Live Multi-Router Grader & Cisco IOS-XE ↔ VyOS 1.5 Reference:** Grades live neighbor states, routes, config compliance, and data-plane pings (0–100%) across `vyos-r1`, `vyos-r2`, and `vyos-r3` while strictly protecting out-of-band `eth0`, SSH, HTTPS API, and `system login`.
- **Cryptographic SHA-256 Attestation for `CCNP_MCP`:** Ships with [CHECKSUMS.sha256](mcp-servers/ccnp-mcp/CHECKSUMS.sha256), [ATTESTATION.json](mcp-servers/ccnp-mcp/ATTESTATION.json), and [verify_attestation.py](mcp-servers/ccnp-mcp/verify_attestation.py) (`bundle_sha256`: `f6dcfa8e59ed7980509bf0e82faeaf98446192fbfb03e7c57d2acb27768ccd11`) so standalone users can verify file integrity before running.
- **Multi-Router Fleet Control (`VYOS_FLEET`):** CatClaw's `/chat` AI assistant and `/edge` transactional change queue now inspect and apply approved changes across `vyos-r1`, `vyos-r2`, and `vyos-r3` over out-of-band management (`MGMT-SW` ↔ `NAT1`), with full `gridctl` schema-pinning compatibility (`vyos-edge` 18 tools + `CCNP_MCP` 12 tools).

---

## Using `CCNP_MCP` Standalone (Without Full CatClaw)

If you only want the **`CCNP_MCP`** lab & grading server for your own VyOS GNS3/Containerlab routers and MCP client (Claude Desktop, Cursor, VS Code, Antigravity, or `gridctl`):

```bash
# 1. Sparse-checkout only mcp-servers/ccnp-mcp
git clone --filter=blob:none --sparse https://github.com/mattreya/vyos-catclaw.git ccnp-mcp-repo
cd ccnp-mcp-repo && git sparse-checkout set mcp-servers/ccnp-mcp && cd mcp-servers/ccnp-mcp

# 2. Verify SHA-256 checksums & attestation bundle digest
sha256sum -c CHECKSUMS.sha256
python3 verify_attestation.py

# 3. Install & run (stdio or HTTP :8766/mcp)
pip install -r requirements.txt
export VYOS_FLEET="vyos-r1=192.168.122.10,vyos-r2=192.168.122.11,vyos-r3=192.168.122.12"
export VYOS_USERNAME="vyos" VYOS_PASSWORD="vyos" VYOS_API_KEY="catclaw-lab-api-key-change-me"
python3 -u server.py
```

See [mcp-servers/ccnp-mcp/README.md](mcp-servers/ccnp-mcp/README.md) for the full 15-lab catalog, 6 TSHOOT tickets, and MCP client JSON config.

---

## Core Platform Capabilities (`v2.21.2-vyos.1`)

- **VyOS-First Refactor:** Pruned Cisco-only and unrelated vendor stacks (~58 non-VyOS MCP servers and legacy IOS-XE/IOx/pyATS/gNMI code) into a lean VyOS + GNS3 codebase.
- **Native VyOS Dual Transport ([device.py](mcp-servers/vyos-edge-mcp/device.py) & [vyos_api.py](mcp-servers/vyos-edge-mcp/vyos_api.py)):** Talks natively to VyOS over **HTTPS REST API** (`/show`, `/retrieve`, `/configure`, `/config-file`) with automatic SSH fallback using `vyatta-op-cmd-wrapper` and VyOS 1.5's `vyos.configsession.ConfigSession`.
- **Transactional VyOS Change Safety ([change_engine.py](mcp-servers/vyos-edge-mcp/change_engine.py) & [policy.py](mcp-servers/vyos-edge-mcp/policy.py)):** Enforces VyOS command allow-lists, blocks destructive commands (`reboot`, `poweroff`, `delete system image`), protects management paths (`eth0`, `service ssh`, `service https`, `system login`), and executes **Propose → Human Approve → Snapshot (`/config/config.boot`) → Apply → Verify → Rollback**.
- **Native VyOS & FRR Dashboard Cards:** Live cards for **VyOS System & Interfaces**, **Routing Protocols (FRR BGP/OSPF/IS-IS) & LLDP**, **VRFs**, **VyOS Firewall (nftables) & NAT**, **Time & NTP (chrony)**, and **VyOS Identity & Access**, plus live `ping`, `traceroute`, route/ARP `lookup`, and interface error counters.
- **Built-in Live Tool-Calling AI Chat ([chat_gateway.py](mcp-servers/vyos-edge-mcp/chat_gateway.py)):** Works directly out of the box with **Google Gemini** (`GEMINI_API_KEY` + `gemini-3.5-flash-lite`), **local Ollama** (`llama3.2:latest`), or any OpenAI-compatible API — calling live read-only VyOS tools and proposing changes straight onto your `/edge` approval queue without requiring a separate OpenClaw daemon.
- **Official VyOS Rolling ISO-to-Docker Builder ([deploy/vyos-docker/](deploy/vyos-docker/)):** Converts official VyOS Rolling nightly ISOs into a cgroup v2-compatible Docker image (`catclaw/vyos:rolling`) with interactive GNS3 telnet console login, SSH (`:22`), VyOS HTTPS REST API (`:443`), FRR, and LLDP pre-bootstrapped on first boot.
- **GNS3 Appliance Templates & MCP Integration:** Includes ready-to-import GNS3 Docker templates ([vyos-catclaw.gns3a](deploy/vyos-docker/vyos-catclaw.gns3a) and [catclaw-edge.gns3a](deploy/vyos-edge/catclaw-edge.gns3a)) alongside [gns3-mcp-server](mcp-servers/gns3-mcp-server/) and VyOS/GNS3 agent skills.

---

## Architecture (GNS3 3-Router Triangle + OOB Management)

```text
                    [ GNS3 NAT1 (192.168.122.0/24) ]
                                  │
                            [ MGMT-SW ]  (OOB eth0 on R1, R2, R3)
                     ┌────────────┼────────────┐
                   eth0         eth0         eth0
             [ vyos-r1 ]────eth7────[ vyos-r2 ]        ◀══ SSH (:22) + VyOS HTTPS API (:443) ══ [ CatClaw-VyOS-Edge + CCNP_MCP ]
           lo 10.255.0.1  10.10.12.0/30  lo 10.255.0.2                                           • Dashboard: https://127.0.0.1:8443/edge
                  │                      │                                                       • AI Chat:   https://127.0.0.1:8443/chat
                eth6 (10.10.13.0/30)   eth5 (10.10.23.0/30)                                      • vyos-edge: http://127.0.0.1:8765/mcp
                  └──────[ vyos-r3 ]─────┘                                                       • CCNP_MCP:  http://127.0.0.1:8766/mcp
                       lo 10.255.0.3
```

---

## Quick Setup for GNS3

### Prerequisites
- Linux host with **Docker Engine** (24+ recommended for cgroup v2) and **GNS3**
- Python 3.10+ (for local unit/smoke tests)
- Optional: a **Google Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey) (fast ~1–2s tool calling) or local **Ollama**

### Step 1 — Build Both Docker Images

```bash
git clone https://github.com/mattreya/vyos-catclaw.git
cd vyos-catclaw

# Downloads latest official VyOS Rolling ISO and builds `catclaw/vyos:rolling` + `catclaw/vyos-edge:latest`
./scripts/catclaw-vyos.sh build
```

*(You can pass an existing local ISO with `./scripts/catclaw-vyos.sh build --iso /path/to/vyos.iso`.)*

### Step 2 — Import the VyOS Router Template into GNS3

1. In GNS3, select **File → Import Appliance**.
2. Choose [deploy/vyos-docker/vyos-catclaw.gns3a](deploy/vyos-docker/vyos-catclaw.gns3a) (**`VyOS-Rolling-CatClaw`**, 8 interfaces `eth0`–`eth7`).
3. Drag **`VyOS-Rolling-CatClaw-1`** onto your canvas and connect **`eth0`** to a GNS3 **NAT** node.
4. Start the node, open its console, and sign in with **`vyos` / `vyos`**.
5. Assign a DHCP (or static) management address to `eth0`:
   ```text
   configure
   set interfaces ethernet eth0 address dhcp
   commit
   save
   exit
   show interfaces
   ```
   Note the assigned IP on `eth0` (e.g., `192.168.122.10`). SSH (`:22`), VyOS HTTPS REST API (`:443`), and LLDP are already enabled automatically on first boot.

### Step 3 — Configure `.env` and Launch CatClaw-VyOS

```bash
cp .env.example .env
chmod 600 .env
```

Edit `.env` to point at your GNS3 router's `eth0` IP and choose your AI chat model:

```env
VYOS_HOST=192.168.122.10
VYOS_API_URL=https://192.168.122.10:443
VYOS_API_KEY=catclaw-lab-api-key-change-me

# Option A: Google Gemini API (recommended for speed)
GEMINI_API_KEY=your-gemini-api-key
LLM_MODEL=gemini-3.5-flash-lite

# Option B: Local Ollama (comment out GEMINI_API_KEY above and uncomment below)
# LLM_BASE_URL=http://host.docker.internal:11434
# LLM_MODEL=llama3.2:latest
```

Start CatClaw-VyOS against your live GNS3 router:

```bash
./scripts/catclaw-vyos.sh start-gns3
```

Open **`https://127.0.0.1:8443/`**, accept the self-signed certificate, and sign in with **`vyos` / `vyos`**:
- **`/edge`** — Live VyOS dashboard (System/Interfaces, FRR Routing/LLDP, VRFs, Firewall/NAT, Diagnostics, Change Approval Queue)
- **`/chat`** & **`/chat/canvas`** — Live AI chat with direct VyOS tool execution and change proposals

*(Optional: you can also import [deploy/vyos-edge/catclaw-edge.gns3a](deploy/vyos-edge/catclaw-edge.gns3a) to run CatClaw directly inside GNS3. See [docs/GNS3-SETUP.md](docs/GNS3-SETUP.md) for multi-router OSPF/NAT setup and details.)*

---

## Standalone Local Docker Lab (Without GNS3)

To spin up a self-contained VyOS router + CatClaw-VyOS pair locally:

```bash
./scripts/catclaw-vyos.sh up
./scripts/catclaw-vyos.sh live-test
./scripts/catclaw-vyos.sh down
```

---

## Testing & MCP Registration

```bash
# Offline unit tests (VyOS Edge + CCNP_MCP labs, OOB safety & attestation)
./scripts/catclaw-vyos.sh test
python3 -m unittest discover -s tests/ccnp_mcp -v

# Verify CCNP_MCP SHA-256 attestation
python3 mcp-servers/ccnp-mcp/verify_attestation.py

# Live end-to-end integration test against a running VyOS router (GNS3 or Docker Compose)
CATCLAW_PING_TARGET=192.168.122.1 python3 tests/vyos_edge/live_smoke_test.py
```

Register `vyos-edge`, `CCNP_MCP`, and `gns3` MCP servers in your AI client using [config/catclaw-mcp.json](config/catclaw-mcp.json).

---

## License

Based on [NetClaw](https://github.com/automateyournetwork/netclaw) (`v2.21.2`). See [LICENSE](LICENSE).
