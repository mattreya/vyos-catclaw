"""VyOS HTTPS REST API client (POST /show, /retrieve, /configure, /config-file).

VyOS exposes an authenticated HTTP/HTTPS API when configured via:
  set service https api rest
  set service https api keys id catclaw key '<api-key>'

All endpoints accept multipart/form-data with `data` (JSON payload) and `key` (API key)
and return JSON: {"success": true|false, "data": ..., "error": ...}.
"""
from __future__ import annotations
import json
import shlex
from typing import Any


class VyosApiError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def _parse_set_delete_line(line: str) -> dict[str, Any]:
    """Convert a VyOS CLI config line ('set ...' or 'delete ...') into a /configure op dict."""
    tokens = shlex.split(line.strip())
    if not tokens:
        raise VyosApiError("bad_cli", "Empty VyOS configuration line.")
    op = tokens[0].lower()
    if op not in ("set", "delete", "comment"):
        raise VyosApiError("bad_cli", f"Unsupported VyOS configuration operation: {op!r}. Use set, delete, or comment.")
    if len(tokens) < 2:
        raise VyosApiError("bad_cli", f"Incomplete VyOS configuration line: {line!r}")
    if op == "comment":
        if len(tokens) < 3:
            raise VyosApiError("bad_cli", "comment requires a path and value.")
        return {"op": "comment", "path": tokens[1:-1], "value": tokens[-1]}
    return {"op": op, "path": tokens[1:]}


def parse_config_lines(lines: list[str]) -> list[dict[str, Any]]:
    """Convert a list of VyOS CLI `set`/`delete` lines into a batch payload for POST /configure."""
    ops = []
    for raw in lines:
        s = str(raw).strip()
        if not s or s.startswith("#"):
            continue
        ops.append(_parse_set_delete_line(s))
    if not ops:
        raise VyosApiError("bad_cli", "No VyOS configuration operations provided.")
    return ops


class VyosApiClient:
    """Thin synchronous HTTPS client for the VyOS REST API using httpx."""

    def __init__(self, base_url: str, api_key: str, *, verify: bool = False, timeout: float = 25.0, client=None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.verify = verify
        self.timeout = timeout
        self._client = client

    def _http(self):
        if self._client is not None:
            return self._client
        import httpx
        return httpx.Client(verify=self.verify, timeout=self.timeout)

    def _post(self, endpoint: str, payload: Any) -> Any:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        form = {"data": json.dumps(payload), "key": self.api_key}
        close_after = self._client is None
        http = self._http()
        try:
            resp = http.post(url, data=form)
            if resp.status_code in (401, 403):
                raise VyosApiError("auth_failed", "VyOS HTTPS API rejected the API key.", False)
            if resp.status_code >= 500:
                raise VyosApiError("api_server_error", f"VyOS HTTPS API returned HTTP {resp.status_code}.", True)
            body = resp.json()
        except VyosApiError:
            raise
        except Exception as exc:
            raise VyosApiError("device_unreachable", f"VyOS HTTPS API error ({type(exc).__name__}): {exc}", True) from exc
        finally:
            if close_after:
                try:
                    http.close()
                except Exception:
                    pass

        if not isinstance(body, dict):
            raise VyosApiError("bad_response", "VyOS HTTPS API returned a non-JSON-object response.", False)
        if not body.get("success", False):
            err = str(body.get("error") or "VyOS API operation failed").strip()
            raise VyosApiError("vyos_api_error", err[:300], False)
        return body.get("data")

    def show(self, path: list[str] | str) -> str:
        """Execute an operational 'show' command via POST /show."""
        tokens = shlex.split(path) if isinstance(path, str) else list(path)
        if tokens and tokens[0].lower() == "show":
            tokens = tokens[1:]
        data = self._post("show", {"op": "show", "path": tokens})
        return data if isinstance(data, str) else json.dumps(data, indent=2)

    def retrieve_config(self, path: list[str] | None = None, *, fmt: str = "json") -> Any:
        """Retrieve running configuration via POST /retrieve (op=showConfig or returnValues)."""
        op = "showConfig"
        payload: dict[str, Any] = {"op": op, "path": list(path or [])}
        if fmt:
            payload["configFormat"] = fmt
        return self._post("retrieve", payload)

    def configure(self, lines: list[str]) -> Any:
        """Apply one or more VyOS `set`/`delete` lines atomically via POST /configure."""
        ops = parse_config_lines(lines)
        return self._post("configure", ops if len(ops) > 1 else ops[0])

    def save_config(self, file_path: str | None = None) -> Any:
        """Save running configuration via POST /config-file (op=save)."""
        payload: dict[str, Any] = {"op": "save"}
        if file_path:
            payload["file"] = file_path
        return self._post("config-file", payload)

    def load_config(self, file_path: str) -> Any:
        """Load a saved configuration file via POST /config-file (op=load)."""
        return self._post("config-file", {"op": "load", "file": file_path})
