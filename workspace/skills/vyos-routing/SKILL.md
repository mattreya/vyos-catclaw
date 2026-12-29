---
name: vyos-routing
description: Diagnose VyOS/FRR BGP, OSPF, IS-IS, static routing, VRFs, and LLDP adjacencies using CatClaw-VyOS.
---

# VyOS Routing & FRR Diagnostics

Use this skill to inspect routing tables, BGP/OSPF/IS-IS neighbor states, VRFs, and LLDP topology on VyOS.

## Workflow
1. Call `edge_card("protocols")` and `edge_card("vrf")` for structured FRR neighbor and RIB summaries.
2. Use `device_show(...)` for targeted protocol views:
   - `show ip route summary` / `show ip route`
   - `show ip bgp summary` / `show ip bgp neighbors`
   - `show ip ospf neighbor` / `show ip ospf database`
   - `show isis neighbor`
   - `show vrf` / `show ip route vrf <name> summary`
   - `show lldp neighbors detail`
3. Use `diag_lookup(target="<ip>", vrf="<optional>")` to check longest-prefix match and ARP resolution for a destination.
4. Use `diag_ping(target="<ip>")` and `diag_trace(target="<ip>")` to verify dataplane reachability.

## Configuration Proposals
When proposing routing changes, use `change_propose` with exact VyOS `set protocols ...` / `delete protocols ...` syntax and `expect_present` verification lines.
