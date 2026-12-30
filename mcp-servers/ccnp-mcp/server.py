"""CCNP_MCP — FastMCP Server for CatClaw-VyOS CCNP ENCOR/ENARSI & CCIE-Bridge Lab Training.

Exposes a repository of 15 VyOS 1.5 CCNP/CCIE labs, 6 ENARSI/TSHOOT break-fix tickets,
Cisco IOS-XE <-> VyOS 1.5 command reference, live multi-router fleet inspection, safe
OOB-preserving lab deployment/reset, and automated live lab grading across vyos-r1/r2/r3.

Transports:
  - stdio (default when CCNP_MCP_TRANSPORT=stdio or invoked by gridctl / MCP clients)
  - streamable-http (when CCNP_MCP_TRANSPORT=http, default 0.0.0.0:8766/mcp)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure sibling modules resolve cleanly regardless of cwd
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from fastmcp import FastMCP
from ccnp_runner import CCNPRunner

mcp = FastMCP("CCNP_MCP")
runner = CCNPRunner()


@mcp.tool
def ccnp_list_labs(track: str = "", domain: str = "", difficulty: str = "", search: str = "") -> dict:
    """List available CCNP ENCOR/ENARSI & CCIE-Bridge VyOS labs. Filter by track ('ENCOR', 'ENARSI', 'CCIE-Bridge'), domain ('OSPF', 'BGP', 'VRF', 'NAT/Firewall', 'PBR', 'VPN/Overlay', 'Telemetry', 'IPv6', 'MPLS'), difficulty ('intermediate', 'advanced', 'expert'), or keyword search."""
    return runner.list_labs(track=track, domain=domain, difficulty=difficulty, search=search)


@mcp.tool
def ccnp_get_lab(lab_id: str, include_hints: bool = True) -> dict:
    """Get full brief, ASCII topology, exam blueprint mapping, objectives, grading rubric, and optional VyOS hints for one CCNP lab (without revealing the solution)."""
    return runner.get_lab(lab_id=lab_id, include_hints=include_hints)


@mcp.tool
def ccnp_get_solution(lab_id: str, router: str = "") -> dict:
    """Retrieve reference VyOS 1.5 `set ...` configuration commands for a CCNP lab (optionally filtered to one router such as 'vyos-r1', 'vyos-r2', or 'vyos-r3')."""
    return runner.get_solution(lab_id=lab_id, router=router)


@mcp.tool
def ccnp_fleet_status() -> dict:
    """Live reachability, VyOS version, active interfaces, OSPF neighbor count, and BGP state across all routers in VYOS_FLEET (vyos-r1, vyos-r2, vyos-r3)."""
    return runner.fleet_status()


@mcp.tool
def ccnp_fleet_show(router: str, command: str) -> dict:
    """Run a read-only VyOS `show ...` command on any fleet router ('vyos-r1', 'vyos-r2', 'vyos-r3') to inspect routing tables, neighbors, VRFs, firewall, or NAT."""
    return runner.fleet_show(router=router, command=command)


@mcp.tool
def ccnp_deploy_lab(lab_id: str, mode: str = "starter", reset_first: bool = True) -> dict:
    """Deploy a CCNP lab to vyos-r1/r2/r3 in 'starter' mode (base addressing ready for you or CatClaw to configure) or 'solution' mode (full reference config). Preserves OOB eth0, SSH, and HTTPS API."""
    return runner.deploy_lab(lab_id=lab_id, mode=mode, reset_first=reset_first)


@mcp.tool
def ccnp_grade_lab(lab_id: str) -> dict:
    """Run live automated CCNP lab verification across vyos-r1/r2/r3 (neighbors, routes, config compliance, and end-to-end pings) and return a scored 0-100% rubric."""
    return runner.grade_lab(lab_id=lab_id)


@mcp.tool
def ccnp_list_tickets(domain: str = "", difficulty: str = "") -> dict:
    """List CCNP ENARSI / CCIE-style break-fix troubleshooting tickets (symptoms only, no spoilers)."""
    return runner.list_tickets(domain=domain, difficulty=difficulty)


@mcp.tool
def ccnp_inject_ticket(ticket_id: str, reveal_root_cause: bool = False) -> dict:
    """Stage a live break-fix troubleshooting ticket onto vyos-r1/r2/r3 (deploys working base lab, then injects the realistic fault). Preserves OOB eth0 management."""
    return runner.inject_ticket(ticket_id=ticket_id, reveal_root_cause=reveal_root_cause)


@mcp.tool
def ccnp_grade_ticket(ticket_id: str, show_root_cause: bool = False) -> dict:
    """Verify whether a live break-fix troubleshooting ticket has been resolved across vyos-r1/r2/r3 (automatically reveals root cause once passed)."""
    return runner.grade_ticket(ticket_id=ticket_id, show_root_cause=show_root_cause)


@mcp.tool
def ccnp_cisco_to_vyos(topic: str = "") -> dict:
    """Cisco IOS-XE <-> VyOS 1.5 syntax reference for CCNP/CCIE study topics ('ospf', 'bgp', 'vrf', 'nat', 'firewall', 'pbr', 'bfd', 'mpls'). Omit topic to list all."""
    return runner.cisco_to_vyos(topic=topic)


@mcp.tool
def ccnp_reset_baseline() -> dict:
    """Reset lab data-plane configs (protocols, VRFs, NAT, firewall, eth1-eth7, loopbacks) on vyos-r1/r2/r3 back to a clean baseline while preserving OOB eth0, SSH, HTTPS API, and LLDP."""
    return runner.reset_baseline()


if __name__ == "__main__":
    transport = os.environ.get("CCNP_MCP_TRANSPORT", "stdio").strip().lower()
    if transport in ("http", "streamable-http"):
        mcp.run(
            transport="streamable-http",
            host=os.environ.get("CCNP_MCP_HOST", "0.0.0.0"),
            port=int(os.environ.get("CCNP_MCP_PORT", "8766")),
        )
    else:
        mcp.run(transport="stdio")
