"""VyOS Identity & Management Services card for `/edge` (local users, SSH, HTTPS API)."""
from __future__ import annotations
import re
import time

ID = "identity"
TITLE = "VyOS Identity & Access"
SECTION = "security"
WIDTH = 6
EVERY = 120


def collect(rt):
    try:
        t = rt.device().t
        cfg = t.run("show configuration commands")
        users = sorted(set(re.findall(r"set\s+system\s+login\s+user\s+([A-Za-z0-9._-]+)", cfg)))
        ssh_on = bool(re.search(r"^set\s+service\s+ssh\b", cfg, re.M))
        https_on = bool(re.search(r"^set\s+service\s+https\b", cfg, re.M))
        api_on = bool(re.search(r"^set\s+service\s+https\s+api\b", cfg, re.M))
        telnet_on = bool(re.search(r"^set\s+service\s+telnet\b", cfg, re.M))
        return {
            "available": True,
            "checked_at": time.time(),
            "users": users,
            "ssh": ssh_on,
            "https": https_on,
            "https_api": api_on,
            "telnet": telnet_on,
        }
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def ISSUES(data) -> list:
    out = []
    if not data or data.get("available") is False:
        return out
    if data.get("telnet"):
        out.append({"severity": "high", "title": "Telnet enabled on VyOS",
                    "detail": "Cleartext telnet management is enabled; disable `service telnet`."})
    return out


HTML = '<div id="identity_body" class=mut>Loading\u2026</div>'

JS = r'''d=>{const b=document.getElementById('identity_body');if(!b)return;const E=esc;
if(!d||d.available===false){b.innerHTML='<div class=bad>Unavailable: '+E(d&&d.error||'unknown')+'</div>';return}
b.innerHTML='<table><tbody>'+
 '<tr><td>Local users</td><td class=mono>'+E((d.users||[]).join(', ')||'none')+'</td></tr>'+
 '<tr><td>SSH</td><td class="'+(d.ssh?'ok':'warn')+'">'+(d.ssh?'enabled':'disabled')+'</td></tr>'+
 '<tr><td>HTTPS REST API</td><td class="'+(d.https_api?'ok':'mut')+'">'+(d.https_api?'enabled':'disabled')+'</td></tr>'+
 '<tr><td>Telnet</td><td class="'+(d.telnet?'bad':'ok')+'">'+(d.telnet?'enabled (insecure)':'disabled')+'</td></tr>'+
 '</tbody></table>'}'''
