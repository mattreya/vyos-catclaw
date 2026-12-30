"""VyOS VRF card for `/edge`: per-VRF routing table, interfaces, OSPF neighbours and route counts."""
from __future__ import annotations
import time
import protocols as P
import vyos_parse as VP
from ext_protocols import run_cmd, read_ospf

ID = "vrf"
TITLE = "VRFs"
SECTION = "routing"
WIDTH = 12
EVERY = 60
MGMT = ("mgmt", "management", "mgmt-vrf")


def collect(rt):
    try:
        t = rt.device().t
        vtxt, err = run_cmd(t, "show vrf", allow_empty=True)
        if err:
            return {"available": False, "error": f"cannot read VyOS VRFs: {err}"}
        cfg, cerr = run_cmd(t, "show configuration commands | match ^set vrf", allow_empty=True)
        procs = P.parse_router_lines(cfg or "").get("ospf", []) if cfg is not None else []
        vrfs = []
        for v in VP.parse_vrf_table(vtxt or ""):
            mgmt = v["name"].lower() in MGMT
            mine = [o for o in procs if o["vrf"] == v["name"]]
            ospf = [read_ospf(t, o["pid"], {}, v["name"]) for o in mine]
            rs, rerr = run_cmd(t, f"show ip route vrf {v['name']} summary", allow_empty=True)
            rib = VP.parse_route_summary(rs or "") if rs else {}
            vrfs.append({
                "name": v["name"],
                "rd": v["rd"],
                "table": v["table"],
                "state": v["state"],
                "mgmt": mgmt,
                "interfaces": v["interfaces"],
                "ospf": ospf,
                "ospf_known": cerr is None,
                "routes": rib.get("total") if rib else None,
                "routes_by_source": {k: n for k, n in rib.items() if k != "total"} if rib else None,
                "routes_error": None if rib else (rerr or None),
            })
        return {
            "available": True,
            "checked_at": time.time(),
            "vrfs": vrfs,
            "config_error": cerr,
            "note": "VyOS VRF table and per-VRF RIB summary.",
        }
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def ISSUES(data) -> list:
    out = []
    if not data or data.get("available") is False:
        return out
    for v in data.get("vrfs", []):
        if v["mgmt"]:
            continue
        for o in v.get("ospf") or []:
            for x in o.get("neighbours") or []:
                if not x["up"]:
                    out.append({
                        "severity": "high",
                        "title": f"VRF {v['name']}: OSPF neighbour {x['id']} is {x['state']}",
                        "detail": f"OSPF neighbour {x['id']} in VRF {v['name']} is not Full.",
                    })
    return out


HTML = '<div id="vrf_body" class=mut>Loading\u2026</div>'

JS = r'''d=>{const b=document.getElementById('vrf_body');if(!b)return;const E=esc;
if(!d||d.available===false){b.innerHTML='<div class=bad>Unavailable: '+E(d&&d.error||'unknown')+'</div>';return}
if(!(d.vrfs||[]).length){b.innerHTML='<div class=mut>No VRFs configured (using default routing table).</div>';return}
b.innerHTML='<table><thead><tr><th>VRF</th><th>Table</th><th>Interfaces</th><th>Routes</th></tr></thead><tbody>'+d.vrfs.map(v=>'<tr><td class=mono>'+E(v.name)+'</td><td>'+E(v.table)+'</td><td class=mono>'+E((v.interfaces||[]).join(', ')||'-')+'</td><td>'+E(v.routes!=null?v.routes:'-')+'</td></tr>').join('')+'</tbody></table>'}'''
