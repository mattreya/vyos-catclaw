"""VyOS network diagnostics for CatClaw-VyOS: ping, traceroute, route/ARP lookup, and interface error counters.

All probes are strictly bounded, rate-limited, allow-listed by `policy.check_diag` / `policy.check_show`,
and recorded in the CatClaw audit trail.
"""
from __future__ import annotations
import ipaddress
import re
import threading
import time
from collections import deque
from device import DeviceError
from policy import PolicyError, check_show, check_diag, is_forbidden, is_protected
import vyos_parse

REPEAT_MIN, REPEAT_MAX, REPEAT_DEFAULT = 1, 20, 5
SIZE_MIN, SIZE_MAX, SIZE_DEFAULT = 36, 1500, 100
PING_TIMEOUT = 2
TTL_MIN, TTL_MAX, TTL_DEFAULT = 1, 30, 15
TRACE_TIMEOUT = 1
RAW_MAX = 4000
HISTORY_MAX = 20
WAIT_CAP_S = 50
CARD_CACHE_S = 60

_CHARS = re.compile(r"^[A-Za-z0-9.:-]{1,253}$")
_HOST = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.?$")
_VRF = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_IFNAME = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,30}$")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_LONG_TOKEN = re.compile(r"[A-Za-z0-9+/_=-]{40,}")


def valid_target(target) -> str:
    t = str(target if target is not None else "").strip()
    if not _CHARS.match(t) or t.startswith("-") or ".." in t:
        raise PolicyError("bad_target", "Give one IPv4/IPv6 address or a plain hostname.")
    if is_forbidden(t) or is_protected(t):
        raise PolicyError("protected_target", "That target is not permitted.")
    if ":" in t:
        try:
            ip = ipaddress.IPv6Address(t)
        except ValueError:
            raise PolicyError("bad_target", "That is not a valid IPv6 address.")
    elif re.fullmatch(r"[0-9.]+", t):
        try:
            ip = ipaddress.IPv4Address(t)
        except ValueError:
            raise PolicyError("bad_target", "That is not a valid IPv4 address.")
    else:
        if not _HOST.match(t):
            raise PolicyError("bad_target", "That is not a valid hostname.")
        return t
    if ip.is_unspecified or ip.is_multicast or ip.is_reserved or ip.is_loopback:
        raise PolicyError("bad_target", "Unspecified, loopback, multicast and reserved addresses are not valid targets.")
    return str(ip)


def valid_literal_ip(target) -> str:
    t = valid_target(target)
    try:
        ipaddress.ip_address(t)
    except ValueError:
        raise PolicyError("bad_target", "This lookup needs a literal IP address, not a hostname.")
    return t


def valid_vrf(vrf):
    if vrf in (None, ""):
        return None
    v = str(vrf).strip()
    if not _VRF.match(v):
        raise PolicyError("bad_vrf", "A VRF name is letters, digits, underscore or hyphen (max 32 chars).")
    if is_protected(v) or is_forbidden(v):
        raise PolicyError("protected_vrf", "That VRF is not available for diagnostics.")
    return v


def bounded(value, lo, hi, default, what):
    if value in (None, ""):
        return default
    if isinstance(value, bool) or not re.fullmatch(r"\d{1,6}", str(value).strip()):
        raise PolicyError("bad_param", f"{what} must be a whole number from {lo} to {hi}.")
    n = int(str(value).strip())
    if not lo <= n <= hi:
        raise PolicyError("bad_param", f"{what} must be from {lo} to {hi}.")
    return n


def valid_ifname(name) -> str:
    n = str(name if name is not None else "").strip()
    if not _IFNAME.match(n):
        raise PolicyError("bad_interface", "Give one VyOS interface name such as eth0, eth1, dum0, or wg0.")
    return n


def build_ping(target, vrf=None, repeat=None, size=None):
    t, v = valid_target(target), valid_vrf(vrf)
    r = bounded(repeat, REPEAT_MIN, REPEAT_MAX, REPEAT_DEFAULT, "repeat")
    s = bounded(size, SIZE_MIN, SIZE_MAX, SIZE_DEFAULT, "size")
    cmd = f"ping {t} count {r} size {s}" + (f" vrf {v}" if v else "")
    return check_diag(cmd), {"target": t, "vrf": v, "repeat": r, "size": s, "wait": min(WAIT_CAP_S, r * PING_TIMEOUT + 5)}


def build_trace(target, vrf=None, max_ttl=None):
    t, v = valid_target(target), valid_vrf(vrf)
    m = bounded(max_ttl, TTL_MIN, TTL_MAX, TTL_DEFAULT, "max_ttl")
    cmd = f"traceroute {t} numeric max-ttl {m}" + (f" vrf {v}" if v else "")
    return check_diag(cmd), {"target": t, "vrf": v, "max_ttl": m, "wait": min(WAIT_CAP_S, m * 2 * TRACE_TIMEOUT + 6)}


def clean(text, command=None, cap=RAW_MAX) -> str:
    t = _CTRL.sub("", str(text or "").replace("\r", ""))
    t = _LONG_TOKEN.sub("[redacted]", t).strip("\n")
    return t if len(t) <= cap else t[:cap] + "\n[truncated]"


def parse_ping(text):
    return vyos_parse.parse_ping_linux(text)


def parse_trace(text):
    return vyos_parse.parse_traceroute_linux(text)


def parse_transceiver(text):
    return {"ports": {}}


def tdr_interface(name):
    raise PolicyError("not_supported", "TDR cable diagnostics are not supported on VyOS virtual interfaces.")


def build_tdr_cli(iface):
    raise PolicyError("not_supported", "TDR cable diagnostics are not supported on VyOS virtual interfaces.")


class _RateLimiter:
    def __init__(self, min_gap_s=3.0, per_minute=20, clock=time.monotonic):
        self.min_gap, self.per_minute, self.clock = min_gap_s, per_minute, clock
        self._lock = threading.Lock()
        self._times: deque[float] = deque()

    def take(self):
        with self._lock:
            now = self.clock()
            while self._times and now - self._times[0] > 60.0:
                self._times.popleft()
            if self._times and now - self._times[-1] < self.min_gap:
                raise PolicyError("rate_limited", "Diagnostics probes are rate-limited; wait a few seconds.")
            if len(self._times) >= self.per_minute:
                raise PolicyError("rate_limited", "Diagnostics probe limit (20/min) reached.")
            self._times.append(now)


class DiagService:
    def __init__(self, rt):
        self.rt = rt
        self.limiter = _RateLimiter()
        self.history: deque[dict] = deque(maxlen=HISTORY_MAX)
        self._err_cache = (0.0, None)

    def _audit(self, action, session, target, ok=True, **extra):
        if getattr(self.rt, "audit", None):
            self.rt.audit.record(
                f"diag.{action}",
                "ok" if ok else "failed",
                actor=(session or {}).get("user", "unknown"),
                target=str(target or ""),
                session=(session or {}).get("id"),
                **extra,
            )

    def ping(self, session, target, vrf=None, repeat=None, size=None) -> dict:
        cmd, meta = build_ping(target, vrf, repeat, size)
        self.limiter.take()
        try:
            raw = clean(self.rt.device().diag(cmd, wait=meta["wait"]), cmd)
            parsed = parse_ping(raw)
            res = {"ok": True, "kind": "ping", "command": cmd, **meta, "parsed": parsed, "raw": raw, "at": time.time()}
            self.history.appendleft({k: res[k] for k in ("kind", "target", "vrf", "parsed", "at")})
            self._audit("ping", session, meta["target"], ok=True)
            return res
        except DeviceError as exc:
            self._audit("ping", session, meta["target"], ok=False, error=exc.code)
            return {"ok": False, "code": exc.code, "message": exc.message}

    def trace(self, session, target, vrf=None, max_ttl=None) -> dict:
        cmd, meta = build_trace(target, vrf, max_ttl)
        self.limiter.take()
        try:
            raw = clean(self.rt.device().diag(cmd, wait=meta["wait"]), cmd)
            parsed = parse_trace(raw)
            res = {"ok": True, "kind": "trace", "command": cmd, **meta, "parsed": parsed, "raw": raw, "at": time.time()}
            self.history.appendleft({k: res[k] for k in ("kind", "target", "vrf", "parsed", "at")})
            self._audit("trace", session, meta["target"], ok=True)
            return res
        except DeviceError as exc:
            self._audit("trace", session, meta["target"], ok=False, error=exc.code)
            return {"ok": False, "code": exc.code, "message": exc.message}

    def lookup(self, session, target, vrf=None) -> dict:
        ip = valid_literal_ip(target)
        v = valid_vrf(vrf)
        dev = self.rt.device()
        is_v6 = ":" in ip
        rt_cmd = (f"show ipv6 route vrf {v} {ip}" if v else f"show ipv6 route {ip}") if is_v6 else (
            f"show ip route vrf {v} {ip}" if v else f"show ip route {ip}"
        )
        arp_cmd = "show ipv6 neighbors" if is_v6 else "show arp"
        try:
            rt_raw = clean(dev.show(check_show(rt_cmd)))
            arp_raw = clean(dev.show(check_show(arp_cmd)))
            arp_hits = [ln for ln in arp_raw.splitlines() if ip in ln]
            res = {
                "ok": True,
                "kind": "lookup",
                "target": ip,
                "vrf": v,
                "route_raw": rt_raw,
                "arp_matches": arp_hits[:10],
                "at": time.time(),
            }
            self._audit("lookup", session, ip, ok=True)
            return res
        except DeviceError as exc:
            self._audit("lookup", session, ip, ok=False, error=exc.code)
            return {"ok": False, "code": exc.code, "message": exc.message}

    def optics(self, session, interface=None) -> dict:
        return {"ok": True, "available": False, "message": "Transceiver DOM optics are not exposed on virtual VyOS interfaces.", "ports": {}}

    def errors(self, session, interface=None) -> dict:
        iface = valid_ifname(interface) if interface else None
        now = time.time()
        if not iface and self._err_cache[1] is not None and now - self._err_cache[0] < CARD_CACHE_S:
            return self._err_cache[1]
        cmd = f"show interfaces ethernet {iface}" if (iface and iface.startswith("eth")) else "show interfaces detail"
        try:
            raw = clean(self.rt.device().show(check_show(cmd)))
            rows = vyos_parse.parse_interface_counters(raw)
            if iface:
                rows = [r for r in rows if r["interface"] == iface]
            rows.sort(key=lambda r: r["total_errors"], reverse=True)
            res = {"ok": True, "interfaces": rows, "at": now}
            if not iface:
                self._err_cache = (now, res)
            self._audit("errors", session, iface or "all", ok=True)
            return res
        except DeviceError as exc:
            return {"ok": False, "code": exc.code, "message": exc.message}


def service(rt) -> DiagService:
    svc = getattr(rt, "_diag_svc", None)
    if svc is None:
        svc = rt._diag_svc = DiagService(rt)
    return svc
