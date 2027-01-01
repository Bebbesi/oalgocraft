"""Stdlib-only typed Python SDK for OalgoMind (MC 26.4 NeoForge).

Provides :class:`OalgoMindClient` covering HTTP REST, JSON-RPC 2.0 (single & batch),
TCP NDJSON control socket (default port 28766), and SSE ``/events`` streaming with
automatic ``.oalgomind-session.json`` discovery and retries across transient
connection resets (such as world switches or server reconnects).
"""

from __future__ import annotations

import base64
import http.client
import json
import os
from pathlib import Path
import socket
import threading
import time
from typing import Any, Callable, Iterator, Mapping, Sequence
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 28765
DEFAULT_TCP_PORT = 28766
SESSION_FILE_NAME = ".oalgomind-session.json"
DEFAULT_TIMEOUT = 30.0
DEFAULT_SSE_TIMEOUT = 35.0
TERMINAL_TASK_STATES = frozenset({"SUCCEEDED", "FAILED", "CANCELLED"})

_SURVIVAL_KEY_MAP = {
    "auto_eat": "autoEat",
    "eat_threshold": "eatThreshold",
    "auto_armor": "autoArmor",
    "auto_offhand": "autoOffhand",
    "lava_rescue": "lavaRescue",
    "mlg_fall": "mlgFall",
    "drowning_rescue": "drowningRescue",
    "creeper_reflex": "creeperReflex",
    "auto_torch": "autoTorch",
    "eat_health_ratio": "eatHealthRatio",
    "retreat_health": "retreatHealth",
}

_TIMEOUT_EXC_TYPES = (
    TimeoutError,
    socket.timeout,
)

_CONNECTION_EXC_TYPES = (
    ConnectionResetError,
    ConnectionAbortedError,
    ConnectionRefusedError,
    BrokenPipeError,
    http.client.RemoteDisconnected,
    http.client.IncompleteRead,
    http.client.BadStatusLine,
)

_TRANSIENT_EXC_TYPES = _CONNECTION_EXC_TYPES + _TIMEOUT_EXC_TYPES


class OalgoMindError(RuntimeError):
    """Base exception for all OalgoMind SDK errors."""


class OalgoMindConnectionError(OalgoMindError):
    """Raised when OalgoMind cannot be reached after retrying."""


class OalgoMindAuthError(OalgoMindError):
    """Raised when authentication fails (HTTP 401/403 or TCP UNAUTHORIZED)."""


class OalgoMindTimeoutError(OalgoMindError):
    """Raised when a task poll or network operation times out."""


class OalgoMindRpcError(OalgoMindError):
    """Raised when the JSON-RPC server returns an error envelope."""

    def __init__(self, code: int | str, message: str, data: Any = None) -> None:
        self.code = code
        self.message = message
        self.data = data
        super().__init__(f"RPC error {code}: {message}")


class OalgoMindTaskError(OalgoMindError):
    """Raised when a waited task ends in a non-succeeded terminal state if requested."""

    def __init__(self, task_id: str, status: str, task: dict[str, Any]) -> None:
        self.task_id = task_id
        self.status = status
        self.task = task
        err = task.get("error") or ""
        detail = f": {err}" if err else ""
        super().__init__(f"Task {task_id} ended with status {status}{detail}")


class EventMessage(dict[str, Any]):
    """Dictionary representing an SSE event, also supporting attribute access."""

    @property
    def seq(self) -> int:
        return int(self.get("seq", 0) or 0)

    @property
    def ts(self) -> int:
        return int(self.get("ts", 0) or 0)

    @property
    def topic(self) -> str:
        return str(self.get("topic", "general"))

    @property
    def severity(self) -> str:
        return str(self.get("severity", "INFO"))

    @property
    def data(self) -> Any:
        return self.get("data")


def default_game_dir() -> Path:
    """Return the default OalgoCraft client ``game`` directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "OalgoCraft" / "_client" / "game"
    return Path.home() / "AppData" / "Local" / "OalgoCraft" / "_client" / "game"


def session_file_path(game_dir: str | os.PathLike[str] | None = None) -> Path:
    """Return the full path to ``.oalgomind-session.json`` for ``game_dir``."""
    base = Path(game_dir) if game_dir is not None else default_game_dir()
    if base.is_file():
        return base
    return base / SESSION_FILE_NAME


def load_session(game_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Read and validate ``.oalgomind-session.json``."""
    path = session_file_path(game_dir)
    if not path.is_file():
        raise OalgoMindConnectionError(f"OalgoMind session file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OalgoMindConnectionError(f"Failed to read session file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise OalgoMindConnectionError(f"Invalid session payload in {path}: expected JSON object")
    token = data.get("token")
    if not isinstance(token, str) or not token.strip():
        raise OalgoMindAuthError(f"Session file {path} is missing a valid Bearer token")
    return data


def _compact_dict(values: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


def _normalize_topics(topics: str | Sequence[str] | None) -> str | None:
    if topics is None:
        return None
    if isinstance(topics, str):
        cleaned = topics.strip()
        return cleaned or None
    parts = [str(t).strip() for t in topics if str(t).strip()]
    return ",".join(parts) if parts else None


_TIMEOUT_ERRNOS = (110, 10060)
_CONNECTION_ERRNOS = (None, 32, 54, 104, 107, 111, 10053, 10054, 10061)
_CONNECTION_MARKERS = (
    "connection reset",
    "connection refused",
    "connection aborted",
    "broken pipe",
    "remote end closed",
    "winerror 10053",
    "winerror 10054",
    "winerror 10061",
)


def _is_timeout_error(exc: BaseException) -> bool:
    if isinstance(exc, _TIMEOUT_EXC_TYPES):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, _TIMEOUT_EXC_TYPES):
            return True
        if isinstance(reason, OSError) and reason.errno in _TIMEOUT_ERRNOS:
            return True
        return "timed out" in str(reason).lower()
    if isinstance(exc, OSError):
        if exc.errno in _TIMEOUT_ERRNOS:
            return True
        return "timed out" in str(exc).lower()
    return False


def _is_transient_error(exc: BaseException, *, allow_timeout: bool = True) -> bool:
    if _is_timeout_error(exc):
        return allow_timeout
    if isinstance(exc, _CONNECTION_EXC_TYPES):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, _CONNECTION_EXC_TYPES):
            return True
        if isinstance(reason, OSError):
            return reason.errno in _CONNECTION_ERRNOS
        msg = str(reason).lower()
        return any(marker in msg for marker in _CONNECTION_MARKERS)
    if isinstance(exc, OSError):
        if exc.errno in _CONNECTION_ERRNOS and exc.errno is not None:
            return True
        msg = str(exc).lower()
        return any(marker in msg for marker in _CONNECTION_MARKERS)
    return False


def _parse_url_host_port(base_url: str) -> tuple[str, int]:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or DEFAULT_HOST
    if parsed.port is not None:
        port = parsed.port
    elif parsed.scheme == "https":
        port = 443
    else:
        port = DEFAULT_HTTP_PORT
    return host, port


class OalgoMindClient:
    """Typed stdlib-only client for OalgoMind HTTP, JSON-RPC 2.0, TCP NDJSON, and SSE APIs."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        tcp_port: int = DEFAULT_TCP_PORT,
        host: str = DEFAULT_HOST,
        http_port: int | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = 3,
        retry_delay: float = 0.25,
        game_dir: str | os.PathLike[str] | None = None,
        auto_reload_session: bool = True,
    ) -> None:
        if base_url:
            clean_url = base_url.strip().rstrip("/")
            parsed_host, parsed_port = _parse_url_host_port(clean_url)
            self.base_url = clean_url
            self.host = parsed_host
            self.http_port = parsed_port
        else:
            self.host = host or DEFAULT_HOST
            self.http_port = int(http_port) if http_port is not None else DEFAULT_HTTP_PORT
            self.base_url = f"http://{self.host}:{self.http_port}"

        self.token: str = token.strip() if isinstance(token, str) else ""
        self.tcp_port: int = int(tcp_port)
        self.timeout: float = float(timeout)
        self.max_retries: int = max(0, int(max_retries))
        self.retry_delay: float = max(0.0, float(retry_delay))
        self.game_dir: Path | None = Path(game_dir) if game_dir is not None else None
        self.auto_reload_session: bool = bool(auto_reload_session)

        self._id_lock = threading.Lock()
        self._next_id = 0
        self._tcp_lock = threading.Lock()
        self._tcp_sock: socket.socket | None = None
        self._tcp_buf = bytearray()
        self._tcp_authenticated = False
        self._session_meta: dict[str, Any] = {}

    @classmethod
    def from_session(
        cls,
        game_dir: str | os.PathLike[str] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        *,
        max_retries: int = 3,
        retry_delay: float = 0.25,
        auto_reload_session: bool = True,
    ) -> OalgoMindClient:
        """Instantiate a client by reading ``<game_dir>/.oalgomind-session.json``."""
        path = session_file_path(game_dir)
        data = load_session(path)
        host = str(data.get("host") or DEFAULT_HOST)
        http_port = int(data.get("httpPort") or data.get("port") or DEFAULT_HTTP_PORT)
        tcp_port = int(data.get("tcpPort") or DEFAULT_TCP_PORT)
        token = str(data["token"]).strip()
        client = cls(
            base_url=f"http://{host}:{http_port}",
            token=token,
            tcp_port=tcp_port,
            host=host,
            http_port=http_port,
            timeout=timeout,
            max_retries=max_retries,
            retry_delay=retry_delay,
            game_dir=path.parent,
            auto_reload_session=auto_reload_session,
        )
        client._session_meta = dict(data)
        return client

    @property
    def session_meta(self) -> dict[str, Any]:
        """Return cached metadata from ``.oalgomind-session.json`` (without mutating internals)."""
        return dict(self._session_meta)

    @property
    def console_url(self) -> str:
        """Return the Web Console URL with the Bearer token query parameter when set."""
        if self.token:
            return f"{self.base_url}/console?token={urllib.parse.quote(self.token, safe='')}"
        return f"{self.base_url}/console"

    def close(self) -> None:
        """Close any cached TCP NDJSON socket."""
        with self._tcp_lock:
            self._close_tcp_locked()

    def __enter__(self) -> OalgoMindClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _alloc_id(self) -> int:
        with self._id_lock:
            self._next_id += 1
            return self._next_id

    def _try_reload_session(self) -> bool:
        if not self.auto_reload_session or self.game_dir is None:
            return False
        try:
            data = load_session(self.game_dir)
        except OalgoMindError:
            return False
        new_host = str(data.get("host") or DEFAULT_HOST)
        new_http = int(data.get("httpPort") or data.get("port") or DEFAULT_HTTP_PORT)
        new_tcp = int(data.get("tcpPort") or DEFAULT_TCP_PORT)
        new_token = str(data["token"]).strip()
        changed = (
            new_host != self.host
            or new_http != self.http_port
            or new_tcp != self.tcp_port
            or new_token != self.token
        )
        self.host = new_host
        self.http_port = new_http
        self.tcp_port = new_tcp
        self.base_url = f"http://{new_host}:{new_http}"
        self.token = new_token
        self._session_meta = dict(data)
        if changed:
            with self._tcp_lock:
                self._close_tcp_locked()
        return changed

    def _build_url(self, path: str, params: Mapping[str, Any] | None = None) -> str:
        rel = path if path.startswith("/") else f"/{path}"
        url = f"{self.base_url}{rel}"
        if params:
            encoded: list[tuple[str, str]] = []
            for key, value in params.items():
                if value is None:
                    continue
                if isinstance(value, bool):
                    encoded.append((key, "true" if value else "false"))
                elif isinstance(value, (list, tuple)):
                    encoded.append((key, ",".join(str(v) for v in value)))
                else:
                    encoded.append((key, str(value)))
            if encoded:
                url = f"{url}?{urllib.parse.urlencode(encoded)}"
        return url

    def _headers(self, *, auth: bool = True, content_type: str | None = None, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        hdrs: dict[str, str] = {"Accept": "application/json"}
        if auth and self.token:
            hdrs["Authorization"] = f"Bearer {self.token}"
        if content_type:
            hdrs["Content-Type"] = content_type
        if extra:
            hdrs.update(extra)
        return hdrs

    def _http_request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: bytes | None = None,
        content_type: str | None = None,
        auth: bool = True,
        extra_headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[bytes, str, dict[str, str]]:
        allow_timeout_retry = method.upper() in ("GET", "HEAD", "OPTIONS")
        req_timeout = self.timeout if timeout is None else float(timeout)
        auth_reloaded = False
        last_exc: BaseException | None = None

        for attempt in range(self.max_retries + 1):
            url = self._build_url(path, params)
            headers = self._headers(auth=auth, content_type=content_type, extra=extra_headers)
            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                    raw = resp.read()
                    ctype = resp.headers.get("Content-Type", "")
                    resp_headers = {k: v for k, v in resp.headers.items()}
                    return raw, ctype, resp_headers
            except urllib.error.HTTPError as exc:
                err_body = b""
                try:
                    err_body = exc.read()
                except Exception:
                    pass
                text = err_body.decode("utf-8", errors="replace").strip()
                if exc.code in (401, 403):
                    if auth and not auth_reloaded and self._try_reload_session():
                        auth_reloaded = True
                        continue
                    raise OalgoMindAuthError(f"HTTP {exc.code} on {path}: {text or exc.reason}") from exc
                detail = text or str(exc.reason)
                raise OalgoMindError(f"HTTP {exc.code} on {path}: {detail}") from exc
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries and _is_transient_error(exc, allow_timeout=allow_timeout_retry):
                    self._try_reload_session()
                    delay = min(2.0, self.retry_delay * (2 ** attempt))
                    if delay > 0:
                        time.sleep(delay)
                    continue
                if _is_timeout_error(exc):
                    raise OalgoMindTimeoutError(f"Timed out calling {method} {path}: {exc}") from exc
                raise OalgoMindConnectionError(f"Failed calling {method} {path} ({self.base_url}): {exc}") from exc

        raise OalgoMindConnectionError(f"Exhausted retries calling {method} {path}: {last_exc}")

    # ------------------------------------------------------------------
    # Low-level transport methods
    # ------------------------------------------------------------------

    def http_get(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        auth: bool = True,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Perform an HTTP GET and decode a JSON response object."""
        raw, _, _ = self._http_request("GET", path, params=params, auth=auth, timeout=timeout)
        if not raw:
            return {"ok": True}
        return json.loads(raw.decode("utf-8", errors="replace"))

    def http_get_bytes(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        auth: bool = True,
        timeout: float | None = None,
    ) -> tuple[bytes, str, dict[str, str]]:
        """Perform an HTTP GET and return ``(raw_bytes, content_type, headers)``."""
        return self._http_request("GET", path, params=params, auth=auth, timeout=timeout)

    def http_post(
        self,
        path: str,
        body: Mapping[str, Any] | Sequence[Any] | None = None,
        *,
        auth: bool = True,
        timeout: float | None = None,
    ) -> Any:
        """Perform an HTTP POST with JSON payload and decode the JSON response."""
        encoded = json.dumps(body if body is not None else {}).encode("utf-8")
        raw, _, _ = self._http_request(
            "POST",
            path,
            body=encoded,
            content_type="application/json; charset=utf-8",
            auth=auth,
            timeout=timeout,
        )
        if not raw:
            return {"ok": True}
        return json.loads(raw.decode("utf-8", errors="replace"))

    def health(self, timeout: float | None = None) -> dict[str, Any]:
        """Probe unauthenticated ``GET /health``."""
        return self.http_get("/health", auth=False, timeout=timeout)

    def rpc_methods(self, details: bool = False) -> dict[str, Any]:
        """List registered RPC methods (optionally with catalog descriptions)."""
        if details:
            return self.rpc("rpc.methods", {"details": True})
        return self.http_get("/rpc/methods")

    def rpc(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        request_id: int | str | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Invoke a single JSON-RPC 2.0 method on ``POST /rpc``."""
        if not method or not isinstance(method, str):
            raise ValueError("RPC method must be a non-empty string")
        req_id = self._alloc_id() if request_id is None else request_id
        payload = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": dict(params) if params is not None else {},
        }
        resp = self.http_post("/rpc", payload, timeout=timeout)
        if isinstance(resp, dict) and "jsonrpc" in resp:
            if "error" in resp and resp["error"] is not None:
                err = resp["error"]
                if isinstance(err, dict):
                    raise OalgoMindRpcError(
                        err.get("code", -32000),
                        str(err.get("message", "Unknown RPC error")),
                        err.get("data"),
                    )
                raise OalgoMindRpcError(-32000, str(err))
            result = resp.get("result")
            return result if isinstance(result, dict) else {"ok": True, "result": result}
        return resp if isinstance(resp, dict) else {"ok": True, "result": resp}

    def rpc_batch(
        self,
        calls: Sequence[tuple[str, Mapping[str, Any] | None] | Mapping[str, Any]],
        *,
        timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        """Invoke a JSON-RPC 2.0 batch on ``POST /rpc`` and return responses in call order."""
        if not calls:
            return []
        batch_payload: list[dict[str, Any]] = []
        order: dict[int | str, int] = {}
        for idx, entry in enumerate(calls):
            if isinstance(entry, Mapping):
                method = str(entry["method"])
                params = entry.get("params") or {}
                req_id = entry.get("id", self._alloc_id())
            else:
                method = str(entry[0])
                params = entry[1] if len(entry) > 1 and entry[1] is not None else {}
                req_id = self._alloc_id()
            order[req_id] = idx
            batch_payload.append(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": method,
                    "params": dict(params),
                }
            )
        resp = self.http_post("/rpc", batch_payload, timeout=timeout)
        if isinstance(resp, dict):
            if "error" in resp:
                err = resp["error"]
                raise OalgoMindRpcError(
                    err.get("code", -32000) if isinstance(err, dict) else -32000,
                    str(err.get("message", err)) if isinstance(err, dict) else str(err),
                    err.get("data") if isinstance(err, dict) else None,
                )
            return [resp]
        if not isinstance(resp, list):
            raise OalgoMindError(f"Unexpected batch RPC response type: {type(resp).__name__}")
        ordered: list[dict[str, Any] | None] = [None] * len(batch_payload)
        extras: list[dict[str, Any]] = []
        for item in resp:
            if isinstance(item, dict) and item.get("id") in order:
                ordered[order[item["id"]]] = item
            else:
                extras.append(item)
        return [item for item in ordered if item is not None] + extras

    def _close_tcp_locked(self) -> None:
        sock = self._tcp_sock
        self._tcp_sock = None
        self._tcp_buf.clear()
        self._tcp_authenticated = False
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _ensure_tcp_locked(self, timeout: float) -> socket.socket:
        if self._tcp_sock is not None:
            self._tcp_sock.settimeout(timeout)
            return self._tcp_sock
        sock = socket.create_connection((self.host, self.tcp_port), timeout=timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(timeout)
        self._tcp_sock = sock
        self._tcp_buf.clear()
        self._tcp_authenticated = False
        return sock

    def _recv_tcp_line_locked(self, sock: socket.socket) -> str:
        while True:
            nl = self._tcp_buf.find(b"\n")
            if nl >= 0:
                raw_line = bytes(self._tcp_buf[:nl]).rstrip(b"\r")
                del self._tcp_buf[: nl + 1]
                return raw_line.decode("utf-8", errors="replace")
            chunk = sock.recv(8192)
            if not chunk:
                raise ConnectionResetError("TCP NDJSON server closed connection")
            self._tcp_buf.extend(chunk)

    def tcp_cmd(
        self,
        cmd: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Send a command over the loopback TCP NDJSON control socket (default port 28766)."""
        if not cmd or not isinstance(cmd, str):
            raise ValueError("cmd must be a non-empty string")
        req_timeout = self.timeout if timeout is None else float(timeout)
        req_id = self._alloc_id()
        auth_reloaded = False
        last_exc: BaseException | None = None

        with self._tcp_lock:
            for attempt in range(self.max_retries + 1):
                try:
                    sock = self._ensure_tcp_locked(req_timeout)
                    envelope: dict[str, Any] = {
                        "id": req_id,
                        "cmd": cmd,
                        "args": dict(args) if args is not None else {},
                    }
                    if self.token:
                        envelope["token"] = self.token
                    wire = (json.dumps(envelope, separators=(",", ":")) + "\n").encode("utf-8")
                    sock.sendall(wire)

                    while True:
                        line = self._recv_tcp_line_locked(sock)
                        if not line.strip():
                            continue
                        msg = json.loads(line)
                        if isinstance(msg, dict) and msg.get("type") == "event":
                            continue
                        if isinstance(msg, dict) and "id" in msg and msg.get("id") != req_id:
                            continue
                        if isinstance(msg, dict):
                            err_obj = msg.get("error")
                            code = msg.get("code")
                            if (
                                code == "UNAUTHORIZED"
                                or err_obj == "UNAUTHORIZED"
                                or (isinstance(err_obj, dict) and err_obj.get("code") in (-32001, "UNAUTHORIZED"))
                            ):
                                self._close_tcp_locked()
                                if not auth_reloaded and self.auto_reload_session and self.game_dir is not None:
                                    try:
                                        data = load_session(self.game_dir)
                                        self.host = str(data.get("host") or DEFAULT_HOST)
                                        self.http_port = int(data.get("httpPort") or data.get("port") or DEFAULT_HTTP_PORT)
                                        self.tcp_port = int(data.get("tcpPort") or DEFAULT_TCP_PORT)
                                        self.base_url = f"http://{self.host}:{self.http_port}"
                                        self.token = str(data["token"]).strip()
                                        self._session_meta = dict(data)
                                        auth_reloaded = True
                                        continue
                                    except OalgoMindError:
                                        pass
                                raise OalgoMindAuthError(f"TCP NDJSON unauthorized on cmd '{cmd}': {msg}")
                            self._tcp_authenticated = True
                            return msg
                        return {"ok": True, "result": msg}
                except OalgoMindAuthError:
                    raise
                except Exception as exc:
                    last_exc = exc
                    self._close_tcp_locked()
                    if attempt < self.max_retries and _is_transient_error(exc):
                        if self.auto_reload_session and self.game_dir is not None:
                            try:
                                data = load_session(self.game_dir)
                                self.host = str(data.get("host") or DEFAULT_HOST)
                                self.http_port = int(data.get("httpPort") or data.get("port") or DEFAULT_HTTP_PORT)
                                self.tcp_port = int(data.get("tcpPort") or DEFAULT_TCP_PORT)
                                self.base_url = f"http://{self.host}:{self.http_port}"
                                self.token = str(data["token"]).strip()
                                self._session_meta = dict(data)
                            except OalgoMindError:
                                pass
                        delay = min(2.0, self.retry_delay * (2 ** attempt))
                        if delay > 0:
                            time.sleep(delay)
                        continue
                    if isinstance(exc, (socket.timeout, TimeoutError)):
                        raise OalgoMindTimeoutError(f"TCP NDJSON timeout on '{cmd}': {exc}") from exc
                    raise OalgoMindConnectionError(
                        f"TCP NDJSON failure on '{cmd}' ({self.host}:{self.tcp_port}): {exc}"
                    ) from exc

        raise OalgoMindConnectionError(f"TCP NDJSON exhausted retries on '{cmd}': {last_exc}")

    def stream_events(
        self,
        topics: str | Sequence[str] | None = None,
        since: int = 0,
        *,
        reconnect: bool = True,
        stop_event: threading.Event | None = None,
        timeout: float = DEFAULT_SSE_TIMEOUT,
        max_reconnect_delay: float = 3.0,
    ) -> Iterator[EventMessage]:
        """Yield live events from the SSE ``/events`` endpoint.

        Tracks the highest received ``seq`` so reconnects resume gap-free via ``?since=``.
        """
        last_seq = max(0, int(since))
        topic_str = _normalize_topics(topics)
        attempt = 0

        while stop_event is None or not stop_event.is_set():
            params: dict[str, Any] = {}
            if topic_str:
                params["topics"] = topic_str
            if last_seq > 0:
                params["since"] = last_seq

            extra_headers: dict[str, str] = {"Accept": "text/event-stream"}
            if last_seq > 0:
                extra_headers["Last-Event-ID"] = str(last_seq)

            url = self._build_url("/events", params)
            headers = self._headers(auth=True, extra=extra_headers)
            req = urllib.request.Request(url, headers=headers, method="GET")

            resp = None
            try:
                resp = urllib.request.urlopen(req, timeout=timeout)
                attempt = 0
                ev_id: str | None = None
                ev_type: str | None = None
                data_lines: list[str] = []

                while stop_event is None or not stop_event.is_set():
                    raw_line = resp.readline()
                    if not raw_line:
                        break
                    line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                    if not line:
                        if data_lines:
                            raw_data = "\n".join(data_lines)
                            msg = self._decode_sse_frame(ev_id, ev_type, raw_data)
                            if msg.seq > last_seq:
                                last_seq = msg.seq
                            ev_id = None
                            ev_type = None
                            data_lines = []
                            yield msg
                        continue
                    if line.startswith(":"):
                        continue
                    if ":" in line:
                        field, value = line.split(":", 1)
                        if value.startswith(" "):
                            value = value[1:]
                    else:
                        field, value = line, ""
                    if field == "id":
                        ev_id = value.strip()
                    elif field == "event":
                        ev_type = value.strip()
                    elif field == "data":
                        data_lines.append(value)

                if not reconnect:
                    return
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    if self._try_reload_session() and reconnect:
                        continue
                    raise OalgoMindAuthError(f"SSE auth failed (HTTP {exc.code})") from exc
                if not reconnect:
                    raise OalgoMindConnectionError(f"SSE HTTP {exc.code}: {exc.reason}") from exc
            except GeneratorExit:
                return
            except Exception as exc:
                if not reconnect:
                    if isinstance(exc, (socket.timeout, TimeoutError)):
                        raise OalgoMindTimeoutError(f"SSE timed out: {exc}") from exc
                    raise OalgoMindConnectionError(f"SSE stream failed: {exc}") from exc
                self._try_reload_session()
            finally:
                if resp is not None:
                    try:
                        resp.close()
                    except Exception:
                        pass

            if not reconnect or (stop_event is not None and stop_event.is_set()):
                return
            attempt += 1
            delay = min(max_reconnect_delay, max(0.1, self.retry_delay) * (2 ** min(attempt - 1, 5)))
            if stop_event is not None:
                stop_event.wait(delay)
            else:
                time.sleep(delay)

    @staticmethod
    def _decode_sse_frame(ev_id: str | None, ev_type: str | None, raw_data: str) -> EventMessage:
        parsed_seq = 0
        if ev_id:
            try:
                parsed_seq = int(ev_id)
            except ValueError:
                parsed_seq = 0
        try:
            payload = json.loads(raw_data)
        except json.JSONDecodeError:
            payload = {"raw": raw_data}
        if isinstance(payload, dict) and ("topic" in payload or "data" in payload or "seq" in payload):
            msg = EventMessage(payload)
            if "seq" not in msg and parsed_seq:
                msg["seq"] = parsed_seq
            if "topic" not in msg:
                msg["topic"] = ev_type or "general"
            if "severity" not in msg:
                msg["severity"] = "INFO"
            if "ts" not in msg:
                msg["ts"] = int(time.time() * 1000)
            return msg
        return EventMessage(
            {
                "seq": parsed_seq,
                "ts": int(time.time() * 1000),
                "topic": ev_type or "general",
                "severity": "INFO",
                "data": payload,
            }
        )

    # ------------------------------------------------------------------
    # Ergonomic subsystem methods
    # ------------------------------------------------------------------

    def ping(self) -> dict[str, Any]:
        return self.rpc("ping")

    def session_info(self) -> dict[str, Any]:
        return self.rpc("session.info")

    def events_recent(
        self,
        since: int = 0,
        topics: str | Sequence[str] | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        topic_list: list[str] | None = None
        if isinstance(topics, str):
            topic_list = [t.strip() for t in topics.split(",") if t.strip()]
        elif topics is not None:
            topic_list = [str(t).strip() for t in topics if str(t).strip()]
        return self.rpc("events.recent", _compact_dict({"since": since, "topics": topic_list, "limit": limit}))

    # Player / State / Telemetry
    def state(self, include_inventory: bool = False) -> dict[str, Any]:
        return self.rpc("state.snapshot", {"includeInventory": include_inventory})

    def vitals(self) -> dict[str, Any]:
        return self.rpc("player.vitals")

    def inventory(self, include_tooltips: bool = False) -> dict[str, Any]:
        return self.rpc("player.inventory", {"includeTooltips": include_tooltips})

    def perf_stats(self) -> dict[str, Any]:
        return self.rpc("perf.stats")

    # Vision
    def screenshot(
        self,
        path: str | os.PathLike[str] | None = None,
        fmt: str = "png",
        downscale: int = 1,
        max_width: int | None = None,
        max_height: int | None = None,
        quality: float | None = None,
        overlay: bool | None = None,
    ) -> dict[str, Any]:
        norm_fmt = fmt.lower().strip()
        if norm_fmt == "jpg":
            norm_fmt = "jpeg"
        if norm_fmt not in ("png", "jpeg"):
            raise ValueError(f"Unsupported screenshot format: {fmt!r} (expected 'png' or 'jpeg'/'jpg')")

        params = _compact_dict(
            {
                "format": norm_fmt,
                "downscale": downscale,
                "maxWidth": max_width,
                "maxHeight": max_height,
                "quality": quality,
                "overlay": overlay,
            }
        )

        if path is not None and not overlay:
            endpoint = "/frame.jpg" if norm_fmt == "jpeg" else "/frame.png"
            query = _compact_dict(
                {
                    "downscale": downscale,
                    "maxWidth": max_width,
                    "maxHeight": max_height,
                    "quality": quality,
                }
            )
            raw, ctype, hdrs = self.http_get_bytes(endpoint, query)
            out_path = Path(path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(raw)
            out: dict[str, Any] = {
                "ok": True,
                "path": str(out_path),
                "format": norm_fmt,
                "contentType": ctype,
                "bytes": len(raw),
            }
            if hdrs.get("X-OalgoMind-Width"):
                out["width"] = int(hdrs["X-OalgoMind-Width"])
            if hdrs.get("X-OalgoMind-Height"):
                out["height"] = int(hdrs["X-OalgoMind-Height"])
            return out

        res = self.rpc("vision.capture", params)
        if path is not None:
            b64 = (
                res.get("base64")
                or res.get("data")
                or res.get("image")
                or res.get("imageBase64")
                or res.get("bytesBase64")
            )
            if not b64 or not isinstance(b64, str):
                raise OalgoMindError("vision.capture returned no base64 image data to save")
            if b64.startswith("data:") and "," in b64:
                b64 = b64.split(",", 1)[1]
            raw = base64.b64decode(b64)
            out_path = Path(path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(raw)
            res = dict(res)
            res["path"] = str(out_path)
            res["bytes"] = len(raw)
        return res

    def panorama(
        self,
        angles: int = 4,
        pitches: Sequence[float] | None = None,
        settle_frames: int = 3,
        downscale: int = 2,
        **kwargs: Any,
    ) -> dict[str, Any]:
        params = _compact_dict(
            {
                "angles": angles,
                "pitches": list(pitches) if pitches is not None else None,
                "settleFrames": settle_frames,
                "downscale": downscale,
            }
        )
        params.update(kwargs)
        return self.rpc("vision.panorama", params)

    def vision_info(self) -> dict[str, Any]:
        return self.rpc("vision.info")

    # Spatial / Entities / Hazards / Raycast
    def spatial_scan(
        self,
        rx: int = 8,
        ry: int = 6,
        rz: int = 8,
        compact: bool = True,
        cx: int | None = None,
        cy: int | None = None,
        cz: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "spatial.scan",
            _compact_dict({"rx": rx, "ry": ry, "rz": rz, "compact": compact, "cx": cx, "cy": cy, "cz": cz}),
        )

    def find_blocks(
        self,
        query: str | None = None,
        category: str | None = None,
        rx: int = 12,
        ry: int = 8,
        rz: int = 12,
        limit: int = 50,
    ) -> dict[str, Any]:
        return self.rpc(
            "spatial.find_blocks",
            _compact_dict({"query": query, "category": category, "rx": rx, "ry": ry, "rz": rz, "limit": limit}),
        )

    def heightmap(self, radius: int = 16, cx: int | None = None, cz: int | None = None) -> dict[str, Any]:
        return self.rpc("spatial.heightmap", _compact_dict({"radius": radius, "cx": cx, "cz": cz}))

    def block_at(self, x: int, y: int, z: int) -> dict[str, Any]:
        return self.rpc("spatial.block_at", {"x": x, "y": y, "z": z})

    def entities(
        self,
        radius: float = 48.0,
        filter: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        return self.rpc("entity.scan", _compact_dict({"radius": radius, "filter": filter, "limit": limit}))

    def nearest_entity(
        self,
        type: str | None = None,
        category: str | None = None,
        radius: float = 48.0,
    ) -> dict[str, Any]:
        return self.rpc("entity.nearest", _compact_dict({"type": type, "category": category, "radius": radius}))

    def threats(self, radius: float = 48.0) -> dict[str, Any]:
        return self.rpc("entity.threats", {"radius": radius})

    def hazards(self, radius: int = 8) -> dict[str, Any]:
        return self.rpc("hazard.scan", {"radius": radius})

    def check_block_hazard(self, x: int, y: int, z: int) -> dict[str, Any]:
        return self.rpc("hazard.check_block", {"x": x, "y": y, "z": z})

    def raycast(
        self,
        yaw: float | None = None,
        pitch: float | None = None,
        distance: float = 64.0,
    ) -> dict[str, Any]:
        return self.rpc("raycast.probe", _compact_dict({"yaw": yaw, "pitch": pitch, "distance": distance}))

    def block_entity(self, x: int, y: int, z: int) -> dict[str, Any]:
        return self.rpc("raycast.block_entity", {"x": x, "y": y, "z": z})

    def capabilities(self, x: int, y: int, z: int) -> dict[str, Any]:
        return self.rpc("raycast.capabilities", {"x": x, "y": y, "z": z})

    # Audio / Chat / Logs / Errors
    def audio_recent(
        self,
        since: int = 0,
        limit: int = 50,
        category: str | None = None,
        min_volume: float | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "audio.recent",
            _compact_dict({"since": since, "limit": limit, "category": category, "minVolume": min_volume}),
        )

    def chat_recent(self, since: int = 0, limit: int = 50) -> dict[str, Any]:
        return self.rpc("chat.recent", {"since": since, "limit": limit})

    def chat_send(self, msg: str) -> dict[str, Any]:
        return self.rpc("chat.send", {"message": msg})

    def toasts_recent(self, since: int = 0, limit: int = 50) -> dict[str, Any]:
        return self.rpc("toasts.recent", {"since": since, "limit": limit})

    def hud_messages(self) -> dict[str, Any]:
        return self.rpc("hud.messages")

    def logs_recent(
        self,
        since: int = 0,
        limit: int = 100,
        level: str | None = None,
        search: str | None = None,
        logger: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "logs.recent",
            _compact_dict({"since": since, "limit": limit, "level": level, "search": search, "logger": logger}),
        )

    def errors_recent(self, since: int = 0, limit: int = 50) -> dict[str, Any]:
        return self.rpc("errors.recent", {"since": since, "limit": limit})

    # UI Introspection & Control
    def ui_inspect(self, include_tooltips: bool = False, include_hidden: bool = False) -> dict[str, Any]:
        return self.rpc("ui.inspect", {"includeTooltips": include_tooltips, "includeHidden": include_hidden})

    def ui_widgets(self, include_hidden: bool = False) -> dict[str, Any]:
        return self.rpc("ui.widgets", {"includeHidden": include_hidden})

    def ui_slots(self, include_tooltips: bool = False) -> dict[str, Any]:
        return self.rpc("ui.slots", {"includeTooltips": include_tooltips})

    def ui_summary(self) -> dict[str, Any]:
        return self.rpc("ui.summary")

    def ui_mod_state(self) -> dict[str, Any]:
        return self.rpc("ui.mod_state")

    def ui_click(
        self,
        x: float | None = None,
        y: float | None = None,
        widget_index: int | None = None,
        text: str | None = None,
        class_contains: str | None = None,
        button: int = 0,
        double_click: bool = False,
    ) -> dict[str, Any]:
        return self.rpc(
            "ui.click",
            _compact_dict(
                {
                    "x": x,
                    "y": y,
                    "widgetIndex": widget_index,
                    "text": text,
                    "classContains": class_contains,
                    "button": button,
                    "doubleClick": double_click,
                }
            ),
        )

    def ui_drag(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        button: int = 0,
        steps: int = 10,
    ) -> dict[str, Any]:
        return self.rpc("ui.drag", {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "button": button, "steps": steps})

    def ui_scroll(
        self,
        delta_y: float,
        delta_x: float = 0.0,
        x: float | None = None,
        y: float | None = None,
    ) -> dict[str, Any]:
        return self.rpc("ui.scroll", _compact_dict({"deltaY": delta_y, "deltaX": delta_x, "x": x, "y": y}))

    def ui_hover(
        self,
        x: float | None = None,
        y: float | None = None,
        widget_index: int | None = None,
        text: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc("ui.hover", _compact_dict({"x": x, "y": y, "widgetIndex": widget_index, "text": text}))

    def ui_type(
        self,
        text: str,
        widget_index: int | None = None,
        target_text: str | None = None,
        clear: bool = False,
        submit: bool = False,
    ) -> dict[str, Any]:
        return self.rpc(
            "ui.type",
            _compact_dict(
                {
                    "text": text,
                    "widgetIndex": widget_index,
                    "targetText": target_text,
                    "clear": clear,
                    "submit": submit,
                }
            ),
        )

    def ui_key(
        self,
        key: str,
        action: str = "tap",
        shift: bool = False,
        ctrl: bool = False,
        alt: bool = False,
    ) -> dict[str, Any]:
        return self.rpc("ui.key", {"key": key, "action": action, "shift": shift, "ctrl": ctrl, "alt": alt})

    def ui_slot(
        self,
        slot_index: int,
        action: str = "pickup",
        button: int = 0,
        wait_ticks: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "ui.slot",
            _compact_dict({"slotIndex": slot_index, "action": action, "button": button, "waitTicks": wait_ticks}),
        )

    def ui_close(self) -> dict[str, Any]:
        return self.rpc("ui.close")

    def ui_open_inventory(self) -> dict[str, Any]:
        return self.rpc("ui.open_inventory")

    def ui_list_keys(self, category: str | None = None, search: str | None = None) -> dict[str, Any]:
        return self.rpc("ui.list_keys", _compact_dict({"category": category, "search": search}))

    def ui_press_keybind(self, name: str, hold_ticks: int | None = None) -> dict[str, Any]:
        return self.rpc("ui.press_keybind", _compact_dict({"name": name, "holdTicks": hold_ticks}))

    def ui_jei_search(self, q: str) -> dict[str, Any]:
        return self.rpc("ui.jei_search", {"query": q})

    # Motor / Input / Aim / Navigation
    def move(
        self,
        forward: bool = False,
        back: bool = False,
        left: bool = False,
        right: bool = False,
        jump: bool = False,
        sneak: bool = False,
        sprint: bool = False,
        ticks: int = 10,
    ) -> dict[str, Any]:
        return self.rpc(
            "input.move",
            {
                "forward": forward,
                "back": back,
                "left": left,
                "right": right,
                "jump": jump,
                "sneak": sneak,
                "sprint": sprint,
                "ticks": ticks,
            },
        )

    def stop_input(self) -> dict[str, Any]:
        return self.rpc("input.stop")

    def hotbar(self, slot: int) -> dict[str, Any]:
        return self.rpc("input.hotbar", {"slot": slot})

    def input_action(self, action: str, hold_ticks: int | None = None) -> dict[str, Any]:
        return self.rpc("input.action", _compact_dict({"action": action, "holdTicks": hold_ticks}))

    def look_at(
        self,
        x: float | None = None,
        y: float | None = None,
        z: float | None = None,
        *,
        yaw: float | None = None,
        pitch: float | None = None,
        speed_deg_per_tick: float | None = None,
        instant: bool | None = None,
    ) -> dict[str, Any]:
        if yaw is not None or pitch is not None:
            if yaw is None or pitch is None:
                raise ValueError("Both yaw and pitch are required for direction aiming")
            return self.rpc(
                "aim.look",
                _compact_dict({"yaw": yaw, "pitch": pitch, "speedDegPerTick": speed_deg_per_tick, "instant": instant}),
            )
        if x is None or y is None or z is None:
            raise ValueError("Provide either (x, y, z) or (yaw, pitch)")
        return self.rpc(
            "aim.look_at",
            _compact_dict({"x": x, "y": y, "z": z, "speedDegPerTick": speed_deg_per_tick, "instant": instant}),
        )

    def look_entity(
        self,
        uuid: str | None = None,
        entity_id: int | None = None,
        lead: bool = True,
        part: str | None = None,
        speed_deg_per_tick: float | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "aim.look_entity",
            _compact_dict(
                {"uuid": uuid, "entityId": entity_id, "lead": lead, "part": part, "speedDegPerTick": speed_deg_per_tick}
            ),
        )

    def aim_stop(self) -> dict[str, Any]:
        return self.rpc("aim.stop")

    def nav_plan(
        self,
        x: float,
        y: float,
        z: float,
        *,
        tolerance: float = 1.0,
        allow_dig: bool = False,
        allow_place: bool = False,
        allow_fly: bool = False,
        allow_parkour: bool = True,
        avoid_hazards: bool = True,
        max_nodes: int = 4000,
    ) -> dict[str, Any]:
        return self.rpc(
            "nav.plan",
            {
                "x": x,
                "y": y,
                "z": z,
                "tolerance": tolerance,
                "allowDig": allow_dig,
                "allowPlace": allow_place,
                "allowFly": allow_fly,
                "allowParkour": allow_parkour,
                "avoidHazards": avoid_hazards,
                "maxNodes": max_nodes,
            },
        )

    def nav_goto(
        self,
        x: float,
        y: float,
        z: float,
        *,
        tolerance: float = 1.0,
        allow_dig: bool = False,
        allow_place: bool = False,
        allow_fly: bool = False,
        allow_parkour: bool = True,
        avoid_hazards: bool = True,
        max_ticks: int = 600,
    ) -> dict[str, Any]:
        return self.rpc(
            "nav.goto",
            {
                "x": x,
                "y": y,
                "z": z,
                "tolerance": tolerance,
                "allowDig": allow_dig,
                "allowPlace": allow_place,
                "allowFly": allow_fly,
                "allowParkour": allow_parkour,
                "avoidHazards": avoid_hazards,
                "maxTicks": max_ticks,
            },
        )

    def nav_follow_entity(
        self,
        uuid: str | None = None,
        entity_id: int | None = None,
        distance: float = 3.0,
    ) -> dict[str, Any]:
        return self.rpc("nav.follow_entity", _compact_dict({"uuid": uuid, "entityId": entity_id, "distance": distance}))

    def nav_stop(self) -> dict[str, Any]:
        return self.rpc("nav.stop")

    # Safe mining
    def mine_block(self, x: int, y: int, z: int, force: bool = False) -> dict[str, Any]:
        return self.rpc("mine.block", {"x": x, "y": y, "z": z, "force": force})

    def mine_vein(self, x: int, y: int, z: int, max_blocks: int = 64, force: bool = False) -> dict[str, Any]:
        return self.rpc("mine.vein", {"x": x, "y": y, "z": z, "maxBlocks": max_blocks, "force": force})

    def mine_tunnel(
        self,
        length: int,
        width: int = 1,
        height: int = 2,
        direction: str | None = None,
        torches: bool = False,
        force: bool = False,
    ) -> dict[str, Any]:
        return self.rpc(
            "mine.tunnel",
            _compact_dict(
                {
                    "length": length,
                    "width": width,
                    "height": height,
                    "direction": direction,
                    "torches": torches,
                    "force": force,
                }
            ),
        )

    def mine_quarry(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        force: bool = False,
    ) -> dict[str, Any]:
        return self.rpc(
            "mine.quarry",
            {"x0": x0, "y0": y0, "z0": z0, "x1": x1, "y1": y1, "z1": z1, "force": force},
        )

    def mine_check_safety(self, x: int, y: int, z: int) -> dict[str, Any]:
        return self.rpc("mine.check_safety", {"x": x, "y": y, "z": z})

    def mine_stop(self) -> dict[str, Any]:
        return self.rpc("mine.stop")

    # Survival
    def survival_status(self) -> dict[str, Any]:
        return self.rpc("survival.status")

    def survival_configure(self, config: Mapping[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if config:
            for k, v in config.items():
                params[_SURVIVAL_KEY_MAP.get(k, k)] = v
        for k, v in kwargs.items():
            if v is not None:
                params[_SURVIVAL_KEY_MAP.get(k, k)] = v
        return self.rpc("survival.configure", params)

    def survival_eat_now(self) -> dict[str, Any]:
        return self.rpc("survival.eat_now")

    def survival_equip_best(self) -> dict[str, Any]:
        return self.rpc("survival.equip_best")

    # Combat & Weapons
    def combat_engage(
        self,
        uuid: str | None = None,
        entity_id: int | None = None,
        weapon_mode: str | None = None,
        max_ticks: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "combat.engage",
            _compact_dict({"uuid": uuid, "entityId": entity_id, "weaponMode": weapon_mode, "maxTicks": max_ticks}),
        )

    def combat_shoot(
        self,
        x: float | None = None,
        y: float | None = None,
        z: float | None = None,
        *,
        uuid: str | None = None,
        entity_id: int | None = None,
        rounds: int = 1,
        ads: bool = True,
    ) -> dict[str, Any]:
        return self.rpc(
            "combat.shoot",
            _compact_dict(
                {"x": x, "y": y, "z": z, "uuid": uuid, "entityId": entity_id, "rounds": rounds, "ads": ads}
            ),
        )

    def combat_reload(self, wait: bool = True) -> dict[str, Any]:
        return self.rpc("combat.reload", {"wait": wait})

    def combat_weapon_info(self) -> dict[str, Any]:
        return self.rpc("combat.weapon_info")

    def combat_stop(self) -> dict[str, Any]:
        return self.rpc("combat.stop")

    # Crafting
    def craft_plan(self, item: str, count: int = 1) -> dict[str, Any]:
        return self.rpc("craft.plan", {"item": item, "count": count})

    def craft_execute(
        self,
        item: str,
        count: int = 1,
        table_pos: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "craft.execute",
            _compact_dict({"item": item, "count": count, "tablePos": list(table_pos) if table_pos else None}),
        )

    def craft_smelt(
        self,
        item: str,
        count: int = 1,
        fuel: str | None = None,
        x: int | None = None,
        y: int | None = None,
        z: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc("craft.smelt", _compact_dict({"item": item, "count": count, "fuel": fuel, "x": x, "y": y, "z": z}))

    def craft_machine_run(
        self,
        x: int,
        y: int,
        z: int,
        input_slots: Sequence[int] | None = None,
        output_slots: Sequence[int] | None = None,
        timeout_ticks: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "craft.machine_run",
            _compact_dict(
                {
                    "x": x,
                    "y": y,
                    "z": z,
                    "inputSlots": list(input_slots) if input_slots is not None else None,
                    "outputSlots": list(output_slots) if output_slots is not None else None,
                    "timeoutTicks": timeout_ticks,
                }
            ),
        )

    # Blocks & Entities
    def block_place(
        self,
        x: int,
        y: int,
        z: int,
        item: str,
        face: str | None = None,
        sneak: bool = False,
    ) -> dict[str, Any]:
        return self.rpc("block.place", _compact_dict({"x": x, "y": y, "z": z, "item": item, "face": face, "sneak": sneak}))

    def block_interact(
        self,
        x: int,
        y: int,
        z: int,
        face: str | None = None,
        hand: str | None = None,
        assemble_clicks: int | None = None,
        wait_screen_ticks: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "block.interact",
            _compact_dict(
                {
                    "x": x,
                    "y": y,
                    "z": z,
                    "face": face,
                    "hand": hand,
                    "assembleClicks": assemble_clicks,
                    "waitScreenTicks": wait_screen_ticks,
                }
            ),
        )

    def block_break(self, x: int, y: int, z: int, face: str | None = None) -> dict[str, Any]:
        return self.rpc("block.break", _compact_dict({"x": x, "y": y, "z": z, "face": face}))

    def block_use_item(
        self,
        item: str | None = None,
        hand: str | None = None,
        hold_ticks: int | None = None,
    ) -> dict[str, Any]:
        return self.rpc("block.use_item", _compact_dict({"item": item, "hand": hand, "holdTicks": hold_ticks}))

    def entity_interact(
        self,
        uuid: str | None = None,
        entity_id: int | None = None,
        action: str = "interact",
        hand: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "entity.interact",
            _compact_dict({"uuid": uuid, "entityId": entity_id, "action": action, "hand": hand}),
        )

    # Schematics & Factory Verification
    def schematic_list(self) -> dict[str, Any]:
        return self.rpc("schematic.list")

    def schematic_inspect(self, path: str | None = None, name: str | None = None) -> dict[str, Any]:
        return self.rpc("schematic.inspect", _compact_dict({"path": path, "name": name}))

    def schematic_bom(self, path: str | None = None, name: str | None = None) -> dict[str, Any]:
        return self.rpc("schematic.bom", _compact_dict({"path": path, "name": name}))

    def schematic_build(
        self,
        origin_x: int,
        origin_y: int,
        origin_z: int,
        *,
        path: str | None = None,
        name: str | None = None,
        mode: str = "test",
        post_place_cmds: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "schematic.build",
            _compact_dict(
                {
                    "path": path,
                    "name": name,
                    "originX": origin_x,
                    "originY": origin_y,
                    "originZ": origin_z,
                    "mode": mode,
                    "postPlaceCmds": list(post_place_cmds) if post_place_cmds is not None else None,
                }
            ),
        )

    def schematic_verify_placed(
        self,
        origin_x: int,
        origin_y: int,
        origin_z: int,
        *,
        path: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "schematic.verify_placed",
            _compact_dict({"path": path, "name": name, "originX": origin_x, "originY": origin_y, "originZ": origin_z}),
        )

    def schematic_clear_region(
        self,
        origin_x: int,
        origin_y: int,
        origin_z: int,
        *,
        path: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "schematic.clear_region",
            _compact_dict({"path": path, "name": name, "originX": origin_x, "originY": origin_y, "originZ": origin_z}),
        )

    def factory_snapshot(self, x: int, y: int, z: int) -> dict[str, Any]:
        return self.rpc("factory.snapshot", {"x": x, "y": y, "z": z})

    def factory_verify(
        self,
        checks: Sequence[Mapping[str, Any]],
        *,
        origin_x: int = 0,
        origin_y: int = 0,
        origin_z: int = 0,
        settle_ticks: int = 120,
        gui_targets: Sequence[Mapping[str, Any]] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        params = _compact_dict(
            {
                "checks": list(checks),
                "originX": origin_x,
                "originY": origin_y,
                "originZ": origin_z,
                "settleTicks": settle_ticks,
                "guiTargets": list(gui_targets) if gui_targets is not None else None,
            }
        )
        params.update(kwargs)
        return self.rpc("factory.verify", params)

    def factory_load_manifest(self) -> dict[str, Any]:
        return self.rpc("factory.load_manifest")

    # Knowledge
    def knowledge_search(
        self,
        q: str,
        type: str | None = None,
        mod_id: str | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        return self.rpc(
            "knowledge.search",
            _compact_dict({"q": q, "query": q, "type": type, "modId": mod_id, "limit": limit}),
        )

    def knowledge_recipes(self, item: str, type: str | None = None, limit: int = 25) -> dict[str, Any]:
        return self.rpc("knowledge.recipes", _compact_dict({"item": item, "type": type, "limit": limit}))

    def knowledge_uses(self, item: str, limit: int = 25) -> dict[str, Any]:
        return self.rpc("knowledge.uses", {"item": item, "limit": limit})

    def knowledge_recipe_tree(self, item: str, depth: int = 4) -> dict[str, Any]:
        return self.rpc("knowledge.recipe_tree", {"item": item, "depth": depth})

    def knowledge_playbook(self, topic: str | None = None, query: str | None = None) -> dict[str, Any]:
        return self.rpc("knowledge.playbook", _compact_dict({"topic": topic, "query": query}))

    def knowledge_topics(self) -> dict[str, Any]:
        return self.rpc("knowledge.topics")

    def knowledge_mods(self) -> dict[str, Any]:
        return self.rpc("knowledge.mods")

    def knowledge_ages(self) -> dict[str, Any]:
        return self.rpc("knowledge.ages")

    def knowledge_quests(
        self,
        query: str | None = None,
        chapter: str | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        return self.rpc("knowledge.quests", _compact_dict({"query": query, "chapter": chapter, "limit": limit}))

    def knowledge_guides(
        self,
        query: str | None = None,
        mod_id: str | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        return self.rpc("knowledge.guides", _compact_dict({"query": query, "modId": mod_id, "limit": limit}))

    def knowledge_kubejs(self, query: str | None = None, limit: int = 25) -> dict[str, Any]:
        return self.rpc("knowledge.kubejs", _compact_dict({"query": query, "limit": limit}))

    def knowledge_pack_summary(self) -> dict[str, Any]:
        return self.rpc("knowledge.pack_summary")

    def knowledge_stats(self) -> dict[str, Any]:
        return self.rpc("knowledge.stats")

    # World session lifecycle
    def world_command(self, cmd: str, wait_ticks: int | None = None) -> dict[str, Any]:
        clean = cmd.strip().lstrip("/")
        return self.rpc("world.command", _compact_dict({"command": clean, "waitTicks": wait_ticks}))

    def world_status(self) -> dict[str, Any]:
        return self.rpc("world.status")

    def world_list_saves(self) -> dict[str, Any]:
        return self.rpc("world.list_saves")

    def world_open(self, save: str) -> dict[str, Any]:
        return self.rpc("world.open", {"name": save})

    def world_create_flat(self, name: str = "OalgoMind_QA_Arena", seed: int | None = None) -> dict[str, Any]:
        return self.rpc("world.create_flat", _compact_dict({"name": name, "seed": seed}))

    def world_join_server(self, address: str) -> dict[str, Any]:
        return self.rpc("world.join_server", {"address": address})

    def world_disconnect(self) -> dict[str, Any]:
        return self.rpc("world.disconnect")

    def world_set_state(self, **kwargs: Any) -> dict[str, Any]:
        return self.rpc("world.set_state", _compact_dict(kwargs))

    def world_reset_arena(
        self,
        x0: int,
        y0: int,
        z0: int,
        x1: int,
        y1: int,
        z1: int,
        floor_block: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "world.reset_arena",
            _compact_dict({"x0": x0, "y0": y0, "z0": z0, "x1": x1, "y1": y1, "z1": z1, "floorBlock": floor_block}),
        )

    def world_respawn(self) -> dict[str, Any]:
        return self.rpc("world.respawn")

    def world_dismiss_pause(self) -> dict[str, Any]:
        return self.rpc("world.dismiss_pause")

    # Tasks & Macros
    def task_list(self, include_done: bool = True) -> dict[str, Any]:
        return self.rpc("task.list", {"includeDone": include_done})

    def task_status(self, task_id: str) -> dict[str, Any]:
        return self.rpc("task.status", {"id": task_id})

    def task_cancel(self, task_id: str) -> dict[str, Any]:
        return self.rpc("task.cancel", {"id": task_id})

    def task_cancel_all(self) -> dict[str, Any]:
        return self.rpc("task.cancel_all")

    def wait_task(
        self,
        task_id: str,
        timeout: float = 60.0,
        poll_interval: float = 0.25,
        *,
        raise_on_failure: bool = False,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Poll ``task.status`` until a terminal state (SUCCEEDED/FAILED/CANCELLED) or timeout."""
        deadline = time.monotonic() + float(timeout)
        while True:
            res = self.task_status(task_id)
            task = res.get("task") if isinstance(res.get("task"), dict) else res
            if on_progress is not None:
                on_progress(task)
            status = str(task.get("status", "")).upper()
            if status in TERMINAL_TASK_STATES:
                if raise_on_failure and status != "SUCCEEDED":
                    raise OalgoMindTaskError(task_id, status, task)
                return task
            if res.get("ok") is False:
                return res
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OalgoMindTimeoutError(f"Task {task_id} did not finish within {timeout}s (last status={status})")
            time.sleep(min(max(0.05, poll_interval), remaining))

    def macro_run(
        self,
        steps: Sequence[Mapping[str, Any]],
        name: str | None = None,
        vars: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "macro.run",
            _compact_dict({"name": name, "steps": list(steps), "vars": dict(vars) if vars is not None else None}),
        )

    def macro_status(self, task_id: str) -> dict[str, Any]:
        return self.rpc("macro.status", {"id": task_id})

    def macro_cancel(self, task_id: str) -> dict[str, Any]:
        return self.rpc("macro.cancel", {"id": task_id})

    # ------------------------------------------------------------------
    # Embodied AI Companions
    # ------------------------------------------------------------------

    def companion_spawn(
        self,
        *,
        preset: str | None = None,
        name: str | None = None,
        role: str | None = None,
        skin_id: str | None = None,
        slim: bool | None = None,
        personality: str | None = None,
        ai_mode: str | None = None,
        auto_chat: bool | None = None,
        voice_enabled: bool | None = None,
        x: float | None = None,
        y: float | None = None,
        z: float | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.spawn",
            _compact_dict(
                {
                    "preset": preset,
                    "name": name,
                    "role": role,
                    "skinId": skin_id,
                    "slim": slim,
                    "personality": personality,
                    "aiMode": ai_mode,
                    "autoChat": auto_chat,
                    "voiceEnabled": voice_enabled,
                    "x": x,
                    "y": y,
                    "z": z,
                }
            ),
        )

    def companion_dismiss(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        all: bool = False,
    ) -> dict[str, Any]:
        return self.rpc("companion.dismiss", _compact_dict({"name": name, "uuid": uuid, "all": True if all else None}))

    def companion_list(self, *, all: bool = False) -> dict[str, Any]:
        return self.rpc("companion.list", _compact_dict({"all": True if all else None}))

    def companion_status(self, *, name: str | None = None, uuid: str | None = None) -> dict[str, Any]:
        return self.rpc("companion.status", _compact_dict({"name": name, "uuid": uuid}))

    def companion_say(
        self,
        text: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
        broadcast: bool | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.say",
            _compact_dict({"text": text, "name": name, "uuid": uuid, "broadcast": broadcast}),
        )

    def companion_order(
        self,
        order: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
        lang: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.order",
            _compact_dict({"order": order, "text": order, "name": name, "uuid": uuid, "lang": lang}),
        )

    def companion_mode(
        self,
        mode: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
        auto_chat: bool | None = None,
        voice_enabled: bool | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.mode",
            _compact_dict(
                {
                    "mode": mode,
                    "name": name,
                    "uuid": uuid,
                    "autoChat": auto_chat,
                    "voiceEnabled": voice_enabled,
                }
            ),
        )

    def companion_teleport(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        x: float | None = None,
        y: float | None = None,
        z: float | None = None,
        to_player: bool | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.teleport",
            _compact_dict({"name": name, "uuid": uuid, "x": x, "y": y, "z": z, "toPlayer": to_player}),
        )

    def companion_follow(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        target: str | None = None,
        min_dist: float | None = None,
        max_dist: float | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.follow",
            _compact_dict({"name": name, "uuid": uuid, "target": target, "minDist": min_dist, "maxDist": max_dist}),
        )

    def companion_stay(self, *, name: str | None = None, uuid: str | None = None) -> dict[str, Any]:
        return self.rpc("companion.stay", _compact_dict({"name": name, "uuid": uuid}))

    def companion_goto(
        self,
        x: float,
        y: float,
        z: float,
        *,
        name: str | None = None,
        uuid: str | None = None,
        tolerance: float | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.goto",
            _compact_dict({"x": x, "y": y, "z": z, "name": name, "uuid": uuid, "tolerance": tolerance}),
        )

    def companion_mine(
        self,
        query: str,
        *,
        count: int = 16,
        radius: int = 24,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.mine",
            _compact_dict({"query": query, "count": count, "radius": radius, "name": name, "uuid": uuid}),
        )

    def companion_chop(
        self,
        *,
        count: int = 16,
        radius: int = 24,
        replant: bool = True,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.chop",
            _compact_dict({"count": count, "radius": radius, "replant": replant, "name": name, "uuid": uuid}),
        )

    def companion_break_block(
        self,
        x: int,
        y: int,
        z: int,
        *,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc("companion.break", _compact_dict({"x": x, "y": y, "z": z, "name": name, "uuid": uuid}))

    def companion_place_block(
        self,
        x: int,
        y: int,
        z: int,
        item: str,
        *,
        face: str | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.place",
            _compact_dict({"x": x, "y": y, "z": z, "item": item, "face": face, "name": name, "uuid": uuid}),
        )

    def companion_interact_block(
        self,
        x: int,
        y: int,
        z: int,
        *,
        face: str | None = None,
        hand: str | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.interact",
            _compact_dict({"x": x, "y": y, "z": z, "face": face, "hand": hand, "name": name, "uuid": uuid}),
        )

    def companion_craft(
        self,
        item: str,
        *,
        count: int = 1,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.craft",
            _compact_dict({"item": item, "count": count, "name": name, "uuid": uuid}),
        )

    def companion_store(
        self,
        x: int,
        y: int,
        z: int,
        *,
        filter: str | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.store",
            _compact_dict({"x": x, "y": y, "z": z, "filter": filter, "name": name, "uuid": uuid}),
        )

    def companion_take(
        self,
        x: int,
        y: int,
        z: int,
        query: str,
        *,
        count: int = 64,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.take",
            _compact_dict({"x": x, "y": y, "z": z, "query": query, "count": count, "name": name, "uuid": uuid}),
        )

    def companion_give(
        self,
        query: str,
        *,
        count: int = 1,
        name: str | None = None,
        uuid: str | None = None,
        target: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.give",
            _compact_dict({"query": query, "count": count, "name": name, "uuid": uuid, "target": target}),
        )

    def companion_equip(
        self,
        query: str = "auto",
        *,
        auto: bool | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        is_auto = auto if auto is not None else (query.lower().strip() == "auto")
        return self.rpc(
            "companion.equip",
            _compact_dict({"query": query, "auto": is_auto, "name": name, "uuid": uuid}),
        )

    def companion_attack(
        self,
        *,
        target_uuid: str | None = None,
        entity_type: str | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.attack",
            _compact_dict(
                {
                    "targetUuid": target_uuid,
                    "type": entity_type,
                    "entityType": entity_type,
                    "name": name,
                    "uuid": uuid,
                }
            ),
        )

    def companion_guard(
        self,
        *,
        radius: float = 16.0,
        name: str | None = None,
        uuid: str | None = None,
        target: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.guard",
            _compact_dict({"radius": radius, "name": name, "uuid": uuid, "target": target}),
        )

    def companion_build_schematic(
        self,
        origin_x: int,
        origin_y: int,
        origin_z: int,
        *,
        schematic: str | None = None,
        path: str | None = None,
        dry_run: bool = False,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.build_schematic",
            _compact_dict(
                {
                    "x": origin_x,
                    "y": origin_y,
                    "z": origin_z,
                    "originX": origin_x,
                    "originY": origin_y,
                    "originZ": origin_z,
                    "name": name,
                    "schematic": schematic,
                    "path": path,
                    "dryRun": dry_run,
                    "uuid": uuid,
                }
            ),
        )

    def companion_inventory(self, *, name: str | None = None, uuid: str | None = None) -> dict[str, Any]:
        return self.rpc("companion.inventory", _compact_dict({"name": name, "uuid": uuid}))

    def companion_stop(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        all: bool = False,
    ) -> dict[str, Any]:
        return self.rpc("companion.stop", _compact_dict({"name": name, "uuid": uuid, "all": True if all else None}))

    def companion_pov(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        fmt: str = "jpeg",
        width: int | None = None,
        height: int | None = None,
        max_width: int = 640,
        quality: float = 0.8,
    ) -> dict[str, Any]:
        norm_fmt = "jpeg" if fmt.lower().strip() == "jpg" else fmt.lower().strip()
        w = width if width is not None else max_width
        return self.rpc(
            "companion.pov",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "format": norm_fmt,
                    "width": w,
                    "height": height,
                    "maxWidth": max_width,
                    "quality": quality,
                    "includeBase64": True,
                }
            ),
        )

    # ------------------------------------------------------------------
    # Companion Voice (Simple Voice Chat soft-dependency)
    # ------------------------------------------------------------------

    def companion_speak_audio(
        self,
        audio_base64: str,
        *,
        fmt: str = "wav",
        label: str | None = None,
        interrupt: bool = False,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.speak_audio",
            _compact_dict(
                {
                    "audioBase64": audio_base64,
                    "format": fmt,
                    "label": label,
                    "interrupt": interrupt,
                    "name": name,
                    "uuid": uuid,
                }
            ),
        )

    def companion_voice_status(self) -> dict[str, Any]:
        return self.rpc("companion.voice_status")

    def companion_voice_recent(self, *, limit: int = 20, since: int | None = None) -> dict[str, Any]:
        return self.rpc("companion.voice_recent", _compact_dict({"limit": limit, "since": since}))

    def companion_voice_audio(self, utterance_id: str) -> dict[str, Any]:
        return self.rpc("companion.voice_audio", {"utteranceId": utterance_id})

    def companion_voice_stop(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        all: bool = False,
    ) -> dict[str, Any]:
        return self.rpc("companion.voice_stop", _compact_dict({"name": name, "uuid": uuid, "all": True if all else None}))

    def companion_voice_config(
        self,
        *,
        hearing_enabled: bool | None = None,
        hearing_radius: float | None = None,
        voice_distance: float | None = None,
        allow_group_chat: bool | None = None,
        muted: bool | None = None,
        player_uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.voice_config",
            _compact_dict(
                {
                    "hearingEnabled": hearing_enabled,
                    "hearingRadius": hearing_radius,
                    "voiceDistance": voice_distance,
                    "allowGroupChat": allow_group_chat,
                    "muted": muted,
                    "playerUuid": player_uuid,
                }
            ),
        )

    def companion_voice_profile(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        voice_id: str | None = None,
        voice_lang: str | None = None,
        voice_speed: float | None = None,
        voice_pitch: float | None = None,
        voice_volume: float | None = None,
        voice_style: str | None = None,
        barge_in_enabled: bool | None = None,
        emotion: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.voice_profile",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "voiceId": voice_id,
                    "voiceLang": voice_lang,
                    "voiceSpeed": voice_speed,
                    "voicePitch": voice_pitch,
                    "voiceVolume": voice_volume,
                    "voiceStyle": voice_style,
                    "bargeInEnabled": barge_in_enabled,
                    "emotion": emotion,
                }
            ),
        )

    def companion_voice_test(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
        emotion: str | None = None,
        interrupt: bool | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.voice_test",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "emotion": emotion,
                    "interrupt": interrupt,
                }
            ),
        )

    def companion_set_avatar(
        self,
        model: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_avatar",
            _compact_dict({"name": name, "uuid": uuid, "model": model}),
        )

    def companion_list_avatars(self) -> dict[str, Any]:
        return self.rpc("companion.list_avatars")

    def companion_set_outfit(
        self,
        *,
        path: str | None = None,
        value: float | str | None = None,
        enabled: bool | None = None,
        reset: bool = False,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_outfit",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "path": path,
                    "value": value,
                    "enabled": enabled,
                    "reset": True if reset else None,
                }
            ),
        )

    def companion_list_outfits(
        self,
        *,
        model: str | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.list_outfits",
            _compact_dict({"name": name, "uuid": uuid, "model": model}),
        )

    def companion_set_pose(
        self,
        pose: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_pose",
            _compact_dict({"name": name, "uuid": uuid, "pose": pose}),
        )

    def companion_get_avatar_catalog(
        self,
        *,
        model: str | None = None,
        include_raw: bool = False,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.get_avatar_catalog",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "model": model,
                    "includeRaw": True if include_raw else None,
                }
            ),
        )

    def companion_apply_outfit_set(
        self,
        preset: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.apply_outfit_set",
            _compact_dict({"name": name, "uuid": uuid, "preset": preset}),
        )

    def companion_set_outfit_batch(
        self,
        values: dict[str, Any],
        *,
        reset_first: bool = False,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_outfit_batch",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "values": dict(values),
                    "resetFirst": True if reset_first else None,
                }
            ),
        )

    def companion_reset_outfit(
        self,
        *,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.reset_outfit",
            _compact_dict({"name": name, "uuid": uuid}),
        )

    def companion_set_gogoloco(
        self,
        *,
        pose: str | None = None,
        height_offset: float | None = None,
        pose_lock: bool | None = None,
        auto_stand: bool | None = None,
        reset: bool = False,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_gogoloco",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "pose": pose,
                    "height_offset": height_offset,
                    "pose_lock": pose_lock,
                    "auto_stand": auto_stand,
                    "reset": True if reset else None,
                }
            ),
        )

    def companion_list_gogoloco(
        self,
        *,
        category: str | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.list_gogoloco",
            _compact_dict({"name": name, "uuid": uuid, "category": category}),
        )

    def companion_compound_appearance(
        self,
        *,
        outfit_set: str | None = None,
        toggles: Mapping[str, Any] | None = None,
        reset_first: bool = False,
        expression: str | None = None,
        duration_sec: float | None = None,
        pose: str | None = None,
        height_offset: float | None = None,
        pose_lock: bool | None = None,
        auto_stand: bool | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.compound_appearance",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "outfit_set": outfit_set,
                    "toggles": dict(toggles) if toggles is not None else None,
                    "reset_first": True if reset_first else None,
                    "expression": expression,
                    "duration_sec": duration_sec,
                    "pose": pose,
                    "height_offset": height_offset,
                    "pose_lock": pose_lock,
                    "auto_stand": auto_stand,
                }
            ),
        )

    def companion_set_expression(
        self,
        expression: str,
        *,
        duration_sec: float | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_expression",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "expression": expression,
                    "duration_sec": duration_sec,
                }
            ),
        )

    def companion_set_auto_emote(
        self,
        *,
        auto_emotes: bool | None = None,
        auto_idle_pose: bool | None = None,
        idle_delay_sec: int | None = None,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.set_auto_emote",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "auto_emotes": auto_emotes,
                    "auto_idle_pose": auto_idle_pose,
                    "idle_delay_sec": idle_delay_sec,
                }
            ),
        )

    def companion_save_favorite_outfit(
        self,
        slot: str,
        *,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.save_favorite_outfit",
            _compact_dict({"name": name, "uuid": uuid, "slot": slot}),
        )

    def companion_apply_favorite_outfit(
        self,
        slot: str,
        *,
        include_pose: bool = True,
        name: str | None = None,
        uuid: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "companion.apply_favorite_outfit",
            _compact_dict(
                {
                    "name": name,
                    "uuid": uuid,
                    "slot": slot,
                    "include_pose": include_pose,
                }
            ),
        )

    # ------------------------------------------------------------------
    # In-Game Mod Debugging, Inspection & Server Diagnostics
    # ------------------------------------------------------------------

    def debug_inspect_block(
        self,
        x: int,
        y: int,
        z: int,
        *,
        dimension: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc("debug.inspect_block", _compact_dict({"x": x, "y": y, "z": z, "dimension": dimension}))

    def debug_inspect_entity(
        self,
        *,
        entity_uuid: str | None = None,
        entity_id: int | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "debug.inspect_entity",
            _compact_dict({"uuid": entity_uuid, "entityId": entity_id, "name": name}),
        )

    def debug_inspect_area(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        z: int | None = None,
        radius: int = 24,
        dimension: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "debug.inspect_area",
            _compact_dict({"x": x, "y": y, "z": z, "radius": radius, "dimension": dimension}),
        )

    def debug_test_block(
        self,
        block_id: str,
        *,
        x: int | None = None,
        y: int | None = None,
        z: int | None = None,
        interact: bool = True,
        cleanup: bool = True,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "debug.test_block",
            _compact_dict(
                {
                    "blockId": block_id,
                    "x": x,
                    "y": y,
                    "z": z,
                    "interact": interact,
                    "cleanup": cleanup,
                    "companion": name,
                    "name": name,
                }
            ),
        )

    def debug_test_item(
        self,
        item_id: str,
        *,
        action: str = "inspect",
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "debug.test_item",
            _compact_dict({"itemId": item_id, "action": action, "companion": name, "name": name}),
        )

    def debug_test_recipe(self, recipe_or_item: str) -> dict[str, Any]:
        return self.rpc(
            "debug.test_recipe",
            {"output": recipe_or_item, "recipeOrItem": recipe_or_item, "item": recipe_or_item},
        )

    def debug_test_entity(
        self,
        entity_type: str,
        *,
        cleanup: bool = True,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "debug.test_entity",
            _compact_dict(
                {
                    "entityTypeId": entity_type,
                    "entityType": entity_type,
                    "cleanup": cleanup,
                    "companion": name,
                    "name": name,
                }
            ),
        )

    def debug_audit_mod(self, mod_id: str, *, radius: int = 32) -> dict[str, Any]:
        return self.rpc("debug.audit_mod", {"modId": mod_id, "radius": radius})

    def debug_server_perf(self) -> dict[str, Any]:
        return self.rpc("debug.server_perf")

    def debug_server_logs(
        self,
        *,
        since: int | None = None,
        limit: int = 50,
        level: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        return self.rpc(
            "debug.server_logs",
            _compact_dict({"since": since, "limit": limit, "level": level, "search": search}),
        )


__all__ = [
    "DEFAULT_HOST",
    "DEFAULT_HTTP_PORT",
    "DEFAULT_TCP_PORT",
    "DEFAULT_TIMEOUT",
    "SESSION_FILE_NAME",
    "TERMINAL_TASK_STATES",
    "EventMessage",
    "OalgoMindAuthError",
    "OalgoMindClient",
    "OalgoMindConnectionError",
    "OalgoMindError",
    "OalgoMindRpcError",
    "OalgoMindTaskError",
    "OalgoMindTimeoutError",
    "default_game_dir",
    "load_session",
    "session_file_path",
]
