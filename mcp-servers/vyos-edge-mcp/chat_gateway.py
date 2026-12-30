"""Chat upstream for CatClaw-VyOS: supports BOTH direct OpenAI-compatible LLMs (Ollama, OpenAI, vLLM, LiteLLM)
with a built-in live VyOS tool-calling agent loop, AND an external OpenClaw gateway.

Configure direct LLM mode via environment variables:
  LLM_BASE_URL   e.g. http://host.docker.internal:11434  (or https://api.openai.com)
  LLM_MODEL      e.g. llama3.1:latest
  LLM_API_KEY    optional (blank for local Ollama)
"""
from __future__ import annotations
import asyncio
import json
import re
import time
from pathlib import Path

DEFAULT_PORT = 18789
CONTEXT_LIMIT = 40
SAFE_AGENT = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
MAX_TOOL_ROUNDS = 6

SYSTEM_PROMPT = (
    "You are CatClaw-VyOS, an AI network engineer managing a live VyOS router via tools. "
    "Use tools to read live state before answering; never invent values. "
    "Never run destructive commands. To change config, call vyos_change_propose with VyOS set/delete lines so the human approves on /edge. Be concise."
)

VYOS_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "vyos_facts",
            "description": "Live VyOS summary: version, uptime, interfaces count, routing neighbors, load, memory.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "vyos_show",
            "description": "Run a read-only VyOS show command (e.g. 'show interfaces', 'show ip route', 'show ip ospf neighbor', 'show ip bgp summary', 'show lldp neighbors detail', 'show nat source rules').",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "vyos_ping",
            "description": "Ping an IP/host from the VyOS router.",
            "parameters": {
                "type": "object",
                "properties": {"target": {"type": "string"}, "repeat": {"type": "integer"}},
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "vyos_change_propose",
            "description": "Propose VyOS set/delete config commands for human approval on /edge.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {"type": "string", "enum": ["create", "update", "delete"]},
                    "target": {"type": "string"},
                    "diff": {"type": "string"},
                    "cli": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["operation", "target", "cli"],
            },
        },
    },
]


class GatewayError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _read_env_file(path: Path) -> dict:
    out = {}
    try:
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1]
                out[k.strip()] = v
    except OSError:
        pass
    return out


class GatewayConfig:
    def __init__(self, env):
        self.env = env
        self.data = Path(env.get("NETCLAW_EDGE_DATA") or env.get("NETCLAW_DATA") or "/var/lib/netclaw")
        self.home = self.data / "border"
        def _clean_env(val: str) -> str:
            s = str(val or "").strip()
            if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
                s = s[1:-1].strip()
            return s

        self.gemini_api_key = _clean_env(env.get("GEMINI_API_KEY") or "")
        self.llm_base_url = _clean_env(env.get("LLM_BASE_URL") or env.get("OLLAMA_URL") or "").rstrip("/")
        if not self.llm_base_url and self.gemini_api_key:
            self.llm_base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        default_model = "gemini-3.5-flash-lite" if self.gemini_api_key and "googleapis.com" in self.llm_base_url else "llama3.2:latest"
        self.llm_model = _clean_env(env.get("LLM_MODEL") or env.get("OLLAMA_MODEL") or default_model)
        self.llm_api_key = _clean_env(env.get("LLM_API_KEY") or self.gemini_api_key or env.get("OPENAI_API_KEY") or "")
        self.direct_llm = bool(self.llm_base_url)

        if self.direct_llm:
            self.port = 443 if self.llm_base_url.startswith("https://") else 11434
            self.completions = True
            self.configured = True
            self.agent = "catclaw-vyos"
            # Preserve explicit API paths (/v1, /v1beta/openai, etc.); add /v1 only for bare host URLs (e.g. Ollama)
            from urllib.parse import urlparse
            parsed = urlparse(self.llm_base_url)
            self.api_base = self.llm_base_url if (parsed.path and parsed.path != "/") else f"{self.llm_base_url}/v1"
            self.url = self.llm_base_url
            return

        try:
            cfg = json.loads((self.home / "openclaw.json").read_text())
        except (OSError, ValueError):
            cfg = {}
        gw = cfg.get("gateway") or {}
        self.port = int(gw.get("port") or DEFAULT_PORT)
        self.completions = (((gw.get("http") or {}).get("endpoints") or {}).get("chatCompletions") or {}).get("enabled") is True
        self.configured = bool(cfg)
        self.agent = self._agent_id(cfg, env.get("HUD_AGENT_ID"))
        self.url = env.get("NETCLAW_EDGE_GATEWAY_URL") or f"http://127.0.0.1:{self.port}"
        self.api_base = f"{self.url.rstrip('/')}/v1"

    @staticmethod
    def _agent_id(cfg, override):
        agents = cfg.get("agents") or {}
        entries, legacy = agents.get("entries"), agents.get("list")
        legacy = legacy if isinstance(legacy, list) else []
        ids = list(entries) if isinstance(entries, dict) and entries else [a.get("id") for a in legacy if isinstance(a, dict)]
        aid = override or next((a.get("id") for a in legacy if isinstance(a, dict) and a.get("default")), None) \
            or (ids[0] if len(ids) == 1 else ("main" if "main" in ids or not ids else None))
        return aid if aid and SAFE_AGENT.match(str(aid)) else "main"

    def token(self) -> str:
        if self.direct_llm:
            return self.llm_api_key or "ollama"
        t = self.env.get("OPENCLAW_GATEWAY_TOKEN") or _read_env_file(self.data / "tokens.env").get("openclaw") \
            or _read_env_file(self.home / ".env").get("OPENCLAW_GATEWAY_TOKEN") or ""
        return t if t and not re.search(r"[\r\n\0]", t) else ""


def _exec_vyos_tool(rt, name: str, args: dict) -> str:
    """Execute one CatClaw-VyOS tool synchronously (called via asyncio.to_thread)."""
    import card_ext
    import diag
    import mcp_bridge
    from policy import PolicyError

    if rt is None:
        return json.dumps({"ok": False, "error": "VyOS runtime not attached"})
    try:
        if name == "vyos_facts":
            res = mcp_bridge.guest_facts(rt)
        elif name == "vyos_show":
            cmd = str(args.get("command") or "").strip()
            res = {"command": cmd, "output": rt.device().show(cmd)[:6000]}
        elif name == "vyos_card":
            cid = str(args.get("id") or "system").strip()
            res = card_ext.collect(rt, cid) or {"available": False, "error": f"unknown card {cid}"}
        elif name == "vyos_ping":
            res = diag.service(rt).ping(
                mcp_bridge.service_session(),
                args.get("target"),
                repeat=min(10, int(args.get("repeat") or 4)),
            )
        elif name == "vyos_lookup":
            res = diag.service(rt).lookup(mcp_bridge.service_session(), args.get("target"))
        elif name == "vyos_change_propose":
            res = mcp_bridge.propose(rt, args)
        else:
            res = {"ok": False, "error": f"Unknown tool: {name}"}
    except PolicyError as exc:
        res = {"ok": False, "code": exc.code, "error": exc.message}
    except Exception as exc:
        res = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    return json.dumps(res, default=str)[:2500]


async def status(cfg: GatewayConfig, client=None) -> dict:
    """Reachability probe for /api/gateway/status."""
    import httpx
    tok = cfg.token()
    own = client is None
    client = client or httpx.AsyncClient()
    reachable = False
    try:
        hdrs = {"Authorization": f"Bearer {tok}"} if tok else {}
        r = await client.get(f"{cfg.api_base}/models", headers=hdrs, timeout=3.0)
        reachable = r.is_success
    except httpx.HTTPError:
        reachable = False
    finally:
        if own:
            await client.aclose()
    online = reachable and cfg.completions
    return {
        "online": online,
        "reachable": reachable,
        "chatCompletionsEnabled": cfg.completions,
        "port": cfg.port,
        "model": cfg.llm_model if cfg.direct_llm else "openclaw",
        "reason": "gateway-unreachable" if not reachable else (None if cfg.completions else "chat-completions-disabled"),
    }


async def _complete_direct(cfg: GatewayConfig, messages: list, rt, client=None, timeout_s=300) -> str:
    """Direct OpenAI-compatible (Ollama/OpenAI/vLLM) chat loop with live VyOS tool calling."""
    import httpx
    tok = cfg.token()
    headers = {"Content-Type": "application/json"}
    if tok:
        headers["Authorization"] = f"Bearer {tok}"

    convo = [{"role": "system", "content": SYSTEM_PROMPT}] + list(messages)
    used_tools: list[str] = []
    own = client is None
    client = client or httpx.AsyncClient()
    t0 = time.monotonic()

    try:
        use_tools = True
        for _ in range(MAX_TOOL_ROUNDS):
            payload = {"model": cfg.llm_model, "messages": convo, "stream": False}
            if use_tools and rt is not None:
                payload["tools"] = VYOS_TOOLS
            try:
                r = await client.post(
                    f"{cfg.api_base}/chat/completions",
                    headers=headers,
                    timeout=httpx.Timeout(timeout_s, connect=10),
                    content=json.dumps(payload),
                )
            except httpx.TimeoutException:
                _usage(cfg, t0, None, cfg.llm_model, False)
                raise GatewayError("timeout", f"Model {cfg.llm_model} timed out after {timeout_s}s.")
            except httpx.HTTPError as exc:
                _usage(cfg, t0, None, cfg.llm_model, False)
                raise GatewayError("gateway-unreachable", f"Cannot reach LLM endpoint {cfg.url} ({type(exc).__name__}).")

            # If a model doesn't support native tools (HTTP 400), retry once with live VyOS facts injected
            if r.status_code == 400 and use_tools and "tool" in r.text.lower():
                use_tools = False
                if rt is not None:
                    snap = await asyncio.to_thread(_exec_vyos_tool, rt, "vyos_facts", {})
                    ifaces = await asyncio.to_thread(_exec_vyos_tool, rt, "vyos_show", {"command": "show interfaces"})
                    convo[0]["content"] += f"\n\nLive VyOS router snapshot:\n{snap}\n\nInterfaces:\n{ifaces}"
                continue

            if not r.is_success:
                _usage(cfg, t0, None, cfg.llm_model, False)
                raise GatewayError("rejected", f"LLM rejected chat request (HTTP {r.status_code}): {r.text[:200]}")

            body = r.json()
            _usage(cfg, t0, body.get("usage"), body.get("model") or cfg.llm_model, True)
            msg = (body.get("choices") or [{}])[0].get("message") or {}
            tool_calls = msg.get("tool_calls") or []

            if tool_calls and rt is not None:
                convo.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
                for tc in tool_calls:
                    fn = tc.get("function") or {}
                    tname = str(fn.get("name") or "")
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        targs = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except (ValueError, TypeError):
                        targs = {}
                    used_tools.append(f"{tname}({targs.get('command') or targs.get('id') or targs.get('target') or ''})")
                    result_json = await asyncio.to_thread(_exec_vyos_tool, rt, tname, targs)
                    convo.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id") or f"call_{len(used_tools)}",
                        "name": tname,
                        "content": result_json,
                    })
                continue

            text = (msg.get("content") or "").strip()
            if not text:
                raise GatewayError("empty", f"Model {cfg.llm_model} returned an empty response.")
            if used_tools:
                text += "\n\n---\n*Live VyOS tools used: " + ", ".join(f"`{u}`" for u in used_tools) + "*"
            return text

        raise GatewayError("tool_limit", "Reached maximum tool-call steps without a final answer.")
    finally:
        if own:
            await client.aclose()


async def complete(cfg: GatewayConfig, messages: list, session_key: str, client=None, timeout_s=900, rt=None) -> str:
    """One non-streaming chat turn (direct LLM + VyOS tools, or OpenClaw gateway)."""
    if cfg.direct_llm:
        return await _complete_direct(cfg, messages, rt, client=client, timeout_s=timeout_s)

    import httpx
    if not cfg.completions:
        raise GatewayError(
            "chat-completions-disabled",
            "No chat LLM is configured yet. Set LLM_BASE_URL (e.g. http://host.docker.internal:11434) and LLM_MODEL, "
            "or enable OpenClaw gateway.http.endpoints.chatCompletions.",
        )
    tok = cfg.token()
    if not tok:
        raise GatewayError("no-token", "The Border agent's access token is not available.")
    headers = {
        "Authorization": f"Bearer {tok}",
        "Content-Type": "application/json",
        "x-openclaw-agent-id": cfg.agent,
        "x-openclaw-session-key": session_key,
    }
    own = client is None
    client = client or httpx.AsyncClient()
    t0 = time.monotonic()
    try:
        r = await client.post(
            f"{cfg.url}/v1/chat/completions",
            headers=headers,
            timeout=httpx.Timeout(timeout_s, connect=5),
            content=json.dumps({"model": "openclaw", "messages": messages, "stream": False}),
        )
    except httpx.TimeoutException:
        _usage(cfg, t0, None, "", False)
        raise GatewayError("timeout", f"The gateway did not finish within {timeout_s // 60} minutes.")
    except httpx.HTTPError:
        _usage(cfg, t0, None, "", False)
        raise GatewayError("gateway-unreachable", "OpenClaw gateway could not complete the chat request.")
    finally:
        if own:
            await client.aclose()
    if not r.is_success:
        _usage(cfg, t0, None, "", False)
        raise GatewayError("rejected", f"OpenClaw rejected the chat request (HTTP {r.status_code}).")
    try:
        _body = r.json()
        _usage(cfg, t0, _body.get("usage"), _body.get("model") or "", True)
    except (ValueError, AttributeError):
        pass
    try:
        ch = (r.json().get("choices") or [{}])[0]
        text = (ch.get("message") or {}).get("content") or ch.get("text") or ""
    except (ValueError, AttributeError):
        text = ""
    if not isinstance(text, str) or not text.strip():
        raise GatewayError("empty", "OpenClaw returned an empty chat response.")
    return text.strip()


def _usage(cfg, t0, usage_field, model, ok):
    try:
        import usage
        usage.record("chat", model, "", usage_field, int((time.monotonic() - t0) * 1000), ok, "gateway", env={"NETCLAW_EDGE_DATA": str(cfg.data)})
    except Exception:
        pass
