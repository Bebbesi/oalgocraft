#!/usr/bin/env python3
"""Swarm Phase 2z Create kinetic rotation-axis ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing the Create 26.4
kinetic wrong-rotation-axis matrix-order bug in `create-26.4-6.0.11.jar`:

- `com/simibubi/create/foundation/render/CachedBuffers`:
  In the 26.4 port, `partialFacing(PartialModel, BlockState, Direction)`,
  `partialFacingVertical(PartialModel, BlockState, Direction)`, and
  `partialDirectional(PartialModel, BlockState, Direction, Supplier<PoseStack>)`
  delegated to `partial(...)` and called `.transform(M_face)` on the returned
  `CreateSuperByteBuffer`, leaving `M_face` on its `transforms` `PoseStack`.
  Subsequent kinetic transforms such as `rotateCentered(angle, worldAxis)`
  post-multiplied onto `M_face` (`M_face * R(angle, worldAxis)`), rotating the
  model around `M_face(worldAxis)` instead of `worldAxis`.

  This patch restores upstream Create's baked directional caching:
  1. Adds and registers three `SuperByteBufferCache.Compartment` fields in
     `CachedBuffers.<clinit>`: `PARTIAL_FACING`, `PARTIAL_FACING_VERTICAL`,
     and `DIRECTIONAL_PARTIAL`.
  2. Rewrites `partialFacing`, `partialFacingVertical`, and
     `partialDirectional` to look up `Pair.of(dir, partial)` in their
     respective compartment, baking `modelTransform.get()` directly into mesh
     vertices on cache miss via
     `SuperBufferFactory.getInstance().createForBlock(partial.get(), referenceState, modelTransform.get())`
     and returning `CreateSuperByteBuffer.wrap(sbb)` with identity `transforms`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
`CheckClassAdapter` + `BasicVerifier`), `ZIP_DEFLATED` level 6 preserving
`ZipEntry.STORED` entries and directories, verifies 0 duplicate ZIP entries +
full CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2z_create_rotation_axis_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2z_create_rotation_axis_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

CREATE_JAR = "create-26.4-6.0.11.jar"
TARGET_CLASS = "com/simibubi/create/foundation/render/CachedBuffers.class"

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
    r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\java.exe",
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\javac.exe",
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
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchP2zCreateRotationAxis {
    private static final String OWNER = "com/simibubi/create/foundation/render/CachedBuffers";
    private static final String CREATE_SBB = "com/simibubi/create/foundation/render/CreateSuperByteBuffer";
    private static final String CREATE_SBB_DESC = "L" + CREATE_SBB + ";";
    private static final String SBB = "net/createmod/catnip/api/client/render/SuperByteBuffer";
    private static final String SBB_DESC = "L" + SBB + ";";
    private static final String CACHE = "net/createmod/catnip/api/client/render/SuperByteBufferCache";
    private static final String CACHE_DESC = "L" + CACHE + ";";
    private static final String COMPARTMENT = CACHE + "$Compartment";
    private static final String COMPARTMENT_DESC = "L" + COMPARTMENT + ";";
    private static final String FACTORY = "net/createmod/catnip/api/client/render/SuperBufferFactory";
    private static final String FACTORY_DESC = "L" + FACTORY + ";";
    private static final String PAIR = "net/createmod/catnip/api/data/Pair";
    private static final String PAIR_DESC = "L" + PAIR + ";";
    private static final String PARTIAL_MODEL = "dev/engine_room/flywheel/lib/model/baked/PartialModel";
    private static final String PARTIAL_MODEL_DESC = "L" + PARTIAL_MODEL + ";";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_STATE_DESC = "L" + BLOCK_STATE + ";";
    private static final String BLOCK_STATE_MODEL = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    private static final String BLOCK_STATE_MODEL_DESC = "L" + BLOCK_STATE_MODEL + ";";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String DIRECTION_DESC = "L" + DIRECTION + ";";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String POSE_STACK_DESC = "L" + POSE_STACK + ";";
    private static final String SUPPLIER = "java/util/function/Supplier";
    private static final String SUPPLIER_DESC = "L" + SUPPLIER + ";";

    private static final String COMPARTMENT_SIG =
        "L" + COMPARTMENT + "<L" + PAIR + "<" + DIRECTION_DESC + PARTIAL_MODEL_DESC + ">;>;";

    private static final String FIELD_PARTIAL_FACING = "PARTIAL_FACING";
    private static final String FIELD_PARTIAL_FACING_VERTICAL = "PARTIAL_FACING_VERTICAL";
    private static final String FIELD_DIRECTIONAL_PARTIAL = "DIRECTIONAL_PARTIAL";
    private static final String[] COMPARTMENT_FIELDS = {
        FIELD_PARTIAL_FACING,
        FIELD_PARTIAL_FACING_VERTICAL,
        FIELD_DIRECTIONAL_PARTIAL
    };

    private static final String DESC_PARTIAL_FACING =
        "(" + PARTIAL_MODEL_DESC + BLOCK_STATE_DESC + DIRECTION_DESC + ")" + CREATE_SBB_DESC;
    private static final String DESC_PARTIAL_DIRECTIONAL =
        "(" + PARTIAL_MODEL_DESC + BLOCK_STATE_DESC + DIRECTION_DESC + SUPPLIER_DESC + ")" + CREATE_SBB_DESC;
    private static final String DESC_CREATE_FOR_BLOCK =
        "(" + BLOCK_STATE_MODEL_DESC + BLOCK_STATE_DESC + POSE_STACK_DESC + ")" + SBB_DESC;
    private static final String DESC_CACHE_GET =
        "(" + COMPARTMENT_DESC + "Ljava/lang/Object;Ljava/util/concurrent/Callable;)" + SBB_DESC;

    private static final String BUILD_HELPER = "oalgo$buildDirectionalBuffer";
    private static final String BUILD_HELPER_DESC =
        "(" + PARTIAL_MODEL_DESC + BLOCK_STATE_DESC + SUPPLIER_DESC + ")" + SBB_DESC;
    private static final String GET_HELPER = "oalgo$getDirectional";
    private static final String GET_HELPER_DESC =
        "(" + COMPARTMENT_DESC + PARTIAL_MODEL_DESC + BLOCK_STATE_DESC + DIRECTION_DESC + SUPPLIER_DESC + ")"
            + CREATE_SBB_DESC;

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

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) {
                return fn;
            }
        }
        return null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasTransformCall(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals(CREATE_SBB)
                    && mi.name.equals("transform")) {
                return true;
            }
        }
        return false;
    }

    private static boolean methodUsesCompartmentAndHelper(MethodNode mn, String fieldName) {
        boolean sawField = false;
        boolean sawHelper = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(OWNER)
                    && fi.name.equals(fieldName)
                    && fi.desc.equals(COMPARTMENT_DESC)) {
                sawField = true;
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(OWNER)
                    && mi.name.equals(GET_HELPER)
                    && mi.desc.equals(GET_HELPER_DESC)) {
                sawHelper = true;
            }
        }
        return sawField && sawHelper && !hasTransformCall(mn);
    }

    private static boolean isClinitPatched(MethodNode clinit) {
        Set<String> putFields = new HashSet<>();
        int regCount = 0;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(OWNER)
                    && fi.desc.equals(COMPARTMENT_DESC)) {
                putFields.add(fi.name);
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CACHE)
                    && mi.name.equals("registerCompartment")
                    && mi.desc.equals("(" + COMPARTMENT_DESC + ")V")) {
                regCount++;
            }
        }
        for (String f : COMPARTMENT_FIELDS) {
            if (!putFields.contains(f)) {
                return false;
            }
        }
        return regCount >= COMPARTMENT_FIELDS.length;
    }

    private static boolean isBuildHelperPatched(MethodNode m) {
        if (m == null) {
            return false;
        }
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(FACTORY)
                    && mi.name.equals("createForBlock")
                    && mi.desc.equals(DESC_CREATE_FOR_BLOCK)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isGetHelperPatched(MethodNode m) {
        if (m == null) {
            return false;
        }
        boolean sawGet = false;
        boolean sawWrap = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(CACHE)
                        && mi.name.equals("get")
                        && mi.desc.equals(DESC_CACHE_GET)) {
                    sawGet = true;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(CREATE_SBB)
                        && mi.name.equals("wrap")
                        && mi.desc.equals("(" + SBB_DESC + ")" + CREATE_SBB_DESC)) {
                    sawWrap = true;
                }
            }
        }
        return sawGet && sawWrap;
    }

    private static boolean isAlreadyPatched(ClassNode cn) {
        for (String f : COMPARTMENT_FIELDS) {
            FieldNode fn = findField(cn, f);
            if (fn == null || !fn.desc.equals(COMPARTMENT_DESC)) {
                return false;
            }
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode mFacing = findMethod(cn, "partialFacing", DESC_PARTIAL_FACING);
        MethodNode mFacingVert = findMethod(cn, "partialFacingVertical", DESC_PARTIAL_FACING);
        MethodNode mDir = findMethod(cn, "partialDirectional", DESC_PARTIAL_DIRECTIONAL);
        MethodNode mBuild = findMethod(cn, BUILD_HELPER, BUILD_HELPER_DESC);
        MethodNode mGet = findMethod(cn, GET_HELPER, GET_HELPER_DESC);
        if (clinit == null || mFacing == null || mFacingVert == null || mDir == null) {
            return false;
        }
        return isClinitPatched(clinit)
            && isBuildHelperPatched(mBuild)
            && isGetHelperPatched(mGet)
            && methodUsesCompartmentAndHelper(mFacing, FIELD_PARTIAL_FACING)
            && methodUsesCompartmentAndHelper(mFacingVert, FIELD_PARTIAL_FACING_VERTICAL)
            && methodUsesCompartmentAndHelper(mDir, FIELD_DIRECTIONAL_PARTIAL);
    }

    private static MethodNode createBuildHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            BUILD_HELPER,
            BUILD_HELPER_DESC,
            null,
            new String[]{"java/lang/Exception"}
        );
        InsnList insns = m.instructions;
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FACTORY, "getInstance", "()" + FACTORY_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PARTIAL_MODEL, "get", "()" + BLOCK_STATE_MODEL_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, POSE_STACK));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FACTORY, "createForBlock", DESC_CREATE_FOR_BLOCK, false));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    private static MethodNode createGetHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            GET_HELPER,
            GET_HELPER_DESC,
            null,
            null
        );
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            OWNER,
            BUILD_HELPER,
            BUILD_HELPER_DESC,
            false
        );
        InsnList insns = m.instructions;
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CACHE, "getInstance", "()" + CACHE_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PAIR, "of", "(Ljava/lang/Object;Ljava/lang/Object;)" + PAIR_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new InvokeDynamicInsnNode(
            "call",
            "(" + PARTIAL_MODEL_DESC + BLOCK_STATE_DESC + SUPPLIER_DESC + ")Ljava/util/concurrent/Callable;",
            bsm,
            Type.getMethodType("()Ljava/lang/Object;"),
            impl,
            Type.getMethodType("()" + SBB_DESC)
        ));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CACHE, "get", DESC_CACHE_GET, false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CREATE_SBB, "wrap", "(" + SBB_DESC + ")" + CREATE_SBB_DESC, false));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    private static void rewriteFacingMethod(MethodNode mn, String fieldName, String rotateMethodName) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        InsnList insns = mn.instructions;
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, fieldName, COMPARTMENT_DESC));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            OWNER,
            rotateMethodName,
            "(" + DIRECTION_DESC + ")" + SUPPLIER_DESC,
            false
        ));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, GET_HELPER, GET_HELPER_DESC, false));
        insns.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void rewriteDirectionalMethod(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        InsnList insns = mn.instructions;
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_DIRECTIONAL_PARTIAL, COMPARTMENT_DESC));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, GET_HELPER, GET_HELPER_DESC, false));
        insns.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void patchClinit(MethodNode clinit) {
        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                returns.add(insn);
            }
        }
        if (returns.isEmpty()) {
            throw new IllegalStateException("CachedBuffers.<clinit> has no RETURN instruction");
        }
        for (AbstractInsnNode ret : returns) {
            InsnList add = new InsnList();
            for (String fieldName : COMPARTMENT_FIELDS) {
                add.add(new TypeInsnNode(Opcodes.NEW, COMPARTMENT));
                add.add(new InsnNode(Opcodes.DUP));
                add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COMPARTMENT, "<init>", "()V", false));
                add.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, fieldName, COMPARTMENT_DESC));
                add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CACHE, "getInstance", "()" + CACHE_DESC, false));
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, fieldName, COMPARTMENT_DESC));
                add.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    CACHE,
                    "registerCompartment",
                    "(" + COMPARTMENT_DESC + ")V",
                    false
                ));
            }
            clinit.instructions.insertBefore(ret, add);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchP2zCreateRotationAxis <check|apply> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        ClassNode cn = readClass(Files.readAllBytes(inPath));
        if (isAlreadyPatched(cn)) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH CachedBuffers partialFacing/partialFacingVertical/partialDirectional");
            System.exit(2);
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode mFacing = findMethod(cn, "partialFacing", DESC_PARTIAL_FACING);
        MethodNode mFacingVert = findMethod(cn, "partialFacingVertical", DESC_PARTIAL_FACING);
        MethodNode mDir = findMethod(cn, "partialDirectional", DESC_PARTIAL_DIRECTIONAL);
        if (clinit == null || mFacing == null || mFacingVert == null || mDir == null) {
            throw new IllegalStateException("Missing expected CachedBuffers methods (<clinit>/partialFacing/partialFacingVertical/partialDirectional)");
        }
        if (!hasTransformCall(mFacing) || !hasTransformCall(mFacingVert) || !hasTransformCall(mDir)) {
            throw new IllegalStateException("Unexpected CachedBuffers bytecode: expected CreateSuperByteBuffer.transform in all 3 target methods");
        }

        for (String fieldName : COMPARTMENT_FIELDS) {
            if (findField(cn, fieldName) != null) {
                throw new IllegalStateException("Unexpected pre-existing field on CachedBuffers: " + fieldName);
            }
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                fieldName,
                COMPARTMENT_DESC,
                COMPARTMENT_SIG,
                null
            ));
        }

        if (findMethod(cn, BUILD_HELPER, BUILD_HELPER_DESC) != null
                || findMethod(cn, GET_HELPER, GET_HELPER_DESC) != null) {
            throw new IllegalStateException("Unexpected pre-existing helper method on CachedBuffers");
        }

        patchClinit(clinit);
        cn.methods.add(createBuildHelper());
        cn.methods.add(createGetHelper());
        rewriteFacingMethod(mFacing, FIELD_PARTIAL_FACING, "rotateToFace");
        rewriteFacingMethod(mFacingVert, FIELD_PARTIAL_FACING_VERTICAL, "rotateToFaceVertical");
        rewriteDirectionalMethod(mDir);

        byte[] out = writeAndCheck(cn);
        if (!isAlreadyPatched(readClass(out))) {
            throw new IllegalStateException("Post-patch verification failed for CachedBuffers");
        }
        Files.write(outPath, out);
        System.out.println(
            "PATCHED CachedBuffers: registered 3 compartments + baked directional partialFacing/partialFacingVertical/partialDirectional"
        );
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
    src = tmp_dir / "PatchP2zCreateRotationAxis.java"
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
            "Failed to compile PatchP2zCreateRotationAxis.java:\n"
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


def run(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    t0 = time.monotonic()
    jar_path = mods_dir / CREATE_JAR
    if not jar_path.is_file():
        print(f"MISSING {CREATE_JAR}")
        return 1
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_ENTRY {CREATE_JAR} :: {TARGET_CLASS}")
            return 1
        raw = zf.read(TARGET_CLASS)
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_p2z_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        res = subprocess.run(
            [java, "-cp", cp, "PatchP2zCreateRotationAxis", mode, str(in_cls), str(out_cls)],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", errors="replace").strip()
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        dt = time.monotonic() - t0
        if mode == "check":
            if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                print(f"OK {CREATE_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
                return 0
            print(f"FAIL {CREATE_JAR} :: {TARGET_CLASS} ({stdout or stderr or f'rc={res.returncode}'})")
            return 1
        if res.returncode != 0:
            print(f"ERROR {CREATE_JAR} :: {TARGET_CLASS} ({stderr or stdout})")
            return 1
        if stdout == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED {CREATE_JAR} :: {TARGET_CLASS} ({dt:.2f}s)")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        print(f"PATCHED {CREATE_JAR} :: {TARGET_CLASS} ({stdout}, {dt:.2f}s)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply or check Phase 2z Create kinetic rotation-axis fix (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to Create jar in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether Create jar in MODS_DIR is patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
