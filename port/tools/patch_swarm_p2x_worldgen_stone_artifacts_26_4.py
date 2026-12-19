#!/usr/bin/env python3
"""Swarm Phase 2x Tectonic stone/ore/underground material_rule + Artifacts Mimic crash patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing 2 critical bugs:

1. `tectonic-3.0.1-neoforge-26.4.jar` (all 6 `noise_settings/overworld.json` files)
   - MC 26.4 removed `default_block` from `noise_settings` JSON and moved solid
     terrain block placement into `material_rule`. In `ChunkTerrainBuilder.fillColumn`,
     when `ruleEvaluator.tryApply(x, y, z)` returns `null`, `setBlock()` is
     skipped and solid voxels remain `minecraft:air`.
   - All 6 Tectonic `overworld.json` files end at the `deepslate` vertical
     gradient (`Y=0..8`) with NO trailing `minecraft:stone` fallback and omit
     vanilla MC 26.4's `minecraft:overworld/copper_ore_vein`,
     `minecraft:overworld/iron_ore_vein`, and `minecraft:overworld/underground`
     rules — hollowing out every mountain interior above `Y=8` and draining
     stone seafloors/riverbeds.
   - Aligns all 6 `overworld.json` `material_rule.sequence` arrays with vanilla
     MC 26.4 `data/minecraft/worldgen/material_rule/overworld.json`:
     - Inserts `"minecraft:overworld/copper_ore_vein"` and
       `"minecraft:overworld/iron_ore_vein"` after index 0 (`bedrock_floor`).
     - Appends `"minecraft:overworld/underground"` (if absent) and trailing
       `{"type": "minecraft:block", "result_state": "minecraft:stone"}`.

2. `artifacts-neoforge-15.1.3.jar`
   - `artifacts/client/mimic/MimicChestMaterials.selectRandomSprite`:
     Computed `((int) Math.abs(uuid.getMostSignificantBits())) % (sprites.size() + 1)`.
     Casting a positive 64-bit `long` to signed 32-bit `int` via `L2I` yields a
     negative integer ~50% of the time (when bit 31 is set), causing `IREM` to
     produce a negative index and crash with `IndexOutOfBoundsException` when a
     Mimic renders.
   - Replaces `Math.abs(long)` + `IREM` with `Math.floorMod(int, int)` so the
     selected index is always in `[0, sprites.size()]` for all UUIDs.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
`CheckClassAdapter` + `BasicVerifier`), `ZIP_DEFLATED` level 6 preserving
`ZipEntry.STORED` entries and directories, verifies 0 duplicate ZIP entries +
full CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2x_worldgen_stone_artifacts_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2x_worldgen_stone_artifacts_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

TECTONIC_JAR = "tectonic-3.0.1-neoforge-26.4.jar"
ARTIFACTS_JAR = "artifacts-neoforge-15.1.3.jar"
ARTIFACTS_CLASS = "artifacts/client/mimic/MimicChestMaterials.class"

COPPER_VEIN = "minecraft:overworld/copper_ore_vein"
IRON_VEIN = "minecraft:overworld/iron_ore_vein"
UNDERGROUND = "minecraft:overworld/underground"
STONE_FALLBACK: dict[str, str] = {
    "type": "minecraft:block",
    "result_state": "minecraft:stone",
}

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchP2xArtifacts {
    private static final String DESC =
        "(Lnet/minecraft/client/resources/model/sprite/SpriteId;"
        + "Ljava/util/List;"
        + "Lartifacts/entity/MimicEntity;)"
        + "Lnet/minecraft/client/resources/model/sprite/SpriteId;";

    private static ClassNode readClass(byte[] data) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndCheck(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                    "ASM BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(),
                    ex
                );
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP2xArtifacts <check|apply> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode m = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("selectRandomSprite") && mn.desc.equals(DESC)) {
                m = mn;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("Missing MimicChestMaterials.selectRandomSprite" + DESC);
        }

        boolean hasFloorMod = false;
        MethodInsnNode absCall = null;
        AbstractInsnNode iremNode = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Math")) {
                if (mi.name.equals("floorMod") && mi.desc.equals("(II)I")) {
                    hasFloorMod = true;
                } else if (mi.name.equals("abs") && mi.desc.equals("(J)J")) {
                    absCall = mi;
                }
            } else if (insn.getOpcode() == Opcodes.IREM) {
                iremNode = insn;
            }
        }
        if (hasFloorMod && absCall == null && iremNode == null) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH MimicChestMaterials.selectRandomSprite uses Math.abs(long)->L2I->IREM");
            System.exit(2);
        }
        if (absCall == null || iremNode == null) {
            throw new IllegalStateException("Unexpected selectRandomSprite bytecode shape");
        }

        m.instructions.remove(absCall);
        m.instructions.set(
            iremNode,
            new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorMod", "(II)I", false)
        );
        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED MimicChestMaterials.selectRandomSprite -> Math.floorMod(int, int)");
    }
}
"""


def find_executable(env_var: str, candidates: tuple[str, ...], fallback_name: str) -> str:
    val = os.environ.get(env_var)
    if val and Path(val).is_file():
        return val
    for c in candidates:
        if Path(c).is_file():
            return c
    which = shutil.which(fallback_name)
    if which:
        return which
    raise FileNotFoundError(f"Could not find {fallback_name} (set {env_var})")


def find_asm_jars(asm_dir_arg: str | None) -> list[str]:
    roots: list[str] = []
    if asm_dir_arg:
        roots.append(asm_dir_arg)
    if os.environ.get("ASM_DIR"):
        roots.append(os.environ["ASM_DIR"])
    roots.extend(DEFAULT_ASM_ROOTS)

    wanted = ("asm", "asm-tree", "asm-util", "asm-analysis")
    for root_s in roots:
        root = Path(root_s)
        if not root.is_dir():
            continue
        found: list[str] = []
        for name in wanted:
            matches = sorted(root.glob(f"{name}/*/{name}-*.jar"))
            if not matches:
                matches = sorted(root.glob(f"{name}-*.jar"))
            if matches:
                found.append(str(matches[-1]))
        if len(found) == len(wanted):
            return found
    raise FileNotFoundError(
        "Could not locate OW2 ASM jars (asm, asm-tree, asm-util, asm-analysis). "
        "Pass --asm-dir <path>."
    )


def compile_helper(tmp_dir: Path, asm_jars: list[str]) -> tuple[str, str]:
    javac = find_executable("JAVAC", DEFAULT_JAVAC_CANDIDATES, "javac")
    java = find_executable("JAVA", DEFAULT_JAVA_CANDIDATES, "java")
    src = tmp_dir / "PatchP2xArtifacts.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    cls_dir = tmp_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(asm_jars)
    res = subprocess.run(
        [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(cls_dir), str(src)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            "Failed to compile PatchP2xArtifacts.java:\n"
            + res.stderr.decode("utf-8", errors="replace")
        )
    return java, os.pathsep.join([str(cls_dir), *asm_jars])


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        last_err: Exception | None = None
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        assert last_err is not None
        raise last_err
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _is_stone_fallback(item: object) -> bool:
    if not isinstance(item, dict):
        return False
    if item.get("type") != "minecraft:block":
        return False
    rs = item.get("result_state")
    if rs == "minecraft:stone":
        return True
    return isinstance(rs, dict) and rs.get("id") == "minecraft:stone"


def process_tectonic(mode: str, mods_dir: Path) -> int:
    jar_path = mods_dir / TECTONIC_JAR
    if not jar_path.is_file():
        print(f"MISSING {TECTONIC_JAR}")
        return 1

    replacements: dict[str, bytes] = {}
    problems = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        ow_files = sorted(n for n in zf.namelist() if n.endswith("noise_settings/overworld.json"))
        if len(ow_files) != 6:
            print(f"ERROR {TECTONIC_JAR}: expected 6 noise_settings/overworld.json, found {len(ow_files)}")
            return 1
        for entry in ow_files:
            data = json.loads(zf.read(entry).decode("utf-8"))
            mr = data.get("material_rule")
            if not isinstance(mr, dict) or mr.get("type") != "minecraft:sequence":
                print(f"ERROR {TECTONIC_JAR} :: {entry}: unexpected material_rule")
                return 1
            seq = mr.get("sequence")
            if not isinstance(seq, list) or not seq:
                print(f"ERROR {TECTONIC_JAR} :: {entry}: empty material_rule.sequence")
                return 1

            has_copper = COPPER_VEIN in seq
            has_iron = IRON_VEIN in seq
            has_underground = UNDERGROUND in seq
            has_stone_tail = _is_stone_fallback(seq[-1])
            if has_copper and has_iron and has_underground and has_stone_tail:
                continue

            if mode == "check":
                missing = []
                if not has_copper:
                    missing.append("copper_ore_vein")
                if not has_iron:
                    missing.append("iron_ore_vein")
                if not has_underground:
                    missing.append("underground")
                if not has_stone_tail:
                    missing.append("stone_fallback")
                print(f"FAIL {TECTONIC_JAR} :: {entry} (missing: {', '.join(missing)})")
                problems += 1
                continue

            new_seq = list(seq)
            insert_pos = 1
            if not has_copper:
                new_seq.insert(insert_pos, COPPER_VEIN)
                insert_pos += 1
            if not has_iron:
                new_seq.insert(insert_pos, IRON_VEIN)
            if not has_underground:
                new_seq.append(UNDERGROUND)
            if not _is_stone_fallback(new_seq[-1]):
                new_seq.append(dict(STONE_FALLBACK))
            mr["sequence"] = new_seq
            replacements[entry] = (json.dumps(data, indent=2) + "\n").encode("utf-8")

    if mode == "check":
        if problems == 0:
            print(f"OK {TECTONIC_JAR} :: 6/6 noise_settings/overworld.json")
        return problems

    if not replacements:
        print(f"ALREADY_PATCHED {TECTONIC_JAR} :: 6/6 noise_settings/overworld.json")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    print(f"PATCHED {TECTONIC_JAR} :: {len(replacements)}/6 noise_settings/overworld.json (ore veins + underground + stone fallback)")
    return 0


def process_artifacts(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    jar_path = mods_dir / ARTIFACTS_JAR
    if not jar_path.is_file():
        print(f"MISSING {ARTIFACTS_JAR}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zf:
        if ARTIFACTS_CLASS not in zf.namelist():
            print(f"MISSING_ENTRY {ARTIFACTS_JAR} :: {ARTIFACTS_CLASS}")
            return 1
        raw = zf.read(ARTIFACTS_CLASS)
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_p2x_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        res = subprocess.run(
            [java, "-cp", cp, "PatchP2xArtifacts", mode, str(in_cls), str(out_cls)],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        if mode == "check":
            if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                print(f"OK {ARTIFACTS_JAR} :: {ARTIFACTS_CLASS}")
                return 0
            print(f"FAIL {ARTIFACTS_JAR} :: {ARTIFACTS_CLASS} ({stdout or stderr or f'rc={res.returncode}'})")
            return 1
        if res.returncode != 0:
            print(f"ERROR {ARTIFACTS_JAR} :: {ARTIFACTS_CLASS} ({stderr or stdout})")
            return 1
        if stdout == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {ARTIFACTS_JAR} :: {ARTIFACTS_CLASS}")
            return 0
        rewrite_jar_atomic(jar_path, {ARTIFACTS_CLASS: out_cls.read_bytes()})
        print(f"PATCHED {ARTIFACTS_JAR} :: {ARTIFACTS_CLASS} ({stdout})")
        return 0


def run(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    t0 = time.monotonic()
    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 1
    p1 = process_tectonic(mode, mods_dir)
    p2 = process_artifacts(mode, mods_dir, asm_dir)
    dt = time.monotonic() - t0
    if mode == "check":
        total = p1 + p2
        print(f"Checked 2 jars: {total} problem(s) ({dt:.2f}s).")
        return 0 if total == 0 else 1
    if p1 != 0 or p2 != 0:
        return 1
    print(f"Apply complete across 2 jars ({dt:.2f}s).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2x Tectonic stone + Artifacts Mimic fixes (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patches to jars in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether jars in MODS_DIR are patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
