---
name: vyos-gns3-lab
description: Provision, interconnect, and test VyOS Docker routers inside GNS3 topologies using CatClaw-VyOS and GNS3 MCP.
---

# VyOS Docker & GNS3 Lab Operations

Use this skill when building or testing VyOS Docker router topologies in GNS3 alongside CatClaw-VyOS.

## Workflow
1. Confirm GNS3 connectivity via `gns3_list_computes` and `gns3_list_templates` (look for the `VyOS-Rolling-CatClaw` Docker template using image `catclaw/vyos:rolling`).
2. Create or open a GNS3 project (`gns3_create_project` / `gns3_open_project`).
3. Add VyOS Docker router nodes (`gns3_create_node`) and link interfaces (`gns3_create_link`) — note that `eth0` is reserved for management (connected to a GNS3 Cloud/NAT node or CatClaw Edge Border), while `eth1`..`eth7` are dataplane links.
4. Start nodes (`gns3_start_node`) and verify VyOS boots with SSH (`vyos`/`vyos`) and HTTPS API enabled.
5. Point CatClaw-VyOS (`VYOS_HOST`, `VYOS_API_KEY`) at the VyOS node's management IP and verify via `edge_status()` and `edge_facts()`.
6. Use `gns3_create_snapshot` before major routing or firewall experiments, and `gns3_start_capture` on GNS3 links for wire-level verification.
