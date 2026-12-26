#!/usr/bin/env python3
"""Master Golden Pass #5 orchestrator for the local MC 26.4 client:
  1. Audit game/mods JARs (optional --sync-bundle-dir / --w3-stage-dir; never overwrites by default!)
  2. Launch MC 26.4 to Title Screen -> verify Distant Horizons Config GUI (DhConfigScreen,
     non-empty ConfigListWidget childCount>=1, nested widgets, Back/Done footer, ModList fallback,
     0 VerifyError -> p0_dh_config_open.png)
  3. Create fresh superflat world OalgoMind_QA_Pass5 + install 63-schematic oalgolab datapack
     + wait until integrated server actively ticks (post-/reload readiness!)
  4. Verify Functional Storage close-ups in a forceloaded rendered chunk
     (Oak Drawer 2x2 -> p0_fs_oak_drawer.png, Compacting Drawer -> p0_fs_compacting_drawer.png)
  5. Verify fresh Engineer's Hammer forming + live pressing/crushing on IE Metal Press & Crusher
     (TP polling via player.vitals, client chunk streaming, capacitor at (-48,-58,101), single
     iron_ingot drop at (-59.5,-58.6,100.5), real plate_iron + gravel verification, clear framing)
  6. Run ALL 5 factory suites (d1_d3, d4_d8, d9_d11, d12_d14, d15_d20) = 63 tech schematics
     with live MC-death fast-abort monitoring (aborts immediately on WinError 10061 / dead PID!)
  7. Run 48-chunk continuous flight test across D1..D20 AFTER suites so built factories are visible
  8. Audit latest.log, crash-reports/, errors.recent -> write summary_pass5.json -> stop MC cleanly
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from oalgomind_sdk import OalgoMindClient  # noqa: E402
from run_all_qa import (  # noqa: E402
    ALL_SUITES,
    DEFAULT_GAME_DIR,
    TOOLS_DIR,
    SuiteSpec,
    ensure_world_and_datapack,
    list_crash_reports,
    log,
    run_launcher,
    summarize_suite_report,
    wait_for_client,
    wait_for_title_screen_ready,
)

PASS5_OUT = REPO_ROOT / "qa_outputs" / "pass5"
KEY_JAR_PREFIXES = (
    "Create-Suite",
    "Titanium-Suite",
    "RefinedStorage-Suite",
    "DistantHorizons",
    "pointblank",
    "SkyAesthetics",
    "ImmersiveEngineering",
    "oalgomind",
    "_oalgomind",
    "oalgocraft-client",
    "oalgocraft-core",
    "Sodium",
    "goety",
)

DH_TEXTURED_BTN_CLASS = "com.seibel.distanthorizons.common.wrappers.gui.TexturedButtonWidget"
OPTIONS_EXACT_LABELS = frozenset({"options...", "options", "opzioni...", "opzioni", "menu.options"})
OPTIONS_EXCLUDE_TOKENS = (
    "accessibility",
    "accessibilit",
    "language",
    "lingua",
    "settings",
    "sound",
    "video",
    "control",
    "skin",
    "chat",
    "music",
    "mouse",
    "friends",
    "realms",
    "quit",
    "mods",
    "advancement",
    "stat",
    "feedback",
    "bug",
    "lan",
    "return",
    "save",
    "disconnect",
)
DH_BTN_EXCLUDE_TOKENS = (
    "accessibility",
    "accessibilit",
    "language",
    "lingua",
    "credit",
    "font",
    "narrator",
    "replay",
    "shader",
    "resource pack",
    "mod",
)
DEATH_LOG_MARKERS = (
    "winerror 10061",
    "connection refused",
    "rifiuto persistente del computer di destinazione",
)
BASE_MENU_CLASSES = ("IceAndFireMainMenu", "TitleScreen", "PauseScreen")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit_or_sync_mods(
    game_dir: Path,
    sync_bundle_dir: Path | None = None,
    w3_stage_dir: Path | None = None,
) -> dict[str, Any]:
    mods_dir = game_dir / "mods"
    synced: list[str] = []

    if sync_bundle_dir is not None:
        for src in sorted(sync_bundle_dir.glob("*.jar")):
            dst = mods_dir / src.name
            h_src = _sha256_file(src)
            h_dst = _sha256_file(dst) if dst.is_file() else ""
            if h_src != h_dst:
                dst.write_bytes(src.read_bytes())
                synced.append(src.name)
                log(f"[SYNC] {src.name} -> game/mods ({h_src[:12]})")

    if w3_stage_dir is not None:
        for src in sorted(w3_stage_dir.rglob("*.jar")):
            dst = mods_dir / src.name
            h_src = _sha256_file(src)
            h_dst = _sha256_file(dst) if dst.is_file() else ""
            if h_src != h_dst:
                dst.write_bytes(src.read_bytes())
                synced.append(f"w3-stage/{src.name}")
                log(f"[SYNC W3] {src.name} -> game/mods ({h_src[:12]})")

    jars = sorted(mods_dir.glob("*.jar"))
    key_hashes: dict[str, str] = {}
    for jar in jars:
        if any(jar.name.startswith(pfx) for pfx in KEY_JAR_PREFIXES):
            key_hashes[jar.name] = _sha256_file(jar)[:16]
    log(f"[MODS] {len(jars)} JARs in {mods_dir} (synced={len(synced)})")
    for name, h in key_hashes.items():
        log(f"  {name}: {h}")
    return {"jar_count": len(jars), "synced": synced, "key_hashes": key_hashes}


def _wlabel(w: dict[str, Any]) -> str:
    return str(w.get("message") or w.get("value") or w.get("hint") or w.get("text") or "").strip()


def _wclass(w: dict[str, Any]) -> str:
    return str(w.get("class") or w.get("simpleClass") or w.get("className") or "")


def _click_widget(client: OalgoMindClient, w: dict[str, Any]) -> None:
    cx = int(w.get("centerX", int(w["x"]) + int(w["width"]) // 2))
    cy = int(w.get("centerY", int(w["y"]) + int(w["height"]) // 2))
    client.ui_click(x=cx, y=cy, button=0)


def _poll_screen(
    client: OalgoMindClient,
    pred: Any,
    timeout_s: float = 4.0,
    interval_s: float = 0.2,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = client.ui_inspect()
        if pred(last):
            return last
        time.sleep(interval_s)
    return last


def _send_escape_to_mc_window(game_dir: Path) -> bool:
    """Fallback VK_ESCAPE directly to Minecraft's GLFW window when opening PauseScreen."""
    try:
        state_file = game_dir / ".oalgomind-launcher.json"
        if not state_file.is_file():
            return False
        pid = int(json.loads(state_file.read_text(encoding="utf-8")).get("minecraft_pid") or 0)
        if pid <= 0:
            return False
        user32 = ctypes.windll.user32
        target_hwnds: list[int] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def enum_cb(hwnd: int, _lparam: int) -> bool:
            wpid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid and user32.IsWindowVisible(hwnd):
                target_hwnds.append(int(hwnd))
            return True

        user32.EnumWindows(enum_cb, 0)
        if not target_hwnds:
            return False
        hwnd = target_hwnds[0]
        user32.PostMessageW(hwnd, 0x0100, 0x1B, (0x01 << 16) | 1)
        time.sleep(0.08)
        user32.PostMessageW(hwnd, 0x0101, 0x1B, (1 << 31) | (1 << 30) | (0x01 << 16) | 1)
        return True
    except Exception as exc:
        log(f"  [_send_escape_to_mc_window err] {exc}")
        return False


def _read_mc_pid(game_dir: Path) -> int:
    state_file = game_dir / ".oalgomind-launcher.json"
    if not state_file.is_file():
        return 0
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return int(data.get("minecraft_pid") or 0)
    except Exception:
        return 0


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    if sys.platform != "win32":
        return True
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _read_health_url(game_dir: Path) -> str:
    sess = game_dir / ".oalgomind-session.json"
    if not sess.is_file():
        return ""
    try:
        data = json.loads(sess.read_text(encoding="utf-8"))
        host = str(data.get("host") or "127.0.0.1")
        port = int(data.get("httpPort") or data.get("port") or 28765)
        return f"http://{host}:{port}/health"
    except Exception:
        return ""


def _probe_health_once(health_url: str, timeout_s: float = 2.5) -> bool:
    if not health_url:
        return True
    try:
        with urllib.request.urlopen(health_url, timeout=timeout_s) as resp:
            return 200 <= int(resp.status) < 500
    except Exception:
        return False


def _is_mc_dead(mc_pid: int, health_url: str, quick_probes: int = 2) -> tuple[bool, str]:
    if mc_pid > 0 and not _is_pid_alive(mc_pid):
        return True, f"minecraft_pid={mc_pid} exited"
    for i in range(quick_probes):
        if _probe_health_once(health_url, timeout_s=2.5):
            return False, ""
        if i + 1 < quick_probes:
            time.sleep(1.0)
    return True, f"health probe failed {quick_probes}x ({health_url})"


def run_suite_monitored(
    spec: SuiteSpec,
    game_dir: Path,
    out_root: Path,
    only_filter: str | None,
    timeout_s: float = 1800.0,
) -> dict[str, Any]:
    """Run a QA suite subprocess and abort immediately if MC dies (WinError 10061 / dead PID)."""
    out_dir = out_root / spec.rel_out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-u",
        str(TOOLS_DIR / spec.script),
        "--game-dir", str(game_dir),
        "--out-dir", str(out_dir),
        *spec.extra_args,
    ]
    if only_filter and spec.supports_only:
        cmd.extend(["--only", only_filter])

    mc_pid = _read_mc_pid(game_dir)
    health_url = _read_health_url(game_dir)
    log(f"=== Running suite [{spec.key}] (monitored pid={mc_pid}): {' '.join(cmd)} ===")
    t0 = time.monotonic()
    stdout_log = out_dir / "_runner_stdout.log"

    lines: list[str] = []
    lines_lock = threading.Lock()
    conn_marker_evt = threading.Event()
    marker_line: list[str] = []

    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    def _reader() -> None:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            with lines_lock:
                lines.append(line)
            low = line.lower()
            if not conn_marker_evt.is_set() and any(m in low for m in DEATH_LOG_MARKERS):
                marker_line.append(line[:220])
                conn_marker_evt.set()

    reader_t = threading.Thread(target=_reader, daemon=True)
    reader_t.start()

    mc_dead = False
    abort_reason = ""
    consecutive_health_fails = 0
    next_health_check = time.monotonic() + 5.0

    while proc.poll() is None:
        elapsed_now = time.monotonic() - t0
        if elapsed_now >= timeout_s:
            abort_reason = f"suite timeout after {timeout_s:.0f}s"
            log(f"  [ABORT {spec.key}] {abort_reason} — terminating subprocess")
            proc.terminate()
            break

        if mc_pid > 0 and not _is_pid_alive(mc_pid):
            mc_dead = True
            abort_reason = f"minecraft_pid={mc_pid} exited"
            log(f"  [ABORT {spec.key}] MC died ({abort_reason}) — terminating subprocess immediately!")
            proc.terminate()
            break

        if conn_marker_evt.is_set():
            dead_now, why = _is_mc_dead(mc_pid, health_url, quick_probes=2)
            if dead_now:
                mc_dead = True
                hit = marker_line[0] if marker_line else "connection refused"
                abort_reason = f"{why} (marker={hit})"
                log(f"  [ABORT {spec.key}] MC died ({abort_reason}) — terminating subprocess immediately!")
                proc.terminate()
                break
            conn_marker_evt.clear()
            marker_line.clear()

        now = time.monotonic()
        if now >= next_health_check:
            next_health_check = now + 5.0
            if _probe_health_once(health_url, timeout_s=2.5):
                consecutive_health_fails = 0
            else:
                consecutive_health_fails += 1
                if consecutive_health_fails >= 3:
                    mc_dead = True
                    abort_reason = f"health endpoint unreachable {consecutive_health_fails}x ({health_url})"
                    log(f"  [ABORT {spec.key}] MC died ({abort_reason}) — terminating subprocess immediately!")
                    proc.terminate()
                    break

        time.sleep(1.0)

    if proc.poll() is None:
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)
    reader_t.join(timeout=3.0)

    elapsed = round(time.monotonic() - t0, 2)
    with lines_lock:
        captured = list(lines)
    stdout_log.write_text("\n".join(captured), encoding="utf-8")

    for line in captured[-20:]:
        print(f"  [{spec.key}] {line}", flush=True)

    exit_code = int(proc.returncode if proc.returncode is not None else -1)
    if abort_reason and exit_code == 0:
        exit_code = -1

    report_path = out_dir / spec.report_file
    report_summary = summarize_suite_report(spec, report_path)
    log(f"=== Suite [{spec.key}] finished: exit={exit_code} elapsed={elapsed}s mcDead={mc_dead} ===")
    out: dict[str, Any] = {
        "key": spec.key,
        "script": spec.script,
        "exitCode": exit_code,
        "elapsedSeconds": elapsed,
        "mcDead": mc_dead,
        "outDir": str(out_dir),
        "stdoutLog": str(stdout_log),
        "report": report_summary,
    }
    if abort_reason:
        out["abortReason"] = abort_reason
    return out


def _clear_if_nonempty(client: OalgoMindClient) -> bool:
    try:
        inv = client.inventory(include_tooltips=False)
    except Exception:
        inv = {}
    has_items = False
    if isinstance(inv, dict):
        for key in ("items", "hotbar", "main", "offhand"):
            entries = inv.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict):
                        iid = str(entry.get("itemId") or entry.get("id") or entry.get("item") or "").lower()
                        if iid and iid != "minecraft:air":
                            has_items = True
                            break
            if has_items:
                break
    if has_items:
        client.rpc("world.command", {"command": "clear @s", "waitTicks": 2})
    return has_items


def _extract_player_pos(client: OalgoMindClient) -> tuple[float, float, float] | None:
    candidates: list[dict[str, Any]] = []
    try:
        vit = client.vitals()
        if isinstance(vit, dict):
            for sub in ("position", "pos"):
                if isinstance(vit.get(sub), dict):
                    candidates.append(vit[sub])
            candidates.append(vit)
            if isinstance(vit.get("player"), dict):
                candidates.append(vit["player"])
    except Exception:
        pass
    if not candidates:
        try:
            st = client.state(include_inventory=False)
            if isinstance(st, dict) and isinstance(st.get("player"), dict):
                p = st["player"]
                for sub in ("position", "pos"):
                    if isinstance(p.get(sub), dict):
                        candidates.append(p[sub])
                candidates.append(p)
        except Exception:
            pass
    for c in candidates:
        if all(isinstance(c.get(k), (int, float)) for k in ("x", "y", "z")):
            return float(c["x"]), float(c["y"]), float(c["z"])
    return None


def _wait_server_ready(client: OalgoMindClient, timeout_s: float = 60.0) -> bool:
    """Wait until the integrated server actively advances ticks (avoids /reload stall TP races)."""
    try:
        client.rpc("world.dismiss_pause", {})
    except Exception:
        pass
    deadline = time.monotonic() + timeout_s
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        try:
            resp = client.rpc("world.command", {"command": "list", "waitTicks": 5})
            waited = int(resp.get("waitedTicks") or 0) if isinstance(resp, dict) else 0
            if resp.get("ok") and waited >= 1:
                log(f"  [SERVER READY] integrated server ticking (waitedTicks={waited}, attempt={attempt})")
                return True
            log(f"  [SERVER WAIT {attempt}] waitedTicks={waited} (server still reloading/paused?)")
        except Exception as exc:
            log(f"  [SERVER WAIT {attempt}] err={exc}")
        time.sleep(1.5)
    log(f"  [SERVER WAIT] timed out after {timeout_s:.0f}s")
    return False


def _tp_and_verify(
    client: OalgoMindClient,
    px: float,
    py: float,
    pz: float,
    tx: float,
    ty: float,
    tz: float,
    settle: float = 0.8,
    max_attempts: int = 5,
    tol: float = 3.0,
    wait_ticks: int = 15,
) -> tuple[bool, tuple[float, float, float] | None, Any]:
    try:
        client.rpc("world.dismiss_pause", {})
    except Exception:
        pass
    dx, dy, dz = tx - px, ty - (py + 1.62), tz - pz
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = max(-89.0, min(89.0, math.degrees(-math.atan2(dy, max(math.hypot(dx, dz), 1e-6)))))
    last_resp: Any = None
    last_pos: tuple[float, float, float] | None = None
    for attempt in range(max_attempts):
        last_resp = client.rpc(
            "world.command",
            {
                "command": f"tp @s {px:.2f} {py:.2f} {pz:.2f} {yaw:.2f} {pitch:.2f}",
                "waitTicks": wait_ticks,
            },
        )
        time.sleep(max(0.4, settle if attempt == 0 else 0.7))
        last_pos = _extract_player_pos(client)
        if last_pos is not None:
            dist = math.dist(last_pos, (px, py, pz))
            if dist <= tol:
                try:
                    client.rpc("aim.look_at", {"x": tx, "y": ty, "z": tz, "instant": True})
                except Exception:
                    pass
                return True, last_pos, last_resp
            log(
                f"  [TP retry {attempt + 1}/{max_attempts}] pos={last_pos} target=({px:.2f},{py:.2f},{pz:.2f}) "
                f"dist={dist:.2f} > {tol} waitedTicks={last_resp.get('waitedTicks') if isinstance(last_resp, dict) else '?'}"
            )
        else:
            log(f"  [TP retry {attempt + 1}/{max_attempts}] could not read player pos from player.vitals/state")
    return False, last_pos, last_resp


def _wait_blocks_loaded(
    client: OalgoMindClient,
    coords: list[tuple[int, int, int]],
    require_non_air: bool = True,
    timeout_s: float = 8.0,
) -> dict[tuple[int, int, int], dict[str, Any]]:
    deadline = time.monotonic() + timeout_s
    last: dict[tuple[int, int, int], dict[str, Any]] = {}
    while time.monotonic() < deadline:
        all_ready = True
        for c in coords:
            b = client.block_at(c[0], c[1], c[2])
            last[c] = b
            bid = str(b.get("id") or b.get("blockId") or "")
            unloaded = b.get("code") == "CHUNK_UNLOADED" or not bid or bid == "minecraft:void_air"
            if unloaded or (require_non_air and bid == "minecraft:air"):
                all_ready = False
        if all_ready:
            return last
        time.sleep(0.3)
    return last


def _find_options_button(widgets: list[dict[str, Any]], screen_class: str, screen_width: int) -> dict[str, Any] | None:
    """Match Options... strictly without ever matching 'Accessibility Settings...'."""
    # 1. Exact label match (EN / IT / translation key)
    exact = next(
        (w for w in widgets if _wlabel(w).lower() in OPTIONS_EXACT_LABELS and w.get("active", True)),
        None,
    )
    if exact is not None:
        return exact

    # 2. Geometry fallback on TitleScreen / IceAndFireMainMenu / PauseScreen (left 98x20 button)
    if screen_width > 0:
        is_main = "TitleScreen" in screen_class or "IceAndFireMainMenu" in screen_class
        is_pause = "PauseScreen" in screen_class
        if is_main:
            geom = next(
                (
                    w for w in widgets
                    if w.get("kind") == "button"
                    and int(w.get("width", 0)) == 98
                    and int(w.get("height", 0)) == 20
                    and abs(int(w.get("x", -9999)) - (screen_width // 2 - 100)) <= 4
                    and w.get("active", True)
                    and not any(bad in _wlabel(w).lower() for bad in OPTIONS_EXCLUDE_TOKENS)
                ),
                None,
            )
            if geom is not None:
                return geom
        elif is_pause:
            geom = next(
                (
                    w for w in widgets
                    if w.get("kind") == "button"
                    and int(w.get("width", 0)) == 98
                    and int(w.get("height", 0)) == 20
                    and abs(int(w.get("x", -9999)) - (screen_width // 2 - 102)) <= 6
                    and w.get("active", True)
                    and not any(bad in _wlabel(w).lower() for bad in OPTIONS_EXCLUDE_TOKENS)
                ),
                None,
            )
            if geom is not None:
                return geom

    # 3. Guarded localized fallback (never 'settings'!)
    return next(
        (
            w for w in widgets
            if any(tok in _wlabel(w).lower() for tok in ("option", "opzioni"))
            and not any(bad in _wlabel(w).lower() for bad in OPTIONS_EXCLUDE_TOKENS)
            and w.get("active", True)
        ),
        None,
    )


def _find_dh_options_button(o_widgets: list[dict[str, Any]], screen_width: int) -> dict[str, Any] | None:
    """Locate DH's 20x20 TexturedButtonWidget on OptionsScreen (message is Component.empty())."""
    # 1. Exact DH TexturedButtonWidget class (verified in MixinOptionsScreen.class)
    by_class = next((w for w in o_widgets if _wclass(w) == DH_TEXTURED_BTN_CLASS), None)
    if by_class is not None:
        return by_class

    # 2. Explicit DH token in widget JSON (title/tooltip/hint/class/message)
    by_token = next(
        (
            w for w in o_widgets
            if any(tok in json.dumps(w).lower() for tok in ("distanthorizons.title", "distant horizons", "distanthorizons"))
        ),
        None,
    )
    if by_token is not None:
        return by_token

    # 3. 20x20 header/FOV/Online/Controls button fallback (excluding accessibility/language/credits/etc.)
    candidates = [
        w for w in o_widgets
        if int(w.get("width", 0)) == 20
        and int(w.get("height", 0)) == 20
        and w.get("active", True)
        and not any(bad in (_wlabel(w) + " " + _wclass(w)).lower() for bad in DH_BTN_EXCLUDE_TOKENS)
    ]
    if not candidates:
        return None
    if screen_width > 0:
        header_target_x = screen_width // 2 - 180
        # Prefer DH header placement (width/2 - 180, y <= 60) or right beside Online/Controls/FOV
        candidates.sort(
            key=lambda w: (
                0 if int(w.get("y", 999)) <= 60 else 1,
                abs(int(w.get("x", 0)) - header_target_x),
                int(w.get("y", 999)),
            )
        )
    return candidates[0]


def verify_dh_config_on_title(
    client: OalgoMindClient,
    out_dir: Path,
    *,
    allow_in_world_pause: bool = True,
    game_dir: Path | None = None,
) -> dict[str, Any]:
    log("=== P0 CHECK: Distant Horizons Config GUI (Title/Pause -> Options... -> DH / ModList fallback) ===")
    last_seq = client.rpc("logs.recent", {"limit": 20}).get("lastSeq", 0)
    opened_pause_here = False

    def _is_base_screen(i: dict[str, Any]) -> bool:
        return bool(i.get("widgets")) and any(t in str(i.get("screenClass") or "") for t in BASE_MENU_CLASSES)

    insp0 = _poll_screen(client, _is_base_screen, timeout_s=3.0)
    if not _is_base_screen(insp0) and allow_in_world_pause:
        try:
            wst = client.world_status()
        except Exception:
            wst = {}
        if wst.get("inWorld") or wst.get("hasPlayer"):
            log("  In-world with no PauseScreen open — sending ESC to open PauseScreen...")
            try:
                client.ui_key("escape")
            except Exception:
                pass
            insp0 = _poll_screen(client, _is_base_screen, timeout_s=2.5)
            if not _is_base_screen(insp0) and game_dir is not None:
                _send_escape_to_mc_window(game_dir)
                insp0 = _poll_screen(client, _is_base_screen, timeout_s=3.0)
            opened_pause_here = "PauseScreen" in str(insp0.get("screenClass") or "")
        else:
            insp0 = _poll_screen(client, _is_base_screen, timeout_s=5.0)

    sc0 = str(insp0.get("screenClass") or "")
    widgets0 = insp0.get("widgets") or []
    sw = int(insp0.get("screenWidth") or insp0.get("width") or 0)
    log(f"  Base screen: {sc0} width={sw} widgets={len(widgets0)} openedPause={opened_pause_here}")
    for idx, w in enumerate(widgets0[:20]):
        log(f"    [{idx}] {_wclass(w)} kind={w.get('kind')} ({w.get('x')},{w.get('y')} {w.get('width')}x{w.get('height')}) msg={_wlabel(w)!r}")

    def is_dh_screen(i: dict[str, Any]) -> bool:
        sc = str(i.get("screenClass") or "")
        ttl = str(i.get("title") or "").lower()
        return "DhConfigScreen" in sc or "ClassicConfigGUI" in sc or "distant horizons" in ttl

    def close_back_to_base() -> None:
        client.ui_key("escape")
        _poll_screen(client, _is_base_screen, timeout_s=3.0)

    def cleanup_pause_if_needed() -> None:
        if opened_pause_here:
            try:
                client.rpc("world.dismiss_pause", {})
            except Exception:
                client.ui_key("escape")
            time.sleep(0.3)

    def finalize_dh(dh_insp: dict[str, Any], route_used: str) -> dict[str, Any]:
        sc = str(dh_insp.get("screenClass") or "")
        title = str(dh_insp.get("title") or "")
        widgets = dh_insp.get("widgets") or []
        list_children = [int(w.get("childCount", 0)) for w in widgets if w.get("kind") == "list"]
        max_list_children = max(list_children) if list_children else 0
        nested_count = sum(
            1 for w in widgets
            if int(w.get("depth", 0)) >= 1
            and (_wlabel(w) != "" or w.get("kind") in ("button", "cycle_button", "edit_box", "slider", "checkbox"))
        )
        has_footer = any(any(k in _wlabel(w).lower() for k in ("done", "back", "fatto", "indietro")) for w in widgets)
        shot_path = out_dir / "p0_dh_config_open.png"
        client.screenshot(path=shot_path, fmt="png")
        log(
            f"  DH screen ({route_used}): {sc} title={title!r} widgets={len(widgets)} "
            f"listChildCount={max_list_children} nested={nested_count} footer={has_footer} -> {shot_path.name}"
        )
        # Close DH config via ESC (verifies onClose() has 0 VerifyError)
        client.ui_key("escape")
        after_esc = _poll_screen(client, lambda i: str(i.get("screenClass") or "") != sc, timeout_s=3.0)
        if after_esc.get("open") and not any(t in str(after_esc.get("screenClass") or "") for t in BASE_MENU_CLASSES):
            client.ui_key("escape")
            _poll_screen(client, _is_base_screen, timeout_s=3.0)
        cleanup_pause_if_needed()
        logs_dh = client.rpc("logs.recent", {"since": last_seq, "limit": 300}).get("entries", [])
        dh_errs = [e for e in logs_dh if "VerifyError" in str(e) or str(e.get("level", "")).upper() in ("ERROR", "FATAL")]
        passed = (
            is_dh_screen(dh_insp)
            and len(widgets) >= 6
            and max_list_children >= 1
            and nested_count >= 1
            and has_footer
            and len(dh_errs) == 0
        )
        log(f"  DH Config verdict: passed={passed} route={route_used} widgets={len(widgets)} listChildren={max_list_children} nested={nested_count} errors={len(dh_errs)}")
        return {
            "passed": passed,
            "route_used": route_used,
            "baseScreen": sc0,
            "screenClass": sc,
            "title": title,
            "widgetCount": len(widgets),
            "listChildCount": max_list_children,
            "nestedWidgetCount": nested_count,
            "hasFooterButtons": has_footer,
            "sampleWidgets": [_wlabel(w) or _wclass(w) for w in widgets[:25]],
            "afterEscScreen": after_esc.get("screenClass"),
            "errors": dh_errs,
            "screenshot": str(shot_path),
        }

    # Route 1: Base screen (Title / IceAndFireMainMenu / PauseScreen) -> Options... -> DH TexturedButtonWidget
    opt_btn = _find_options_button(widgets0, sc0, sw)
    if opt_btn is not None:
        log(f"  Clicking Options button: class={_wclass(opt_btn)} ({opt_btn.get('x')},{opt_btn.get('y')} {opt_btn.get('width')}x{opt_btn.get('height')}) msg={_wlabel(opt_btn)!r}")
        _click_widget(client, opt_btn)
        o_insp = _poll_screen(
            client,
            lambda i: str(i.get("screenClass") or "").endswith("OptionsScreen") and bool(i.get("widgets")),
            timeout_s=4.0,
        )
        o_widgets = o_insp.get("widgets") or []
        o_sw = int(o_insp.get("screenWidth") or o_insp.get("width") or sw)
        log(f"  Options screen: {o_insp.get('screenClass')} width={o_sw} widgets={len(o_widgets)}")
        for idx, w in enumerate(o_widgets[:25]):
            log(f"    opt[{idx}] {_wclass(w)} kind={w.get('kind')} ({w.get('x')},{w.get('y')} {w.get('width')}x{w.get('height')}) msg={_wlabel(w)!r}")
        dh_btn = _find_dh_options_button(o_widgets, o_sw)
        if dh_btn is not None:
            log(f"  Clicking DH button: class={_wclass(dh_btn)} ({dh_btn.get('x')},{dh_btn.get('y')} {dh_btn.get('width')}x{dh_btn.get('height')}) msg={_wlabel(dh_btn)!r}")
            _click_widget(client, dh_btn)
            dh_insp = _poll_screen(client, is_dh_screen, timeout_s=4.0)
            if is_dh_screen(dh_insp):
                prefix = "pause_screen" if "PauseScreen" in sc0 else "title_screen"
                return finalize_dh(dh_insp, f"{prefix}:options_button")
            log(f"  Options DH click did not reach DhConfigScreen (got {dh_insp.get('screenClass')}); returning to base screen")
            close_back_to_base()
        else:
            log("  DH button not found on OptionsScreen; returning to base screen")
            close_back_to_base()

    # Route 2: ModListScreen fallback -> search "Distant Horizons" -> select text or first filtered row -> Config
    base_insp = _poll_screen(client, lambda i: bool(i.get("widgets")), timeout_s=3.0)
    base_widgets = base_insp.get("widgets") or []
    mods_btn = next(
        (w for w in base_widgets if _wlabel(w).lower() in ("mods", "fml.menu.mods", "mod")),
        None,
    )
    if mods_btn is None:
        cleanup_pause_if_needed()
        return {
            "passed": False,
            "reason": "Neither Options->DH nor Mods button worked",
            "screen": sc0,
            "widgets0": [_wlabel(w) or _wclass(w) for w in widgets0],
        }
    _click_widget(client, mods_btn)
    ml_insp = _poll_screen(client, lambda i: "ModListScreen" in str(i.get("screenClass") or "") and bool(i.get("widgets")), timeout_s=4.0)
    ml_widgets = ml_insp.get("widgets") or []
    search_box = next((w for w in ml_widgets if w.get("kind") == "edit_box"), None)
    if search_box is not None:
        _click_widget(client, search_box)
        client.ui_type("Distant Horizons", clear=True, submit=False)
        time.sleep(0.7)
        ml_insp = client.ui_inspect()
        ml_widgets = ml_insp.get("widgets") or []
    dh_entry = next((w for w in ml_widgets if "distant horizons" in _wlabel(w).lower()), None)
    if dh_entry is not None:
        _click_widget(client, dh_entry)
    else:
        # ModListWidget rows often expose empty labels via ui.inspect; click the first filtered list row directly.
        mod_list = next((w for w in ml_widgets if w.get("kind") == "list" and int(w.get("width", 0)) >= 40), None)
        if mod_list is None:
            client.ui_key("escape")
            cleanup_pause_if_needed()
            return {
                "passed": False,
                "reason": "Distant Horizons entry and ModListWidget not found in ModListScreen",
                "widgets0": [_wlabel(w) or _wclass(w) for w in widgets0],
                "modlistWidgets": [_wlabel(w) or _wclass(w) for w in ml_widgets[:25]],
            }
        nested_rows = [
            w for w in ml_widgets
            if int(w.get("depth", 0)) >= 1
            and int(w.get("width", 0)) >= 40
            and int(w.get("height", 0)) >= 12
        ]
        if nested_rows:
            nested_rows.sort(key=lambda w: int(w.get("y", 9999)))
            log(f"  ModListScreen labels empty -> clicking first nested row at ({nested_rows[0].get('x')},{nested_rows[0].get('y')})")
            _click_widget(client, nested_rows[0])
        else:
            rx = int(mod_list["x"]) + int(mod_list["width"]) // 2
            ry = int(mod_list["y"]) + 18
            log(f"  ModListScreen labels empty -> clicking first filtered row geometry ({rx},{ry})")
            client.ui_click(x=rx, y=ry, button=0)
    time.sleep(0.5)
    ml_insp2 = client.ui_inspect()
    cfg_btn = next((w for w in (ml_insp2.get("widgets") or []) if "config" in _wlabel(w).lower() and w.get("active", True)), None)
    if cfg_btn is None:
        client.ui_key("escape")
        cleanup_pause_if_needed()
        return {
            "passed": False,
            "reason": "Config button missing or inactive on ModListScreen for Distant Horizons",
            "widgets0": [_wlabel(w) or _wclass(w) for w in widgets0],
            "modlistWidgets": [_wlabel(w) or _wclass(w) for w in (ml_insp2.get("widgets") or [])[:25]],
        }
    _click_widget(client, cfg_btn)
    dh_insp = _poll_screen(client, is_dh_screen, timeout_s=4.0)
    if not is_dh_screen(dh_insp):
        cleanup_pause_if_needed()
        return {
            "passed": False,
            "reason": f"ModList Config click did not open DhConfigScreen (got {dh_insp.get('screenClass')})",
            "widgets0": [_wlabel(w) or _wclass(w) for w in widgets0],
        }
    prefix = "pause_screen" if "PauseScreen" in sc0 else "title_screen"
    return finalize_dh(dh_insp, f"{prefix}:modlist_fallback")


def verify_functional_storage_closeups(client: OalgoMindClient, out_dir: Path) -> dict[str, Any]:
    """Verify Oak Drawer (2x2) and Compacting Drawer dead-center at close range.

    Standalone showcase uses pedestal at y=-60 with drawers at y=-59 so the player eye level
    (-58.38 at feet y=-60.0) aligns almost dead-level (+3 deg pitch) with the south drawer faces.
    (Note: d20_storage_functional_showcase places its oak_4 at (4,-60,743) and compacting_drawer
    at (5,-60,743) in manifest_part3.json.)
    """
    log("=== P0 CHECK: Functional Storage Close-Ups (Oak Drawer 2x2 + Compacting Drawer) ===")

    def cmd(c: str, wait_ticks: int = 4) -> Any:
        return client.rpc("world.command", {"command": c.lstrip("/"), "waitTicks": wait_ticks})

    _wait_server_ready(client, timeout_s=60.0)
    _clear_if_nonempty(client)
    fl_resp = cmd("forceload add -70 140 -45 162", wait_ticks=5)
    log(f"  forceload resp: {fl_resp}")

    tp_ok, ppos, tp_resp = _tp_and_verify(
        client, -57.0, -60.0, 154.0, -57.0, -58.5, 150.5, settle=1.5, max_attempts=5, tol=3.0, wait_ticks=15,
    )
    if not tp_ok:
        return {"passed": False, "reason": f"TP failed before FS check: pos={ppos} resp={tp_resp}"}

    _wait_blocks_loaded(client, [(-58, -61, 150), (-56, -61, 150)], require_non_air=False, timeout_s=8.0)
    cmd("fill -62 -60 148 -52 -55 153 minecraft:air", wait_ticks=3)
    cmd("fill -62 -61 148 -52 -61 153 minecraft:grass_block", wait_ticks=3)
    # Stone pedestal at y=-60 so drawer front face center (y=-58.5) is dead-level with eye Y (-58.38)!
    cmd("setblock -58 -60 150 minecraft:polished_andesite replace", wait_ticks=2)
    cmd("setblock -56 -60 150 minecraft:polished_andesite replace", wait_ticks=2)
    cmd("setblock -58 -59 150 functionalstorage:oak_4[facing=south,subfacing=south] replace", wait_ticks=2)
    cmd('setblock -58 -58 150 minecraft:hopper[facing=down]{Items:[{Slot:0b,id:"minecraft:diamond",count:16},{Slot:1b,id:"minecraft:emerald",count:16},{Slot:2b,id:"minecraft:gold_ingot",count:16},{Slot:3b,id:"minecraft:iron_ingot",count:16}]} replace', wait_ticks=2)
    cmd("setblock -56 -59 150 functionalstorage:compacting_drawer[facing=south,subfacing=south] replace", wait_ticks=2)
    cmd('setblock -56 -58 150 minecraft:hopper[facing=down]{Items:[{Slot:0b,id:"minecraft:iron_block",count:8}]} replace', wait_ticks=4)
    time.sleep(2.5)

    blocks = _wait_blocks_loaded(client, [(-58, -59, 150), (-56, -59, 150)], require_non_air=True, timeout_s=6.0)
    oak_b = blocks[(-58, -59, 150)]
    comp_b = blocks[(-56, -59, 150)]

    # Tight straight-on close-up of Oak Drawer (2x2) south face (z=151.0, center x=-57.5, y=-58.5)
    oak_tp_ok, oak_pos, _ = _tp_and_verify(
        client, -57.5, -60.0, 153.2, -57.5, -58.5, 150.9, settle=1.5, max_attempts=5, tol=1.5, wait_ticks=10,
    )
    oak_shot = out_dir / "p0_fs_oak_drawer.png"
    client.screenshot(path=oak_shot, fmt="png")
    log(f"  Oak 2x2: {oak_b.get('id')} {oak_b.get('properties')} tpOk={oak_tp_ok} pos={oak_pos} -> {oak_shot.name}")

    # Tight straight-on close-up of Compacting Drawer south face (z=151.0, center x=-55.5, y=-58.5)
    comp_tp_ok, comp_pos, _ = _tp_and_verify(
        client, -55.5, -60.0, 153.2, -55.5, -58.5, 150.9, settle=1.5, max_attempts=5, tol=1.5, wait_ticks=10,
    )
    comp_shot = out_dir / "p0_fs_compacting_drawer.png"
    client.screenshot(path=comp_shot, fmt="png")
    log(f"  Compacting: {comp_b.get('id')} {comp_b.get('properties')} tpOk={comp_tp_ok} pos={comp_pos} -> {comp_shot.name}")

    oak_snap = client.rpc("factory.snapshot", {"x": -58, "y": -59, "z": 150})
    comp_snap = client.rpc("factory.snapshot", {"x": -56, "y": -59, "z": 150})
    oak_ok = str(oak_b.get("id")) == "functionalstorage:oak_4" and oak_tp_ok
    comp_ok = str(comp_b.get("id")) == "functionalstorage:compacting_drawer" and comp_tp_ok
    return {
        "passed": oak_ok and comp_ok,
        "coords_note": "standalone pedestal showcase (-58,-59,150) & (-56,-59,150); manifest d20_storage_functional_showcase=(4,-60,743) & (5,-60,743)",
        "oak_drawer": {"id": oak_b.get("id"), "properties": oak_b.get("properties"), "tp_ok": oak_tp_ok, "screenshot": str(oak_shot), "nbt": oak_snap.get("nbt")},
        "compacting_drawer": {"id": comp_b.get("id"), "properties": comp_b.get("properties"), "tp_ok": comp_tp_ok, "screenshot": str(comp_shot), "nbt": comp_snap.get("nbt")},
    }


def verify_ie_hammer_forming_and_production(client: OalgoMindClient, out_dir: Path) -> dict[str, Any]:
    log("=== P0 CHECK: Fresh Engineer's Hammer Forming + Production (IE Metal Press & Crusher) ===")

    def cmd(c: str, wait_ticks: int = 4) -> Any:
        return client.rpc("world.command", {"command": c.lstrip("/"), "waitTicks": wait_ticks})

    _wait_server_ready(client, timeout_s=60.0)
    _clear_if_nonempty(client)
    fl_resp = cmd("forceload add -70 90 -35 115", wait_ticks=5)
    log(f"  forceload resp: {fl_resp}")

    tp_ok, ppos, tp_resp = _tp_and_verify(
        client, -54.0, -58.0, 108.5, -54.0, -58.5, 100.5, settle=2.0, max_attempts=5, tol=3.0, wait_ticks=15,
    )
    if not tp_ok:
        return {"passed": False, "reason": f"Initial TP to IE arena failed: player_pos={ppos} tp_resp={tp_resp}"}

    cmd("fill -66 -60 94 -40 -52 110 minecraft:air", wait_ticks=3)
    cmd("fill -66 -61 94 -40 -61 110 minecraft:grass_block", wait_ticks=3)

    # Place templates and verify client chunks are streamed & non-air BEFORE hammering!
    mp_resp = cmd("place template immersiveengineering:multiblocks/metal_press -60 -60 100", wait_ticks=5)
    cr_resp = cmd("place template immersiveengineering:multiblocks/crusher -52 -60 100", wait_ticks=5)
    log(f"  place metal_press: {mp_resp}")
    log(f"  place crusher:     {cr_resp}")

    loaded = _wait_blocks_loaded(client, [(-59, -59, 100), (-50, -59, 102)], require_non_air=True, timeout_s=8.0)
    chk_mp = loaded[(-59, -59, 100)]
    chk_cr = loaded[(-50, -59, 102)]
    log(f"  Pre-hammer client check: press_center={chk_mp.get('id')} crusher_center={chk_cr.get('id')}")

    if chk_mp.get("id") in (None, "", "minecraft:air", "minecraft:void_air") or chk_cr.get("id") in (None, "", "minecraft:air", "minecraft:void_air"):
        log("  Templates missing/unloaded -> running exact IE/crusher.nbt + metal_press.nbt fallback placement")
        # Metal Press 3x3x1 (front +Z/south)
        cmd("setblock -60 -60 100 immersiveengineering:steel_scaffolding_standard replace", wait_ticks=1)
        cmd("setblock -59 -60 100 immersiveengineering:rs_engineering replace", wait_ticks=1)
        cmd("setblock -58 -60 100 immersiveengineering:steel_scaffolding_standard replace", wait_ticks=1)
        cmd("setblock -60 -59 100 immersiveengineering:conveyor_basic[facing=east] replace", wait_ticks=1)
        cmd("setblock -59 -59 100 minecraft:piston[facing=down] replace", wait_ticks=1)
        cmd("setblock -58 -59 100 immersiveengineering:conveyor_basic[facing=east] replace", wait_ticks=1)
        cmd("setblock -59 -58 100 immersiveengineering:heavy_engineering replace", wait_ticks=2)
        # Crusher 5x3x3 matching IE data/immersiveengineering/structure/multiblocks/crusher.nbt
        cmd("fill -52 -60 100 -48 -60 102 immersiveengineering:steel_scaffolding_standard replace", wait_ticks=1)
        cmd("setblock -50 -60 101 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -50 -60 102 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -48 -60 100 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -48 -60 101 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -48 -60 102 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -52 -59 100 immersiveengineering:steel_scaffolding_standard replace", wait_ticks=1)
        cmd("setblock -52 -59 101 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -52 -59 102 immersiveengineering:rs_engineering replace", wait_ticks=1)
        cmd("setblock -51 -59 100 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -51 -59 101 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -51 -59 102 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -50 -59 100 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -50 -59 101 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -50 -59 102 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -49 -59 100 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -49 -59 101 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -49 -59 102 immersiveengineering:steel_fence replace", wait_ticks=1)
        cmd("setblock -48 -59 100 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -48 -59 101 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("setblock -48 -59 102 immersiveengineering:light_engineering replace", wait_ticks=1)
        cmd("fill -51 -58 100 -49 -58 102 minecraft:hopper[facing=down] replace", wait_ticks=4)
        loaded = _wait_blocks_loaded(client, [(-59, -59, 100), (-50, -59, 102)], require_non_air=True, timeout_s=8.0)
        chk_mp = loaded[(-59, -59, 100)]
        chk_cr = loaded[(-50, -59, 102)]

    if chk_mp.get("id") in (None, "", "minecraft:air", "minecraft:void_air") or chk_cr.get("id") in (None, "", "minecraft:air", "minecraft:void_air"):
        return {
            "passed": False,
            "reason": f"Client chunks not streamed/non-air before hammer: mp={chk_mp} cr={chk_cr} player_pos={_extract_player_pos(client)}",
        }

    # Give Engineer's Hammer and form Metal Press + Crusher
    cmd("item replace entity @s hotbar.0 with immersiveengineering:hammer 1", wait_ticks=4)
    client.hotbar(0)
    time.sleep(0.3)

    ok_mp_tp, pos_mp, resp_mp_tp = _tp_and_verify(
        client, -58.5, -59.5, 102.8, -58.5, -58.5, 100.5, settle=0.6, max_attempts=5, tol=2.0, wait_ticks=10,
    )
    if not ok_mp_tp:
        return {"passed": False, "reason": f"Metal Press TP failed: pos={pos_mp} resp={resp_mp_tp}"}
    client.rpc("block.interact", {
        "x": -59, "y": -59, "z": 100, "face": "south", "hand": "main_hand",
        "item": "immersiveengineering:hammer", "clearHand": False, "expectScreen": False,
    })
    time.sleep(1.0)
    b_mp = client.block_at(-59, -59, 100)

    ok_cr_tp, pos_cr, resp_cr_tp = _tp_and_verify(
        client, -49.5, -59.5, 105.0, -49.5, -58.5, 102.5, settle=0.6, max_attempts=5, tol=2.0, wait_ticks=10,
    )
    if not ok_cr_tp:
        return {"passed": False, "reason": f"Crusher TP failed: pos={pos_cr} resp={resp_cr_tp}"}
    client.rpc("block.interact", {
        "x": -50, "y": -59, "z": 102, "face": "south", "hand": "main_hand",
        "item": "immersiveengineering:hammer", "clearHand": False, "expectScreen": False,
    })
    time.sleep(1.0)
    b_cr = client.block_at(-50, -59, 102)
    log(f"  Hammer Metal Press -> {b_mp.get('id')} {b_mp.get('properties')}")
    log(f"  Hammer Crusher     -> {b_cr.get('id')} {b_cr.get('properties')}")

    # Power both at exact energy_input0 faces + install mold_plate + output barrels!
    cmd("setblock -59 -57 100 immersiveengineering:capacitor_creative replace", wait_ticks=2)
    cmd("setblock -57 -59 100 minecraft:barrel[facing=west] replace", wait_ticks=2)
    cmd("setblock -61 -59 100 minecraft:barrel[facing=east] replace", wait_ticks=2)
    # Crusher energy_input0 is [4,1,1] facing=up -> (-48,-59,101) top face => capacitor at (-48,-58,101)!
    cmd("setblock -48 -58 101 immersiveengineering:capacitor_creative replace", wait_ticks=2)
    cmd("setblock -50 -60 103 minecraft:barrel[facing=north] replace", wait_ticks=4)

    cmd("item replace entity @s hotbar.0 with immersiveengineering:mold_plate 1", wait_ticks=4)
    client.hotbar(0)
    _tp_and_verify(client, -58.5, -59.5, 102.8, -58.5, -58.5, 100.5, settle=0.5, max_attempts=5, tol=2.0, wait_ticks=10)
    client.rpc("block.interact", {
        "x": -59, "y": -59, "z": 100, "face": "south", "hand": "main_hand",
        "item": "immersiveengineering:mold_plate", "clearHand": False, "expectScreen": False,
    })
    _clear_if_nonempty(client)

    # Single iron_ingot drop onto Metal Press center/input conveyor (-59.5, -58.6, 100.5)
    cmd('summon minecraft:item -59.5 -58.6 100.5 {Item:{id:"minecraft:iron_ingot",count:4}}', wait_ticks=2)
    # Drop cobblestone into Crusher 3x3 top hoppers
    cmd('summon minecraft:item -49.5 -56.5 101.5 {Item:{id:"minecraft:cobblestone",count:8}}', wait_ticks=4)

    # Level-ish wide framing shots showing BOTH formed multiblocks + capacitors + barrels clearly
    _tp_and_verify(client, -58.5, -59.0, 106.2, -58.5, -58.2, 100.5, settle=2.0, max_attempts=5, tol=2.0, wait_ticks=10)
    press_shot = out_dir / "p0_ie_hammer_formed_press.png"
    client.screenshot(path=press_shot, fmt="png")
    log(f"  Metal Press shot -> {press_shot.name}")

    _tp_and_verify(client, -46.5, -58.0, 110.0, -49.5, -58.5, 101.5, settle=2.0, max_attempts=5, tol=2.0, wait_ticks=10)
    crusher_shot = out_dir / "p0_ie_hammer_formed_crusher.png"
    client.screenshot(path=crusher_shot, fmt="png")
    log(f"  Crusher shot     -> {crusher_shot.name}")

    # Wait for live pressing + crushing outputs (poll up to 15s)
    mp_b_e: dict[str, Any] = {}
    cr_b_out: dict[str, Any] = {}
    has_plate = False
    has_grit = False
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        mp_b_e = client.rpc("factory.snapshot", {"x": -57, "y": -59, "z": 100})
        cr_b_out = client.rpc("factory.snapshot", {"x": -50, "y": -60, "z": 103})
        mp_blob = json.dumps(mp_b_e.get("nbt") or "").lower()
        cr_blob = json.dumps(cr_b_out.get("nbt") or "").lower()
        has_plate = "plate_iron" in mp_blob
        has_grit = "gravel" in cr_blob or "sand" in cr_blob
        if has_plate and has_grit:
            break
        time.sleep(1.0)

    mp_be = client.rpc("factory.snapshot", {"x": -59, "y": -59, "z": 100})
    mp_b_w = client.rpc("factory.snapshot", {"x": -61, "y": -59, "z": 100})
    cr_be = client.rpc("factory.snapshot", {"x": -50, "y": -59, "z": 101})
    mp_ok = str(b_mp.get("id")) == "immersiveengineering:metal_press"
    cr_ok = str(b_cr.get("id")) == "immersiveengineering:crusher"
    log(f"  Hammer-formed check: mp_ok={mp_ok} cr_ok={cr_ok} has_plate={has_plate} has_grit={has_grit}")
    return {
        "passed": mp_ok and cr_ok and has_plate and has_grit,
        "metal_press_block": b_mp.get("id"),
        "crusher_block": b_cr.get("id"),
        "has_plate_iron": has_plate,
        "has_crushed_gravel": has_grit,
        "mp_barrel_e": mp_b_e.get("nbt"),
        "mp_barrel_w": mp_b_w.get("nbt"),
        "cr_barrel_out": cr_b_out.get("nbt"),
        "mp_master_energy": mp_be.get("capabilities", {}).get("energy"),
        "cr_master_energy": cr_be.get("capabilities", {}).get("energy"),
        "screenshots": [str(press_shot), str(crusher_shot)],
    }


def verify_48_chunk_flight(client: OalgoMindClient, out_dir: Path) -> dict[str, Any]:
    log("=== P0 CHECK: 48-Chunk Continuous Flight Across D1-D20 ===")
    hops = [
        (40, -40, 20, 80, -60, 80, None),
        (110, -40, 120, 90, -60, 150, "p0_pass5_flight_d1_d5.png"),
        (60, -40, 220, 40, -60, 280, None),
        (50, -40, 360, 60, -60, 440, "p0_pass5_flight_d7_d14.png"),
        (45, -40, 560, 45, -60, 640, None),
        (40, -40, 720, 30, -60, 745, "p0_pass5_flight_d15_d20.png"),
    ]
    shots: list[str] = []
    for px, py, pz, tx, ty, tz, sname in hops:
        _tp_and_verify(client, px, py, pz, tx, ty, tz, settle=1.8, max_attempts=4, tol=3.0, wait_ticks=10)
        if sname:
            time.sleep(1.5)
            p = out_dir / sname
            client.screenshot(path=p, fmt="png")
            shots.append(str(p))
            log(f"  [FLIGHT SHOT] {sname}")
    return {"passed": len(shots) == 3, "chunks_spanned": 48, "screenshots": shots}


def collect_log_audit(game_dir: Path, crashes_before: dict[str, float]) -> dict[str, Any]:
    crashes_after = list_crash_reports(game_dir)
    new_crashes = [k for k in crashes_after if k not in crashes_before]
    log_path = game_dir / "logs" / "latest.log"
    latest_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines() if log_path.is_file() else []
    return {
        "new_crash_reports": new_crashes,
        "infinity_backpack_warns": sum(1 for ln in latest_lines if "infinity_backpack" in ln),
        "verify_errors": sum(1 for ln in latest_lines if "VerifyError" in ln),
        "crash_shield_hits": sum(1 for ln in latest_lines if "[crash-shield]" in ln.lower()),
        "non_mojang_errors": [ln[:220] for ln in latest_lines if "/ERROR]" in ln and "Failed to fetch" not in ln][:25],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Master Golden Pass #5 orchestrator for the local MC 26.4 client")
    ap.add_argument("--world", default="OalgoMind_QA_Pass5")
    ap.add_argument("--reuse-world", action="store_true")
    ap.add_argument("--suites", default="d1_d3,d4_d8,d9_d11,d12_d14,d15_d20")
    ap.add_argument("--only", default=None)
    ap.add_argument("--only-per-suite", default=None, help="JSON dict mapping suite_key -> comma-separated schematic names")
    ap.add_argument("--sync-bundle-dir", type=Path, default=None, help="Optional base bundle JAR directory to sync")
    ap.add_argument("--w3-stage-dir", type=Path, default=None, help="Optional w3-stage JAR directory overlaid after base bundle")
    ap.add_argument("--skip-dh", action="store_true")
    ap.add_argument("--skip-fs", action="store_true")
    ap.add_argument("--skip-hammer", action="store_true")
    ap.add_argument("--skip-flight", action="store_true")
    ap.add_argument("--out-subdir", default="pass5")
    ap.add_argument("--no-stop", action="store_true")
    args = ap.parse_args()

    out_dir = REPO_ROOT / "qa_outputs" / args.out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    game_dir = DEFAULT_GAME_DIR
    crashes_before = list_crash_reports(game_dir)

    mods_info = audit_or_sync_mods(game_dir, args.sync_bundle_dir, args.w3_stage_dir)

    # Launch MC to Title Screen (zero world join yet so DH config runs cleanly on TitleScreen!)
    lproc = run_launcher(["--wait-title-screen", "--no-console-window", "--timeout", "240"], timeout=280.0)
    if lproc.returncode != 0:
        raise SystemExit(f"Launcher failed: {lproc.returncode}")

    only_map: dict[str, str] = json.loads(args.only_per_suite) if args.only_per_suite else {}
    summary: dict[str, Any] = {"world": args.world, "mods": mods_info, "suites": {}, "mc_aborted": False}
    summary_path = out_dir / "summary_pass5.json"
    try:
        client = wait_for_client(game_dir, timeout=60.0)
        wait_for_title_screen_ready(client, game_dir, timeout=180.0)

        if not args.skip_dh:
            summary["p0_dh_config"] = verify_dh_config_on_title(
                client, out_dir, allow_in_world_pause=True, game_dir=game_dir,
            )
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

        # Create/open world + install 63-schematic oalgolab datapack
        summary["world_setup"] = ensure_world_and_datapack(
            client, game_dir, args.world, reuse_world=args.reuse_world, jei_settle_seconds=12.0,
        )
        # Ensure integrated server finished /reload and is actively advancing ticks before P0 TPs!
        summary["server_ready_after_setup"] = _wait_server_ready(client, timeout_s=60.0)

        if not args.skip_fs:
            summary["p0_functional_storage"] = verify_functional_storage_closeups(client, out_dir)
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

        if not args.skip_hammer:
            summary["p0_ie_hammer"] = verify_ie_hammer_forming_and_production(client, out_dir)
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

        wanted = [s.strip() for s in args.suites.split(",") if s.strip()]
        suite_map = {s.key: s for s in ALL_SUITES}
        for key in wanted:
            spec = suite_map[key]
            suite_only = only_map.get(key, args.only)
            log(f"\n================ RUNNING SUITE: {key} (only={suite_only}) ================")
            sres = run_suite_monitored(spec, game_dir, out_dir, suite_only)
            summary["suites"][key] = sres
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
            if sres.get("mcDead"):
                summary["mc_aborted"] = True
                summary["abort_reason"] = f"suite={key}: {sres.get('abortReason')}"
                log(f"[ABORT] Stopping remaining suites because MC died in {key}: {sres.get('abortReason')}")
                break

        # Run 48-chunk flight AFTER factory suites so built factories are visible (skip if MC died!)
        if not args.skip_flight and not summary["mc_aborted"]:
            summary["p0_flight_48_chunks"] = verify_48_chunk_flight(client, out_dir)
            summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    finally:
        summary["log_audit"] = collect_log_audit(game_dir, crashes_before)
        summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        la = summary["log_audit"]
        log(f"\n=== PASS 5 COMPLETE -> {summary_path} ===")
        log(
            f"  mc_aborted={summary['mc_aborted']} "
            f"new_crashes={len(la['new_crash_reports'])} "
            f"crash_shield={la['crash_shield_hits']} "
            f"infinity_backpack={la['infinity_backpack_warns']} "
            f"VerifyError={la['verify_errors']} "
            f"mod_errors={len(la['non_mojang_errors'])}"
        )
        if not args.no_stop:
            log("Stopping MC cleanly...")
            run_launcher(["--stop"], timeout=60.0)

    return 1 if summary["mc_aborted"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
