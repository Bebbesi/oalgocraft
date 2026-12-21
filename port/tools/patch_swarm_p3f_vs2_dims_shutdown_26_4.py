#!/usr/bin/env python3
"""p3f fix for Valkyrien Skies 2 (25/26 non-overworld dim crash + /stop JVM hang).

Root causes (found during 26-dimension QA on MC 26.4 / NeoForge 26.4.0.32-beta):
  1. `org/valkyrienskies/mod/mixin/server/MixinMinecraftServer.postCreateLevels()`
     injects at `@At("TAIL")` of `MinecraftServer.createLevels()`, AFTER all
     26 `ServerLevel` constructors already ran `MixinServerLevel.onInit()` while
     `getShipObjectWorld()` was still `null` (so `addDimension(...)` was skipped
     for all 25 non-overworld dimensions). `postCreateLevels()` then called
     `addDimension(...)` ONLY for `this.overworld()`. The very first chunk or
     terrain update in any of the other 25 dimensions hits
     `Et.h.get(dimensionId)!!` (`Intrinsics.checkNotNull`) -> `NullPointerException`
     crashing the server tick loop.
  2. `org/valkyrienskies/core/impl/shadow/FQ.<init>` starts the `"Physics thread"`
     via `kotlin.concurrent.ThreadsKt.thread$default(start=true, isDaemon=false,
     contextClassLoader=null, name="Physics thread", priority=8, block, mask=6,
     marker=null)`. Because `isDaemon` is `false` AND Kotlin's default-argument
     bitmask `6` (`0b110`) has bit 1 (`2`) set (forcing `isDaemon = false` inside
     `thread$default`), the non-daemon physics thread hangs `DestroyJavaVM`
     indefinitely after `/stop`. Additionally, `FQ.i` (`deleteResources`) is
     non-volatile, risking visibility stalls across the server/physics threads.

Fixes (idempotent, deterministic, OW2 ASM 9.x + CheckClassAdapter + BasicVerifier):
  1. `MixinMinecraftServer`: replace the single-`overworld()` `addDimension(...)`
     tail in `postCreateLevels` with a call to `@Unique private void
     oalgo$registerAllDimensions()`, which iterates `this.getAllLevels()`, skips
     `null` and `NoVSLevelDuck`, guards against duplicate registration via
     `getDimensionToGroundBodyIdImmutable().containsKey(dimId)`, and registers
     each level using `DimensionParametersResolver.INSTANCE.getDimensionMap()`
     (falling back to `DEFAULT_WORLD_GRAVITY`, `62.0`, `962.0`) — matching
     `MixinServerLevel.onInit()`.
  2. `FQ`: flip `isDaemon` (`ICONST_0` -> `ICONST_1`) AND clear bit 1 of the
     `ThreadsKt.thread$default` default bitmask (`BIPUSH 6` -> `ICONST_4`), and
     mark `FQ.i` (`deleteResources`) `ACC_VOLATILE`.

Usage:
  python -B port/tools/patch_swarm_p3f_vs2_dims_shutdown_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3f_vs2_dims_shutdown_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

MIXIN_SERVER_CLASS = "org/valkyrienskies/mod/mixin/server/MixinMinecraftServer.class"
PIPELINE_CLASS = "org/valkyrienskies/core/impl/shadow/FQ.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchVs2DimsShutdown {
    static final String MIXIN_SERVER = "org/valkyrienskies/mod/mixin/server/MixinMinecraftServer";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String NO_VS_DUCK = "org/valkyrienskies/mod/mixinducks/world/level/NoVSLevelDuck";
    static final String VSI_SHIP_WORLD = "org/valkyrienskies/core/internal/world/VsiServerShipWorld";
    static final String VS_GAME_UTILS = "org/valkyrienskies/mod/common/VSGameUtilsKt";
    static final String MC_MATH_UTIL = "org/valkyrienskies/mod/util/McMathUtilKt";
    static final String DIM_RESOLVER = "org/valkyrienskies/mod/common/config/DimensionParametersResolver";
    static final String DIM_PARAMS = "org/valkyrienskies/mod/common/config/DimensionParametersResolver$Parameters";
    static final String ADD_DIM_DESC =
            "(Ljava/lang/String;Lorg/valkyrienskies/core/api/world/LevelYRange;Lorg/joml/Vector3dc;DD)V";
    static final String HELPER_NAME = "oalgo$registerAllDimensions";
    static final String HELPER_DESC = "()V";
    static final String POST_CREATE_NAME = "postCreateLevels";
    static final String POST_CREATE_DESC = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    static final String THREADS_KT = "kotlin/concurrent/ThreadsKt";
    static final String THREAD_DEFAULT_NAME = "thread$default";
    static final String THREAD_DEFAULT_DESC =
            "(ZZLjava/lang/ClassLoader;Ljava/lang/String;ILkotlin/jvm/functions/Function0;ILjava/lang/Object;)Ljava/lang/Thread;";

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = (n != null) ? n.getPrevious() : null;
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    static Integer intConstValue(AbstractInsnNode n) {
        if (n == null) return null;
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) {
            return op - Opcodes.ICONST_0;
        }
        if (n instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) {
            return ii.operand;
        }
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) {
            return iv;
        }
        return null;
    }

    static AbstractInsnNode pushInt(int v) {
        if (v >= -1 && v <= 5) {
            return new InsnNode(Opcodes.ICONST_0 + v);
        }
        if (v >= Byte.MIN_VALUE && v <= Byte.MAX_VALUE) {
            return new IntInsnNode(Opcodes.BIPUSH, v);
        }
        return new IntInsnNode(Opcodes.SIPUSH, v);
    }

    static MethodNode buildRegisterAllDimensions() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null);
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));

        InsnList il = m.instructions;
        LabelNode lHasWorld = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLookupParams = new LabelNode();
        LabelNode lUseDefault = new LabelNode();
        LabelNode lDone = new LabelNode();

        // VsiServerShipWorld shipWorld = this.getShipObjectWorld();
        // if (shipWorld == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_SERVER, "getShipObjectWorld", "()L" + VSI_SHIP_WORLD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasWorld));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lHasWorld);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[] { MIXIN_SERVER, VSI_SHIP_WORLD },
                0,
                new Object[0]));

        // Map<String, Long> existing = shipWorld.getDimensionToGroundBodyIdImmutable();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                VSI_SHIP_WORLD,
                "getDimensionToGroundBodyIdImmutable",
                "()Ljava/util/Map;",
                true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Map<String, Parameters> dimMap = DimensionParametersResolver.INSTANCE.getDimensionMap();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIM_RESOLVER, "INSTANCE", "L" + DIM_RESOLVER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIM_RESOLVER, "getDimensionMap", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Iterator<ServerLevel> it = this.getAllLevels().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_SERVER, "getAllLevels", "()Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // while (it.hasNext())
        il.add(lLoop);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                5,
                new Object[] { MIXIN_SERVER, VSI_SHIP_WORLD, "java/util/Map", "java/util/Map", "java/util/Iterator" },
                0,
                new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        // ServerLevel level = (ServerLevel) it.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (level == null || level instanceof NoVSLevelDuck) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, NO_VS_DUCK));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        // String dimId = VSGameUtilsKt.getDimensionId(level);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                VS_GAME_UTILS,
                "getDimensionId",
                "(L" + LEVEL + ";)Ljava/lang/String;",
                false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // if (existing != null && existing.containsKey(dimId)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLookupParams));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        il.add(lLookupParams);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                7,
                new Object[] {
                        MIXIN_SERVER,
                        VSI_SHIP_WORLD,
                        "java/util/Map",
                        "java/util/Map",
                        "java/util/Iterator",
                        SERVER_LEVEL,
                        "java/lang/String"
                },
                0,
                new Object[0]));

        // Parameters params = (dimMap != null) ? (Parameters) dimMap.get(dimId) : null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUseDefault));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DIM_PARAMS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUseDefault));

        // shipWorld.addDimension(dimId, getYRange(level), params.getGravity(), params.getSeaLevel(), params.getMaxY());
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                VS_GAME_UTILS,
                "getYRange",
                "(L" + LEVEL + ";)Lorg/valkyrienskies/core/api/world/LevelYRange;",
                false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIM_PARAMS, "getGravity", "()Lorg/joml/Vector3dc;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIM_PARAMS, "getSeaLevel", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIM_PARAMS, "getMaxY", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_SHIP_WORLD, "addDimension", ADD_DIM_DESC, true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lUseDefault);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                7,
                new Object[] {
                        MIXIN_SERVER,
                        VSI_SHIP_WORLD,
                        "java/util/Map",
                        "java/util/Map",
                        "java/util/Iterator",
                        SERVER_LEVEL,
                        "java/lang/String"
                },
                0,
                new Object[0]));

        // shipWorld.addDimension(dimId, getYRange(level), DEFAULT_WORLD_GRAVITY, 62.0d, 962.0d);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                VS_GAME_UTILS,
                "getYRange",
                "(L" + LEVEL + ";)Lorg/valkyrienskies/core/api/world/LevelYRange;",
                false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_MATH_UTIL, "getDEFAULT_WORLD_GRAVITY", "()Lorg/joml/Vector3dc;", false));
        il.add(new LdcInsnNode(62.0d));
        il.add(new LdcInsnNode(962.0d));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_SHIP_WORLD, "addDimension", ADD_DIM_DESC, true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                5,
                new Object[] { MIXIN_SERVER, VSI_SHIP_WORLD, "java/util/Map", "java/util/Map", "java/util/Iterator" },
                0,
                new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static boolean patchMixinMinecraftServer(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode postCreate = null;
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (POST_CREATE_NAME.equals(m.name) && POST_CREATE_DESC.equals(m.desc)) {
                postCreate = m;
            }
            if (HELPER_NAME.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                hasHelper = true;
            }
        }
        if (postCreate == null) {
            throw new IllegalStateException("Missing MixinMinecraftServer.postCreateLevels");
        }

        boolean callsHelper = false;
        MethodInsnNode addDimCall = null;
        for (AbstractInsnNode n = postCreate.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (MIXIN_SERVER.equals(mi.owner) && HELPER_NAME.equals(mi.name) && HELPER_DESC.equals(mi.desc)) {
                    callsHelper = true;
                }
                if (VSI_SHIP_WORLD.equals(mi.owner) && "addDimension".equals(mi.name) && ADD_DIM_DESC.equals(mi.desc)) {
                    addDimCall = mi;
                }
            }
        }

        if (hasHelper && callsHelper && addDimCall == null) {
            return false;
        }
        if (addDimCall == null) {
            throw new IllegalStateException("Unexpected MixinMinecraftServer.postCreateLevels bytecode (no addDimension call and no helper)");
        }

        // Verify the exact 12-instruction overworld() addDimension sequence:
        //   ALOAD 0
        //   INVOKEVIRTUAL getShipObjectWorld()
        //   ALOAD 0
        //   INVOKEVIRTUAL overworld()
        //   INVOKESTATIC  VSGameUtilsKt.getDimensionId(Level)String
        //   ALOAD 0
        //   INVOKEVIRTUAL overworld()
        //   INVOKESTATIC  VSGameUtilsKt.getYRange(Level)LevelYRange
        //   INVOKESTATIC  McMathUtilKt.getDEFAULT_WORLD_GRAVITY()Vector3dc
        //   LDC           62.0d
        //   LDC           962.0d
        //   INVOKEINTERFACE addDimension(...)V
        AbstractInsnNode i11 = prevReal(addDimCall); // LDC 962.0
        AbstractInsnNode i10 = prevReal(i11);        // LDC 62.0
        AbstractInsnNode i9 = prevReal(i10);         // getDEFAULT_WORLD_GRAVITY
        AbstractInsnNode i8 = prevReal(i9);          // getYRange
        AbstractInsnNode i7 = prevReal(i8);          // overworld
        AbstractInsnNode i6 = prevReal(i7);          // ALOAD 0
        AbstractInsnNode i5 = prevReal(i6);          // getDimensionId
        AbstractInsnNode i4 = prevReal(i5);          // overworld
        AbstractInsnNode i3 = prevReal(i4);          // ALOAD 0
        AbstractInsnNode i2 = prevReal(i3);          // getShipObjectWorld
        AbstractInsnNode i1 = prevReal(i2);          // ALOAD 0

        boolean shapeOk =
                (i1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 0)
                && (i2 instanceof MethodInsnNode m2 && "getShipObjectWorld".equals(m2.name))
                && (i3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 0)
                && (i4 instanceof MethodInsnNode m4 && "overworld".equals(m4.name))
                && (i5 instanceof MethodInsnNode m5 && "getDimensionId".equals(m5.name))
                && (i6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.ALOAD && v6.var == 0)
                && (i7 instanceof MethodInsnNode m7 && "overworld".equals(m7.name))
                && (i8 instanceof MethodInsnNode m8 && "getYRange".equals(m8.name))
                && (i9 instanceof MethodInsnNode m9 && "getDEFAULT_WORLD_GRAVITY".equals(m9.name))
                && (i10 instanceof LdcInsnNode l10 && l10.cst instanceof Double)
                && (i11 instanceof LdcInsnNode l11 && l11.cst instanceof Double);
        if (!shapeOk) {
            throw new IllegalStateException("Unexpected instruction sequence before addDimension in postCreateLevels");
        }

        if (!apply) {
            return true;
        }

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_SERVER, HELPER_NAME, HELPER_DESC, false));
        postCreate.instructions.insertBefore(i1, call);

        // Remove the old 12-instruction sequence (preserving any labels/line numbers between them? none exist in tail)
        AbstractInsnNode cur = i1;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            boolean done = (cur == addDimCall);
            if (!(cur instanceof LabelNode)) {
                postCreate.instructions.remove(cur);
            }
            if (done) break;
            cur = nxt;
        }

        if (!hasHelper) {
            cn.methods.add(buildRegisterAllDimensions());
        }
        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    static boolean patchPipelineFQ(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode ctor = null;
        for (MethodNode m : cn.methods) {
            if ("<init>".equals(m.name) && m.desc.endsWith(")V")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && THREADS_KT.equals(mi.owner)
                            && THREAD_DEFAULT_NAME.equals(mi.name)
                            && THREAD_DEFAULT_DESC.equals(mi.desc)) {
                        ctor = m;
                        break;
                    }
                }
            }
            if (ctor != null) break;
        }
        if (ctor == null) {
            throw new IllegalStateException("Missing FQ.<init> ThreadsKt.thread$default call");
        }

        // Locate `ldc "Physics thread"` and `thread$default(...)`
        LdcInsnNode physName = null;
        MethodInsnNode threadCall = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "Physics thread".equals(ldc.cst)) {
                physName = ldc;
            }
            if (n instanceof MethodInsnNode mi
                    && THREADS_KT.equals(mi.owner)
                    && THREAD_DEFAULT_NAME.equals(mi.name)
                    && THREAD_DEFAULT_DESC.equals(mi.desc)) {
                threadCall = mi;
            }
        }
        if (physName == null || threadCall == null) {
            throw new IllegalStateException("Missing \"Physics thread\" LDC or thread$default in FQ.<init>");
        }

        // Before `ldc "Physics thread"`: ACONST_NULL (ctxLoader), ICONST_0/1 (isDaemon), ICONST_1 (start)
        AbstractInsnNode ctxLoader = prevReal(physName);
        AbstractInsnNode isDaemonInsn = prevReal(ctxLoader);
        AbstractInsnNode startInsn = prevReal(isDaemonInsn);
        Integer isDaemonVal = intConstValue(isDaemonInsn);
        Integer startVal = intConstValue(startInsn);
        if (ctxLoader == null || ctxLoader.getOpcode() != Opcodes.ACONST_NULL
                || isDaemonVal == null || (isDaemonVal != 0 && isDaemonVal != 1)
                || startVal == null || startVal != 1) {
            throw new IllegalStateException("Unexpected stack setup before \"Physics thread\" in FQ.<init>");
        }

        // Before `thread$default`: ACONST_NULL (DefaultConstructorMarker), <int mask>
        AbstractInsnNode marker = prevReal(threadCall);
        AbstractInsnNode maskInsn = prevReal(marker);
        Integer maskVal = intConstValue(maskInsn);
        if (marker == null || marker.getOpcode() != Opcodes.ACONST_NULL || maskVal == null) {
            throw new IllegalStateException("Unexpected default mask before thread$default in FQ.<init>");
        }

        // Locate boolean field backing getDeleteResources() (expected `i:Z`)
        FieldNode deleteField = null;
        String deleteFieldName = null;
        for (MethodNode m : cn.methods) {
            if ("getDeleteResources".equals(m.name) && "()Z".equals(m.desc)) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                            && cn.name.equals(fi.owner) && "Z".equals(fi.desc)) {
                        deleteFieldName = fi.name;
                        break;
                    }
                }
            }
        }
        if (deleteFieldName == null) {
            throw new IllegalStateException("Could not resolve deleteResources field in FQ");
        }
        for (FieldNode f : cn.fields) {
            if (deleteFieldName.equals(f.name) && "Z".equals(f.desc)) {
                deleteField = f;
                break;
            }
        }
        if (deleteField == null) {
            throw new IllegalStateException("Missing field " + deleteFieldName + ":Z in FQ");
        }

        boolean needsDaemon = (isDaemonVal == 0);
        boolean needsMask = ((maskVal & 2) != 0);
        boolean needsVolatile = ((deleteField.access & Opcodes.ACC_VOLATILE) == 0);
        if (!needsDaemon && !needsMask && !needsVolatile) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (needsDaemon) {
            ctor.instructions.set(isDaemonInsn, new InsnNode(Opcodes.ICONST_1));
        }
        if (needsMask) {
            int newMask = maskVal & ~2;
            ctor.instructions.set(maskInsn, pushInt(newMask));
        }
        if (needsVolatile) {
            deleteField.access |= Opcodes.ACC_VOLATILE;
        }
        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected <check|apply> <MixinMinecraftServer.class> <FQ.class>");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        boolean c1 = patchMixinMinecraftServer(Path.of(args[1]), apply);
        boolean c2 = patchPipelineFQ(Path.of(args[2]), apply);
        System.out.println((c1 ? "1" : "0") + "," + (c2 ? "1" : "0"));
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs: list[str] = []
    if explicit:
        dirs.append(explicit)
    if os.environ.get("ASM_DIR"):
        dirs.append(os.environ["ASM_DIR"])
    dirs.extend(DEFAULT_ASM_DIRS)

    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars: dict[str, Path] = {}
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        needed = ("core", "tree", "util", "analysis")
        if all(k in jars for k in needed):
            return os.pathsep.join(str(jars[k]) for k in needed)
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars (core/tree/util/analysis) in {dirs}")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("JAVAC") or shutil.which("javac")
    java = os.environ.get("JAVA") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    roots = [Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")]
    if os.environ.get("JAVA_HOME"):
        roots.insert(0, Path(os.environ["JAVA_HOME"]))
    for root in roots:
        if not root.is_dir():
            continue
        for bin_dir in [root / "bin", *sorted(root.glob("jdk-25*/bin"), reverse=True), *sorted(root.glob("jdk-21*/bin"), reverse=True)]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchVs2DimsShutdown.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def is_vs2_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return MIXIN_SERVER_CLASS in names and PIPELINE_CLASS in names
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc not in seen and is_vs2_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, java: str, cp: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        raw_srv = z.read(MIXIN_SERVER_CLASS)
        raw_fq = z.read(PIPELINE_CLASS)

    srv_file = tmp / "MixinMinecraftServer.class"
    fq_file = tmp / "FQ.class"
    srv_file.write_bytes(raw_srv)
    fq_file.write_bytes(raw_fq)

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchVs2DimsShutdown", mode, str(srv_file), str(fq_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchVs2DimsShutdown failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    flags = res.stdout.strip().split(",")
    if len(flags) != 2 or any(f not in ("0", "1") for f in flags):
        raise RuntimeError(f"Unexpected helper output: {res.stdout!r}")
    c_srv, c_fq = (flags[0] == "1"), (flags[1] == "1")

    if not c_srv and not c_fq:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        parts = []
        if c_srv:
            parts.append("MixinMinecraftServer.postCreateLevels")
        if c_fq:
            parts.append("FQ.PhysicsThread/deleteResources")
        print(f"UNPATCHED: {jar_path} ({', '.join(parts)})")
        return 1

    replacements: dict[str, bytes] = {}
    if c_srv:
        replacements[MIXIN_SERVER_CLASS] = srv_file.read_bytes()
    if c_fq:
        replacements[PIPELINE_CLASS] = fq_file.read_bytes()

    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_vs2_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(
            f"PATCHED: {jar_path} ("
            f"MixinMinecraftServer={len(raw_srv)}->{len(replacements.get(MIXIN_SERVER_CLASS, raw_srv))} B, "
            f"FQ={len(raw_fq)}->{len(replacements.get(PIPELINE_CLASS, raw_fq))} B)"
        )
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or VS2 jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No Valkyrien Skies 2 jar found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_vs2_") as td:
            java, cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
