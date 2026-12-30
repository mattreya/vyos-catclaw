"""VyOS/FRR Routing Protocols & LLDP card for `/edge` (BGP, OSPF, IS-IS, RIB summary, LLDP)."""
from __future__ import annotations
import time
import protocols as P
import vyos_parse as VP

ID = "protocols"
TITLE = "Routing protocols (FRR) and LLDP"
SECTION = "routing"
WIDTH = 12
EVERY = 60

CHAT_HINT = (
    "VyOS/FRR routing and LLDP: use edge_posture, edge_card('protocols'), edge_card('vrf'), "
    "or device_show('show ip bgp summary' | 'show ip ospf neighbor' | 'show isis neighbor' | "
    "'show ip route summary' | 'show lldp neighbors detail' | 'show vrf')."
)

NAMES = {"bgp": "BGP", "ospf": "OSPF", "isis": "IS-IS"}


def run_cmd(t, cmd, allow_empty=False):
    try:
        text = t.run(cmd)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:100]}"
    if allow_empty and not (text or "").strip():
        return "", None
    err = P.cli_error(text)
    return (None, err) if err else (text, None)


def failed(name, why):
    return {"name": name, "error": why, "neighbours": None, "up": None, "total": None}


def _finish(block):
    n = block["neighbours"]
    block["total"], block["up"] = len(n), sum(1 for x in n if x["up"])
    return block


def read_bgp(t, rib):
    txt, err = run_cmd(t, "show ip bgp summary")
    if err:
        return failed("BGP", err)
    if "not configured" in txt.lower() or "not running" in txt.lower():
        return failed("BGP", "BGP is not running")
    s = VP.parse_bgp_summary(txt)
    return _finish({
        "name": "BGP",
        "router_id": s["router_id"],
        "as": s["as"],
        "neighbours": s["neighbours"],
        "rib_prefixes": rib.get("bgp"),
    })


def read_ospf(t, pid, rib, vrf=None):
    cmd = f"show ip ospf vrf {vrf} neighbor" if vrf else "show ip ospf neighbor"
    txt, err = run_cmd(t, cmd, allow_empty=True)
    if err:
        return failed(f"OSPF{f' ({vrf})' if vrf else ''}", err)
    nb = VP.parse_ospf_neighbors(txt)
    return _finish({
        "name": f"OSPF{f' vrf {vrf}' if vrf else ''}",
        "pid": pid,
        "vrf": vrf,
        "neighbours": nb,
        "rib_prefixes": rib.get("ospf"),
    })


def read_isis(t, tag, rib):
    txt, err = run_cmd(t, "show isis neighbor", allow_empty=True)
    if err:
        return failed("IS-IS", err)
    nb = VP.parse_isis_neighbors(txt)
    return _finish({"name": "IS-IS", "neighbours": nb, "rib_prefixes": rib.get("isis")})


def read_lldp(t):
    txt, err = run_cmd(t, "show lldp neighbors detail", allow_empty=True)
    if err:
        if "not configured" in err.lower() or "not enabled" in err.lower():
            return {"enabled": False, "neighbours": [], "error": None}
        return {"enabled": None, "neighbours": None, "error": err}
    return {"enabled": True, "neighbours": VP.parse_lldp_detail(txt), "error": None}


def collect(rt):
    try:
        t = rt.device().t
        txt, err = run_cmd(t, "show configuration commands | match ^set protocols", allow_empty=True)
        if err and err != "empty reply":
            return {"available": False, "error": f"cannot read VyOS routing config: {err}"}
        cfg = P.parse_router_lines(txt or "")
        rsum, rerr = run_cmd(t, "show ip route summary", allow_empty=True)
        rib = VP.parse_route_summary(rsum or "") if rsum else {}
        prot = {}
        if "bgp" in cfg:
            prot["bgp"] = read_bgp(t, rib)
        procs = [o for o in cfg.get("ospf", []) if not o["vrf"]]
        if procs:
            prot["ospf"] = read_ospf(t, "default", rib)
        if "isis" in cfg:
            prot["isis"] = read_isis(t, "default", rib)
        return {
            "available": True,
            "checked_at": time.time(),
            "none_configured": not prot,
            "protocols": prot,
            "rib": rib or None,
            "rib_error": rerr,
            "lldp": read_lldp(t),
        }
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def _blocks(data):
    for k, b in (data.get("protocols") or {}).items():
        for x in (b.get("multi") or [b]):
            yield k, x


def ISSUES(data) -> list:
    out = []
    if not data or data.get("available") is False:
        return out
    for k, b in _blocks(data):
        name = b.get("name") or NAMES.get(k, k)
        if b.get("error"):
            out.append({"severity": "attention", "title": f"{name}: state unreadable", "detail": b["error"]})
            continue
        if not b["neighbours"]:
            out.append({"severity": "attention", "title": f"{name} configured with no neighbours",
                        "detail": f"{name} is configured on VyOS but has no active peers."})
        for n in b["neighbours"]:
            if not n["up"]:
                out.append({"severity": "high", "title": f"{name} neighbour {n['id']} is {n['state']}",
                            "detail": f"{name} peer {n['id']} ({n.get('detail', '')}) is not established/full."})
    return out


HTML = '<div id="protocols_body" class=mut>Loading\u2026</div>'

JS = r'''d=>{const b=document.getElementById('protocols_body');if(!b)return;const E=esc;
if(!d||d.available===false){b.innerHTML='<div class=bad>Unavailable: '+E(d&&d.error||'unknown')+'</div>';return}
let h='';
if(d.rib){const parts=Object.entries(d.rib).filter(([k,v])=>k!=='total'&&v).map(([k,v])=>E(k)+' '+E(v));
 h+='<div class=mut>RIB total: <b>'+E(d.rib.total||0)+'</b>'+(parts.length?' ('+parts.join(', ')+')':'')+'</div>'}
const ps=d.protocols||{};
if(d.none_configured){h+='<div class=mut>No dynamic routing protocols (BGP/OSPF/IS-IS) configured.</div>'}
for(const [k,p] of Object.entries(ps)){
 if(p.error){h+='<div class=warn>'+E(p.name)+': '+E(p.error)+'</div>';continue}
 h+='<h4>'+E(p.name)+(p.as?' (AS '+E(p.as)+')':'')+' — <span class="'+(p.up===p.total&&p.total?'ok':'warn')+'">'+E(p.up)+'/'+E(p.total)+' up</span></h4>';
 if((p.neighbours||[]).length){h+='<table><thead><tr><th>Neighbour</th><th>State</th><th>Detail</th></tr></thead><tbody>'+p.neighbours.map(n=>'<tr><td class=mono>'+E(n.id)+'</td><td class="'+(n.up?'ok':'bad')+'">'+E(n.state)+'</td><td class=mut>'+E(n.detail||'')+'</td></tr>').join('')+'</tbody></table>'}
}
const ll=d.lldp||{};
if((ll.neighbours||[]).length){h+='<h4>LLDP Neighbours ('+ll.neighbours.length+')</h4><table><thead><tr><th>Local If</th><th>System</th><th>Remote Port</th><th>Mgmt IP</th></tr></thead><tbody>'+ll.neighbours.map(n=>'<tr><td class=mono>'+E(n.local_if)+'</td><td>'+E(n.system||n.chassis||'-')+'</td><td class=mono>'+E(n.port_id||'-')+'</td><td class=mono>'+E(n.mgmt||'-')+'</td></tr>').join('')+'</tbody></table>'}
b.innerHTML=h||'<div class=mut>No routing data.</div>'}'''
