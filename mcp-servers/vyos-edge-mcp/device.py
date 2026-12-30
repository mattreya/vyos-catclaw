"""VyOS Device access: SSH (vyatta-op/cfg-cmd-wrapper) + optional VyOS HTTPS API, snapshots, and commit/rollback."""
from __future__ import annotations
import shlex
import time
from abc import ABC, abstractmethod
from policy import check_show, check_diag, check_vyos_config_cli, is_forbidden, PolicyError
from vyos_api import VyosApiClient, VyosApiError
import vyos_parse

MAX_CLI_BYTES = 4 * 1024 * 1024
OP_WRAPPER = "/opt/vyatta/bin/vyatta-op-cmd-wrapper"
CFG_WRAPPER = "/opt/vyatta/sbin/vyatta-cfg-cmd-wrapper"


class DeviceError(Exception):
    def __init__(self, code, message, retryable=False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


class Transport(ABC):
    """Interface between CatClaw-VyOS (change engine, cards, tools) and a VyOS router or test fake."""
    @abstractmethod
    def run(self, command: str) -> str: ...
    @abstractmethod
    def lock(self) -> None: ...
    @abstractmethod
    def unlock(self) -> None: ...
    @abstractmethod
    def edit_candidate(self, payload: str) -> None: ...
    @abstractmethod
    def commit_confirmed(self, timeout_s: int) -> None: ...
    @abstractmethod
    def confirm(self) -> None: ...
    @abstractmethod
    def discard(self) -> None: ...
    @abstractmethod
    def cancel_commit(self) -> None: ...
    @abstractmethod
    def snapshot(self, path: str) -> None: ...
    @abstractmethod
    def restore(self, path: str) -> None: ...
    @abstractmethod
    def apply_cli(self, lines: list[str]) -> str: ...


class VyosTransport(Transport):
    """Native VyOS router transport: Paramiko SSH + optional VyOS HTTPS REST API.

    - Operational commands (`show ...`, `ping ...`, `traceroute ...`) run cleanly through
      VyOS HTTPS API `/show` (when configured and eligible) or non-interactive SSH
      `/opt/vyatta/bin/vyatta-op-cmd-wrapper` (no brittle terminal prompt scraping!).
    - Configuration changes execute inside a transactional VyOS config session via
      `/opt/vyatta/sbin/vyatta-cfg-cmd-wrapper` (or HTTPS API `/configure`), with
      `/config/config.boot` snapshot/restore support for guaranteed rollback.
    """

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        *,
        ssh_port: int = 22,
        api_url: str = "",
        api_key: str = "",
        timeout: int = 30,
    ):
        self.host = host
        self.user = username
        self.password = password
        self.ssh_port = int(ssh_port or 22)
        self.timeout = int(timeout or 30)
        self.api = VyosApiClient(api_url, api_key, verify=False, timeout=self.timeout) if (api_url and api_key) else None
        self._locked = False
        self._candidate_lines: list[str] = []

    def _ssh(self):
        import paramiko
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            c.connect(
                self.host,
                port=self.ssh_port,
                username=self.user,
                password=self.password,
                look_for_keys=False,
                allow_agent=False,
                timeout=self.timeout,
                banner_timeout=self.timeout,
            )
        except Exception as exc:
            c.close()
            raise DeviceError("device_unreachable", f"Cannot reach VyOS at {self.host}:{self.ssh_port} ({type(exc).__name__})", True) from exc
        return c

    def _exec_ssh(self, shell_cmd: str, *, timeout: float | None = None) -> tuple[int, str, str]:
        c = self._ssh()
        try:
            _, stdout, stderr = c.exec_command(shell_cmd, timeout=timeout or self.timeout)
            out_b = stdout.read(MAX_CLI_BYTES + 1)
            err_b = stderr.read(65536)
            rc = stdout.channel.recv_exit_status()
            if len(out_b) > MAX_CLI_BYTES:
                raise DeviceError("output_limit", "VyOS CLI output exceeded 4 MiB.")
            return rc, out_b.decode(errors="replace"), err_b.decode(errors="replace")
        except DeviceError:
            raise
        except Exception as exc:
            raise DeviceError("ssh_error", f"SSH command failed: {type(exc).__name__}", True) from exc
        finally:
            c.close()

    def _wrap_op_command(self, command: str) -> str:
        """Build a safe VyOS operational command invocation using vyatta-op-cmd-wrapper."""
        cmd = command.strip()
        # Handle optional VyOS pipe filters safely (`show ... | match foo`)
        if "|" in cmd:
            left, right = cmd.split("|", 1)
            left_tokens = shlex.split(left.strip())
            right_tokens = shlex.split(right.strip())
            base = f"{OP_WRAPPER} " + " ".join(shlex.quote(t) for t in left_tokens)
            if right_tokens and right_tokens[0] == "match" and len(right_tokens) >= 2:
                return f"{base} | grep -E -- {shlex.quote(' '.join(right_tokens[1:]))} || true"
            if right_tokens and right_tokens[0] == "exclude" and len(right_tokens) >= 2:
                return f"{base} | grep -Ev -- {shlex.quote(' '.join(right_tokens[1:]))} || true"
            if right_tokens and right_tokens[0] == "count":
                return f"{base} | wc -l"
            return base
        tokens = shlex.split(cmd)
        if tokens and tokens[0] in ("ping", "traceroute"):
            # Execute directly via vbash/op-wrapper or standard Linux iputils when flags are used
            if any(t.startswith("-") for t in tokens[1:]):
                return " ".join(shlex.quote(t) for t in tokens)
        return f"{OP_WRAPPER} " + " ".join(shlex.quote(t) for t in tokens)

    def run(self, command: str) -> str:
        """Run a VyOS operational command (via HTTPS API when applicable, else SSH op-wrapper)."""
        if is_forbidden(command):
            raise PolicyError("forbidden", "This command is not permitted.")
        cmd = command.strip()
        # Fast path: VyOS HTTPS API /show for plain `show ...` commands without pipes
        if self.api is not None and cmd.lower().startswith("show ") and "|" not in cmd:
            try:
                return self.api.show(cmd)
            except VyosApiError:
                pass  # fall back cleanly to SSH if a specific show path isn't exposed over HTTP API
        wrapped = self._wrap_op_command(cmd)
        _, out, err = self._exec_ssh(wrapped)
        return out if out.strip() else (err or out)

    def run_wait(self, command: str, wait: float = 20.0) -> str:
        """Run a bounded diagnostic command (`ping`, `traceroute`) with explicit timeout."""
        if is_forbidden(command):
            raise PolicyError("forbidden", "This command is not permitted.")
        wrapped = self._wrap_op_command(command)
        _, out, err = self._exec_ssh(wrapped, timeout=max(float(wait), 5.0))
        return out if out.strip() else (err or out)

    def retrieve_config(self, path: list[str] | None = None) -> dict | str:
        """Retrieve VyOS configuration (JSON via HTTPS API, or `show configuration commands` via SSH)."""
        if self.api is not None:
            try:
                return self.api.retrieve_config(path=path or [])
            except VyosApiError:
                pass
        return self.run("show configuration commands")

    # -- transactional config primitives (VyOS config sessions) ----------
    def lock(self) -> None:
        self._locked = True
        self._candidate_lines = []

    def unlock(self) -> None:
        self._locked = False
        self._candidate_lines = []

    def edit_candidate(self, payload: str) -> None:
        lines = [ln.strip() for ln in str(payload or "").splitlines() if ln.strip()]
        self._candidate_lines = check_vyos_config_cli(lines)

    def commit_confirmed(self, timeout_s: int) -> None:
        if not self._candidate_lines:
            return
        mins = max(1, (int(timeout_s) + 59) // 60)
        self.apply_cli(self._candidate_lines, commit_confirm_min=mins)

    def confirm(self) -> None:
        self._exec_ssh(f"sg vyattacfg -c '{CFG_WRAPPER} confirm'")

    def discard(self) -> None:
        self._candidate_lines = []

    def cancel_commit(self) -> None:
        self._candidate_lines = []

    def _run_config_session(self, py_body: str, env_json: dict, *, timeout: float = 60.0) -> tuple[int, str, str]:
        """Execute a VyOS 1.4/1.5 `vyos.configsession.ConfigSession` snippet via SSH under group `vyattacfg`."""
        import base64
        import json
        payload_b64 = base64.b64encode(json.dumps(env_json).encode()).decode()
        script_b64 = base64.b64encode(py_body.encode()).decode()
        cmd = (
            f"sg vyattacfg -c "
            f"{shlex.quote(f'CATCLAW_B64={payload_b64} python3 -c \"import base64; exec(base64.b64decode({script_b64!r}).decode())\"')}"
        )
        return self._exec_ssh(cmd, timeout=timeout)

    def snapshot(self, path: str) -> None:
        """Save current active VyOS configuration to a local snapshot file on the router."""
        if self.api is not None:
            try:
                self.api.save_config(path)
                return
            except VyosApiError:
                pass
        py = (
            "import base64, json, os\n"
            "from vyos.configsession import ConfigSession\n"
            "args = json.loads(base64.b64decode(os.environ['CATCLAW_B64']).decode())\n"
            "s = ConfigSession(os.getpid())\n"
            "s.save_config(args['path'])\n"
        )
        rc, out, err = self._run_config_session(py, {"path": path})
        if rc != 0:
            rc2, _, err2 = self._exec_ssh(f"cp /config/config.boot {shlex.quote(path)}")
            if rc2 != 0:
                raise DeviceError("snapshot_failed", f"Could not snapshot VyOS config to {path}: {(err or err2).strip()[:200]}")

    def restore(self, path: str) -> None:
        """Restore a previously saved VyOS configuration snapshot and commit it."""
        if self.api is not None:
            try:
                self.api.load_config(path)
                self.api.save_config()
                return
            except VyosApiError:
                pass
        py = (
            "import base64, json, os\n"
            "from vyos.configsession import ConfigSession\n"
            "args = json.loads(base64.b64decode(os.environ['CATCLAW_B64']).decode())\n"
            "s = ConfigSession(os.getpid())\n"
            "s.load_config(args['path'])\n"
            "s.commit()\n"
            "s.save_config('/config/config.boot')\n"
        )
        rc, out, err = self._run_config_session(py, {"path": path}, timeout=60.0)
        if rc != 0:
            raise DeviceError("restore_failed", f"VyOS config restore failed: {(err or out).strip()[:200]}")

    def apply_cli(self, lines: list[str], *, commit_confirm_min: int | None = None, save: bool = True) -> str:
        """Apply VyOS `set`/`delete`/`comment` lines inside one transactional config session.

        Uses VyOS HTTPS API `/configure` when reachable (and not using commit-confirm),
        with automatic fallback to native SSH `vyos.configsession.ConfigSession`.
        """
        clean_lines = check_vyos_config_cli(lines)
        if self.api is not None and commit_confirm_min is None:
            try:
                self.api.configure(clean_lines)
                if save:
                    self.api.save_config()
                return "Configuration committed via VyOS HTTPS API."
            except VyosApiError as exc:
                if exc.code != "device_unreachable":
                    return f"% VyOS API error: {exc.message}"

        from vyos_api import parse_config_lines
        ops = parse_config_lines(clean_lines)
        py = (
            "import base64, json, os\n"
            "from vyos.configsession import ConfigSession\n"
            "args = json.loads(base64.b64decode(os.environ['CATCLAW_B64']).decode())\n"
            "s = ConfigSession(os.getpid())\n"
            "for op in args['ops']:\n"
            "    if op['op'] == 'set':\n"
            "        s.set(op['path'])\n"
            "    elif op['op'] == 'delete':\n"
            "        s.delete(op['path'])\n"
            "    elif op['op'] == 'comment':\n"
            "        s.comment(op['path'], op['value'])\n"
            "if args.get('commit_confirm_min'):\n"
            "    s.commit_confirm(int(args['commit_confirm_min']))\n"
            "else:\n"
            "    s.commit()\n"
            "if args.get('save'):\n"
            "    s.save_config('/config/config.boot')\n"
            "print('Configuration committed.')\n"
        )
        rc, out, err = self._run_config_session(
            py,
            {"ops": ops, "commit_confirm_min": commit_confirm_min, "save": save},
            timeout=60.0,
        )
        combined = (out + "\n" + err).strip()
        if rc != 0:
            return f"% VyOS commit failed (exit {rc}): {combined}"
        return combined or "Configuration committed."


# Backward-compatible alias for tests/modules referencing the old class name
SshNetconfTransport = VyosTransport


class Device:
    """Read-side helper used by tools, cards, and the dashboard."""

    def __init__(self, transport: Transport, restconf=None):
        self.t = transport
        self.restconf = restconf

    def show(self, command: str) -> str:
        return self.t.run(check_show(command))

    def diag(self, command: str, wait: float = 20.0) -> str:
        cmd = check_diag(command)
        rw = getattr(self.t, "run_wait", None)
        return rw(cmd, wait) if callable(rw) else self.t.run(cmd)

    def config_commands(self) -> str:
        return self.t.run("show configuration commands")

    def state(self) -> dict:
        """Fresh VyOS readiness check before applying changes: never act on an unreachable router."""
        ver_txt = self.t.run("show version")
        ver = vyos_parse.parse_version(ver_txt)
        return {
            "vyos_running": bool(ver.get("version")) or "VyOS" in ver_txt,
            "iox_running": bool(ver.get("version")) or "VyOS" in ver_txt,  # compatibility key
            "version": ver.get("version"),
        }
