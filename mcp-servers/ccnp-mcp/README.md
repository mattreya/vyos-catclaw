# CCNP_MCP — Standalone CCNP ENCOR / ENARSI & CCIE-Bridge MCP Server for VyOS

**`CCNP_MCP`** (`v1.0.0`) is a self-contained FastMCP server with **zero dependency on the rest of CatClaw**. You can run it standalone with any MCP client (Claude Desktop, Cursor, VS Code, Antigravity, or `gridctl`), or bundled inside CatClaw-VyOS (`:8766/mcp`).

It provides **15 VyOS 1.5 CCNP/CCIE labs**, **6 break-fix troubleshooting tickets**, **Cisco IOS-XE ↔ VyOS 1.5 syntax translations**, **OOB-safe multi-router lab deployment**, and **automated live grading** across a 3-router VyOS triangle topology (`vyos-r1`, `vyos-r2`, `vyos-r3`).

---

## Standalone Quickstart (Just `CCNP_MCP`, No CatClaw Container Needed)

### 1. Pull Only `mcp-servers/ccnp-mcp/` (Sparse Checkout)

```bash
git clone --filter=blob:none --sparse https://github.com/mattreya/vyos-catclaw.git ccnp-mcp-repo
cd ccnp-mcp-repo
git sparse-checkout set mcp-servers/ccnp-mcp
cd mcp-servers/ccnp-mcp
```

### 2. Verify Integrity & Attestation Before Running

```bash
# Standard OS checksum verification
sha256sum -c CHECKSUMS.sha256

# Full manifest + bundle digest + unattested-file verification
python3 verify_attestation.py
```

### 3. Install Dependencies & Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export VYOS_FLEET="vyos-r1=192.168.122.10,vyos-r2=192.168.122.11,vyos-r3=192.168.122.12"
export VYOS_USERNAME="vyos"
export VYOS_PASSWORD="vyos"
export VYOS_API_KEY="catclaw-lab-api-key-change-me"

# Stdio transport (default for MCP clients & gridctl)
python3 -u server.py

# Or Streamable HTTP transport (http://0.0.0.0:8766/mcp)
CCNP_MCP_TRANSPORT=http python3 -u server.py
```

### 4. Register Standalone in Your MCP Client

```json
{
  "mcpServers": {
    "CCNP_MCP": {
      "command": "python3",
      "args": ["-u", "/path/to/mcp-servers/ccnp-mcp/server.py"],
      "env": {
        "CCNP_MCP_TRANSPORT": "stdio",
        "VYOS_FLEET": "vyos-r1=192.168.122.10,vyos-r2=192.168.122.11,vyos-r3=192.168.122.12",
        "VYOS_USERNAME": "vyos",
        "VYOS_PASSWORD": "vyos",
        "VYOS_API_KEY": "catclaw-lab-api-key-change-me"
      }
    }
  }
}
```

---

## Lab Topology

```text
                 [ NAT1 (192.168.122.0/24) ]
                              |
                         [ MGMT-SW ]  (OOB eth0 on R1, R2, R3 — always protected)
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

---

## Included Lab Catalog (15 Labs + 6 TSHOOT Tickets)

| Lab ID | Track | Domain | Difficulty |
|---|---|---|---|
| `encor-01-ospf-single-area` | ENCOR | OSPF | Intermediate |
| `encor-02-ospf-multi-area` | ENCOR | OSPF | Intermediate |
| `encor-03-ospf-bfd-failover` | ENCOR | OSPF / BFD | Intermediate |
| `encor-04-ebgp-peering` | ENCOR | BGP | Intermediate |
| `encor-05-ibgp-route-reflector` | ENCOR | BGP | Advanced |
| `encor-06-bgp-path-selection` | ENARSI | BGP Policy | Advanced |
| `enarsi-07-ospf-bgp-redistribution` | ENARSI | Redistribution | Advanced |
| `enarsi-08-vrf-lite-leaking` | ENARSI | VRF-Lite | Advanced |
| `enarsi-09-pbr-policy-routing` | ENARSI | PBR | Intermediate |
| `encor-10-nat-pat-edge` | ENCOR | NAT / PAT | Intermediate |
| `encor-11-nftables-firewall` | ENCOR | Firewall | Intermediate |
| `enarsi-12-gre-ipsec-overlay` | ENARSI | VPN / GRE | Advanced |
| `encor-13-telemetry-assurance` | ENCOR | Telemetry | Intermediate |
| `enarsi-14-ipv6-ospfv3-bgp` | ENARSI | IPv6 / OSPFv3 | Advanced |
| `ccie-15-mpls-ldp-l3vpn` | CCIE-Bridge | MPLS L3VPN | Expert |

**Break-Fix Tickets:** `tshoot-01-ospf-mtu-mismatch`, `tshoot-02-ospf-area-auth`, `tshoot-03-ospf-stub-flag`, `tshoot-04-bgp-wrong-as`, `tshoot-05-rr-missing-client`, `tshoot-06-nat-broken-source`.

---

## MCP Tool Surface (12 Tools)

- **Catalog & Study (Read-Only):** `ccnp_list_labs`, `ccnp_get_lab`, `ccnp_get_solution`, `ccnp_list_tickets`, `ccnp_cisco_to_vyos`
- **Live Fleet Inspection & Grading (Read-Only):** `ccnp_fleet_status`, `ccnp_fleet_show`, `ccnp_grade_lab`, `ccnp_grade_ticket`
- **Lab Lifecycle (Write, OOB-Protected):** `ccnp_deploy_lab`, `ccnp_inject_ticket`, `ccnp_reset_baseline`

> **Safety Invariant:** `ccnp_deploy_lab`, `ccnp_inject_ticket`, and `ccnp_reset_baseline` strictly forbid modifying `interfaces ethernet eth0`, `service ssh`, `service https`, or `system login`, so out-of-band management is never broken.
