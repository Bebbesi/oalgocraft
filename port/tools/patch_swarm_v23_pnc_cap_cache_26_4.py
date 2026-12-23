#!/usr/bin/env python3
"""
v23 P0 dedicated-server crash fix for pneumaticcraft-repressurized-8.2.25+mc26.4.jar:
`IllegalStateException: Do not call getCapability on an invalid cache or from the invalidation listener!`

Root cause:
  NeoForge 26.4's `BlockCapabilityCache` permanently marks `canQuery = false`
  when invalidated while its `isValid` supplier (`() -> !this.isRemoved()`) returns
  `false` (e.g., when breaking, replacing, or unloading a PneumaticCraft machine or
  pressure tube module). Calling `BlockCapabilityCache.getCapability()` thereafter
  throws `IllegalStateException` and crashes the server tick loop.

Fix (idempotent, deterministic, OW2 ASM 9.x — ClassReader.accept(cn, 0) +
ClassWriter.COMPUTE_MAXS + explicit FrameNodes only, never COMPUTE_FRAMES):
  1. `me/desht/pneumaticcraft/common/util/IOHelper.getCapability(BlockCapabilityCache)`:
     Wraps `cache.getCapability()` in `try { return cache == null ? null : cache.getCapability(); }
     catch (IllegalStateException e) { return null; }` with explicit `F_SAME` / `F_SAME1` frames.
  2. Routes all 4 direct `BlockCapabilityCache.getCapability()` call sites in PneumaticCraft
     through `IOHelper.getCapability(BlockCapabilityCache)`:
     - `me/desht/pneumaticcraft/common/block/entity/processing/RefineryControllerBlockEntity.getOutputHandler(I)`
     - `me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.getNeighbourAirHandler(BlockEntity, Direction)`
     - `me/desht/pneumaticcraft/common/tubemodules/RegulatorModule.getCachedNeighbourAirHandler()`
     - `me/desht/pneumaticcraft/common/tubemodules/VacuumModule.getCachedNeighbourAirHandler()`
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join("C:\\", "oalgocraft", "_tech_lab_server", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchPncCapCache {
    static final String CAP_CACHE = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    static final String IO_HELPER = "me/desht/pneumaticcraft/common/util/IOHelper";
    static final String IO_HELPER_ENTRY = IO_HELPER + ".class";
    static final String IO_HELPER_DESC = "(L" + CAP_CACHE + ";)Ljava/lang/Object;";
    static final String ISE = "java/lang/IllegalStateException";

    record CallerSpec(String classEntry, String methodName, String methodDesc, int expectedCalls) {}

    static final List<CallerSpec> CALLERS = List.of(
        new CallerSpec(
            "me/desht/pneumaticcraft/common/block/entity/processing/RefineryControllerBlockEntity.class",
            "getOutputHandler",
            "(I)Ljava/util/Optional;",
            1
        ),
        new CallerSpec(
            "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.class",
            "getNeighbourAirHandler",
            "(Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/minecraft/core/Direction;)Ljava/util/Optional;",
            1
        ),
        new CallerSpec(
            "me/desht/pneumaticcraft/common/tubemodules/RegulatorModule.class",
            "getCachedNeighbourAirHandler",
            "()Ljava/util/Optional;",
            1
        ),
        new CallerSpec(
            "me/desht/pneumaticcraft/common/tubemodules/VacuumModule.class",
            "getCachedNeighbourAirHandler",
            "()Ljava/util/Optional;",
            1
        )
    );

    static void verifyMethod(String owner, MethodNode mn) throws Exception {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        analyzer.analyze(owner, mn);
    }

    static boolean hasIseCatch(MethodNode mn) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (ISE.equals(tcb.type)) return true;
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchPncCapCache <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int patched = 0;
        int unpatched = 0;

        // 1. IOHelper.getCapability(BlockCapabilityCache)
        {
            Path inFile = inDir.resolve(IO_HELPER_ENTRY);
            if (!Files.exists(inFile)) {
                System.err.println("MISSING_CLASS: " + IO_HELPER_ENTRY);
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);
            MethodNode target = null;
            for (MethodNode mn : cn.methods) {
                if ("getCapability".equals(mn.name) && IO_HELPER_DESC.equals(mn.desc)) {
                    target = mn;
                    break;
                }
            }
            if (target == null) {
                System.err.println("MISSING_METHOD: IOHelper.getCapability");
                System.exit(2);
            }
            if (hasIseCatch(target)) {
                patched++;
            } else {
                unpatched++;
                if (!checkOnly) {
                    target.instructions.clear();
                    target.tryCatchBlocks.clear();
                    target.localVariables = null;

                    LabelNode lNull = new LabelNode();
                    LabelNode lTryStart = new LabelNode();
                    LabelNode lTryEnd = new LabelNode();
                    LabelNode lCatch = new LabelNode();

                    target.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));

                    InsnList il = target.instructions;
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                    il.add(lTryStart);
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
                    il.add(lTryEnd);
                    il.add(new InsnNode(Opcodes.ARETURN));

                    il.add(lCatch);
                    il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{ISE}));
                    il.add(new InsnNode(Opcodes.POP));
                    il.add(new InsnNode(Opcodes.ACONST_NULL));
                    il.add(new InsnNode(Opcodes.ARETURN));

                    il.add(lNull);
                    il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    il.add(new InsnNode(Opcodes.ACONST_NULL));
                    il.add(new InsnNode(Opcodes.ARETURN));

                    verifyMethod(cn.name, target);
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    Path outFile = outDir.resolve(IO_HELPER_ENTRY);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, cw.toByteArray());
                }
            }
        }

        // 2. Route direct callers through IOHelper.getCapability
        for (CallerSpec spec : CALLERS) {
            Path inFile = inDir.resolve(spec.classEntry());
            if (!Files.exists(inFile)) {
                System.err.println("MISSING_CLASS: " + spec.classEntry());
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);
            MethodNode target = null;
            for (MethodNode mn : cn.methods) {
                if (spec.methodName().equals(mn.name) && spec.methodDesc().equals(mn.desc)) {
                    target = mn;
                    break;
                }
            }
            if (target == null) {
                System.err.println("MISSING_METHOD: " + spec.classEntry() + " " + spec.methodName());
                System.exit(2);
            }

            List<MethodInsnNode> directCalls = new ArrayList<>();
            int routedCalls = 0;
            for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min) {
                    if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && CAP_CACHE.equals(min.owner)
                            && "getCapability".equals(min.name)
                            && "()Ljava/lang/Object;".equals(min.desc)) {
                        directCalls.add(min);
                    } else if (min.getOpcode() == Opcodes.INVOKESTATIC
                            && IO_HELPER.equals(min.owner)
                            && "getCapability".equals(min.name)
                            && IO_HELPER_DESC.equals(min.desc)) {
                        routedCalls++;
                    }
                }
            }

            if (directCalls.isEmpty() && routedCalls == spec.expectedCalls()) {
                patched += routedCalls;
            } else if (directCalls.size() == spec.expectedCalls() && routedCalls == 0) {
                unpatched += directCalls.size();
                if (!checkOnly) {
                    for (MethodInsnNode call : directCalls) {
                        target.instructions.set(
                            call,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, IO_HELPER, "getCapability", IO_HELPER_DESC, false)
                        );
                    }
                    verifyMethod(cn.name, target);
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    Path outFile = outDir.resolve(spec.classEntry());
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, cw.toByteArray());
                }
            } else {
                System.err.println("UNEXPECTED_STATE: " + spec.classEntry() + " " + spec.methodName()
                        + " direct=" + directCalls.size() + " routed=" + routedCalls);
                System.exit(2);
            }
        }

        if (unpatched == 0) {
            System.out.println("PATCHED sites=" + patched);
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED sites=" + unpatched + " already=" + patched);
            System.exit(1);
        }
        System.out.println("APPLIED sites=" + unpatched + " already=" + patched);
        System.exit(0);
    }
}
"""

TARGET_ENTRIES = [
    "me/desht/pneumaticcraft/common/util/IOHelper.class",
    "me/desht/pneumaticcraft/common/block/entity/processing/RefineryControllerBlockEntity.class",
    "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.class",
    "me/desht/pneumaticcraft/common/tubemodules/RegulatorModule.class",
    "me/desht/pneumaticcraft/common/tubemodules/VacuumModule.class",
]


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    search_dirs: list[Path] = []
    if asm_dir:
        search_dirs.append(Path(asm_dir))
    for d in DEFAULT_ASM_DIRS:
        if d:
            search_dirs.append(Path(d))

    needed = ("asm", "asm-tree", "asm-analysis")
    for base in search_dirs:
        if not base.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(base.rglob("*.jar"), reverse=True):
            name = jar.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            for prefix in needed:
                if prefix not in found and name.startswith(prefix + "-9."):
                    found[prefix] = jar
        if len(found) == len(needed):
            return [found[k] for k in needed]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis). Pass --asm-dir."
    )


def rewrite_jar_deterministic(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    zout.writestr(ninfo, updates[info.filename])
                else:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    ninfo.comment = info.comment
                    ninfo.extra = info.extra
                    zout.writestr(ninfo, zin.read(info.filename))

        with zipfile.ZipFile(tmp_path, "r") as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
            names = check.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError("Duplicate ZIP entries detected after rewrite")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patcher(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    cp_sep = ";" if os.name == "nt" else ":"
    asm_cp = cp_sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_pnc_cap_") as td:
        tmp = Path(td)
        src_file = tmp / "PatchPncCapCache.java"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        src_file.write_text(JAVA_SRC, encoding="utf-8")

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in TARGET_ENTRIES:
                if entry not in names:
                    print(f"MISSING_ENTRY: {entry}", file=sys.stderr)
                    return 2
                dest = in_dir / entry
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(entry))

        c_res = subprocess.run(
            ["javac", "-cp", asm_cp, str(src_file)],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "check" if check_only else "apply"
        r_res = subprocess.run(
            ["java", "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchPncCapCache", mode, str(in_dir), str(out_dir)],
            cwd=str(tmp),
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout.strip())
        if r_res.stderr:
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if not check_only:
            updates: dict[str, bytes] = {}
            for entry in TARGET_ENTRIES:
                out_file = out_dir / entry
                if out_file.is_file():
                    updates[entry] = out_file.read_bytes()
            if updates:
                rewrite_jar_deterministic(jar_path, updates)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Guard PneumaticCraft BlockCapabilityCache.getCapability() against NeoForge 26.4 invalid-cache IllegalStateException."
    )
    parser.add_argument("--jar", required=True, type=Path, help=f"Path to {TARGET_JAR}")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=unpatched, 2=mismatch")
    mode_group.add_argument("--apply", action="store_true", help="Apply patch in-place (default)")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"JAR not found: {args.jar}", file=sys.stderr)
        return 2
    return run_patcher(args.jar, check_only=args.check, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
