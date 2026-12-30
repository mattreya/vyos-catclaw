"""VyOS System & Interfaces card for CatClaw-VyOS `/edge` dashboard."""
from __future__ import annotations
import time
import vyos_parse as VP

ID = "system"
TITLE = "VyOS System & Interfaces"
SECTION = "overview"
WIDTH = 12
EVERY = 30


def collect(rt):
    try:
        t = rt.device().t
        ver = VP.parse_version(t.run("show version"))
        up = VP.parse_uptime(t.run("show system uptime"))
        mem = VP.parse_memory(t.run("show system memory"))
        cpu = VP.parse_cpu(t.run("show system cpu"))
        ifaces = VP.parse_interfaces(t.run("show interfaces"))
        hn = VP.parse_hostname(t.run("show host name"))
        return {
            "available": True,
            "checked_at": time.time(),
            "hostname": hn,
            "version": ver,
            "uptime": up,
            "cpu": cpu,
            "memory": mem,
            "interfaces": ifaces,
            "interfaces_up": sum(1 for r in ifaces if r["up"]),
            "interfaces_total": len(ifaces),
        }
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def ISSUES(data) -> list:
    out = []
    if not data or data.get("available") is False:
        return out
    mem = data.get("memory") or {}
    if mem.get("used_pct") is not None and mem["used_pct"] >= 85:
        out.append({"severity": "high", "title": f"High VyOS memory usage ({mem['used_pct']}%)",
                    "detail": f"Used {mem.get('used_mb')} MB of {mem.get('total_mb')} MB."})
    down = [r["interface"] for r in data.get("interfaces") or [] if r["admin"] == "up" and not r["up"]]
    if down:
        out.append({"severity": "attention", "title": f"Link down on admin-up interface(s): {', '.join(down[:5])}",
                    "detail": f"{len(down)} interface(s) are administratively up with link down."})
    return out


HTML = '<div id="system_body" class=mut>Loading\u2026</div>'

JS = r'''d=>{const b=document.getElementById('system_body');if(!b)return;const E=esc;
if(!d||d.available===false){b.innerHTML='<div class=bad>Unavailable: '+E(d&&d.error||'unknown')+'</div>';return}
const v=d.version||{},u=d.uptime||{},m=d.memory||{};
let h='<div class=mut>Host: <b>'+E(d.hostname||'vyos')+'</b> &middot; Version: <b>'+E(v.version||'unknown')+'</b> &middot; Uptime: '+E(u.uptime||'-')+' &middot; Mem: '+(m.used_pct!=null?E(m.used_pct)+'%':'-')+' &middot; Interfaces: <b>'+E(d.interfaces_up)+'/'+E(d.interfaces_total)+'</b> up</div>';
const rows=d.interfaces||[];
if(rows.length){h+='<table><thead><tr><th>Interface</th><th>IP Address</th><th>VRF</th><th>MTU</th><th>S/L</th><th>Description</th></tr></thead><tbody>'+rows.map(r=>'<tr><td class=mono>'+E(r.interface)+'</td><td class=mono>'+E(r.ip)+'</td><td>'+E(r.vrf)+'</td><td>'+E(r.mtu||'-')+'</td><td class="'+(r.up?'ok':'warn')+'">'+E(r.state)+'</td><td>'+E(r.description||'')+'</td></tr>').join('')+'</tbody></table>'}
b.innerHTML=h}'''
