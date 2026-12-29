"""Unit tests for VyOS policy guardrails, API payload conversion, poller, diagnostics, and ChangeEngine."""
from __future__ import annotations
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp-servers" / "vyos-edge-mcp"))

from audit import Audit
from change_engine import ChangeEngine
from device import Transport
from events import EventStore, FeedRegistry
from listeners import VyosPoller
import policy
import vyos_api


class FakeVyosTransport(Transport):
    def __init__(self):
        self.config_lines = [
            "set system host-name 'vyos-r1'",
            "set interfaces ethernet eth0 address '172.30.0.10/24'",
            "set service ssh port '22'",
        ]
        self.snapshots = {}
        self.commands_seen = []

    def run(self, command: str) -> str:
        self.commands_seen.append(command)
        if command.startswith("show configuration commands"):
            return "\n".join(self.config_lines)
        if command == "show version":
            return "Version:          VyOS 1.5-rolling-test\nArchitecture:     x86_64\n"
        if command == "show host name":
            return "vyos-r1\n"
        if command == "show system uptime":
            return "Uptime: 10m 5s\nLoad averages:\n1 minute: 0.10\n5 minutes: 0.20\n15 minutes: 0.15\n"
        if command == "show system memory":
            return "Total: 1024 MiB\nUsed: 256 MiB\nFree: 768 MiB\n"
        if command == "show system cpu":
            return "CPU(s): 2\nModel name: Virtual CPU\n"
        if command == "show interfaces":
            return (
                "Interface  IP Address       MAC                VRF      MTU  S/L  Description\n"
                "---------  ---------------  -----------------  -------  ---  ---  -----------\n"
                "eth0       172.30.0.10/24   02:42:ac:1e:00:0a  default  1500 u/u  Mgmt\n"
            )
        return ""

    def lock(self) -> None:
        pass

    def unlock(self) -> None:
        pass

    def edit_candidate(self, payload: str) -> None:
        pass

    def commit_confirmed(self, timeout_s: int) -> None:
        pass

    def confirm(self) -> None:
        pass

    def discard(self) -> None:
        pass

    def cancel_commit(self) -> None:
        pass

    def snapshot(self, path: str) -> None:
        self.snapshots[path] = list(self.config_lines)

    def restore(self, path: str) -> None:
        self.config_lines = list(self.snapshots[path])

    def apply_cli(self, lines: list[str]) -> str:
        clean = policy.check_vyos_config_cli(lines)
        for ln in clean:
            if ln.startswith("set "):
                if ln not in self.config_lines:
                    self.config_lines.append(ln)
            elif ln.startswith("delete "):
                target = "set " + ln[len("delete "):]
                self.config_lines = [x for x in self.config_lines if not x.startswith(target)]
        return "Configuration committed."


class TestVyosPolicyAndEngine(unittest.TestCase):
    def test_policy_guardrails(self):
        self.assertEqual(policy.check_show("show interfaces"), "show interfaces")
        self.assertEqual(policy.check_show("show configuration commands | match bgp"), "show configuration commands | match bgp")
        with self.assertRaises(policy.PolicyError):
            policy.check_show("show interfaces; rm -rf /")
        with self.assertRaises(policy.PolicyError):
            policy.check_show("reboot now")
        self.assertTrue(policy.is_forbidden("delete system image vyos-1.5"))
        self.assertTrue(policy.is_protected("set service ssh port 2222"))
        self.assertTrue(policy.is_protected("delete interfaces ethernet eth0 address"))

        ok_cfg = policy.check_vyos_config_cli(["set interfaces dummy dum10 address 10.10.10.1/32"])
        self.assertEqual(len(ok_cfg), 1)
        with self.assertRaises(policy.PolicyError):
            policy.check_vyos_config_cli(["configure terminal"])

        self.assertEqual(policy.check_diag("ping 10.10.12.2 count 4 size 100"), "ping 10.10.12.2 count 4 size 100")
        with self.assertRaises(policy.PolicyError):
            policy.check_diag("ping 10.10.12.2; id")

    def test_api_config_line_parser(self):
        ops = vyos_api.parse_config_lines([
            "set interfaces dummy dum99 address '10.99.0.1/32'",
            "delete interfaces dummy dum98",
        ])
        self.assertEqual(ops[0], {"op": "set", "path": ["interfaces", "dummy", "dum99", "address", "10.99.0.1/32"]})
        self.assertEqual(ops[1], {"op": "delete", "path": ["interfaces", "dummy", "dum98"]})

    def test_vyos_poller(self):
        t = FakeVyosTransport()
        reg = FeedRegistry()
        ev = EventStore()
        poller = VyosPoller(lambda: t, reg, ev, interval_s=30)
        latest = poller.poll_once(t)
        self.assertEqual(latest["version"]["version"], "VyOS 1.5-rolling-test")
        self.assertEqual(latest["memory"]["used_pct"], 25.0)
        self.assertIn("eth0", latest["interfaces"])
        self.assertEqual(reg.status()["vyos-poll"]["status"], "ok")

    def test_change_engine_lifecycle_and_rollback(self):
        t = FakeVyosTransport()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            audit = Audit(d / "audit", border_id="vyos-test")
            eng = ChangeEngine(lambda: t, audit, d / "changes", mode="lab")
            sess = {"id": "s1", "user": "vyos", "role": "approver", "privilege": 15}

            prop = eng.propose(
                sess,
                "create",
                "interfaces dummy dum100",
                "Add dummy interface dum100",
                cli=["set interfaces dummy dum100 address 10.100.0.1/32"],
                expect_present=["set interfaces dummy dum100 address 10.100.0.1/32"],
            )
            self.assertEqual(prop["state"], "proposed")

            eng.approve(prop["id"], sess)
            applied = eng.apply(prop["id"], sess)
            self.assertEqual(applied["state"], "verified")
            self.assertIn("set interfaces dummy dum100 address 10.100.0.1/32", t.config_lines)

            rolled = eng.rollback(prop["id"], sess)
            self.assertEqual(rolled["state"], "rolled_back")
            self.assertNotIn("set interfaces dummy dum100 address 10.100.0.1/32", t.config_lines)


if __name__ == "__main__":
    unittest.main()
