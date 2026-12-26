#!/usr/bin/env python3
"""Wave-6 vehicles & optimization fixes (MC 26.4 / NeoForge 26.4.0.32-beta).

Deterministic, idempotent OW2 ASM 9.x patcher supporting --check and --apply.

Target jars (3):
  1. VS2-Suite-26.4.jar
     - `org/valkyrienskies/mod/mixin/mod_compat/vanilla_renderer/MixinLevelExtractorVanilla`
       Method `vs$shipSectionsAreFullyVisible`:
       When Sodium is absent (`VSRenderer.VANILLA`), `ValkyrienCommonMixinConfigPlugin`
       loads `MixinLevelExtractorVanilla` with `defaultRequire = 1`. In MC 26.4,
       `LevelExtractor.extractVisibleBlockEntities` changed from 4 args
       `(Camera, float, LevelRenderState, Frustum)V` to 3 args
       `(Camera, float, LevelRenderState)V`, and
       `SectionRenderDispatcher$RenderSection.getVisibility` changed from `(J)F` to
       `(JJ)F` (`now`, `fadeDuration`). Update the `@WrapOperation` target method,
       `@At.target`, handler descriptor/signature, and forwarded arguments so vanilla
       rendering starts cleanly without `InjectionError`.

  2. Immersive-Vehicles-26.4-24.0.0.jar
     - `mcinterface261/InterfaceRender.getDefaultBlockTexture(String)[F`:
       Replaces `":blocks/"` with `":block/"`. MC 26.4's `assets/minecraft/atlases/blocks.json`
       uses directory prefix `"block/"` (not `"blocks/"`), so `ModelParserLT` tile lookups
       previously resolved to the missing-texture sprite.

  3. Immersive-Suite-26.4.jar
     - `net/conczin/immersive_optimization/TickScheduler$Worker.run()V`:
       Moves `Thread.sleep(500L)` outside the `tickLevel` try/catch block so
       `ConcurrentModificationException` / `ArrayIndexOutOfBoundsException` (from iterating
       non-thread-safe `EntityTickList.active` off-thread) and generic `Exception`s back off
       for 500 ms instead of jumping back to the loop head and busy-spinning at 100% CPU.
       Logs unexpected exceptions via SLF4J `Constants.LOG.warn` instead of `printStackTrace()`,
       and handles `InterruptedException` during shutdown by restoring the interrupt flag and
       exiting the worker loop cleanly.

Usage:
    py port/tools/patch_w6_vehicles_combat_26_4.py --check <mods_dir> [--asm-dir <path>]
    py port/tools/patch_w6_vehicles_combat_26_4.py --apply <mods_dir> [--asm-dir <path>]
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

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic

VS2_JAR = "VS2-Suite-26.4.jar"
IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
IMMERSIVE_SUITE_JAR = "Immersive-Suite-26.4.jar"

VS2_CLS = "org/valkyrienskies/mod/mixin/mod_compat/vanilla_renderer/MixinLevelExtractorVanilla.class"
IV_CLS = "mcinterface261/InterfaceRender.class"
IM_CLS = "net/conczin/immersive_optimization/TickScheduler$Worker.class"

TARGETS: tuple[tuple[str, str], ...] = (
    (VS2_JAR, VS2_CLS),
    (IV_JAR, IV_CLS),
    (IMMERSIVE_SUITE_JAR, IM_CLS),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W6VehiclesCombatPatcher {
    private static final int ASM_API = Opcodes.ASM9;

    // --- 1. VS2-Suite: MixinLevelExtractorVanilla ---
    private static final String VS2_OWNER =
        "org/valkyrienskies/mod/mixin/mod_compat/vanilla_renderer/MixinLevelExtractorVanilla";
    private static final String VS2_METHOD_NAME = "vs$shipSectionsAreFullyVisible";
    private static final String VS2_OLD_DESC =
        "(Lnet/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection;JLcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)F";
    private static final String VS2_NEW_DESC =
        "(Lnet/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection;JJLcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)F";
    private static final String VS2_NEW_SIG =
        "(Lnet/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection;JJLcom/llamalad7/mixinextras/injector/wrapoperation/Operation<Ljava/lang/Float;>;)F";
    private static final String VS2_OLD_TARGET_METHOD =
        "extractVisibleBlockEntities(Lnet/minecraft/client/Camera;FLnet/minecraft/client/renderer/state/level/LevelRenderState;Lnet/minecraft/client/renderer/culling/Frustum;)V";
    private static final String VS2_NEW_TARGET_METHOD =
        "extractVisibleBlockEntities(Lnet/minecraft/client/Camera;FLnet/minecraft/client/renderer/state/level/LevelRenderState;)V";
    private static final String VS2_OLD_AT_TARGET =
        "Lnet/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection;getVisibility(J)F";
    private static final String VS2_NEW_AT_TARGET =
        "Lnet/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection;getVisibility(JJ)F";
    private static final String WRAP_OP_ANN =
        "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;";

    // --- 2. Immersive-Vehicles: InterfaceRender ---
    private static final String IV_METHOD_NAME = "getDefaultBlockTexture";
    private static final String IV_METHOD_DESC = "(Ljava/lang/String;)[F";

    // --- 3. Immersive-Suite: TickScheduler$Worker ---
    private static final String WORKER_OWNER = "net/conczin/immersive_optimization/TickScheduler$Worker";
    private static final String SCHED_OWNER = "net/conczin/immersive_optimization/TickScheduler";
    private static final String SERVER_OWNER = "net/minecraft/server/MinecraftServer";
    private static final String LEVEL_OWNER = "net/minecraft/server/level/ServerLevel";
    private static final String CONSTANTS_OWNER = "net/conczin/immersive_optimization/Constants";

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc, e);
            }
        }
        return out;
    }

    private static void setAnnValue(AnnotationNode ann, String key, Object value) {
        if (ann.values == null) {
            ann.values = new ArrayList<>();
        }
        for (int i = 0; i < ann.values.size(); i += 2) {
            if (key.equals(ann.values.get(i))) {
                ann.values.set(i + 1, value);
                return;
            }
        }
        ann.values.add(key);
        ann.values.add(value);
    }

    private static Object getAnnValue(AnnotationNode ann, String key) {
        if (ann == null || ann.values == null) return null;
        for (int i = 0; i < ann.values.size(); i += 2) {
            if (key.equals(ann.values.get(i))) return ann.values.get(i + 1);
        }
        return null;
    }

    private static byte[] patchVs2(byte[] raw, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (VS2_METHOD_NAME.equals(m.name)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Method not found: " + VS2_METHOD_NAME);

        AnnotationNode wrapAnn = null;
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode a : mn.visibleAnnotations) {
                if (WRAP_OP_ANN.equals(a.desc)) {
                    wrapAnn = a;
                    break;
                }
            }
        }
        if (wrapAnn == null) throw new IllegalStateException("@WrapOperation not found on " + VS2_METHOD_NAME);

        Object methodVal = getAnnValue(wrapAnn, "method");
        Object atVal = getAnnValue(wrapAnn, "at");
        AnnotationNode atAnn = (atVal instanceof List<?> l && !l.isEmpty() && l.get(0) instanceof AnnotationNode a) ? a : null;
        if (atAnn == null) throw new IllegalStateException("@At missing on " + VS2_METHOD_NAME);

        String curTargetMethod = (methodVal instanceof List<?> l && !l.isEmpty()) ? String.valueOf(l.get(0)) : "";
        String curAtTarget = String.valueOf(getAnnValue(atAnn, "target"));

        boolean alreadyPatched =
            VS2_NEW_DESC.equals(mn.desc) &&
            VS2_NEW_TARGET_METHOD.equals(curTargetMethod) &&
            VS2_NEW_AT_TARGET.equals(curAtTarget);
        if (alreadyPatched) return null;

        if (!VS2_OLD_DESC.equals(mn.desc)) {
            throw new IllegalStateException("Unexpected desc on " + VS2_METHOD_NAME + ": " + mn.desc);
        }
        if (!VS2_OLD_TARGET_METHOD.equals(curTargetMethod)) {
            throw new IllegalStateException("Unexpected @WrapOperation method: " + curTargetMethod);
        }
        if (!VS2_OLD_AT_TARGET.equals(curAtTarget)) {
            throw new IllegalStateException("Unexpected @At target: " + curAtTarget);
        }
        if (checkOnly) return new byte[0];

        mn.desc = VS2_NEW_DESC;
        mn.signature = VS2_NEW_SIG;
        setAnnValue(wrapAnn, "method", new ArrayList<>(List.of(VS2_NEW_TARGET_METHOD)));
        setAnnValue(atAnn, "target", VS2_NEW_AT_TARGET);

        InsnList insns = new InsnList();
        LabelNode lFallback = new LabelNode();

        insns.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        insns.add(new FieldInsnNode(
            Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection",
            "getRenderOrigin", "()Lnet/minecraft/core/BlockPos;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "org/valkyrienskies/mod/common/VSGameUtilsKt",
            "isBlockInShipyard", "(Lnet/minecraft/world/level/Level;III)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        insns.add(new InsnNode(Opcodes.FCONST_1));
        insns.add(new InsnNode(Opcodes.FRETURN));

        insns.add(lFallback);
        insns.add(new FrameNode(
            Opcodes.F_NEW,
            6,
            new Object[] {
                VS2_OWNER,
                "net/minecraft/client/renderer/chunk/SectionRenderDispatcher$RenderSection",
                Opcodes.LONG,
                Opcodes.LONG,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                "net/minecraft/client/multiplayer/ClientLevel"
            },
            0,
            new Object[0]
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 2));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 4));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
            "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        insns.add(new InsnNode(Opcodes.FRETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        if (mn.parameters != null && mn.parameters.size() == 3) {
            mn.parameters.add(2, new ParameterNode("fadeDuration", 0));
        }
        return writeAndVerify(cn);
    }

    private static byte[] patchIv(byte[] raw, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (IV_METHOD_NAME.equals(m.name) && IV_METHOD_DESC.equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Method not found: " + IV_METHOD_NAME + IV_METHOD_DESC);

        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if (":blocks/".equals(s)) {
                    oldHits++;
                    if (!checkOnly) ldc.cst = ":block/";
                } else if (":block/".equals(s)) {
                    newHits++;
                }
            }
        }
        if (oldHits == 0 && newHits == 1) return null;
        if (oldHits != 1) {
            throw new IllegalStateException("Expected 1 ':blocks/' literal in " + IV_METHOD_NAME + ", found old=" + oldHits + " new=" + newHits);
        }
        if (checkOnly) return new byte[0];
        return writeAndVerify(cn);
    }

    private static byte[] patchImmersiveWorker(byte[] raw, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("run".equals(m.name) && "()V".equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Method not found: run()V");

        boolean hasInterruptedHandler = false;
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if ("java/lang/InterruptedException".equals(tcb.type)) {
                    hasInterruptedHandler = true;
                    break;
                }
            }
        }
        if (hasInterruptedHandler) return null;
        if (checkOnly) return new byte[0];

        InsnList insns = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lIter = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchConc = new LabelNode();
        LabelNode lCatchEx = new LabelNode();
        LabelNode lSleep = new LabelNode();
        LabelNode lSleepEnd = new LabelNode();
        LabelNode lCatchInt = new LabelNode();
        LabelNode lExit = new LabelNode();

        insns.add(lLoop);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, WORKER_OWNER, "server", "L" + SERVER_OWNER + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_OWNER, "isRunning", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lExit));

        insns.add(lTryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, WORKER_OWNER, "scheduler", "L" + SCHED_OWNER + ";"));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, SCHED_OWNER, "knownLevels", "Ljava/util/Map;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));

        insns.add(lIter);
        insns.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { WORKER_OWNER, "java/util/Iterator" }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_OWNER));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, WORKER_OWNER, "scheduler", "L" + SCHED_OWNER + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCHED_OWNER, "tickLevel", "(L" + LEVEL_OWNER + ";)V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lIter));

        insns.add(lTryEnd);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 0, new Object[0]));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lSleep));

        insns.add(lCatchConc);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 1, new Object[] { "java/lang/RuntimeException" }));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lSleep));

        insns.add(lCatchEx);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 1, new Object[] { "java/lang/Exception" }));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, CONSTANTS_OWNER, "LOG", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Immersive Optimization worker tick error: {}"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Exception", "toString", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

        insns.add(lSleep);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 0, new Object[0]));
        insns.add(new LdcInsnNode(500L));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
        insns.add(lSleepEnd);
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lCatchInt);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 1, new Object[] { "java/lang/InterruptedException" }));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));

        insns.add(lExit);
        insns.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { WORKER_OWNER }, 0, new Object[0]));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, CONSTANTS_OWNER, "LOG", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Shutting down Immersive Optimization worker"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;)V", true));
        insns.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>(List.of(
            new TryCatchBlockNode(lTryStart, lTryEnd, lCatchConc, "java/util/ConcurrentModificationException"),
            new TryCatchBlockNode(lTryStart, lTryEnd, lCatchConc, "java/lang/ArrayIndexOutOfBoundsException"),
            new TryCatchBlockNode(lTryStart, lTryEnd, lCatchEx, "java/lang/Exception"),
            new TryCatchBlockNode(lSleep, lSleepEnd, lCatchInt, "java/lang/InterruptedException")
        ));
        mn.localVariables = null;
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        byte[] out = switch (target) {
            case "vs2" -> patchVs2(raw, checkOnly);
            case "iv" -> patchIv(raw, checkOnly);
            case "im" -> patchImmersiveWorker(raw, checkOnly);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        };
        if (out == null) {
            System.out.println("ALREADY_PATCHED");
            System.exit(0);
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH");
            System.exit(1);
        }
        Path outPath = Path.of(args[3]);
        Files.write(outPath, out);
        System.out.println("PATCHED " + out.length + " bytes");
        System.exit(0);
    }
}
"""


def compile_helper(tmp_dir: Path, asm_cp: str) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp_dir / "W6VehiclesCombatPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{asm_cp}{os.pathsep}{tmp_dir}"


def run_on_jar(
    java: str,
    cp: str,
    tmp_dir: Path,
    key: str,
    jar_path: Path,
    entry: str,
    check_only: bool,
) -> bool:
    """Return True if already patched (or successfully patched in --apply), False if unpatched in --check."""
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing target jar: {jar_path}")
    in_cls = tmp_dir / f"{key}.in.class"
    out_cls = tmp_dir / f"{key}.out.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        in_cls.write_bytes(zf.read(entry))
    mode = "check" if check_only else "apply"
    cmd = [java, "-cp", cp, "W6VehiclesCombatPatcher", key, mode, str(in_cls)]
    if not check_only:
        cmd.append(str(out_cls))
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    status = (proc.stdout or "").strip()
    if check_only:
        if proc.returncode == 0 and status == "ALREADY_PATCHED":
            print(f"[OK] {jar_path.name}: {entry} already patched")
            return True
        if proc.returncode == 1 and status == "NEEDS_PATCH":
            print(f"[NEEDS_PATCH] {jar_path.name}: {entry}")
            return False
        raise RuntimeError(f"Check failed on {jar_path.name}: rc={proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    if proc.returncode != 0:
        raise RuntimeError(f"Apply failed on {jar_path.name}: rc={proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    if status == "ALREADY_PATCHED":
        print(f"[SKIP] {jar_path.name}: {entry} already patched")
        return True
    rewrite_jar_atomic(jar_path, {entry: out_cls.read_bytes()})
    print(f"[PATCHED] {jar_path.name}: {entry} ({status})")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave-6 vehicles & optimization MC 26.4 patcher")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if all jars are patched, 1 otherwise")
    group.add_argument("--apply", action="store_true", help="Apply idempotent patches in-place atomically")
    parser.add_argument("mods_dir", type=Path, help="Directory containing the target mod jars")
    parser.add_argument("--asm-dir", type=str, default=None, help="Optional directory containing OW2 ASM 9 jars")
    args = parser.parse_args(argv)

    mods_dir = args.mods_dir
    if not mods_dir.is_dir():
        print(f"ERROR: mods_dir not found: {mods_dir}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    tmp_dir = Path(tempfile.mkdtemp(prefix="w6_vehicles_combat_"))
    try:
        java, cp = compile_helper(tmp_dir, asm_cp)
        items = (
            ("vs2", mods_dir / VS2_JAR, VS2_CLS),
            ("iv", mods_dir / IV_JAR, IV_CLS),
            ("im", mods_dir / IMMERSIVE_SUITE_JAR, IM_CLS),
        )
        all_ok = True
        for key, jar_path, entry in items:
            ok = run_on_jar(java, cp, tmp_dir, key, jar_path, entry, check_only=args.check)
            all_ok = all_ok and ok
        return 0 if all_ok else 1
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
