"""Offline unit tests for CCNP_MCP catalog, fleet safety guardrails, runner, and multi-router CatClaw routing."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mcp-servers" / "ccnp-mcp"))
sys.path.insert(0, str(ROOT / "mcp-servers" / "vyos-edge-mcp"))

import ccnp_catalog as cat
from ccnp_runner import CCNPRunner
from vyos_fleet import RouterSpec, is_protected_oob_path, load_fleet, parse_vyos_line


class FakeVyosClient:
    """In-memory VyOS router stub for offline CCNPRunner tests."""

    def __init__(self, spec: RouterSpec, state: dict):
        self.spec = spec
        self.state = state

    def show(self, command: str) -> str:
        return self.state.get("shows", {}).get(command, "")

    def config_commands(self) -> str:
        return "\n".join(self.state.get("config", []))

    def ping(self, target: str, count: int = 3, source: str = "", vrf: str = "") -> dict:
        ok = target in self.state.get("ping_ok", set())
        return {"ok": ok, "target": target, "output": "64 bytes" if ok else "100% packet loss"}

    def apply_commands(self, lines: list[str], *, save: bool = True, allow_protected: bool = False) -> dict:
        for ln in lines:
            op, toks = parse_vyos_line(ln)
            if not allow_protected and is_protected_oob_path(toks):
                raise ValueError(f"Protected OOB path: {ln}")
        self.state.setdefault("config", []).extend(lines)
        return {"ok": True, "applied": len(lines), "transport": "fake"}

    def reset_lab_dataplane(self, hostname: str | None = None, *, save: bool = True) -> dict:
        self.state["config"] = []
        self.state["reset_count"] = self.state.get("reset_count", 0) + 1
        return {"ok": True, "router": self.spec.name, "hostname": hostname or self.spec.name}


class TestCcnpCatalogAndSafety(unittest.TestCase):
    def test_all_labs_and_tickets_have_valid_vyos_syntax_and_preserve_oob(self):
        self.assertGreaterEqual(len(cat.LABS), 15)
        self.assertGreaterEqual(len(cat.TICKETS), 6)
        lab_ids = set()
        for lab in cat.LABS:
            self.assertNotIn(lab["id"], lab_ids)
            lab_ids.add(lab["id"])
            self.assertTrue(lab["objectives"])
            self.assertTrue(lab["checks"])
            for mode_key in ("starter_config", "solution_config"):
                for rname, lines in lab[mode_key].items():
                    self.assertIn(rname, ("vyos-r1", "vyos-r2", "vyos-r3"))
                    for ln in lines:
                        op, toks = parse_vyos_line(ln)
                        self.assertIn(op, ("set", "delete"))
                        self.assertFalse(
                            is_protected_oob_path(toks),
                            f"Lab {lab['id']} {mode_key} touches protected OOB path: {ln}",
                        )
        for ticket in cat.TICKETS:
            self.assertIn(ticket["base_lab_id"], lab_ids)
            for rname, lines in ticket["fault_commands"].items():
                for ln in lines:
                    op, toks = parse_vyos_line(ln)
                    self.assertFalse(is_protected_oob_path(toks), f"Ticket {ticket['id']} touches OOB: {ln}")

    def test_oob_protection_blocks_mgmt_paths(self):
        self.assertTrue(is_protected_oob_path(["interfaces", "ethernet", "eth0", "address", "dhcp"]))
        self.assertTrue(is_protected_oob_path(["service", "ssh", "port", "22"]))
        self.assertTrue(is_protected_oob_path(["service", "https", "api", "rest"]))
        self.assertTrue(is_protected_oob_path(["system", "login", "user", "vyos"]))
        self.assertFalse(is_protected_oob_path(["interfaces", "ethernet", "eth7", "address", "10.10.12.1/30"]))

    def test_load_fleet_csv_and_json(self):
        f_csv = load_fleet({
            "VYOS_HOST": "192.168.122.10",
            "VYOS_API_KEY": "k1",
            "VYOS_FLEET": "vyos-r1=192.168.122.10,vyos-r2=192.168.122.11,vyos-r3=192.168.122.12",
        })
        self.assertEqual(sorted(f_csv.keys()), ["vyos-r1", "vyos-r2", "vyos-r3"])
        self.assertEqual(f_csv["vyos-r2"].api_url, "https://192.168.122.11:443")

        f_json = load_fleet({
            "VYOS_API_KEY": "k2",
            "VYOS_FLEET": '{"vyos-r1":"10.0.0.1","vyos-r2":{"host":"10.0.0.2","ssh_port":2222}}',
        })
        self.assertEqual(f_json["vyos-r2"].ssh_port, 2222)


class TestCcnpRunner(unittest.TestCase):
    def setUp(self):
        self.fleet = {
            "vyos-r1": RouterSpec("vyos-r1", "192.168.122.10"),
            "vyos-r2": RouterSpec("vyos-r2", "192.168.122.11"),
            "vyos-r3": RouterSpec("vyos-r3", "192.168.122.12"),
        }
        self.states = {
            "vyos-r1": {
                "shows": {
                    "show ip ospf neighbor": "10.255.0.2 1 Full/- 5m 35s 10.10.12.2 eth7\n10.255.0.3 1 Full/- 5m 35s 10.10.13.2 eth6\n",
                },
                "ping_ok": {"10.255.0.2", "10.255.0.3"},
            },
            "vyos-r2": {
                "shows": {
                    "show ip ospf neighbor": "10.255.0.3 1 Full/- 5m 35s 10.10.23.2 eth5\n",
                    "show ip route ospf": "O>* 0.0.0.0/0 [110/1] via 10.10.12.1, eth7\n",
                },
                "ping_ok": {"10.255.0.1", "10.255.0.3"},
            },
            "vyos-r3": {
                "shows": {},
                "ping_ok": {"10.255.0.1", "10.255.0.2"},
            },
        }
        self.runner = CCNPRunner(
            fleet=self.fleet,
            client_factory=lambda spec: FakeVyosClient(spec, self.states[spec.name]),
        )

    def test_list_get_deploy_and_grade_lab(self):
        listed = self.runner.list_labs(domain="OSPF")
        self.assertTrue(listed["ok"])
        self.assertEqual(listed["total"], 3)

        brief = self.runner.get_lab("encor-01-ospf-single-area")
        self.assertTrue(brief["ok"])
        self.assertNotIn("solution_config", brief)

        dep = self.runner.deploy_lab("encor-01-ospf-single-area", mode="solution")
        self.assertTrue(dep["ok"])
        self.assertEqual(self.states["vyos-r1"]["reset_count"], 1)

        grade = self.runner.grade_lab("encor-01-ospf-single-area")
        self.assertTrue(grade["ok"])
        self.assertTrue(grade["passed"])
        self.assertEqual(grade["percent"], 100.0)

    def test_ticket_injection_and_grading(self):
        inj = self.runner.inject_ticket("tshoot-01-ospf-mtu-mismatch")
        self.assertTrue(inj["ok"])
        self.assertNotIn("root_cause", inj)
        self.assertTrue(any("mtu 1400" in c for c in self.states["vyos-r2"]["config"]))

        grade = self.runner.grade_ticket("tshoot-01-ospf-mtu-mismatch")
        self.assertTrue(grade["passed"])
        self.assertIn("root_cause", grade)

    def test_cisco_to_vyos_lookup(self):
        ref = self.runner.cisco_to_vyos("bgp")
        self.assertTrue(ref["ok"])
        self.assertTrue(ref["mappings"])

    def test_ccnp_mcp_attestation_integrity(self):
        import verify_attestation

        ok, errors = verify_attestation.verify(ROOT / "mcp-servers" / "ccnp-mcp")
        self.assertTrue(ok, f"CCNP_MCP attestation failed: {errors}")

    def test_runtime_multi_router_resolution(self):
        from runtime import Runtime

        with tempfile.TemporaryDirectory() as td:
            rt = Runtime({
                "NETCLAW_EDGE_DATA": td,
                "NETCLAW_EDGE_HOSTNAME": "vyos-r1",
                "VYOS_HOST": "192.168.122.10",
                "VYOS_API_KEY": "lab-key",
                "VYOS_FLEET": "vyos-r1=192.168.122.10,vyos-r2=192.168.122.11,vyos-r3=192.168.122.12",
                "NETCLAW_EDGE_FLOW_PORT": "0",
            })
            self.assertEqual(rt.fleet_names(), ["vyos-r1", "vyos-r2", "vyos-r3"])
            self.assertEqual(rt.resolve_router("/edge (vyos-r2)"), "vyos-r2")
            self.assertEqual(rt.resolve_router("vyos-r3 ospf"), "vyos-r3")
            self.assertEqual(rt.resolve_router("/edge"), "vyos-r1")
            self.assertEqual(rt.transport_for("vyos-r2").host, "192.168.122.11")
            self.assertEqual(rt.transport_for("vyos-r3").host, "192.168.122.12")


if __name__ == "__main__":
    unittest.main()
