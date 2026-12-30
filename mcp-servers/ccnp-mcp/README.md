# CCNP_MCP — CCNP ENCOR / ENARSI & CCIE-Bridge Lab Server for CatClaw-VyOS

**`CCNP_MCP`** is a FastMCP server providing a structured repository of **15 CCNP/CCIE VyOS 1.5 labs**, **6 break-fix troubleshooting tickets**, **Cisco IOS-XE ↔ VyOS 1.5 syntax translations**, **multi-router lab deployment**, and **live automated grading** across your 3-router GNS3 triangle topology (`vyos-r1`, `vyos-r2`, `vyos-r3`).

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

## Environment Variables

```env
VYOS_FLEET=vyos-r1=192.168.122.10,vyos-r2=192.168.122.11,vyos-r3=192.168.122.12
VYOS_USERNAME=vyos
VYOS_PASSWORD=vyos
VYOS_API_KEY=catclaw-lab-api-key-change-me
```

> **Safety invariant:** `ccnp_deploy_lab`, `ccnp_inject_ticket`, and `ccnp_reset_baseline` strictly protect `interfaces ethernet eth0`, `service ssh`, `service https`, and `system login` so OOB management access is never broken.

## Running

```bash
# Stdio (default for gridctl / MCP clients)
python3 -u mcp-servers/ccnp-mcp/server.py

# Streamable HTTP (optional, :8766/mcp)
CCNP_MCP_TRANSPORT=http python3 -u mcp-servers/ccnp-mcp/server.py
```
