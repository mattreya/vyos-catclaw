"""Execution & automated live grading engine for CCNP_MCP."""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from ccnp_catalog import (
    CISCO_TO_VYOS,
    LABS,
    TICKETS,
    TOPOLOGY_ASCII,
    get_lab_by_id,
    get_ticket_by_id,
)
from vyos_fleet import RouterSpec, VyosRouterClient, load_fleet


class CCNPRunner:
    """Orchestrates CCNP lab listing, multi-router deployment, fault injection, and live grading."""

    def __init__(
        self,
        fleet: dict[str, RouterSpec] | None = None,
        client_factory: Callable[[RouterSpec], Any] = VyosRouterClient,
    ):
        self._fleet_override = fleet
        self._client_factory = client_factory

    def fleet(self) -> dict[str, RouterSpec]:
        return self._fleet_override if self._fleet_override is not None else load_fleet()

    def _client(self, router_name: str):
        f = self.fleet()
        spec = f.get(router_name)
        if spec is None:
            for k, v in f.items():
                if k.lower() == router_name.lower():
                    spec = v
                    break
        if spec is None:
            raise KeyError(
                f"Router '{router_name}' not found in VYOS_FLEET (available: {', '.join(f.keys()) or 'none'})"
            )
        return self._client_factory(spec)

    # -- Catalog queries --------------------------------------------------

    def list_labs(self, track: str = "", domain: str = "", difficulty: str = "", search: str = "") -> dict:
        t_q = track.strip().lower()
        d_q = domain.strip().lower()
        diff_q = difficulty.strip().lower()
        s_q = search.strip().lower()
        out = []
        for lab in LABS:
            if t_q and lab["track"].lower() != t_q:
                continue
            if d_q and d_q not in lab["domain"].lower():
                continue
            if diff_q and lab["difficulty"].lower() != diff_q:
                continue
            if s_q:
                hay = f"{lab['id']} {lab['title']} {lab['domain']} {lab['summary']} {lab['exam_blueprint']}".lower()
                if s_q not in hay:
                    continue
            out.append({
                "id": lab["id"],
                "title": lab["title"],
                "track": lab["track"],
                "domain": lab["domain"],
                "difficulty": lab["difficulty"],
                "exam_blueprint": lab["exam_blueprint"],
                "summary": lab["summary"],
                "check_count": len(lab["checks"]),
            })
        return {
            "ok": True,
            "total": len(out),
            "tracks": sorted({x["track"] for x in LABS}),
            "domains": sorted({x["domain"] for x in LABS}),
            "labs": out,
        }

    def get_lab(self, lab_id: str, include_hints: bool = True) -> dict:
        lab = get_lab_by_id(lab_id)
        if not lab:
            return {"ok": False, "error": f"Unknown lab '{lab_id}'. Call ccnp_list_labs() to see available IDs."}
        resp = {
            "ok": True,
            "id": lab["id"],
            "title": lab["title"],
            "track": lab["track"],
            "domain": lab["domain"],
            "difficulty": lab["difficulty"],
            "exam_blueprint": lab["exam_blueprint"],
            "summary": lab["summary"],
            "topology": TOPOLOGY_ASCII,
            "routers": list(lab["starter_config"].keys()),
            "objectives": lab["objectives"],
            "rubric": [
                {"router": c["router"], "points": c["points"], "description": c["description"]}
                for c in lab["checks"]
            ],
        }
        if include_hints:
            resp["hints"] = lab["hints"]
        return resp

    def get_solution(self, lab_id: str, router: str = "") -> dict:
        lab = get_lab_by_id(lab_id)
        if not lab:
            return {"ok": False, "error": f"Unknown lab '{lab_id}'."}
        sol = lab["solution_config"]
        if router.strip():
            rname = router.strip()
            if rname not in sol:
                return {"ok": False, "error": f"Router '{rname}' not in lab '{lab_id}' (have: {list(sol.keys())})."}
            sol = {rname: sol[rname]}
        return {"ok": True, "lab_id": lab["id"], "title": lab["title"], "solution_config": sol}

    def list_tickets(self, domain: str = "", difficulty: str = "") -> dict:
        d_q = domain.strip().lower()
        diff_q = difficulty.strip().lower()
        items = []
        for t in TICKETS:
            if d_q and d_q not in t["domain"].lower():
                continue
            if diff_q and t["difficulty"].lower() != diff_q:
                continue
            items.append({
                "id": t["id"],
                "title": t["title"],
                "track": t["track"],
                "domain": t["domain"],
                "difficulty": t["difficulty"],
                "base_lab_id": t["base_lab_id"],
                "symptom": t["symptom"],
            })
        return {"ok": True, "total": len(items), "tickets": items}

    def cisco_to_vyos(self, topic: str = "") -> dict:
        q = topic.strip().lower()
        if not q:
            return {"ok": True, "topics": list(CISCO_TO_VYOS.keys()), "reference": CISCO_TO_VYOS}
        for key, val in CISCO_TO_VYOS.items():
            if q == key or q in val["topic"].lower():
                return {"ok": True, "topic_key": key, **val}
        return {"ok": False, "error": f"Unknown topic '{topic}'. Available: {', '.join(CISCO_TO_VYOS.keys())}"}

    # -- Live multi-router fleet operations -------------------------------

    def fleet_status(self) -> dict:
        f = self.fleet()
        results = {}
        for name, spec in f.items():
            try:
                c = self._client_factory(spec)
                ver_raw = c.show("show version")
                ver_line = next((ln.strip() for ln in ver_raw.splitlines() if "Version:" in ln), ver_raw.splitlines()[0].strip() if ver_raw.strip() else "unknown")
                ifaces = c.show("show interfaces")
                ospf = ""
                try:
                    ospf = c.show("show ip ospf neighbor")
                except Exception:
                    pass
                bgp = ""
                try:
                    bgp = c.show("show ip bgp summary")
                except Exception:
                    pass
                results[name] = {
                    "reachable": True,
                    "host": spec.host,
                    "api_enabled": bool(spec.api_url and spec.api_key),
                    "version": ver_line,
                    "ospf_neighbors_full": len(re.findall(r"\bFull/", ospf)),
                    "bgp_configured": "BGP router identifier" in bgp,
                    "interfaces_summary": [
                        ln.strip() for ln in ifaces.splitlines()
                        if re.match(r"^(eth\d+|lo|dum\d+|tun\d+)", ln.strip()) and not re.search(r"\s-\s", ln)
                    ][:12],
                }
            except Exception as exc:
                results[name] = {
                    "reachable": False,
                    "host": spec.host,
                    "error": f"{type(exc).__name__}: {str(exc)[:180]}",
                }
        return {"ok": True, "routers": results, "topology": TOPOLOGY_ASCII}

    def fleet_show(self, router: str, command: str) -> dict:
        cmd = command.strip()
        if not cmd.startswith("show "):
            return {"ok": False, "error": "Only read-only `show ...` commands are permitted via ccnp_fleet_show."}
        try:
            out = self._client(router).show(cmd)
            return {"ok": True, "router": router, "command": cmd, "output": out[:8000]}
        except Exception as exc:
            return {"ok": False, "router": router, "error": f"{type(exc).__name__}: {str(exc)[:240]}"}

    def reset_baseline(self, routers: list[str] | None = None) -> dict:
        f = self.fleet()
        targets = routers or list(f.keys())
        out = {}
        for rname in targets:
            try:
                out[rname] = self._client(rname).reset_lab_dataplane(hostname=rname)
            except Exception as exc:
                out[rname] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:240]}"}
        return {"ok": all(v.get("ok") for v in out.values()), "routers": out}

    def deploy_lab(self, lab_id: str, mode: str = "starter", reset_first: bool = True) -> dict:
        lab = get_lab_by_id(lab_id)
        if not lab:
            return {"ok": False, "error": f"Unknown lab '{lab_id}'."}
        m = mode.strip().lower()
        if m not in ("starter", "solution"):
            return {"ok": False, "error": "mode must be 'starter' or 'solution'."}

        cfg_map = lab["starter_config"] if m == "starter" else lab["solution_config"]
        deployed = {}
        for rname, lines in cfg_map.items():
            try:
                client = self._client(rname)
                if reset_first:
                    client.reset_lab_dataplane(hostname=rname, save=False)
                res = client.apply_commands(lines, save=True)
                deployed[rname] = {"ok": True, **res}
            except Exception as exc:
                deployed[rname] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:240]}"}
        return {
            "ok": all(v.get("ok") for v in deployed.values()),
            "lab_id": lab["id"],
            "title": lab["title"],
            "mode": m,
            "routers": deployed,
            "next_step": (
                f"Lab '{lab['id']}' deployed in {m} mode. Inspect objectives with ccnp_get_lab('{lab['id']}') "
                f"and grade when ready with ccnp_grade_lab('{lab['id']}')."
            ),
        }

    def inject_ticket(self, ticket_id: str, reveal_root_cause: bool = False) -> dict:
        ticket = get_ticket_by_id(ticket_id)
        if not ticket:
            return {"ok": False, "error": f"Unknown ticket '{ticket_id}'. Call ccnp_list_tickets()."}

        # 1. Deploy the working base lab solution cleanly
        base = self.deploy_lab(ticket["base_lab_id"], mode="solution", reset_first=True)
        if not base.get("ok"):
            return {"ok": False, "error": "Failed to stage base lab before fault injection.", "base": base}

        # 2. Inject the fault silently
        injected = {}
        for rname, lines in ticket["fault_commands"].items():
            try:
                injected[rname] = self._client(rname).apply_commands(lines, save=True)
            except Exception as exc:
                injected[rname] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:240]}"}

        resp = {
            "ok": all(v.get("ok") for v in injected.values()),
            "ticket_id": ticket["id"],
            "title": ticket["title"],
            "domain": ticket["domain"],
            "difficulty": ticket["difficulty"],
            "symptom": ticket["symptom"],
            "affected_routers_count": len(ticket["fault_commands"]),
            "grade_command": f"ccnp_grade_ticket('{ticket['id']}')",
        }
        if reveal_root_cause:
            resp["root_cause"] = ticket["root_cause"]
        return resp

    def _run_checks(self, checks: list[dict]) -> dict:
        results = []
        earned = 0
        possible = 0
        config_cache: dict[str, str] = {}
        show_cache: dict[tuple[str, str], str] = {}

        for chk in checks:
            pts = int(chk.get("points", 10))
            possible += pts
            rname = chk["router"]
            kind = chk["kind"]
            passed = False
            detail = ""
            try:
                client = self._client(rname)
                if kind in ("config_match", "config_absent"):
                    if rname not in config_cache:
                        config_cache[rname] = client.config_commands()
                    cfg_txt = config_cache[rname]
                    found = bool(re.search(chk["pattern"], cfg_txt, re.I | re.M))
                    passed = found if kind == "config_match" else (not found)
                    detail = "matched" if passed else f"pattern {chk['pattern']!r} {'not found' if kind == 'config_match' else 'unexpectedly present'}"
                elif kind == "show_match":
                    key = (rname, chk["command"])
                    if key not in show_cache:
                        show_cache[key] = client.show(chk["command"])
                    out = show_cache[key]
                    passed = bool(re.search(chk["pattern"], out, re.I | re.M))
                    detail = "matched" if passed else f"pattern {chk['pattern']!r} not found in `{chk['command']}`"
                elif kind == "ping":
                    pr = client.ping(chk["target"], count=3, source=chk.get("source", ""), vrf=chk.get("vrf", ""))
                    passed = bool(pr.get("ok"))
                    detail = "ping ok" if passed else pr.get("output", "ping failed")[:160]
                else:
                    detail = f"unknown check kind: {kind}"
            except Exception as exc:
                detail = f"{type(exc).__name__}: {str(exc)[:180]}"

            if passed:
                earned += pts
            results.append({
                "router": rname,
                "description": chk["description"],
                "points": pts,
                "earned": pts if passed else 0,
                "passed": passed,
                "detail": detail,
            })

        pct = round((earned / possible) * 100, 1) if possible else 0.0
        return {
            "score": earned,
            "possible": possible,
            "percent": pct,
            "passed": earned == possible and possible > 0,
            "checked_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
            "checks": results,
        }

    def grade_lab(self, lab_id: str) -> dict:
        lab = get_lab_by_id(lab_id)
        if not lab:
            return {"ok": False, "error": f"Unknown lab '{lab_id}'."}
        grade = self._run_checks(lab["checks"])
        return {"ok": True, "lab_id": lab["id"], "title": lab["title"], **grade}

    def grade_ticket(self, ticket_id: str, show_root_cause: bool = False) -> dict:
        ticket = get_ticket_by_id(ticket_id)
        if not ticket:
            return {"ok": False, "error": f"Unknown ticket '{ticket_id}'."}
        grade = self._run_checks(ticket["checks"])
        resp = {"ok": True, "ticket_id": ticket["id"], "title": ticket["title"], **grade}
        if show_root_cause or grade["passed"]:
            resp["root_cause"] = ticket["root_cause"]
        return resp
