---
name: vyos-overview
description: Inspect overall health, interfaces, system resources, and feeds on a VyOS router managed by CatClaw-VyOS.
---

# VyOS Overview & Triage

Use this skill when checking the general health, system version, interfaces, or active alerts of a VyOS router.

## Workflow
1. Start with `edge_status()` and `edge_facts()` to confirm VyOS reachability (SSH / HTTPS API), software version, uptime, CPU/load, memory, and interface counts.
2. Call `edge_posture()` for a ranked summary of issues across routing neighbors, interfaces, firewall/NAT, feeds, and events.
3. Drill into specifics with `edge_card("system")` or bounded read-only `device_show(...)` calls:
   - `show version`
   - `show interfaces`
   - `show system memory`
   - `show system uptime`
   - `show date` / `show ntp`
4. Check `events_search(min_severity=4)` for recent warnings or link flaps.

## Safety Rules
- Never run destructive commands (`reboot`, `poweroff`, `delete system image`, `reset`).
- Always report unavailable or unreadable cards plainly rather than assuming healthy.
