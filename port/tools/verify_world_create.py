#!/usr/bin/env python3
"""Automated black-box Minecraft 26.4 / NeoForge 26.4.0.32-beta world-creation verifier.

Launches the prepared Windows client with Java 25 (reusing classpath and argument
resolution from test_client_launch.py), waits for the Title Screen, automates clicking
Singleplayer -> (SelectWorld Create New World if saves exist) -> Create New World via
Win32 ctypes input targeted strictly at the launched PID's window, and verifies in
logs/latest.log and crash-reports/ that:
  - 0 Registry loading errors / ReportedException: Registry Loading / datapack failures
  - 0 FATAL / crash markers / new crash reports
  - Integrated server starts, generates spawn region, and player joins the world
  - Captures a PNG screenshot and cleanly shuts down the client process

Usage:
    python port/tools/verify_world_create.py [--client-root PATH] [--dry-run]
"""

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
import zlib

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import test_client_launch as tcl  # noqa: E402

try:
    from PIL import ImageGrab, ImageStat
except ImportError:
    ImageGrab = None
    ImageStat = None


WM_CLOSE = 0x0010
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001
SW_RESTORE = 9
PW_CLIENTONLY_RENDERFULL = 3

FATAL_MARKERS = (
    "Preparing crash report",
    "Failed to wait for future",
    "ModLoadingException",
    "Error loading mods",
    "Caught exception during event",
    "Unreported exception thrown!",
    "Exception in thread",
    "/FATAL]:",
    "Caught error loading resourcepacks",
    "incompatible with Sodium",
    "OutOfMemoryError",
)

WAIT_MARKER_ABORT_MARKERS = (
    "OutOfMemoryError",
    "Server stopping before playtest completion",
)


def is_exempt_playtest_line(line: str, wait_marker: str | None) -> bool:
    """Return True for non-fatal caught [playtest] lines ignored during --wait-marker."""
    return (
        bool(wait_marker)
        and "[playtest]" in line
        and "/FATAL]:" not in line
        and "Preparing crash report" not in line
        and "OutOfMemoryError" not in line
        and "Server stopping before playtest completion" not in line
    )

REGISTRY_ERROR_MARKERS = (
    "Registry loading errors:",
    "ReportedException: Registry Loading",
    "Failed to load registries",
    "Failed to validate datapacks",
    "Failed to load datapacks, can't proceed with server load",
    "ScreenCustomizationLayer registered: datapack_load_failure_screen",
)

DISCONNECT_MARKERS = (
    "Client disconnected with reason:",
    "ScreenCustomizationLayer registered: disconnected_screen",
    "Failed to handle packet Serverbound",
    "lost connection: Internal Exception",
    "Exception caught in connection",
    "Failed to encode packet",
)

SERVER_START_MARKERS = (
    "Starting integrated minecraft server",
    "Preparing start region",
)

SERVER_READY_MARKERS = (
    "Time elapsed:",
    'For help, type "help"',
    "Preparing spawn area: 100%",
)

PLAYER_JOIN_MARKERS = (
    "logged in with entity id",
    "joined the game",
)


def read_gui_scale(options_path: Path) -> int:
    if not options_path.is_file():
        return 0
    for line in options_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("guiScale:"):
            raw = line.split(":", 1)[1].strip()
            try:
                return max(0, int(raw))
            except ValueError:
                return 0
    return 0


def compute_mc_gui_scale(client_w: int, client_h: int, gui_scale_opt: int) -> int:
    """Replicate net.minecraft.client.Window.calculateScale(guiScale, false)."""
    scale = 1
    while (
        (gui_scale_opt == 0 or scale < gui_scale_opt)
        and (client_w // (scale + 1) >= 320)
        and (client_h // (scale + 1) >= 240)
    ):
        scale += 1
    return scale


def compute_button_points(client_w: int, client_h: int, gui_scale_opt: int) -> dict[str, tuple[int, int]]:
    """Return physical client-area (x, y) coordinates for vanilla MC 26.4 screens."""
    scale = compute_mc_gui_scale(client_w, client_h, gui_scale_opt)
    gui_w = client_w / scale
    gui_h = client_h / scale

    # TitleScreen.createNormalMenuOptions: l = height/4 + 48, button (width/2 - 100, l, 200, 20)
    sp_x = int(round((gui_w / 2.0) * scale))
    sp_y = int(round((gui_h / 4.0 + 58.0) * scale))

    # SelectWorldScreen footer (height=60): 2x150px buttons with 8px gap -> right button center = width/2 + 79, y = height - 42
    sel_create_x = int(round((gui_w / 2.0 + 79.0) * scale))
    sel_create_y = int(round((gui_h - 42.0) * scale))

    # CreateWorldScreen footer (height=33): 2x150px buttons with 8px gap -> left button center = width/2 - 79, y = height - 17
    cw_create_x = int(round((gui_w / 2.0 - 79.0) * scale))
    cw_create_y = int(round((gui_h - 17.0) * scale))

    return {
        "scale": (scale, scale),
        "singleplayer": (sp_x, sp_y),
        "select_world_create": (sel_create_x, sel_create_y),
        "create_world_confirm": (cw_create_x, cw_create_y),
    }


def find_mc_window_for_pid(pid: int) -> tuple[int, str] | None:
    if os.name != "nt":
        return None
    u = ctypes.windll.user32
    u.SetProcessDPIAware()
    found: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd, _lparam):
        if u.IsWindowVisible(hwnd):
            owner = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid:
                length = u.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    u.GetWindowTextW(hwnd, buf, length + 1)
                    if buf.value.startswith("Minecraft"):
                        found.append((int(hwnd), buf.value))
        return True

    u.EnumWindows(enum_cb, 0)
    return found[0] if found else None


def get_client_size(hwnd: int) -> tuple[int, int]:
    u = ctypes.windll.user32
    rect = wintypes.RECT()
    u.GetClientRect(hwnd, ctypes.byref(rect))
    return max(1, int(rect.right - rect.left)), max(1, int(rect.bottom - rect.top))


def bring_to_front(hwnd: int) -> None:
    u = ctypes.windll.user32
    u.ShowWindow(hwnd, SW_RESTORE)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.35)


def post_left_click(hwnd: int, x: int, y: int) -> None:
    u = ctypes.windll.user32
    lp = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
    u.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lp)
    time.sleep(0.1)
    u.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    time.sleep(0.15)
    u.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp)
    time.sleep(0.5)


def post_key_scancode(hwnd: int, scancode: int) -> None:
    u = ctypes.windll.user32
    u.PostMessageW(hwnd, WM_KEYDOWN, 0, 1 | (scancode << 16))
    time.sleep(0.1)
    u.PostMessageW(hwnd, WM_KEYUP, 0, 1 | (scancode << 16) | 0xC0000000)
    time.sleep(0.2)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def capture_window_png(hwnd: int, out_path: Path) -> str:
    """Capture client area via Win32 PrintWindow (no desktop occlusion), falling back to PIL.ImageGrab."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    u = ctypes.windll.user32
    g = ctypes.windll.gdi32
    w, h = get_client_size(hwnd)

    class BIH(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    dc = u.GetDC(hwnd)
    mdc = g.CreateCompatibleDC(dc)
    bmp = g.CreateCompatibleBitmap(dc, w, h)
    old = g.SelectObject(mdc, bmp)
    ok_pw = bool(u.PrintWindow(hwnd, mdc, PW_CLIENTONLY_RENDERFULL))
    bi = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g.SelectObject(mdc, old)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(hwnd, dc)

    px = buf.raw
    rgb = bytearray(w * h * 3)
    rgb[0::3] = px[2::4]
    rgb[1::3] = px[1::4]
    rgb[2::3] = px[0::4]
    non_black = any(rgb[i] > 5 for i in range(0, len(rgb), 300))

    if ok_pw and non_black:
        raw = b"".join(b"\0" + bytes(rgb[y * w * 3 : (y + 1) * w * 3]) for y in range(h))
        png = (
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + _png_chunk(b"IDAT", zlib.compress(raw, 6))
            + _png_chunk(b"IEND", b"")
        )
        out_path.write_bytes(png)
        mean_luma = sum(rgb[i] for i in range(0, len(rgb), 300)) / max(1, len(range(0, len(rgb), 300)))
        return f"PrintWindow {w}x{h} mean_sample={mean_luma:.1f} -> {out_path}"

    if ImageGrab is not None:
        bring_to_front(hwnd)
        rect = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(rect))
        img = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom), all_screens=True)
        img.save(out_path)
        if ImageStat is not None:
            mean_rgb = [round(x, 1) for x in ImageStat.Stat(img.convert("RGB")).mean]
            return f"ImageGrab {img.size} mean_rgb={mean_rgb} -> {out_path}"
        return f"ImageGrab {img.size} -> {out_path}"

    return f"PrintWindow captured {w}x{h} (dark/empty={not non_black}) -> {out_path}"


def list_world_saves(saves_dir: Path) -> set[str]:
    if not saves_dir.is_dir():
        return set()
    return {
        p.name
        for p in saves_dir.iterdir()
        if p.is_dir() and (p / "level.dat").is_file()
    }


def build_launch_command(
    client_root: Path,
    mc_version: str,
    neoforge_profile: str,
    memory_gb: int,
    width: int,
    height: int,
    jvm_args: list[str] | tuple[str, ...] = (),
    minimal_jvm_flags: bool = False,
) -> tuple[list[str], dict[str, str], Path]:
    java_exe = client_root / "runtime" / "java-25" / "bin" / "java.exe"
    game_dir = client_root / "game"
    libs_dir = client_root / "libraries"
    natives_dir = client_root / "natives"
    assets_dir = client_root / "assets"
    base_json = client_root / "versions" / mc_version / f"{mc_version}.json"
    forge_json = client_root / "versions" / neoforge_profile / f"{neoforge_profile}.json"
    client_jar = client_root / "versions" / neoforge_profile / f"{neoforge_profile}.jar"

    for req in (java_exe, base_json, forge_json, game_dir):
        if not req.exists():
            raise FileNotFoundError(f"Required path missing: {req}")

    base_v = json.loads(base_json.read_text(encoding="utf-8"))
    forge_v = json.loads(forge_json.read_text(encoding="utf-8"))
    asset_index = base_v["assetIndex"]["id"]
    version_name = forge_v["id"]

    cp_entries = tcl.resolve_libraries(base_v, forge_v, libs_dir, client_jar)
    placeholders = {
        "${auth_player_name}": "OalgoWorldTest",
        "${version_name}": version_name,
        "${game_directory}": str(game_dir),
        "${assets_root}": str(assets_dir),
        "${assets_index_name}": asset_index,
        "${auth_uuid}": "00000000-0000-0000-0000-000000000002",
        "${auth_access_token}": "0",
        "${clientid}": "",
        "${auth_xuid}": "",
        "${user_type}": "legacy",
        "${version_type}": "OalgoCraft",
        "${natives_directory}": str(natives_dir),
        "${launcher_name}": "OalgoCraft",
        "${launcher_version}": "1.0",
        "${library_directory}": str(libs_dir),
        "${classpath_separator}": os.pathsep,
        "${resolution_width}": str(width),
        "${resolution_height}": str(height),
        "${classpath}": os.pathsep.join(cp_entries),
    }

    cmd = [
        str(java_exe),
        *tcl.build_jvm_flags(memory_gb, minimal=minimal_jvm_flags, extra_args=jvm_args),
    ]
    cmd.extend(tcl.expand_args(base_v, "jvm", placeholders))
    log_cfg_id = base_v.get("logging", {}).get("client", {}).get("file", {}).get("id", "")
    log_cfg = assets_dir / "log_configs" / log_cfg_id
    if log_cfg_id and log_cfg.is_file():
        cmd.append(base_v["logging"]["client"]["argument"].replace("${path}", str(log_cfg)))
    cmd.extend(tcl.expand_args(forge_v, "jvm", placeholders))
    cmd.append(forge_v["mainClass"])
    cmd.extend(tcl.expand_args(base_v, "game", placeholders))
    cmd.extend(tcl.expand_args(forge_v, "game", placeholders))

    env = os.environ.copy()
    env["FML_EARLY_WINDOW_DARK"] = "1"
    env["PATH"] = os.pathsep.join([str(java_exe.parent), str(natives_dir), env.get("PATH", "")])
    return cmd, env, game_dir


def shutdown_client(proc: subprocess.Popen, hwnd: int | None) -> None:
    if proc.poll() is not None:
        return
    if hwnd and os.name == "nt":
        try:
            posted = ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            if posted:
                proc.wait(timeout=45)
                return
        except subprocess.TimeoutExpired:
            print(
                f"[verify_world_create] WM_CLOSE did not exit pid={proc.pid} within 45s; "
                "forcing taskkill /F /T."
            )
        except Exception:
            pass
    if os.name == "nt":
        try:
            res = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=20,
            )
            if res.returncode != 0 and proc.poll() is None:
                proc.kill()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    else:
        tcl.kill_tree(proc.pid)
    try:
        proc.wait(timeout=10)
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Automated MC 26.4 NeoForge Singleplayer Create New World black-box verifier."
    )
    parser.add_argument("--client-root", default=str(tcl.default_client_root()), help="Path to OalgoCraft _client.")
    parser.add_argument("--mc-version", default="26.4", help="Minecraft version id (default: 26.4).")
    parser.add_argument("--neoforge-profile", default="neoforge-26.4.0.32-beta", help="NeoForge profile directory.")
    parser.add_argument("--memory-gb", type=int, default=8, help="Max JVM heap in GB (default: 8).")
    parser.add_argument(
        "--jvm-arg",
        action="append",
        default=[],
        dest="jvm_args",
        metavar="ARG",
        help="Extra JVM argument forwarded to test_client_launch (repeatable; use --jvm-arg=-Dfoo=bar).",
    )
    parser.add_argument(
        "--minimal-jvm-flags",
        action="store_true",
        help="Use minimal G1GC flags instead of the OalgoCraft Launcher's tuned GC profile.",
    )
    parser.add_argument("--width", type=int, default=1280, help="Client window width (default: 1280).")
    parser.add_argument("--height", type=int, default=720, help="Client window height (default: 720).")
    parser.add_argument("--timeout", type=int, default=240, help="Seconds to wait for Title Screen (default: 240).")
    parser.add_argument("--world-timeout", type=int, default=240, help="Seconds to wait for world gen & join.")
    parser.add_argument("--settle-title", type=float, default=6.0, help="Seconds after Title Screen before clicking.")
    parser.add_argument("--settle-world", type=float, default=20.0, help="Seconds after JEI/world join before screenshot.")
    parser.add_argument("--jei-timeout", type=float, default=60.0, help="Max seconds after player join to wait for 'Starting JEI took'.")
    parser.add_argument(
        "--wait-marker",
        default=None,
        metavar="TEXT",
        help="Optional substring to wait for in logs/latest.log after join/JEI + 15s settle (e.g. PLAYTEST_COMPLETE).",
    )
    parser.add_argument(
        "--marker-timeout",
        type=float,
        default=1200.0,
        help="Max seconds to wait for --wait-marker after initial settle (default: 1200.0).",
    )
    parser.add_argument("--screenshot", help="Output PNG screenshot path (defaults to _client/game/verify_world_create.png).")
    parser.add_argument("--cleanup-save", action="store_true", help="Delete the newly created test world save afterwards.")
    parser.add_argument("--dry-run", action="store_true", help="Validate paths and print planned coordinates without launching.")
    args = parser.parse_args()

    client_root = Path(args.client_root)
    try:
        cmd, env, game_dir = build_launch_command(
            client_root,
            args.mc_version,
            args.neoforge_profile,
            args.memory_gb,
            args.width,
            args.height,
            jvm_args=args.jvm_args,
            minimal_jvm_flags=args.minimal_jvm_flags,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    saves_dir = game_dir / "saves"
    pre_saves = list_world_saves(saves_dir)
    gui_scale_opt = read_gui_scale(game_dir / "options.txt")
    pts = compute_button_points(args.width, args.height, gui_scale_opt)
    shot_path = Path(args.screenshot) if args.screenshot else (game_dir / "verify_world_create.png")

    if args.dry_run:
        jvm_flags = tcl.build_jvm_flags(args.memory_gb, minimal=args.minimal_jvm_flags, extra_args=args.jvm_args)
        print(f"[dry-run] cmd_len={len(cmd)}, cwd={game_dir}")
        print(f"[dry-run] jvm_flags ({len(jvm_flags)}, minimal={args.minimal_jvm_flags})={jvm_flags}")
        print(f"[dry-run] FML_EARLY_WINDOW_DARK={env.get('FML_EARLY_WINDOW_DARK')}")
        print(f"[dry-run] wait_marker={args.wait_marker!r}, marker_timeout={args.marker_timeout}")
        print(f"[dry-run] existing_saves={sorted(pre_saves)} (count={len(pre_saves)})")
        print(f"[dry-run] guiScale_opt={gui_scale_opt}, computed_points={pts}")
        print(f"[dry-run] screenshot={shot_path}")
        return 0

    if os.name != "nt":
        print("ERROR: Win32 window automation requires Windows.", file=sys.stderr)
        return 2

    latest_log = game_dir / "logs" / "latest.log"
    progress_log = game_dir / "logs" / "playtest_progress.log"
    stdout_log = game_dir / "logs" / "verify_world_create_stdout.log"
    stdout_log.parent.mkdir(parents=True, exist_ok=True)
    crash_dir = game_dir / "crash-reports"
    existing_crashes = set(crash_dir.glob("*.txt")) if crash_dir.exists() else set()
    if latest_log.exists():
        try:
            latest_log.unlink()
        except OSError:
            pass
    try:
        progress_pos = progress_log.stat().st_size if progress_log.exists() else 0
    except OSError:
        progress_pos = 0
    stdout_pos = 0

    start_ts = time.time()
    print(f"[verify_world_create] Launching {args.mc_version} ({args.neoforge_profile})...")
    out_f = open(stdout_log, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(cmd, cwd=str(game_dir), env=env, stdout=out_f, stderr=subprocess.STDOUT)

    hwnd: int | None = None
    last_pos = 0
    atlas_ready = False
    sound_ready = False
    title_marker = False
    title_ready_at: float | None = None
    select_world_ready = False
    create_world_ready = False

    registry_errors: list[str] = []
    fatal_hits: list[str] = []
    disconnect_hits: list[str] = []
    server_started = False
    server_ready = False
    player_joined = False
    player_joined_at: float | None = None
    jei_ready = False
    jei_wait_logged = False
    world_ready_at: float | None = None
    wait_marker_seen = False
    clicked_flow = False
    success = False

    def poll_log() -> None:
        nonlocal last_pos, progress_pos, stdout_pos, atlas_ready, sound_ready, title_marker
        nonlocal select_world_ready, create_world_ready
        nonlocal server_started, server_ready, player_joined, player_joined_at, jei_ready
        nonlocal wait_marker_seen
        if latest_log.exists():
            with open(latest_log, "r", encoding="utf-8", errors="replace") as lf:
                lf.seek(last_pos)
                chunk = lf.read()
                last_pos = lf.tell()
            for line in chunk.splitlines():
                if not is_exempt_playtest_line(line, args.wait_marker):
                    if any(m in line for m in FATAL_MARKERS):
                        fatal_hits.append(line)
                    elif (
                        args.wait_marker
                        and not wait_marker_seen
                        and any(m in line for m in WAIT_MARKER_ABORT_MARKERS)
                    ):
                        fatal_hits.append(line)
                    if any(m in line for m in REGISTRY_ERROR_MARKERS):
                        registry_errors.append(line)
                    if any(m in line for m in DISCONNECT_MARKERS):
                        disconnect_hits.append(line)
                if args.wait_marker and not wait_marker_seen and args.wait_marker in line:
                    wait_marker_seen = True
                    print(f"[verify_world_create] +{time.time() - start_ts:.1f}s Wait marker detected: {line[:160]}")
                if "Created: " in line and "atlas" in line:
                    atlas_ready = True
                if "Sound engine started" in line or "OpenAL initialized" in line:
                    sound_ready = True
                if "ScreenCustomizationLayer registered: title_screen" in line or "Minecraft resource reload: FINISHED" in line:
                    title_marker = True
                if "ScreenCustomizationLayer registered: select_world_screen" in line:
                    select_world_ready = True
                if "ScreenCustomizationLayer registered: create_world_screen" in line:
                    create_world_ready = True
                    print(f"[verify_world_create] +{time.time() - start_ts:.1f}s CreateWorldScreen ready")
                if any(m in line for m in SERVER_START_MARKERS):
                    server_started = True
                    print(f"[verify_world_create] +{time.time() - start_ts:.1f}s {line[:130]}")
                if any(m in line for m in SERVER_READY_MARKERS):
                    server_ready = True
                    print(f"[verify_world_create] +{time.time() - start_ts:.1f}s {line[:130]}")
                if any(m in line for m in PLAYER_JOIN_MARKERS):
                    if not player_joined:
                        player_joined_at = time.time()
                    player_joined = True
                    print(f"[verify_world_create] +{time.time() - start_ts:.1f}s {line[:130]}")
                if "Starting JEI took" in line:
                    jei_ready = True
                    print(f"[verify_world_create] +{time.time() - start_ts:.1f}s {line[:130]}")
        if args.wait_marker and not wait_marker_seen and progress_log.exists():
            try:
                psize = progress_log.stat().st_size
                if psize < progress_pos:
                    progress_pos = 0
                if psize > progress_pos:
                    with open(progress_log, "r", encoding="utf-8", errors="replace") as pf:
                        pf.seek(progress_pos)
                        pchunk = pf.read()
                        progress_pos = pf.tell()
                    for pline in pchunk.splitlines():
                        if any(m in pline for m in WAIT_MARKER_ABORT_MARKERS):
                            fatal_hits.append(f"[playtest_progress.log] {pline}")
            except OSError:
                pass
        if stdout_log.exists():
            try:
                ssize = stdout_log.stat().st_size
                if ssize < stdout_pos:
                    stdout_pos = 0
                if ssize > stdout_pos:
                    with open(stdout_log, "r", encoding="utf-8", errors="replace") as sf:
                        sf.seek(stdout_pos)
                        schunk = sf.read()
                        stdout_pos = sf.tell()
                    for sline in schunk.splitlines():
                        if "OutOfMemoryError" in sline:
                            fatal_hits.append(f"[stdout] {sline}")
            except OSError:
                pass

    try:
        # Phase 1: Wait for Title Screen
        while time.time() - start_ts < args.timeout:
            time.sleep(1.2)
            poll_log()

            new_crashes = (set(crash_dir.glob("*.txt")) - existing_crashes) if crash_dir.exists() else set()
            if new_crashes:
                fatal_hits.append(f"New crash report: {sorted(new_crashes)[0].name}")
            if fatal_hits:
                print(f"[verify_world_create] FAIL during boot: {fatal_hits[0]}")
                return 1
            if proc.poll() is not None:
                print(f"[verify_world_create] FAIL: process exited prematurely rc={proc.returncode}")
                return 1

            if title_marker and atlas_ready and sound_ready:
                if title_ready_at is None:
                    title_ready_at = time.time()
                    print(f"[verify_world_create] Title Screen detected at +{title_ready_at - start_ts:.1f}s; settling...")
                elif time.time() - title_ready_at >= args.settle_title:
                    win = find_mc_window_for_pid(proc.pid)
                    if win is not None:
                        hwnd, win_title = win
                        print(f"[verify_world_create] Window found: {hex(hwnd)} '{win_title}'")
                        break
        else:
            print(f"[verify_world_create] FAIL: timeout after {args.timeout}s waiting for Title Screen")
            return 1

        # Phase 2: Automate Singleplayer -> Create New World -> Create New World
        assert hwnd is not None
        bring_to_front(hwnd)
        cw, ch = get_client_size(hwnd)
        pts = compute_button_points(cw, ch, gui_scale_opt)
        print(f"[verify_world_create] Client size {cw}x{ch}, guiScale_opt={gui_scale_opt}, scale={pts['scale'][0]}")

        sp_x, sp_y = pts["singleplayer"]
        print(f"[verify_world_create] Clicking Singleplayer at ({sp_x}, {sp_y})...")
        post_left_click(hwnd, sp_x, sp_y)
        last_sp_click_at = time.time()
        sp_click_retries = 0
        max_sp_click_retries = 4
        sp_click_retry_interval = 15.0

        if pre_saves:
            sel_wait_start = time.time()
            while not select_world_ready and not create_world_ready and time.time() - sel_wait_start < 90:
                time.sleep(1.0)
                poll_log()
                if fatal_hits or registry_errors or proc.poll() is not None:
                    break
                if (
                    not select_world_ready
                    and not create_world_ready
                    and sp_click_retries < max_sp_click_retries
                    and time.time() - last_sp_click_at >= sp_click_retry_interval
                ):
                    sp_click_retries += 1
                    last_sp_click_at = time.time()
                    bring_to_front(hwnd)
                    print(
                        f"[verify_world_create] +{last_sp_click_at - start_ts:.1f}s "
                        f"select_world_screen not yet seen; retrying Singleplayer "
                        f"({sp_click_retries}/{max_sp_click_retries}) at ({sp_x}, {sp_y})..."
                    )
                    post_left_click(hwnd, sp_x, sp_y)
            if not create_world_ready:
                sel_x, sel_y = pts["select_world_create"]
                print(f"[verify_world_create] Existing saves detected ({len(pre_saves)}); clicking SelectWorld 'Create New World' at ({sel_x}, {sel_y})...")
                post_left_click(hwnd, sel_x, sel_y)

        print("[verify_world_create] Waiting for CreateWorldScreen (preparing world creation datapacks)...")
        cw_wait_start = time.time()
        log_pos_at_sp = last_pos
        while not create_world_ready and time.time() - cw_wait_start < args.world_timeout:
            time.sleep(1.5)
            poll_log()
            new_crashes = (set(crash_dir.glob("*.txt")) - existing_crashes) if crash_dir.exists() else set()
            if new_crashes:
                fatal_hits.append(f"New crash report: {sorted(new_crashes)[0].name}")
            if registry_errors:
                print(f"[verify_world_create] FAIL: Registry loading errors detected ({len(registry_errors)}):")
                for err in registry_errors[:10]:
                    print(f"  {err}")
                return 1
            if fatal_hits:
                print(f"[verify_world_create] FAIL: fatal error preparing CreateWorldScreen: {fatal_hits[0]}")
                return 1
            if proc.poll() is not None:
                print(f"[verify_world_create] FAIL: process exited while preparing CreateWorldScreen rc={proc.returncode}")
                return 1
            # Retry Singleplayer click if MC stayed idle on TitleScreen (no new datapack log activity)
            if (
                not pre_saves
                and not select_world_ready
                and not create_world_ready
                and last_pos == log_pos_at_sp
                and sp_click_retries < max_sp_click_retries
                and time.time() - last_sp_click_at >= sp_click_retry_interval
            ):
                sp_click_retries += 1
                last_sp_click_at = time.time()
                bring_to_front(hwnd)
                print(
                    f"[verify_world_create] +{last_sp_click_at - start_ts:.1f}s "
                    f"CreateWorldScreen/log idle; retrying Singleplayer "
                    f"({sp_click_retries}/{max_sp_click_retries}) at ({sp_x}, {sp_y})..."
                )
                post_left_click(hwnd, sp_x, sp_y)

        if not create_world_ready:
            print(f"[verify_world_create] FAIL: timeout after {args.world_timeout}s waiting for CreateWorldScreen")
            capture_window_png(hwnd, shot_path)
            return 1

        time.sleep(2.5)
        bring_to_front(hwnd)
        cw_x, cw_y = pts["create_world_confirm"]
        print(f"[verify_world_create] Clicking CreateWorld 'Create New World' at ({cw_x}, {cw_y})...")
        post_left_click(hwnd, cw_x, cw_y)
        clicked_flow = True
        last_create_click_at = time.time()
        create_click_retries = 0
        max_create_click_retries = 4
        create_click_retry_interval = 15.0

        # Phase 3: Wait for RegistryDataLoader + integrated server + player join
        world_wait_start = time.time()
        while time.time() - world_wait_start < args.world_timeout:
            time.sleep(1.5)
            poll_log()

            new_crashes = (set(crash_dir.glob("*.txt")) - existing_crashes) if crash_dir.exists() else set()
            if new_crashes:
                fatal_hits.append(f"New crash report: {sorted(new_crashes)[0].name}")

            if registry_errors:
                print(f"[verify_world_create] FAIL: Registry loading errors detected ({len(registry_errors)}):")
                for err in registry_errors[:10]:
                    print(f"  {err}")
                return 1
            if fatal_hits:
                print(f"[verify_world_create] FAIL: fatal error during world creation: {fatal_hits[0]}")
                return 1
            if disconnect_hits:
                print(f"[verify_world_create] FAIL: client disconnected during world join ({len(disconnect_hits)}):")
                for err in disconnect_hits[:10]:
                    print(f"  {err}")
                capture_window_png(hwnd, shot_path)
                return 1
            if proc.poll() is not None:
                print(f"[verify_world_create] FAIL: process exited during world creation rc={proc.returncode}")
                return 1

            if (
                not server_started
                and not player_joined
                and not server_ready
                and create_click_retries < max_create_click_retries
                and time.time() - last_create_click_at >= create_click_retry_interval
            ):
                create_click_retries += 1
                last_create_click_at = time.time()
                bring_to_front(hwnd)
                print(
                    f"[verify_world_create] +{last_create_click_at - start_ts:.1f}s "
                    f"server_started not yet seen; retrying CreateWorld 'Create New World' "
                    f"({create_click_retries}/{max_create_click_retries}) at ({cw_x}, {cw_y})..."
                )
                post_left_click(hwnd, cw_x, cw_y)

            if server_started and player_joined:
                if not jei_ready:
                    waited_jei = time.time() - (player_joined_at if player_joined_at is not None else start_ts)
                    if waited_jei < args.jei_timeout:
                        if not jei_wait_logged:
                            jei_wait_logged = True
                            print(
                                f"[verify_world_create] +{time.time() - start_ts:.1f}s "
                                f"World joined; waiting for 'Starting JEI took' (fallback {args.jei_timeout:.0f}s)..."
                            )
                        continue
                    jei_ready = True
                    print(
                        f"[verify_world_create] +{time.time() - start_ts:.1f}s "
                        f"'Starting JEI took' not seen after {waited_jei:.1f}s; starting settle timer."
                    )
                if world_ready_at is None:
                    world_ready_at = time.time()
                    settle_target = 15.0 if args.wait_marker else args.settle_world
                    print(f"[verify_world_create] World joined/JEI ready at +{world_ready_at - start_ts:.1f}s; settling {settle_target}s...")
                elif time.time() - world_ready_at >= (15.0 if args.wait_marker else args.settle_world):
                    poll_log()
                    new_crashes = (set(crash_dir.glob("*.txt")) - existing_crashes) if crash_dir.exists() else set()
                    if new_crashes:
                        fatal_hits.append(f"New crash report: {sorted(new_crashes)[0].name}")
                    if registry_errors or fatal_hits or disconnect_hits or proc.poll() is not None:
                        continue
                    if args.wait_marker:
                        break
                    cap_info = capture_window_png(hwnd, shot_path)
                    print(f"[verify_world_create] SCREENSHOT: {cap_info}")
                    success = True
                    break
        else:
            print(
                f"[verify_world_create] FAIL: timeout after {args.world_timeout}s waiting for world join "
                f"(clicked={clicked_flow}, server_started={server_started}, server_ready={server_ready}, "
                f"player_joined={player_joined}, jei_ready={jei_ready})"
            )
            capture_window_png(hwnd, shot_path)
            return 1

        if args.wait_marker:
            marker_wait_start = time.time()
            if not wait_marker_seen:
                print(
                    f"[verify_world_create] +{marker_wait_start - start_ts:.1f}s "
                    f"Waiting up to {args.marker_timeout:.0f}s for marker {args.wait_marker!r}..."
                )
            while not wait_marker_seen and time.time() - marker_wait_start < args.marker_timeout:
                time.sleep(1.5)
                poll_log()
                new_crashes = (set(crash_dir.glob("*.txt")) - existing_crashes) if crash_dir.exists() else set()
                if new_crashes:
                    fatal_hits.append(f"New crash report: {sorted(new_crashes)[0].name}")
                if registry_errors:
                    print(f"[verify_world_create] FAIL: Registry loading errors during marker wait ({len(registry_errors)}):")
                    for err in registry_errors[:10]:
                        print(f"  {err}")
                    return 1
                if fatal_hits:
                    print(f"[verify_world_create] FAIL: fatal error during marker wait: {fatal_hits[0]}")
                    return 1
                if disconnect_hits:
                    print(f"[verify_world_create] FAIL: client disconnected during marker wait ({len(disconnect_hits)}):")
                    for err in disconnect_hits[:10]:
                        print(f"  {err}")
                    capture_window_png(hwnd, shot_path)
                    return 1
                if proc.poll() is not None:
                    print(f"[verify_world_create] FAIL: process exited during marker wait rc={proc.returncode}")
                    return 1
            if not wait_marker_seen:
                print(
                    f"[verify_world_create] FAIL: timeout after {args.marker_timeout:.0f}s "
                    f"waiting for marker {args.wait_marker!r}"
                )
                cap_info = capture_window_png(hwnd, shot_path)
                print(f"[verify_world_create] SCREENSHOT: {cap_info}")
                return 1
            cap_info = capture_window_png(hwnd, shot_path)
            print(f"[verify_world_create] SCREENSHOT: {cap_info}")
            success = True
    finally:
        shutdown_client(proc, hwnd)
        out_f.close()
        poll_log()
        post_crashes = (set(crash_dir.glob("*.txt")) - existing_crashes) if crash_dir.exists() else set()
        for cp_file in sorted(post_crashes):
            msg = f"New crash report: {cp_file.name}"
            if msg not in fatal_hits:
                fatal_hits.append(msg)
        if success and (fatal_hits or disconnect_hits or registry_errors or post_crashes):
            print(
                f"[verify_world_create] FAIL: post-settle/shutdown error(s) detected "
                f"(fatal={len(fatal_hits)}, disconnect={len(disconnect_hits)}, "
                f"registry={len(registry_errors)}, new_crashes={len(post_crashes)}):"
            )
            for item in (fatal_hits + disconnect_hits + registry_errors)[:10]:
                print(f"  {item}")
            success = False
        if args.cleanup_save:
            post_saves = list_world_saves(saves_dir)
            for new_save in sorted(post_saves - pre_saves):
                shutil.rmtree(saves_dir / new_save, ignore_errors=True)
                print(f"[verify_world_create] Cleaned up test save: {new_save}")

        if not success:
            if stdout_log.exists():
                slines = stdout_log.read_text(encoding="utf-8", errors="replace").splitlines()
                if slines:
                    print("=== LAST 40 LINES OF verify_world_create_stdout.log ===")
                    print("\n".join(slines[-40:]))
            if latest_log.exists():
                lines = latest_log.read_text(encoding="utf-8", errors="replace").splitlines()
                print("=== LAST 40 LINES OF latest.log ===")
                print("\n".join(lines[-40:]))

    if success:
        print(
            f"[verify_world_create] WORLD_CREATE_SUCCESS in {time.time() - start_ts:.1f}s "
            f"(registry_errors=0, fatal=0, disconnect=0, server_started={server_started}, "
            f"server_ready={server_ready}, player_joined={player_joined}, jei_ready={jei_ready})"
        )
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
