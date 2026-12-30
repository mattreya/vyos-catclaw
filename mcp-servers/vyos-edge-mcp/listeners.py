"""Always-on listeners for CatClaw-VyOS: syslog (UDP), SNMPv2c traps (UDP), and VyOS Poller (HTTPS API / SSH)."""
from __future__ import annotations
import asyncio
import threading
import time
from events import normalize_syslog
import vyos_parse

_LINK_TRAPS = {
    "1.3.6.1.6.3.1.1.5.3": ("linkDown", 3),
    "1.3.6.1.6.3.1.1.5.4": ("linkUp", 5),
    "1.3.6.1.6.3.1.1.5.1": ("coldStart", 4),
    "1.3.6.1.6.3.1.1.5.2": ("warmStart", 5),
    "1.3.6.1.6.3.1.1.5.5": ("authenticationFailure", 4),
}
_TRAP_OID = "1.3.6.1.6.3.1.1.4.1.0"
_SEV = ["emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"]


# ---- minimal BER decoder for SNMPv2c traps -------------------------------------------------
def _tlv(b, i):
    tag = b[i]; i += 1
    ln = b[i]; i += 1
    if ln & 0x80:
        n = ln & 0x7F; ln = int.from_bytes(b[i:i + n], "big"); i += n
    return tag, b[i:i + ln], i + ln


def _oid(v):
    first = v[0]; parts = [first // 40, first % 40]; acc = 0
    for x in v[1:]:
        acc = (acc << 7) | (x & 0x7F)
        if not x & 0x80:
            parts.append(acc); acc = 0
    return ".".join(map(str, parts))


def _val(tag, v):
    if tag == 0x06: return _oid(v)
    if tag in (0x02, 0x41, 0x42, 0x43, 0x46): return int.from_bytes(v, "big", signed=(tag == 0x02))
    if tag == 0x04: return v.decode(errors="replace")
    return v.hex()


def parse_trap(data: bytes):
    """Return {'version', 'community', 'varbinds': [(oid, value)]} or None if not a v1/v2c trap PDU."""
    try:
        _, msg, _ = _tlv(data, 0)
        _, ver, i = _tlv(msg, 0)
        _, com, i = _tlv(msg, i)
        ptag, pdu, _ = _tlv(msg, i)
        if ptag != 0xA7:
            return None
        j = 0
        for _ in range(3):
            _, _, j = _tlv(pdu, j)
        _, vbl, _ = _tlv(pdu, j)
        out, k = [], 0
        while k < len(vbl):
            _, vb, k = _tlv(vbl, k)
            _, o, p = _tlv(vb, 0)
            t, v, _ = _tlv(vb, p)
            out.append((_oid(o), _val(t, v)))
        return {"version": int.from_bytes(ver, "big"), "community": com.decode(errors="replace"), "varbinds": out}
    except (IndexError, ValueError):
        return None


def trap_event(parsed, source_ip, received_at=None):
    vbs = dict(parsed["varbinds"])
    oid = vbs.get(_TRAP_OID, "")
    name, sev = _LINK_TRAPS.get(oid, (oid or "trap", 5))
    dec = None
    try:
        import mibs
        dec = mibs.decode_trap(oid)
        mibs.remember(oid, dec, source_ip, received_at)
    except Exception:
        pass
    if dec:
        name, sev = dec["name"], dec["severity"]
    comp = next((f"ifIndex {v}" for o, v in parsed["varbinds"] if o.startswith("1.3.6.1.2.1.2.2.1.1.")), None)
    ev = {
        "received_at": received_at or time.time(),
        "source_feed": "snmp-trap",
        "severity": sev,
        "severity_name": _SEV[sev],
        "category": "snmp-trap",
        "component": comp,
        "message": f"SNMP trap {name} from {source_ip}",
        "time_uncertain": True,
        "dedup_hash": f"trap-{oid}-{comp}",
    }
    if dec:
        ev.update(mib=dec["mib"], explanation=dec["meaning"], trap_oid=oid)
    return ev


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, handler):
        self.handler = handler

    def datagram_received(self, data, addr):
        try:
            self.handler(data, addr)
        except Exception:
            pass


async def start_udp(handler, host, port):
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(lambda: _Udp(handler), local_addr=(host, port))
    return transport


class VyosPoller(threading.Thread):
    """Polls VyOS operational state (interfaces, CPU/load, memory, version) via VyosTransport (HTTPS API or SSH).

    Populates `latest` in the exact schema expected by `/edge`, `catclaw_health`, `capabilities`, and `protocols`:
      {
        "cpu": {"five-seconds": ..., "one-minute": ..., "five-minutes": ...},
        "memory": {"total": ..., "used": ..., "used_pct": ...},
        "temperature": [],
        "interfaces": {"eth0": {"oper": "if-oper-state-ready", "admin": "up", "ip": ..., "description": ...}},
        "version": {...},
        "uptime": {...},
        "at": <unix-ts>,
      }
    """

    def __init__(self, transport_factory, registry, events, interval_s=30):
        super().__init__(daemon=True)
        self.tf = transport_factory
        self.registry = registry
        self.events = events
        self.interval = max(5, int(interval_s or 30))
        self._stop_event = threading.Event()
        self.latest: dict = {}
        self._if_prev: dict[str, str] = {}
        self.last_error: str | None = None
        registry.register("vyos-poll", "vyos-poll", self.interval)

    def stop(self):
        self._stop_event.set()

    def _event(self, sev, component, message, key):
        self.events.add({
            "received_at": time.time(),
            "source_feed": "vyos-poll",
            "severity": sev,
            "severity_name": _SEV[sev],
            "category": "vyos-poll",
            "component": component,
            "message": message,
            "time_uncertain": False,
            "dedup_hash": key,
        })

    def poll_once(self, t=None):
        t = t or self.tf()
        ver = vyos_parse.parse_version(t.run("show version"))
        up = vyos_parse.parse_uptime(t.run("show system uptime"))
        mem = vyos_parse.parse_memory(t.run("show system memory"))
        cpu_info = vyos_parse.parse_cpu(t.run("show system cpu"))
        if_rows = vyos_parse.parse_interfaces(t.run("show interfaces"))

        # Derive approximate CPU % from 5-min load average / cores when idle% isn't printed
        cores = cpu_info.get("cores") or 1
        load5 = up.get("load_5m")
        load1 = up.get("load_1m")
        cpu_5m = cpu_info.get("five-minutes")
        if cpu_5m is None and load5 is not None:
            cpu_5m = min(100.0, round(100.0 * load5 / max(1, cores), 1))
        cpu_1m = cpu_info.get("one-minute")
        if cpu_1m is None and load1 is not None:
            cpu_1m = min(100.0, round(100.0 * load1 / max(1, cores), 1))

        self.latest["version"] = ver
        self.latest["uptime"] = up
        self.latest["cpu"] = {
            "five-seconds": cpu_1m,
            "one-minute": cpu_1m,
            "five-minutes": cpu_5m,
            "cores": cores,
            "model": cpu_info.get("model"),
        }
        if mem:
            self.latest["memory"] = mem
        self.latest["temperature"] = []

        ifaces = {}
        for row in if_rows:
            name = row["interface"]
            oper = row["oper"]
            ifaces[name] = {
                "oper": oper,
                "admin": row["admin"],
                "ip": row["ip"],
                "vrf": row["vrf"],
                "mtu": row["mtu"],
                "description": row["description"][:60],
                "up": row["up"],
            }
            before = self._if_prev.get(name)
            if before is not None and before != oper:
                self._event(
                    5 if "ready" in oper else 4,
                    name,
                    f"Interface {name} oper-status {before} -> {oper} (polled)",
                    f"if-{name}-{oper}",
                )
            self._if_prev[name] = oper

        self.latest["interfaces"] = ifaces
        self.latest["at"] = time.time()
        self.last_error = None
        self.registry.seen("vyos-poll")
        return self.latest

    def run(self):
        backoff = 2
        while not self._stop_event.is_set():
            try:
                self.poll_once()
                backoff = 2
                self._stop_event.wait(self.interval)
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                self._stop_event.wait(min(backoff, self.interval))
                backoff = min(backoff * 2, 60)


# Compatibility aliases
RestconfPoller = VyosPoller


class TelemetryFeed(threading.Thread):
    """Stub kept for modules expecting optional streaming telemetry attribute."""

    def __init__(self, *args, **kwargs):
        super().__init__(daemon=True)
        self.latest = {}
        self.last_error = "gNMI disabled on VyOS (using VyOS HTTPS API / SSH poller)"

    def stop(self):
        pass

    def run(self):
        pass
