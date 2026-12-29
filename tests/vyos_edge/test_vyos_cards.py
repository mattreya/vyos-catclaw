"""Unit tests for CatClaw-VyOS dashboard extension card registry and collectors."""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp-servers" / "vyos-edge-mcp"))

import card_ext
from device import Device
from test_vyos_policy_and_engine import FakeVyosTransport


class _FakeRuntime:
    def __init__(self):
        self.t = FakeVyosTransport()
        self.env = {}

    def device(self):
        return Device(self.t)


class TestVyosCards(unittest.TestCase):
    def test_registry_loads_cleanly(self):
        card_ext.reset()
        reg = card_ext.registry()
        probs = card_ext.problems()
        self.assertEqual(probs, [], f"Extension cards failed to load: {probs}")
        for expected in ("system", "protocols", "vrf", "firewall_nat", "time", "identity"):
            self.assertIn(expected, reg)

    def test_vyos_cards_collect(self):
        rt = _FakeRuntime()
        sys_data = card_ext.collect(rt, "system")
        self.assertTrue(sys_data["available"])
        self.assertEqual(sys_data["hostname"], "vyos-r1")
        self.assertEqual(sys_data["interfaces_up"], 1)

        id_data = card_ext.collect(rt, "identity")
        self.assertTrue(id_data["available"])
        self.assertTrue(id_data["ssh"])
        self.assertFalse(id_data["telnet"])

        fw_data = card_ext.collect(rt, "firewall_nat")
        self.assertTrue(fw_data["available"])


if __name__ == "__main__":
    unittest.main()
