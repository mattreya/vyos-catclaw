"""FastMCP tool surface for CatClaw-VyOS Edge Border (loopback, bearer token, or direct stdio)."""
from __future__ import annotations
import os
from fastmcp import FastMCP

mcp = FastMCP("vyos-edge")
BASE = os.environ.get("NETCLAW_EDGE_APP_URL", "https://127.0.0.1:8443")


def _call(action: str, body: dict | None = None) -> dict:
    """Call the running CatClaw-VyOS Edge app over loopback with the service token."""
    import json
    import ssl
    import urllib.error
    import urllib.request
    from mcp_bridge import ensure_token

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(
        f"{BASE}/edge/mcp/{action}",
        data=json.dumps(body or {}).encode(),
        method="POST",
        headers={
            "Authorization": "Bearer " + ensure_token(),
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:
            return {"ok": False, "code": f"http_{e.code}"}
    except Exception as exc:
        return {"ok": False, "code": "app_unreachable", "message": type(exc).__name__}


@mcp.tool
def edge_status() -> dict:
    """CatClaw-VyOS Edge Border health, feeds, API/SSH mode, and live VyOS router status."""
    return _call("status")


@mcp.tool
def edge_posture() -> dict:
    """Ranked health picture of the VyOS router: routing neighbors, interfaces, firewall/NAT, feeds, pending changes, and events."""
    return _call("posture")


@mcp.tool
def edge_facts() -> dict:
    """Safe fact sheet for the VyOS router: VyOS version, uptime, interfaces up/down, routing neighbors per protocol, CPU/load, and memory."""
    return _call("facts")


@mcp.tool
def edge_cards() -> dict:
    """List the data cards collected from VyOS (system, protocols, vrf, firewall_nat, time, diag, monitors, netflow, pcap, ...)."""
    return _call("cards")


@mcp.tool
def edge_card(id: str) -> dict:
    """Read-only structured data for one VyOS dashboard card (e.g. 'system', 'protocols', 'vrf', 'firewall_nat', 'time')."""
    return _call("card", {"id": id})


@mcp.tool
def device_show(command: str) -> dict:
    """Run an allow-listed, read-only VyOS `show` command (e.g. 'show interfaces', 'show ip bgp summary', 'show ip route', 'show version')."""
    return _call("show", {"command": command})


@mcp.tool
def vyos_config_get(section: str = "") -> dict:
    """Read VyOS running configuration commands (optionally filtered by section such as 'interfaces', 'protocols', 'firewall', 'nat')."""
    cmd = f"show configuration commands | match ^set {section}" if section.strip() else "show configuration commands"
    return _call("show", {"command": cmd})


@mcp.tool
def events_search(text: str = "", min_severity: int = 7, limit: int = 50) -> dict:
    """Search the 24h VyOS event store (syslog, SNMP traps, interface poll transitions)."""
    return _call("events", {"text": text, "min_severity": min_severity, "limit": limit})


@mcp.tool
def feeds_status() -> dict:
    """Listening feed health (vyos-poll, syslog, snmp-trap, netflow)."""
    return _call("feeds")


@mcp.tool
def change_propose(
    operation: str,
    target: str,
    cli: list[str],
    diff: str = "",
    expect_present: list[str] | None = None,
    expect_absent: list[str] | None = None,
) -> dict:
    """PROPOSE a VyOS configuration change (`set ...` / `delete ...` commands). Does not touch the router until a signed-in human approver approves and applies it on /edge."""
    return _call(
        "propose",
        {
            "operation": operation,
            "target": target,
            "cli": cli,
            "diff": diff,
            "expect_present": expect_present or [],
            "expect_absent": expect_absent or [],
        },
    )


@mcp.tool
def change_status(id: str) -> dict:
    """State of one proposed VyOS change (proposed, approved, applied, verified, rolled_back, failed) with evidence."""
    return _call("change", {"id": id})


@mcp.tool
def change_list() -> dict:
    """All VyOS configuration changes proposed since CatClaw started."""
    return _call("changes")


@mcp.tool
def diag_ping(target: str, vrf: str = "", repeat: int = 5, size: int = 100) -> dict:
    """Ping a host FROM the VyOS router (optionally in a VRF): sent/received, loss %, min/avg/max ms."""
    return _call("diag_ping", {"target": target, "vrf": vrf or None, "repeat": repeat, "size": size})


@mcp.tool
def diag_trace(target: str, vrf: str = "", max_ttl: int = 15) -> dict:
    """Traceroute FROM the VyOS router (optionally in a VRF): hop list, RTTs, and silent_from."""
    return _call("diag_trace", {"target": target, "vrf": vrf or None, "max_ttl": max_ttl})


@mcp.tool
def diag_lookup(target: str, vrf: str = "") -> dict:
    """Lookup how VyOS reaches an IP address: RIB route entry (`show ip route <ip>`) and ARP/neighbor entry."""
    return _call("diag_lookup", {"target": target, "vrf": vrf or None})


@mcp.tool
def diag_errors(interface: str = "") -> dict:
    """Per-interface RX/TX error and drop counters from VyOS `show interfaces detail`, ranked worst first."""
    return _call("diag_errors", {"interface": interface or None})


@mcp.tool
def capture_status() -> dict:
    """Stored packet captures (name, size, age) and caps usage."""
    return _call("capture_status")


@mcp.tool
def capture_analyze(name: str) -> dict:
    """Packet Buddy (tshark) summary of one stored capture."""
    return _call("capture_analyze", {"name": name})


if __name__ == "__main__":
    if os.environ.get("NETCLAW_EDGE_MCP_TRANSPORT") == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(
            transport="streamable-http",
            host=os.environ.get("NETCLAW_EDGE_MCP_HOST", "0.0.0.0"),
            port=int(os.environ.get("NETCLAW_EDGE_MCP_PORT", "8765")),
        )
