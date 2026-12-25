#!/usr/bin/env python3
"""Universal MCP server (JSON-RPC 2.0 over stdio) for OalgoMind.

Python 3.10+ stdlib only. Zero stdout pollution: every diagnostic log goes to stderr.
Exposes 52 tools backed by `oalgomind_sdk.OalgoMindClient` and `tools/ai_tool_schemas.json`,
plus live MCP resources and resource templates. Gracefully returns informative MCP tool
errors when Minecraft is not running instead of crashing the server.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import inspect
import json
import os
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any, Callable

SERVER_NAME = "oalgomind"
SERVER_VERSION = "1.0.0"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

TOOLS_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = TOOLS_DIR / "ai_tool_schemas.json"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

RAW_STDOUT = sys.stdout.buffer
_STDOUT_LOCK = threading.Lock()


def _log(msg: str) -> None:
    """Write diagnostic output strictly to stderr so stdio JSON-RPC stays clean."""
    ts = time.strftime("%H:%M:%S")
    try:
        sys.stderr.write(f"[{ts}] [oalgomind-mcp] {msg}\n")
        sys.stderr.flush()
    except OSError:
        pass


def _write_jsonrpc(payload: dict[str, Any] | list[dict[str, Any]]) -> None:
    encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    with _STDOUT_LOCK:
        RAW_STDOUT.write(encoded)
        RAW_STDOUT.flush()


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _load_schema_bundle() -> dict[str, Any]:
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        bundle = json.load(fh)
    if not isinstance(bundle, dict) or not isinstance(bundle.get("mcp"), list):
        raise ValueError(f"Invalid schema bundle at {SCHEMA_PATH}")
    return bundle


def _compact_dict(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _detect_image_mime(raw: bytes, fallback: str = "image/png") -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return fallback


def _normalize_mime(fmt_or_mime: str | None) -> str:
    if not fmt_or_mime:
        return "image/png"
    low = str(fmt_or_mime).strip().lower()
    if low.startswith("image/"):
        return low
    if low in ("jpg", "jpeg"):
        return "image/jpeg"
    if low == "webp":
        return "image/webp"
    return "image/png"


def _strip_data_uri(b64: str) -> tuple[str, str | None]:
    text = b64.strip()
    if text.startswith("data:") and "," in text:
        header, payload = text.split(",", 1)
        mime = header[5:].split(";", 1)[0].strip() or None
        return payload.strip(), mime
    return text, None


def _extract_image_from_payload(payload: Any, fallback_mime: str = "image/jpeg") -> tuple[str | None, str, dict[str, Any]]:
    """Extract (base64_str, mime_type, metadata_without_blob) from SDK/RPC vision responses."""
    if isinstance(payload, (bytes, bytearray)):
        raw = bytes(payload)
        mime = _detect_image_mime(raw, fallback_mime)
        b64 = base64.b64encode(raw).decode("ascii")
        return b64, mime, {"ok": True, "bytes": len(raw), "mimeType": mime}

    if isinstance(payload, str):
        p = Path(payload)
        if len(payload) < 512 and p.exists() and p.is_file():
            raw = p.read_bytes()
            mime = _detect_image_mime(raw, fallback_mime)
            b64 = base64.b64encode(raw).decode("ascii")
            return b64, mime, {"ok": True, "path": str(p), "bytes": len(raw), "mimeType": mime}
        stripped, uri_mime = _strip_data_uri(payload)
        return stripped, _normalize_mime(uri_mime or fallback_mime), {"ok": True, "mimeType": _normalize_mime(uri_mime or fallback_mime)}

    if isinstance(payload, dict):
        meta = dict(payload)
        b64_val = None
        for key in ("base64", "data", "image", "imageBase64", "bytesBase64"):
            val = meta.get(key)
            if isinstance(val, str) and len(val) > 32:
                b64_val = val
                meta.pop(key, None)
                break
        mime = _normalize_mime(meta.get("contentType") or meta.get("mimeType") or meta.get("format") or fallback_mime)
        if b64_val:
            stripped, uri_mime = _strip_data_uri(b64_val)
            if uri_mime:
                mime = _normalize_mime(uri_mime)
            meta["mimeType"] = mime
            meta["base64Length"] = len(stripped)
            return stripped, mime, meta
        # Check nested image object
        for key in ("path", "file", "savedPath"):
            val = meta.get(key)
            if isinstance(val, str):
                p = Path(val)
                if p.exists() and p.is_file():
                    raw = p.read_bytes()
                    mime = _detect_image_mime(raw, mime)
                    b64 = base64.b64encode(raw).decode("ascii")
                    meta["mimeType"] = mime
                    meta["bytes"] = len(raw)
                    return b64, mime, meta
        return None, mime, meta

    return None, fallback_mime, {"ok": False, "error": "UNEXPECTED_VISION_PAYLOAD", "type": type(payload).__name__}


def _is_connection_or_auth_error(exc: BaseException) -> bool:
    if exc.__class__.__name__ in (
        "OalgoMindConnectionError",
        "OalgoMindAuthError",
        "OalgoMindTimeoutError",
    ):
        return True
    if isinstance(exc, (FileNotFoundError, ConnectionError, TimeoutError, OSError)):
        return True
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in (401, 403, 502, 503, 504)
    if isinstance(exc, urllib.error.URLError):
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in (
        "session",
        "connection refused",
        "connection reset",
        "timed out",
        "winerror 10061",
        "winerror 10054",
        "401",
        "unauthorized",
        "unreachable",
        "not running",
    ))


def _is_auth_or_reset_retryable(exc: BaseException) -> bool:
    if exc.__class__.__name__ in ("OalgoMindAuthError", "OalgoMindConnectionError"):
        return True
    if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
        return True
    if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, ConnectionRefusedError)):
        return True
    if isinstance(exc, urllib.error.URLError):
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("401", "unauthorized", "connection reset", "connection refused", "10061", "10054"))


class MinecraftUnavailableError(RuntimeError):
    """Raised when OalgoMind cannot be reached (MC closed, missing session file, auth failure)."""


class SessionBridge:
    """Lazy, auto-reconnecting wrapper around `oalgomind_sdk.OalgoMindClient`."""

    def __init__(
        self,
        game_dir: str | None = None,
        url: str | None = None,
        token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.game_dir = game_dir or os.environ.get("OALGOMIND_GAME_DIR") or None
        self.url = url or os.environ.get("OALGOMIND_URL") or None
        self.token = token or os.environ.get("OALGOMIND_TOKEN") or None
        env_timeout = os.environ.get("OALGOMIND_TIMEOUT")
        self.timeout = float(env_timeout) if env_timeout else timeout
        self._client: Any | None = None
        self._lock = threading.Lock()

    def _import_client_cls(self) -> Any:
        with contextlib.redirect_stdout(sys.stderr):
            import oalgomind_sdk  # type: ignore[import-not-found]
        return oalgomind_sdk.OalgoMindClient

    def _build_client(self) -> Any:
        cls = self._import_client_cls()
        if self.url:
            sig = inspect.signature(cls)
            kwargs: dict[str, Any] = {}
            for key, val in (
                ("base_url", self.url),
                ("url", self.url),
                ("token", self.token),
                ("bearer_token", self.token),
                ("timeout", self.timeout),
            ):
                if key in sig.parameters and val is not None:
                    kwargs[key] = val
            with contextlib.redirect_stdout(sys.stderr):
                try:
                    return cls(**kwargs)
                except TypeError:
                    # Fallback positional if SDK uses (base_url, token, ...)
                    if "token" not in kwargs and self.token is not None:
                        return cls(self.url, self.token, timeout=self.timeout)
                    return cls(self.url, self.token)

        from_session = getattr(cls, "from_session")
        sig = inspect.signature(from_session)
        kwargs = {}
        if "game_dir" in sig.parameters and self.game_dir is not None:
            kwargs["game_dir"] = self.game_dir
        if "timeout" in sig.parameters:
            kwargs["timeout"] = self.timeout
        with contextlib.redirect_stdout(sys.stderr):
            return from_session(**kwargs)

    def get_client(self, force_refresh: bool = False) -> Any:
        with self._lock:
            if force_refresh or self._client is None:
                try:
                    self._client = self._build_client()
                except ImportError as exc:
                    raise MinecraftUnavailableError(
                        f"oalgomind_sdk module could not be imported: {exc}"
                    ) from exc
                except FileNotFoundError as exc:
                    raise MinecraftUnavailableError(
                        f"OalgoMind session file not found ({exc}). Minecraft 26.4 with OalgoMind does not appear to be running."
                    ) from exc
                except Exception as exc:
                    raise MinecraftUnavailableError(
                        f"Failed to initialize OalgoMindClient: {exc}"
                    ) from exc
            return self._client

    def invalidate(self) -> None:
        with self._lock:
            self._client = None

    def execute(self, fn: Callable[[Any], Any]) -> Any:
        """Run callback against cached client; on restart/401 refresh session once."""
        last_exc: BaseException | None = None
        for attempt in range(2):
            try:
                client = self.get_client(force_refresh=(attempt == 1))
                with contextlib.redirect_stdout(sys.stderr):
                    return fn(client)
            except MinecraftUnavailableError:
                raise
            except Exception as exc:
                last_exc = exc
                if attempt == 0 and not self.url and _is_auth_or_reset_retryable(exc):
                    _log(f"Transient connection/auth error ({exc}); refreshing session file once")
                    self.invalidate()
                    continue
                if _is_connection_or_auth_error(exc):
                    raise MinecraftUnavailableError(
                        f"Minecraft / OalgoMind API is unreachable: {exc}"
                    ) from exc
                raise
        raise MinecraftUnavailableError(f"Minecraft / OalgoMind API is unreachable: {last_exc}")


def _can_call_with_kwargs(fn: Callable[..., Any], kwargs: dict[str, Any]) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    if has_var_kw:
        return True
    accepted = {
        name
        for name, param in sig.parameters.items()
        if param.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    return all(k in accepted for k in kwargs)


def _call_sdk_or_rpc(
    client: Any,
    sdk_method: str | None,
    sdk_kwargs: dict[str, Any] | None,
    rpc_method: str,
    rpc_params: dict[str, Any] | None = None,
) -> Any:
    """Prefer matching typed `OalgoMindClient` method; cleanly fall back to `client.rpc(...)`."""
    clean_sdk = _compact_dict(sdk_kwargs or {})
    clean_rpc = _compact_dict(rpc_params or {})
    if sdk_method:
        fn = getattr(client, sdk_method, None)
        if callable(fn) and _can_call_with_kwargs(fn, clean_sdk):
            return fn(**clean_sdk)
    return client.rpc(rpc_method, clean_rpc)


def _text_result(data: Any, is_error: bool = False) -> dict[str, Any]:
    if isinstance(data, str):
        text = data
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def _backend_is_error(data: Any) -> bool:
    return isinstance(data, dict) and data.get("ok") is False


def _wrap_json_result(data: Any) -> dict[str, Any]:
    return _text_result(data, is_error=_backend_is_error(data))


class OalgoMindMcpServer:
    """Stateless stdio MCP JSON-RPC 2.0 server exposing OalgoMind tools and resources."""

    def __init__(self, bridge: SessionBridge) -> None:
        self.bridge = bridge
        self.bundle = _load_schema_bundle()
        self.mcp_tools: list[dict[str, Any]] = self.bundle["mcp"]
        self.tool_schemas: dict[str, dict[str, Any]] = {
            t["name"]: t for t in self.mcp_tools
        }
        self._tool_handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = self._build_tool_handlers()
        self._validate_handler_parity()

    def _validate_handler_parity(self) -> None:
        schema_names = set(self.tool_schemas)
        handler_names = set(self._tool_handlers)
        missing = sorted(schema_names - handler_names)
        extra = sorted(handler_names - schema_names)
        if missing or extra:
            raise RuntimeError(f"Tool schema/handler mismatch: missing={missing}, extra={extra}")

    def _run_rpc_tool(
        self,
        sdk_method: str | None,
        sdk_kwargs: dict[str, Any] | None,
        rpc_method: str,
        rpc_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = self.bridge.execute(
            lambda c: _call_sdk_or_rpc(c, sdk_method, sdk_kwargs, rpc_method, rpc_params)
        )
        return _wrap_json_result(result)

    def _handle_vision_capture(self, args: dict[str, Any]) -> dict[str, Any]:
        fmt = str(args.get("format", "jpeg")).lower()
        if fmt not in ("png", "jpeg", "jpg"):
            fmt = "jpeg"
        norm_fmt = "jpeg" if fmt == "jpg" else fmt
        downscale = int(args.get("downscale", 1))
        max_width = args.get("max_width", 960)
        max_height = args.get("max_height")
        quality = args.get("quality", 0.82)
        overlay = args.get("overlay", True)
        save_path = args.get("save_path")

        rpc_params = _compact_dict({
            "format": norm_fmt,
            "downscale": downscale,
            "maxWidth": max_width,
            "maxHeight": max_height,
            "quality": quality,
            "overlay": overlay,
            "includeBase64": True,
        })

        def _capture(client: Any) -> tuple[str | None, str, dict[str, Any]]:
            raw_res = None
            sdk_fn = getattr(client, "screenshot", None)
            sdk_kw = _compact_dict({
                "path": save_path,
                "fmt": norm_fmt,
                "downscale": downscale,
                "max_width": max_width,
                "max_height": max_height,
                "quality": quality,
                "overlay": overlay,
            })
            if callable(sdk_fn) and _can_call_with_kwargs(sdk_fn, sdk_kw):
                raw_res = sdk_fn(**sdk_kw)
                b64, mime, meta = _extract_image_from_payload(raw_res, _normalize_mime(norm_fmt))
                if b64:
                    return b64, mime, meta
            # Call RPC directly to guarantee inline base64 + overlay metadata
            rpc_res = client.rpc("vision.capture", rpc_params)
            if save_path and isinstance(rpc_res, dict) and rpc_res.get("ok", True):
                b64, mime, meta = _extract_image_from_payload(rpc_res, _normalize_mime(norm_fmt))
                if b64:
                    out_p = Path(str(save_path))
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    out_p.write_bytes(base64.b64decode(b64))
                    meta["savedPath"] = str(out_p)
                return b64, mime, meta
            return _extract_image_from_payload(rpc_res, _normalize_mime(norm_fmt))

        b64, mime, meta = self.bridge.execute(_capture)
        if not b64:
            if not isinstance(meta, dict):
                meta = {"ok": False, "error": "CAPTURE_NO_DATA"}
            meta.setdefault("ok", False)
            meta.setdefault("error", "CAPTURE_NO_DATA")
            return _text_result(meta, is_error=True)

        return {
            "content": [
                {"type": "image", "data": b64, "mimeType": mime},
                {"type": "text", "text": json.dumps(meta, ensure_ascii=False, indent=2)},
            ],
            "isError": False,
        }

    def _handle_vision_panorama(self, args: dict[str, Any]) -> dict[str, Any]:
        include_images = bool(args.get("include_images", True))
        params = _compact_dict({
            "angles": args.get("angles", 4),
            "settleFrames": args.get("settle_frames", 2),
            "downscale": args.get("downscale", 2),
        })
        result = self.bridge.execute(
            lambda c: _call_sdk_or_rpc(
                c,
                "panorama",
                _compact_dict({
                    "angles": args.get("angles", 4),
                    "settle_frames": args.get("settle_frames", 2),
                    "downscale": args.get("downscale", 2),
                }),
                "vision.panorama",
                params,
            )
        )
        if not include_images or not isinstance(result, dict):
            return _wrap_json_result(result)

        content: list[dict[str, Any]] = []
        meta = dict(result)
        views = result.get("views") or result.get("frames") or result.get("images")
        if isinstance(views, list):
            stripped_views = []
            for view in views:
                b64, mime, vmeta = _extract_image_from_payload(view, "image/jpeg")
                if b64:
                    content.append({"type": "image", "data": b64, "mimeType": mime})
                stripped_views.append(vmeta)
            meta["views"] = stripped_views
            meta.pop("frames", None)
            meta.pop("images", None)
        content.append({"type": "text", "text": json.dumps(meta, ensure_ascii=False, indent=2)})
        return {"content": content, "isError": _backend_is_error(result)}

    def _handle_move(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("stop"):
            return self._run_rpc_tool("stop_input", {}, "input.stop", {})
        ticks = int(args.get("ticks", 20))
        flags = {
            "forward": bool(args.get("forward", False)),
            "back": bool(args.get("back", False)),
            "left": bool(args.get("left", False)),
            "right": bool(args.get("right", False)),
            "jump": bool(args.get("jump", False)),
            "sneak": bool(args.get("sneak", False)),
            "sprint": bool(args.get("sprint", False)),
        }
        if not any(flags.values()) or ticks <= 0:
            return self._run_rpc_tool("stop_input", {}, "input.stop", {})
        rpc_params = dict(flags, ticks=ticks)
        return self._run_rpc_tool("move", rpc_params, "input.move", rpc_params)

    def _handle_look_at(self, args: dict[str, Any]) -> dict[str, Any]:
        if all(args.get(k) is not None for k in ("x", "y", "z")):
            rpc_params = _compact_dict({
                "x": args["x"],
                "y": args["y"],
                "z": args["z"],
                "speedDegPerTick": args.get("speed_deg_per_tick"),
                "instant": args.get("instant"),
            })
            return self._run_rpc_tool(
                "look_at",
                _compact_dict({
                    "x": args["x"],
                    "y": args["y"],
                    "z": args["z"],
                    "speed_deg_per_tick": args.get("speed_deg_per_tick"),
                    "instant": args.get("instant"),
                }),
                "aim.look_at",
                rpc_params,
            )
        if args.get("yaw") is not None and args.get("pitch") is not None:
            rpc_params = _compact_dict({
                "yaw": args["yaw"],
                "pitch": args["pitch"],
                "speedDegPerTick": args.get("speed_deg_per_tick"),
                "instant": args.get("instant"),
            })
            return self._run_rpc_tool(
                "look_at",
                _compact_dict({
                    "yaw": args["yaw"],
                    "pitch": args["pitch"],
                    "speed_deg_per_tick": args.get("speed_deg_per_tick"),
                    "instant": args.get("instant"),
                }),
                "aim.look",
                rpc_params,
            )
        if args.get("entity_uuid") is not None or args.get("entity_id") is not None:
            rpc_params = _compact_dict({
                "uuid": args.get("entity_uuid"),
                "entityId": args.get("entity_id"),
                "lead": args.get("lead", True),
                "speedDegPerTick": args.get("speed_deg_per_tick"),
            })
            return self._run_rpc_tool(
                "look_entity",
                _compact_dict({
                    "uuid": args.get("entity_uuid"),
                    "entity_id": args.get("entity_id"),
                    "lead": args.get("lead", True),
                    "speed_deg_per_tick": args.get("speed_deg_per_tick"),
                }),
                "aim.look_entity",
                rpc_params,
            )
        return _text_result({
            "ok": False,
            "error": "INVALID_PARAMS",
            "message": "Provide (x, y, z), (yaw, pitch), or (entity_uuid / entity_id).",
        }, is_error=True)

    def _handle_world_switch(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args.get("action", "")).strip()
        if action == "open":
            name = args.get("name")
            if not name:
                return _text_result({"ok": False, "error": "INVALID_PARAMS", "message": "'name' is required for action='open'."}, is_error=True)
            return self._run_rpc_tool("world_open", {"save": name}, "world.open", {"name": name})
        if action == "create_flat":
            name = args.get("name")
            seed = args.get("seed")
            return self._run_rpc_tool(
                "world_create_flat",
                _compact_dict({"name": name, "seed": seed}),
                "world.create_flat",
                _compact_dict({"name": name, "seed": seed}),
            )
        if action == "join_server":
            address = args.get("address")
            if not address:
                return _text_result({"ok": False, "error": "INVALID_PARAMS", "message": "'address' is required for action='join_server'."}, is_error=True)
            return self._run_rpc_tool("world_join_server", {"address": address}, "world.join_server", {"address": address})
        if action == "disconnect":
            return self._run_rpc_tool("world_disconnect", {}, "world.disconnect", {})
        if action == "list_saves":
            return self._run_rpc_tool("world_list_saves", {}, "world.list_saves", {})
        if action == "reset_arena":
            bounds = args.get("arena_bounds")
            if not isinstance(bounds, list) or len(bounds) not in (5, 6):
                return _text_result({
                    "ok": False,
                    "error": "INVALID_PARAMS",
                    "message": "'arena_bounds' must be [x0, y0, z0, x1, z1] or [x0, y0, z0, x1, y1, z1] for action='reset_arena'.",
                }, is_error=True)
            if len(bounds) == 5:
                x0, y0, z0, x1, z1 = bounds
                y1 = y0
            else:
                x0, y0, z0, x1, y1, z1 = bounds
            sdk_kw = _compact_dict({
                "x0": x0, "y0": y0, "z0": z0,
                "x1": x1, "y1": y1, "z1": z1,
                "floor_block": args.get("floor_block"),
            })
            rpc_params = _compact_dict({
                "x0": x0, "y0": y0, "z0": z0,
                "x1": x1, "y1": y1, "z1": z1,
                "floorBlock": args.get("floor_block"),
            })
            return self._run_rpc_tool("world_reset_arena", sdk_kw, "world.reset_arena", rpc_params)
        if action == "respawn":
            return self._run_rpc_tool("world_respawn", {}, "world.respawn", {})
        if action == "dismiss_pause":
            return self._run_rpc_tool("world_dismiss_pause", {}, "world.dismiss_pause", {})
        return _text_result({
            "ok": False,
            "error": "INVALID_PARAMS",
            "message": f"Unsupported world action: {action!r}",
        }, is_error=True)

    def _handle_task_status(self, args: dict[str, Any]) -> dict[str, Any]:
        task_id = args.get("task_id")
        if task_id:
            return self._run_rpc_tool("task_status", {"task_id": task_id}, "task.status", {"id": task_id})
        include_done = bool(args.get("include_done", True))
        return self._run_rpc_tool("task_list", {"include_done": include_done}, "task.list", {"includeDone": include_done})

    def _handle_task_cancel(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("all"):
            return self._run_rpc_tool("task_cancel_all", {}, "task.cancel_all", {})
        task_id = args.get("task_id")
        if not task_id:
            return _text_result({
                "ok": False,
                "error": "INVALID_PARAMS",
                "message": "Provide 'task_id' or set 'all': true.",
            }, is_error=True)
        return self._run_rpc_tool("task_cancel", {"task_id": task_id}, "task.cancel", {"id": task_id})

    def _build_tool_handlers(self) -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
        return {
            "mc_health": lambda a: _wrap_json_result(self.bridge.execute(lambda c: c.health())),
            "mc_state": lambda a: self._run_rpc_tool(
                "state",
                _compact_dict({"include_inventory": a.get("include_inventory")}),
                "state.snapshot",
                _compact_dict({"includeInventory": a.get("include_inventory")}),
            ),
            "mc_vitals": lambda a: self._run_rpc_tool("vitals", None, "player.vitals", {}),
            "mc_inventory": lambda a: self._run_rpc_tool(
                "inventory",
                _compact_dict({"include_tooltips": a.get("include_tooltips")}),
                "player.inventory",
                _compact_dict({"includeTooltips": a.get("include_tooltips")}),
            ),
            "mc_vision_capture": self._handle_vision_capture,
            "mc_vision_panorama": self._handle_vision_panorama,
            "mc_spatial_scan": lambda a: self._run_rpc_tool(
                "spatial_scan",
                _compact_dict({
                    "rx": a.get("rx", 8),
                    "ry": a.get("ry", 6),
                    "rz": a.get("rz", 8),
                    "compact": a.get("compact", True),
                }),
                "spatial.scan",
                _compact_dict({
                    "rx": a.get("rx", 8),
                    "ry": a.get("ry", 6),
                    "rz": a.get("rz", 8),
                    "cx": a.get("cx"),
                    "cy": a.get("cy"),
                    "cz": a.get("cz"),
                    "compact": a.get("compact", True),
                }),
            ),
            "mc_find_blocks": lambda a: self._run_rpc_tool(
                "find_blocks",
                _compact_dict({
                    "query": a.get("query"),
                    "category": a.get("category"),
                    "rx": a.get("rx", 16),
                    "ry": a.get("ry", 12),
                    "rz": a.get("rz", 16),
                    "limit": a.get("limit", 32),
                }),
                "spatial.find_blocks",
                _compact_dict({
                    "query": a.get("query"),
                    "category": a.get("category"),
                    "rx": a.get("rx", 16),
                    "ry": a.get("ry", 12),
                    "rz": a.get("rz", 16),
                    "limit": a.get("limit", 32),
                }),
            ),
            "mc_entities": lambda a: (
                self._run_rpc_tool(
                    "threats",
                    _compact_dict({"radius": a.get("radius", 48.0)}),
                    "entity.threats",
                    _compact_dict({"radius": a.get("radius", 48.0)}),
                )
                if a.get("threats_only")
                else self._run_rpc_tool(
                    "entities",
                    _compact_dict({
                        "radius": a.get("radius", 48.0),
                        "filter": a.get("filter"),
                        "limit": a.get("limit", 50),
                    }),
                    "entity.scan",
                    _compact_dict({
                        "radius": a.get("radius", 48.0),
                        "filter": a.get("filter"),
                        "limit": a.get("limit", 50),
                    }),
                )
            ),
            "mc_hazards": lambda a: self._run_rpc_tool(
                "hazards",
                _compact_dict({"radius": a.get("radius", 8)}),
                "hazard.scan",
                _compact_dict({"radius": a.get("radius", 8)}),
            ),
            "mc_raycast": lambda a: self._run_rpc_tool(
                "raycast",
                _compact_dict({
                    "distance": a.get("distance", 32.0),
                    "yaw": a.get("yaw"),
                    "pitch": a.get("pitch"),
                }),
                "raycast.probe",
                _compact_dict({
                    "distance": a.get("distance", 32.0),
                    "yaw": a.get("yaw"),
                    "pitch": a.get("pitch"),
                }),
            ),
            "mc_block_entity": lambda a: self._run_rpc_tool(
                "block_entity",
                {"x": a["x"], "y": a["y"], "z": a["z"]},
                "raycast.block_entity",
                {"x": a["x"], "y": a["y"], "z": a["z"]},
            ),
            "mc_capabilities": lambda a: self._run_rpc_tool(
                "capabilities",
                {"x": a["x"], "y": a["y"], "z": a["z"]},
                "raycast.capabilities",
                {"x": a["x"], "y": a["y"], "z": a["z"]},
            ),
            "mc_audio_recent": lambda a: self._run_rpc_tool(
                "audio_recent",
                _compact_dict({
                    "since": a.get("since", 0),
                    "limit": a.get("limit", 50),
                    "category": a.get("category"),
                    "min_volume": a.get("min_volume"),
                }),
                "audio.recent",
                _compact_dict({
                    "since": a.get("since", 0),
                    "limit": a.get("limit", 50),
                    "category": a.get("category"),
                    "minVolume": a.get("min_volume"),
                }),
            ),
            "mc_chat_recent": lambda a: self._run_rpc_tool(
                "chat_recent",
                _compact_dict({"since": a.get("since", 0), "limit": a.get("limit", 50)}),
                "chat.recent",
                _compact_dict({"since": a.get("since", 0), "limit": a.get("limit", 50)}),
            ),
            "mc_chat_send": lambda a: self._run_rpc_tool(
                "chat_send",
                {"msg": a["message"]},
                "chat.send",
                {"message": a["message"]},
            ),
            "mc_logs_recent": lambda a: self._run_rpc_tool(
                "logs_recent",
                _compact_dict({
                    "since": a.get("since", 0),
                    "limit": a.get("limit", 100),
                    "level": a.get("level"),
                    "search": a.get("search"),
                    "logger": a.get("logger"),
                }),
                "logs.recent",
                _compact_dict({
                    "since": a.get("since", 0),
                    "limit": a.get("limit", 100),
                    "level": a.get("level"),
                    "search": a.get("search"),
                    "logger": a.get("logger"),
                }),
            ),
            "mc_errors_recent": lambda a: self._run_rpc_tool(
                "errors_recent",
                _compact_dict({"since": a.get("since", 0), "limit": a.get("limit", 50)}),
                "errors.recent",
                _compact_dict({"since": a.get("since", 0), "limit": a.get("limit", 50)}),
            ),
            "mc_ui_inspect": lambda a: self._run_rpc_tool(
                "ui_inspect",
                _compact_dict({
                    "include_tooltips": a.get("include_tooltips", False),
                    "include_hidden": a.get("include_hidden", False),
                }),
                "ui.inspect",
                _compact_dict({
                    "includeTooltips": a.get("include_tooltips", False),
                    "includeHidden": a.get("include_hidden", False),
                }),
            ),
            "mc_ui_click": lambda a: self._run_rpc_tool(
                "ui_click",
                _compact_dict({
                    "x": a.get("x"),
                    "y": a.get("y"),
                    "widget_index": a.get("widget_index"),
                    "text": a.get("text"),
                    "class_contains": a.get("class_contains"),
                    "button": a.get("button", 0),
                    "double_click": a.get("double_click", False),
                }),
                "ui.click",
                _compact_dict({
                    "x": a.get("x"),
                    "y": a.get("y"),
                    "widgetIndex": a.get("widget_index"),
                    "text": a.get("text"),
                    "classContains": a.get("class_contains"),
                    "button": a.get("button", 0),
                    "doubleClick": a.get("double_click", False),
                }),
            ),
            "mc_ui_type": lambda a: self._run_rpc_tool(
                "ui_type",
                _compact_dict({
                    "text": a["text"],
                    "widget_index": a.get("widget_index"),
                    "target_text": a.get("target_text"),
                    "clear": a.get("clear", True),
                    "submit": a.get("submit", False),
                }),
                "ui.type",
                _compact_dict({
                    "text": a["text"],
                    "widgetIndex": a.get("widget_index"),
                    "targetText": a.get("target_text"),
                    "clear": a.get("clear", True),
                    "submit": a.get("submit", False),
                }),
            ),
            "mc_ui_key": lambda a: self._run_rpc_tool(
                "ui_key",
                _compact_dict({
                    "key": a["key"],
                    "action": a.get("action", "tap"),
                    "shift": a.get("shift", False),
                    "ctrl": a.get("ctrl", False),
                    "alt": a.get("alt", False),
                }),
                "ui.key",
                _compact_dict({
                    "key": a["key"],
                    "action": a.get("action", "tap"),
                    "shift": a.get("shift", False),
                    "ctrl": a.get("ctrl", False),
                    "alt": a.get("alt", False),
                }),
            ),
            "mc_ui_slot": lambda a: self._run_rpc_tool(
                "ui_slot",
                _compact_dict({
                    "slot_index": a["slot_index"],
                    "action": a.get("action", "pickup"),
                    "button": a.get("button", 0),
                    "wait_ticks": a.get("wait_ticks", 1),
                }),
                "ui.slot",
                _compact_dict({
                    "slotIndex": a["slot_index"],
                    "action": a.get("action", "pickup"),
                    "button": a.get("button", 0),
                    "waitTicks": a.get("wait_ticks", 1),
                }),
            ),
            "mc_ui_close": lambda a: self._run_rpc_tool("ui_close", {}, "ui.close", {}),
            "mc_ui_jei_search": lambda a: self._run_rpc_tool(
                "ui_jei_search",
                {"q": a["query"]},
                "ui.jei_search",
                {"query": a["query"]},
            ),
            "mc_move": self._handle_move,
            "mc_look_at": self._handle_look_at,
            "mc_nav_goto": lambda a: self._run_rpc_tool(
                "nav_goto",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "tolerance": a.get("tolerance", 1.0),
                    "allow_dig": a.get("allow_dig", False),
                    "allow_place": a.get("allow_place", False),
                    "allow_fly": a.get("allow_fly", False),
                }),
                "nav.goto",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "tolerance": a.get("tolerance", 1.0),
                    "allowDig": a.get("allow_dig", False),
                    "allowPlace": a.get("allow_place", False),
                    "allowFly": a.get("allow_fly", False),
                    "allowParkour": a.get("allow_parkour", True),
                    "avoidHazards": a.get("avoid_hazards", True),
                    "maxTicks": a.get("max_ticks", 600),
                }),
            ),
            "mc_nav_plan": lambda a: self._run_rpc_tool(
                "nav_plan",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "tolerance": a.get("tolerance", 1.0),
                    "allow_dig": a.get("allow_dig", False),
                    "allow_place": a.get("allow_place", False),
                    "allow_fly": a.get("allow_fly", False),
                }),
                "nav.plan",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "tolerance": a.get("tolerance", 1.0),
                    "allowDig": a.get("allow_dig", False),
                    "allowPlace": a.get("allow_place", False),
                    "allowFly": a.get("allow_fly", False),
                    "allowParkour": a.get("allow_parkour", True),
                    "avoidHazards": a.get("avoid_hazards", True),
                    "maxNodes": a.get("max_nodes", 4000),
                }),
            ),
            "mc_mine_block": lambda a: self._run_rpc_tool(
                "mine_block",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "force": a.get("force", False),
                }),
                "mine.block",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "force": a.get("force", False),
                }),
            ),
            "mc_mine_vein": lambda a: self._run_rpc_tool(
                "mine_vein",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "max_blocks": a.get("max_blocks", 32),
                    "force": a.get("force", False),
                }),
                "mine.vein",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "maxBlocks": a.get("max_blocks", 32),
                    "force": a.get("force", False),
                }),
            ),
            "mc_mine_check_safety": lambda a: self._run_rpc_tool(
                "mine_check_safety",
                {"x": a["x"], "y": a["y"], "z": a["z"]},
                "mine.check_safety",
                {"x": a["x"], "y": a["y"], "z": a["z"]},
            ),
            "mc_survival_status": lambda a: self._run_rpc_tool(
                "survival_status", {}, "survival.status", {}
            ),
            "mc_survival_configure": lambda a: self._run_rpc_tool(
                "survival_configure",
                _compact_dict({
                    "auto_eat": a.get("auto_eat"),
                    "eat_threshold": a.get("eat_threshold"),
                    "auto_armor": a.get("auto_armor"),
                    "auto_offhand": a.get("auto_offhand"),
                    "lava_rescue": a.get("lava_rescue"),
                    "mlg_fall": a.get("mlg_fall"),
                    "drowning_rescue": a.get("drowning_rescue"),
                    "creeper_reflex": a.get("creeper_reflex"),
                    "auto_torch": a.get("auto_torch"),
                }),
                "survival.configure",
                _compact_dict({
                    "autoEat": a.get("auto_eat"),
                    "eatThreshold": a.get("eat_threshold"),
                    "autoArmor": a.get("auto_armor"),
                    "autoOffhand": a.get("auto_offhand"),
                    "lavaRescue": a.get("lava_rescue"),
                    "mlgFall": a.get("mlg_fall"),
                    "drowningRescue": a.get("drowning_rescue"),
                    "creeperReflex": a.get("creeper_reflex"),
                    "autoTorch": a.get("auto_torch"),
                }),
            ),
            "mc_combat_engage": lambda a: self._run_rpc_tool(
                "combat_engage",
                _compact_dict({
                    "uuid": a.get("uuid"),
                    "entity_id": a.get("entity_id"),
                    "weapon_mode": a.get("weapon_mode", "auto"),
                    "max_ticks": a.get("max_ticks", 400),
                }),
                "combat.engage",
                _compact_dict({
                    "uuid": a.get("uuid"),
                    "entityId": a.get("entity_id"),
                    "weaponMode": a.get("weapon_mode", "auto"),
                    "maxTicks": a.get("max_ticks", 400),
                }),
            ),
            "mc_combat_shoot": lambda a: self._run_rpc_tool(
                "combat_shoot",
                _compact_dict({
                    "x": a.get("x"),
                    "y": a.get("y"),
                    "z": a.get("z"),
                    "uuid": a.get("uuid"),
                    "entity_id": a.get("entity_id"),
                    "rounds": a.get("rounds", 1),
                    "ads": a.get("ads", True),
                }),
                "combat.shoot",
                _compact_dict({
                    "x": a.get("x"),
                    "y": a.get("y"),
                    "z": a.get("z"),
                    "uuid": a.get("uuid"),
                    "entityId": a.get("entity_id"),
                    "rounds": a.get("rounds", 1),
                    "ads": a.get("ads", True),
                }),
            ),
            "mc_combat_reload": lambda a: self._run_rpc_tool(
                "combat_reload",
                _compact_dict({"wait": a.get("wait", True)}),
                "combat.reload",
                _compact_dict({"wait": a.get("wait", True)}),
            ),
            "mc_craft_plan": lambda a: self._run_rpc_tool(
                "craft_plan",
                {"item": a["item"], "count": a.get("count", 1)},
                "craft.plan",
                {"item": a["item"], "count": a.get("count", 1)},
            ),
            "mc_craft_execute": lambda a: self._run_rpc_tool(
                "craft_execute",
                _compact_dict({
                    "item": a["item"],
                    "count": a.get("count", 1),
                    "table_pos": a.get("table_pos"),
                }),
                "craft.execute",
                _compact_dict({
                    "item": a["item"],
                    "count": a.get("count", 1),
                    "tablePos": a.get("table_pos"),
                }),
            ),
            "mc_block_place": lambda a: self._run_rpc_tool(
                "block_place",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "item": a["item"],
                    "face": a.get("face"),
                    "sneak": a.get("sneak", False),
                }),
                "block.place",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "item": a["item"],
                    "face": a.get("face"),
                    "sneak": a.get("sneak", False),
                }),
            ),
            "mc_block_interact": lambda a: self._run_rpc_tool(
                "block_interact",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "face": a.get("face"),
                    "hand": a.get("hand", "main_hand"),
                    "assemble_clicks": a.get("assemble_clicks", 1),
                    "wait_screen_ticks": a.get("wait_screen_ticks", 20),
                }),
                "block.interact",
                _compact_dict({
                    "x": a["x"],
                    "y": a["y"],
                    "z": a["z"],
                    "face": a.get("face"),
                    "hand": a.get("hand", "main_hand"),
                    "assembleClicks": a.get("assemble_clicks", 1),
                    "waitScreenTicks": a.get("wait_screen_ticks", 20),
                }),
            ),
            "mc_schematic_inspect": lambda a: self._run_rpc_tool(
                "schematic_inspect",
                _compact_dict({"path": a.get("path"), "name": a.get("name")}),
                "schematic.inspect",
                _compact_dict({"path": a.get("path"), "name": a.get("name")}),
            ),
            "mc_schematic_build": lambda a: self._run_rpc_tool(
                "schematic_build",
                _compact_dict({
                    "path": a.get("path"),
                    "name": a.get("name"),
                    "origin_x": a["origin_x"],
                    "origin_y": a["origin_y"],
                    "origin_z": a["origin_z"],
                    "mode": a.get("mode", "test"),
                    "post_place_cmds": a.get("post_place_cmds"),
                }),
                "schematic.build",
                _compact_dict({
                    "path": a.get("path"),
                    "name": a.get("name"),
                    "originX": a["origin_x"],
                    "originY": a["origin_y"],
                    "originZ": a["origin_z"],
                    "x": a["origin_x"],
                    "y": a["origin_y"],
                    "z": a["origin_z"],
                    "mode": a.get("mode", "test"),
                    "postPlaceCmds": a.get("post_place_cmds"),
                }),
            ),
            "mc_factory_verify": lambda a: self._run_rpc_tool(
                "factory_verify",
                _compact_dict({
                    "checks": a.get("checks") or [],
                    "origin_x": a["origin_x"],
                    "origin_y": a["origin_y"],
                    "origin_z": a["origin_z"],
                    "settle_ticks": a.get("wait_ticks", 100),
                    "manifestName": a.get("manifest_name"),
                }),
                "factory.verify",
                _compact_dict({
                    "originX": a["origin_x"],
                    "originY": a["origin_y"],
                    "originZ": a["origin_z"],
                    "checks": a.get("checks") or [],
                    "settleTicks": a.get("wait_ticks", 100),
                    "waitTicks": a.get("wait_ticks", 100),
                    "manifestName": a.get("manifest_name"),
                }),
            ),
            "mc_knowledge_search": lambda a: self._run_rpc_tool(
                "knowledge_search",
                _compact_dict({
                    "q": a["query"],
                    "type": a.get("type", "all"),
                    "mod_id": a.get("mod_id"),
                    "limit": a.get("limit", 25),
                }),
                "knowledge.search",
                _compact_dict({
                    "q": a["query"],
                    "query": a["query"],
                    "type": a.get("type", "all"),
                    "modId": a.get("mod_id"),
                    "limit": a.get("limit", 25),
                }),
            ),
            "mc_knowledge_recipes": lambda a: (
                self._run_rpc_tool(
                    "knowledge_recipe_tree",
                    {"item": a["item"], "depth": int(a["depth"])},
                    "knowledge.recipe_tree",
                    {"item": a["item"], "depth": int(a["depth"])},
                )
                if int(a.get("depth") or 0) > 0
                else (
                    self._run_rpc_tool(
                        "knowledge_uses",
                        {"item": a["item"], "limit": a.get("limit", 25)},
                        "knowledge.uses",
                        {"item": a["item"], "limit": a.get("limit", 25)},
                    )
                    if a.get("uses")
                    else self._run_rpc_tool(
                        "knowledge_recipes",
                        _compact_dict({
                            "item": a["item"],
                            "type": a.get("type"),
                            "limit": a.get("limit", 25),
                        }),
                        "knowledge.recipes",
                        _compact_dict({
                            "item": a["item"],
                            "type": a.get("type"),
                            "limit": a.get("limit", 25),
                        }),
                    )
                )
            ),
            "mc_knowledge_playbook": lambda a: (
                self._run_rpc_tool(
                    "knowledge_playbook",
                    _compact_dict({"topic": a.get("topic"), "query": a.get("query")}),
                    "knowledge.playbook",
                    _compact_dict({"topic": a.get("topic"), "query": a.get("query")}),
                )
                if (a.get("topic") or a.get("query"))
                else self._run_rpc_tool("knowledge_topics", {}, "knowledge.topics", {})
            ),
            "mc_world_command": lambda a: self._run_rpc_tool(
                "world_command",
                _compact_dict({"cmd": a["command"], "wait_ticks": a.get("wait_ticks", 2)}),
                "world.command",
                _compact_dict({"command": a["command"], "waitTicks": a.get("wait_ticks", 2)}),
            ),
            "mc_world_status": lambda a: self._run_rpc_tool(
                "world_status", {}, "world.status", {}
            ),
            "mc_world_switch": self._handle_world_switch,
            "mc_task_status": self._handle_task_status,
            "mc_task_cancel": self._handle_task_cancel,
        }

    def _list_resources(self) -> list[dict[str, Any]]:
        return [
            {"uri": "oalgomind://health", "name": "Health", "description": "Live OalgoMind bridge health and uptime.", "mimeType": "application/json"},
            {"uri": "oalgomind://state", "name": "Unified State Snapshot", "description": "Compact player, world, UI, perf, threats, and alerts snapshot.", "mimeType": "application/json"},
            {"uri": "oalgomind://vitals", "name": "Player Vitals", "description": "Player position, health, hunger, air, XP, and mob effects.", "mimeType": "application/json"},
            {"uri": "oalgomind://inventory", "name": "Player Inventory", "description": "Hotbar, main inventory, armor, and offhand slots.", "mimeType": "application/json"},
            {"uri": "oalgomind://ui", "name": "Active UI Screen", "description": "Deep widget, EditBox, slot, and modded gauge snapshot.", "mimeType": "application/json"},
            {"uri": "oalgomind://hazards", "name": "Nearby Hazards", "description": "Lava, fire, falling blocks, drops, darkness, and explosives.", "mimeType": "application/json"},
            {"uri": "oalgomind://audio", "name": "Recent Audio", "description": "Recent spatialized sound events with bearing and category.", "mimeType": "application/json"},
            {"uri": "oalgomind://chat", "name": "Recent Chat", "description": "Recent incoming/outgoing chat and system messages.", "mimeType": "application/json"},
            {"uri": "oalgomind://logs", "name": "Recent Logs", "description": "Recent Log4j2 lines from Minecraft.", "mimeType": "application/json"},
            {"uri": "oalgomind://errors", "name": "CrashShield Errors", "description": "Recent deduplicated UI/BER/mod exceptions.", "mimeType": "application/json"},
            {"uri": "oalgomind://world", "name": "World Session Status", "description": "Current title/singleplayer/multiplayer world state.", "mimeType": "application/json"},
            {"uri": "oalgomind://playbook/index", "name": "Playbook Topics", "description": "Index of vanilla and OalgoCraft modpack playbooks.", "mimeType": "application/json"},
            {"uri": "oalgomind://frame/latest.png", "name": "Latest Frame (PNG)", "description": "Live screenshot from Minecraft render target.", "mimeType": "image/png"},
            {"uri": "oalgomind://schemas/tools", "name": "Universal Tool Schemas", "description": "OpenAI/Anthropic/Gemini/MCP tool schema bundle (works offline).", "mimeType": "application/json"},
        ]

    def _list_resource_templates(self) -> list[dict[str, Any]]:
        return [
            {
                "uriTemplate": "oalgomind://playbook/{topic}",
                "name": "Mod Playbook",
                "description": "Structured automation and gameplay guide for a specific topic or mod ID.",
                "mimeType": "application/json",
            },
            {
                "uriTemplate": "oalgomind://recipe/{item}",
                "name": "Item Recipes",
                "description": "Indexed recipes producing the URL-encoded item ID.",
                "mimeType": "application/json",
            },
            {
                "uriTemplate": "oalgomind://schematic/{name}",
                "name": "Schematic Metadata",
                "description": "Inspect parsed schematic dimensions, palette, and BOM.",
                "mimeType": "application/json",
            },
        ]

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "oalgomind://schemas/tools":
            return {
                "contents": [{
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(self.bundle, ensure_ascii=False, indent=2),
                }]
            }

        if uri == "oalgomind://frame/latest.png":
            b64, mime, _meta = self.bridge.execute(
                lambda c: _extract_image_from_payload(
                    c.rpc("vision.capture", {"format": "png", "includeBase64": True}),
                    "image/png",
                )
            )
            if not b64:
                raise RuntimeError("vision.capture returned no image bytes")
            return {"contents": [{"uri": uri, "mimeType": mime, "blob": b64}]}

        static_rpc_map: dict[str, tuple[str | None, str, dict[str, Any]]] = {
            "oalgomind://health": (None, "__HEALTH__", {}),
            "oalgomind://state": ("state", "state.snapshot", {}),
            "oalgomind://vitals": ("vitals", "player.vitals", {}),
            "oalgomind://inventory": ("inventory", "player.inventory", {}),
            "oalgomind://ui": ("ui_inspect", "ui.inspect", {}),
            "oalgomind://hazards": ("hazards", "hazard.scan", {"radius": 8}),
            "oalgomind://audio": ("audio_recent", "audio.recent", {"limit": 50}),
            "oalgomind://chat": ("chat_recent", "chat.recent", {"limit": 50}),
            "oalgomind://logs": ("logs_recent", "logs.recent", {"limit": 100}),
            "oalgomind://errors": ("errors_recent", "errors.recent", {"limit": 50}),
            "oalgomind://world": ("world_status", "world.status", {}),
            "oalgomind://playbook/index": (None, "knowledge.topics", {}),
        }
        if uri in static_rpc_map:
            sdk_method, rpc_method, params = static_rpc_map[uri]
            if rpc_method == "__HEALTH__":
                data = self.bridge.execute(lambda c: c.health())
            else:
                data = self.bridge.execute(
                    lambda c: _call_sdk_or_rpc(c, sdk_method, params, rpc_method, params)
                )
            return {
                "contents": [{
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(data, ensure_ascii=False, indent=2),
                }]
            }

        if uri.startswith("oalgomind://playbook/"):
            topic = urllib.parse.unquote(uri[len("oalgomind://playbook/"):])
            data = self.bridge.execute(
                lambda c: _call_sdk_or_rpc(c, "knowledge_playbook", {"topic": topic}, "knowledge.playbook", {"topic": topic})
            )
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}]}

        if uri.startswith("oalgomind://recipe/"):
            item = urllib.parse.unquote(uri[len("oalgomind://recipe/"):])
            data = self.bridge.execute(
                lambda c: _call_sdk_or_rpc(c, "knowledge_recipes", {"item": item}, "knowledge.recipes", {"item": item})
            )
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}]}

        if uri.startswith("oalgomind://schematic/"):
            name = urllib.parse.unquote(uri[len("oalgomind://schematic/"):])
            data = self.bridge.execute(
                lambda c: _call_sdk_or_rpc(c, "schematic_inspect", {"name": name}, "schematic.inspect", {"name": name})
            )
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}]}

        raise KeyError(f"Resource not found: {uri}")

    def _call_tool(self, name: str, arguments: Any) -> dict[str, Any]:
        handler = self._tool_handlers.get(name)
        if handler is None:
            raise KeyError(f"Unknown tool: {name}")
        if arguments is None:
            args: dict[str, Any] = {}
        elif isinstance(arguments, dict):
            args = arguments
        else:
            raise ValueError("Tool 'arguments' must be a JSON object")

        schema = self.tool_schemas[name]["inputSchema"]
        required = schema.get("required") or []
        missing = [k for k in required if k not in args or args[k] is None]
        if missing:
            return _text_result({
                "ok": False,
                "error": "MISSING_REQUIRED_ARGUMENTS",
                "tool": name,
                "missing": missing,
            }, is_error=True)

        try:
            return handler(args)
        except MinecraftUnavailableError as exc:
            return _text_result({
                "ok": False,
                "error": "MINECRAFT_UNREACHABLE",
                "tool": name,
                "message": str(exc),
                "hint": "Start Minecraft 26.4 with OalgoMind (e.g. python tools/launch_kay_oalgomind.py) and confirm .oalgomind-session.json exists.",
            }, is_error=True)
        except Exception as exc:
            _log(f"Tool '{name}' failed: {exc}\n{traceback.format_exc()}")
            return _text_result({
                "ok": False,
                "error": "TOOL_EXECUTION_ERROR",
                "tool": name,
                "message": str(exc),
            }, is_error=True)

    def handle_request(self, req: Any) -> dict[str, Any] | None:
        if not isinstance(req, dict):
            return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")

        req_id = req.get("id")
        is_notification = "id" not in req
        method = req.get("method")
        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return _jsonrpc_error(req_id, -32600, "Invalid Request: missing string 'method'")

        params = req.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            if is_notification:
                return None
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected JSON object")

        # Notifications produce zero stdout output
        if is_notification or method.startswith("notifications/"):
            if method == "notifications/initialized":
                _log("MCP client initialized notification received")
            elif method == "notifications/cancelled":
                _log(f"Client cancelled request: {params.get('requestId')}")
            return None

        if method == "initialize":
            client_proto = str(params.get("protocolVersion") or "")
            proto = client_proto if client_proto in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            return _jsonrpc_result(req_id, {
                "protocolVersion": proto,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
                "instructions": (
                    "OalgoMind controls Minecraft 26.4 / OalgoCraft. Start with mc_health or mc_state. "
                    "Use mc_vision_capture to see the rendered frame, mc_spatial_scan / mc_hazards / mc_audio_recent "
                    "for spatial and hearing awareness, mc_mine_check_safety before mining, and mc_knowledge_playbook "
                    "for modpack-specific automation (Create, Mekanism, AE2, Oritech, TaCZ, etc.)."
                ),
            })

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": self.mcp_tools})

        if method == "tools/call":
            tool_name = params.get("name")
            if not isinstance(tool_name, str) or not tool_name:
                return _jsonrpc_error(req_id, -32602, "Invalid params: missing tool 'name'")
            if tool_name not in self._tool_handlers:
                return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name}")
            try:
                result = self._call_tool(tool_name, params.get("arguments"))
                return _jsonrpc_result(req_id, result)
            except ValueError as exc:
                return _jsonrpc_error(req_id, -32602, str(exc))

        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": self._list_resources()})

        if method == "resources/templates/list":
            return _jsonrpc_result(req_id, {"resourceTemplates": self._list_resource_templates()})

        if method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri, str) or not uri:
                return _jsonrpc_error(req_id, -32602, "Invalid params: missing resource 'uri'")
            try:
                return _jsonrpc_result(req_id, self._read_resource(uri))
            except KeyError as exc:
                return _jsonrpc_error(req_id, -32002, str(exc))
            except MinecraftUnavailableError as exc:
                return _jsonrpc_error(req_id, -32000, str(exc))
            except Exception as exc:
                _log(f"Resource '{uri}' failed: {exc}")
                return _jsonrpc_error(req_id, -32000, f"Failed to read resource {uri}: {exc}")

        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")

    def serve_stdio(self) -> int:
        _log(f"Starting {SERVER_NAME} MCP server v{SERVER_VERSION} ({len(self.mcp_tools)} tools)")
        stdin_buf = sys.stdin.buffer
        for raw_line in stdin_buf:
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                text = stripped.decode("utf-8")
            except UnicodeDecodeError as exc:
                _write_jsonrpc(_jsonrpc_error(None, -32700, f"Parse error: invalid UTF-8 ({exc})"))
                continue

            try:
                msg = json.loads(text)
            except json.JSONDecodeError as exc:
                _write_jsonrpc(_jsonrpc_error(None, -32700, f"Parse error: {exc.msg}"))
                continue

            if isinstance(msg, list):
                if not msg:
                    _write_jsonrpc(_jsonrpc_error(None, -32600, "Invalid Request: empty batch"))
                    continue
                responses = []
                for item in msg:
                    resp = self.handle_request(item)
                    if resp is not None:
                        responses.append(resp)
                if responses:
                    _write_jsonrpc(responses)
                continue

            resp = self.handle_request(msg)
            if resp is not None:
                _write_jsonrpc(resp)

        _log("EOF on stdin; shutting down cleanly")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="OalgoMind universal MCP JSON-RPC 2.0 stdio server."
    )
    parser.add_argument("--game-dir", default=None, help="Minecraft game directory containing .oalgomind-session.json.")
    parser.add_argument("--url", default=None, help="Explicit OalgoMind HTTP base URL (e.g. http://127.0.0.1:28765).")
    parser.add_argument("--token", default=None, help="Explicit Bearer token (prefer session auto-discovery or OALGOMIND_TOKEN env var).")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP request timeout in seconds.")
    parser.add_argument("--list-tools", action="store_true", help="Print registered tool names as JSON to stderr and exit 0.")
    args = parser.parse_args(argv)

    bridge = SessionBridge(
        game_dir=args.game_dir,
        url=args.url,
        token=args.token,
        timeout=args.timeout,
    )
    server = OalgoMindMcpServer(bridge)

    if args.list_tools:
        names = [t["name"] for t in server.mcp_tools]
        sys.stderr.write(json.dumps({"count": len(names), "tools": names}, indent=2) + "\n")
        sys.stderr.flush()
        return 0

    try:
        return server.serve_stdio()
    except KeyboardInterrupt:
        _log("Interrupted; exiting cleanly")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
