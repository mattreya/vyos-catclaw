"""Pure, defensive parsers for VyOS 1.4/1.5 (Rolling) and FRR operational outputs.

All functions are pure (no I/O) and return structured dicts/lists or None when output
cannot be parsed cleanly. Designed for CatClaw-VyOS dashboard cards, health checks,
diagnostics, and MCP tools.
"""
from __future__ import annotations
import re
from typing import Any


def parse_version(text: str) -> dict[str, Any]:
    """Parse `show version` from VyOS into {version, release, model, architecture, hostname, kernel, uptime}."""
    t = str(text or "")
    def _field(label: str) -> str | None:
        m = re.search(rf"^\s*{re.escape(label)}:\s*(.+?)\s*$", t, re.M | re.I)
        return m.group(1).strip() if m else None

    ver = _field("Version")
    # Also tolerate legacy/custom banner lines like "VyOS 1.5-rolling-2026..."
    if not ver:
        m = re.search(r"VyOS\s+([\w.\-+]+)", t)
        ver = m.group(1) if m else None
    hw = _field("Hardware model") or _field("Hardware S/N") or "VyOS"
    arch = _field("Architecture")
    boot = _field("Boot via")
    release_train = _field("Release train")
    return {
        "version": ver,
        "release": ver,
        "release_train": release_train,
        "model": hw,
        "architecture": arch,
        "boot_via": boot,
        "platform": "vyos",
    }


def parse_hostname(text: str) -> str | None:
    """Extract hostname from `show host name` or `show configuration commands | match host-name`."""
    t = str(text or "").strip()
    if not t:
        return None
    m = re.search(r"set\s+system\s+host-name\s+['\"]?([A-Za-z0-9._-]+)['\"]?", t)
    if m:
        return m.group(1)
    # `show host name` returns a single bare line
    lines = [ln.strip() for ln in t.splitlines() if ln.strip() and not ln.strip().startswith(("show ", "vyos@"))]
    if len(lines) == 1 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}", lines[0]):
        return lines[0]
    return None


def parse_uptime(text: str) -> dict[str, Any]:
    """Parse `show system uptime` -> {uptime, load_1m, load_5m, load_15m}."""
    t = str(text or "")
    up = re.search(r"Uptime:\s*([^\r\n]+)", t, re.I)
    if not up:
        up = re.search(r"\bup\s+([^,\r\n]+(?:,\s*\d+:\d+)?)", t)
    loads = re.search(r"Load averages?:\s*\n?\s*(?:1\s*minute:\s*([\d.]+))", t, re.I)
    l1 = l5 = l15 = None
    if loads:
        m1 = re.search(r"1\s*minute:\s*([\d.]+)", t, re.I)
        m5 = re.search(r"5\s*minutes?:\s*([\d.]+)", t, re.I)
        m15 = re.search(r"15\s*minutes?:\s*([\d.]+)", t, re.I)
        l1 = float(m1.group(1)) if m1 else None
        l5 = float(m5.group(1)) if m5 else None
        l15 = float(m15.group(1)) if m15 else None
    else:
        ml = re.search(r"load average:\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)", t, re.I)
        if ml:
            l1, l5, l15 = float(ml.group(1)), float(ml.group(2)), float(ml.group(3))
    return {
        "uptime": up.group(1).strip() if up else None,
        "load_1m": l1,
        "load_5m": l5,
        "load_15m": l15,
    }


def parse_memory(text: str) -> dict[str, Any] | None:
    """Parse `show system memory` -> {total_mb, used_mb, free_mb, used_pct}."""
    t = str(text or "")
    def _mb(val: str, unit: str) -> float:
        n = float(val)
        u = unit.lower()
        if u.startswith("g"):
            return n * 1024.0
        if u.startswith("k"):
            return n / 1024.0
        if u in ("b", "bytes"):
            return n / (1024.0 * 1024.0)
        return n

    tot_m = re.search(r"Total:\s*([\d.]+)\s*([KMG]?i?B|MB|GB|KB|bytes)?", t, re.I)
    used_m = re.search(r"Used:\s*([\d.]+)\s*([KMG]?i?B|MB|GB|KB|bytes)?", t, re.I)
    free_m = re.search(r"Free:\s*([\d.]+)\s*([KMG]?i?B|MB|GB|KB|bytes)?", t, re.I)
    if tot_m and used_m:
        tot = _mb(tot_m.group(1), tot_m.group(2) or "MB")
        used = _mb(used_m.group(1), used_m.group(2) or "MB")
        free = _mb(free_m.group(1), free_m.group(2) or "MB") if free_m else max(0.0, tot - used)
        pct = round(100.0 * used / tot, 1) if tot > 0 else 0.0
        return {
            "total": int(tot * 1024 * 1024),
            "used": int(used * 1024 * 1024),
            "total_mb": round(tot, 1),
            "used_mb": round(used, 1),
            "free_mb": round(free, 1),
            "used_pct": pct,
        }
    # Fallback: Linux `free -m` style line ("Mem: 4096 1024 3072 ...")
    fm = re.search(r"^Mem:\s+(\d+)\s+(\d+)\s+(\d+)", t, re.M)
    if fm:
        tot, used, free = float(fm.group(1)), float(fm.group(2)), float(fm.group(3))
        pct = round(100.0 * used / tot, 1) if tot > 0 else 0.0
        return {
            "total": int(tot * 1024 * 1024),
            "used": int(used * 1024 * 1024),
            "total_mb": tot,
            "used_mb": used,
            "free_mb": free,
            "used_pct": pct,
        }
    return None


def parse_cpu(text: str) -> dict[str, Any]:
    """Parse `show system cpu` or uptime load -> {cores, model, five_minutes, one_minute}."""
    t = str(text or "")
    cores = re.search(r"CPU\(s\):\s*(\d+)", t, re.I)
    model = re.search(r"Model name:\s*(.+)", t, re.I)
    idle = re.search(r"(\d+(?:\.\d+)?)\s*%?\s*id", t, re.I)
    busy = round(100.0 - float(idle.group(1)), 1) if idle else None
    return {
        "cores": int(cores.group(1)) if cores else None,
        "model": model.group(1).strip() if model else None,
        "five-minutes": busy,
        "one-minute": busy,
        "five-seconds": busy,
    }


def parse_interfaces(text: str) -> list[dict[str, Any]]:
    """Parse VyOS `show interfaces` summary table into rows:
    [{interface, ip, addresses, mac, vrf, mtu, state, admin, oper, up, description}].

    Handles both VyOS 1.4 and 1.5 rolling column layouts:
      Interface  IP Address       MAC                VRF      MTU  S/L  Description
      eth0       172.30.0.10/24   02:42:ac:1e:00:0a  default  1500 u/u  Management
      lo         127.0.0.1/8                         default  65536 u/u
                 ::1/128
    """
    rows: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    in_table = False

    for raw in str(text or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if re.match(r"^-{4,}", line.strip()):
            in_table = True
            continue
        if re.match(r"^\s*Interface\s+IP\s+Address", line, re.I):
            in_table = True
            continue
        if line.strip().startswith(("Codes:", "show ", "vyos@")):
            continue

        # Continuation line (secondary IPv4/IPv6 address indented under previous interface)
        if raw[:1].isspace() and cur is not None:
            tok = line.strip().split()[0]
            if "/" in tok or ":" in tok:
                cur["addresses"].append(tok)
                if cur["ip"] == "unassigned":
                    cur["ip"] = tok
            continue

        if not in_table and not re.match(r"^(eth|lo|dum|br|wg|tun|vti|bond|vlan|pim|gnv|vxlan|pppoe|erspan)\S*\s+", line):
            continue

        # Match S/L state token (e.g. u/u, u/D, A/D, D/D)
        sl_m = re.search(r"\b([uAdD])/([uAdD])\b", line)
        if not sl_m:
            continue

        admin_c, link_c = sl_m.group(1), sl_m.group(2)
        left = line[:sl_m.start()].strip()
        desc = line[sl_m.end():].strip()
        toks = left.split()
        if not toks:
            continue

        iface = toks[0]
        rest = toks[1:]
        ip = "unassigned"
        mac = None
        vrf = "default"
        mtu = None

        for tok in rest:
            if tok == "-":
                continue
            elif re.fullmatch(r"[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}", tok):
                mac = tok.lower()
            elif "/" in tok or re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", tok):
                if ip == "unassigned":
                    ip = tok
            elif tok.isdigit() and 68 <= int(tok) <= 65536:
                mtu = int(tok)
            else:
                vrf = tok

        admin_up = admin_c.lower() == "u"
        link_up = link_c.lower() == "u"
        cur = {
            "interface": iface,
            "ip": ip,
            "addresses": [] if ip == "unassigned" else [ip],
            "mac": mac,
            "vrf": vrf,
            "mtu": mtu,
            "state": f"{admin_c}/{link_c}",
            "admin": "up" if admin_up else "administratively down",
            "oper": "if-oper-state-ready" if (admin_up and link_up) else "down",
            "status": "up" if admin_up else "administratively down",
            "protocol": "up" if link_up else "down",
            "up": admin_up and link_up,
            "description": desc,
        }
        rows.append(cur)
    return rows


def parse_interface_counters(text: str) -> list[dict[str, Any]]:
    """Parse VyOS `show interfaces detail` or `show interfaces counters` per-interface RX/TX stats."""
    out: list[dict[str, Any]] = []
    # Split blocks starting with "<ifname>:" or "<ifname>@..."
    blocks = re.split(r"(?m)^(?=[A-Za-z][\w.-]*(?:@\S+)?:\s+<)", str(text or ""))
    for blk in blocks:
        hdr = re.match(r"^([A-Za-z][\w.-]*)(?:@\S+)?:\s+<([^>]*)>", blk)
        if not hdr:
            continue
        name, flags = hdr.group(1), hdr.group(2)
        up = "UP" in flags.split(",") and "LOWER_UP" in flags.split(",")
        rx_m = re.search(r"RX:\s+bytes\s+packets\s+errors\s+dropped\s+\S+\s+\S+\s*\n\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", blk)
        tx_m = re.search(r"TX:\s+bytes\s+packets\s+errors\s+dropped\s+\S+\s+\S+\s*\n\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", blk)
        entry = {
            "interface": name,
            "up": up,
            "in_octets": int(rx_m.group(1)) if rx_m else 0,
            "in_packets": int(rx_m.group(2)) if rx_m else 0,
            "in_errors": int(rx_m.group(3)) if rx_m else 0,
            "in_drops": int(rx_m.group(4)) if rx_m else 0,
            "out_octets": int(tx_m.group(1)) if tx_m else 0,
            "out_packets": int(tx_m.group(2)) if tx_m else 0,
            "out_errors": int(tx_m.group(3)) if tx_m else 0,
            "out_drops": int(tx_m.group(4)) if tx_m else 0,
        }
        entry["total_errors"] = entry["in_errors"] + entry["out_errors"] + entry["in_drops"] + entry["out_drops"]
        out.append(entry)
    return out


def parse_bgp_summary(text: str) -> dict[str, Any]:
    """Parse VyOS/FRR `show ip bgp summary` (and `show bgp summary`)."""
    t = str(text or "")
    rid = re.search(r"BGP router identifier\s+(\d{1,3}(?:\.\d{1,3}){3}),\s*local AS number\s+(\d+)", t)
    neighbours: list[dict[str, Any]] = []
    # FRR BGP summary columns: Neighbor V AS MsgRcvd MsgSent TblVer InQ OutQ Up/Down State/PfxRcd [PfxSnt] [Desc]
    pat = re.compile(
        r"^\s*(\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]+)\s+4\s+(\d+)\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+(\S+)\s+(\S+)",
        re.M,
    )
    for m in pat.finditer(t):
        state_tok = m.group(4)
        up = state_tok.isdigit()
        neighbours.append({
            "id": m.group(1),
            "as": int(m.group(2)),
            "uptime": m.group(3),
            "state": "Established" if up else state_tok,
            "prefixes": int(state_tok) if up else 0,
            "up": up,
            "detail": f"{state_tok} prefixes (up {m.group(3)})" if up else f"{state_tok} ({m.group(3)})",
        })
    return {
        "router_id": rid.group(1) if rid else None,
        "as": int(rid.group(2)) if rid else None,
        "neighbours": neighbours,
    }


def parse_ospf_neighbors(text: str) -> list[dict[str, Any]]:
    """Parse VyOS/FRR `show ip ospf neighbor`."""
    out: list[dict[str, Any]] = []
    # Neighbor ID  Pri  State  Up Time  Dead Time  Address  Interface  RXmtL RqstL DBsmL
    # or: Neighbor ID  Pri  State  Dead Time  Address  Interface ...
    for line in str(text or "").splitlines():
        m = re.match(
            r"^\s*(\d{1,3}(?:\.\d{1,3}){3})\s+(\d+)\s+(\S+(?:/\S+)?)\s+.*?(\d{1,3}(?:\.\d{1,3}){3})\s+([A-Za-z][\w.:/-]+)",
            line,
        )
        if not m:
            continue
        state = m.group(3)
        iface = m.group(5).split(":")[0]
        out.append({
            "id": m.group(1),
            "priority": int(m.group(2)),
            "state": state,
            "address": m.group(4),
            "interface": iface,
            "up": state.upper().startswith("FULL"),
            "detail": f"{m.group(4)} on {iface}",
        })
    return out


def parse_isis_neighbors(text: str) -> list[dict[str, Any]]:
    """Parse VyOS/FRR `show isis neighbor`."""
    out: list[dict[str, Any]] = []
    for line in str(text or "").splitlines():
        m = re.match(r"^\s*(\S+)\s+(\S+)\s+(L1|L2|L1L2)\s+(Up|Init|Down)\s+(\S+)", line, re.I)
        if not m:
            continue
        st = m.group(4).upper()
        out.append({
            "id": m.group(1),
            "interface": m.group(2),
            "level": m.group(3).upper(),
            "state": st,
            "up": st == "UP",
            "detail": f"{m.group(3).upper()} on {m.group(2)} (hold {m.group(5)}s)",
        })
    return out


def parse_route_summary(text: str) -> dict[str, int]:
    """Parse VyOS/FRR `show ip route summary` -> {connected, static, ospf, bgp, isis, kernel, total}."""
    out: dict[str, int] = {}
    for line in str(text or "").splitlines():
        m = re.match(r"^\s*(connected|static|kernel|ospf|bgp|isis|rip|ebgp|ibgp|table|local)\b.*?(\d+)\s+(\d+)\s*$", line, re.I)
        if m:
            src = m.group(1).lower()
            out[src] = out.get(src, 0) + int(m.group(2))
            continue
        tm = re.match(r"^\s*Totals?\s+(\d+)", line, re.I)
        if tm:
            out["total"] = int(tm.group(1))
    if "total" not in out and out:
        out["total"] = sum(out.values())
    return out


def parse_vrf_table(text: str) -> list[dict[str, Any]]:
    """Parse VyOS `show vrf` -> [{name, table, state, interfaces}]."""
    out: list[dict[str, Any]] = []
    for line in str(text or "").splitlines():
        s = line.strip()
        if not s or s.startswith(("-", "Name", "show ", "vyos@")):
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s+(up|down|active)\s+(\d+)\s*(.*)$", s, re.I)
        if m:
            ifaces = [x.strip(",") for x in m.group(4).split() if x.strip(",")]
            out.append({
                "name": m.group(1),
                "state": m.group(2).lower(),
                "table": int(m.group(3)),
                "rd": f"table:{m.group(3)}",
                "interfaces": ifaces,
            })
    return out


def parse_firewall_summary(text: str) -> dict[str, Any]:
    """Parse VyOS `show firewall summary` or `show configuration commands | match firewall`."""
    t = str(text or "")
    chains: list[dict[str, Any]] = []
    for m in re.finditer(r"^\s*(ipv4|ipv6|bridge)\s+(\S+(?:\s+filter)?)\s+(accept|drop|return|jump\s+\S+)\s+(\d+)\s*$", t, re.M | re.I):
        chains.append({
            "family": m.group(1).lower(),
            "hook": m.group(2),
            "default_action": m.group(3),
            "rules": int(m.group(4)),
        })
    # Fallback: count `set firewall` config commands
    rule_ids = set(re.findall(r"set\s+firewall\s+(?:ipv4|ipv6|bridge)\s+\S+\s+\S+\s+rule\s+(\d+)", t))
    groups = sorted(set(re.findall(r"set\s+firewall\s+group\s+\S+\s+(\S+)", t)))
    return {
        "configured": bool(chains or rule_ids or "set firewall" in t),
        "chains": chains,
        "rule_count": sum(c["rules"] for c in chains) if chains else len(rule_ids),
        "groups": groups,
    }


def parse_nat_rules(text: str) -> list[dict[str, Any]]:
    """Parse VyOS `show nat source rules` or `show nat destination rules`."""
    rules: list[dict[str, Any]] = []
    for line in str(text or "").splitlines():
        s = line.strip()
        if not s or s.startswith(("-", "Rule", "show ", "vyos@")):
            continue
        m = re.match(r"^(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*(.*)$", s)
        if m:
            rules.append({
                "rule": int(m.group(1)),
                "source": m.group(2),
                "destination": m.group(3),
                "outbound_or_inbound": m.group(4),
                "translation": m.group(5),
                "detail": m.group(6).strip(),
            })
    return rules


def parse_ntp(text: str) -> dict[str, Any]:
    """Parse VyOS `show ntp` (chronyc sources/tracking output)."""
    t = str(text or "")
    peers: list[dict[str, Any]] = []
    synced_peer = None
    for line in t.splitlines():
        # chronyc sources: ^* time.cloudflare.com  3  6  377  12  -123us[ -140us] +/- 15ms
        m = re.match(r"^\s*([#^=][*+?x~-])\s+(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(.*)$", line)
        if m:
            sym = m.group(1)
            selected = "*" in sym
            if selected:
                synced_peer = m.group(2)
            peers.append({
                "mode": sym,
                "server": m.group(2),
                "stratum": int(m.group(3)),
                "poll": int(m.group(4)),
                "reach": m.group(5),
                "selected": selected,
                "detail": m.group(7).strip(),
            })
    return {
        "synchronized": synced_peer is not None,
        "selected": synced_peer,
        "peers": peers,
    }


def parse_lldp_detail(text: str) -> list[dict[str, Any]]:
    """Parse VyOS `show lldp neighbors detail` (lldpctl output)."""
    out: list[dict[str, Any]] = []
    for blk in re.split(r"(?m)^-{6,}\s*$", str(text or "")):
        iface_m = re.search(r"Interface:\s*([^,\s]+)", blk)
        if not iface_m:
            continue
        def _g(pat: str) -> str | None:
            m = re.search(pat, blk, re.M)
            return m.group(1).strip() if m else None
        ttl_s = _g(r"TTL:\s*(\d+)")
        out.append({
            "local_if": iface_m.group(1),
            "chassis": _g(r"ChassisID:\s*(?:mac|ip|local)\s+(\S+)") or _g(r"ChassisID:\s*(\S+)"),
            "system": _g(r"SysName:\s*(.+)"),
            "port_id": _g(r"PortID:\s*(?:ifname|mac|local)\s+(\S+)") or _g(r"PortID:\s*(\S+)"),
            "port_desc": _g(r"PortDescr:\s*(.+)"),
            "mgmt": _g(r"MgmtIP:\s*(\S+)"),
            "caps": _g(r"Capability:\s*(.+)"),
            "ttl_s": int(ttl_s) if ttl_s and ttl_s.isdigit() else None,
        })
    return out


def parse_ping_linux(text: str) -> dict[str, Any] | None:
    """Parse VyOS/Linux iputils `ping` output."""
    t = str(text or "")
    stats = re.search(r"(\d+)\s+packets transmitted,\s+(\d+)\s+received.*?(\d+(?:\.\d+)?)%\s+packet loss", t)
    if not stats:
        return None
    sent, recvd, loss = int(stats.group(1)), int(stats.group(2)), float(stats.group(3))
    rtt = re.search(r"(?:rtt|round-trip)\s+min/avg/max(?:/\w+)?\s*=\s*([\d.]+)/([\d.]+)/([\d.]+)", t)
    return {
        "sent": sent,
        "received": recvd,
        "success_pct": round(100.0 - loss, 1),
        "loss_pct": loss,
        "min_ms": float(rtt.group(1)) if rtt else None,
        "avg_ms": float(rtt.group(2)) if rtt else None,
        "max_ms": float(rtt.group(3)) if rtt else None,
    }


def parse_traceroute_linux(text: str) -> dict[str, Any] | None:
    """Parse VyOS/Linux `traceroute` output."""
    t = str(text or "")
    head = re.search(r"traceroute to\s+(\S+)\s+\(([^)]+)\)", t, re.I)
    hops: list[dict[str, Any]] = []
    for line in t.splitlines():
        m = re.match(r"^\s*(\d{1,2})\s+(.*\S)\s*$", line)
        if not m:
            continue
        hop_num = int(m.group(1))
        body = m.group(2)
        addrs = list(dict.fromkeys(re.findall(r"\b(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]{3,})\b", body)))
        rtts = [float(x) for x in re.findall(r"([\d.]+)\s*ms", body)]
        stars = body.split().count("*")
        flags = re.findall(r"![A-Z]", body)
        hops.append({"hop": hop_num, "addrs": addrs, "rtt_ms": rtts, "stars": stars, "flags": flags})
    if not hops:
        return None
    target = head.group(2) if head else None
    reached = bool(target and target in hops[-1]["addrs"])
    silent_from = None
    silent_tail = 0
    for h in reversed(hops):
        if not h["addrs"]:
            silent_tail += 1
        else:
            break
    if silent_tail >= 1 and not reached:
        silent_from = hops[len(hops) - silent_tail]["hop"]
    return {
        "target": target,
        "hops": hops,
        "reached": reached,
        "silent_from": silent_from,
        "unreachable_flag": sorted({f for h in hops for f in h["flags"]}),
    }
