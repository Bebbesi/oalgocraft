#!/usr/bin/env python3
"""
v23 P0 dedicated-server crash fix for Create-Suite-26.4.jar:
`IllegalStateException: Do not call getCapability on an invalid cache or from the invalidation listener!`

Root cause:
  NeoForge 26.4's `BlockCapabilityCache` permanently sets `canQuery = false` when
  an invalidation fires while its `isValid` supplier (`() -> !this.isRemoved()`)
  returns `false` (e.g., when breaking, replacing, or unloading a Create Crafts &
  Additions electric block, Mechanical Arm target, Chute, Smart Hopper, or Direct
  Chute). Subsequent `BlockCapabilityCache.getCapability()` calls throw
  `IllegalStateException` and crash the server tick loop.

Fix (idempotent, deterministic, OW2 ASM 9.x — ClassReader.accept(cn, 0) +
ClassWriter.COMPUTE_MAXS + explicit FrameNodes only, never COMPUTE_FRAMES;
preserves #402 and #405):
  1. Synthesizes `com/simibubi/create/foundation/OalgoCreateCapCacheGuard` with
     `public static Object safeGet(BlockCapabilityCache cache)` wrapping
     `cache.getCapability()` in `try/catch (IllegalStateException)` returning `null`
     (explicit `F_SAME` / `F_SAME1` frames, verified by `BasicVerifier`).
  2. Routes all 13 `BlockCapabilityCache.getCapability()` call sites across 10 classes
     through `OalgoCreateCapCacheGuard.safeGet(BlockCapabilityCache)`:
     - `com/mrh0/createaddition/blocks/alternator/AlternatorBlockEntity.tick()V` (1)
     - `com/mrh0/createaddition/blocks/connector/base/AbstractConnectorBlockEntity.networkTick(...)V` (1)
     - `com/mrh0/createaddition/blocks/creative_energy/CreativeEnergyBlockEntity.tick()V` (1)
     - `com/mrh0/createaddition/blocks/generator_terminal/GeneratorTerminalBlockEntity.tick()V` (1)
     - `com/mrh0/createaddition/blocks/modular_accumulator/ModularAccumulatorBlockEntity.tickOutputSide(Direction)V` (1)
     - `com/simibubi/create/content/kinetics/mechanicalArm/ArmInteractionPoint.getHandler(ArmBlockEntity)` (1)
     - `com/simibubi/create/content/logistics/chute/ChuteBlockEntity.grabCapability(Direction)` (2)
     - `com/simibubi/create/foundation/ICapabilityProvider$BlockCapabilityCacheProvider.getCapability()` (1)
     - `dev/lopyluna/dndesires/content/blocks/logistics/smart_hopper/SmartHopperBE.grabCapability(Direction)` (2)
     - `net/liukrast/chute/content/block/DirectChuteBlockEntity.tick(BlockState)` (2)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JAR = "Create-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)
HELPER_ENTRY = "com/simibubi/create/foundation/OalgoCreateCapCacheGuard.class"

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

public class PatchCreateCapCache {
    static final String CAP_CACHE = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    static final String GUARD_OWNER = "com/simibubi/create/foundation/OalgoCreateCapCacheGuard";
    static final String GUARD_ENTRY = GUARD_OWNER + ".class";
    static final String GUARD_DESC = "(L" + CAP_CACHE + ";)Ljava/lang/Object;";
    static final String ISE = "java/lang/IllegalStateException";

    record CallerSpec(String classEntry, String methodName, String methodDesc, int expectedCalls) {}

    static final List<CallerSpec> CALLERS = List.of(
        new CallerSpec(
            "com/mrh0/createaddition/blocks/alternator/AlternatorBlockEntity.class",
            "tick",
            "()V",
            1
        ),
        new CallerSpec(
            "com/mrh0/createaddition/blocks/connector/base/AbstractConnectorBlockEntity.class",
            "networkTick",
            "(Lcom/mrh0/createaddition/energy/network/EnergyNetwork;)V",
            1
        ),
        new CallerSpec(
            "com/mrh0/createaddition/blocks/creative_energy/CreativeEnergyBlockEntity.class",
            "tick",
            "()V",
            1
        ),
        new CallerSpec(
            "com/mrh0/createaddition/blocks/generator_terminal/GeneratorTerminalBlockEntity.class",
            "tick",
            "()V",
            1
        ),
        new CallerSpec(
            "com/mrh0/createaddition/blocks/modular_accumulator/ModularAccumulatorBlockEntity.class",
            "tickOutputSide",
            "(Lnet/minecraft/core/Direction;)V",
            1
        ),
        new CallerSpec(
            "com/simibubi/create/content/kinetics/mechanicalArm/ArmInteractionPoint.class",
            "getHandler",
            "(Lcom/simibubi/create/content/kinetics/mechanicalArm/ArmBlockEntity;)Lnet/neoforged/neoforge/transfer/ResourceHandler;",
            1
        ),
        new CallerSpec(
            "com/simibubi/create/content/logistics/chute/ChuteBlockEntity.class",
            "grabCapability",
            "(Lnet/minecraft/core/Direction;)Lnet/neoforged/neoforge/transfer/ResourceHandler;",
            2
        ),
        new CallerSpec(
            "com/simibubi/create/foundation/ICapabilityProvider$BlockCapabilityCacheProvider.class",
            "getCapability",
            "()Ljava/lang/Object;",
            1
        ),
        new CallerSpec(
            "dev/lopyluna/dndesires/content/blocks/logistics/smart_hopper/SmartHopperBE.class",
            "grabCapability",
            "(Lnet/minecraft/core/Direction;)Lnet/neoforged/neoforge/transfer/ResourceHandler;",
            2
        ),
        new CallerSpec(
            "net/liukrast/chute/content/block/DirectChuteBlockEntity.class",
            "tick",
            "(Lnet/minecraft/world/level/block/state/BlockState;)V",
            2
        )
    );

    static void verifyMethod(String owner, MethodNode mn) throws Exception {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        analyzer.analyze(owner, mn);
    }

    static byte[] buildGuardClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = GUARD_OWNER;
        cn.superName = "java/lang/Object";

        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.maxStack = 1;
        ctor.maxLocals = 1;
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        verifyMethod(cn.name, ctor);
        cn.methods.add(ctor);

        MethodNode safeGet = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "safeGet",
            GUARD_DESC,
            null,
            null
        );
        safeGet.maxStack = 2;
        safeGet.maxLocals = 1;
        LabelNode lNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        safeGet.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));
        InsnList il = safeGet.instructions;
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

        verifyMethod(cn.name, safeGet);
        cn.methods.add(safeGet);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchCreateCapCache <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        boolean helperExists = Files.exists(inDir.resolve(GUARD_ENTRY));
        int patched = 0;
        int unpatched = 0;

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
                System.err.println("MISSING_METHOD: " + spec.classEntry() + " " + spec.methodName() + spec.methodDesc());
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
                            && GUARD_OWNER.equals(min.owner)
                            && "safeGet".equals(min.name)
                            && GUARD_DESC.equals(min.desc)) {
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
                            new MethodInsnNode(Opcodes.INVOKESTATIC, GUARD_OWNER, "safeGet", GUARD_DESC, false)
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

        if (unpatched == 0 && helperExists) {
            System.out.println("PATCHED sites=" + patched);
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("UNPATCHED sites=" + unpatched + " already=" + patched + " helper=" + helperExists);
            System.exit(1);
        }
        if (!helperExists) {
            Path guardOut = outDir.resolve(GUARD_ENTRY);
            Files.createDirectories(guardOut.getParent());
            Files.write(guardOut, buildGuardClass());
        }
        System.out.println("APPLIED sites=" + unpatched + " already=" + patched);
        System.exit(0);
    }
}
"""

TARGET_ENTRIES = [
    "com/mrh0/createaddition/blocks/alternator/AlternatorBlockEntity.class",
    "com/mrh0/createaddition/blocks/connector/base/AbstractConnectorBlockEntity.class",
    "com/mrh0/createaddition/blocks/creative_energy/CreativeEnergyBlockEntity.class",
    "com/mrh0/createaddition/blocks/generator_terminal/GeneratorTerminalBlockEntity.class",
    "com/mrh0/createaddition/blocks/modular_accumulator/ModularAccumulatorBlockEntity.class",
    "com/simibubi/create/content/kinetics/mechanicalArm/ArmInteractionPoint.class",
    "com/simibubi/create/content/logistics/chute/ChuteBlockEntity.class",
    "com/simibubi/create/foundation/ICapabilityProvider$BlockCapabilityCacheProvider.class",
    "dev/lopyluna/dndesires/content/blocks/logistics/smart_hopper/SmartHopperBE.class",
    "net/liukrast/chute/content/block/DirectChuteBlockEntity.class",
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
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    zout.writestr(ninfo, updates[info.filename])
                    written.add(info.filename)
                else:
                    ninfo = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ninfo.compress_type = info.compress_type
                    ninfo.external_attr = info.external_attr
                    ninfo.comment = info.comment
                    ninfo.extra = info.extra
                    zout.writestr(ninfo, zin.read(info.filename))

            for name in sorted(updates):
                if name not in written:
                    ninfo = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ninfo.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ninfo, updates[name])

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

    with tempfile.TemporaryDirectory(prefix="oalgo_create_cap_") as td:
        tmp = Path(td)
        src_file = tmp / "PatchCreateCapCache.java"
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
            if HELPER_ENTRY in names:
                dest = in_dir / HELPER_ENTRY
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(HELPER_ENTRY))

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
            ["java", "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchCreateCapCache", mode, str(in_dir), str(out_dir)],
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
            for entry in TARGET_ENTRIES + [HELPER_ENTRY]:
                out_file = out_dir / entry
                if out_file.is_file():
                    updates[entry] = out_file.read_bytes()
            if updates:
                rewrite_jar_deterministic(jar_path, updates)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Guard Create-Suite BlockCapabilityCache.getCapability() against NeoForge 26.4 invalid-cache IllegalStateException."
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
