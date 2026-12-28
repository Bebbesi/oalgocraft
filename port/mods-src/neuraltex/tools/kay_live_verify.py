#!/usr/bin/env python3
"""
Live end-to-end verification harness on KAY (RTX 5090 + Vulkan 1.4 + Iris 1.12.5 + Bliss + Distant Horizons + 250+ mods).
Launches Minecraft 26.4 NeoForge in interactive desktop session 1 with OalgoControlServer enabled,
monitors logs for NeuralTex reconstruction & Bliss Vulkan tessellation/POM/DH shader compilation,
creates/enters a Creative singleplayer world, builds a PBR material showcase wall, runs /neuraltex status & lod,
captures real in-game screenshots, and cleanly shuts down the client.
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

CLIENT_ROOT = Path(r"C:\Users\ludov\AppData\Local\OalgoCraft\_client")
GAME_DIR = Path(r"O:\oalgo_nm_qa\client")
OUT_DIR = Path(r"O:\oalgo_nm_qa\neuraltex_qa_out")
JAVA_EXE = Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\java.exe")
MC_VERSION = "26.4"
NEO_PROFILE = "neoforge-26.4.0.32-beta"


def rule_matches(rule: dict) -> bool:
    os_rule = rule.get("os")
    if os_rule:
        name = os_rule.get("name")
        if name and name.lower() != "windows":
            return False
        arch = os_rule.get("arch")
        if arch and not re.match(f"^(?:{arch})$", "x86_64", re.I):
            return False
    features = rule.get("features")
    if features:
        for v in features.values():
            if v is True:
                return False
    return True


def rules_allow(item: dict) -> bool:
    rules = item.get("rules")
    if not rules:
        return True
    allowed = False
    for r in rules:
        if rule_matches(r):
            allowed = r.get("action", "allow").lower() == "allow"
    return allowed


def build_launch_cmd() -> list[str]:
    base_v = json.loads((CLIENT_ROOT / "versions" / MC_VERSION / f"{MC_VERSION}.json").read_text(encoding="utf-8"))
    forge_v = json.loads((CLIENT_ROOT / "versions" / NEO_PROFILE / f"{NEO_PROFILE}.json").read_text(encoding="utf-8"))
    libs_dir = CLIENT_ROOT / "libraries"

    cp = []
    seen = set()
    for v in (forge_v, base_v):
        for lib in v.get("libraries", []):
            if not rules_allow(lib):
                continue
            rel = lib.get("downloads", {}).get("artifact", {}).get("path")
            if not rel:
                continue
            full = str((libs_dir / rel.replace("/", os.sep)).resolve())
            if os.path.exists(full) and full.lower() not in seen:
                seen.add(full.lower())
                cp.append(full)

    natives = GAME_DIR / "natives"
    natives.mkdir(parents=True, exist_ok=True)
    assets_dir = CLIENT_ROOT / "assets"
    if not assets_dir.exists():
        assets_dir = Path(os.environ.get("APPDATA", "")) / ".minecraft" / "assets"

    b = bytearray(hashlib.md5(b"OfflinePlayer:NeuralQA").digest())
    b[6] = (b[6] & 0x0F) | 0x30
    b[8] = (b[8] & 0x3F) | 0x80
    uuid_hex = bytes(b).hex()

    sub = {
        "${natives_directory}": str(natives),
        "${launcher_name}": "neuraltex-qa",
        "${launcher_version}": "1",
        "${classpath}": ";".join(cp),
        "${library_directory}": str(libs_dir),
        "${classpath_separator}": ";",
        "${version_name}": NEO_PROFILE,
        "${auth_player_name}": "NeuralQA",
        "${game_directory}": str(GAME_DIR),
        "${assets_root}": str(assets_dir),
        "${assets_index_name}": base_v["assetIndex"]["id"],
        "${auth_uuid}": uuid_hex,
        "${auth_access_token}": "0",
        "${clientid}": "0",
        "${auth_xuid}": "0",
        "${user_type}": "legacy",
        "${version_type}": "release",
    }

    def expand(ver, group):
        out = []
        for item in ver.get("arguments", {}).get(group, []):
            if isinstance(item, str):
                vals = [item]
            elif isinstance(item, dict) and rules_allow(item):
                raw = item.get("value", [])
                vals = [raw] if isinstance(raw, str) else list(raw)
            else:
                continue
            for s in vals:
                for k, val in sub.items():
                    s = s.replace(k, val)
                out.append(s)
        return out

    jvm_args = [
        "-Xms2G",
        "-Xmx10G",
        "-XX:+UseG1GC",
        "-XX:MaxGCPauseMillis=50",
        "-Doalgocraft.ctl=true",
        "-Doalgocraft.ctl.port=29777",
        "-Dneoforge.enableGameTest=false",
    ] + expand(base_v, "jvm") + expand(forge_v, "jvm")

    game_args = expand(base_v, "game") + expand(forge_v, "game")
    return [str(JAVA_EXE)] + jvm_args + [forge_v["mainClass"]] + game_args


def ctl_call(port: int, token: str, cmd: str, args: dict | None = None, timeout: float = 20.0) -> dict:
    req = {"token": token, "cmd": cmd}
    if args:
        req["args"] = args
    payload = (json.dumps(req) + "\n").encode("utf-8")
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        s.settimeout(timeout)
        s.sendall(payload)
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode("utf-8").strip())


def kill_existing_mc():
    subprocess.run(
        ["powershell", "-Command",
         "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'java.exe' -and $_.CommandLine -like '*neoforge-26.4*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
        capture_output=True
    )


def is_mc_running() -> bool:
    r = subprocess.run(
        ["powershell", "-Command",
         "(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'java.exe' -and $_.CommandLine -like '*neoforge-26.4*' }).Count"],
        capture_output=True, text=True
    )
    try:
        return int(r.stdout.strip() or "0") > 0
    except Exception:
        return True


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    kill_existing_mc()

    ctl_file = GAME_DIR / ".oalgocraft-ctl.json"
    if ctl_file.exists():
        ctl_file.unlink()

    # Clear old atlas stitch cache so oalgoneuraltex reconstructs cleanly
    oalgo_cache = GAME_DIR / ".oalgocraft-cache"
    if oalgo_cache.exists():
        import shutil
        shutil.rmtree(oalgo_cache, ignore_errors=True)

    cmd = build_launch_cmd()
    stdout_log = OUT_DIR / "client_stdout.log"
    bat_path = OUT_DIR / "launch_qa_client.bat"

    # Write clean batch launcher for interactive session 1 via Task Scheduler
    quoted = " ".join(f'"{c}"' if (" " in c or ";" in c) else c for c in cmd)
    bat_path.write_text(f'@echo off\r\ncd /d "{GAME_DIR}"\r\n{quoted} > "{stdout_log}" 2>&1\r\n', encoding="utf-8")

    print("Launching Minecraft 26.4 NeoForge on KAY interactive session 1 (RTX 5090 Vulkan)...", flush=True)
    subprocess.run([
        "schtasks", "/Create", "/TN", "OalgoNeuralTexQA",
        "/TR", str(bat_path),
        "/SC", "ONCE", "/ST", "00:00", "/IT", "/F"
    ], check=True)
    subprocess.run(["schtasks", "/Run", "/TN", "OalgoNeuralTexQA"], check=True)

    # Wait for control server discovery file
    t0 = time.time()
    port, token = None, None
    while time.time() - t0 < 240:
        if ctl_file.exists():
            try:
                info = json.loads(ctl_file.read_text(encoding="utf-8"))
                port = int(info["port"])
                token = str(info["token"])
                resp = ctl_call(port, token, "ping")
                if resp.get("ok"):
                    print(f"[{time.time()-t0:.1f}s] Control server LIVE on port {port}!", flush=True)
                    break
            except Exception:
                pass
        time.sleep(2.0)

    if not port:
        print("ERROR: Timed out waiting for OalgoControlServer!", flush=True)
        print_log_summary()
        return 1

    # Wait until TitleScreen is reached (all atlases + Bliss Vulkan shaders compiled!)
    title_ready = False
    while time.time() - t0 < 300:
        try:
            st = ctl_call(port, token, "status")
            if st.get("ok"):
                d = st["data"]
                sc = d.get("screenClass", "")
                fps = d.get("fps", 0)
                print(f"[{time.time()-t0:.1f}s] status: screen={sc} fps={fps} inWorld={d.get('inWorld')}", flush=True)
                if "TitleScreen" in sc or "MainMenu" in sc or d.get("inWorld"):
                    title_ready = True
                    break
        except Exception as e:
            print(f"  status poll: {e}", flush=True)
            if not is_mc_running():
                print("ERROR: Minecraft process exited unexpectedly!", flush=True)
                print_log_summary()
                return 1
        time.sleep(3.0)

    if not title_ready:
        print("ERROR: Did not reach TitleScreen!", flush=True)
        print_log_summary()
        kill_existing_mc()
        return 1

    time.sleep(4.0)
    # Take TitleScreen screenshot
    r = ctl_call(port, token, "action", {"type": "screenshot", "path": str(OUT_DIR / "shot0_titlescreen.png")})
    print("TitleScreen screenshot:", r, flush=True)

    # Drive UI: Singleplayer -> Create New World (Creative)
    def click_text(needle: str, wait: float = 2.0) -> bool:
        sc = ctl_call(port, token, "screen")
        if sc.get("ok"):
            widgets = sc["data"].get("widgets", [])
            print(f"  Screen {sc['data'].get('screenClass')} widgets: {[w.get('text') for w in widgets]}", flush=True)
        resp = ctl_call(port, token, "action", {"type": "click_widget", "text": needle})
        print(f"  click '{needle}' -> {resp}", flush=True)
        time.sleep(wait)
        return bool(resp.get("ok"))

    click_text("Singleplayer", 2.5)
    # If empty saves, MC may go straight to CreateWorldScreen; otherwise click Create New World
    sc = ctl_call(port, token, "screen")
    sc_cls = sc.get("data", {}).get("screenClass", "")
    if "SelectWorld" in sc_cls:
        click_text("Create New World", 2.5)

    # Switch Game Mode -> Creative (click "Game Mode: Survival" twice: Survival -> Hardcore -> Creative)
    for _ in range(3):
        sc = ctl_call(port, token, "screen")
        widgets = sc.get("data", {}).get("widgets", [])
        gm = [w.get("text", "") for w in widgets if "Game Mode" in w.get("text", "")]
        if gm and "Creative" in gm[0]:
            break
        click_text("Game Mode", 0.6)

    click_text("Create New World", 3.0)

    # Wait until inWorld == True (chunks + Bliss shaders + DH loaded!)
    in_world = False
    wt0 = time.time()
    while time.time() - wt0 < 180:
        try:
            st = ctl_call(port, token, "status")
            if st.get("ok") and st["data"].get("inWorld") and st["data"].get("screenClass", "") == "":
                print(f"[{time.time()-t0:.1f}s] IN WORLD! {st['data']}", flush=True)
                in_world = True
                break
        except Exception:
            pass
        time.sleep(3.0)

    if not in_world:
        print("ERROR: Failed entering world!", flush=True)
        print_log_summary()
        kill_existing_mc()
        return 1

    # Give chunks + Distant Horizons + Bliss shaders time to settle and render
    time.sleep(10.0)

    def run_cmd(c: str, wait: float = 1.0):
        resp = ctl_call(port, token, "action", {"type": "run_command", "command": c})
        print(f"  cmd '/{c}' -> {resp.get('ok')}", flush=True)
        time.sleep(wait)

    # Set crisp angled morning sunlight (time=1500) so POM Self-Shadows, Tessellation & Bliss Shadows pop!
    run_cmd("time set 1500", 0.8)
    run_cmd("weather clear", 0.8)
    run_cmd("gamerule doDaylightCycle false", 0.5)
    run_cmd("neuraltex status", 1.0)
    run_cmd("neuraltex lod", 1.0)

    # Build a flat PBR showcase platform & wall right in front of the player at y+20 (clear view of sky & Distant Horizons!)
    st = ctl_call(port, token, "status")["data"]
    px = int(round(st["player"]["x"]))
    py = int(round(st["player"]["y"])) + 12
    pz = int(round(st["player"]["z"]))

    # Platform of stone bricks + cobblestone + oak planks + gold + iron
    run_cmd(f"fill {px-4} {py-1} {pz-4} {px+4} {py-1} {pz+6} minecraft:stone_bricks", 0.4)
    run_cmd(f"fill {px-4} {py} {pz-4} {px+4} {py+5} {pz+6} minecraft:air", 0.4)
    # Showcase wall 3 blocks in front (+Z): rock, cobble, bricks, deepslate, wood, gold, iron, diamond_ore, crafting_table, bookshelf, glowstone, blue_ice
    wall_blocks = [
        "minecraft:stone", "minecraft:cobblestone", "minecraft:stone_bricks", "minecraft:bricks",
        "minecraft:oak_planks", "minecraft:oak_log", "minecraft:gold_block", "minecraft:iron_block",
        "minecraft:diamond_ore", "minecraft:crafting_table", "minecraft:bookshelf", "minecraft:glowstone",
    ]
    for i, blk in enumerate(wall_blocks):
        bx = px - 3 + (i % 6)
        by = py + (i // 6)
        run_cmd(f"setblock {bx} {by} {pz+3} {blk}", 0.12)
        run_cmd(f"setblock {bx} {by+2} {pz+3} {blk}", 0.12)

    # Teleport player looking straight at the showcase wall at close range (2.5 blocks away!)
    run_cmd(f"tp @s {px}.0 {py}.5 {pz}.2 0 12", 2.5)
    time.sleep(4.0)
    r1 = ctl_call(port, token, "action", {"type": "screenshot", "path": str(OUT_DIR / "shot1_closeup_pbr_pom_tess.png")})
    print("Shot 1 (close-up PBR/POM/Tess/Shadows/Reflections):", r1, flush=True)

    # Shot 2: Super close-up on rock/cobble/brick/gold/crafting_table relief!
    run_cmd(f"tp @s {px-1}.5 {py}.8 {pz+1}.3 -10 18", 2.0)
    time.sleep(3.0)
    r2 = ctl_call(port, token, "action", {"type": "screenshot", "path": str(OUT_DIR / "shot2_macro_relief.png")})
    print("Shot 2 (macro relief):", r2, flush=True)

    # Shot 3: Rainy weather puddles + wet LabPBR reflections on wall & stone brick floor!
    run_cmd("weather rain", 3.5)
    run_cmd(f"tp @s {px}.0 {py+1}.0 {pz-1}.5 10 25", 2.0)
    time.sleep(4.0)
    r3 = ctl_call(port, token, "action", {"type": "screenshot", "path": str(OUT_DIR / "shot3_rain_reflections.png")})
    print("Shot 3 (rain puddles & reflections):", r3, flush=True)

    # Shot 4: Clear elevated panoramic landscape showing Bliss lighting + clouds + Distant Horizons!
    run_cmd("weather clear", 1.5)
    run_cmd("time set 1800", 1.0)
    run_cmd(f"tp @s {px}.0 {py+28}.0 {pz-12}.0 145 14", 3.0)
    time.sleep(8.0)
    r4 = ctl_call(port, token, "action", {"type": "screenshot", "path": str(OUT_DIR / "shot4_landscape_dh_bliss.png")})
    print("Shot 4 (Bliss + Distant Horizons landscape):", r4, flush=True)

    # Final status & FPS check + /neuraltex lod
    run_cmd("neuraltex status", 1.0)
    run_cmd("neuraltex lod", 1.0)
    st_final = ctl_call(port, token, "status")
    print("Final live status:", st_final, flush=True)

    print_log_summary()
    kill_existing_mc()
    subprocess.run(["schtasks", "/Delete", "/TN", "OalgoNeuralTexQA", "/F"], capture_output=True)
    return 0


def print_log_summary():
    logp = GAME_DIR / "logs" / "latest.log"
    if not logp.exists():
        print("latest.log not found!")
        return
    txt = logp.read_text(encoding="utf-8", errors="replace")
    print("\n=== LOG HIGHLIGHTS (NeuralTex / Iris / Bliss / Shader / Errors) ===", flush=True)
    for line in txt.splitlines():
        if any(k in line for k in (
            "[oalgoneuraltex]", "[NeuralTex", "blocks.png-atlas", "PBR",
            "Loaded shaderpack", "Shader", "shader", "SPIR-V", "shaderc",
            "tess", "Tess", "DistantHorizons", "ERROR", "Failed to compile", "Exception"
        )):
            if "MinecraftClientHttpException" in line or "authlib" in line:
                continue
            print(" ", line[:240], flush=True)


if __name__ == "__main__":
    sys.exit(main())
