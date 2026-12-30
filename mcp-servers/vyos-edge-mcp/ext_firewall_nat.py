"""VyOS Firewall (nftables) & NAT card for CatClaw-VyOS `/edge` dashboard."""
from __future__ import annotations
import time
import vyos_parse as VP

ID = "firewall_nat"
TITLE = "VyOS Firewall & NAT"
SECTION = "security"
WIDTH = 12
EVERY = 60


def collect(rt):
    try:
        t = rt.device().t
        fw_txt = t.run("show firewall summary")
        if "Invalid command" in fw_txt or not fw_txt.strip():
            fw_txt = t.run("show configuration commands | match ^set firewall")
        fw = VP.parse_firewall_summary(fw_txt)
        snat = VP.parse_nat_rules(t.run("show nat source rules"))
        dnat = VP.parse_nat_rules(t.run("show nat destination rules"))
        return {
            "available": True,
            "checked_at": time.time(),
            "firewall": fw,
            "source_nat": snat,
            "destination_nat": dnat,
        }
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def ISSUES(data) -> list:
    out = []
    if not data or data.get("available") is False:
        return out
    fw = data.get("firewall") or {}
    if not fw.get("configured"):
        out.append({"severity": "info", "title": "No VyOS firewall rules configured",
                    "detail": "Firewall chains are not configured on this router."})
    return out


HTML = '<div id="firewall_nat_body" class=mut>Loading\u2026</div>'

JS = r'''d=>{const b=document.getElementById('firewall_nat_body');if(!b)return;const E=esc;
if(!d||d.available===false){b.innerHTML='<div class=bad>Unavailable: '+E(d&&d.error||'unknown')+'</div>';return}
const fw=d.firewall||{},sn=d.source_nat||[],dn=d.destination_nat||[];
let h='<div class=mut>Firewall: '+(fw.configured?'<b>'+E(fw.rule_count)+' rule(s)</b> across '+E((fw.chains||[]).length)+' chain(s)':'not configured')+' &middot; Source NAT: <b>'+E(sn.length)+'</b> &middot; Dest NAT: <b>'+E(dn.length)+'</b></div>';
if((fw.chains||[]).length){h+='<table><thead><tr><th>Family</th><th>Hook</th><th>Default</th><th>Rules</th></tr></thead><tbody>'+fw.chains.map(c=>'<tr><td>'+E(c.family)+'</td><td class=mono>'+E(c.hook)+'</td><td>'+E(c.default_action)+'</td><td>'+E(c.rules)+'</td></tr>').join('')+'</tbody></table>'}
if(sn.length){h+='<h4>Source NAT</h4><table><thead><tr><th>Rule</th><th>Source</th><th>Dest</th><th>Out</th><th>Translation</th></tr></thead><tbody>'+sn.map(r=>'<tr><td>'+E(r.rule)+'</td><td class=mono>'+E(r.source)+'</td><td class=mono>'+E(r.destination)+'</td><td class=mono>'+E(r.outbound_or_inbound)+'</td><td class=mono>'+E(r.translation)+'</td></tr>').join('')+'</tbody></table>'}
b.innerHTML=h}'''
