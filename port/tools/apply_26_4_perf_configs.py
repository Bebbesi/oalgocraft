#!/usr/bin/env python3
"""Reproducible MC 26.4 performance config tuner.

Deterministic, idempotent, stdlib-only, Python 3.12-compatible --apply / --check
script targeting a 26.4 runtime config directory (defaults to
%LOCALAPPDATA%/OalgoCraft/_client/game/config) and, when present alongside it,
the sibling game/options.txt file.

Adjustments applied (only when each target file exists):
  1. DistantHorizons.toml (comments, indentation, and line endings preserved;
     validated with stdlib tomllib):
     - [common.multiThreading] numberOfThreads: cap to <= 2.
     - [common.multiThreading] threadRunTimeRatio: cap to <= "0.25".
     - [client.advanced.graphics.quality] lodChunkRenderDistanceRadius: cap to <= 64.
     - [server] realTimeUpdateDistanceRadiusInChunks: cap to <= 64.
     - [client.advanced.autoUpdater] enableAutoUpdater: false.
     - [common.logging.warning] showGarbageCollectorWarning: false.
     - [common.logging.warning] showModCompatibilityWarningsOnStartup: false.
     - [common.worldGenerator] chunkGeneratorMode: "SURFACE" (valid
       EDhApiDistantGeneratorMode enum value in DH 3.4.1).
  2. entityculling.json:
     - Ensure "mts:builder_existing", "mts:builder_rendering", and "mts:builder_seat"
       are present in `entityWhitelist` (prevents Immersive Vehicles render-culling).
     - Ensure `tickCulling` is `true` (matching config/entityculling.json and Potato Mode).
  3. servercore/config.yml (comments and formatting preserved):
     - Set top-level `breeding-cap` -> `enabled: false` (preserve vanilla/modded mob breeding).
     - Set top-level `activation-range` -> `enabled: false` (preserve full mob AI tick rate).
  4. servercore/optimizations.yml (comments and formatting preserved):
     - Set `cancel-duplicate-fluid-ticks: true`.
  5. immersive_optimization.json:
     - Ensure `entities["mts"] = false`, `entities["create"] = false`, and
       `enableBlockEntities = false`.
  6. simplebackups/common.toml (comments and line endings preserved; validated
     with stdlib tomllib):
     - `compressionLevel = 1` (replaces default -1 or higher levels > 1; keeps 0).
     - `backupChainsToKeep`: cap to <= 5.
     - `maxDiskSize`: cap to <= "5 GB".
  7. defaultoptions/options.txt:
     - Ensure `mipmapLevels:3` and `syncChunkWrites:false` (applies to fresh
       installs via Default Options; existing installs are updated via #8).
  8. Sibling `options.txt` (`<config_dir>/../options.txt`, when present and not
     disabled via --skip-options-txt):
     - Ensure `mipmapLevels:3` (cap to <= 3 if > 3, or append if absent) and
       `syncChunkWrites:false`.
  9. nourished/locks.json:
     - Remove duplicate legacy `nourished/locks.json` ONLY when
       `nourished/gameplay/locks.json` also exists and both parse to identical JSON.
 10. supplementaries-common.toml (comments, indentation, and line endings
     preserved; validated with stdlib tomllib):
     - `[tweaks.map_tweaks] quill_vanilla_maps`: false (avoids hijacking/bumping
       vanilla `ExplorationMapFunction` search radius while Quark adventurer
       quill creation is stubbed).
 11. alexscaves-client.toml (comments, indentation, and line endings preserved;
     validated with stdlib tomllib):
     - `[visuals] biome_ambient_light_coloring`: false (Distant Horizons +
       Alex's Caves LOD compatibility setting).

Usage:
  python port/tools/apply_26_4_perf_configs.py --check [--config-dir <path> | --game-dir <path>]
  python port/tools/apply_26_4_perf_configs.py --apply [--config-dir <path> | --game-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

DH_MAX_THREADS = 2
DH_MAX_RUNTIME_RATIO = 0.25
DH_MAX_LOD_RADIUS = 64
DH_MAX_REALTIME_RADIUS = 64
DH_CHUNK_GEN_MODE = "SURFACE"

SB_TARGET_COMPRESSION = 1
SB_MAX_CHAINS = 5
SB_MAX_DISK_BYTES = 5 * 1024 * 1024 * 1024  # 5 GB
SB_MAX_DISK_LABEL = "5 GB"

OPT_MAX_MIPMAP = 3
OPT_MIN_SIM_DIST = 8

EC_REQUIRED_ENTITIES = (
    "mts:builder_existing",
    "mts:builder_rendering",
    "mts:builder_seat",
)

TOML_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
TOML_KV_RE = re.compile(r"^(\s*)([A-Za-z0-9_.-]+)(\s*=\s*)([^\r\n#]+?)(\s*(?:#.*)?)$")

YAML_TOP_SECTION_RE = re.compile(r"^([A-Za-z0-9_-]+):\s*(?:#.*)?$")
YAML_ENABLED_RE = re.compile(r"^(\s{2}enabled:\s*)(true|false)(\s*(?:#.*)?)$", re.IGNORECASE)
YAML_TOP_BOOL_RE = re.compile(r"^([A-Za-z0-9_-]+:\s*)(true|false)(\s*(?:#.*)?)$", re.IGNORECASE)

SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(B|KB|MB|GB|TB)\s*$", re.IGNORECASE)
SIZE_MULT = {
    "B": 1,
    "KB": 1024,
    "MB": 1024 ** 2,
    "GB": 1024 ** 3,
    "TB": 1024 ** 4,
}


def default_config_dir() -> Path:
    env = os.environ.get("OALGO_CONFIG_DIR")
    if env:
        return Path(env)
    local_app = os.environ.get("LOCALAPPDATA")
    base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client" / "game" / "config"


def _atomic_write(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _dump_json(obj: Any, eol: str = "\n") -> bytes:
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    if eol == "\r\n":
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8")


def _detect_eol(raw: bytes) -> str:
    return "\r\n" if b"\r\n" in raw else "\n"


def _unquote(val: str) -> tuple[str, bool]:
    s = val.strip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1], True
    return s, False


def _process_dh(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    tomllib.loads(text)

    lines = text.splitlines()
    new_lines: list[str] = []
    section = ""
    findings: list[str] = []
    modified = False

    for line in lines:
        sm = TOML_SECTION_RE.match(line)
        if sm:
            section = sm.group(1).strip()
            new_lines.append(line)
            continue
        km = TOML_KV_RE.match(line)
        if km:
            indent, key, eq, val_str, tail = km.groups()
            stripped = val_str.strip()
            if section == "common.multiThreading" and key == "numberOfThreads":
                try:
                    cur = int(stripped)
                except ValueError:
                    findings.append(f"DistantHorizons.toml: non-int numberOfThreads={val_str!r}")
                    new_lines.append(line)
                    continue
                if cur > DH_MAX_THREADS:
                    findings.append(f"DistantHorizons.toml: numberOfThreads {cur} -> {DH_MAX_THREADS}")
                    new_lines.append(f"{indent}{key}{eq}{DH_MAX_THREADS}{tail}")
                    modified = True
                    continue
            elif section == "common.multiThreading" and key == "threadRunTimeRatio":
                inner, quoted = _unquote(stripped)
                try:
                    cur_f = float(inner)
                except ValueError:
                    findings.append(f"DistantHorizons.toml: non-float threadRunTimeRatio={val_str!r}")
                    new_lines.append(line)
                    continue
                if cur_f > DH_MAX_RUNTIME_RATIO + 1e-9:
                    repl = f'"{DH_MAX_RUNTIME_RATIO}"' if quoted else f"{DH_MAX_RUNTIME_RATIO}"
                    findings.append(f"DistantHorizons.toml: threadRunTimeRatio {stripped} -> {repl}")
                    new_lines.append(f"{indent}{key}{eq}{repl}{tail}")
                    modified = True
                    continue
            elif section == "client.advanced.graphics.quality" and key == "lodChunkRenderDistanceRadius":
                try:
                    cur = int(stripped)
                except ValueError:
                    findings.append(f"DistantHorizons.toml: non-int lodChunkRenderDistanceRadius={val_str!r}")
                    new_lines.append(line)
                    continue
                if cur > DH_MAX_LOD_RADIUS:
                    findings.append(f"DistantHorizons.toml: lodChunkRenderDistanceRadius {cur} -> {DH_MAX_LOD_RADIUS}")
                    new_lines.append(f"{indent}{key}{eq}{DH_MAX_LOD_RADIUS}{tail}")
                    modified = True
                    continue
            elif section == "server" and key == "realTimeUpdateDistanceRadiusInChunks":
                try:
                    cur = int(stripped)
                except ValueError:
                    findings.append(f"DistantHorizons.toml: non-int realTimeUpdateDistanceRadiusInChunks={val_str!r}")
                    new_lines.append(line)
                    continue
                if cur > DH_MAX_REALTIME_RADIUS:
                    findings.append(
                        f"DistantHorizons.toml: realTimeUpdateDistanceRadiusInChunks {cur} -> {DH_MAX_REALTIME_RADIUS}"
                    )
                    new_lines.append(f"{indent}{key}{eq}{DH_MAX_REALTIME_RADIUS}{tail}")
                    modified = True
                    continue
            elif section == "client.advanced.autoUpdater" and key == "enableAutoUpdater":
                if stripped.lower() != "false":
                    findings.append(f"DistantHorizons.toml: enableAutoUpdater {stripped} -> false")
                    new_lines.append(f"{indent}{key}{eq}false{tail}")
                    modified = True
                    continue
            elif section == "common.logging.warning" and key == "showGarbageCollectorWarning":
                if stripped.lower() != "false":
                    findings.append(f"DistantHorizons.toml: showGarbageCollectorWarning {stripped} -> false")
                    new_lines.append(f"{indent}{key}{eq}false{tail}")
                    modified = True
                    continue
            elif section == "common.logging.warning" and key == "showModCompatibilityWarningsOnStartup":
                if stripped.lower() != "false":
                    findings.append(
                        f"DistantHorizons.toml: showModCompatibilityWarningsOnStartup {stripped} -> false"
                    )
                    new_lines.append(f"{indent}{key}{eq}false{tail}")
                    modified = True
                    continue
            elif section == "common.worldGenerator" and key == "chunkGeneratorMode":
                inner, _ = _unquote(stripped)
                if inner != DH_CHUNK_GEN_MODE:
                    repl = f'"{DH_CHUNK_GEN_MODE}"'
                    findings.append(f"DistantHorizons.toml: chunkGeneratorMode {stripped} -> {repl}")
                    new_lines.append(f"{indent}{key}{eq}{repl}{tail}")
                    modified = True
                    continue
        new_lines.append(line)

    if apply and modified:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) else "")
        tomllib.loads(out_text)
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_entityculling(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    data = json.loads(raw.decode("utf-8-sig"))
    findings: list[str] = []
    changed = False
    wl = data.get("entityWhitelist")
    if not isinstance(wl, list):
        return ["entityculling.json: entityWhitelist is not a list"]
    missing = [e for e in EC_REQUIRED_ENTITIES if e not in wl]
    if missing:
        wl.extend(missing)
        findings.append(f"entityculling.json: add {missing} to entityWhitelist")
        changed = True
    if data.get("tickCulling") is not True:
        findings.append(f"entityculling.json: tickCulling {data.get('tickCulling', '<absent>')!r} -> True")
        data["tickCulling"] = True
        changed = True
    if apply and changed:
        _atomic_write(path, _dump_json(data, eol))
    return findings


def _process_servercore(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    new_lines: list[str] = []
    section = ""
    findings: list[str] = []
    target_sections = {"breeding-cap", "activation-range"}
    seen: set[str] = set()

    for line in lines:
        tm = YAML_TOP_SECTION_RE.match(line)
        if tm:
            section = tm.group(1)
            new_lines.append(line)
            continue
        if section in target_sections and section not in seen:
            em = YAML_ENABLED_RE.match(line)
            if em:
                seen.add(section)
                prefix, val, tail = em.groups()
                if val.lower() != "false":
                    findings.append(f"servercore/config.yml: {section}.enabled {val} -> false")
                    new_lines.append(f"{prefix}false{tail}")
                    continue
        new_lines.append(line)

    if apply and findings:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) else "")
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_servercore_opts(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    new_lines: list[str] = []
    findings: list[str] = []
    found = False

    for line in lines:
        bm = YAML_TOP_BOOL_RE.match(line)
        if bm and bm.group(1).startswith("cancel-duplicate-fluid-ticks:"):
            found = True
            prefix, val, tail = bm.groups()
            if val.lower() != "true":
                findings.append(f"servercore/optimizations.yml: cancel-duplicate-fluid-ticks {val} -> true")
                new_lines.append(f"{prefix}true{tail}")
                continue
        new_lines.append(line)

    if not found:
        findings.append("servercore/optimizations.yml: cancel-duplicate-fluid-ticks <absent> -> true")
        new_lines.append("cancel-duplicate-fluid-ticks: true")

    if apply and findings:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) else "")
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_immersive_opt(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    data = json.loads(raw.decode("utf-8-sig"))
    findings: list[str] = []
    changed = False

    for flag in ("enableEntities", "enableBlockEntities"):
        if data.get(flag) is not False:
            findings.append(
                f"immersive_optimization.json: {flag} {data.get(flag, '<absent>')!r} -> False"
            )
            data[flag] = False
            changed = True

    ents = data.get("entities")
    if not isinstance(ents, dict):
        return findings + ["immersive_optimization.json: entities is not an object"]
    for key in ("mts", "create"):
        if ents.get(key) is not False:
            findings.append(f"immersive_optimization.json: entities[{key!r}] {ents.get(key, '<absent>')!r} -> False")
            ents[key] = False
            changed = True

    if apply and changed:
        _atomic_write(path, _dump_json(data, eol))
    return findings


def _process_simplebackups(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    tomllib.loads(text)

    lines = text.splitlines()
    new_lines: list[str] = []
    section = ""
    findings: list[str] = []
    modified = False

    for line in lines:
        sm = TOML_SECTION_RE.match(line)
        if sm:
            section = sm.group(1).strip()
            new_lines.append(line)
            continue
        if section == "":
            km = TOML_KV_RE.match(line)
            if km:
                indent, key, eq, val_str, tail = km.groups()
                stripped = val_str.strip()
                if key == "compressionLevel":
                    try:
                        cur = int(stripped)
                    except ValueError:
                        findings.append(f"simplebackups/common.toml: non-int compressionLevel={val_str!r}")
                        new_lines.append(line)
                        continue
                    if cur == -1 or cur > SB_TARGET_COMPRESSION:
                        findings.append(
                            f"simplebackups/common.toml: compressionLevel {cur} -> {SB_TARGET_COMPRESSION}"
                        )
                        new_lines.append(f"{indent}{key}{eq}{SB_TARGET_COMPRESSION}{tail}")
                        modified = True
                        continue
                elif key == "backupChainsToKeep":
                    try:
                        cur = int(stripped)
                    except ValueError:
                        findings.append(f"simplebackups/common.toml: non-int backupChainsToKeep={val_str!r}")
                        new_lines.append(line)
                        continue
                    if cur > SB_MAX_CHAINS:
                        findings.append(f"simplebackups/common.toml: backupChainsToKeep {cur} -> {SB_MAX_CHAINS}")
                        new_lines.append(f"{indent}{key}{eq}{SB_MAX_CHAINS}{tail}")
                        modified = True
                        continue
                elif key == "maxDiskSize":
                    inner, _ = _unquote(stripped)
                    sm_sz = SIZE_RE.match(inner)
                    if not sm_sz:
                        findings.append(f"simplebackups/common.toml: unparseable maxDiskSize={val_str!r}")
                        new_lines.append(line)
                        continue
                    cur_bytes = float(sm_sz.group(1)) * SIZE_MULT[sm_sz.group(2).upper()]
                    if cur_bytes > SB_MAX_DISK_BYTES:
                        repl = f'"{SB_MAX_DISK_LABEL}"'
                        findings.append(f"simplebackups/common.toml: maxDiskSize {stripped} -> {repl}")
                        new_lines.append(f"{indent}{key}{eq}{repl}{tail}")
                        modified = True
                        continue
        new_lines.append(line)

    if apply and modified:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) else "")
        tomllib.loads(out_text)
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_supplementaries(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    tomllib.loads(text)

    lines = text.splitlines()
    new_lines: list[str] = []
    section = ""
    findings: list[str] = []
    modified = False

    for line in lines:
        sm = TOML_SECTION_RE.match(line)
        if sm:
            section = sm.group(1).strip()
            new_lines.append(line)
            continue
        if section == "tweaks.map_tweaks":
            km = TOML_KV_RE.match(line)
            if km:
                indent, key, eq, val_str, tail = km.groups()
                stripped = val_str.strip()
                if key == "quill_vanilla_maps" and stripped.lower() != "false":
                    findings.append(f"supplementaries-common.toml: quill_vanilla_maps {stripped} -> false")
                    new_lines.append(f"{indent}{key}{eq}false{tail}")
                    modified = True
                    continue
        new_lines.append(line)

    if apply and modified:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) else "")
        tomllib.loads(out_text)
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_alexscaves(path: Path, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    tomllib.loads(text)

    lines = text.splitlines()
    new_lines: list[str] = []
    section = ""
    findings: list[str] = []
    modified = False

    for line in lines:
        sm = TOML_SECTION_RE.match(line)
        if sm:
            section = sm.group(1).strip()
            new_lines.append(line)
            continue
        if section == "visuals":
            km = TOML_KV_RE.match(line)
            if km:
                indent, key, eq, val_str, tail = km.groups()
                stripped = val_str.strip()
                if key == "biome_ambient_light_coloring" and stripped.lower() != "false":
                    findings.append(f"alexscaves-client.toml: biome_ambient_light_coloring {stripped} -> false")
                    new_lines.append(f"{indent}{key}{eq}false{tail}")
                    modified = True
                    continue
        new_lines.append(line)

    if apply and modified:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) else "")
        tomllib.loads(out_text)
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_options_txt(path: Path, label: str, apply: bool) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    eol = _detect_eol(raw)
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    new_lines: list[str] = []
    findings: list[str] = []
    seen_mipmap = False
    seen_sync = False
    seen_sim = False

    for line in lines:
        if line.startswith("mipmapLevels:"):
            seen_mipmap = True
            cur_s = line.split(":", 1)[1].strip()
            try:
                cur_i = int(cur_s)
            except ValueError:
                cur_i = OPT_MAX_MIPMAP + 1
            if cur_i > OPT_MAX_MIPMAP:
                findings.append(f"{label}: mipmapLevels {cur_s} -> {OPT_MAX_MIPMAP}")
                new_lines.append(f"mipmapLevels:{OPT_MAX_MIPMAP}")
                continue
        elif line.startswith("syncChunkWrites:"):
            seen_sync = True
            cur_s = line.split(":", 1)[1].strip()
            if cur_s.lower() != "false":
                findings.append(f"{label}: syncChunkWrites {cur_s} -> false")
                new_lines.append("syncChunkWrites:false")
                continue
        elif line.startswith("simulationDistance:"):
            seen_sim = True
            cur_s = line.split(":", 1)[1].strip()
            try:
                cur_i = int(cur_s)
            except ValueError:
                cur_i = 0
            if cur_i < OPT_MIN_SIM_DIST:
                findings.append(f"{label}: simulationDistance {cur_s} -> {OPT_MIN_SIM_DIST}")
                new_lines.append(f"simulationDistance:{OPT_MIN_SIM_DIST}")
                continue
        new_lines.append(line)

    if not seen_mipmap:
        findings.append(f"{label}: mipmapLevels <absent> -> {OPT_MAX_MIPMAP}")
        new_lines.append(f"mipmapLevels:{OPT_MAX_MIPMAP}")
    if not seen_sync:
        findings.append(f"{label}: syncChunkWrites <absent> -> false")
        new_lines.append("syncChunkWrites:false")
    if not seen_sim:
        findings.append(f"{label}: simulationDistance <absent> -> {OPT_MIN_SIM_DIST}")
        new_lines.append(f"simulationDistance:{OPT_MIN_SIM_DIST}")

    if apply and findings:
        out_text = eol.join(new_lines) + (eol if text.endswith(("\n", "\r\n")) or not text else "")
        _atomic_write(path, out_text.encode("utf-8"))
    return findings


def _process_nourished_locks(cfg_dir: Path, apply: bool) -> list[str]:
    legacy = cfg_dir / "nourished" / "locks.json"
    modern = cfg_dir / "nourished" / "gameplay" / "locks.json"
    if not (legacy.is_file() and modern.is_file()):
        return []
    try:
        a = json.loads(legacy.read_bytes().decode("utf-8-sig"))
        b = json.loads(modern.read_bytes().decode("utf-8-sig"))
    except Exception:
        return []
    if a != b:
        return []
    if apply:
        legacy.unlink()
    return ["nourished/locks.json: remove identical legacy duplicate (gameplay/locks.json kept)"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply/check reproducible MC 26.4 performance configs.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply config updates idempotently.")
    mode.add_argument("--check", action="store_true", help="Check configs without modifying files.")
    loc = parser.add_mutually_exclusive_group()
    loc.add_argument(
        "--config-dir",
        default=None,
        help="Runtime config directory (default: %%LOCALAPPDATA%%/OalgoCraft/_client/game/config).",
    )
    loc.add_argument(
        "--game-dir",
        default=None,
        help="Runtime game directory (uses <game-dir>/config and <game-dir>/options.txt).",
    )
    parser.add_argument(
        "--skip-options-txt",
        action="store_true",
        help="Do not inspect or modify the sibling game/options.txt.",
    )
    parser.add_argument(
        "--keep-nourished-locks",
        action="store_true",
        help="Do not remove duplicate legacy nourished/locks.json.",
    )
    args = parser.parse_args(argv)

    if args.game_dir:
        cfg_dir = Path(args.game_dir) / "config"
    elif args.config_dir:
        cfg_dir = Path(args.config_dir)
    else:
        cfg_dir = default_config_dir()

    if not cfg_dir.is_dir():
        print(f"Config directory not found: {cfg_dir}", file=sys.stderr)
        return 1

    apply = bool(args.apply)
    changes: list[str] = []
    changes.extend(_process_dh(cfg_dir / "DistantHorizons.toml", apply))
    changes.extend(_process_entityculling(cfg_dir / "entityculling.json", apply))
    changes.extend(_process_servercore(cfg_dir / "servercore" / "config.yml", apply))
    changes.extend(_process_servercore_opts(cfg_dir / "servercore" / "optimizations.yml", apply))
    changes.extend(_process_immersive_opt(cfg_dir / "immersive_optimization.json", apply))
    changes.extend(_process_simplebackups(cfg_dir / "simplebackups" / "common.toml", apply))
    changes.extend(_process_supplementaries(cfg_dir / "supplementaries-common.toml", apply))
    changes.extend(_process_alexscaves(cfg_dir / "alexscaves-client.toml", apply))
    changes.extend(_process_options_txt(cfg_dir / "defaultoptions" / "options.txt", "defaultoptions/options.txt", apply))
    if not args.skip_options_txt:
        changes.extend(_process_options_txt(cfg_dir.parent / "options.txt", "options.txt", apply))
    if not args.keep_nourished_locks:
        changes.extend(_process_nourished_locks(cfg_dir, apply))

    if apply:
        if changes:
            for c in changes:
                print(f"[APPLY] {c}")
        else:
            print(f"[OK]    {cfg_dir}: already tuned (0 changes)")
        return 0

    if changes:
        print(f"[FAIL]  {cfg_dir}: {len(changes)} change(s) pending:")
        for c in changes:
            print(f"  - {c}")
        return 1
    print(f"[OK]    {cfg_dir}: 0 problem(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
