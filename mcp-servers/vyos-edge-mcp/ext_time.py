"""VyOS Time & NTP (chrony) card for `/edge`."""
from __future__ import annotations
import time
import vyos_parse as VP

ID = "time"
TITLE = "Time & NTP (chrony)"
SECTION = "overview"
WIDTH = 6
EVERY = 60


def collect(rt):
    try:
        t = rt.device().t
        date_txt = t.run("show date").strip()
        ntp_txt = t.run("show ntp")
        ntp = VP.parse_ntp(ntp_txt)
        return {
            "available": True,
            "checked_at": time.time(),
            "router_clock": date_txt,
            "ntp": ntp,
        }
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def ISSUES(data) -> list:
    out = []
    if not data or data.get("available") is False:
        return out
    ntp = data.get("ntp") or {}
    if ntp.get("peers") and not ntp.get("synchronized"):
        out.append({"severity": "attention", "title": "VyOS NTP not synchronized",
                    "detail": "NTP peers are configured, but none is currently selected (*)."})
    return out


HTML = '<div id="time_body" class=mut>Loading\u2026</div>'

JS = r'''d=>{const b=document.getElementById('time_body');if(!b)return;const E=esc;
if(!d||d.available===false){b.innerHTML='<div class=bad>Unavailable: '+E(d&&d.error||'unknown')+'</div>';return}
const ntp=d.ntp||{};
let h='<div class=mut>Clock: <b>'+E(d.router_clock||'-')+'</b> &middot; NTP: '+(ntp.synchronized?'<span class=ok>synced ('+E(ntp.selected)+')</span>':'<span class=warn>unsynced</span>')+'</div>';
if((ntp.peers||[]).length){h+='<table><thead><tr><th>Mode</th><th>Server</th><th>Stratum</th><th>Reach</th></tr></thead><tbody>'+ntp.peers.map(p=>'<tr><td class=mono>'+E(p.mode)+'</td><td class=mono>'+E(p.server)+'</td><td>'+E(p.stratum)+'</td><td>'+E(p.reach)+'</td></tr>').join('')+'</tbody></table>'}
b.innerHTML=h}'''
