#!/usr/bin/env python3
"""Swarm Run 12 (MC 26.4) Mowzie's Mobs StructureStart null-guard patcher (N23).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar and originally-STORED entries,
and atomically replaces jars with cleanup of temporary files.

Root cause fixed (server tick crash during natural mob spawning):
  In MC 26.4, `StructureStart.INVALID_START` and `StructureStart.isValid()` were removed, and
  `StructureManager.getStructureAt(BlockPos, Structure)` now returns `null` when no matching
  structure covers the queried block position.

  `com.bobmowzie.mowziesmobs.server.ServerEventHandler.onSpawnPlacementCheck` (line 819)
  guards `structure != null` (for `StructureTypeHandler.MONASTERY`), then immediately calls:
      `!structureManager.getStructureAt(event.getPos(), structure).getPieces().isEmpty()`
  without checking the returned `StructureStart` for `null`, throwing `NullPointerException`
  on the first monster spawn placement check outside a Monastery.

  (Verified across the entire `mowziesmobs-26.4-1.8.2.jar` — 0 nested jars — this is the sole
  `StructureManager.getStructureAt` / `getStructureWithPieceAt` / `getStartForStructure` /
  `StructureStart.getPieces` call site in the mod.)

Fix:
  - `mowziesmobs-26.4-1.8.2.jar` (ONLY):
    * `com/bobmowzie/mowziesmobs/server/ServerEventHandler`:
      Replace the single `INVOKEVIRTUAL StructureStart.getPieces:()Ljava/util/List;` in
      `onSpawnPlacementCheck` (following `StructureManager.getStructureAt`) with
      `INVOKESTATIC ServerEventHandler.oalgo$safeGetPieces:(L.../StructureStart;)Ljava/util/List;`,
      which returns `Collections.emptyList()` when `start == null` and `start.getPieces()`
      otherwise. Preserves exact Monastery roof spawn-denial behavior without altering any
      branches, locals, or stack-map frames inside `onSpawnPlacementCheck`.

Usage:
    python port/tools/patch_swarm_run12_mowziesmobs_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run12_mowziesmobs_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars

MOWZIES_JAR = "mowziesmobs-26.4-1.8.2.jar"


def _default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client"


def _find_java() -> str:
    candidates: list[Path] = [
        _default_client_root() / "runtime" / "java-25" / "bin" / "java.exe",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
                for jdk in sorted(adoptium.glob("jdk-25*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("java") or "java"


def _find_javac() -> str:
    candidates: list[Path] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
                for jdk in sorted(adoptium.glob("jdk-*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("javac") or "javac"


JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun12MowziesPatcher {
    private static final String OWNER = "com/bobmowzie/mowziesmobs/server/ServerEventHandler";
    private static final String TARGET_ENTRY = OWNER + ".class";
    private static final String TARGET_METHOD = "onSpawnPlacementCheck";
    private static final String TARGET_DESC =
            "(Lnet/neoforged/neoforge/event/entity/living/MobSpawnEvent$SpawnPlacementCheck;)V";

    private static final String STRUCTURE_START = "net/minecraft/world/level/levelgen/structure/StructureStart";
    private static final String GET_PIECES_DESC = "()Ljava/util/List;";
    private static final String HELPER_NAME = "oalgo$safeGetPieces";
    private static final String HELPER_DESC = "(L" + STRUCTURE_START + ";)Ljava/util/List;";

    private static final long FIXED_ENTRY_TIME_MS = 1704067200000L; // 2024-01-01T00:00:00Z

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmRun12MowziesPatcher <apply|check> <mowzies_jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        Path jarPath = Paths.get(args[1]);
        String label = jarPath.getFileName().toString();

        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(TARGET_ENTRY);
            if (ze == null) {
                throw new IllegalStateException("Missing entry " + TARGET_ENTRY + " in " + label);
            }
            raw = readAll(zf, ze);
        }

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String detail = patchServerEventHandler(cn);
        if (detail == null) {
            System.out.println("[OK] " + label + ": up to date");
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, cn.name);

        System.out.println("[" + (apply ? "PATCH" : "PENDING") + "] " + label + " :: " + TARGET_ENTRY + ": " + detail);
        if (apply) {
            rewriteJar(jarPath, Collections.singletonMap(TARGET_ENTRY, out));
            System.exit(0);
        }
        System.exit(1);
    }

    private static String patchServerEventHandler(ClassNode cn) {
        MethodNode target = null;
        MethodNode origTarget = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
            } else if ("oalgo$origOnSpawnPlacementCheck".equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                origTarget = mn;
            } else if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing " + OWNER + "." + TARGET_METHOD + TARGET_DESC);
        }
        // Later perf patch wraps onSpawnPlacementCheck and moves the body into oalgo$origOnSpawnPlacementCheck.
        if (origTarget != null) {
            target = origTarget;
        }

        int rewritten = 0;
        int already = 0;
        for (AbstractInsnNode insn : target.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode min
                    && STRUCTURE_START.equals(min.owner) && "getPieces".equals(min.name)
                    && GET_PIECES_DESC.equals(min.desc)) {
                target.instructions.set(min, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
                rewritten++;
            } else if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min
                    && OWNER.equals(min.owner) && HELPER_NAME.equals(min.name)
                    && HELPER_DESC.equals(min.desc)) {
                already++;
            }
        }
        if (rewritten + already != 1) {
            throw new IllegalStateException(
                    "Unexpected StructureStart.getPieces call count in " + TARGET_METHOD + ": " + (rewritten + already));
        }

        boolean changed = rewritten > 0;
        if (!hasHelper) {
            cn.methods.add(buildSafeGetPieces());
            changed = true;
        }
        if (!changed) {
            return null;
        }
        return "rewrote StructureStart.getPieces (" + rewritten + ") in " + TARGET_METHOD;
    }

    private static MethodNode buildSafeGetPieces() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lNonNull = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{STRUCTURE_START}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, STRUCTURE_START, "getPieces", GET_PIECES_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 1;
        mn.maxLocals = 1;
        return mn;
    }

    private static void verifyClassBytes(byte[] bytes, String name) {
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        try {
            ClassReader cr = new ClassReader(bytes);
            CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
            cr.accept(cca, 0);
        } catch (Throwable t) {
            t.printStackTrace(pw);
            throw new IllegalStateException("CheckClassAdapter failed for " + name + ":\n" + sw, t);
        }
    }

    private static byte[] readAll(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws IOException {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun12mm.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    byte[] replacement = updates.get(name);
                    byte[] raw;
                    ZipEntry outEntry = new ZipEntry(name);
                    if (replacement != null) {
                        raw = replacement;
                        outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    } else {
                        raw = readAll(inZip, ze);
                        if (ze.getLastModifiedTime() != null) {
                            outEntry.setLastModifiedTime(ze.getLastModifiedTime());
                        }
                        if (ze.getExtra() != null) {
                            outEntry.setExtra(ze.getExtra());
                        }
                        if (ze.getComment() != null) {
                            outEntry.setComment(ze.getComment());
                        }
                    }
                    boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || name.toLowerCase(Locale.ROOT).endsWith(".jar");
                    if (keepStored) {
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    outZip.putNextEntry(outEntry);
                    if (raw.length > 0) {
                        outZip.write(raw);
                    }
                    outZip.closeEntry();
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    jar = mods_dir / MOWZIES_JAR
    if not jar.is_file():
        print(f"ERROR: missing jar: {jar}", file=sys.stderr)
        return 2
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_javac()
    java = _find_java()
    with tempfile.TemporaryDirectory(prefix="swarm_run12_mm_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun12MowziesPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if c_res.returncode != 0:
            out = c_res.stdout.decode("utf-8", errors="replace")
            err = c_res.stderr.decode("utf-8", errors="replace")
            print(f"ERROR: javac failed:\n{out}{err}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmRun12MowziesPatcher", mode, str(jar)],
            capture_output=True,
        )
        out = r_res.stdout.decode("utf-8", errors="replace").strip()
        err = r_res.stderr.decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 12 Mowzie's Mobs StructureStart null-guard fix (N23)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply N23 fix in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check N23 fix in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    rc = run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)
    if rc == 0:
        print(f"Run12-MowziesMobs {'apply' if apply else 'check'}: OK (1 class, 1 jar)")
    elif rc == 1 and not apply:
        print("Run12-MowziesMobs check: pending change(s) found")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
