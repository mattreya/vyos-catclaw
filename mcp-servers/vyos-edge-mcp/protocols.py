"""VyOS/FRR routing-protocol watcher and health checks for CatClaw-VyOS."""
from __future__ import annotations
import re
import threading
import time
import vyos_parse as VP

PROTOCOLS = ("bgp", "ospf", "isis")
_SHOW = {
    "bgp": "show ip bgp summary",
    "ospf": "show ip ospf neighbor",
    "isis": "show isis neighbor",
}


def configured(config_lines: str) -> set[str]:
    """Detect configured routing protocols from VyOS `show configuration commands`."""
    found = set()
    for m in re.finditer(r"^\s*set\s+protocols\s+(bgp|ospf|ospfv3|isis)\b", str(config_lines or ""), re.M | re.I):
        p = m.group(1).lower()
        found.add("ospf" if p == "ospfv3" else p)
    return found


def parse_bgp(text: str) -> list:
    return VP.parse_bgp_summary(text)["neighbours"]


def parse_ospf(text: str) -> list:
    return VP.parse_ospf_neighbors(text)


def parse_isis(text: str) -> list:
    return VP.parse_isis_neighbors(text)


def parse_eigrp(text: str) -> list:
    return []


_PARSE = {"bgp": parse_bgp, "ospf": parse_ospf, "isis": parse_isis}


class ProtocolWatch:
    """Cached, read-only view of the VyOS router's FRR routing protocols."""

    def __init__(self, run, ttl=20):
        self._refresh = threading.Lock()
        self.run, self.ttl, self._at, self._val = run, ttl, 0.0, {}

    def snapshot(self, force=False) -> dict:
        with self._refresh:
            return self._snapshot(force)

    def _snapshot(self, force=False) -> dict:
        if not force and time.time() - self._at < self.ttl:
            return self._val
        val = {}
        try:
            cfg = self.run("show configuration commands | match ^set protocols")
            names = configured(cfg)
            for p in PROTOCOLS:
                if p in names:
                    nbrs = _PARSE[p](self.run(_SHOW[p]))
                    val[p] = {
                        "configured": True,
                        "neighbors": nbrs,
                        "up": sum(1 for n in nbrs if n["up"]),
                        "total": len(nbrs),
                    }
        except Exception as exc:
            val = {"_error": f"{type(exc).__name__}: {str(exc)[:120]}"}
        self._at, self._val = time.time(), val
        return val


def _t(ok, detail, warn=False):
    return {"status": "pass" if ok else ("warn" if warn else "fail"), "detail": detail}


def run_tests(rt, which=None) -> dict:
    """Run named, read-only health checks against the live VyOS Edge state."""
    st = getattr(getattr(rt, "restconf", None), "latest", {}) or {}
    feeds = rt.feeds.status()
    cpu = (st.get("cpu") or {}).get("five-minutes")
    mem = (st.get("memory") or {}).get("used_pct")
    ifs = st.get("interfaces") or {}
    tests = {
        "cpu": lambda: _t(cpu is not None and cpu < 70, f"5-minute CPU/load {cpu}% (limit 70%)")
        if cpu is not None
        else _t(False, "no CPU reading yet", True),
        "memory": lambda: _t(mem is not None and mem < 85, f"memory {mem}% used (limit 85%)")
        if mem is not None
        else _t(False, "no memory reading yet", True),
        "feeds": lambda: _t(
            all(v["status"] == "ok" for v in feeds.values()),
            ", ".join(f"{k} {v['status']}" for k, v in feeds.items()),
        ),
        "interfaces": lambda: _t(
            bool(ifs),
            f"{sum(1 for v in ifs.values() if v.get('up') or 'ready' in str(v.get('oper', '')))} of {len(ifs)} interfaces up",
            warn=not ifs,
        ),
    }
    ids = [w for w in (which or tests) if w in tests]
    return {i: tests[i]() for i in ids}


TEST_CATALOG = [
    {"id": "cpu", "title": "CPU / load under 70% (5 min)"},
    {"id": "memory", "title": "Memory under 85%"},
    {"id": "feeds", "title": "Event and polling feeds healthy"},
    {"id": "interfaces", "title": "VyOS interface inventory readable"},
]


def cli_error(text) -> str | None:
    """Detect VyOS operational CLI errors ('Invalid command', 'is not configured', etc.)."""
    t = (text or "").strip()
    if not t:
        return "empty reply"
    first = t.splitlines()[0].strip()
    low = first.lower()
    if first.startswith("%") or low.startswith((
        "invalid command",
        "incomplete command",
        "ambiguous command",
        "configuration path",
        "command failed",
    )):
        return first[:140]
    return None


def parse_router_lines(text: str) -> dict:
    """Parse VyOS `set protocols ...` commands -> {bgp: [asn], ospf: [{pid, vrf}], isis: [tag]}."""
    out: dict = {}
    t = str(text or "")
    bgp = re.search(r"set\s+protocols\s+bgp\s+system-as\s+['\"]?(\d+)['\"]?", t)
    if bgp or re.search(r"set\s+protocols\s+bgp\b", t):
        out["bgp"] = [bgp.group(1) if bgp else "configured"]
    if re.search(r"set\s+protocols\s+ospf\b", t):
        out.setdefault("ospf", []).append({"pid": "default", "vrf": None})
    for vm in re.finditer(r"set\s+vrf\s+name\s+(\S+)\s+protocols\s+ospf\b", t):
        vname = vm.group(1)
        if not any(x.get("vrf") == vname for x in out.get("ospf", [])):
            out.setdefault("ospf", []).append({"pid": vname, "vrf": vname})
    if re.search(r"set\s+protocols\s+isis\b", t):
        out["isis"] = ["default"]
    return out


def parse_route_summary(text: str) -> dict:
    return VP.parse_route_summary(text)


def parse_lldp_detail(text: str) -> list:
    return VP.parse_lldp_detail(text)


def parse_vrf_table(text: str) -> list:
    return VP.parse_vrf_table(text)
