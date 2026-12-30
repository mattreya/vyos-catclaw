# CatClaw-VyOS

**CatClaw-VyOS (`v2.21.2-vyos.1`)** is a VyOS-native port of [NetClaw `v2.21.2`](https://github.com/automateyournetwork/netclaw/releases/tag/v2.21.2)'s CatClaw Edge Border, rebuilt from Cisco Catalyst 9300 (IOS-XE / IOx) for **VyOS Rolling (1.4 / 1.5)** with an official **VyOS Rolling ISO-to-Docker router image**, **GNS3 Docker appliance templates**, and built-in **live VyOS AI chat** (Google Gemini API, local Ollama, or OpenClaw).

> See [2026-12-28/SUMMARY.md](2026-12-28/SUMMARY.md) for the full port & verification summary.

---

## What's New in This Version (`v2.21.2-vyos.1`)

- **VyOS-First Refactor:** Pruned Cisco-only and unrelated vendor stacks (~58 non-VyOS MCP servers and legacy IOS-XE/IOx/pyATS/gNMI code) into a lean VyOS + GNS3 codebase.
- **Native VyOS Dual Transport ([device.py](mcp-servers/vyos-edge-mcp/device.py) & [vyos_api.py](mcp-servers/vyos-edge-mcp/vyos_api.py)):** Talks natively to VyOS over **HTTPS REST API** (`/show`, `/retrieve`, `/configure`, `/config-file`) with automatic SSH fallback using `vyatta-op-cmd-wrapper` and VyOS 1.5's `vyos.configsession.ConfigSession`.
- **Transactional VyOS Change Safety ([change_engine.py](mcp-servers/vyos-edge-mcp/change_engine.py) & [policy.py](mcp-servers/vyos-edge-mcp/policy.py)):** Enforces VyOS command allow-lists, blocks destructive commands (`reboot`, `poweroff`, `delete system image`), protects management paths (`eth0`, `service ssh`, `service https`, `system login`), and executes **Propose → Human Approve → Snapshot (`/config/config.boot`) → Apply → Verify → Rollback**.
- **Native VyOS & FRR Dashboard Cards:** Live cards for **VyOS System & Interfaces**, **Routing Protocols (FRR BGP/OSPF/IS-IS) & LLDP**, **VRFs**, **VyOS Firewall (nftables) & NAT**, **Time & NTP (chrony)**, and **VyOS Identity & Access**, plus live `ping`, `traceroute`, route/ARP `lookup`, and interface error counters.
- **Built-in Live Tool-Calling AI Chat ([chat_gateway.py](mcp-servers/vyos-edge-mcp/chat_gateway.py)):** Works directly out of the box with **Google Gemini** (`GEMINI_API_KEY` + `gemini-3.5-flash-lite`), **local Ollama** (`llama3.2:latest`), or any OpenAI-compatible API — calling live read-only VyOS tools and proposing changes straight onto your `/edge` approval queue without requiring a separate OpenClaw daemon.
- **Official VyOS Rolling ISO-to-Docker Builder ([deploy/vyos-docker/](deploy/vyos-docker/)):** Converts official VyOS Rolling nightly ISOs into a cgroup v2-compatible Docker image (`catclaw/vyos:rolling`) with interactive GNS3 telnet console login, SSH (`:22`), VyOS HTTPS REST API (`:443`), FRR, and LLDP pre-bootstrapped on first boot.
- **GNS3 Appliance Templates & MCP Integration:** Includes ready-to-import GNS3 Docker templates ([vyos-catclaw.gns3a](deploy/vyos-docker/vyos-catclaw.gns3a) and [catclaw-edge.gns3a](deploy/vyos-edge/catclaw-edge.gns3a)) alongside [gns3-mcp-server](mcp-servers/gns3-mcp-server/) and VyOS/GNS3 agent skills.

---

## Architecture (GNS3 Edge Gateway Topology)

```
[ GNS3 NAT1 (192.168.122.0/24) ]
          │
        eth0 (DHCP / management IP)
   [ VyOS-Rolling-CatClaw-1 (Edge / Gateway) ] ◀══ SSH (:22) + VyOS HTTPS API (:443) ══ [ CatClaw-VyOS-Edge ]
          │  (Source NAT + OSPF/BGP)                                                     • Dashboard: https://127.0.0.1:8443/edge
        eth1 (10.10.12.1/30)                                                             • AI Chat:   https://127.0.0.1:8443/chat
          │                                                                              • FastMCP:   http://127.0.0.1:8765/mcp
        eth1 (10.10.12.2/30)
   [ VyOS-Rolling-CatClaw-2 (Downstream) ]  (route of last resort → vyos-r1)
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
# Offline unit tests (parsers, policy guardrails, change engine, dashboard card registry)
./scripts/catclaw-vyos.sh test

# Live end-to-end integration test against a running VyOS router (GNS3 or Docker Compose)
CATCLAW_PING_TARGET=192.168.122.1 python3 tests/vyos_edge/live_smoke_test.py
```

Register `vyos-edge` and `gns3` MCP servers in your AI client using [config/catclaw-mcp.json](config/catclaw-mcp.json).

---

## License

Based on [NetClaw](https://github.com/automateyournetwork/netclaw) (`v2.21.2`). See [LICENSE](LICENSE).
