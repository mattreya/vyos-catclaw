---
name: ccnp-trainer
description: Run CCNP ENCOR/ENARSI and CCIE-Bridge VyOS lab exercises, break-fix troubleshooting tickets, and automated live grading across vyos-r1, vyos-r2, and vyos-r3 using CCNP_MCP and CatClaw-VyOS.
state: active
---

# CCNP / CCIE VyOS Lab Trainer

Use this skill when practicing CCNP ENCOR (350-401), CCNP ENARSI (300-410), or CCIE-Bridge labs on the 3-router CatClaw GNS3 topology (`vyos-r1`, `vyos-r2`, `vyos-r3`).

## Workflow
1. **Check fleet health:** Call `ccnp_fleet_status()` to verify OOB management reachability across `vyos-r1`, `vyos-r2`, and `vyos-r3`.
2. **Browse or pick a lab:** Call `ccnp_list_labs(track="", domain="")` and `ccnp_get_lab(lab_id)` to review objectives and rubric without spoiling the solution.
3. **Stage the lab:**
   - Practice mode: `ccnp_deploy_lab(lab_id, mode="starter")` stages clean base addressing while preserving `eth0` OOB management.
   - Break-fix TSHOOT mode: `ccnp_list_tickets()` then `ccnp_inject_ticket(ticket_id)` stages a realistic fault without revealing root cause.
4. **Configure / troubleshoot via CatClaw:** Inspect state with `ccnp_fleet_show(router, "show ...")` or `device_show(...)`, check Cisco IOS-XE equivalents with `ccnp_cisco_to_vyos(topic)`, and propose VyOS 1.5 `set ...` / `delete ...` configs onto `/edge` for human approval.
5. **Grade live:** Call `ccnp_grade_lab(lab_id)` or `ccnp_grade_ticket(ticket_id)` to verify control-plane, config compliance, and data-plane pings (0–100%).
6. **Reset between labs:** Call `ccnp_reset_baseline()` to restore clean data-plane state across all 3 routers without touching OOB `eth0`.
