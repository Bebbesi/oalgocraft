#!/usr/bin/env python3
"""Swarm Wave 4 (MC 26.4 / NeoForge 26.4.0.32-beta) N30 Ars Nouveau navigation patcher.

Deterministic, idempotent --apply / --check patcher covering ONLY this 1 jar:

- ars_nouveau-26.4-5.14.0.jar
  - com/hollingsworth/arsnouveau/common/entity/pathfinding/MinecoloniesAdvancedPathNavigate
    :: createPathFinder(I)Lnet/minecraft/world/level/pathfinder/PathFinder; (line 281):
    In MC 26.4, PathNavigation.<init>(Mob, Level) (line 65) assigns
    `this.pathFinder = this.createPathFinder(maxVisitedNodes)` and, whenever
    `level instanceof ServerLevel`, unconditionally invokes
    `this.pathFinder.setCaptureDebug(...)` (PathNavigation.updatePathfinderMaxVisitedNodes
    also dereferences `this.pathFinder`).
    MinecoloniesAdvancedPathNavigate returned `null`, throwing NullPointerException
    whenever Starbuncle or AmethystGolem lazily instantiated their navigation on
    the server (blocking natural Starbuncle spawns and AmethystGolem navigation).
    Fix: replace `return null;` with `return super.createPathFinder(maxVisitedNodes);`
    (delegating to AbstractAdvancedPathNavigate -> GroundPathNavigation.createPathFinder,
    which assigns `this.nodeEvaluator = new WalkNodeEvaluator()` and returns a non-null
    `PathFinder`; MinecoloniesAdvancedPathNavigate.<init> subsequently configures
    `this.nodeEvaluator` with canPassDoors/canOpenDoors/canFloat=true as before,
    and still overrides createPath(BlockPos,int), moveTo, recomputePath, tick, and stop).

Usage:
  python port/tools/patch_swarm_w4_ars_nav_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_w4_ars_nav_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
OWNED_JARS = frozenset({ARS_JAR})
TARGET_ENTRY = "com/hollingsworth/arsnouveau/common/entity/pathfinding/MinecoloniesAdvancedPathNavigate.class"

DETERMINISTIC_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_ENTRY_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmW4ArsNavAsmPatcher {
    private static final String OWNER = "com/hollingsworth/arsnouveau/common/entity/pathfinding/MinecoloniesAdvancedPathNavigate";
    private static final String SUPER = "com/hollingsworth/arsnouveau/common/entity/pathfinding/AbstractAdvancedPathNavigate";
    private static final String METHOD_NAME = "createPathFinder";
    private static final String METHOD_DESC = "(I)Lnet/minecraft/world/level/pathfinder/PathFinder;";

    public static void main(String[] args) throws IOException {
        if (args.length != 2) {
            System.err.println("Usage: SwarmW4ArsNavAsmPatcher (--check|--apply) <classFile>");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }

        Path clsPath = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(clsPath);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        if (!OWNER.equals(cn.name) || !SUPER.equals(cn.superName)) {
            throw new IllegalStateException("Unexpected class/super: " + cn.name + " extends " + cn.superName);
        }

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (METHOD_NAME.equals(m.name) && METHOD_DESC.equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing method " + OWNER + "." + METHOD_NAME + METHOD_DESC);
        }

        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                real.add(n);
            }
        }

        // Check if already patched: aload_0; iload_1; invokespecial SUPER.createPathFinder(I)PathFinder; areturn
        if (real.size() == 4
                && real.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && real.get(1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD && v1.var == 1
                && real.get(2) instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && SUPER.equals(mi.owner)
                && METHOD_NAME.equals(mi.name)
                && METHOD_DESC.equals(mi.desc)
                && !mi.itf
                && real.get(3).getOpcode() == Opcodes.ARETURN) {
            checkStructure(orig, "existing");
            System.out.println("ASM_OK: already patched");
            System.exit(0);
            return;
        }

        // Verify original: aconst_null; areturn
        if (!(real.size() == 2
                && real.get(0).getOpcode() == Opcodes.ACONST_NULL
                && real.get(1).getOpcode() == Opcodes.ARETURN)) {
            throw new IllegalStateException("Unexpected body in " + METHOD_NAME + METHOD_DESC + " (" + real.size() + " real insns)");
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        mn.instructions.add(lStart);
        mn.instructions.add(new LineNumberNode(281, lStart));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER, METHOD_NAME, METHOD_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(lEnd);
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                lv.start = lStart;
                lv.end = lEnd;
            }
        }
        mn.maxStack = 2;
        mn.maxLocals = 2;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] updated = cw.toByteArray();
        checkStructure(updated, "patched");

        if (apply) {
            Files.write(clsPath, updated);
            System.out.println("ASM_PATCHED: replaced `return null` with `return super.createPathFinder(maxVisitedNodes)`");
            System.exit(0);
        } else {
            System.out.println("ASM_NEEDED: createPathFinder(int) returns null (NPE in PathNavigation.<init>:65)");
            System.exit(10);
        }
    }

    private static void checkStructure(byte[] bytecode, String label) {
        try {
            ClassReader cr = new ClassReader(bytecode);
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed (" + label + "): " + ex.getMessage(), ex);
        }
    }
}
"""


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    if not replacements:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".swarm_w4_ars_nav.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in seen:
                    continue
                if SIG_ENTRY_RE.match(name):
                    continue
                seen.add(name)
                if name in replacements:
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, replacements[name])
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def find_asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    names = {Path(j).name for j in jars}
    for pref in ("asm-", "asm-tree-", "asm-util-"):
        if not any(n.startswith(pref) for n in names):
            raise FileNotFoundError(f"Missing {pref}*.jar under {asm_dir}")
    return os.pathsep.join(jars)


def run_asm(*, mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> tuple[bool, str]:
    cp = find_asm_classpath(asm_dir)
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac not found: {javac_exe}")
    if not java_exe.is_file():
        raise FileNotFoundError(f"java not found: {java_exe}")
    jar_path = mods_dir / ARS_JAR
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing target jar: {jar_path}")

    with tempfile.TemporaryDirectory(prefix="swarm_w4_ars_nav_") as td:
        td_path = Path(td)
        src = td_path / "SwarmW4ArsNavAsmPatcher.java"
        src.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        cls_file = td_path / "MinecoloniesAdvancedPathNavigate.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            cls_file.write_bytes(zf.read(TARGET_ENTRY))

        run = subprocess.run(
            [
                str(java_exe),
                "-cp",
                f"{td_path}{os.pathsep}{cp}",
                "SwarmW4ArsNavAsmPatcher",
                "--apply" if apply else "--check",
                str(cls_file),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.returncode not in (0, 10):
            raise RuntimeError(f"ASM patcher failed (rc={run.returncode}):\n{run.stdout}\n{run.stderr}")

        out = run.stdout.strip()
        if apply and out.startswith("ASM_PATCHED:"):
            rewrite_jar_atomic(jar_path, {TARGET_ENTRY: cls_file.read_bytes()})
            return True, out
        if not apply and run.returncode == 10:
            return True, out
        return False, out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Wave 4 N30 Ars Nouveau navigation patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify N30 fix is applied.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply N30 fix idempotently.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR, help="OW2 ASM 9.x library root.")
    parser.add_argument("--java", type=Path, default=DEFAULT_JAVA, help="Path to java executable.")
    parser.add_argument("--javac", type=Path, default=DEFAULT_JAVAC, help="Path to javac executable.")
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    changed, msg = run_asm(
        mods_dir=mods_dir,
        apply=is_apply,
        asm_dir=args.asm_dir,
        java_exe=args.java,
        javac_exe=args.javac,
    )
    if is_apply:
        if changed:
            print(f"[PATCHED] {ARS_JAR}: {msg}")
            print(f"SUMMARY: applied 1 change in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0
    if changed:
        print(f"[NEEDED] {ARS_JAR}: {msg}")
        print(f"SUMMARY: 1 pending change in {mods_dir}")
        return 1
    print(f"SUMMARY: OK ({ARS_JAR} N30 navigation fix verified clean) in {mods_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
