"""CatClaw-VyOS Runtime: wires VyOS transport, auth, poller, syslog/trap/NetFlow listeners, and change engine."""
from __future__ import annotations
import os
import time
from pathlib import Path
from audit import Audit
from auth import DeviceAuthenticator, VyosSshChecker, RateLimiter, SessionStore
from auth_backends import make_checker
from change_engine import ChangeEngine
from cr_hook import CrHook
from device import Device, VyosTransport
from events import EventStore, FeedRegistry, normalize_syslog
from listeners import VyosPoller, parse_trap, trap_event, start_udp

VERSION = "2.21.2-vyos.1"


def _env_first(e: dict, *keys: str, default: str = "") -> str:
    for k in keys:
        val = e.get(k)
        if val not in (None, ""):
            return str(val)
    return default


class Runtime:
    def __init__(self, env=None):
        e = env if env is not None else os.environ
        self.env = e
        self.started = time.time()
        self.mode = e.get("NETCLAW_EDGE_MODE", "lab")

        # VyOS target connection (supports VYOS_* primary, with C9K_* fallback for migration)
        self.host = _env_first(e, "VYOS_HOST", "C9K_HOST", default="")
        self.username = _env_first(e, "VYOS_USERNAME", "C9K_USERNAME", default="vyos")
        self.password = _env_first(e, "VYOS_PASSWORD", "C9K_PASSWORD", default="vyos")
        self.ssh_port = int(_env_first(e, "VYOS_SSH_PORT", default="22") or 22)
        self.api_key = _env_first(e, "VYOS_API_KEY", default="")
        default_api_url = f"https://{self.host}:443" if (self.host and self.api_key) else ""
        self.api_url = _env_first(e, "VYOS_API_URL", default=default_api_url)
        self.primary_router = _env_first(e, "NETCLAW_EDGE_HOSTNAME", default="vyos-r1").strip() or "vyos-r1"
        self.fleet = self._parse_fleet(e)

        data = Path(e.get("NETCLAW_EDGE_DATA", "/var/lib/netclaw"))
        self.audit = Audit(data / "audit", border_id=e.get("NETCLAW_EDGE_ID", "vyos-edge"))
        self.events = EventStore(
            retention_s=int(e.get("SYSLOG_RETENTION_HOURS", "24")) * 3600,
            rate_limit=int(e.get("SYSLOG_RATE_LIMIT", "500")),
            persist_path=(data / "events" / "events.jsonl") if e.get("NETCLAW_EDGE_EVENTS_PERSIST", "1") != "0" else None,
        )
        self.feeds = FeedRegistry()
        self.feeds.register("syslog", "syslog", 600)
        self.feeds.register("snmp-trap", "snmp-trap", 3600)

        self.sessions = SessionStore(idle_s=int(e.get("NETCLAW_EDGE_SESSION_IDLE_MIN", "15")) * 60)
        self.auth = DeviceAuthenticator(
            make_checker(e, self.host, lambda: VyosSshChecker(self.host, port=self.ssh_port)),
            self.sessions,
            RateLimiter(),
            self.audit,
        )
        self.transport_factory = lambda: VyosTransport(
            self.host,
            self.username,
            self.password,
            ssh_port=self.ssh_port,
            api_url=self.api_url,
            api_key=self.api_key,
        )
        self.cr_hook = CrHook.from_env(e, audit_id=e.get("NETCLAW_EDGE_ID", "vyos-edge")) if self.mode == "production" else None
        self.engine = ChangeEngine(
            self.transport_factory,
            self.audit,
            data / "changes",
            mode=self.mode,
            cr_hook=self.cr_hook,
            state_check=self._state_problem,
            snapshot_dir=e.get("VYOS_SNAPSHOT_DIR", "/tmp/catclaw-snap-"),
            transport_resolver=self.transport_for,
        )
        self.engine.events = self.events
        self.telemetry = None
        self.netconf = None
        self.restconf = None  # holds VyosPoller instance for dashboard compatibility

        from monitors import MonitorEngine
        import subscriptions
        self.monitors = MonitorEngine.from_env(self.events, e)
        self.sub_catalog = subscriptions.catalog(e)
        self._udp = []

        self.flow_port = int(e.get("NETCLAW_EDGE_FLOW_PORT", "2055") or 0)
        self.flows = None
        if self.flow_port:
            from flowstore import FlowStore
            self.flows = FlowStore()
            self.feeds.register("netflow", "netflow", 600)

    def _parse_fleet(self, e: dict) -> dict[str, dict]:
        """Parse optional VYOS_FLEET (JSON dict or 'r1=ip1,r2=ip2,r3=ip3') alongside primary router."""
        import json as _json
        fleet: dict[str, dict] = {}
        if self.host:
            fleet[self.primary_router] = {
                "name": self.primary_router,
                "host": self.host,
                "ssh_port": self.ssh_port,
                "username": self.username,
                "password": self.password,
                "api_url": self.api_url or (f"https://{self.host}:443" if self.api_key else ""),
                "api_key": self.api_key,
            }
        raw = str(e.get("VYOS_FLEET") or "").strip()
        if not raw:
            return fleet
        if raw.startswith("{"):
            try:
                parsed = _json.loads(raw)
                if isinstance(parsed, dict):
                    for name, spec in parsed.items():
                        n = str(name).strip()
                        if not n:
                            continue
                        if isinstance(spec, str):
                            spec = {"host": spec.strip()}
                        if isinstance(spec, dict) and spec.get("host"):
                            h = str(spec["host"]).strip()
                            k = str(spec.get("api_key", self.api_key))
                            fleet[n] = {
                                "name": n,
                                "host": h,
                                "ssh_port": int(spec.get("ssh_port") or self.ssh_port),
                                "username": str(spec.get("username") or self.username),
                                "password": str(spec.get("password") or self.password),
                                "api_url": str(spec.get("api_url") or (f"https://{h}:443" if k else "")),
                                "api_key": k,
                            }
            except ValueError:
                pass
            return fleet
        for part in raw.split(","):
            part = part.strip()
            if "=" not in part:
                continue
            name, _, host = part.partition("=")
            n, h = name.strip(), host.strip()
            if n and h:
                fleet[n] = {
                    "name": n,
                    "host": h,
                    "ssh_port": self.ssh_port,
                    "username": self.username,
                    "password": self.password,
                    "api_url": f"https://{h}:443" if self.api_key else "",
                    "api_key": self.api_key,
                }
        return fleet

    def fleet_names(self) -> list[str]:
        return list(self.fleet.keys()) or [self.primary_router]

    def resolve_router(self, router_or_target: str | None) -> str:
        """Match a router name from a direct name ('vyos-r2') or change target ('/edge (vyos-r2)')."""
        if not router_or_target:
            return self.primary_router
        raw = str(router_or_target).strip().lower()
        for name in self.fleet:
            if raw == name.lower():
                return name
        for name in sorted(self.fleet, key=len, reverse=True):
            if name.lower() in raw:
                return name
        return self.primary_router

    def transport_for(self, router_or_target: str | None = None):
        """Return a VyosTransport for the requested fleet router (or primary router by default)."""
        name = self.resolve_router(router_or_target)
        spec = self.fleet.get(name)
        if not spec or (name == self.primary_router and spec.get("host") == self.host):
            return self.transport_factory()
        return VyosTransport(
            spec["host"],
            spec["username"],
            spec["password"],
            ssh_port=spec["ssh_port"],
            api_url=spec["api_url"],
            api_key=spec["api_key"],
        )

    def start_risk(self):
        return None

    def device(self, router: str | None = None):
        if router and self.resolve_router(router) != self.primary_router:
            return Device(self.transport_for(router), restconf=None)
        return Device(self.transport_factory(), restconf=self.restconf)

    def _state_problem(self, transport):
        st = Device(transport).state()
        return None if st.get("vyos_running") else "VyOS router did not answer `show version`; refusing to act."

    def on_syslog(self, data, addr):
        ev = normalize_syslog(data, "syslog")
        self.events.add(ev)
        ev["stored_mono"] = time.monotonic()
        self.monitors.process(ev)
        self.feeds.seen("syslog")

    def on_flow(self, data, addr):
        if self.flows is not None and self.flows.ingest(data, addr[0]):
            self.feeds.seen("netflow")

    def on_trap(self, data, addr):
        parsed = parse_trap(data)
        if parsed:
            self.events.add(trap_event(parsed, addr[0]))
            self.feeds.seen("snmp-trap")

    def on_trap_v3(self, parsed, addr):
        from snmpv3 import trap_to_event
        self.events.add(trap_to_event(parsed, addr[0]))
        self.feeds.seen("snmp-trap")

    async def _start_snmp(self, bind):
        e = self.env
        port = int(e.get("SNMPTRAP_PORT", "5162"))
        data = Path(e.get("NETCLAW_EDGE_DATA", "/var/lib/netclaw"))
        self.snmpv3 = None
        try:
            from snmpv3 import V3Receiver, load_users, boots_counter, make_engine_id, start_v3
            users = load_users(data / "snmpv3-users.json")
            self.snmpv3 = V3Receiver(
                users,
                make_engine_id(e.get("NETCLAW_EDGE_ID", "vyos-edge")),
                boots=boots_counter(data / "snmpv3-engine.json"),
            )
            self._udp.append(await start_v3(self.snmpv3, self.on_trap_v3, bind, port))
            self.snmp_note = "snmpv3"
        except Exception as exc:
            self.snmp_note = f"snmpv3 off: {type(exc).__name__}"
        if e.get("NETCLAW_EDGE_SNMP_V2C") == "1" and self.snmpv3 is None:
            self._udp.append(await start_udp(self.on_trap, bind, port))
            self.snmp_note = "snmpv2c (explicitly enabled)"

    async def start_listeners(self):
        e = self.env
        if e.get("NETCLAW_EDGE_TUNNEL_SECRET"):
            from tunnel import TunnelHub, DEFAULT_ALLOW
            allow = [h for h in e.get("NETCLAW_EDGE_EGRESS_ALLOW", "").replace(",", " ").split()] or list(DEFAULT_ALLOW)
            self.tunnel = TunnelHub(e["NETCLAW_EDGE_TUNNEL_SECRET"], allow, log=lambda m: print(m, flush=True))
            self._forwards = []
            for item in e.get("NETCLAW_EDGE_FORWARDS", "").replace(",", " ").split():
                lp, _, tgt = item.partition("=")
                if lp.isdigit() and tgt:
                    self._forwards.append(await self.tunnel.start_forward(int(lp), tgt))
            self._proxy = await self.tunnel.start_proxy("127.0.0.1", int(e.get("NETCLAW_EDGE_PROXY_PORT", "3128")))

        bind = e.get("NETCLAW_EDGE_BIND", "0.0.0.0")
        try:
            self._udp.append(await start_udp(self.on_syslog, bind, int(e.get("SYSLOG_PORT", "5514"))))
        except OSError as exc:
            print(f"syslog bind failed: {exc}", flush=True)
        await self._start_snmp(bind)
        if self.flows is not None:
            try:
                self._udp.append(await start_udp(self.on_flow, e.get("NETCLAW_EDGE_FLOW_BIND", bind), self.flow_port))
            except OSError as exc:
                self.flows.disabled = f"bind failed: {exc.strerror or exc}"

        if self.host:
            self.restconf = VyosPoller(
                self.transport_factory,
                self.feeds,
                self.events,
                interval_s=int(e.get("NETCLAW_EDGE_POLL_S", "30")),
            )
            self.restconf.start()

    def health(self):
        return {
            "ok": True,
            "platform": "vyos",
            "host": self.host,
            "api_enabled": bool(self.api_url and self.api_key),
            "version": VERSION,
            "mode": self.mode,
            "uptime_s": int(time.time() - self.started),
            "feeds": {k: v["status"] for k, v in self.feeds.status().items()},
            "egress": ("off" if getattr(self, "tunnel", None) is None else ("up" if self.tunnel.up else "down")),
        }
