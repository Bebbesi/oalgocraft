#!/usr/bin/env python3
"""Idempotent ASM patcher fixing invisible standalone Create shafts & cogwheels in MC 26.4.

Root cause (Create 6.0.11 MC 26.4 port / Create-Suite-26.4.jar):
  Standalone `create:shaft` and `create:cogwheel` use `BracketedKineticBlockModel`
  (a subclass of `BakedModelWrapperWithData`). In-world they render through
  `BracketedKineticBlockEntityRenderer` -> `KineticBlockEntityRenderer.renderSafe`
  -> `CachedBuffers.block(KINETIC_BLOCK, state)` -> `SuperBufferFactory.createForBlock`
  -> `BakedModelBuffererImpl.bufferModel(model, BlockPos.ZERO, EmptyVirtualBlockGetter.FULL_DARK, ...)`.
  Because MC 26.4's `BlockStateModel.collectParts(...)` no longer accepts a
  `ModelData` parameter:
    1. `BakedModelWrapperWithData.collectParts(...)` always falls back to
       `ModelData.EMPTY` when `level.getBlockEntity(pos) == null` (which is always
       true on `EmptyVirtualBlockGetter.FULL_DARK`), losing `VirtualRenderHelper.VIRTUAL_DATA`.
    2. `BakedModelWrapperWithData.getModelData(...)` starts from a fresh
       `ModelData.builder()` and never copies `VirtualRenderHelper.VIRTUAL_PROPERTY`
       from `extraData` into the built `ModelData`.
  As a result, `BracketedKineticBlockModel.getQuads(..., modelData, null)` always
  sees `VirtualRenderHelper.isVirtual(modelData) == false` during virtual
  `SuperByteBuffer` baking and returns `Collections.emptyList()`, producing a
  0-vertex empty buffer and making standalone `create:shaft` & `create:cogwheel`
  completely invisible.

Fix (`com/simibubi/create/foundation/model/BakedModelWrapperWithData.class`):
  - Add `oalgo$isVirtualLevel(BlockAndTintGetter)` checking both Catnip's
    `net/createmod/catnip/api/client/level/VirtualBlockGetter` and Flywheel's
    `dev/engine_room/flywheel/lib/model/baked/VirtualBlockGetter`.
  - Add `oalgo$defaultModelData(BlockAndTintGetter)` returning
    `VirtualRenderHelper.VIRTUAL_DATA` for virtual levels and `ModelData.EMPTY`
    for real-world chunk levels, and use it in `collectParts(...)`.
  - Add `oalgo$initBuilder(BlockAndTintGetter, ModelData)` initializing
    `ModelData.builder()` with `VirtualRenderHelper.VIRTUAL_PROPERTY = Boolean.TRUE`
    when `extraData` is virtual or `level` is a `VirtualBlockGetter`, and use it
    in `getModelData(...)`.

Real-world chunk rendering (`RenderChunkRegion`) is unaffected (`isVirtual == false`,
so static chunk meshes still only emit brackets with zero duplicate shafts), while
virtual `SuperBufferFactory` / Flywheel baking receives `isVirtual == true` so
standalone shafts, cogwheels, and kinetic copycats render cleanly.

Uses ASM `ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` with explicit
`FrameNode`s only.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_CLASS = "com/simibubi/create/foundation/model/BakedModelWrapperWithData.class"
FIXED_DT = (1980, 1, 1, 0, 0, 0)
SIG_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")

ASM_JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class CreateShaftVirtualModelPatch {
    private static final String OWNER = "com/simibubi/create/foundation/model/BakedModelWrapperWithData";
    private static final String GETTER = "net/minecraft/client/renderer/block/BlockAndTintGetter";
    private static final String MODEL_DATA = "net/neoforged/neoforge/model/data/ModelData";
    private static final String MODEL_DATA_BUILDER = "net/neoforged/neoforge/model/data/ModelData$Builder";
    private static final String MODEL_PROPERTY = "net/neoforged/neoforge/model/data/ModelProperty";
    private static final String VIRTUAL_HELPER = "net/createmod/catnip/impl/neoforge/render/VirtualRenderHelper";
    private static final String CATNIP_VBG = "net/createmod/catnip/api/client/level/VirtualBlockGetter";
    private static final String FLW_VBG = "dev/engine_room/flywheel/lib/model/baked/VirtualBlockGetter";

    private static final String GET_MODEL_DATA_DESC =
        "(L" + GETTER + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + MODEL_DATA + ";)L" + MODEL_DATA + ";";
    private static final String COLLECT_PARTS_DESC =
        "(L" + GETTER + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/util/RandomSource;Ljava/util/List;)V";

    private static final String H_IS_VIRTUAL = "oalgo$isVirtualLevel";
    private static final String H_IS_VIRTUAL_DESC = "(L" + GETTER + ";)Z";
    private static final String H_DEFAULT_DATA = "oalgo$defaultModelData";
    private static final String H_DEFAULT_DATA_DESC = "(L" + GETTER + ";)L" + MODEL_DATA + ";";
    private static final String H_INIT_BUILDER = "oalgo$initBuilder";
    private static final String H_INIT_BUILDER_DESC = "(L" + GETTER + ";L" + MODEL_DATA + ";)L" + MODEL_DATA_BUILDER + ";";

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildIsVirtualLevel() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, H_IS_VIRTUAL, H_IS_VIRTUAL_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lCheckFlw = new LabelNode();
        LabelNode lFalse = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CATNIP_VBG));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckFlw));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCheckFlw);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FLW_VBG));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static MethodNode buildDefaultModelData() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, H_DEFAULT_DATA, H_DEFAULT_DATA_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lEmpty = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, H_IS_VIRTUAL, H_IS_VIRTUAL_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VIRTUAL_HELPER, "VIRTUAL_DATA", "L" + MODEL_DATA + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MODEL_DATA, "EMPTY", "L" + MODEL_DATA + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildInitBuilder() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, H_INIT_BUILDER, H_INIT_BUILDER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lCheckLevel = new LabelNode();
        LabelNode lSetVirtual = new LabelNode();
        LabelNode lRet = new LabelNode();

        // ModelData.Builder b = ModelData.builder();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MODEL_DATA, "builder", "()L" + MODEL_DATA_BUILDER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (extraData != null && VirtualRenderHelper.isVirtual(extraData)) goto lSetVirtual;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckLevel));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VIRTUAL_HELPER, "isVirtual", "(L" + MODEL_DATA + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSetVirtual));

        // if (!oalgo$isVirtualLevel(level)) goto lRet;
        il.add(lCheckLevel);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{MODEL_DATA_BUILDER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, H_IS_VIRTUAL, H_IS_VIRTUAL_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // b.with(VirtualRenderHelper.VIRTUAL_PROPERTY, Boolean.TRUE);
        il.add(lSetVirtual);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VIRTUAL_HELPER, "VIRTUAL_PROPERTY", "L" + MODEL_PROPERTY + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_DATA_BUILDER, "with", "(L" + MODEL_PROPERTY + ";Ljava/lang/Object;)L" + MODEL_DATA_BUILDER + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: CreateShaftVirtualModelPatch <check|apply> <inClass> [outClass]");
            System.exit(2);
        }
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Paths.get(args[1]));
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("ERROR: unexpected class " + cn.name);
            System.exit(2);
        }

        MethodNode mGetModelData = findMethod(cn, "getModelData", GET_MODEL_DATA_DESC);
        MethodNode mCollectParts = findMethod(cn, "collectParts", COLLECT_PARTS_DESC);
        if (mGetModelData == null || mCollectParts == null) {
            System.err.println("ERROR: missing getModelData or collectParts on " + cn.name);
            System.exit(2);
        }

        boolean hasHelpers = findMethod(cn, H_IS_VIRTUAL, H_IS_VIRTUAL_DESC) != null
                && findMethod(cn, H_DEFAULT_DATA, H_DEFAULT_DATA_DESC) != null
                && findMethod(cn, H_INIT_BUILDER, H_INIT_BUILDER_DESC) != null;
        boolean hookedGet = hasCall(mGetModelData, OWNER, H_INIT_BUILDER, H_INIT_BUILDER_DESC);
        boolean hookedCollect = hasCall(mCollectParts, OWNER, H_DEFAULT_DATA, H_DEFAULT_DATA_DESC);

        if (hasHelpers && hookedGet && hookedCollect) {
            System.out.println("ALREADY_PATCHED");
            if ("apply".equals(mode) && args.length >= 3) {
                Files.write(Paths.get(args[2]), raw);
            }
            System.exit(0);
        }
        if (hasHelpers || hookedGet || hookedCollect) {
            System.err.println("ERROR: partial patch state detected");
            System.exit(2);
        }

        // Locate exact original sites
        MethodInsnNode origBuilderCall = null;
        for (AbstractInsnNode n = mGetModelData.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(MODEL_DATA)
                    && mi.name.equals("builder")
                    && mi.desc.equals("()L" + MODEL_DATA_BUILDER + ";")) {
                origBuilderCall = mi;
                break;
            }
        }
        FieldInsnNode origEmptyField = null;
        for (AbstractInsnNode n = mCollectParts.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(MODEL_DATA)
                    && fi.name.equals("EMPTY")
                    && fi.desc.equals("L" + MODEL_DATA + ";")) {
                origEmptyField = fi;
                break;
            }
        }
        if (origBuilderCall == null || origEmptyField == null) {
            System.err.println("ERROR: expected original instructions not found in BakedModelWrapperWithData");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            System.out.println("NEEDS_PATCH");
            System.exit(1);
        }
        if (!"apply".equals(mode) || args.length < 3) {
            System.err.println("ERROR: invalid args");
            System.exit(2);
        }

        // Rewrite getModelData: ModelData.builder() -> oalgo$initBuilder(level, extraData)
        InsnList getRep = new InsnList();
        getRep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        getRep.add(new VarInsnNode(Opcodes.ALOAD, 4));
        getRep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, H_INIT_BUILDER, H_INIT_BUILDER_DESC, false));
        mGetModelData.instructions.insertBefore(origBuilderCall, getRep);
        mGetModelData.instructions.remove(origBuilderCall);

        // Rewrite collectParts: ModelData.EMPTY -> oalgo$defaultModelData(level)
        InsnList colRep = new InsnList();
        colRep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        colRep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, H_DEFAULT_DATA, H_DEFAULT_DATA_DESC, false));
        mCollectParts.instructions.insertBefore(origEmptyField, colRep);
        mCollectParts.instructions.remove(origEmptyField);

        cn.methods.add(buildIsVirtualLevel());
        cn.methods.add(buildDefaultModelData());
        cn.methods.add(buildInitBuilder());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Paths.get(args[2]), cw.toByteArray());
        System.out.println("PATCHED");
    }
}
"""


def find_asm_jars() -> list[Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "")
    if env_cp:
        jars = [Path(p) for p in env_cp.split(os.pathsep) if p and Path(p).is_file()]
        if jars:
            return jars

    home = Path.home()
    roots = [
        home / ".gradle" / "caches",
        home / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        Path("C:/oalgocraft/_tools"),
        Path("C:/gradle"),
    ]
    needed = ("asm-9", "asm-tree-9")
    found: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = jar
        if len(found) == len(needed):
            break
    return [found[k] for k in needed] if len(found) == len(needed) else []


def compile_helper(work_dir: Path, asm_jars: list[Path]) -> str:
    src = work_dir / "CreateShaftVirtualModelPatch.java"
    src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
    cp = os.pathsep.join(str(j) for j in asm_jars)
    res = subprocess.run(
        ["javac", "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return os.pathsep.join([str(work_dir), cp])


def is_signature_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(SIG_SUFFIXES)


def is_jij_jar(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def write_deterministic_jar(src_jar: Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir() or is_signature_entry(info.filename):
                continue
            entries[info.filename] = replacements.get(info.filename, zin.read(info.filename))
    for k, v in replacements.items():
        entries[k] = v

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".create_shaft_", suffix=".jar", dir=str(src_jar.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                zi = zipfile.ZipInfo(filename=name, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_STORED if is_jij_jar(name) else zipfile.ZIP_DEFLATED
                zout.writestr(zi, entries[name])
        shutil.move(str(tmp_path), str(src_jar))
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently fix Create BakedModelWrapperWithData virtual ModelData propagation for standalone shafts/cogwheels."
    )
    parser.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if needs patch, 2 on error.")
    parser.add_argument("jar", type=Path, help="Path to Create-Suite-26.4.jar")
    args = parser.parse_args(argv)

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"ERROR: {TARGET_CLASS} not found in {jar_path}", file=sys.stderr)
                return 2
            cls_bytes = zf.read(TARGET_CLASS)
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid JAR {jar_path}: {exc}", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars()
    if len(asm_jars) < 2:
        print("ERROR: ASM 9.x jars (asm, asm-tree) not found (set OALGO_ASM_CP).", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="create_shaft_patch_") as td:
        work = Path(td)
        cp = compile_helper(work, asm_jars)
        in_cls = work / "in.class"
        out_cls = work / "out.class"
        in_cls.write_bytes(cls_bytes)

        mode = "check" if args.check else "apply"
        cmd = ["java", "-cp", cp, "CreateShaftVirtualModelPatch", mode, str(in_cls)]
        if mode == "apply":
            cmd.append(str(out_cls))
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and "ALREADY_PATCHED" in res.stdout:
            print(f"CHECK_OK: BakedModelWrapperWithData virtual-model fix already patched in {jar_path.name}")
            return 0
        if res.returncode == 1 and args.check:
            print(f"NEEDS_PATCH: BakedModelWrapperWithData missing virtual-model fix in {jar_path.name}")
            return 1
        if res.returncode != 0:
            print(res.stderr.strip() or res.stdout.strip(), file=sys.stderr)
            return 2

        new_bytes = out_cls.read_bytes()
        write_deterministic_jar(jar_path, {TARGET_CLASS: new_bytes})
        print(f"PATCHED: BakedModelWrapperWithData virtual-model fix applied to {jar_path.name}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
