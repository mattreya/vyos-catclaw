"""Pure helpers for `/edge` interface cards on VyOS: parses `show interfaces` and counter rows."""
from __future__ import annotations
import vyos_parse

COUNTER_KEYS = ("in-octets", "out-octets", "in-errors", "out-errors", "in-discards", "out-discards")


def parse_ip_interface_brief(text):
    """Parse VyOS `show interfaces` into rows [{interface, ip, ok, method, status, protocol, up}]."""
    out = []
    for r in vyos_parse.parse_interfaces(text):
        out.append({
            "interface": r["interface"],
            "ip": r["ip"],
            "ok": "YES",
            "method": r["vrf"],
            "status": r["status"],
            "protocol": r["protocol"],
            "up": r["up"],
            "mtu": r["mtu"],
            "description": r["description"],
        })
    return out


def l3_view(text, show_unassigned=False):
    rows = parse_ip_interface_brief(text)
    shown = [r for r in rows if show_unassigned or r["ip"] != "unassigned"]
    return {
        "rows": shown,
        "total": len(rows),
        "assigned": sum(1 for r in rows if r["ip"] != "unassigned"),
    }


def counter_rows(interfaces):
    """Normalize VyOS interface counter dicts into compact dashboard rows."""
    out = []
    for r in interfaces or []:
        if not isinstance(r, dict) or not (r.get("name") or r.get("interface")):
            continue
        name = r.get("name") or r.get("interface")
        c = r.get("counters") or {
            "in-octets": r.get("in_octets"),
            "out-octets": r.get("out_octets"),
            "in-errors": r.get("in_errors"),
            "out-errors": r.get("out_errors"),
            "in-discards": r.get("in_drops"),
            "out-discards": r.get("out_drops"),
        }
        oper = str(r.get("oper") or ("if-oper-state-ready" if r.get("up") else "down"))
        up = bool(r.get("up")) if "up" in r else ("ready" in oper)
        out.append({
            "name": name,
            "oper": oper,
            "admin": str(r.get("admin") or ("up" if up else "down")),
            "up": up,
            "counters": {
                k: (c.get(k) if c.get(k) is None or isinstance(c.get(k), str) or c.get(k) < 1 << 53 else str(c.get(k)))
                for k in COUNTER_KEYS
            },
        })
    return out
