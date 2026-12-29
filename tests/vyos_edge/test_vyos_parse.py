"""Unit tests for VyOS 1.4/1.5 (Rolling) and FRR output parsers."""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp-servers" / "vyos-edge-mcp"))
import vyos_parse as VP


SAMPLE_VERSION = """\
Version:          VyOS 1.5-rolling-202612270020
Release train:    current
Built by:         autobuild@vyos.net
Built on:         Sun 27 Dec 2026 00:20 UTC
Architecture:     x86_64
Boot via:         livecd
Hardware model:   Standard PC (Q35 + ICH9, 2009)
"""

SAMPLE_UPTIME = """\
Uptime: 2h 14m 55s
Load averages:
1  minute:   0.12
5  minutes:  0.18
15 minutes:  0.09
"""

SAMPLE_MEMORY = """\
Total: 2.00 GiB
Free:  1.40 GiB
Used:  614.40 MiB
"""

SAMPLE_INTERFACES = """\
Codes: S - State, L - Link, u - Up, D - Down, A - Admin Down
Interface    IP Address          MAC                VRF        MTU  S/L    Description
-----------  ------------------  -----------------  -------  -----  -----  --------------------
eth0         172.30.0.10/24      02:42:ac:1e:00:0a  default   1500  u/u    CatClaw Management
eth1         10.10.12.1/30       02:42:ac:1e:01:0a  default   1500  u/u    To vyos-r2
eth2         -                   02:42:ac:1e:02:0a  default   1500  u/D    Unused uplink
lo           127.0.0.1/8                            default  65536  u/u
             10.255.0.1/32
             ::1/128
"""

SAMPLE_BGP = """\
IPv4 Unicast Summary:
BGP router identifier 10.255.0.1, local AS number 65001 vrf-id 0
BGP table version 4
RIB entries 3, using 552 bytes of memory

Neighbor        V         AS   MsgRcvd   MsgSent   TblVer  InQ OutQ  Up/Down State/PfxRcd   PfxSnt Desc
10.10.12.2      4      65002        42        41        4    0    0 00:18:12            3        2 vyos-r2
10.10.13.2      4      65003         0         0        0    0    0    never       Active        0 peer-down
"""

SAMPLE_OSPF = """\
Neighbor ID     Pri State           Up Time         Dead Time Address         Interface                        RXmtL RqstL DBsmL
10.255.0.2        1 Full/DR         15m12s            38.221s 10.10.12.2      eth1:10.10.12.1                      0     0     0
"""

SAMPLE_ROUTE_SUMMARY = """\
Route Source         Routes               FIB  (vrf default)
kernel               1                    1
connected            3                    3
static               1                    1
bgp                  2                    2
ospf                 4                    4
------
Totals               11                   11
"""

SAMPLE_VRF = """\
Name         State    Table    Interfaces
-----------  -------  -------  ------------
blue         up       100      eth3, dum100
mgmt         up       200      eth0
"""

SAMPLE_FIREWALL = """\
ipv4 forward filter drop 5
ipv4 input filter drop 3
"""

SAMPLE_NAT = """\
Rule    Source         Destination    Out-Int    Translation
------  -------------  -------------  ---------  -------------
100     10.10.0.0/16   0.0.0.0/0      eth0       masquerade
"""

SAMPLE_NTP = """\
^* 162.159.200.1                  3   6   377    21    -89us[ -105us] +/-   12ms
^+ 129.6.15.28                    1   6   377    20   +320us[ +301us] +/-   22ms
"""

SAMPLE_PING = """\
PING 10.10.12.2 (10.10.12.2) 100(128) bytes of data.
108 bytes from 10.10.12.2: icmp_seq=1 ttl=64 time=0.412 ms
108 bytes from 10.10.12.2: icmp_seq=2 ttl=64 time=0.398 ms

--- 10.10.12.2 ping statistics ---
2 packets transmitted, 2 received, 0% packet loss, time 1002ms
rtt min/avg/max/mdev = 0.398/0.405/0.412/0.007 ms
"""

SAMPLE_TRACE = """\
traceroute to 10.255.0.2 (10.255.0.2), 15 hops max, 60 byte packets
 1  10.10.12.2  0.512 ms  0.488 ms
 2  10.255.0.2  0.710 ms  0.695 ms
"""


class TestVyosParsers(unittest.TestCase):
    def test_version(self):
        v = VP.parse_version(SAMPLE_VERSION)
        self.assertEqual(v["version"], "VyOS 1.5-rolling-202612270020")
        self.assertEqual(v["release_train"], "current")
        self.assertEqual(v["architecture"], "x86_64")
        self.assertEqual(v["platform"], "vyos")

    def test_uptime_and_memory(self):
        u = VP.parse_uptime(SAMPLE_UPTIME)
        self.assertEqual(u["uptime"], "2h 14m 55s")
        self.assertAlmostEqual(u["load_5m"], 0.18)
        m = VP.parse_memory(SAMPLE_MEMORY)
        self.assertIsNotNone(m)
        self.assertAlmostEqual(m["total_mb"], 2048.0)
        self.assertAlmostEqual(m["used_pct"], 30.0)

    def test_interfaces(self):
        rows = VP.parse_interfaces(SAMPLE_INTERFACES)
        self.assertEqual(len(rows), 4)
        by_name = {r["interface"]: r for r in rows}
        self.assertTrue(by_name["eth0"]["up"])
        self.assertEqual(by_name["eth0"]["ip"], "172.30.0.10/24")
        self.assertEqual(by_name["eth0"]["description"], "CatClaw Management")
        self.assertFalse(by_name["eth2"]["up"])
        self.assertEqual(by_name["eth2"]["ip"], "unassigned")
        self.assertIn("10.255.0.1/32", by_name["lo"]["addresses"])

    def test_bgp_ospf_routes_vrf(self):
        bgp = VP.parse_bgp_summary(SAMPLE_BGP)
        self.assertEqual(bgp["router_id"], "10.255.0.1")
        self.assertEqual(bgp["as"], 65001)
        self.assertEqual(len(bgp["neighbours"]), 2)
        self.assertTrue(bgp["neighbours"][0]["up"])
        self.assertEqual(bgp["neighbours"][0]["prefixes"], 3)
        self.assertFalse(bgp["neighbours"][1]["up"])

        ospf = VP.parse_ospf_neighbors(SAMPLE_OSPF)
        self.assertEqual(len(ospf), 1)
        self.assertTrue(ospf[0]["up"])
        self.assertEqual(ospf[0]["interface"], "eth1")

        rib = VP.parse_route_summary(SAMPLE_ROUTE_SUMMARY)
        self.assertEqual(rib["total"], 11)
        self.assertEqual(rib["bgp"], 2)
        self.assertEqual(rib["ospf"], 4)

        vrfs = VP.parse_vrf_table(SAMPLE_VRF)
        self.assertEqual(len(vrfs), 2)
        self.assertEqual(vrfs[0]["name"], "blue")
        self.assertEqual(vrfs[0]["interfaces"], ["eth3", "dum100"])

    def test_firewall_nat_ntp(self):
        fw = VP.parse_firewall_summary(SAMPLE_FIREWALL)
        self.assertTrue(fw["configured"])
        self.assertEqual(fw["rule_count"], 8)
        nat = VP.parse_nat_rules(SAMPLE_NAT)
        self.assertEqual(len(nat), 1)
        self.assertEqual(nat[0]["translation"], "masquerade")
        ntp = VP.parse_ntp(SAMPLE_NTP)
        self.assertTrue(ntp["synchronized"])
        self.assertEqual(ntp["selected"], "162.159.200.1")

    def test_ping_and_trace(self):
        p = VP.parse_ping_linux(SAMPLE_PING)
        self.assertEqual(p["sent"], 2)
        self.assertEqual(p["loss_pct"], 0.0)
        self.assertAlmostEqual(p["avg_ms"], 0.405)

        tr = VP.parse_traceroute_linux(SAMPLE_TRACE)
        self.assertTrue(tr["reached"])
        self.assertEqual(len(tr["hops"]), 2)


if __name__ == "__main__":
    unittest.main()
