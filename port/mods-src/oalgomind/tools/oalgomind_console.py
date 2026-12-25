#!/usr/bin/env python3
"""Persistent standalone companion console for OalgoMind (Minecraft 26.4 / NeoForge).

Runs cleanly in a terminal window behind Minecraft, auto-discovers
``<gameDir>/.oalgomind-session.json``, streams real-time SSE events above an
interactive prompt without corrupting user input, and automatically reconnects
across disconnects, world switches, and Minecraft restarts.

Requires Python 3.10+ stdlib only (zero external packages).
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import dataclasses
import datetime as dt
import http.client
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import threading
import time
from typing import Any, Callable, Optional
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:
    msvcrt = None  # type: ignore[assignment]


DEFAULT_TOPICS = "log,chat,audio,error,errors,alert,survival,task,title,session,toast"
DEFAULT_GAME_DIR_FALLBACK = str(Path.home() / "AppData" / "Local" / "OalgoCraft" / "_client" / "game")
SESSION_FILENAME = ".oalgomind-session.json"
CONSOLE_TITLE = "OalgoMind Console"
DEFAULT_BURST_WINDOW_S = 5.0
MAX_ERROR_LINE_LEN = 220

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_TS_ISO_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?\b")
_TS_TIME_RE = re.compile(r"\b\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\b")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_BLOCKPOS_RE = re.compile(r"BlockPos\{[^}]*\}")
_COORDS_RE = re.compile(r"\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)")
_THREAD_ID_RE = re.compile(r"Thread\[#\d+,")
_HEX_RE = re.compile(r"(?:0x|@)[0-9a-fA-F]{4,}\b")
_DIGITS_RE = re.compile(r"-?\d+(?:\.\d+)?")
_WS_RE = re.compile(r"\s+")
_SUPPRESSED_PREFIX_RE = re.compile(r"^\[x(\d+)\s+suppressed\]\s*", re.IGNORECASE)

_OFFLINE_AUTH_PATTERNS = (
    re.compile(r"failed to fetch user properties", re.IGNORECASE),
    re.compile(r"invalidcredentialsexception:\s*status:\s*401", re.IGNORECASE),
    re.compile(r"failed to fetch realms feature flags", re.IGNORECASE),
    re.compile(r"couldn't connect to realms", re.IGNORECASE),
    re.compile(r"signedjwt:\s*0", re.IGNORECASE),
    re.compile(r"signaling authentication rejected", re.IGNORECASE),
)

KNOWN_COMMANDS = [
    "status", "vitals", "inv", "ui", "click", "type", "key", "slot",
    "scan", "entities", "hazards", "audio", "logs", "errors", "noise", "ray",
    "goto", "mine", "look", "stop", "snap", "pano", "know", "recipe",
    "play", "survival", "world", "disconnect", "factories", "web",
    "rpc", "say", "chat", "chatlog", "toasts", "hud", "tasks", "cancel",
    "methods", "health", "filter", "reconnect", "sleep", "clear", "cls",
    "help", "quit", "exit",
]


def default_game_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "OalgoCraft" / "_client" / "game"
    return Path(DEFAULT_GAME_DIR_FALLBACK)


def configure_utf8_and_vt(color_mode: str = "auto") -> bool:
    """Reconfigure stdout/stderr for UTF-8 safety and enable Windows ANSI VT mode."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                try:
                    stream.reconfigure(errors="replace")
                except Exception:
                    pass

    if color_mode == "never":
        return False
    if os.environ.get("NO_COLOR") and color_mode == "auto":
        return False

    vt_ok = True
    if os.name == "nt":
        vt_ok = _enable_windows_vt()
        _set_console_title(CONSOLE_TITLE)

    if color_mode == "always":
        return True
    is_tty = bool(sys.stdout is not None and sys.stdout.isatty())
    return is_tty and vt_ok


def _enable_windows_vt() -> bool:
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        enable_vt = 0x0004
        ok_any = False
        for std_handle in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
            handle = kernel32.GetStdHandle(std_handle)
            if handle in (0, -1):
                continue
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                if mode.value & enable_vt:
                    ok_any = True
                elif kernel32.SetConsoleMode(handle, mode.value | enable_vt):
                    ok_any = True
        return ok_any
    except Exception:
        return False


def _set_console_title(title: str) -> None:
    try:
        if os.name == "nt":
            ctypes.windll.kernel32.SetConsoleTitleW(title)  # type: ignore[attr-defined]
    except Exception:
        pass


def sanitize_single_line(text: Any) -> str:
    s = "" if text is None else str(text)
    s = s.replace("\r\n", " | ").replace("\n", " | ").replace("\r", " ")
    s = _CONTROL_CHARS_RE.sub("", s)
    return s


def sanitize_multiline(text: Any) -> str:
    s = "" if text is None else str(text)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = _CONTROL_CHARS_RE.sub("", s)
    return s


def strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text)


def safe_write(stream: Any, data: str) -> None:
    try:
        stream.write(data)
        stream.flush()
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        safe = data.encode(enc, errors="replace").decode(enc, errors="replace")
        try:
            stream.write(safe)
            stream.flush()
        except Exception:
            pass
    except Exception:
        pass


class Palette:
    """Minimal ANSI color palette with graceful plain-text fallback."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        if not self.enabled:
            return text
        return f"\x1b[{code}m{text}\x1b[0m"

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def red(self, text: str) -> str:
        return self._wrap("31", text)

    def bright_red(self, text: str) -> str:
        return self._wrap("1;91", text)

    def alert_red(self, text: str) -> str:
        return self._wrap("1;97;41", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def bright_green(self, text: str) -> str:
        return self._wrap("1;92", text)

    def yellow(self, text: str) -> str:
        return self._wrap("33", text)

    def bright_yellow(self, text: str) -> str:
        return self._wrap("1;93", text)

    def blue(self, text: str) -> str:
        return self._wrap("34", text)

    def bright_blue(self, text: str) -> str:
        return self._wrap("1;94", text)

    def magenta(self, text: str) -> str:
        return self._wrap("35", text)

    def bright_magenta(self, text: str) -> str:
        return self._wrap("1;95", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)

    def bright_cyan(self, text: str) -> str:
        return self._wrap("1;96", text)

    def gray(self, text: str) -> str:
        return self._wrap("90", text)

    def white(self, text: str) -> str:
        return self._wrap("97", text)


class ConsoleError(Exception):
    """Base console error."""


class DisconnectedError(ConsoleError):
    """Minecraft / OalgoMind API is currently unreachable or no session exists."""


class RpcError(ConsoleError):
    """Server returned a JSON-RPC or HTTP error."""

    def __init__(self, message: str, code: int = -1, status: int = 0) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclasses.dataclass(frozen=True)
class SessionInfo:
    base_url: str
    token: str
    http_port: int
    tcp_port: int
    pid: int
    mc_version: str
    mod_version: str
    started_at_ms: int
    console_url: str
    source: str
    mtime: float

    @property
    def identity(self) -> tuple[str, int, int, str]:
        return (self.base_url, self.pid, self.started_at_ms, self.token)


def _normalize_base_url(raw_url: str) -> str:
    url = raw_url.strip().rstrip("/")
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "http://" + url
    return url


def _extract_port(base_url: str, fallback: int = 28765) -> int:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.port is not None:
        return parsed.port
    return 443 if parsed.scheme == "https" else fallback


class SessionManager:
    """Thread-safe session discovery and refresh across MC restarts."""

    def __init__(
        self,
        game_dir: Optional[Path] = None,
        session_file: Optional[Path] = None,
        explicit_url: Optional[str] = None,
        explicit_token: Optional[str] = None,
    ) -> None:
        self._lock = threading.RLock()
        self.game_dir = Path(game_dir) if game_dir is not None else default_game_dir()
        self.session_file = (
            Path(session_file) if session_file is not None else self.game_dir / SESSION_FILENAME
        )
        self.explicit_url = _normalize_base_url(explicit_url) if explicit_url else None
        self.explicit_token = explicit_token.strip() if explicit_token else None
        self._cached: Optional[SessionInfo] = None

    def get_session(self, force_reload: bool = False) -> Optional[SessionInfo]:
        with self._lock:
            if self.explicit_url and self.explicit_token:
                if self._cached is None:
                    port = _extract_port(self.explicit_url)
                    self._cached = SessionInfo(
                        base_url=self.explicit_url,
                        token=self.explicit_token,
                        http_port=port,
                        tcp_port=28766,
                        pid=0,
                        mc_version="?",
                        mod_version="?",
                        started_at_ms=0,
                        console_url=f"{self.explicit_url}/console",
                        source="cli",
                        mtime=0.0,
                    )
                return self._cached

            try:
                stat = self.session_file.stat()
            except OSError:
                if self.explicit_url and not self.explicit_token:
                    # Session file missing; cannot authenticate without token.
                    self._cached = None
                else:
                    self._cached = None
                return None

            if not force_reload and self._cached is not None and self._cached.mtime == stat.st_mtime:
                return self._cached

            try:
                raw = self.session_file.read_text(encoding="utf-8")
                data = json.loads(raw)
                if not isinstance(data, dict):
                    return None
            except Exception:
                return self._cached if not force_reload else None

            host = str(data.get("host") or "127.0.0.1")
            http_port = _safe_int(data.get("httpPort"), 28765)
            tcp_port = _safe_int(data.get("tcpPort"), 28766)
            base_url = self.explicit_url or f"http://{host}:{http_port}"
            token = self.explicit_token or str(data.get("token") or "").strip()
            if not token:
                return None

            endpoints = data.get("endpoints") if isinstance(data.get("endpoints"), dict) else {}
            console_url = str(endpoints.get("console") or f"{base_url}/console")

            info = SessionInfo(
                base_url=base_url,
                token=token,
                http_port=_extract_port(base_url, http_port),
                tcp_port=tcp_port,
                pid=_safe_int(data.get("pid"), 0),
                mc_version=str(data.get("mcVersion") or "26.4"),
                mod_version=str(data.get("modVersion") or "?"),
                started_at_ms=_safe_int(data.get("startedAtMs"), 0),
                console_url=console_url,
                source=str(self.session_file),
                mtime=stat.st_mtime,
            )
            self._cached = info
            return info

    def invalidate(self) -> None:
        with self._lock:
            if not (self.explicit_url and self.explicit_token):
                self._cached = None


class OalgoMindHttp:
    """Thin stdlib JSON-RPC + HTTP helper with zero proxy interference and token refresh."""

    def __init__(self, sessions: SessionManager, default_timeout: float = 15.0) -> None:
        self.sessions = sessions
        self.default_timeout = default_timeout
        self._req_id = 0
        self._id_lock = threading.Lock()

    def _next_id(self) -> int:
        with self._id_lock:
            self._req_id += 1
            return self._req_id

    def _headers(self, session: SessionInfo, content_type: Optional[str] = None) -> dict[str, str]:
        hdrs = {
            "Authorization": f"Bearer {session.token}",
            "X-OalgoMind-Token": session.token,
            "Accept": "application/json, */*",
        }
        if content_type:
            hdrs["Content-Type"] = content_type
        return hdrs

    def health(self, timeout: float = 5.0) -> dict[str, Any]:
        session = self.sessions.get_session()
        if session is None:
            raise DisconnectedError(f"No active session ({self.sessions.session_file})")
        url = f"{session.base_url}/health"
        req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
        try:
            with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RpcError(f"HTTP {exc.code}: {body}", status=exc.code) from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise DisconnectedError(str(exc)) from exc

    def rpc(
        self,
        method: str,
        params: Optional[dict[str, Any]] = None,
        timeout: Optional[float] = None,
        _retried: bool = False,
    ) -> dict[str, Any]:
        session = self.sessions.get_session(force_reload=_retried)
        if session is None:
            raise DisconnectedError(
                f"Minecraft not connected (waiting for {self.sessions.session_file})"
            )
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params if isinstance(params, dict) else {},
        }
        body = json.dumps(payload).encode("utf-8")
        url = f"{session.base_url}/rpc"
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers=self._headers(session, "application/json; charset=utf-8"),
        )
        try:
            with _NO_PROXY_OPENER.open(req, timeout=timeout or self.default_timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 401 and not _retried:
                self.sessions.invalidate()
                return self.rpc(method, params, timeout=timeout, _retried=True)
            msg = _extract_error_message(err_body) or f"HTTP {exc.code}"
            raise RpcError(msg, code=exc.code, status=exc.code) from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            if not _retried:
                # Re-check session file once in case MC restarted on a new port.
                prev = session.identity
                self.sessions.invalidate()
                nxt = self.sessions.get_session(force_reload=True)
                if nxt is not None and nxt.identity != prev:
                    return self.rpc(method, params, timeout=timeout, _retried=True)
            raise DisconnectedError(str(exc)) from exc

        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError as exc:
            raise RpcError(f"Invalid JSON from server: {exc}") from exc

        if isinstance(parsed, dict) and "error" in parsed and isinstance(parsed["error"], dict):
            err = parsed["error"]
            raise RpcError(
                str(err.get("message") or "RPC error"),
                code=_safe_int(err.get("code"), -32000),
                status=200,
            )
        if isinstance(parsed, dict) and "result" in parsed:
            res = parsed["result"]
            return res if isinstance(res, dict) else {"value": res}
        return parsed if isinstance(parsed, dict) else {"value": parsed}

    def get_bytes(self, path_and_query: str, timeout: float = 20.0, _retried: bool = False) -> bytes:
        session = self.sessions.get_session(force_reload=_retried)
        if session is None:
            raise DisconnectedError("Minecraft not connected")
        url = f"{session.base_url}{path_and_query}"
        req = urllib.request.Request(url, method="GET", headers=self._headers(session))
        try:
            with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and not _retried:
                self.sessions.invalidate()
                return self.get_bytes(path_and_query, timeout=timeout, _retried=True)
            body = exc.read().decode("utf-8", errors="replace")
            raise RpcError(_extract_error_message(body) or f"HTTP {exc.code}", status=exc.code) from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise DisconnectedError(str(exc)) from exc

    def try_rpc_any(
        self,
        methods: list[str],
        params: Optional[dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> tuple[str, dict[str, Any]]:
        last_err: Optional[Exception] = None
        for method in methods:
            try:
                return method, self.rpc(method, params, timeout=timeout)
            except RpcError as exc:
                if exc.code == -32601 or exc.status == 404 or "not found" in str(exc).lower():
                    last_err = exc
                    continue
                raise
        if last_err is not None:
            raise last_err
        raise RpcError("No methods provided")


def _extract_error_message(raw: str) -> str:
    if not raw:
        return ""
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            if isinstance(parsed.get("error"), dict):
                return str(parsed["error"].get("message") or parsed["error"].get("code") or "")
            if parsed.get("message"):
                return str(parsed["message"])
            if parsed.get("error"):
                return str(parsed["error"])
    except Exception:
        pass
    return sanitize_single_line(raw)[:200]


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _fmt_time(ts_ms: Any = None) -> str:
    if ts_ms is None:
        return dt.datetime.now().strftime("%H:%M:%S")
    try:
        val = float(ts_ms)
        if val > 1e11:
            val /= 1000.0
        return dt.datetime.fromtimestamp(val).strftime("%H:%M:%S")
    except (TypeError, ValueError, OSError):
        return dt.datetime.now().strftime("%H:%M:%S")


def _short_logger(name: str) -> str:
    if not name:
        return "mc"
    parts = name.split(".")
    return parts[-1] if len(parts) > 1 else name


def _format_pos(obj: Any) -> str:
    if isinstance(obj, dict):
        x = obj.get("x")
        y = obj.get("y")
        z = obj.get("z")
        if x is not None and y is not None and z is not None:
            return f"{_safe_float(x):.1f}, {_safe_float(y):.1f}, {_safe_float(z):.1f}"
    if isinstance(obj, (list, tuple)) and len(obj) >= 3:
        return f"{_safe_float(obj[0]):.1f}, {_safe_float(obj[1]):.1f}, {_safe_float(obj[2]):.1f}"
    return "?"


def get_noise_tag(payload: dict[str, Any], data: dict[str, Any]) -> Optional[str]:
    """Return noise tag from server payload or fallback offline-auth classifier."""
    raw_tag = data.get("noiseTag") or payload.get("noiseTag")
    if isinstance(raw_tag, str) and raw_tag.strip():
        return raw_tag.strip()
    topic = str(payload.get("topic") or "").lower()
    lvl = str(data.get("level") or payload.get("severity") or "").upper()
    if lvl in ("FATAL", "OFF"):
        return None
    logger_lower = str(data.get("logger") or "").strip().lower()
    if logger_lower.startswith(("com.oalgocraft", "oalgomind", "oalgocraft")):
        return None
    if topic not in ("log", "error", "errors") and lvl not in ("WARN", "ERROR"):
        return None
    msg = str(data.get("message") or data.get("msg") or "")
    thr = str(data.get("stacktrace") or data.get("throwable") or "")
    hay = f"{msg}\n{thr}" if thr else msg
    for pat in _OFFLINE_AUTH_PATTERNS:
        if pat.search(hay):
            return "offline_auth"
    return None


def _strip_suppressed_prefix(msg: str) -> tuple[str, int]:
    """Strip server-side '[xN suppressed] ' prefix and return (clean_msg, suppressed_count)."""
    m = _SUPPRESSED_PREFIX_RE.match(msg)
    if not m:
        return msg, 0
    return msg[m.end() :], _safe_int(m.group(1), 0)


def normalize_event_signature(topic: str, level: str, logger: str, message: str) -> str:
    """Normalize log/error message into a stable burst-dedupe signature."""
    clean_msg, _ = _strip_suppressed_prefix(sanitize_single_line(message))
    base = clean_msg
    is_warn_or_err = topic in ("error", "errors") or level in ("WARN", "ERROR", "FATAL")
    if is_warn_or_err:
        base = _TS_ISO_RE.sub("<ts>", base)
        base = _TS_TIME_RE.sub("<ts>", base)
        base = _UUID_RE.sub("<uuid>", base)
        base = _BLOCKPOS_RE.sub("BlockPos{*}", base)
        base = _COORDS_RE.sub("(*,*,*)", base)
        base = _THREAD_ID_RE.sub("Thread[#N,", base)
        base = _HEX_RE.sub("<hex>", base)
        base = _DIGITS_RE.sub("#", base)
    base = _WS_RE.sub(" ", base).strip().lower()
    if len(base) > 180:
        base = base[:180]
    return f"{topic}|{level}|{logger.lower()}|{base}"


def _compact_error_text(msg: str, max_len: int = MAX_ERROR_LINE_LEN) -> str:
    line = sanitize_single_line(msg)
    # Trim verbose trailing stack frames when rendering compact 1-line output.
    at_idx = line.find(" | \tat ")
    if at_idx > 24:
        line = line[:at_idx]
    at_idx2 = line.find(" | at ")
    if at_idx2 > 24:
        line = line[:at_idx2]
    line = line.strip()
    if len(line) > max_len:
        line = line[: max_len - 3].rstrip() + "..."
    return line


def format_event_line(
    event_name: str,
    payload: dict[str, Any],
    palette: Palette,
    verbose_audio: bool = False,
    verbose_errors: bool = False,
    burst_count: Optional[int] = None,
    noise_tag: Optional[str] = None,
) -> Optional[str]:
    """Render one SSE MindEvent into a compact color-coded terminal line (or full trace if verbose)."""
    topic = str(payload.get("topic") or event_name or "general").lower()
    severity = str(payload.get("severity") or "INFO").upper()
    ts = _fmt_time(payload.get("ts"))
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    stamp = palette.gray(ts)
    if noise_tag is None:
        noise_tag = get_noise_tag(payload, data)
    noise_prefix = palette.dim(f"[NOISE:{noise_tag}] ") if noise_tag else ""

    if topic == "log":
        lvl = str(data.get("level") or severity).upper()
        logger = _short_logger(str(data.get("logger") or ""))
        raw_msg = str(data.get("message") or data.get("msg") or "")
        clean_msg, prefix_sup = _strip_suppressed_prefix(raw_msg)
        data_sup = _safe_int(data.get("suppressedCount"), 0)
        data_rep = _safe_int(data.get("repeatCount"), 0)
        count = burst_count if burst_count is not None else max(
            1,
            data_rep,
            (data_sup + 1) if data_sup > 0 else 1,
            (prefix_sup + 1) if prefix_sup > 0 else 1,
        )
        throwable = data.get("throwable") or data.get("stacktrace")

        if lvl in ("ERROR", "FATAL"):
            short_lvl = "FAT" if lvl == "FATAL" else "ERR"
            tag_label = f"[{short_lvl} x{count}]" if count > 1 else f"[{short_lvl:<3}  ]"
            tag = palette.bright_red(tag_label)
            compact_body = _compact_error_text(clean_msg)
            if verbose_errors and throwable:
                trace = sanitize_multiline(throwable).strip()
                if trace and trace not in compact_body:
                    return f"{stamp} {tag} {noise_prefix}{palette.gray(logger + ':')} {palette.red(sanitize_single_line(clean_msg))}\n{palette.dim(trace)}"
            if not compact_body and throwable:
                first_line = sanitize_single_line(str(throwable).splitlines()[0] if str(throwable).splitlines() else throwable)
                compact_body = _compact_error_text(first_line)
            return f"{stamp} {tag} {noise_prefix}{palette.gray(logger + ':')} {palette.red(compact_body)}"

        msg = sanitize_single_line(clean_msg)
        cnt_suffix = f" [x{count}]" if count > 1 else ""
        if lvl == "WARN":
            tag = palette.yellow(f"[WRN x{count}]" if count > 1 else "[WARN ]")
            body = msg
        elif lvl == "DEBUG":
            tag = palette.gray("[DEBUG]")
            body = palette.gray(msg + cnt_suffix)
        else:
            tag = palette.dim("[LOG  ]")
            body = msg + cnt_suffix
        return f"{stamp} {tag} {noise_prefix}{palette.gray(logger + ':')} {body}"

    if topic in ("error", "errors"):
        mod_hint = sanitize_single_line(data.get("mod") or data.get("modHint") or data.get("source") or "")
        cls = sanitize_single_line(data.get("exception") or data.get("class") or data.get("error") or "")
        raw_msg = str(data.get("message") or data.get("msg") or json.dumps(data, ensure_ascii=False))
        clean_msg, prefix_sup = _strip_suppressed_prefix(raw_msg)
        data_sup = _safe_int(data.get("suppressedCount"), 0)
        data_cnt = _safe_int(data.get("repeatCount") or data.get("count"), 0)
        count = burst_count if burst_count is not None else max(
            1,
            data_cnt,
            (data_sup + 1) if data_sup > 0 else 1,
            (prefix_sup + 1) if prefix_sup > 0 else 1,
        )
        prefix = f"{mod_hint}: " if mod_hint else ""
        short_lbl = "SHLD" if topic == "errors" else "ERR"
        label = f"[{short_lbl} x{count}]" if count > 1 else f"[{short_lbl:<4} ]"
        body_raw = f"{prefix}{cls + ' ' if cls else ''}{clean_msg}"
        if verbose_errors:
            body = sanitize_single_line(body_raw)
            throwable = data.get("throwable") or data.get("stacktrace")
            line = f"{stamp} {palette.bright_red(label)} {noise_prefix}{palette.red(body)}"
            if throwable:
                return f"{line}\n{palette.dim(sanitize_multiline(throwable).strip())}"
            return line
        return f"{stamp} {palette.bright_red(label)} {noise_prefix}{palette.red(_compact_error_text(body_raw))}"

    if topic == "alert":
        cat = sanitize_single_line(data.get("category") or data.get("kind") or "ALERT")
        msg = sanitize_single_line(data.get("message") or data.get("msg") or data.get("sound") or json.dumps(data))
        return f"{stamp} {palette.alert_red(f' ALERT:{cat} ')} {palette.bright_red(msg)}"

    if topic == "chat":
        direction = str(data.get("direction") or data.get("kind") or "in").upper()
        sender = sanitize_single_line(data.get("sender") or data.get("from") or "")
        text = sanitize_single_line(data.get("message") or data.get("text") or "")
        if direction in ("OUT", "OUTGOING", "SENT"):
            tag = palette.bright_cyan("[CHAT>]")
        elif direction in ("SYS", "SYSTEM"):
            tag = palette.cyan("[SYS  ]")
        else:
            tag = palette.green("[CHAT ]")
        who = f"{palette.bold(sender)}: " if sender else ""
        return f"{stamp} {tag} {who}{text}"

    if topic == "toast":
        title = sanitize_single_line(data.get("title") or "")
        msg = sanitize_single_line(data.get("message") or data.get("description") or data.get("kind") or "")
        content = f"{title} - {msg}".strip(" -")
        return f"{stamp} {palette.magenta('[TOAST]')} {content}"

    if topic == "title":
        kind = str(data.get("kind") or "title").upper()
        text = sanitize_single_line(data.get("text") or data.get("title") or data.get("message") or "")
        if not text:
            sub = sanitize_single_line(data.get("subtitle") or "")
            act = sanitize_single_line(data.get("actionbar") or "")
            text = sub or act
        return f"{stamp} {palette.bright_magenta(f'[{kind[:5]:<5}]')} {text}"

    if topic == "audio":
        cat = str(data.get("category") or "AUDIO").upper()
        if not verbose_audio and cat in ("AMBIENT", "FOOTSTEP", "MUSIC", "UI"):
            return None
        sound_id = sanitize_single_line(data.get("soundId") or data.get("sound") or data.get("id") or "?")
        dist = data.get("distance")
        bearing = data.get("relativeBearingDeg")
        sub = sanitize_single_line(data.get("subtitle") or "")
        meta_parts = []
        if dist is not None:
            meta_parts.append(f"{_safe_float(dist):.1f}m")
        if bearing is not None:
            meta_parts.append(f"{_safe_float(bearing):+.0f}deg")
        meta = f" ({', '.join(meta_parts)})" if meta_parts else ""
        if cat in ("DANGER", "GUNSHOT"):
            tag = palette.bright_red(f"[AUD:{cat[:4]}]")
        elif cat == "HOSTILE":
            tag = palette.bright_yellow("[AUD:HOST]")
        elif cat == "MACHINE":
            tag = palette.blue("[AUD:MACH]")
        else:
            tag = palette.gray(f"[AUD:{cat[:4]}]")
        extra = f" '{sub}'" if sub else ""
        return f"{stamp} {tag} {sound_id}{meta}{extra}"

    if topic == "survival":
        reflex = sanitize_single_line(data.get("reflex") or data.get("action") or data.get("kind") or "reflex")
        msg = sanitize_single_line(data.get("message") or data.get("reason") or "")
        detail = f" {msg}" if msg else ""
        return f"{stamp} {palette.bright_yellow('[SURV ]')} {reflex}{detail}"

    if topic == "task":
        tid = sanitize_single_line(data.get("id") or data.get("taskId") or "?")
        state = sanitize_single_line(data.get("state") or data.get("status") or "")
        tname = sanitize_single_line(data.get("type") or data.get("name") or "")
        msg = sanitize_single_line(data.get("message") or data.get("error") or data.get("progress") or "")
        tag = palette.red("[TASK!]") if state.upper() in ("FAILED", "ERROR") else palette.cyan("[TASK ]")
        parts = [p for p in (tname, tid, state, msg) if p]
        return f"{stamp} {tag} {' | '.join(parts)}"

    if topic == "session":
        ev = sanitize_single_line(data.get("event") or data.get("kind") or data.get("state") or "")
        detail = sanitize_single_line(data.get("world") or data.get("server") or data.get("message") or "")
        text = f"{ev} {detail}".strip()
        return f"{stamp} {palette.bright_green('[SESS ]')} {text}"

    summary = sanitize_single_line(data.get("message") or json.dumps(data, ensure_ascii=False))
    return f"{stamp} {palette.gray(f'[{topic[:5].upper():<5}]')} {summary}"


@dataclasses.dataclass
class _BurstBucket:
    sig: str
    event_name: str
    payload: dict[str, Any]
    noise_tag: Optional[str]
    first_mono: float
    last_mono: float
    count: int
    last_reported_count: int
    last_redraw_mono: float


class BurstCollapser:
    """Thread-safe sliding-window burst collapser for live SSE output and summary reports."""

    def __init__(self, window_s: float = DEFAULT_BURST_WINDOW_S, max_buckets: int = 128) -> None:
        self.window_s = max(0.5, float(window_s))
        self.max_buckets = max(16, int(max_buckets))
        self._lock = threading.Lock()
        self._buckets: dict[str, _BurstBucket] = {}
        self._last_sig: Optional[str] = None
        self.hidden_noise_count = 0

    def _event_weight(self, payload: dict[str, Any]) -> tuple[int, bool]:
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        raw_msg = str(data.get("message") or data.get("msg") or "")
        _, prefix_sup = _strip_suppressed_prefix(raw_msg)
        data_sup = _safe_int(data.get("suppressedCount"), 0)
        is_summary = bool(data.get("isBurstSummary")) or prefix_sup > 0 or data_sup > 0
        if is_summary:
            sup = max(data_sup, prefix_sup)
            return max(0, sup), True
        rep = _safe_int(data.get("repeatCount") or data.get("count"), 1)
        return max(1, rep), False

    def ingest(
        self,
        event_name: str,
        payload: dict[str, Any],
        hide_noise: bool = True,
        now: Optional[float] = None,
    ) -> list[tuple[str, str, str, dict[str, Any], int, Optional[str]]]:
        """Return list of actions: (kind, sig, event_name, payload, count, noise_tag).

        kind is one of: 'print', 'update', 'summary'.
        """
        t = time.monotonic() if now is None else now
        topic = str(payload.get("topic") or event_name or "general").lower()
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        noise_tag = get_noise_tag(payload, data)
        weight, is_summary = self._event_weight(payload)

        with self._lock:
            if hide_noise and noise_tag == "offline_auth":
                self.hidden_noise_count += weight if is_summary else max(1, weight)
                return []

            if topic not in ("log", "error", "errors"):
                actions = self._flush_expired_locked(t)
                self._last_sig = None
                actions.append(("print", "", event_name, payload, 1, noise_tag))
                return actions

            level = str(data.get("level") or payload.get("severity") or "INFO").upper()
            logger = _short_logger(str(data.get("logger") or data.get("modHint") or data.get("mod") or ""))
            msg = str(data.get("message") or data.get("msg") or "")
            sig = normalize_event_signature(topic, level, logger, msg)

            actions: list[tuple[str, str, str, dict[str, Any], int, Optional[str]]] = []
            # Skip redundant duplicate SSE 'error' mirror if identical 'log' ERROR arrived just before.
            if topic == "error":
                # Keep mirroring normalized key aligned with log ERROR by folding via base message.
                log_sig = normalize_event_signature("log", level, logger, msg)
                existing_log = self._buckets.get(log_sig)
                if existing_log is not None and (t - existing_log.last_mono) <= 0.25:
                    return []

            # Flush previous active burst immediately when a different signature arrives.
            if self._last_sig is not None and self._last_sig != sig:
                prev = self._buckets.get(self._last_sig)
                if prev is not None and prev.count > prev.last_reported_count:
                    actions.append(("summary", prev.sig, prev.event_name, prev.payload, prev.count, prev.noise_tag))
                    prev.last_reported_count = prev.count

            actions.extend(self._flush_expired_locked(t, keep_sig=sig))

            bucket = self._buckets.get(sig)
            if bucket is not None and (t - bucket.first_mono) <= self.window_s:
                bucket.count += weight
                bucket.last_mono = t
                if is_summary and not (data.get("isBurstSummary")):
                    bucket.payload = payload
                elif not is_summary:
                    bucket.payload = payload
                # If this is the active tail line on an interactive terminal, throttle in-place updates.
                if self._last_sig == sig and (is_summary or (t - bucket.last_redraw_mono) >= 0.1 or bucket.count in (2, 5, 10, 25, 50, 100)):
                    bucket.last_redraw_mono = t
                    bucket.last_reported_count = bucket.count
                    actions.append(("update", sig, bucket.event_name, bucket.payload, bucket.count, bucket.noise_tag))
                self._last_sig = sig
                return actions

            if bucket is not None:
                if bucket.count > bucket.last_reported_count:
                    actions.append(("summary", bucket.sig, bucket.event_name, bucket.payload, bucket.count, bucket.noise_tag))
                del self._buckets[sig]

            if len(self._buckets) >= self.max_buckets:
                oldest_key = min(self._buckets, key=lambda k: self._buckets[k].last_mono)
                oldest = self._buckets.pop(oldest_key)
                if oldest.count > oldest.last_reported_count:
                    actions.append(("summary", oldest.sig, oldest.event_name, oldest.payload, oldest.count, oldest.noise_tag))

            initial_count = (weight + 1) if is_summary else max(1, weight)
            self._buckets[sig] = _BurstBucket(
                sig=sig,
                event_name=event_name,
                payload=payload,
                noise_tag=noise_tag,
                first_mono=t,
                last_mono=t,
                count=initial_count,
                last_reported_count=initial_count,
                last_redraw_mono=t,
            )
            self._last_sig = sig
            actions.append(("print", sig, event_name, payload, initial_count, noise_tag))
            return actions

    def flush_expired(self, now: Optional[float] = None) -> list[tuple[str, str, str, dict[str, Any], int, Optional[str]]]:
        t = time.monotonic() if now is None else now
        with self._lock:
            return self._flush_expired_locked(t)

    def flush_all(self) -> list[tuple[str, str, str, dict[str, Any], int, Optional[str]]]:
        with self._lock:
            actions: list[tuple[str, str, str, dict[str, Any], int, Optional[str]]] = []
            for b in self._buckets.values():
                if b.count > b.last_reported_count:
                    actions.append(("summary", b.sig, b.event_name, b.payload, b.count, b.noise_tag))
                    b.last_reported_count = b.count
            self._buckets.clear()
            self._last_sig = None
            return actions

    def _flush_expired_locked(
        self,
        now: float,
        keep_sig: Optional[str] = None,
    ) -> list[tuple[str, str, str, dict[str, Any], int, Optional[str]]]:
        actions: list[tuple[str, str, str, dict[str, Any], int, Optional[str]]] = []
        expired = [k for k, b in self._buckets.items() if k != keep_sig and (now - b.first_mono) > self.window_s]
        for k in expired:
            b = self._buckets.pop(k)
            if b.count > b.last_reported_count:
                actions.append(("summary", b.sig, b.event_name, b.payload, b.count, b.noise_tag))
            if self._last_sig == k:
                self._last_sig = None
        return actions


def collapse_entry_list(
    entries: list[dict[str, Any]],
    topic: str = "log",
    hide_noise: bool = True,
) -> tuple[list[tuple[dict[str, Any], int, Optional[str]]], int]:
    """Collapse repeated entries from RPC lists (logs.recent / errors.recent) preserving order."""
    groups: dict[str, list[Any]] = {}
    order: list[str] = []
    hidden_noise = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        payload = {"topic": topic, "ts": entry.get("ts"), "severity": entry.get("level", "INFO"), "data": entry}
        ntag = get_noise_tag(payload, entry)
        raw_msg = str(entry.get("message") or entry.get("msg") or "")
        _, prefix_sup = _strip_suppressed_prefix(raw_msg)
        data_sup = _safe_int(entry.get("suppressedCount"), 0)
        is_summary = bool(entry.get("isBurstSummary")) or prefix_sup > 0 or data_sup > 0
        weight = max(data_sup, prefix_sup) if is_summary else max(1, _safe_int(entry.get("repeatCount") or entry.get("count"), 1))
        if hide_noise and ntag == "offline_auth":
            hidden_noise += max(1, weight)
            continue
        lvl = str(entry.get("level") or "ERROR").upper()
        logger = _short_logger(str(entry.get("logger") or entry.get("modHint") or entry.get("mod") or ""))
        sig = normalize_event_signature(topic, lvl, logger, raw_msg)
        if sig in groups:
            groups[sig][1] += weight
            if not is_summary:
                groups[sig][0] = entry
        else:
            init_cnt = (weight + 1) if is_summary else max(1, weight)
            groups[sig] = [entry, init_cnt, ntag]
            order.append(sig)
    return [(groups[s][0], groups[s][1], groups[s][2]) for s in order], hidden_noise


class ConsoleTerminal:
    """Thread-safe terminal output with flicker-free event insertion above the prompt."""

    def __init__(self, palette: Palette, prompt: str = "oalgomind> ", log_file: Optional[Path] = None) -> None:
        self.palette = palette
        self.prompt = prompt
        self._lock = threading.RLock()
        self._interactive_vt = bool(
            os.name == "nt"
            and msvcrt is not None
            and sys.stdin is not None
            and sys.stdin.isatty()
            and sys.stdout is not None
            and sys.stdout.isatty()
            and palette.enabled
        )
        self._prompt_active = False
        self._buf: list[str] = []
        self._cursor = 0
        self._history: list[str] = []
        self._hist_idx = 0
        self._last_burst_sig: Optional[str] = None
        self._log_fh = None
        if log_file is not None:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            self._log_fh = log_file.open("a", encoding="utf-8", errors="replace")

    def close(self) -> None:
        with self._lock:
            if self._log_fh is not None:
                try:
                    self._log_fh.close()
                except Exception:
                    pass
                self._log_fh = None

    def _tee_log(self, text: str) -> None:
        if self._log_fh is None:
            return
        try:
            self._log_fh.write(strip_ansi(text) + "\n")
            self._log_fh.flush()
        except Exception:
            pass

    def print_line(self, text: str, burst_sig: Optional[str] = None) -> None:
        with self._lock:
            self._last_burst_sig = burst_sig if (burst_sig and "\n" not in text) else None
            self._tee_log(text)
            if self._prompt_active and self._interactive_vt:
                safe_write(sys.stdout, "\r\x1b[2K" + text + "\n")
                self._redraw_locked()
            elif self._prompt_active and sys.stdout.isatty():
                safe_write(sys.stdout, "\r" + " " * 120 + "\r" + text + "\n")
                safe_write(sys.stdout, self.prompt + "".join(self._buf))
            else:
                safe_write(sys.stdout, text + "\n")

    def update_last_burst_line(self, burst_sig: str, text: str) -> bool:
        """Overwrite the immediately preceding burst line in-place on interactive VT terminals."""
        with self._lock:
            if not self._interactive_vt or self._last_burst_sig != burst_sig or "\n" in text:
                return False
            if self._prompt_active:
                safe_write(sys.stdout, "\r\x1b[2K\x1b[1A\r\x1b[2K" + text + "\n")
                self._redraw_locked()
            else:
                safe_write(sys.stdout, "\x1b[1A\r\x1b[2K" + text + "\n")
            return True

    def print_block(self, text: str) -> None:
        for line in sanitize_multiline(text).splitlines():
            self.print_line(line)

    def _redraw_locked(self) -> None:
        if not self._prompt_active:
            return
        buf_str = "".join(self._buf)
        rendered = self.palette.bright_cyan(self.prompt) + buf_str
        back = len(self._buf) - self._cursor
        tail = f"\x1b[{back}D" if back > 0 else ""
        safe_write(sys.stdout, "\r\x1b[2K" + rendered + tail)

    def read_command_line(self, stop_event: threading.Event) -> Optional[str]:
        """Read one line interactively without blocking SSE rendering."""
        if not self._interactive_vt:
            with self._lock:
                self._prompt_active = True
                if sys.stdin.isatty():
                    safe_write(sys.stdout, self.palette.bright_cyan(self.prompt))
            try:
                line = sys.stdin.readline()
                if line == "":
                    return None
                return line.rstrip("\r\n")
            except (KeyboardInterrupt, EOFError):
                return None
            finally:
                with self._lock:
                    self._prompt_active = False

        with self._lock:
            self._buf = []
            self._cursor = 0
            self._hist_idx = len(self._history)
            self._prompt_active = True
            self._redraw_locked()

        last_ctrl_c = 0.0
        try:
            while not stop_event.is_set():
                if not msvcrt.kbhit():  # type: ignore[union-attr]
                    time.sleep(0.02)
                    continue
                ch = msvcrt.getwch()  # type: ignore[union-attr]
                if ch in ("\x00", "\xe0"):
                    code = msvcrt.getwch()  # type: ignore[union-attr]
                    self._handle_special_key(code)
                    continue

                if ch in ("\r", "\n"):
                    with self._lock:
                        line = "".join(self._buf)
                        self._prompt_active = False
                        safe_write(sys.stdout, "\r\n")
                        if line.strip() and (not self._history or self._history[-1] != line):
                            self._history.append(line)
                            if len(self._history) > 500:
                                self._history = self._history[-500:]
                        return line

                if ch == "\x03":  # Ctrl-C
                    now = time.monotonic()
                    with self._lock:
                        if self._buf:
                            self._buf = []
                            self._cursor = 0
                            self._redraw_locked()
                            last_ctrl_c = now
                            continue
                        if now - last_ctrl_c < 2.0:
                            self._prompt_active = False
                            safe_write(sys.stdout, "\r\n")
                            return None
                        last_ctrl_c = now
                    self.print_line(self.palette.gray("(Press Ctrl-C again or type 'quit' to exit)"))
                    continue

                if ch == "\x04":  # Ctrl-D
                    with self._lock:
                        if not self._buf:
                            self._prompt_active = False
                            safe_write(sys.stdout, "\r\n")
                            return None
                    continue

                if ch == "\x08":  # Backspace
                    with self._lock:
                        if self._cursor > 0:
                            del self._buf[self._cursor - 1]
                            self._cursor -= 1
                            self._redraw_locked()
                    continue

                if ch == "\t":  # Tab completion
                    self._handle_tab_complete()
                    continue

                if ch == "\x0c":  # Ctrl-L clear screen
                    with self._lock:
                        safe_write(sys.stdout, "\x1b[2J\x1b[H")
                        self._redraw_locked()
                    continue

                if ch == "\x15":  # Ctrl-U clear line
                    with self._lock:
                        self._buf = []
                        self._cursor = 0
                        self._redraw_locked()
                    continue

                if ch == "\x0b":  # Ctrl-K kill to end
                    with self._lock:
                        del self._buf[self._cursor :]
                        self._redraw_locked()
                    continue

                if ch == "\x01":  # Ctrl-A home
                    with self._lock:
                        self._cursor = 0
                        self._redraw_locked()
                    continue

                if ch == "\x05":  # Ctrl-E end
                    with self._lock:
                        self._cursor = len(self._buf)
                        self._redraw_locked()
                    continue

                if ch == "\x1b":  # Escape clears current line
                    with self._lock:
                        self._buf = []
                        self._cursor = 0
                        self._redraw_locked()
                    continue

                if ord(ch) >= 32:
                    with self._lock:
                        self._buf.insert(self._cursor, ch)
                        self._cursor += 1
                        self._redraw_locked()
        finally:
            with self._lock:
                self._prompt_active = False
        return None

    def _handle_special_key(self, code: str) -> None:
        with self._lock:
            if code == "K":  # Left
                if self._cursor > 0:
                    self._cursor -= 1
            elif code == "M":  # Right
                if self._cursor < len(self._buf):
                    self._cursor += 1
            elif code == "G":  # Home
                self._cursor = 0
            elif code == "O":  # End
                self._cursor = len(self._buf)
            elif code == "S":  # Delete
                if self._cursor < len(self._buf):
                    del self._buf[self._cursor]
            elif code == "H":  # Up history
                if self._history and self._hist_idx > 0:
                    self._hist_idx -= 1
                    self._buf = list(self._history[self._hist_idx])
                    self._cursor = len(self._buf)
            elif code == "P":  # Down history
                if self._hist_idx < len(self._history) - 1:
                    self._hist_idx += 1
                    self._buf = list(self._history[self._hist_idx])
                    self._cursor = len(self._buf)
                else:
                    self._hist_idx = len(self._history)
                    self._buf = []
                    self._cursor = 0
            self._redraw_locked()

    def _handle_tab_complete(self) -> None:
        with self._lock:
            prefix = "".join(self._buf[: self._cursor])
            if " " in prefix or prefix.startswith("/"):
                return
            matches = [cmd for cmd in KNOWN_COMMANDS if cmd.startswith(prefix.lower())]
            if len(matches) == 1:
                completed = matches[0] + " "
                rest = self._buf[self._cursor :]
                self._buf = list(completed) + rest
                self._cursor = len(completed)
                self._redraw_locked()
            elif len(matches) > 1:
                common = os.path.commonprefix(matches)
                if len(common) > len(prefix):
                    rest = self._buf[self._cursor :]
                    self._buf = list(common) + rest
                    self._cursor = len(common)
                    self._redraw_locked()
                else:
                    self._tee_log(" ".join(matches))
                    safe_write(sys.stdout, "\r\x1b[2K" + self.palette.gray("  ".join(matches)) + "\n")
                    self._redraw_locked()


class SseListenerThread(threading.Thread):
    """Persistent auto-reconnecting SSE event stream reader with burst dedupe & noise filter."""

    def __init__(
        self,
        sessions: SessionManager,
        terminal: ConsoleTerminal,
        palette: Palette,
        stop_event: threading.Event,
        topics: str = DEFAULT_TOPICS,
        verbose_audio: bool = False,
        verbose_errors: bool = False,
        show_noise: bool = False,
        burst_window_s: float = DEFAULT_BURST_WINDOW_S,
        replay_from_seq: Optional[int] = None,
    ) -> None:
        super().__init__(name="oalgomind-sse", daemon=True)
        self.sessions = sessions
        self.terminal = terminal
        self.palette = palette
        self.stop_event = stop_event
        self.topics_lock = threading.Lock()
        self.topics = topics
        self.muted = False
        self.verbose_audio = verbose_audio
        self.verbose_errors = verbose_errors
        self.show_noise = show_noise
        self.collapser = BurstCollapser(window_s=burst_window_s)
        self._flusher_stop = threading.Event()
        self._flusher_thread: Optional[threading.Thread] = None
        self._last_seq = replay_from_seq if replay_from_seq is not None else 0
        self._has_connected_once = replay_from_seq is not None
        self._last_identity: Optional[tuple[str, int, int, str]] = None
        self._active_conn: Optional[http.client.HTTPConnection] = None
        self._conn_lock = threading.Lock()
        self._reconnect_evt = threading.Event()
        self.connected = False

    def _start_flusher(self) -> None:
        if self._flusher_thread is not None:
            return
        self._flusher_stop.clear()

        def _loop() -> None:
            while not self._flusher_stop.wait(timeout=1.0):
                if self.stop_event.is_set():
                    break
                if not self.muted:
                    self._emit_actions(self.collapser.flush_expired())

        t = threading.Thread(target=_loop, name="oalgomind-sse-flush", daemon=True)
        t.start()
        self._flusher_thread = t

    def _emit_actions(
        self,
        actions: list[tuple[str, str, str, dict[str, Any], int, Optional[str]]],
    ) -> None:
        for kind, sig, ev_name, payload, count, noise_tag in actions:
            formatted = format_event_line(
                ev_name,
                payload,
                self.palette,
                verbose_audio=self.verbose_audio,
                verbose_errors=self.verbose_errors,
                burst_count=count,
                noise_tag=noise_tag,
            )
            if not formatted:
                continue
            if kind == "update" and self.terminal.update_last_burst_line(sig, formatted):
                continue
            self.terminal.print_line(formatted, burst_sig=sig if kind == "print" else None)

    def set_topics(self, topics: str) -> None:
        with self.topics_lock:
            self.topics = topics
        self.force_reconnect()

    def get_topics(self) -> str:
        with self.topics_lock:
            return self.topics

    def force_reconnect(self) -> None:
        self._reconnect_evt.set()
        self._abort_conn()

    def shutdown(self) -> None:
        self.stop_event.set()
        self._flusher_stop.set()
        self._reconnect_evt.set()
        self._abort_conn()
        if not self.muted:
            self._emit_actions(self.collapser.flush_all())

    def _abort_conn(self) -> None:
        with self._conn_lock:
            conn = self._active_conn
            self._active_conn = None
        if conn is not None:
            sock = getattr(conn, "sock", None)
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass
            try:
                conn.close()
            except Exception:
                pass

    def _wait_backoff(self, seconds: float) -> None:
        self._reconnect_evt.wait(timeout=seconds)
        self._reconnect_evt.clear()

    def run(self) -> None:
        backoff = 0.5
        announced_wait = False
        self._start_flusher()

        while not self.stop_event.is_set():
            session = self.sessions.get_session(force_reload=True)
            if session is None:
                self.connected = False
                if not announced_wait:
                    self.terminal.print_line(
                        self.palette.yellow(
                            f"[CONN ] Waiting for Minecraft session ({self.sessions.session_file})..."
                        )
                    )
                    announced_wait = True
                self._wait_backoff(1.5)
                continue

            if self._last_identity is not None and session.identity != self._last_identity:
                self._last_seq = 0
                self._has_connected_once = False
                self.terminal.print_line(
                    self.palette.bright_green(
                        f"[CONN ] New Minecraft session detected (pid={session.pid}, port={session.http_port})"
                    )
                )
            self._last_identity = session.identity

            parsed = urllib.parse.urlparse(session.base_url)
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or (443 if parsed.scheme == "https" else 80)

            with self.topics_lock:
                topics = self.topics
            query_params: dict[str, str] = {"topics": topics}
            if self._has_connected_once and self._last_seq > 0:
                query_params["since"] = str(self._last_seq)
            qs = urllib.parse.urlencode(query_params)
            path = f"/events?{qs}"

            headers = {
                "Authorization": f"Bearer {session.token}",
                "X-OalgoMind-Token": session.token,
                "Accept": "text/event-stream",
                "Cache-Control": "no-cache",
            }
            if self._has_connected_once and self._last_seq > 0:
                headers["Last-Event-ID"] = str(self._last_seq)

            conn: Optional[http.client.HTTPConnection] = None
            try:
                if parsed.scheme == "https":
                    conn = http.client.HTTPSConnection(host, port, timeout=30.0)
                else:
                    conn = http.client.HTTPConnection(host, port, timeout=30.0)
                with self._conn_lock:
                    self._active_conn = conn
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()

                if resp.status == 401:
                    self.connected = False
                    self.sessions.invalidate()
                    self.terminal.print_line(
                        self.palette.yellow("[CONN ] Auth token rotated (401); refreshing session...")
                    )
                    self._wait_backoff(0.8)
                    continue

                if resp.status != 200:
                    self.connected = False
                    self.terminal.print_line(
                        self.palette.yellow(f"[CONN ] SSE endpoint returned HTTP {resp.status}; retrying...")
                    )
                    self._wait_backoff(backoff)
                    backoff = min(backoff * 1.5, 3.0)
                    continue

                self.connected = True
                self._has_connected_once = True
                announced_wait = False
                backoff = 0.5
                self.terminal.print_line(
                    self.palette.bright_green(
                        f"[CONN ] Live stream connected: {session.base_url} "
                        f"(MC {session.mc_version}, pid={session.pid}, topics={topics})"
                    )
                )

                self._consume_stream(resp)
            except Exception as exc:
                if self.stop_event.is_set():
                    break
                if self._reconnect_evt.is_set():
                    self._reconnect_evt.clear()
                    continue
                if self.connected:
                    self.terminal.print_line(
                        self.palette.yellow(f"[CONN ] Stream disconnected ({sanitize_single_line(exc)}); reconnecting...")
                    )
                    self.connected = False
                    announced_wait = True
                elif not announced_wait:
                    self.terminal.print_line(
                        self.palette.yellow(f"[CONN ] Waiting for OalgoMind at {session.base_url}...")
                    )
                    announced_wait = True
                self._wait_backoff(backoff)
                backoff = min(backoff * 1.5, 3.0)
            finally:
                self._abort_conn()
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def _consume_stream(self, resp: http.client.HTTPResponse) -> None:
        ev_id: Optional[str] = None
        ev_name = "message"
        data_lines: list[str] = []

        while not self.stop_event.is_set() and not self._reconnect_evt.is_set():
            raw = resp.readline()
            if not raw:
                return
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line == "":
                if data_lines:
                    raw_data = "\n".join(data_lines)
                    self._dispatch_event(ev_id, ev_name, raw_data)
                ev_id = None
                ev_name = "message"
                data_lines = []
                continue
            if line.startswith(":"):
                continue
            if line.startswith("id:"):
                ev_id = line[3:].strip()
            elif line.startswith("event:"):
                ev_name = line[6:].strip() or "message"
            elif line.startswith("data:"):
                piece = line[5:]
                if piece.startswith(" "):
                    piece = piece[1:]
                data_lines.append(piece)

    def _dispatch_event(self, ev_id: Optional[str], ev_name: str, raw_data: str) -> None:
        if ev_id:
            seq = _safe_int(ev_id, -1)
            if seq > self._last_seq:
                self._last_seq = seq
        try:
            payload = json.loads(raw_data)
            if not isinstance(payload, dict):
                payload = {"topic": ev_name, "data": {"message": raw_data}}
        except json.JSONDecodeError:
            payload = {"topic": ev_name, "data": {"message": raw_data}}

        pseq = _safe_int(payload.get("seq"), -1)
        if pseq > self._last_seq:
            self._last_seq = pseq

        if self.muted:
            return
        actions = self.collapser.ingest(ev_name, payload, hide_noise=not self.show_noise)
        self._emit_actions(actions)


class ConsoleApp:
    """Interactive & scripted command dispatcher for OalgoMind."""

    def __init__(
        self,
        sessions: SessionManager,
        http: OalgoMindHttp,
        terminal: ConsoleTerminal,
        palette: Palette,
        sse: Optional[SseListenerThread] = None,
        json_mode: bool = False,
        no_open_browser: bool = False,
        snap_dir: Optional[Path] = None,
        verbose_errors: bool = False,
        show_noise: bool = False,
    ) -> None:
        self.sessions = sessions
        self.http = http
        self.terminal = terminal
        self.palette = palette
        self.sse = sse
        self.json_mode = json_mode
        self.no_open_browser = no_open_browser
        self.snap_dir = snap_dir or (Path.cwd() / "snapshots")
        self.verbose_errors = verbose_errors
        self.show_noise = show_noise
        self.should_quit = False

    def _emit_json(self, obj: Any) -> None:
        self.terminal.print_block(json.dumps(obj, indent=2, ensure_ascii=False))

    def _out(self, text: str) -> None:
        self.terminal.print_block(text)

    def _err(self, text: str) -> None:
        self.terminal.print_line(self.palette.bright_red(f"ERROR: {text}"))

    def execute_line(self, raw_line: str) -> int:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            return 0

        if line.startswith("/"):
            return self._cmd_mc_slash(line[1:])

        try:
            tokens = shlex.split(line)
        except ValueError:
            tokens = line.split()
        if not tokens:
            return 0

        cmd = tokens[0].lower()
        rest_str = line[len(tokens[0]) :].strip()
        args = tokens[1:]

        handlers: dict[str, Callable[[list[str], str], int]] = {
            "quit": self._cmd_quit,
            "exit": self._cmd_quit,
            "q": self._cmd_quit,
            "help": self._cmd_help,
            "?": self._cmd_help,
            "clear": self._cmd_clear,
            "cls": self._cmd_clear,
            "sleep": self._cmd_sleep,
            "reconnect": self._cmd_reconnect,
            "filter": self._cmd_filter,
            "health": self._cmd_health,
            "say": self._cmd_say,
            "chat": self._cmd_say,
            "rpc": self._cmd_rpc,
            "methods": self._cmd_methods,
            "status": self._cmd_status,
            "vitals": self._cmd_vitals,
            "inv": self._cmd_inv,
            "ui": self._cmd_ui,
            "click": self._cmd_click,
            "type": self._cmd_type,
            "key": self._cmd_key,
            "slot": self._cmd_slot,
            "scan": self._cmd_scan,
            "entities": self._cmd_entities,
            "hazards": self._cmd_hazards,
            "audio": self._cmd_audio,
            "logs": self._cmd_logs,
            "errors": self._cmd_errors,
            "noise": self._cmd_noise,
            "chatlog": self._cmd_chatlog,
            "toasts": self._cmd_toasts,
            "hud": self._cmd_hud,
            "ray": self._cmd_ray,
            "goto": self._cmd_goto,
            "mine": self._cmd_mine,
            "look": self._cmd_look,
            "stop": self._cmd_stop,
            "snap": self._cmd_snap,
            "pano": self._cmd_pano,
            "know": self._cmd_know,
            "recipe": self._cmd_recipe,
            "play": self._cmd_play,
            "survival": self._cmd_survival,
            "world": self._cmd_world,
            "disconnect": self._cmd_disconnect,
            "factories": self._cmd_factories,
            "tasks": self._cmd_tasks,
            "cancel": self._cmd_cancel,
            "web": self._cmd_web,
        }

        handler = handlers.get(cmd)
        if handler is None:
            self._err(f"Unknown command '{cmd}'. Type 'help' for commands or prefix with '/' for Minecraft commands.")
            return 1

        try:
            return handler(args, rest_str)
        except DisconnectedError as exc:
            self._err(f"Disconnected: {exc}")
            return 2
        except RpcError as exc:
            self._err(f"RPC failed ({exc.code}): {exc}")
            return 1
        except Exception as exc:
            self._err(f"{type(exc).__name__}: {exc}")
            return 1

    def _cmd_quit(self, args: list[str], rest: str) -> int:
        self.should_quit = True
        return 0

    def _cmd_clear(self, args: list[str], rest: str) -> int:
        safe_write(sys.stdout, "\x1b[2J\x1b[H")
        return 0

    def _cmd_sleep(self, args: list[str], rest: str) -> int:
        if not args:
            self._err("Usage: sleep <seconds>")
            return 1
        secs = max(0.0, _safe_float(args[0], 0.0))
        time.sleep(secs)
        return 0

    def _cmd_reconnect(self, args: list[str], rest: str) -> int:
        self.sessions.invalidate()
        sess = self.sessions.get_session(force_reload=True)
        if self.sse is not None:
            self.sse.force_reconnect()
        if sess is None:
            self._out(self.palette.yellow(f"No session file found at {self.sessions.session_file}"))
            return 2
        self._out(self.palette.green(f"Refreshed session: {sess.base_url} (pid={sess.pid}, MC {sess.mc_version})"))
        return 0

    def _cmd_filter(self, args: list[str], rest: str) -> int:
        if self.sse is None:
            self._out("Live SSE stream is not active in this mode.")
            return 0
        if not args:
            state = "MUTED" if self.sse.muted else "LIVE"
            noise_state = "ON" if self.show_noise else "OFF"
            hidden = self.sse.collapser.hidden_noise_count
            self._out(
                f"SSE: {state} | topics={self.sse.get_topics()} | verbose_audio={self.sse.verbose_audio} "
                f"| verbose_errors={self.verbose_errors} | noise={noise_state} (hidden={hidden})"
            )
            return 0
        sub = args[0].lower()
        if sub == "mute":
            self.sse.muted = True
            self._out("SSE output muted.")
        elif sub == "unmute":
            self.sse.muted = False
            self._out("SSE output unmuted.")
        elif sub == "all":
            self.sse.muted = False
            self.sse.set_topics(DEFAULT_TOPICS)
            self._out(f"SSE topics reset to: {DEFAULT_TOPICS}")
        elif sub == "audio":
            if len(args) > 1 and args[1].lower() in ("all", "verbose", "on"):
                self.sse.verbose_audio = True
            elif len(args) > 1 and args[1].lower() in ("quiet", "off"):
                self.sse.verbose_audio = False
            else:
                self.sse.verbose_audio = not self.sse.verbose_audio
            self._out(f"verbose_audio = {self.sse.verbose_audio}")
        else:
            self.sse.muted = False
            self.sse.set_topics(",".join(a.strip() for a in args if a.strip()))
            self._out(f"SSE topics set to: {self.sse.get_topics()}")
        return 0

    def _cmd_health(self, args: list[str], rest: str) -> int:
        res = self.http.health()
        if self.json_mode:
            self._emit_json(res)
            return 0
        up_s = _safe_float(res.get("uptimeMs"), 0.0) / 1000.0
        self._out(
            f"{self.palette.bright_green('OK')} mod={res.get('mod')} v{res.get('version')} "
            f"pid={res.get('pid')} uptime={up_s:.1f}s rpcCount={res.get('rpcCount')}"
        )
        return 0

    def _cmd_mc_slash(self, mc_cmd: str) -> int:
        mc_cmd = mc_cmd.strip()
        if not mc_cmd:
            return 0
        res = self.http.rpc("world.command", {"command": mc_cmd})
        if self.json_mode:
            self._emit_json(res)
            return 0
        ok = res.get("ok", True)
        msg = res.get("message") or res.get("output") or (f"Executed /{mc_cmd}" if ok else "Failed")
        self._out(f"{self.palette.green('/')}{mc_cmd} -> {sanitize_single_line(msg)}")
        return 0 if ok else 1

    def _cmd_say(self, args: list[str], rest: str) -> int:
        if not rest:
            self._err("Usage: say <message>")
            return 1
        res = self.http.rpc("chat.send", {"message": rest})
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"{self.palette.bright_cyan('[SENT]')} {rest}")
        return 0 if res.get("ok", True) else 1

    def _cmd_rpc(self, args: list[str], rest: str) -> int:
        if not args:
            self._err("Usage: rpc <method> [json_params]")
            return 1
        method = args[0]
        raw_params = rest[len(args[0]) :].strip()
        params: dict[str, Any] = {}
        if raw_params:
            try:
                parsed = json.loads(raw_params)
            except json.JSONDecodeError as exc:
                self._err(f"Invalid JSON params: {exc}")
                return 1
            if not isinstance(parsed, dict):
                self._err("RPC params must be a JSON object {...}")
                return 1
            params = parsed
        res = self.http.rpc(method, params)
        self._emit_json(res)
        return 0

    def _cmd_methods(self, args: list[str], rest: str) -> int:
        filt = args[0].lower() if args else ""
        res = self.http.rpc("rpc.methods", {})
        methods = res.get("methods") if isinstance(res.get("methods"), list) else []
        if filt:
            methods = [m for m in methods if filt in str(m).lower()]
        if self.json_mode:
            self._emit_json({"count": len(methods), "methods": methods})
            return 0
        self._out(f"{self.palette.bold(f'RPC Methods ({len(methods)}):')}")
        for i in range(0, len(methods), 4):
            self._out("  " + "  ".join(f"{m:<22}" for m in methods[i : i + 4]))
        return 0

    def _cmd_status(self, args: list[str], rest: str) -> int:
        sess = self.sessions.get_session()
        health = self.http.health()
        world_data: dict[str, Any] = {}
        vitals_data: dict[str, Any] = {}
        state_data: dict[str, Any] = {}
        try:
            state_data = self.http.rpc("state.snapshot", {"includeInventory": False})
        except RpcError:
            pass
        if not state_data:
            try:
                world_data = self.http.rpc("world.status", {})
            except RpcError:
                pass
            try:
                vitals_data = self.http.rpc("player.vitals", {})
            except RpcError:
                pass
        if self.json_mode:
            self._emit_json(
                {
                    "session": {
                        "baseUrl": sess.base_url if sess else None,
                        "pid": sess.pid if sess else None,
                        "mcVersion": sess.mc_version if sess else None,
                    },
                    "health": health,
                    "state": state_data or None,
                    "world": world_data or None,
                    "vitals": vitals_data or None,
                }
            )
            return 0

        p_obj = state_data.get("player") if isinstance(state_data.get("player"), dict) else vitals_data
        w_obj = state_data.get("world") if isinstance(state_data.get("world"), dict) else world_data
        perf = state_data.get("perf") if isinstance(state_data.get("perf"), dict) else {}
        ui = state_data.get("ui") if isinstance(state_data.get("ui"), dict) else {}

        up_s = _safe_float(health.get("uptimeMs"), 0.0) / 1000.0
        lines = [
            f"{self.palette.bold('=== OalgoMind Status ===')}  "
            f"{self.palette.bright_green('ONLINE')}  "
            f"pid={health.get('pid')}  uptime={up_s:.0f}s  rpcs={health.get('rpcCount')}"
        ]
        if sess:
            lines.append(f"  Bridge : {sess.base_url}  (MC {sess.mc_version} / mod {sess.mod_version})")
        if w_obj:
            w_state = w_obj.get("state") or w_obj.get("status") or "?"
            w_name = w_obj.get("worldName") or w_obj.get("world") or w_obj.get("server") or ""
            dim = w_obj.get("dimension") or "?"
            lines.append(f"  World  : {w_state} {w_name} | dim={dim} | dayTime={w_obj.get('dayTime', '?')}")
        if p_obj:
            hp = p_obj.get("health", "?")
            max_hp = p_obj.get("maxHealth", 20)
            food = p_obj.get("foodLevel", p_obj.get("food", "?"))
            gm = p_obj.get("gameMode", "?")
            pos = _format_pos(p_obj.get("pos") or p_obj)
            lines.append(f"  Player : HP {hp}/{max_hp} | Food {food}/20 | Air {p_obj.get('airSupply', '?')} | {gm} @ ({pos})")
        if perf:
            tps = perf.get("tps", "?")
            fps = perf.get("fps", "?")
            heap_u = perf.get("heapUsedMb", "?")
            heap_m = perf.get("heapMaxMb", "?")
            lines.append(f"  Perf   : FPS {fps} | TPS {tps} | Heap {heap_u}/{heap_m} MB")
        if ui:
            scr = ui.get("screenClass") or ui.get("screen") or "none"
            lines.append(f"  UI     : {scr} {sanitize_single_line(ui.get('title') or '')}")
        self._out("\n".join(lines))
        return 0

    def _cmd_vitals(self, args: list[str], rest: str) -> int:
        res = self.http.rpc("player.vitals", {})
        if self.json_mode:
            self._emit_json(res)
            return 0
        pos = _format_pos(res.get("pos") or res)
        hp = res.get("health", "?")
        max_hp = res.get("maxHealth", 20)
        lines = [
            f"{self.palette.bold('Player Vitals')}",
            f"  Pos      : ({pos})  yaw={_safe_float(res.get('yaw')):.1f}  pitch={_safe_float(res.get('pitch')):.1f}",
            f"  Health   : {hp}/{max_hp} (absorption={res.get('absorption', 0)})",
            f"  Food     : {res.get('foodLevel', res.get('food', '?'))}/20 (sat={res.get('saturation', '?')})",
            f"  Air / XP : air={res.get('airSupply', '?')}/{res.get('maxAir', 300)} | lvl={res.get('xpLevel', 0)}",
            f"  Mode     : {res.get('gameMode', '?')} | onGround={res.get('onGround', '?')} "
            f"| inWater={res.get('inWater', False)} | inLava={res.get('inLava', False)}",
        ]
        effects = res.get("effects")
        if isinstance(effects, list) and effects:
            eff_str = ", ".join(
                f"{e.get('id', e)}({e.get('amplifier', 0)}, {e.get('duration', 0)}t)"
                if isinstance(e, dict)
                else str(e)
                for e in effects
            )
            lines.append(f"  Effects  : {eff_str}")
        self._out("\n".join(lines))
        return 0

    def _cmd_inv(self, args: list[str], rest: str) -> int:
        res = self.http.rpc("player.inventory", {})
        if self.json_mode:
            self._emit_json(res)
            return 0
        lines = [self.palette.bold("Inventory")]
        for section in ("armor", "offhand", "hotbar", "main"):
            items = res.get(section)
            if isinstance(items, dict):
                lines.append(f"  {section}: {items.get('itemId', items.get('id', '?'))} x{items.get('count', 1)}")
            elif isinstance(items, list):
                non_empty = []
                for idx, item in enumerate(items):
                    if not isinstance(item, dict):
                        continue
                    iid = item.get("itemId") or item.get("id") or ""
                    cnt = _safe_int(item.get("count"), 0)
                    if iid and iid != "minecraft:air" and cnt > 0:
                        slot_id = item.get("slot", idx)
                        non_empty.append(f"[{slot_id}] {iid} x{cnt}")
                if non_empty:
                    lines.append(f"  {section}: " + " | ".join(non_empty[:18]))
                    if len(non_empty) > 18:
                        lines.append(f"    ... +{len(non_empty) - 18} more")
        if len(lines) == 1:
            self._emit_json(res)
            return 0
        self._out("\n".join(lines))
        return 0

    def _cmd_ui(self, args: list[str], rest: str) -> int:
        res = self.http.rpc("ui.inspect", {"includeTooltips": False})
        if self.json_mode:
            self._emit_json(res)
            return 0
        scr = res.get("screenClass") or res.get("screen") or "none"
        title = sanitize_single_line(res.get("title") or "")
        lines = [f"{self.palette.bold('UI Screen')}: {scr}  title='{title}'"]
        widgets = res.get("widgets") if isinstance(res.get("widgets"), list) else []
        if widgets:
            lines.append(f"  Widgets ({len(widgets)}):")
            for i, w in enumerate(widgets[:30]):
                if not isinstance(w, dict):
                    continue
                idx = w.get("index", i)
                wtype = w.get("type") or w.get("class") or "widget"
                text = sanitize_single_line(w.get("message") or w.get("text") or w.get("value") or "")
                pos = f"({w.get('x', '?')},{w.get('y', '?')})"
                active = "" if w.get("active", True) else " [disabled]"
                lines.append(f"    [{idx}] {wtype} {pos} '{text}'{active}")
            if len(widgets) > 30:
                lines.append(f"    ... +{len(widgets) - 30} more widgets")
        slots = res.get("slots") if isinstance(res.get("slots"), list) else []
        non_empty_slots = [
            s for s in slots if isinstance(s, dict) and s.get("itemId") not in (None, "", "minecraft:air")
        ]
        if slots:
            lines.append(f"  Slots: {len(non_empty_slots)} occupied / {len(slots)} total")
            for s in non_empty_slots[:20]:
                lines.append(f"    slot[{s.get('index', '?')}] {s.get('itemId')} x{s.get('count', 1)}")
        mod_extras = res.get("modExtras")
        if isinstance(mod_extras, dict) and mod_extras:
            lines.append(f"  ModExtras: {sanitize_single_line(json.dumps(mod_extras, ensure_ascii=False))[:220]}")
        self._out("\n".join(lines))
        return 0

    def _cmd_click(self, args: list[str], rest: str) -> int:
        if not args:
            self._err("Usage: click <x> <y> [button] | click <widgetIndex> | click <text>")
            return 1
        params: dict[str, Any]
        if len(args) >= 2 and _is_number(args[0]) and _is_number(args[1]):
            params = {"x": float(args[0]), "y": float(args[1])}
            if len(args) >= 3 and args[2].isdigit():
                params["button"] = int(args[2])
        elif len(args) == 1 and args[0].isdigit():
            params = {"widgetIndex": int(args[0])}
        else:
            params = {"text": rest}
        res = self.http.rpc("ui.click", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Clicked {params} -> ok={res.get('ok', True)} {sanitize_single_line(res.get('message') or '')}")
        return 0 if res.get("ok", True) else 1

    def _cmd_type(self, args: list[str], rest: str) -> int:
        if not rest:
            self._err("Usage: type [--submit] [--clear] [@widgetIdx] <text>")
            return 1
        params: dict[str, Any] = {}
        remaining = rest
        # Parse leading flags cleanly without mangling typed spaces.
        while remaining:
            if remaining.startswith("--submit "):
                params["submit"] = True
                remaining = remaining[9:]
            elif remaining.startswith("--clear "):
                params["clear"] = True
                remaining = remaining[8:]
            elif remaining.startswith("@"):
                parts = remaining.split(" ", 1)
                if parts[0][1:].isdigit() and len(parts) == 2:
                    params["widgetIndex"] = int(parts[0][1:])
                    remaining = parts[1]
                else:
                    break
            else:
                break
        params["text"] = remaining
        res = self.http.rpc("ui.type", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Typed '{sanitize_single_line(remaining)}' -> ok={res.get('ok', True)}")
        return 0 if res.get("ok", True) else 1

    def _cmd_key(self, args: list[str], rest: str) -> int:
        if not args:
            self._err("Usage: key <keyName> [shift|ctrl|alt|press|release|tap]")
            return 1
        params: dict[str, Any] = {"key": args[0]}
        for mod in args[1:]:
            ml = mod.lower()
            if ml in ("shift", "ctrl", "alt"):
                params[ml] = True
            elif ml in ("press", "release", "tap"):
                params["action"] = ml
        res = self.http.rpc("ui.key", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Key {params} -> ok={res.get('ok', True)}")
        return 0 if res.get("ok", True) else 1

    def _cmd_slot(self, args: list[str], rest: str) -> int:
        if not args or not args[0].isdigit():
            self._err("Usage: slot <index> [pickup|right_click|quick_move|swap|clone|throw|pickup_all] [button]")
            return 1
        params: dict[str, Any] = {"slotIndex": int(args[0])}
        if len(args) >= 2:
            params["action"] = args[1]
        if len(args) >= 3 and args[2].isdigit():
            params["button"] = int(args[2])
        res = self.http.rpc("ui.slot", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Slot {params} -> ok={res.get('ok', True)} {sanitize_single_line(res.get('message') or '')}")
        return 0 if res.get("ok", True) else 1

    def _cmd_scan(self, args: list[str], rest: str) -> int:
        radius = max(1, min(24, _safe_int(args[0], 8))) if args else 8
        res = self.http.rpc("spatial.scan", {"rx": radius, "ry": min(radius, 12), "rz": radius, "compact": True})
        if self.json_mode:
            self._emit_json(res)
            return 0
        summary = res.get("summary") or res.get("counts") or res
        self._out(f"{self.palette.bold(f'Spatial Scan (r={radius})')}")
        self._emit_json(summary)
        return 0

    def _cmd_entities(self, args: list[str], rest: str) -> int:
        params: dict[str, Any] = {"radius": 48, "limit": 30}
        if args and _is_number(args[0]):
            params["radius"] = float(args[0])
            if len(args) >= 2:
                params["filter"] = args[1]
        elif args:
            params["filter"] = args[0]
        res = self.http.rpc("entity.scan", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        ents = res.get("entities") if isinstance(res.get("entities"), list) else []
        lines = [f"{self.palette.bold(f'Entities ({len(ents)})')}"]
        for e in ents[:30]:
            if not isinstance(e, dict):
                continue
            eid = e.get("typeId") or e.get("type") or "?"
            dist = _safe_float(e.get("distance"))
            brg = _safe_float(e.get("relativeBearingDeg"))
            hp = f" hp={e['hp']}/{e.get('maxHp', '?')}" if e.get("hp") is not None else ""
            hostile = self.palette.red(" [HOSTILE]") if e.get("isHostile") else ""
            lines.append(f"  {eid} dist={dist:.1f}m brg={brg:+.0f}deg{hp}{hostile}")
        self._out("\n".join(lines))
        return 0

    def _cmd_hazards(self, args: list[str], rest: str) -> int:
        radius = _safe_int(args[0], 10) if args else 10
        res = self.http.rpc("hazard.scan", {"radius": radius})
        if self.json_mode:
            self._emit_json(res)
            return 0
        lines = [f"{self.palette.bold(f'Hazards (r={radius})')} risk={res.get('riskScore', res.get('risk', '?'))}"]
        items = res.get("hazards") if isinstance(res.get("hazards"), list) else []
        for h in items[:25]:
            if isinstance(h, dict):
                lines.append(f"  {self.palette.yellow(str(h.get('type', 'hazard')))} @ {_format_pos(h)} {sanitize_single_line(h.get('detail') or '')}")
            else:
                lines.append(f"  {h}")
        if not items:
            lines.append("  (none detected)")
        self._out("\n".join(lines))
        return 0

    def _cmd_audio(self, args: list[str], rest: str) -> int:
        params: dict[str, Any] = {"limit": 20}
        if args and args[0].isdigit():
            params["limit"] = int(args[0])
            if len(args) >= 2:
                params["category"] = args[1].upper()
        elif args:
            params["category"] = args[0].upper()
        res = self.http.rpc("audio.recent", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        events = res.get("events") if isinstance(res.get("events"), list) else []
        lines = [f"{self.palette.bold(f'Recent Audio ({len(events)})')}"]
        for ev in events:
            if isinstance(ev, dict):
                line = format_event_line("audio", {"topic": "audio", "ts": ev.get("ts"), "data": ev}, self.palette, verbose_audio=True)
                if line:
                    lines.append("  " + line)
        self._out("\n".join(lines))
        return 0

    def _cmd_noise(self, args: list[str], rest: str) -> int:
        hidden = self.sse.collapser.hidden_noise_count if self.sse is not None else 0
        if not args or args[0].lower() == "status":
            state = "ON (shown)" if self.show_noise else "OFF (hidden)"
            self._out(f"offline_auth noise: {state} | hidden_since_start={hidden}")
            return 0
        sub = args[0].lower()
        if sub in ("on", "show", "true", "1"):
            self.show_noise = True
        elif sub in ("off", "hide", "false", "0"):
            self.show_noise = False
        else:
            self._err("Usage: noise [on|off|status]")
            return 1
        if self.sse is not None:
            self.sse.show_noise = self.show_noise
        state = "ON (shown)" if self.show_noise else "OFF (hidden)"
        self._out(f"offline_auth noise: {state} | hidden_since_start={hidden}")
        return 0

    def _cmd_logs(self, args: list[str], rest: str) -> int:
        params: dict[str, Any] = {
            "limit": 25,
            "dedupe": True,
            "includeNoise": self.show_noise,
        }
        if args:
            if args[0].isdigit():
                params["limit"] = int(args[0])
                if len(args) >= 2:
                    params["level"] = args[1].upper()
                if len(args) >= 3:
                    params["search"] = " ".join(args[2:])
            else:
                params["level"] = args[0].upper()
                if len(args) >= 2:
                    params["search"] = " ".join(args[1:])
        res = self.http.rpc("logs.recent", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        entries = res.get("logs") or res.get("entries") or res.get("events") or []
        collapsed, hidden = collapse_entry_list(entries, topic="log", hide_noise=not self.show_noise)
        noise_note = f" (hidden offline_auth={hidden})" if hidden > 0 else ""
        lines = [f"{self.palette.bold(f'Recent Logs ({len(collapsed)} unique / {len(entries)} raw)')}{noise_note}"]
        for entry, count, ntag in collapsed:
            line = format_event_line(
                "log",
                {"topic": "log", "ts": entry.get("ts"), "data": entry},
                self.palette,
                verbose_errors=self.verbose_errors,
                burst_count=count,
                noise_tag=ntag,
            )
            if line:
                lines.append(line)
        self._out("\n".join(lines))
        return 0

    def _cmd_errors(self, args: list[str], rest: str) -> int:
        full_mode = self.verbose_errors
        limit = 20
        for arg in args:
            al = arg.lower()
            if al in ("full", "verbose", "--verbose", "-v"):
                full_mode = True
            elif al.isdigit():
                limit = _safe_int(arg, 20)
        shield: dict[str, Any] = {}
        try:
            shield = self.http.rpc("errors.recent", {"limit": limit})
        except RpcError:
            pass
        log_errs: dict[str, Any] = {}
        try:
            log_errs = self.http.rpc(
                "logs.recent",
                {
                    "level": "ERROR",
                    "limit": max(limit, 50) if not full_mode else limit,
                    "dedupe": not full_mode,
                    "includeNoise": self.show_noise,
                },
            )
        except RpcError:
            pass
        if self.json_mode:
            self._emit_json({"crashShield": shield, "logErrors": log_errs})
            return 0
        s_items = shield.get("errors") or shield.get("entries") or shield.get("events") or []
        l_items = log_errs.get("logs") or log_errs.get("entries") or log_errs.get("events") or []
        s_collapsed, s_hidden = collapse_entry_list(s_items, topic="errors", hide_noise=not self.show_noise)
        l_collapsed, l_hidden = collapse_entry_list(l_items, topic="log", hide_noise=not self.show_noise)
        hidden_total = s_hidden + l_hidden
        mode_note = " [FULL]" if full_mode else " [compact; 'errors full' for traces]"
        noise_note = f" | hidden offline_auth={hidden_total} ('noise on' to show)" if hidden_total > 0 else ""
        lines = [
            f"{self.palette.bold('Errors Summary')}{mode_note}: "
            f"shield={len(s_collapsed)} logErrors={len(l_collapsed)}{noise_note}"
        ]
        for e, cnt, ntag in s_collapsed[:limit]:
            line = format_event_line(
                "errors",
                {"topic": "errors", "ts": e.get("ts"), "data": e},
                self.palette,
                verbose_errors=full_mode,
                burst_count=cnt,
                noise_tag=ntag,
            )
            if line:
                lines.append(line)
        for e, cnt, ntag in l_collapsed[:limit]:
            line = format_event_line(
                "log",
                {"topic": "log", "ts": e.get("ts"), "data": e},
                self.palette,
                verbose_errors=full_mode,
                burst_count=cnt,
                noise_tag=ntag,
            )
            if line:
                lines.append(line)
        self._out("\n".join(lines))
        return 0

    def _cmd_chatlog(self, args: list[str], rest: str) -> int:
        limit = _safe_int(args[0], 25) if args else 25
        res = self.http.rpc("chat.recent", {"limit": limit})
        if self.json_mode:
            self._emit_json(res)
            return 0
        entries = res.get("messages") or res.get("entries") or res.get("events") or []
        lines = [f"{self.palette.bold(f'Chat History ({len(entries)})')}"]
        for entry in entries:
            if isinstance(entry, dict):
                line = format_event_line("chat", {"topic": "chat", "ts": entry.get("ts"), "data": entry}, self.palette)
                if line:
                    lines.append(line)
        self._out("\n".join(lines))
        return 0

    def _cmd_toasts(self, args: list[str], rest: str) -> int:
        limit = _safe_int(args[0], 20) if args else 20
        res = self.http.rpc("toasts.recent", {"limit": limit})
        self._emit_json(res)
        return 0

    def _cmd_hud(self, args: list[str], rest: str) -> int:
        res = self.http.rpc("hud.messages", {})
        self._emit_json(res)
        return 0

    def _cmd_ray(self, args: list[str], rest: str) -> int:
        params: dict[str, Any] = {}
        if args and _is_number(args[0]):
            params["distance"] = float(args[0])
        res = self.http.rpc("raycast.probe", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        hit = res.get("hitType") or res.get("type") or "MISS"
        lines = [f"{self.palette.bold('Raycast')}: {hit} dist={res.get('distance', '?')}"]
        if res.get("blockId") or res.get("block"):
            lines.append(f"  Block : {res.get('blockId') or res.get('block')} @ {_format_pos(res.get('blockPos') or res)}")
        if res.get("entity"):
            lines.append(f"  Entity: {sanitize_single_line(res.get('entity'))}")
        if res.get("face"):
            lines.append(f"  Face  : {res.get('face')}")
        self._out("\n".join(lines))
        return 0

    def _cmd_goto(self, args: list[str], rest: str) -> int:
        if len(args) < 3 or not all(_is_number(a) for a in args[:3]):
            self._err("Usage: goto <x> <y> <z> [dig] [place] [fly]")
            return 1
        params: dict[str, Any] = {"x": float(args[0]), "y": float(args[1]), "z": float(args[2])}
        for flag in args[3:]:
            fl = flag.lower()
            if fl == "dig":
                params["allowDig"] = True
            elif fl == "place":
                params["allowPlace"] = True
            elif fl == "fly":
                params["allowFly"] = True
        res = self.http.rpc("nav.goto", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Navigation started -> taskId={res.get('taskId', res.get('id', '?'))} {sanitize_single_line(res.get('message') or '')}")
        return 0 if res.get("ok", True) else 1

    def _cmd_mine(self, args: list[str], rest: str) -> int:
        if len(args) < 3 or not all(_is_number(a) for a in args[:3]):
            self._err("Usage: mine <x> <y> <z> [force]")
            return 1
        params: dict[str, Any] = {
            "x": int(float(args[0])),
            "y": int(float(args[1])),
            "z": int(float(args[2])),
        }
        if len(args) >= 4 and args[3].lower() == "force":
            params["force"] = True
        res = self.http.rpc("mine.block", params)
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Mine ({params['x']},{params['y']},{params['z']}) -> ok={res.get('ok', True)} {sanitize_single_line(res.get('reason') or res.get('message') or res.get('taskId') or '')}")
        return 0 if res.get("ok", True) else 1

    def _cmd_look(self, args: list[str], rest: str) -> int:
        if len(args) >= 4 and args[0].lower() == "at" and all(_is_number(a) for a in args[1:4]):
            res = self.http.rpc("aim.look_at", {"x": float(args[1]), "y": float(args[2]), "z": float(args[3]), "instant": True})
        elif len(args) >= 2 and _is_number(args[0]) and _is_number(args[1]):
            res = self.http.rpc("aim.look", {"yaw": float(args[0]), "pitch": float(args[1]), "instant": True})
        else:
            self._err("Usage: look <yaw> <pitch> | look at <x> <y> <z>")
            return 1
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Look updated -> ok={res.get('ok', True)}")
        return 0 if res.get("ok", True) else 1

    def _cmd_stop(self, args: list[str], rest: str) -> int:
        stopped: list[str] = []
        for method in ("nav.stop", "mine.stop", "combat.stop", "aim.stop", "input.stop", "task.cancel_all"):
            try:
                self.http.rpc(method, {})
                stopped.append(method)
            except RpcError:
                pass
        if self.json_mode:
            self._emit_json({"ok": True, "stopped": stopped})
            return 0
        self._out(self.palette.yellow(f"Stopped: {', '.join(stopped) if stopped else 'nothing active'}"))
        return 0

    def _cmd_snap(self, args: list[str], rest: str) -> int:
        if args:
            target = Path(rest).expanduser()
        else:
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            target = self.snap_dir / f"snap_{stamp}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        endpoint = "/frame.jpg" if target.suffix.lower() in (".jpg", ".jpeg") else "/frame.png"
        raw = self.http.get_bytes(endpoint, timeout=30.0)
        target.write_bytes(raw)
        if self.json_mode:
            self._emit_json({"ok": True, "path": str(target.resolve()), "bytes": len(raw)})
            return 0
        self._out(f"{self.palette.green('Snapshot saved')}: {target.resolve()} ({len(raw):,} bytes)")
        return 0

    def _cmd_pano(self, args: list[str], rest: str) -> int:
        angles = _safe_int(args[0], 4) if args else 4
        res = self.http.rpc("vision.panorama", {"angles": angles, "downscale": 2}, timeout=45.0)
        if self.json_mode:
            self._emit_json(res)
            return 0
        views = res.get("views") or res.get("frames") or []
        saved = []
        if isinstance(views, list):
            self.snap_dir.mkdir(parents=True, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            for idx, v in enumerate(views):
                if isinstance(v, dict) and v.get("base64"):
                    p = self.snap_dir / f"pano_{stamp}_{idx}.png"
                    try:
                        p.write_bytes(base64.b64decode(v["base64"]))
                        saved.append(str(p))
                    except Exception:
                        pass
        self._out(f"Panorama: ok={res.get('ok', True)} views={len(views)} saved={len(saved)}")
        for s in saved:
            self._out(f"  {s}")
        return 0 if res.get("ok", True) else 1

    def _cmd_know(self, args: list[str], rest: str) -> int:
        if not rest:
            self._err("Usage: know <query>")
            return 1
        res = self.http.rpc("knowledge.search", {"q": rest, "query": rest, "limit": 15})
        if self.json_mode:
            self._emit_json(res)
            return 0
        results = res.get("results") or res.get("items") or []
        lines = [f"{self.palette.bold(f'Knowledge: {rest} ({len(results)} hits)')}"]
        for r in results[:15]:
            if isinstance(r, dict):
                kind = r.get("type") or r.get("kind") or "?"
                rid = r.get("id") or r.get("name") or "?"
                name = sanitize_single_line(r.get("displayName") or r.get("title") or "")
                lines.append(f"  [{kind}] {rid} {name}".rstrip())
            else:
                lines.append(f"  {r}")
        self._out("\n".join(lines))
        return 0

    def _cmd_recipe(self, args: list[str], rest: str) -> int:
        if not rest:
            self._err("Usage: recipe <item>")
            return 1
        res = self.http.rpc("knowledge.recipes", {"item": rest, "limit": 15})
        if self.json_mode:
            self._emit_json(res)
            return 0
        recipes = res.get("recipes") or []
        lines = [f"{self.palette.bold(f'Recipes for {rest} ({len(recipes)})')}"]
        for r in recipes[:15]:
            if isinstance(r, dict):
                rtype = r.get("type") or "?"
                rid = r.get("id") or ""
                out_str = r.get("output") or r.get("result") or ""
                lines.append(f"  [{rtype}] {rid} -> {sanitize_single_line(out_str)}")
            else:
                lines.append(f"  {r}")
        self._out("\n".join(lines))
        return 0

    def _cmd_play(self, args: list[str], rest: str) -> int:
        if not rest:
            _, res = self.http.try_rpc_any(["knowledge.topics", "knowledge.playbook"], {})
            self._emit_json(res)
            return 0
        res = self.http.rpc("knowledge.playbook", {"topic": rest})
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._emit_json(res)
        return 0

    def _cmd_survival(self, args: list[str], rest: str) -> int:
        if not args or args[0].lower() == "status":
            res = self.http.rpc("survival.status", {})
            self._emit_json(res)
            return 0
        sub = args[0].lower()
        if sub in ("on", "off"):
            enabled = sub == "on"
            res = self.http.rpc(
                "survival.configure",
                {
                    "enabled": enabled,
                    "autoEat": enabled,
                    "autoArmor": enabled,
                    "autoOffhand": enabled,
                    "lavaRescue": enabled,
                    "mlgFall": enabled,
                    "drowningRescue": enabled,
                    "creeperReflex": enabled,
                },
            )
            if self.json_mode:
                self._emit_json(res)
                return 0
            self._out(f"Survival reflexes: {self.palette.bright_green('ON') if enabled else self.palette.yellow('OFF')}")
            return 0
        if sub == "eat":
            res = self.http.rpc("survival.eat_now", {})
            self._emit_json(res)
            return 0
        if sub == "equip":
            res = self.http.rpc("survival.equip_best", {})
            self._emit_json(res)
            return 0
        self._err("Usage: survival [on|off|status|eat|equip]")
        return 1

    def _cmd_world(self, args: list[str], rest: str) -> int:
        if not args or args[0].lower() == "status":
            res = self.http.rpc("world.status", {})
            self._emit_json(res)
            return 0
        sub = args[0].lower()
        if sub == "list":
            res = self.http.rpc("world.list_saves", {})
            self._emit_json(res)
            return 0
        if sub == "flat":
            name = args[1] if len(args) >= 2 else "OalgoMindQA"
            res = self.http.rpc("world.create_flat", {"name": name})
            self._emit_json(res)
            return 0
        if sub == "join":
            if len(args) < 2:
                self._err("Usage: world join <host:port>")
                return 1
            res = self.http.rpc("world.join_server", {"address": args[1]})
            self._emit_json(res)
            return 0
        res = self.http.rpc("world.open", {"name": rest})
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out(f"Opening world '{rest}' -> ok={res.get('ok', True)}")
        return 0 if res.get("ok", True) else 1

    def _cmd_disconnect(self, args: list[str], rest: str) -> int:
        res = self.http.rpc("world.disconnect", {})
        if self.json_mode:
            self._emit_json(res)
            return 0
        self._out("Disconnecting to TitleScreen...")
        return 0 if res.get("ok", True) else 1

    def _cmd_factories(self, args: list[str], rest: str) -> int:
        _, res = self.http.try_rpc_any(["factory.load_manifest", "factory.list_specs"], {})
        if self.json_mode:
            self._emit_json(res)
            return 0
        items = res.get("factories") or res.get("specs") or res.get("schematics") or []
        lines = [f"{self.palette.bold(f'Factories ({len(items)})')}"]
        for item in items:
            if isinstance(item, dict):
                name = item.get("name") or item.get("id") or "?"
                district = item.get("district") or ""
                gx = item.get("grid_x") or item.get("x")
                gz = item.get("grid_z") or item.get("z")
                coords = f" ({gx}, {gz})" if gx is not None and gz is not None else ""
                lines.append(f"  [{district}] {name}{coords}")
            else:
                lines.append(f"  {item}")
        if not items:
            self._emit_json(res)
            return 0
        self._out("\n".join(lines))
        return 0

    def _cmd_tasks(self, args: list[str], rest: str) -> int:
        include_done = bool(args and args[0].lower() in ("all", "done"))
        res = self.http.rpc("task.list", {"includeDone": include_done})
        self._emit_json(res)
        return 0

    def _cmd_cancel(self, args: list[str], rest: str) -> int:
        if not args or args[0].lower() == "all":
            res = self.http.rpc("task.cancel_all", {})
        else:
            res = self.http.rpc("task.cancel", {"id": args[0]})
        self._emit_json(res)
        return 0

    def _cmd_web(self, args: list[str], rest: str) -> int:
        sess = self.sessions.get_session()
        if sess is None:
            raise DisconnectedError("No active session found")
        sep = "&" if "?" in sess.console_url else "?"
        url = f"{sess.console_url}{sep}token={urllib.parse.quote(sess.token, safe='')}"
        if not self.no_open_browser:
            try:
                webbrowser.open(url)
            except Exception as exc:
                self._out(f"Could not launch browser automatically: {exc}")
        if self.json_mode:
            self._emit_json({"ok": True, "url": sess.console_url, "authUrl": url})
            return 0
        self._out(f"Web Console: {sess.console_url}")
        if self.no_open_browser:
            self._out(f"Auth URL   : {url}")
        else:
            self._out("Opened authenticated Web Console in your default browser.")
        return 0

    def _cmd_help(self, args: list[str], rest: str) -> int:
        help_text = """OalgoMind Companion Console Commands:
  /<mc-cmd>                 Run Minecraft slash command (world.command)
  say|chat <msg>            Send chat message (chat.send)
  rpc <method> [json]       Raw JSON-RPC 2.0 call
  methods [filter]          List registered RPC methods
  health | status           Check bridge health / full status summary
  vitals | inv              Player vitals or inventory summary
  ui                        Inspect active Screen, widgets, and slots
  click <x y [btn]|idx|txt> Click UI coordinates, widget index, or label
  type [--submit] [--clear] [@idx] <text>  Type into EditBox
  key <k> [shift|ctrl|alt]  Send keyboard event to UI
  slot <idx> [action] [btn] ContainerInput action on slot
  scan [r]                  Compact 3D spatial voxel scan
  entities [r] [filter]     Nearby entities radar
  hazards [r]               Nearby hazard scan
  audio [n] [category]      Recent spatialized audio events
  logs [n] [level] [search] Recent Log4j2 entries
  errors [n] [full]         Compact deduped error summary ('full' shows stacktraces)
  noise [on|off|status]     Show or hide tagged offline_auth noise (default: off)
  chatlog [n] | toasts [n] | hud   Recent chat, toasts, HUD titles
  ray [distance]            Raycast block/entity probe
  goto <x> <y> <z> [dig] [place] [fly]  Navigate via 3D A*
  mine <x> <y> <z> [force]  Safely mine block
  look <yaw> <pitch> | look at <x> <y> <z>
  stop                      Stop nav/mine/combat/aim/input/tasks
  snap [path] | pano [n]    Capture PNG screenshot or panorama
  know <query>              Search registries/knowledge index
  recipe <item>             Query recipes for item
  play [topic]              Read modpack playbook topic
  survival [on|off|status|eat|equip]
  world [save|list|status|flat <name>|join <host:port>]
  disconnect                Return cleanly to TitleScreen
  factories                 List 14-district factory manifest
  tasks [all] | cancel [id|all]
  filter [topics|all|mute|unmute|audio on|off]
  reconnect                 Re-read session file & reconnect SSE
  web                       Open authenticated Web Console in browser
  clear | sleep <s> | quit  Utility commands"""
        self._out(help_text)
        return 0


def _is_number(token: str) -> bool:
    try:
        float(token)
        return True
    except ValueError:
        return False


def _print_banner(terminal: ConsoleTerminal, palette: Palette, sessions: SessionManager) -> None:
    banner = (
        f"{palette.bright_cyan('OalgoMind Companion Console')} "
        f"{palette.gray('(Python stdlib, UTF-8, auto-reconnect)')}\n"
        f"{palette.gray('Session file:')} {sessions.session_file}\n"
        f"{palette.gray('Type')} {palette.bold('help')} {palette.gray('for commands,')} "
        f"{palette.bold('/cmd')} {palette.gray('for MC commands,')} "
        f"{palette.bold('web')} {palette.gray('for Web Console,')} "
        f"{palette.bold('quit')} {palette.gray('to exit.')}"
    )
    terminal.print_block(banner)


def _wait_for_session(http: OalgoMindHttp, timeout_s: float) -> bool:
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        try:
            res = http.health(timeout=3.0)
            if res.get("ok"):
                return True
        except ConsoleError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def run_script(app: ConsoleApp, script_path: Path, keep_going: bool = False) -> int:
    if not script_path.exists():
        app._err(f"Script file not found: {script_path}")
        return 1
    lines = script_path.read_text(encoding="utf-8", errors="replace").splitlines()
    failures = 0
    for lineno, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        rc = app.execute_line(stripped)
        if rc != 0:
            failures += 1
            app._err(f"Script line {lineno} failed (exit {rc}): {stripped}")
            if not keep_going:
                return rc
        if app.should_quit:
            break
    return 0 if failures == 0 else 1


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="oalgomind_console.py",
        description="Persistent standalone companion console for OalgoMind (Minecraft 26.4).",
    )
    p.add_argument("--game-dir", type=Path, default=None, help="Minecraft game directory containing .oalgomind-session.json")
    p.add_argument("--session-file", type=Path, default=None, help="Explicit path to .oalgomind-session.json")
    p.add_argument("--url", default=None, help="Override base URL, e.g. http://127.0.0.1:28765")
    p.add_argument("--token", default=None, help="Override Bearer token")
    p.add_argument("--topics", default=DEFAULT_TOPICS, help=f"SSE topics CSV (default: {DEFAULT_TOPICS})")
    p.add_argument("--replay", type=int, default=None, help="Replay SSE events starting after sequence ID")
    p.add_argument("--verbose-audio", action="store_true", help="Include AMBIENT/FOOTSTEP/MUSIC/UI audio events")
    p.add_argument("-v", "--verbose", action="store_true", help="Show full error stacktraces instead of compact 1-line errors")
    p.add_argument("--show-noise", action="store_true", help="Show offline_auth noise entries (hidden by default)")
    p.add_argument("--burst-window", type=float, default=DEFAULT_BURST_WINDOW_S, help="Client-side burst collapse window in seconds (default: 5.0)")
    p.add_argument("--no-sse", action="store_true", help="Disable background SSE streaming")
    p.add_argument("--log-file", type=Path, default=None, help="Append plain-text console output & events to file")
    p.add_argument("--snap-dir", type=Path, default=None, help="Directory for default screenshot saves")
    p.add_argument("--exec", dest="exec_cmd", default=None, help="Run a single command non-interactively and exit")
    p.add_argument("--script", type=Path, default=None, help="Execute commands from a macro file and exit")
    p.add_argument("--keep-going", action="store_true", help="Continue executing --script after a failed line")
    p.add_argument("--wait", type=float, default=0.0, help="Wait up to N seconds for session/health before --exec/--script")
    p.add_argument("--json", action="store_true", help="Emit raw JSON output where supported")
    p.add_argument("--color", choices=("auto", "always", "never"), default="auto", help="ANSI color mode")
    p.add_argument("--no-open", action="store_true", help="Do not launch browser when running 'web'")
    p.add_argument("--timeout", type=float, default=15.0, help="HTTP RPC timeout in seconds")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    color_enabled = configure_utf8_and_vt(args.color)
    palette = Palette(color_enabled)

    sessions = SessionManager(
        game_dir=args.game_dir,
        session_file=args.session_file,
        explicit_url=args.url,
        explicit_token=args.token,
    )
    http = OalgoMindHttp(sessions, default_timeout=args.timeout)
    terminal = ConsoleTerminal(palette, log_file=args.log_file)
    stop_event = threading.Event()

    is_batch = args.exec_cmd is not None or args.script is not None
    sse: Optional[SseListenerThread] = None
    if not is_batch and not args.no_sse:
        sse = SseListenerThread(
            sessions=sessions,
            terminal=terminal,
            palette=palette,
            stop_event=stop_event,
            topics=args.topics,
            verbose_audio=args.verbose_audio,
            verbose_errors=args.verbose,
            show_noise=args.show_noise,
            burst_window_s=args.burst_window,
            replay_from_seq=args.replay,
        )

    app = ConsoleApp(
        sessions=sessions,
        http=http,
        terminal=terminal,
        palette=palette,
        sse=sse,
        json_mode=args.json,
        no_open_browser=args.no_open,
        snap_dir=args.snap_dir,
        verbose_errors=args.verbose,
        show_noise=args.show_noise,
    )

    try:
        if is_batch:
            if args.wait > 0:
                if not _wait_for_session(http, args.wait):
                    app._err(f"Timed out after {args.wait}s waiting for OalgoMind")
                    return 2
            if args.exec_cmd is not None:
                return app.execute_line(args.exec_cmd)
            return run_script(app, args.script, keep_going=args.keep_going)

        _print_banner(terminal, palette, sessions)
        if sse is not None:
            sse.start()

        while not stop_event.is_set() and not app.should_quit:
            line = terminal.read_command_line(stop_event)
            if line is None:
                break
            app.execute_line(line)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        stop_event.set()
        if sse is not None:
            sse.shutdown()
            sse.join(timeout=1.5)
        terminal.close()


if __name__ == "__main__":
    raise SystemExit(main())
