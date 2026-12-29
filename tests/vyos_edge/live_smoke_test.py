#!/usr/bin/env python3
"""Live end-to-end integration test: exercises CatClaw-VyOS Edge Border against a running VyOS Docker container.

Tests:
  1. Edge /healthz reports ok=True, platform=vyos, phase=ready
  2. VyOS SSH authentication -> Edge /auth/login (privilege 15, approver)
  3. Edge /edge/api/state, /edge/api/l3interfaces, /edge/api/ifcounters return live VyOS data
  4. Edge /edge/api/ext/{system,protocols,vrf,firewall_nat,identity,time} all return available=True
  5. Diagnostics /edge/api/diag/errors and /edge/api/diag/ping work live against VyOS
  6. Propose -> Approve -> Apply -> Verify -> Rollback of a harmless dummy interface `dum299` on live VyOS!
"""
from __future__ import annotations
import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

EDGE_URL = os.environ.get("CATCLAW_EDGE_URL", "https://127.0.0.1:8443").rstrip("/")
VYOS_USER = os.environ.get("VYOS_USERNAME", "vyos")
VYOS_PASS = os.environ.get("VYOS_PASSWORD", "vyos")


def _opener():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    cj = CookieJar()
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
        urllib.request.HTTPCookieProcessor(cj),
    )


def _json(opener, method: str, path: str, body: dict | None = None, form: dict | None = None, headers: dict | None = None):
    url = f"{EDGE_URL}{path}"
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    with opener.open(req, timeout=60) as resp:
        raw = resp.read().decode(errors="replace")
        try:
            return resp.status, json.loads(raw)
        except json.JSONDecodeError:
            return resp.status, raw


def main():
    op = _opener()

    print("1. Waiting for /healthz ready...")
    deadline = time.time() + 120
    health = None
    while time.time() < deadline:
        try:
            st, data = _json(op, "GET", "/healthz")
            if st == 200 and isinstance(data, dict) and data.get("ok") and data.get("phase") == "ready":
                health = data
                break
        except Exception:
            pass
        time.sleep(2)
    assert health is not None, "CatClaw-VyOS Edge did not become ready on /healthz"
    assert health.get("platform") == "vyos", f"Expected platform=vyos, got {health}"
    print(f"   OK: /healthz -> platform={health['platform']} host={health['host']} api_enabled={health.get('api_enabled')} version={health['version']}")

    print("2. Signing in to /auth/login using VyOS SSH credentials...")
    # Retry login briefly while VyOS systemd finishes bringing up sshd
    logged_in = False
    for _ in range(30):
        try:
            st, _ = _json(op, "POST", "/auth/login", form={"username": VYOS_USER, "password": VYOS_PASS})
            if st == 200:
                st2, state = _json(op, "GET", "/edge/api/state")
                if st2 == 200 and isinstance(state, dict) and state.get("user") == VYOS_USER:
                    logged_in = True
                    break
        except Exception:
            pass
        time.sleep(2)
    assert logged_in, "Could not sign in to CatClaw-VyOS using VyOS SSH credentials"
    assert state.get("role") == "approver", f"Expected approver role, got {state}"
    print(f"   OK: signed in as {state['user']} (role={state['role']}, privilege={state['privilege']}, hostname={state['hostname']})")

    print("3. Reading live VyOS interfaces and counters...")
    st, l3 = _json(op, "GET", "/edge/api/l3interfaces")
    assert st == 200 and l3.get("available"), f"l3interfaces failed: {l3}"
    print(f"   OK: /edge/api/l3interfaces -> {l3['total']} interfaces ({l3['assigned']} assigned)")

    st, cnt = _json(op, "GET", "/edge/api/ifcounters")
    assert st == 200 and cnt.get("available"), f"ifcounters failed: {cnt}"
    print(f"   OK: /edge/api/ifcounters -> {len(cnt['rows'])} interfaces with counters")

    print("4. Reading live VyOS dashboard extension cards...")
    for cid in ("system", "protocols", "vrf", "firewall_nat", "identity", "time"):
        st, card = _json(op, "GET", f"/edge/api/ext/{cid}")
        assert st == 200 and card.get("available") is True, f"Card {cid} failed: {card}"
        extra = ""
        if cid == "system":
            extra = f" (version={card['version'].get('version')}, host={card.get('hostname')}, ifaces={card['interfaces_up']}/{card['interfaces_total']})"
        print(f"   OK: /edge/api/ext/{cid} -> available=True{extra}")

    print("5. Testing VyOS diagnostics (ping & errors)...")
    ping_target = os.environ.get("CATCLAW_PING_TARGET", "10.249.240.20")
    st, p_res = _json(op, "POST", "/edge/api/diag/ping", body={"target": ping_target, "repeat": 2, "size": 64})
    assert st == 200 and p_res.get("ok") and p_res["result"].get("ok"), f"diag ping failed: {p_res}"
    print(f"   OK: ping {ping_target} -> {p_res['result'].get('parsed')}")

    st, e_res = _json(op, "POST", "/edge/api/diag/errors", body={})
    assert st == 200 and e_res.get("ok") and e_res["result"].get("ok"), f"diag errors failed: {e_res}"
    print(f"   OK: diag errors -> {len(e_res['result']['interfaces'])} interface(s) parsed")

    print("6. Testing Propose -> Approve -> Apply -> Verify -> Rollback on live VyOS (dummy dum299)...")
    line = "set interfaces dummy dum299 address '10.255.255.99/32'"
    st, prop = _json(op, "POST", "/edge/api/change/propose", body={
        "operation": "create",
        "target": "interfaces dummy dum299",
        "diff": "Live smoke test: add dummy interface dum299",
        "cli": [line],
        "expect_present": ["set interfaces dummy dum299 address '10.255.255.99/32'"],
    })
    assert st == 200 and prop.get("ok"), f"Propose failed: {prop}"
    pid = prop["change"]["id"]
    print(f"   Proposed: {pid}")

    st, appr = _json(op, "POST", "/edge/api/change/approve", body={"id": pid})
    assert st == 200 and appr.get("ok"), f"Approve failed: {appr}"
    print(f"   Approved: {pid}")

    st, appl = _json(op, "POST", "/edge/api/change/apply", body={"id": pid})
    assert st == 200 and appl.get("ok"), f"Apply failed: {appl}"
    assert appl["change"]["state"] == "verified", f"Expected verified state, got {appl}"
    print(f"   Applied & Verified on live VyOS: {pid}")

    st, rb = _json(op, "POST", "/edge/api/change/rollback", body={"id": pid})
    assert st == 200 and rb.get("ok"), f"Rollback failed: {rb}"
    assert rb["change"]["state"] == "rolled_back", f"Expected rolled_back, got {rb}"
    print(f"   Rolled back cleanly on live VyOS: {pid}")

    print("\nALL LIVE CATCLAW-VYOS INTEGRATION TESTS PASSED!")


if __name__ == "__main__":
    main()
