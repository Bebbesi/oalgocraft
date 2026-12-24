#!/usr/bin/env python3
"""Swarm Phase 2s TaCZ stuck-sprint ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing a stuck-sprint bug
in `tacz-neoforge-26.4-1.2.0-hotfix2.jar`:

- `com/tacz/guns/client/gameplay/LocalPlayerSprint.getProcessedSprintStatus(Z)Z`:
  `ShootKey.autoShoot` sets static `LocalPlayerSprint.stopSprint = true` while
  firing/charging and only resets it to `false` when `InputExtraCheck.isInGame()`
  returns `true`. Opening a GUI, dying, or switching away from a TaCZ gun
  mid-shot can leave `stopSprint == true`, permanently blocking sprinting via
  both `Ctrl` and double-tap `W` inside `LocalPlayerMixin.swapSprintStatus`.
- Prepends a guard to `getProcessedSprintStatus(Z)Z`: when `this.player == null`
  or the player's main-hand item is not an `IGun`, clears `stopSprint = false`
  and returns the unmodified vanilla `sprint` flag. Normal TaCZ sprint-cancel
  behavior while holding a gun (aiming, reloading, firing) is preserved.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
explicit `F_NEW` frames, `CheckClassAdapter` + `BasicVerifier`), `ZIP_DEFLATED`
level 6 preserving `ZipEntry.STORED` entries and directories, verifies 0
duplicate ZIP entries + full CRC before `8x500ms` atomic replace, and checks
`testzip()`.

Usage:
    python port/tools/patch_swarm_p2s_tacz_sprint_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2s_tacz_sprint_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic

TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
TARGET_CLASS = "com/tacz/guns/client/gameplay/LocalPlayerSprint.class"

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

public final class PatchP2sTaczSprint {
    private static final String CLS = "com/tacz/guns/client/gameplay/LocalPlayerSprint";
    private static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String IGUN = "com/tacz/guns/api/item/IGun";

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

    private static boolean isPatched(MethodNode m) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.equals(IGUN)) {
                return true;
            }
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP2sTaczSprint <check|apply> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getProcessedSprintStatus") && m.desc.equals("(Z)Z")) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing LocalPlayerSprint.getProcessedSprintStatus(Z)Z");
        }
        if (isPatched(target)) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH LocalPlayerSprint.getProcessedSprintStatus(Z)Z missing non-IGun stopSprint reset");
            System.exit(2);
        }

        AbstractInsnNode first = target.instructions.getFirst();
        if (first == null) {
            throw new IllegalStateException("Empty getProcessedSprintStatus(Z)Z");
        }

        InsnList guard = new InsnList();
        LabelNode lClear = new LabelNode();
        LabelNode lHoldingGun = new LabelNode();

        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "player", "L" + LOCAL_PLAYER + ";"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lClear));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "player", "L" + LOCAL_PLAYER + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOCAL_PLAYER, "getMainHandItem", "()L" + ITEM_STACK + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, IGUN));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lHoldingGun));

        guard.add(lClear);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { CLS, Opcodes.INTEGER }, 0, new Object[0]));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new FieldInsnNode(Opcodes.PUTSTATIC, CLS, "stopSprint", "Z"));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new InsnNode(Opcodes.IRETURN));

        guard.add(lHoldingGun);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { CLS, Opcodes.INTEGER }, 0, new Object[0]));

        target.instructions.insertBefore(first, guard);
        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED LocalPlayerSprint.getProcessedSprintStatus(Z)Z -> clear stopSprint when not holding IGun");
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
    src = tmp_dir / "PatchP2sTaczSprint.java"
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
            "Failed to compile PatchP2sTaczSprint.java:\n"
            + res.stderr.decode("utf-8", errors="replace")
        )
    return java, os.pathsep.join([str(cls_dir), *asm_jars])


def run(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    t0 = time.monotonic()
    jar_path = mods_dir / TACZ_JAR
    if not jar_path.is_file():
        print(f"MISSING {TACZ_JAR}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_ENTRY {TACZ_JAR} :: {TARGET_CLASS}")
            return 1
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_p2s_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        res = subprocess.run(
            [java, "-cp", cp, "PatchP2sTaczSprint", mode, str(in_cls), str(out_cls)],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        dt = time.monotonic() - t0
        if mode == "check":
            if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                print(f"OK {TACZ_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
                return 0
            print(f"FAIL {TACZ_JAR} :: {TARGET_CLASS} ({stdout or stderr or f'rc={res.returncode}'})")
            return 1
        if res.returncode != 0:
            print(f"ERROR {TACZ_JAR} :: {TARGET_CLASS} ({stderr or stdout})")
            return 1
        if stdout == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {TACZ_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        print(f"PATCHED {TACZ_JAR} :: {TARGET_CLASS} ({stdout}, {dt:.2f}s)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2s TaCZ sprint fix (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to TaCZ jar in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether TaCZ jar in MODS_DIR is patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
