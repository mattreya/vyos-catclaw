# CatClaw-VyOS Multi-Router Fleet & `CCNP_MCP` Trainer Summary — 2026-12-29

## Overview

Hardened the **CatClaw-VyOS** GitHub repository (`mattreya/vyos-catclaw`), upgraded the GNS3 lab into an out-of-band managed **3-router triangle topology** (`vyos-r1`, `vyos-r2`, `vyos-r3`), added **multi-router fleet control** to CatClaw-VyOS, built the **`CCNP_MCP`** FastMCP lab repository & automated grading server, and integrated both MCP servers under **`gridctl`** schema pinning and policy governance.

---

## Key Changes Implemented

### 1. Repository Sanitization & Tracking Fix (`0c89696`)
- Fixed `.gitignore` so `mcp-servers/vyos-edge-mcp/` (87 core VyOS Edge Border modules) is tracked while `.venv/`, `__pycache__/`, `.env`, and `.cache/` remain excluded.
- Audited the entire repository against `.env` secret values, API key/token/private-key patterns, hardcoded credentials, personal paths, and sensitive file extensions — **0 leaks found**.
- Replaced the specific lab DHCP IP in `README.md` with generic `192.168.122.10` documentation examples and pushed `0c89696` to `origin/main`.

### 2. GNS3 Out-of-Band Management & 3-Router Triangle Topology
- Expanded the GNS3 `catclaw` topology with a dedicated OOB management switch (**`MGMT-SW`**) between `NAT1` and `eth0` on all three VyOS Rolling routers (`vyos-r1`, `vyos-r2`, `vyos-r3`), plus a direct **`vyos-r2:eth5 <-> vyos-r3:eth5`** transit link:
  ```text
                   [ NAT1 (192.168.122.0/24) ]
                                |
                           [ MGMT-SW ]  (OOB eth0 on R1, R2, R3)
                      /         |         \
                   eth0       eth0       eth0
           [ vyos-r1 ]---------------------[ vyos-r2 ]
         lo 10.255.0.1  eth7  10.10.12.0/30  eth7  lo 10.255.0.2
                \                                 /
              eth6  10.10.13.0/30     10.10.23.0/30  eth5
                  \                             /
                 eth6       [ vyos-r3 ]       eth5
                          lo 10.255.0.3
  ```
- Kept data-plane links (`eth5`/`eth6`/`eth7`) decoupled from `eth0` OOB management so breaking OSPF, BGP, NAT, or firewall policies during CCNP/CCIE exercises never severs management access.

### 3. Multi-Router Fleet Support in CatClaw-VyOS (`mcp-servers/vyos-edge-mcp/`)
- **`runtime.py`:** Added `VYOS_FLEET` inventory parsing (CSV `name=ip,...` or JSON), `fleet_names()`, `resolve_router()`, `transport_for()`, and `device(router=...)`.
- **`change_engine.py`:** Added `transport_resolver` routing in `apply()` and `_operator_rollback()` so approved changes targeting `vyos-r2` or `vyos-r3` snapshot, commit, verify, and roll back directly on the intended router.
- **`chat_gateway.py`:** Enabled multi-router tool calling (`vyos_fleet`, `vyos_facts`, `vyos_show`, `vyos_ping`, `vyos_change_propose` with optional `router`) and direct `CCNP_MCP` lab/ticket/grading calls from the CatClaw web chat (`/chat` & `/chat/canvas`).
- Preserved all 18 `vyos-edge` FastMCP tool schemas unchanged so `gridctl` schema pinning experienced zero drift.

### 4. New `CCNP_MCP` Server (`mcp-servers/ccnp-mcp/`)
- Built **`CCNP_MCP`** (`FastMCP("CCNP_MCP")`, supporting both `stdio` and `streamable-http` on `:8766/mcp`):
  - **`ccnp_catalog.py`:** 15 structured VyOS 1.5 labs spanning **CCNP ENCOR (350-401)**, **CCNP ENARSI (300-410)**, and **CCIE-Bridge** (OSPF single/multi-area/stub/BFD, eBGP, iBGP RR, BGP path selection/communities, OSPF↔BGP redistribution, VRF-Lite + route leaking, PBR, VyOS 1.5 NAT/PAT, nftables firewall, GRE overlay, Telemetry, IPv6/OSPFv3, MPLS LDP L3VPN), **6 break-fix ENARSI/TSHOOT tickets**, and **8 Cisco IOS-XE ↔ VyOS 1.5 command reference tables**.
  - **`vyos_fleet.py`:** Dual-transport VyOS HTTPS REST API + Paramiko SSH/ConfigSession client with strict OOB protection (`interfaces ethernet eth0`, `service ssh`, `service https`, and `system login` cannot be altered by lab resets or deployments).
  - **`ccnp_runner.py` & `server.py`:** Exposes 12 MCP tools (`ccnp_list_labs`, `ccnp_get_lab`, `ccnp_get_solution`, `ccnp_fleet_status`, `ccnp_fleet_show`, `ccnp_deploy_lab`, `ccnp_grade_lab`, `ccnp_list_tickets`, `ccnp_inject_ticket`, `ccnp_grade_ticket`, `ccnp_cisco_to_vyos`, `ccnp_reset_baseline`).
- **Standalone Distribution & SHA-256 Attestation:**
  - Added `mcp-servers/ccnp-mcp/CHECKSUMS.sha256`, `mcp-servers/ccnp-mcp/ATTESTATION.json` (`bundle_sha256`: `f6dcfa8e59ed7980509bf0e82faeaf98446192fbfb03e7c57d2acb27768ccd11`), and `mcp-servers/ccnp-mcp/verify_attestation.py` so users who only want `CCNP_MCP` can sparse-checkout and cryptographically verify the single MCP server before running.
  - Updated root `README.md` (`v2.21.2-vyos.2`) and `mcp-servers/ccnp-mcp/README.md` with standalone quickstart and attestation instructions.
- **Container, Skill & `gridctl` Integration:**
  - Bundled `CCNP_MCP` in `deploy/vyos-edge/Dockerfile`, `deploy/vyos-edge/supervisord.conf` (`:8766/mcp`), `docker-compose.yml`, `scripts/catclaw-vyos.sh`, `config/catclaw-mcp.json`, `.env.example`, and `.gitignore`.
  - Added `workspace/skills/ccnp-trainer/SKILL.md` and registered `CCNP_MCP` + `ccnp-trainer` in `gridctl` (`http://localhost:8180`).

---

## Verification Evidence

| Suite / Check | Target | Result |
|---|---|---|
| Offline Unit Tests (`tests/vyos_edge/` + `tests/ccnp_mcp/test_ccnp_mcp.py`) | VyOS parsers, policy, change engine, multi-router fleet resolver, all 15 CCNP labs & 6 tickets syntax + OOB safety | **19/19 passed** |
| `gridctl` Governed MCP Gateway (`http://localhost:8180`) | `vyos-edge` (`:8765/mcp`) + `CCNP_MCP` (`:8766/mcp`) | **Both healthy** — `vyos-edge` **18 tools `✓ pinned`**, `CCNP_MCP` **12 tools `✓ pinned`** |
| Live Multi-Router Fleet (`CCNP_MCP__ccnp_fleet_status`) | GNS3 `vyos-r1`, `vyos-r2`, `vyos-r3` over OOB `MGMT-SW` | **3/3 reachable**, VyOS HTTPS API active on all 3 routers |
| Live Multi-Router Grader (`CCNP_MCP__ccnp_grade_lab`) | `encor-01-ospf-single-area` across `vyos-r1`/`r2`/`r3` | **Passed execution** — scored live control-plane, config, and ping checks |
| Live Web Portal AI Chat (`/api/chat`) | Gemini (`gemini-3.5-flash-lite`) calling `vyos_fleet()`, `vyos_show()` on `vyos-r2`, and `ccnp_list_labs()` | **Passed (2.8s)** |
