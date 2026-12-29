---
name: vyos-firewall-nat
description: Audit and troubleshoot VyOS nftables firewall chains, address/port groups, and Source/Destination NAT rules.
---

# VyOS Firewall & NAT Inspection

Use this skill to audit VyOS 1.4/1.5 nftables firewall policies, zone/chain rulesets, and NAT translations.

## Workflow
1. Call `edge_card("firewall_nat")` for an overview of configured chains, rule counts, source NAT, and destination NAT.
2. Inspect exact active configuration with `vyos_config_get("firewall")` and `vyos_config_get("nat")`.
3. Inspect live counters with `device_show(...)`:
   - `show firewall summary`
   - `show firewall ipv4 forward filter` (or `input`/`output`)
   - `show nat source rules` / `show nat source translations`
   - `show nat destination rules`
4. Before proposing firewall changes, ensure management access (`eth0`, SSH port 22, HTTPS API port 443) is explicitly preserved.
