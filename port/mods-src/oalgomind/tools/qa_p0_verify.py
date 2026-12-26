#!/usr/bin/env python3
"""Live zero-fake-pass verification of all 4 P0 fixes on the local MC 26.4 client.

Tests inside ONE live MC 26.4 session:
  1. Sodium #859 terrain rendering + 25-chunk flight across D1-D14
  2. Functional Storage 47 drawer blockstates (D13 existing + all 6 facings + IF infinity_backpack 0 WARNs)
  3. Immersive Engineering 156 split multiblock models (D5 + fresh Engineer's Hammer forming + real pressing/crushing)
  4. Live probes for Phase-2 schematic fixes (DE Energy Core Activate, PNC Compressor/Charging, ChunkLoader/TrashCan GUI)
  5. Distant Horizons Config GUI (patch 2u F_FULL VerifyError fix — in-world via Pause/Options AND TitleScreen fallback)
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from oalgomind_sdk import OalgoMindClient  # noqa: E402

GAME_DIR = Path(
    os.environ.get("OALGOMIND_GAME_DIR")
    or Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "OalgoCraft" / "_client" / "game"
)
W2_BUNDLE = Path(os.environ.get("OALGOMIND_BUNDLE_DIR", "")) if os.environ.get("OALGOMIND_BUNDLE_DIR") else None
OUT_DIR = REPO_ROOT / "qa_outputs" / "p0_verify"


def sync_bundle_to_game() -> int:
    if W2_BUNDLE is None or not W2_BUNDLE.is_dir():
        print("[SYNC] OALGOMIND_BUNDLE_DIR not set; skipping jar sync", flush=True)
        return 0
    mods_dir = GAME_DIR / "mods"
    synced = 0
    for src in sorted(W2_BUNDLE.glob("*.jar")):
        dst = mods_dir / src.name
        h_src = hashlib.sha256(src.read_bytes()).hexdigest()
        h_dst = hashlib.sha256(dst.read_bytes()).hexdigest() if dst.is_file() else ""
        if h_src != h_dst:
            dst.write_bytes(src.read_bytes())
            synced += 1
            print(f"[SYNC] {src.name} -> game/mods (sha256={h_src[:12]})", flush=True)
    mismatches = [
        src.name
        for src in sorted(W2_BUNDLE.glob("*.jar"))
        if not (mods_dir / src.name).is_file()
        or hashlib.sha256(src.read_bytes()).hexdigest() != hashlib.sha256((mods_dir / src.name).read_bytes()).hexdigest()
    ]
    if mismatches:
        raise RuntimeError(f"Bundle sync verification failed: {mismatches}")
    print(f"[SYNC] Verified 0 mismatches across {len(list(W2_BUNDLE.glob('*.jar')))} JARs (synced {synced})", flush=True)
    return synced


def send_escape_to_mc_window() -> bool:
    """Send VK_ESCAPE to the Minecraft GLFW window by PID from .oalgomind-launcher.json."""
    try:
        state_file = GAME_DIR / ".oalgomind-launcher.json"
        if not state_file.is_file():
            return False
        pid = int(json.loads(state_file.read_text(encoding="utf-8")).get("minecraft_pid") or 0)
        if pid <= 0:
            return False
        user32 = ctypes.windll.user32
        target_hwnds: list[int] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def enum_cb(hwnd, _lparam):
            wpid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid and user32.IsWindowVisible(hwnd):
                target_hwnds.append(int(hwnd))
            return True

        user32.EnumWindows(enum_cb, 0)
        if not target_hwnds:
            return False
        hwnd = target_hwnds[0]
        WM_KEYDOWN = 0x0100
        WM_KEYUP = 0x0101
        VK_ESCAPE = 0x1B
        # scancode 0x01 for Escape
        user32.PostMessageW(hwnd, WM_KEYDOWN, VK_ESCAPE, (0x01 << 16) | 1)
        time.sleep(0.08)
        user32.PostMessageW(hwnd, WM_KEYUP, VK_ESCAPE, (1 << 31) | (1 << 30) | (0x01 << 16) | 1)
        return True
    except Exception as exc:
        print(f"  [send_escape_to_mc_window err] {exc}", flush=True)
        return False


def run_p0_checks(client: OalgoMindClient, out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {}

    def cmd(c: str) -> Any:
        return client.rpc("world.command", {"command": c.lstrip("/")})

    def shot(name: str) -> str | None:
        path = out_dir / name
        try:
            res = client.screenshot(path=path, fmt="png")
            print(f"  [SHOT] {name} ({res.get('bytes', path.stat().st_size if path.exists() else 0)} bytes)", flush=True)
            return str(path)
        except Exception as exc:
            print(f"  [SHOT ERR] {name}: {exc}", flush=True)
            return None

    def _extract_pos() -> tuple[float, float, float] | None:
        try:
            vit = client.vitals()
            if isinstance(vit, dict):
                for sub in ("position", "pos"):
                    d = vit.get(sub)
                    if isinstance(d, dict) and all(isinstance(d.get(k), (int, float)) for k in ("x", "y", "z")):
                        return float(d["x"]), float(d["y"]), float(d["z"])
        except Exception:
            pass
        return None

    def look_at(
        px: float, py: float, pz: float, tx: float, ty: float, tz: float,
        settle: float = 0.6, max_attempts: int = 5, tol: float = 3.0, wait_ticks: int = 15,
    ) -> bool:
        dx, dy, dz = tx - px, ty - (py + 1.62), tz - pz
        horiz = math.hypot(dx, dz)
        yaw = math.degrees(math.atan2(-dx, dz))
        pitch = max(-89.0, min(89.0, math.degrees(-math.atan2(dy, max(horiz, 1e-6)))))
        for attempt in range(max_attempts):
            client.rpc("world.command", {
                "command": f"tp @s {px:.2f} {py:.2f} {pz:.2f} {yaw:.2f} {pitch:.2f}",
                "waitTicks": wait_ticks,
            })
            time.sleep(max(0.4, settle if attempt == 0 else 0.7))
            pos = _extract_pos()
            if pos is not None and math.dist(pos, (px, py, pz)) <= tol:
                return True
        return False

    def close_ui() -> None:
        for _ in range(4):
            insp = client.ui_inspect()
            if not insp.get("open"):
                return
            client.ui_close()
            time.sleep(0.25)

    def wait_chunk_loaded(x: int, y: int, z: int, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            r = client.block_at(x, y, z)
            if r.get("ok") and r.get("id") != "minecraft:void_air":
                return
            time.sleep(0.25)

    close_ui()
    cmd("gamemode creative @s")
    cmd("time set 6000")
    cmd("weather clear")
    cmd("clear @s")

    # =========================================================================
    # TEST 1: SODIUM #859 TERRAIN + 25-CHUNK FLIGHT TEST
    # =========================================================================
    print("\n=== TEST 1: SODIUM #859 25-CHUNK FLIGHT TEST ===", flush=True)
    # Exact user screenshot position (x=101, z=151, y=-60)
    look_at(101.0, -58.0, 151.0, 75.0, -60.0, 151.0, settle=2.0)
    shot("p0_terrain_user_spot.png")

    flight_hops = [
        (135.0, -48.0, 151.0, 175.0, -60.0, 115.0, None),
        (180.0, -45.0, 105.0, 225.0, -60.0, 70.0, None),
        (230.0, -42.0, 65.0, 265.0, -60.0, 40.0, "p0_flight_1_d1comm.png"),
        (275.0, -45.0, 25.0, 200.0, -60.0, 10.0, None),
        (170.0, -45.0, 10.0, 90.0, -60.0, 10.0, None),
        (80.0, -45.0, 20.0, 15.0, -60.0, 25.0, "p0_flight_2_d1_d2.png"),
        (20.0, -45.0, 110.0, 20.0, -60.0, 195.0, None),
        (20.0, -45.0, 235.0, 32.0, -60.0, 320.0, None),
        (42.0, -45.0, 335.0, 18.0, -60.0, 365.0, "p0_flight_3_d10_d11.png"),
        (45.0, -45.0, 415.0, 65.0, -60.0, 455.0, None),
        (72.0, -42.0, 468.0, 102.0, -60.0, 485.0, "p0_flight_4_d13_d14.png"),
    ]
    for px, py, pz, tx, ty, tz, sname in flight_hops:
        look_at(px, py, pz, tx, ty, tz, settle=1.5)
        if sname:
            time.sleep(1.5)
            shot(sname)
    results["test1_flight"] = {"hops": len(flight_hops), "distance_chunks_approx": 35}

    # =========================================================================
    # TEST 2: FUNCTIONAL STORAGE DRAWERS (D13 EXISTING + ALL 6 FACINGS)
    # =========================================================================
    print("\n=== TEST 2: FUNCTIONAL STORAGE DRAWERS ===", flush=True)
    # Exact D13 user screenshot area (oak_4 at [1,-60,448], compacting_drawer at [2,-60,448])
    look_at(1.8, -58.8, 451.2, 1.5, -59.5, 448.5, settle=2.0)
    shot("p0_fs_d13_drawers.png")
    d13_oak4 = client.block_at(1, -60, 448)
    d13_comp = client.block_at(2, -60, 448)
    print("  D13 oak_4:", d13_oak4.get("id"), d13_oak4.get("properties"), flush=True)
    print("  D13 compacting:", d13_comp.get("id"), d13_comp.get("properties"), flush=True)

    # Teleport FIRST so chunks around (-56, -60, 150) are loaded before setblock!
    look_at(-56.0, -58.0, 154.5, -56.0, -59.5, 150.5, settle=1.5)
    wait_chunk_loaded(-57, -61, 150)
    cmd("fill -62 -60 148 -50 -56 153 minecraft:air")
    cmd("fill -62 -61 148 -50 -61 153 minecraft:grass_block")
    fs_placements = [
        (-60, -60, 150, "functionalstorage:oak_1[facing=down,subfacing=south]"),
        (-59, -60, 150, "functionalstorage:oak_2[facing=north,subfacing=south]"),
        (-58, -60, 150, "functionalstorage:oak_4[facing=south,subfacing=south]"),
        (-57, -60, 150, "functionalstorage:compacting_drawer[facing=south,subfacing=south]"),
        (-56, -60, 150, "functionalstorage:compacting_drawer[facing=east,subfacing=south]"),
        (-55, -60, 150, "functionalstorage:compacting_drawer[facing=up,subfacing=south]"),
        (-54, -60, 150, "functionalstorage:fluid_1[facing=down,subfacing=south]"),
        (-53, -60, 150, "functionalstorage:ender_drawer[facing=down,subfacing=south]"),
        (-52, -60, 150, "functionalstorage:storage_controller[subfacing=south]"),
    ]
    for bx, by, bz, bstate in fs_placements:
        cmd(f"setblock {bx} {by} {bz} {bstate} replace")
    cmd('setblock -57 -59 150 minecraft:hopper[facing=down]{Items:[{Slot:0b,id:"minecraft:iron_block",count:16}]} replace')
    look_at(-56.0, -58.3, 154.5, -56.0, -59.5, 150.5, settle=2.0)
    shot("p0_fs_all_facings.png")
    fs_snap = client.rpc("factory.snapshot", {"x": -57, "y": -60, "z": 150})
    print("  FS compacting drawer snapshot:", json.dumps(fs_snap)[:350], flush=True)
    results["test2_fs"] = {"d13_oak4": d13_oak4.get("properties"), "d13_comp": d13_comp.get("properties"), "compacting_snapshot": fs_snap}

    # =========================================================================
    # TEST 3: IMMERSIVE ENGINEERING SPLIT MULTIBLOCK MODELS + HAMMER FORMING
    # =========================================================================
    print("\n=== TEST 3: IMMERSIVE ENGINEERING MULTIBLOCKS ===", flush=True)
    # 3a: Existing d5_immersive_addons_formed after fixing multiblockslave=false on masters
    look_at(99.5, -57.8, 152.5, 99.5, -59.0, 148.5, settle=1.5)
    wait_chunk_loaded(99, -59, 148)
    cmd('setblock 99 -59 148 immersiveengineering:metal_press[facing=north,mirrored=false,multiblockslave=false]{ie_mb:{posInMB:[I;1,1,0]}} replace')
    cmd('setblock 106 -59 149 immersiveengineering:crusher[facing=north,mirrored=false,multiblockslave=false]{ie_mb:{posInMB:[I;2,1,1]}} replace')
    time.sleep(1.5)
    shot("p0_ie_d5_metal_press.png")
    look_at(106.5, -57.0, 155.0, 106.5, -58.8, 149.5, settle=1.8)
    shot("p0_ie_d5_crusher.png")

    # 3b: Fresh Engineer's Hammer forming of Metal Press, Crusher, Coke Oven, Blast Furnace, Alloy Kiln!
    look_at(-54.0, -56.0, 106.0, -54.0, -59.0, 100.0, settle=1.5)
    wait_chunk_loaded(-59, -61, 100)
    cmd("fill -64 -60 76 -38 -52 112 minecraft:air")
    cmd("fill -64 -61 76 -38 -61 112 minecraft:grass_block")
    cmd("place template immersiveengineering:multiblocks/metal_press -60 -60 100")
    cmd("place template immersiveengineering:multiblocks/crusher -52 -60 100")
    cmd("place template immersiveengineering:multiblocks/coke_oven -60 -60 84")
    cmd("place template immersiveengineering:multiblocks/blast_furnace -54 -60 84")
    cmd("place template immersiveengineering:multiblocks/alloy_smelter -48 -60 84")
    time.sleep(0.8)

    cmd("item replace entity @s hotbar.0 with immersiveengineering:hammer 1")
    client.hotbar(0)
    time.sleep(0.3)

    hammer_targets = [
        ("metal_press", (-59, -59, 100), (-58.5, -59.0, 102.5), "south"),
        ("crusher", (-50, -59, 102), (-49.5, -59.0, 104.8), "south"),
        ("coke_oven", (-59, -59, 86), (-58.5, -59.0, 88.5), "south"),
        ("blast_furnace", (-53, -59, 86), (-52.5, -59.0, 88.5), "south"),
        ("alloy_smelter", (-47, -59, 85), (-46.5, -59.0, 87.5), "south"),
    ]
    formed_blocks = {}
    for label, (bx, by, bz), (px, py, pz), face in hammer_targets:
        look_at(px, py, pz, bx + 0.5, by + 0.5, bz + 0.5, settle=0.4)
        res = client.rpc("block.interact", {
            "x": bx, "y": by, "z": bz, "face": face, "hand": "main_hand",
            "item": "immersiveengineering:hammer", "clearHand": False, "expectScreen": False,
        })
        time.sleep(0.8)
        ba = client.block_at(bx, by, bz)
        print(f"  Hammer {label} ({bx},{by},{bz}) -> ok={res.get('ok', True)} block={ba.get('id')} props={ba.get('properties')}", flush=True)
        formed_blocks[label] = {"id": ba.get("id"), "properties": ba.get("properties")}

    cmd("clear @s")
    look_at(-58.5, -57.5, 104.8, -58.5, -58.8, 100.5, settle=1.8)
    shot("p0_ie_hammer_press.png")
    look_at(-49.5, -56.5, 108.0, -49.5, -58.5, 101.5, settle=1.8)
    shot("p0_ie_hammer_crusher.png")
    look_at(-54.0, -55.0, 111.0, -54.0, -58.5, 101.0, settle=1.8)
    shot("p0_ie_hammer_both.png")
    look_at(-53.0, -56.5, 92.5, -53.0, -58.5, 85.0, settle=1.8)
    shot("p0_ie_stone_multiblocks.png")

    # 3c: Test REAL production on Hammer-formed Metal Press & Crusher!
    # Inspect Metal Press actual blocks to locate energy port & piston
    cmd("setblock -59 -57 100 immersiveengineering:capacitor_creative replace")
    cmd("setblock -57 -59 100 minecraft:barrel[facing=west] replace")
    cmd("setblock -61 -59 100 minecraft:barrel[facing=east] replace")
    cmd("item replace entity @s hotbar.0 with immersiveengineering:mold_plate 1")
    client.hotbar(0)
    look_at(-58.5, -59.0, 102.5, -58.5, -58.5, 100.5, settle=0.4)
    r_mold = client.rpc("block.interact", {
        "x": -59, "y": -59, "z": 100, "face": "south", "hand": "main_hand",
        "item": "immersiveengineering:mold_plate", "clearHand": False, "expectScreen": False,
    })
    print("  Metal Press install mold:", r_mold.get("ok", True), flush=True)
    cmd("clear @s")
    cmd('summon minecraft:item -59.5 -58.6 100.5 {Item:{id:"minecraft:iron_ingot",count:4}}')
    # Power Crusher at exact energy_input0 [4,1,1] facing=up -> capacitor at (-48,-58,101)!
    cmd("setblock -48 -58 101 immersiveengineering:capacitor_creative replace")
    cmd('summon minecraft:item -49.5 -56.5 101.5 {Item:{id:"minecraft:cobblestone",count:8}}')
    time.sleep(6.0)
    mp_master = client.rpc("factory.snapshot", {"x": -59, "y": -59, "z": 100})
    mp_barrel_e = client.rpc("factory.snapshot", {"x": -57, "y": -59, "z": 100})
    mp_barrel_w = client.rpc("factory.snapshot", {"x": -61, "y": -59, "z": 100})
    cr_master = client.rpc("factory.snapshot", {"x": -50, "y": -59, "z": 101})
    print("  MP master:", json.dumps(mp_master)[:350], flush=True)
    print("  MP barrel E:", json.dumps(mp_barrel_e)[:250], flush=True)
    print("  MP barrel W:", json.dumps(mp_barrel_w)[:250], flush=True)
    print("  CR master:", json.dumps(cr_master)[:350], flush=True)
    results["test3_ie"] = {
        "formed": formed_blocks,
        "mp_barrel_e": mp_barrel_e,
        "mp_barrel_w": mp_barrel_w,
        "mp_master_snbt": str(mp_master)[:400],
        "cr_master_snbt": str(cr_master)[:400],
    }

    # =========================================================================
    # TEST 4: LIVE PROBES FOR PHASE 2 FIXES
    # =========================================================================
    print("\n=== TEST 4: PHASE-2 LIVE PROBES ===", flush=True)
    # 4a: Draconic Energy Core GUI & Activate button
    look_at(100.5, -57.5, 493.5, 100.5, -57.5, 490.5, settle=1.5)
    wait_chunk_loaded(100, -58, 490)
    client.block_interact(100, -58, 490, face="south", hand="main")
    time.sleep(0.8)
    de_insp = client.ui_inspect()
    print("  DE EnergyCore screen:", de_insp.get("screenClass"), "title:", de_insp.get("title"), "widgets:", len(de_insp.get("widgets", [])), flush=True)
    for w in de_insp.get("widgets", []):
        print("    DE widget:", w.get("text"), f"({w.get('x')},{w.get('y')} {w.get('width')}x{w.get('height')}) active={w.get('active')}", flush=True)
    shot("p0_probe_de_energy_core_gui.png")
    act_btn = next((w for w in de_insp.get("widgets", []) if "activate" in str(w.get("text") or "").lower()), None)
    if act_btn:
        client.ui_click(x=act_btn["x"] + act_btn["width"] // 2, y=act_btn["y"] + act_btn["height"] // 2, button=0)
        time.sleep(1.5)
    close_ui()
    de_snap = client.rpc("factory.snapshot", {"x": 100, "y": -58, "z": 490})
    print("  DE EnergyCore AFTER Activate:", json.dumps(de_snap)[:400], flush=True)
    results["probe_de_energy_core"] = de_snap

    # 4b: Advanced Chunk Loader & TrashCan GUI
    look_at(78.5, -59.0, 407.5, 78.5, -59.5, 405.5, settle=1.2)
    wait_chunk_loaded(78, -60, 405)
    cl_snap = client.rpc("factory.snapshot", {"x": 78, "y": -60, "z": 405})
    print("  ChunkLoader snap:", json.dumps(cl_snap)[:300], flush=True)
    client.block_interact(78, -60, 405, face="south", hand="main")
    time.sleep(0.7)
    cl_insp = client.ui_inspect()
    print("  ChunkLoader GUI:", cl_insp.get("screenClass"), "title:", repr(cl_insp.get("title")), "widgets:", len(cl_insp.get("widgets", [])), flush=True)
    close_ui()

    look_at(69.5, -59.0, 407.5, 69.5, -59.5, 405.5, settle=1.0)
    client.block_interact(69, -60, 405, face="south", hand="main")
    time.sleep(0.7)
    tc_insp = client.ui_inspect()
    print("  TrashCan GUI:", tc_insp.get("screenClass"), "title:", repr(tc_insp.get("title")), flush=True)
    close_ui()

    # 4c: PNC Air Compressor orientation + charging test
    look_at(33.5, -59.0, 325.0, 33.5, -59.5, 322.0, settle=1.2)
    wait_chunk_loaded(33, -60, 322)
    cmd("setblock 33 -60 322 pneumaticcraft:air_compressor[facing=north,on=false,waterlogged=false] replace")
    cmd("fill 34 -60 322 37 -60 322 minecraft:air")
    cmd('data merge block 33 -60 322 {UpgradeInventory:{Size:4,Items:[{Slot:0,id:"pneumaticcraft:security_upgrade",count:1}]}}')
    cmd('data merge block 33 -60 321 {Items:{Size:1,Items:[{Slot:0,id:"pneumaticcraft:pneumatic_wrench",count:1}]}}')
    time.sleep(4.0)
    pnc_comp = client.rpc("factory.snapshot", {"x": 33, "y": -60, "z": 322})
    pnc_chg = client.rpc("factory.snapshot", {"x": 33, "y": -60, "z": 321})
    print("  PNC Air Compressor snap:", json.dumps(pnc_comp)[:350], flush=True)
    print("  PNC Charging Station snap:", json.dumps(pnc_chg)[:350], flush=True)
    results["probe_pnc"] = {"comp": pnc_comp, "chg": pnc_chg}

    # =========================================================================
    # TEST 5: DISTANT HORIZONS CONFIG GUI (in-world Pause -> Options -> DH, fallback TitleScreen)
    # =========================================================================
    print("\n=== TEST 5: DISTANT HORIZONS CONFIG GUI ===", flush=True)
    # Position over solid green factories first so background behind DH config is visible!
    look_at(101.0, -56.0, 151.0, 80.0, -60.0, 151.0, settle=1.5)
    last_seq = client.rpc("logs.recent", {"limit": 20}).get("lastSeq", 0)

    def wlabel(w: dict[str, Any]) -> str:
        return str(w.get("message") or w.get("value") or w.get("hint") or w.get("text") or "").strip()

    def wclass(w: dict[str, Any]) -> str:
        return str(w.get("class") or w.get("simpleClass") or w.get("className") or "")

    def click_widget(w: dict[str, Any]) -> None:
        cx = w.get("centerX", int(w["x"]) + int(w["width"]) // 2)
        cy = w.get("centerY", int(w["y"]) + int(w["height"]) // 2)
        client.ui_click(x=cx, y=cy, button=0)

    def poll_screen(pred: Any, timeout_s: float = 4.0, interval_s: float = 0.2) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_s
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = client.ui_inspect()
            if pred(last):
                return last
            time.sleep(interval_s)
        return last

    def verify_dh_screen(dh_insp: dict[str, Any], route_used: str) -> dict[str, Any]:
        sc = str(dh_insp.get("screenClass") or "")
        title = str(dh_insp.get("title") or "")
        widgets = dh_insp.get("widgets") or []
        list_children = [int(w.get("childCount", 0)) for w in widgets if w.get("kind") == "list"]
        max_list_children = max(list_children) if list_children else 0
        nested_count = sum(
            1 for w in widgets
            if int(w.get("depth", 0)) >= 1
            and (wlabel(w) != "" or w.get("kind") in ("button", "cycle_button", "edit_box", "slider", "checkbox"))
        )
        has_footer = any(any(k in wlabel(w).lower() for k in ("done", "back", "fatto", "indietro")) for w in widgets)
        screen_ok = "DhConfigScreen" in sc or "ClassicConfigGUI" in sc or "distant horizons" in title.lower()
        opened = screen_ok and len(widgets) >= 6 and max_list_children >= 1 and nested_count >= 1 and has_footer
        print(
            f"  DH screen ({route_used}): {sc} title={title!r} widgets={len(widgets)} "
            f"listChildCount={max_list_children} nested={nested_count} footer={has_footer}",
            flush=True,
        )
        for w in widgets[:25]:
            print("    DH widget:", repr(wlabel(w)), wclass(w), f"({w.get('x')},{w.get('y')} {w.get('width')}x{w.get('height')})", flush=True)
        shot("p0_dh_config_open.png")
        client.ui_key("escape")
        after_esc = poll_screen(lambda i: str(i.get("screenClass") or "") != sc, timeout_s=3.0)
        if after_esc.get("open") and not any(t in str(after_esc.get("screenClass") or "") for t in ("TitleScreen", "IceAndFireMainMenu", "PauseScreen")):
            client.ui_key("escape")
            time.sleep(0.4)
        return {
            "opened": opened,
            "route_used": route_used,
            "screenClass": sc,
            "title": title,
            "widgetCount": len(widgets),
            "listChildCount": max_list_children,
            "nestedWidgetCount": nested_count,
            "hasFooterButtons": has_footer,
            "sampleWidgets": [wlabel(w) or wclass(w) for w in widgets[:25]],
            "afterEscScreen": after_esc.get("screenClass"),
        }

    def try_open_dh_from_current_screen(route_prefix: str) -> dict[str, Any]:
        insp = poll_screen(
            lambda i: bool(i.get("widgets")) and any(
                t in str(i.get("screenClass") or "") for t in ("IceAndFireMainMenu", "TitleScreen", "PauseScreen")
            ),
            timeout_s=5.0,
        )
        sc0 = str(insp.get("screenClass") or "")
        widgets0 = insp.get("widgets") or []
        print(f"  Current screen: {sc0} widgets={len(widgets0)}", flush=True)
        sw = int(insp.get("screenWidth") or insp.get("width") or 0)
        _opts_exact = frozenset({"options...", "options", "opzioni...", "opzioni", "menu.options"})
        _opts_bad = (
            "accessibility", "accessibilit", "language", "lingua", "settings", "sound", "video",
            "control", "skin", "chat", "music", "mouse", "friends", "realms", "quit", "mods",
            "advancement", "stat", "feedback", "bug", "lan", "return", "save", "disconnect",
        )
        opt_btn = next(
            (w for w in widgets0 if wlabel(w).lower() in _opts_exact and w.get("active", True)),
            None,
        )
        if opt_btn is None and sw > 0:
            if "TitleScreen" in sc0 or "IceAndFireMainMenu" in sc0:
                opt_btn = next(
                    (w for w in widgets0 if w.get("kind") == "button" and int(w.get("width", 0)) == 98
                     and int(w.get("height", 0)) == 20 and abs(int(w.get("x", -9999)) - (sw // 2 - 100)) <= 4
                     and w.get("active", True) and not any(b in wlabel(w).lower() for b in _opts_bad)),
                    None,
                )
            elif "PauseScreen" in sc0:
                opt_btn = next(
                    (w for w in widgets0 if w.get("kind") == "button" and int(w.get("width", 0)) == 98
                     and int(w.get("height", 0)) == 20 and abs(int(w.get("x", -9999)) - (sw // 2 - 102)) <= 6
                     and w.get("active", True) and not any(b in wlabel(w).lower() for b in _opts_bad)),
                    None,
                )
        if opt_btn is None:
            opt_btn = next(
                (w for w in widgets0 if any(tok in wlabel(w).lower() for tok in ("option", "opzioni"))
                 and not any(b in wlabel(w).lower() for b in _opts_bad) and w.get("active", True)),
                None,
            )
        if opt_btn is not None:
            click_widget(opt_btn)
            o_insp = poll_screen(
                lambda i: str(i.get("screenClass") or "").endswith("OptionsScreen") and bool(i.get("widgets")),
                timeout_s=4.0,
            )
            o_widgets = o_insp.get("widgets") or []
            print(f"  Options screen: {o_insp.get('screenClass')} widgets={len(o_widgets)}", flush=True)
            dh_btn = next(
                (w for w in o_widgets
                 if wclass(w) == "com.seibel.distanthorizons.common.wrappers.gui.TexturedButtonWidget"
                 or "distant horizons" in wlabel(w).lower()),
                None,
            )
            if dh_btn is None:
                dh_btn = next((w for w in o_widgets if "distanthorizons" in json.dumps(w).lower()), None)
            if dh_btn is None:
                cands = [
                    w for w in o_widgets
                    if int(w.get("width", 0)) == 20 and int(w.get("height", 0)) == 20
                    and w.get("active", True)
                    and not any(bad in (wlabel(w) + " " + wclass(w)).lower() for bad in (
                        "accessibility", "accessibilit", "language", "lingua", "credit", "font", "narrator", "replay", "shader", "mod",
                    ))
                ]
                if cands:
                    cands.sort(key=lambda w: (0 if int(w.get("y", 999)) <= 60 else 1, abs(int(w.get("x", 0)) - (sw // 2 - 180))))
                    dh_btn = cands[0]
            if dh_btn is not None:
                print("  Clicking DH button:", wlabel(dh_btn), wclass(dh_btn), flush=True)
                click_widget(dh_btn)
                dh_insp = poll_screen(
                    lambda i: "DhConfigScreen" in str(i.get("screenClass") or "")
                    or "ClassicConfigGUI" in str(i.get("screenClass") or "")
                    or "distant horizons" in str(i.get("title") or "").lower(),
                    timeout_s=4.0,
                )
                if "DhConfigScreen" in str(dh_insp.get("screenClass") or "") or "ClassicConfigGUI" in str(dh_insp.get("screenClass") or "") or "distant horizons" in str(dh_insp.get("title") or "").lower():
                    return verify_dh_screen(dh_insp, f"{route_prefix}:options_button")
                client.ui_key("escape")
                poll_screen(lambda i: any(t in str(i.get("screenClass") or "") for t in ("TitleScreen", "IceAndFireMainMenu", "PauseScreen")), timeout_s=3.0)
            else:
                client.ui_key("escape")
                poll_screen(lambda i: any(t in str(i.get("screenClass") or "") for t in ("TitleScreen", "IceAndFireMainMenu", "PauseScreen")), timeout_s=3.0)

        # Fallback: ModListScreen -> Distant Horizons -> Config
        base_insp = client.ui_inspect()
        base_widgets = base_insp.get("widgets") or []
        mods_btn = next(
            (w for w in base_widgets if wlabel(w).lower() in ("mods", "fml.menu.mods") or "mod" == wlabel(w).lower()),
            None,
        )
        if mods_btn is None:
            return {"opened": False, "stage": "no_options_or_mods_btn", "screen": sc0, "widgets": [wlabel(w) for w in widgets0[:25]]}
        click_widget(mods_btn)
        ml_insp = poll_screen(lambda i: "ModListScreen" in str(i.get("screenClass") or "") and bool(i.get("widgets")), timeout_s=4.0)
        ml_widgets = ml_insp.get("widgets") or []
        search_box = next((w for w in ml_widgets if w.get("kind") == "edit_box"), None)
        if search_box is not None:
            click_widget(search_box)
            client.ui_type("Distant Horizons", clear=True, submit=False)
            time.sleep(0.5)
            ml_insp = client.ui_inspect()
            ml_widgets = ml_insp.get("widgets") or []
        dh_entry = next((w for w in ml_widgets if "distant horizons" in wlabel(w).lower()), None)
        if dh_entry is not None:
            click_widget(dh_entry)
        else:
            mod_list = next((w for w in ml_widgets if w.get("kind") == "list" and int(w.get("width", 0)) >= 40), None)
            if mod_list is None:
                return {"opened": False, "stage": "modlist_dh_not_found", "widgets": [wlabel(w) or wclass(w) for w in ml_widgets[:25]]}
            nested_rows = [
                w for w in ml_widgets
                if int(w.get("depth", 0)) >= 1 and int(w.get("width", 0)) >= 40 and int(w.get("height", 0)) >= 12
            ]
            if nested_rows:
                nested_rows.sort(key=lambda w: int(w.get("y", 9999)))
                click_widget(nested_rows[0])
            else:
                client.ui_click(x=int(mod_list["x"]) + int(mod_list["width"]) // 2, y=int(mod_list["y"]) + 18, button=0)
        time.sleep(0.4)
        ml_insp2 = client.ui_inspect()
        cfg_btn = next((w for w in (ml_insp2.get("widgets") or []) if "config" in wlabel(w).lower() and w.get("active", True)), None)
        if cfg_btn is None:
            return {"opened": False, "stage": "modlist_config_btn_missing"}
        click_widget(cfg_btn)
        dh_insp = poll_screen(
            lambda i: "DhConfigScreen" in str(i.get("screenClass") or "")
            or "ClassicConfigGUI" in str(i.get("screenClass") or "")
            or "distant horizons" in str(i.get("title") or "").lower(),
            timeout_s=4.0,
        )
        return verify_dh_screen(dh_insp, f"{route_prefix}:modlist_fallback")

    dh_info: dict[str, Any] = {"opened": False}
    if send_escape_to_mc_window():
        time.sleep(0.8)
        insp = client.ui_inspect()
        if insp.get("open"):
            dh_info = try_open_dh_from_current_screen("in_world_pause")
    if not dh_info.get("opened"):
        print("  In-world Pause path did not open DH config; falling back to TitleScreen -> Options/Mods -> DH...", flush=True)
        close_ui()
        client.rpc("world.leave", {})
        time.sleep(3.5)
        dh_info = try_open_dh_from_current_screen("title_screen")
    logs_dh = client.rpc("logs.recent", {"since": last_seq, "limit": 300}).get("entries", [])
    dh_errs = [e for e in logs_dh if "VerifyError" in str(e) or str(e.get("level", "")).upper() in ("ERROR", "FATAL")]
    dh_info["errors"] = dh_errs
    results["test5_dh_config"] = dh_info
    print(f"  DH final: opened={dh_info.get('opened')} route={dh_info.get('route_used')} widgets={dh_info.get('widgetCount')} errors={len(dh_errs)}", flush=True)

    # Final log audit
    latest = (GAME_DIR / "logs" / "latest.log").read_text(encoding="utf-8", errors="replace").splitlines()
    inf_warns = [l for l in latest if "infinity_backpack" in l]
    ver_errs = [l for l in latest if "VerifyError" in l]
    mod_errs = [l for l in latest if "/ERROR]" in l and "Failed to fetch" not in l]
    results["log_audit"] = {
        "infinity_backpack_warns": len(inf_warns),
        "verify_errors": len(ver_errs),
        "non_mojang_errors": len(mod_errs),
        "sample_errors": mod_errs[:10],
    }
    print(f"\n=== LOG AUDIT: infinity_backpack={len(inf_warns)} VerifyError={len(ver_errs)} mod_errors={len(mod_errs)} ===", flush=True)
    for l in mod_errs[:10]:
        print("  ERR:", l[:200], flush=True)

    (out_dir / "p0_results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--launch", action="store_true", help="Sync bundle, launch MC, run checks, stop MC cleanly")
    ap.add_argument("--world", default="OalgoMind_QA_Pass2")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args()

    if args.launch:
        sync_bundle_to_game()
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_DIR / "launch_oalgomind.py"),
                "--quickPlaySingleplayer",
                args.world,
                "--wait-in-world",
                "--no-console-window",
                "--timeout",
                "240",
            ],
            cwd=str(REPO_ROOT),
        )
        if proc.returncode != 0:
            print(f"[FAIL] Launcher exited with {proc.returncode}", file=sys.stderr)
            return proc.returncode
        try:
            client = OalgoMindClient.from_session(game_dir=GAME_DIR, timeout=30.0)
            run_p0_checks(client, args.out_dir)
        finally:
            print("\n[CLEANUP] Stopping MC cleanly...", flush=True)
            subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "launch_oalgomind.py"), "--stop"],
                cwd=str(REPO_ROOT),
            )
    else:
        client = OalgoMindClient.from_session(game_dir=GAME_DIR, timeout=30.0)
        run_p0_checks(client, args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
