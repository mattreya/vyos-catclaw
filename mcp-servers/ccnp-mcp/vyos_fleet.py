"""Multi-router VyOS fleet client for CCNP_MCP.

Talks to vyos-r1, vyos-r2, vyos-r3 (and any additional routers defined in VYOS_FLEET)
over VyOS HTTPS REST API with automatic Paramiko SSH fallback.

Management safety invariant:
  Resetting or deploying a lab NEVER removes `interfaces ethernet eth0`, `service ssh`,
  `service https`, or `system login`, so out-of-band management via MGMT-SW stays intact.
"""
from __future__ import annotations

import json
import os
import shlex
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

OP_WRAPPER = "/opt/vyatta/bin/vyatta-op-cmd-wrapper"

# Sections cleared during a clean lab data-plane reset (OOB eth0, ssh, https, login are untouched)
RESET_SECTIONS = [
    ["protocols"],
    ["policy"],
    ["vrf"],
    ["nat"],
    ["firewall"],
    ["interfaces", "loopback"],
    ["interfaces", "tunnel"],
    ["interfaces", "wireguard"],
    ["interfaces", "dummy"],
    ["interfaces", "bridge"],
    ["vpn"],
    ["service", "snmp"],
    ["system", "flow-accounting"],
    ["system", "sflow"],
]
LAB_ETH_INTERFACES = ["eth1", "eth2", "eth3", "eth4", "eth5", "eth6", "eth7"]


def _clean_env(val: str) -> str:
    s = str(val or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    return s


@dataclass
class RouterSpec:
    name: str
    host: str
    username: str = "vyos"
    password: str = "vyos"
    ssh_port: int = 22
    api_url: str = ""
    api_key: str = ""

    def __post_init__(self):
        if not self.api_url and self.host and self.api_key:
            self.api_url = f"https://{self.host}:443"


def load_fleet(env: dict[str, str] | None = None) -> dict[str, RouterSpec]:
    """Load fleet routers from VYOS_FLEET (JSON or 'vyos-r1=ip1,vyos-r2=ip2,...') and VYOS_HOST."""
    e = env if env is not None else os.environ
    user = _clean_env(e.get("VYOS_USERNAME", "vyos")) or "vyos"
    pw = _clean_env(e.get("VYOS_PASSWORD", "vyos")) or "vyos"
    ssh_port = int(_clean_env(e.get("VYOS_SSH_PORT", "22")) or 22)
    api_key = _clean_env(e.get("VYOS_API_KEY", ""))
    primary_name = _clean_env(e.get("NETCLAW_EDGE_HOSTNAME", "vyos-r1")) or "vyos-r1"
    primary_host = _clean_env(e.get("VYOS_HOST", ""))
    primary_api_url = _clean_env(e.get("VYOS_API_URL", ""))

    fleet: dict[str, RouterSpec] = {}
    if primary_host:
        fleet[primary_name] = RouterSpec(
            name=primary_name,
            host=primary_host,
            username=user,
            password=pw,
            ssh_port=ssh_port,
            api_url=primary_api_url,
            api_key=api_key,
        )

    raw = _clean_env(e.get("VYOS_FLEET", ""))
    if raw:
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    for name, spec in parsed.items():
                        n = str(name).strip()
                        if not n:
                            continue
                        if isinstance(spec, str):
                            spec = {"host": spec.strip()}
                        if isinstance(spec, dict) and spec.get("host"):
                            h = str(spec["host"]).strip()
                            fleet[n] = RouterSpec(
                                name=n,
                                host=h,
                                username=str(spec.get("username") or user),
                                password=str(spec.get("password") or pw),
                                ssh_port=int(spec.get("ssh_port") or ssh_port),
                                api_url=str(spec.get("api_url") or ""),
                                api_key=str(spec.get("api_key", api_key)),
                            )
            except ValueError:
                pass
        else:
            for item in raw.split(","):
                item = item.strip()
                if "=" not in item:
                    continue
                name, _, host = item.partition("=")
                n, h = name.strip(), host.strip()
                if n and h:
                    fleet[n] = RouterSpec(
                        name=n,
                        host=h,
                        username=user,
                        password=pw,
                        ssh_port=ssh_port,
                        api_key=api_key,
                    )
    return fleet


def parse_vyos_line(line: str) -> tuple[str, list[str]]:
    """Parse one VyOS `set ...` or `delete ...` line into (op, path_tokens)."""
    tokens = shlex.split(line.strip())
    if len(tokens) < 2 or tokens[0] not in ("set", "delete"):
        raise ValueError(f"Expected VyOS 'set' or 'delete' command, got: {line!r}")
    return tokens[0], tokens[1:]


def is_protected_oob_path(tokens: list[str]) -> bool:
    """Prevent lab deployment/reset from touching OOB eth0, SSH, HTTPS API, or login."""
    if not tokens:
        return False
    if tokens[:3] == ["interfaces", "ethernet", "eth0"]:
        return True
    if tokens[:2] in (["service", "ssh"], ["service", "https"], ["system", "login"]):
        return True
    return False


class VyosRouterClient:
    """Lightweight VyOS API + SSH client for one lab router."""

    def __init__(self, spec: RouterSpec, timeout: int = 25):
        self.spec = spec
        self.timeout = timeout
        self._ssl_ctx = ssl.create_default_context()
        self._ssl_ctx.check_hostname = False
        self._ssl_ctx.verify_mode = ssl.CERT_NONE

    def _api_post(self, endpoint: str, data_obj: Any) -> dict:
        if not (self.spec.api_url and self.spec.api_key):
            raise RuntimeError("VyOS HTTPS API not configured")
        url = f"{self.spec.api_url.rstrip('/')}/{endpoint.lstrip('/')}"
        form = urllib.parse.urlencode({
            "data": json.dumps(data_obj),
            "key": self.spec.api_key,
        }).encode()
        req = urllib.request.Request(
            url,
            data=form,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout, context=self._ssl_ctx) as resp:
            body = json.loads(resp.read().decode(errors="replace"))
        if not body.get("success", False):
            raise RuntimeError(str(body.get("error") or f"VyOS API {endpoint} failed"))
        return body

    def _ssh_exec(self, shell_cmd: str, stdin_text: str | None = None, timeout: int | None = None) -> tuple[int, str, str]:
        import paramiko

        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            c.connect(
                self.spec.host,
                port=self.spec.ssh_port,
                username=self.spec.username,
                password=self.spec.password,
                look_for_keys=False,
                allow_agent=False,
                timeout=timeout or self.timeout,
                banner_timeout=timeout or self.timeout,
            )
            stdin, stdout, stderr = c.exec_command(shell_cmd, timeout=timeout or self.timeout)
            if stdin_text is not None:
                stdin.write(stdin_text)
                stdin.channel.shutdown_write()
            out = stdout.read(2 * 1024 * 1024).decode(errors="replace")
            err = stderr.read(65536).decode(errors="replace")
            rc = stdout.channel.recv_exit_status()
            return rc, out, err
        finally:
            c.close()

    def show(self, command: str) -> str:
        """Run a VyOS operational `show ...` command (API fast path, SSH fallback)."""
        cmd = command.strip()
        if not cmd:
            return ""
        # Try HTTPS API first for plain show commands (no pipes)
        if self.spec.api_url and self.spec.api_key and "|" not in cmd and cmd.startswith("show "):
            try:
                path = shlex.split(cmd)[1:]
                res = self._api_post("show", {"op": "show", "path": path})
                data = res.get("data")
                if isinstance(data, str):
                    return data
                if data is not None:
                    return json.dumps(data, indent=2)
            except Exception:
                pass
        # SSH fallback via vyatta-op-cmd-wrapper
        quoted = shlex.quote(cmd)
        rc, out, err = self._ssh_exec(f"{OP_WRAPPER} {cmd}")
        if rc != 0 and not out.strip() and err.strip():
            raise RuntimeError(f"show failed ({quoted}): {err.strip()[:240]}")
        return out

    def ping(self, target: str, count: int = 3, source: str = "", vrf: str = "") -> dict:
        """Run bounded ping from the router."""
        parts = ["ping", "-c", str(max(1, min(10, int(count)))), "-W", "2"]
        if source:
            parts += ["-I", source]
        if vrf:
            parts = ["ip", "vrf", "exec", vrf] + parts
        parts.append(target)
        shell_cmd = " ".join(shlex.quote(p) for p in parts)
        rc, out, err = self._ssh_exec(shell_cmd, timeout=20)
        return {
            "ok": rc == 0,
            "target": target,
            "source": source or None,
            "vrf": vrf or None,
            "output": (out or err).strip()[:1200],
        }

    def config_commands(self) -> str:
        """Return `show configuration commands` output."""
        return self.show("show configuration commands")

    def apply_commands(self, lines: list[str], *, save: bool = True, allow_protected: bool = False) -> dict:
        """Apply a list of VyOS `set`/`delete` lines atomically via HTTPS API or ConfigSession."""
        ops = []
        for raw in lines:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            op, tokens = parse_vyos_line(s)
            if not allow_protected and is_protected_oob_path(tokens):
                raise ValueError(f"Refusing to modify protected OOB management path: {s}")
            ops.append({"op": op, "path": tokens})
        if not ops:
            return {"ok": True, "applied": 0}

        # Prefer VyOS HTTPS API `/configure`
        if self.spec.api_url and self.spec.api_key:
            try:
                self._api_post("configure", ops)
                if save:
                    try:
                        self._api_post("config-file", {"op": "save"})
                    except Exception:
                        pass
                return {"ok": True, "applied": len(ops), "transport": "https-api"}
            except Exception as api_exc:
                # Fall back to SSH ConfigSession if API rejects or is unreachable
                api_err = str(api_exc)
        else:
            api_err = ""

        py_script = """
import json, sys
from vyos.configsession import ConfigSession
ops = json.loads(sys.stdin.read())
s = ConfigSession(0)
for item in ops:
    if item["op"] == "set":
        s.set(item["path"])
    elif item["op"] == "delete":
        try:
            s.delete(item["path"])
        except Exception:
            pass
s.commit()
if %s:
    s.save_config("/config/config.boot")
print("OK")
""" % ("True" if save else "False")
        rc, out, err = self._ssh_exec(f"python3 -c {shlex.quote(py_script)}", stdin_text=json.dumps(ops), timeout=45)
        if rc != 0:
            raise RuntimeError(f"Commit failed on {self.spec.name}: {(err or out or api_err).strip()[:300]}")
        return {"ok": True, "applied": len(ops), "transport": "ssh-configsession"}

    def reset_lab_dataplane(self, hostname: str | None = None, *, save: bool = True) -> dict:
        """Clear all lab protocols/VRFs/NAT/firewall/eth1-eth7 while preserving OOB eth0, SSH, HTTPS API."""
        py_script = """
import json, sys
from vyos.configsession import ConfigSession
spec = json.loads(sys.stdin.read())
s = ConfigSession(0)
for path in spec["sections"]:
    try:
        if s.exists(path):
            s.delete(path)
    except Exception:
        pass
for eth in spec["eths"]:
    for sub in ("address", "description", "vrf", "vif", "mtu", "disable", "ip", "ipv6"):
        p = ["interfaces", "ethernet", eth, sub]
        try:
            if s.exists(p):
                s.delete(p)
        except Exception:
            pass
if spec.get("hostname"):
    s.set(["system", "host-name", spec["hostname"]])
s.set(["service", "lldp", "interface", "all"])
s.commit()
if spec.get("save"):
    s.save_config("/config/config.boot")
print("RESET_OK")
"""
        payload = {
            "sections": RESET_SECTIONS,
            "eths": LAB_ETH_INTERFACES,
            "hostname": hostname or self.spec.name,
            "save": save,
        }
        rc, out, err = self._ssh_exec(f"python3 -c {shlex.quote(py_script)}", stdin_text=json.dumps(payload), timeout=45)
        if rc != 0:
            raise RuntimeError(f"Reset failed on {self.spec.name}: {(err or out).strip()[:300]}")
        return {"ok": True, "router": self.spec.name, "hostname": payload["hostname"]}
