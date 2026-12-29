---
name: vyos-config-change
description: Safely propose, verify, and track VyOS configuration changes through CatClaw's human-approved change engine.
---

# VyOS Safe Configuration Changes

All mutations to VyOS follow CatClaw's strict **Propose -> Approve -> Snapshot -> Apply -> Verify -> Rollback** workflow.

## Rules
1. Read current state first using `vyos_config_get(section)` or `device_show(...)`.
2. Express every change as clean VyOS `set ...` / `delete ...` commands (never raw Linux shell commands).
3. Submit proposals via `change_propose(operation, target, cli, diff, expect_present, expect_absent)`.
4. Do NOT touch protected management settings (`system login`, `service ssh`, `service https`, `interfaces ethernet eth0`) without explicitly warning the operator.
5. Poll `change_status(id)` after the human approver approves and applies the change on `/edge`.
6. If post-change verification fails, CatClaw automatically restores the pre-change `/config/config.boot` snapshot.
