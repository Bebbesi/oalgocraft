#!/usr/bin/env python3
"""Wave 6 deterministic, idempotent OW2 ASM 9.x patcher (MC 26.4).

Confirmed defects fixed:

  1. VoiceChat-Suite-26.4.jar (com/sonicether/soundphysics/utils/LevelAccessUtils.class):
     - Fixes the repeating load/transition WARN (6x per session in client logs):
       `[Sound engine/WARN]: Can not return client level proxy, client level clone has not
       been cached. This might only occur once on load.`
     - Root cause: `Sound engine` plays early sounds on world join / dimension transition
       before `ClientPacketListenerMixin.handleLogin` (`@At("TAIL")`) calls `onLoadLevel`
       and populates `CachingClientLevel.cachedClone`.
     - Fix: replaces the unconditional `Loggers.warn(...)` in `getClientLevelProxy` with
       `oalgo$logMissingClone(ClientLevel)` (uses a `WeakReference<ClientLevel>` +
       `System.nanoTime()` 5-second grace window):
       * During transient load/unload (< 5s or `mc.player == null`): logs via `Loggers.logDebug`.
       * If the SAME `ClientLevel` remains uncached for >= 5s while `mc.player != null`:
         logs `Loggers.warn` ONCE so genuine caching failures are never hidden.
       * Steady-state fast path when cached: single volatile null read (`oalgo$clearIfCached`)
         with zero lock acquisition and zero allocations.
       * Preserves prior `SoundPhysics.evaluateEnvironment` null-proxy guard completely.

  2. journeymap-neoforge-26.4-6.0.12.jar (journeymap/client/render/map/MapRenderer.class):
     - Removes leftover debug `if (onScreen) System.out.print("");` inside
       `MapRenderer.isOnScreen(Rectangle2D$Double)`, which is called by 9 hot rendering
       classes (`MiniMap`, `BaseOverlayDrawStep`, `DrawImageStep`, `DrawMarkerStep`,
       `DrawPolygonStep`, `OverlayDrawStep`, `Renderer`, `ModOverlayLayer`, `MapRenderer`)
       and acquired `PrintStream`'s synchronized monitor lock on every visible element.

Audited clean (0 changes per zero-churn rule):
  - FTB-Suite-26.4.jar (1,299 classes: 0 verify/abstract/linkage/BSM defects, 0 live WARN/ERROR)
  - AntiqueAtlas-Suite-26.4.jar (211 classes: 0 verify/abstract/linkage/BSM defects, 0 live WARN/ERROR)
  - Jade-mc26.4-NeoForge-26.4.1.jar (480 classes: 0 verify/abstract/linkage/BSM defects; prior
    progress-clamp fix already applied and verified)
  - open-parties-and-claims-neoforge-26.4-0.34.1.jar (1,076 classes: 0 verify/abstract/linkage/BSM
    defects, 0 live WARN/ERROR)

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES`),
explicit `Opcodes.F_NEW` stack-map frames, `CheckClassAdapter`, and `BasicVerifier`.

Usage:
  py -B port/tools/patch_w6_ui_maps_social_26_4.py --check <jar_or_dir> [...]
  py -B port/tools/patch_w6_ui_maps_social_26_4.py --apply <jar_or_dir> [...]
  py -B port/tools/patch_w6_ui_maps_social_26_4.py --self-test <jar_or_dir> [...]
Exit code: 0 ok/applied, 1 pending (--check), 2 error.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGETS = {
    "VoiceChat-Suite-26.4.jar": "com/sonicether/soundphysics/utils/LevelAccessUtils.class",
    "journeymap-neoforge-26.4-6.0.12.jar": "journeymap/client/render/map/MapRenderer.class",
}

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchW6UiMapsSocial {
    static final String LAU = "com/sonicether/soundphysics/utils/LevelAccessUtils";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    static final String LOGGERS = "com/sonicether/soundphysics/Loggers";
    static final String WEAK_REF = "java/lang/ref/WeakReference";
    static final String WARN_MSG =
        "Can not return client level proxy, client level clone has not been cached. This might only occur once on load.";
    static final String DEBUG_MSG =
        "Can not return client level proxy, client level clone has not been cached yet (load/transition).";
    static final String F_LEVEL = "oalgo$nullSinceLevel";
    static final String F_NANOS = "oalgo$nullSinceNanos";
    static final String F_WARNED = "oalgo$nullWarned";
    static final String M_LOG = "oalgo$logMissingClone";
    static final String M_LOG_DESC = "(L" + CLIENT_LEVEL + ";)V";
    static final String M_CLEAR = "oalgo$clearIfCached";
    static final String M_CLEAR_LOCKED = "oalgo$clearLocked";
    static final long GRACE_NANOS = 5_000_000_000L;

    static final String MAP_RENDERER = "journeymap/client/render/map/MapRenderer";
    static final String IS_ON_SCREEN_DESC = "(Ljava/awt/geom/Rectangle2D$Double;)Z";
    static final String RECT2D_DOUBLE = "java/awt/geom/Rectangle2D$Double";
    static final String RECT2D = "java/awt/geom/Rectangle2D";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Usage: PatchW6UiMapsSocial <vc|jm> <check|apply> <classFile>");
        }
        String target = args[0];
        String mode = args[1];
        Path path = Path.of(args[2]);
        byte[] input = Files.readAllBytes(path);

        boolean patched;
        if ("vc".equals(target)) {
            patched = isVcPatched(input);
        } else if ("jm".equals(target)) {
            patched = isJmPatched(input);
        } else {
            throw new IllegalArgumentException("Unknown target: " + target);
        }

        if ("check".equals(mode)) {
            System.out.println("CHECK " + target + "=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] output;
        if (patched) {
            output = input;
        } else if ("vc".equals(target)) {
            output = patchVc(input);
        } else {
            output = patchJm(input);
        }
        verifyClass(output);
        boolean post = "vc".equals(target) ? isVcPatched(output) : isJmPatched(output);
        if (!post) {
            throw new IllegalStateException("Post-patch verification check failed for " + target);
        }
        Files.write(path, output);
        System.out.println("APPLIED target=" + target + " changed=" + (!patched) + " fail=0");
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    static boolean isVcPatched(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!hasField(cn, F_LEVEL, "L" + WEAK_REF + ";")
            || !hasField(cn, F_NANOS, "J")
            || !hasField(cn, F_WARNED, "Z")) {
            return false;
        }
        if (findMethod(cn, M_LOG, M_LOG_DESC) == null
            || findMethod(cn, M_CLEAR, "()V") == null
            || findMethod(cn, M_CLEAR_LOCKED, "()V") == null) {
            return false;
        }
        MethodNode getProxy = findMethod(
            cn,
            "getClientLevelProxy",
            "(L" + MINECRAFT + ";)Lcom/sonicether/soundphysics/world/ClientLevelProxy;");
        if (getProxy == null) return false;
        boolean callsLog = false;
        boolean callsClear = false;
        for (AbstractInsnNode n = getProxy.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LAU.equals(mi.owner)) {
                if (M_LOG.equals(mi.name) && M_LOG_DESC.equals(mi.desc)) callsLog = true;
                if (M_CLEAR.equals(mi.name) && "()V".equals(mi.desc)) callsClear = true;
            }
        }
        MethodNode unload = findMethod(cn, "onUnloadLevel", "(L" + CLIENT_LEVEL + ";)V");
        if (unload == null) return false;
        boolean unloadClears = false;
        for (AbstractInsnNode n = unload.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && LAU.equals(mi.owner)
                && M_CLEAR.equals(mi.name) && "()V".equals(mi.desc)) {
                unloadClears = true;
            }
        }
        return callsLog && callsClear && unloadClears;
    }

    static MethodNode buildClearLocked() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC | Opcodes.ACC_SYNCHRONIZED,
            M_CLEAR_LOCKED, "()V", null, null);
        InsnList il = mn.instructions;
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_LEVEL, "L" + WEAK_REF + ";"));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_NANOS, "J"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_WARNED, "Z"));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 2;
        mn.maxLocals = 0;
        return mn;
    }

    static MethodNode buildClearIfCached() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_CLEAR, "()V", null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LAU, F_LEVEL, "L" + WEAK_REF + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LAU, M_CLEAR_LOCKED, "()V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 1;
        mn.maxLocals = 0;
        return mn;
    }

    static MethodNode buildLogMissingClone() {
        // private static synchronized synthetic void oalgo$logMissingClone(ClientLevel level)
        // locals: 0=ClientLevel level, 1=WeakReference ref, 2=ClientLevel prev, 3..4=long now
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC | Opcodes.ACC_SYNCHRONIZED,
            M_LOG, M_LOG_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode lRefNull = new LabelNode();
        LabelNode lHavePrev = new LabelNode();
        LabelNode lSameLevel = new LabelNode();
        LabelNode lDebugReturn = new LabelNode();

        // WeakReference ref = oalgo$nullSinceLevel;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LAU, F_LEVEL, "L" + WEAK_REF + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // ClientLevel prev = ref != null ? (ClientLevel) ref.get() : null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRefNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WEAK_REF, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CLIENT_LEVEL));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHavePrev));

        il.add(lRefNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CLIENT_LEVEL, WEAK_REF}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));

        il.add(lHavePrev);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CLIENT_LEVEL, WEAK_REF}, 1, new Object[]{CLIENT_LEVEL}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // long now = System.nanoTime();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));

        // if (prev != level) { reset; logDebug; return; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSameLevel));
        il.add(new TypeInsnNode(Opcodes.NEW, WEAK_REF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WEAK_REF, "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_LEVEL, "L" + WEAK_REF + ";"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_NANOS, "J"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_WARNED, "Z"));
        il.add(new LdcInsnNode(DEBUG_MSG));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOGGERS, "logDebug", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // if (!oalgo$nullWarned && Minecraft.getInstance().player != null && (now - oalgo$nullSinceNanos) >= GRACE_NANOS)
        il.add(lSameLevel);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{CLIENT_LEVEL, WEAK_REF, CLIENT_LEVEL, Opcodes.LONG},
            0,
            new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LAU, F_WARNED, "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDebugReturn));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "player", "L" + LOCAL_PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDebugReturn));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LAU, F_NANOS, "J"));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new LdcInsnNode(GRACE_NANOS));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLT, lDebugReturn));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LAU, F_WARNED, "Z"));
        il.add(new LdcInsnNode(WARN_MSG));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOGGERS, "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lDebugReturn);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{CLIENT_LEVEL, WEAK_REF, CLIENT_LEVEL, Opcodes.LONG},
            0,
            new Object[0]));
        il.add(new LdcInsnNode(DEBUG_MSG));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOGGERS, "logDebug", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.maxStack = 4;
        mn.maxLocals = 5;
        return mn;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (n = n.getPrevious(); n != null && n.getOpcode() < 0; n = n.getPrevious()) {}
        return n;
    }

    static byte[] patchVc(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);

        int fAcc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        if (!hasField(cn, F_LEVEL, "L" + WEAK_REF + ";")) {
            cn.fields.add(new FieldNode(fAcc, F_LEVEL, "L" + WEAK_REF + ";", null, null));
        }
        if (!hasField(cn, F_NANOS, "J")) {
            cn.fields.add(new FieldNode(fAcc, F_NANOS, "J", null, null));
        }
        if (!hasField(cn, F_WARNED, "Z")) {
            cn.fields.add(new FieldNode(fAcc, F_WARNED, "Z", null, null));
        }
        if (findMethod(cn, M_CLEAR_LOCKED, "()V") == null) cn.methods.add(buildClearLocked());
        if (findMethod(cn, M_CLEAR, "()V") == null) cn.methods.add(buildClearIfCached());
        if (findMethod(cn, M_LOG, M_LOG_DESC) == null) cn.methods.add(buildLogMissingClone());

        MethodNode getProxy = findMethod(
            cn,
            "getClientLevelProxy",
            "(L" + MINECRAFT + ";)Lcom/sonicether/soundphysics/world/ClientLevelProxy;");
        if (getProxy == null) {
            throw new IllegalStateException("getClientLevelProxy not found in " + LAU);
        }

        // Replace `ldc WARN_MSG; iconst_0; anewarray Object; invokestatic Loggers.warn`
        boolean replacedWarn = false;
        for (AbstractInsnNode n = getProxy.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && LOGGERS.equals(mi.owner)
                && "warn".equals(mi.name)
                && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)) {
                AbstractInsnNode iArr = prevReal(mi);
                AbstractInsnNode iZero = iArr != null ? prevReal(iArr) : null;
                AbstractInsnNode iLdc = iZero != null ? prevReal(iZero) : null;
                if (iLdc instanceof LdcInsnNode ldc && WARN_MSG.equals(ldc.cst)
                    && iZero.getOpcode() == Opcodes.ICONST_0
                    && iArr instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LAU, M_LOG, M_LOG_DESC, false));
                    getProxy.instructions.insertBefore(iLdc, rep);
                    getProxy.instructions.remove(iLdc);
                    getProxy.instructions.remove(iZero);
                    getProxy.instructions.remove(iArr);
                    getProxy.instructions.remove(mi);
                    replacedWarn = true;
                    break;
                }
            }
        }
        if (!replacedWarn) {
            throw new IllegalStateException("Expected WARN_MSG Loggers.warn sequence not found in getClientLevelProxy");
        }

        // Clear tracking on successful clone return (`aload_3; areturn` at end, no new branches/frames)
        boolean clearedOnReturn = false;
        for (AbstractInsnNode n = getProxy.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                    getProxy.instructions.insertBefore(
                        p, new MethodInsnNode(Opcodes.INVOKESTATIC, LAU, M_CLEAR, "()V", false));
                    clearedOnReturn = true;
                    break;
                }
            }
        }
        if (!clearedOnReturn) {
            throw new IllegalStateException("Expected `aload_3; areturn` not found in getClientLevelProxy");
        }

        // Clear tracking in onUnloadLevel before RETURN
        MethodNode unload = findMethod(cn, "onUnloadLevel", "(L" + CLIENT_LEVEL + ";)V");
        if (unload == null) {
            throw new IllegalStateException("onUnloadLevel not found in " + LAU);
        }
        boolean clearedOnUnload = false;
        for (AbstractInsnNode n = unload.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                unload.instructions.insertBefore(
                    n, new MethodInsnNode(Opcodes.INVOKESTATIC, LAU, M_CLEAR, "()V", false));
                clearedOnUnload = true;
                break;
            }
        }
        if (!clearedOnUnload) {
            throw new IllegalStateException("RETURN not found in onUnloadLevel");
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static boolean isJmPatched(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "isOnScreen", IS_ON_SCREEN_DESC);
        if (mn == null) return false;
        boolean hasIntersects = false;
        boolean hasSysOut = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "java/lang/System".equals(fi.owner) && "out".equals(fi.name)) {
                hasSysOut = true;
            }
            if (n instanceof MethodInsnNode mi && RECT2D_DOUBLE.equals(mi.owner)
                && "intersects".equals(mi.name) && ("(L" + RECT2D + ";)Z").equals(mi.desc)) {
                hasIntersects = true;
            }
        }
        return hasIntersects && !hasSysOut;
    }

    static byte[] patchJm(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "isOnScreen", IS_ON_SCREEN_DESC);
        if (mn == null) {
            throw new IllegalStateException("isOnScreen" + IS_ON_SCREEN_DESC + " not found in " + MAP_RENDERER);
        }
        // Confirm exact original shape: getfield screenBounds, intersects, System.out.print("")
        boolean sawSysOut = false;
        boolean sawIntersects = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "java/lang/System".equals(fi.owner) && "out".equals(fi.name)) {
                sawSysOut = true;
            }
            if (n instanceof MethodInsnNode mi && RECT2D_DOUBLE.equals(mi.owner)
                && "intersects".equals(mi.name) && ("(L" + RECT2D + ";)Z").equals(mi.desc)) {
                sawIntersects = true;
            }
        }
        if (!sawSysOut || !sawIntersects) {
            throw new IllegalStateException("Unexpected bytecode in MapRenderer.isOnScreen(Rectangle2D$Double)");
        }

        mn.instructions.clear();
        mn.tryCatchBlocks = new ArrayList<>();
        if (mn.localVariables != null) {
            mn.localVariables.removeIf(lv -> lv.index >= 2);
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MAP_RENDERER, "screenBounds", "L" + RECT2D_DOUBLE + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECT2D_DOUBLE, "intersects", "(L" + RECT2D + ";)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static void verifyClass(byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        // 1. Structural & StackMapFrame validation via CheckClassAdapter visitor
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), ClassReader.EXPAND_FRAMES);
        // 2. CheckClassAdapter.verify (ignore only ClassNotFoundException / TypeNotPresentException for MC classes)
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        String report = sw.toString().trim();
        if (!report.isEmpty()) {
            String[] sections = report.split("(?=^Error in )", java.util.regex.Pattern.MULTILINE);
            StringBuilder realErrors = new StringBuilder();
            for (String sec : sections) {
                String t = sec.trim();
                if (t.isEmpty()) continue;
                boolean onlyMissingClass = t.contains("TypeNotPresentException")
                    && !t.contains("Expected stack map frame")
                    && !t.contains("Incompatible stack")
                    && !t.contains("Illegal target")
                    && !t.contains("Cannot pop operand")
                    && !t.contains("Insufficient maximum stack")
                    && !t.contains("Insufficient maximum locals");
                if (!onlyMissingClass) {
                    // CheckClassAdapter prints method dumps after errors only when errors exist; ignore clean dumps
                    if (t.contains("Error ") || t.contains("Exception") || t.contains("VerifyError")) {
                        realErrors.append(t).append("\n");
                    }
                }
            }
            if (realErrors.length() > 0) {
                throw new IllegalStateException("CheckClassAdapter reported errors:\n" + realErrors);
            }
        }
        // 3. Full BasicVerifier pass (type/stack/frame correctness without class loading)
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e);
            }
        }
    }
}
"""

JAVA_SELFTEST_SOURCE = r"""
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

public final class SelfTestW6UiMapsSocial {
    static final class ByteLoader extends ClassLoader {
        private final Map<String, byte[]> defs;
        ByteLoader(ClassLoader parent, Map<String, byte[]> defs) {
            super(parent);
            this.defs = defs;
        }
        @Override
        protected Class<?> findClass(String name) throws ClassNotFoundException {
            byte[] data = defs.get(name);
            if (data != null) return defineClass(name, data, 0, data.length);
            return super.findClass(name);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("vc".equals(mode)) {
            testVc(Path.of(args[1]), Path.of(args[2]));
        } else {
            throw new IllegalArgumentException(mode);
        }
    }

    static void testVc(Path lauClass, Path stubDir) throws Exception {
        Map<String, byte[]> defs = new java.util.HashMap<>();
        defs.put("com.sonicether.soundphysics.utils.LevelAccessUtils", Files.readAllBytes(lauClass));
        for (String rel : new String[]{
            "com/sonicether/soundphysics/Loggers",
            "com/sonicether/soundphysics/profiling/TaskProfiler",
            "com/sonicether/soundphysics/profiling/TaskProfiler$TaskProfilerHandle",
            "com/sonicether/soundphysics/world/ClientLevelProxy",
            "com/sonicether/soundphysics/world/ClonedClientLevel",
            "com/sonicether/soundphysics/world/CachingClientLevel",
            "com/sonicether/soundphysics/world/UnsafeClientLevel",
            "com/sonicether/soundphysics/SoundPhysicsMod",
            "com/sonicether/soundphysics/config/SoundPhysicsConfig",
            "com/sonicether/soundphysics/utils/SoundRateManager",
            "de/maxhenkel/sound_physics_remastered/configbuilder/entry/ConfigEntry",
            "net/minecraft/client/Minecraft",
            "net/minecraft/client/multiplayer/ClientLevel",
            "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/core/Vec3i",
            "net/minecraft/core/Position",
            "net/minecraft/core/BlockPos",
        }) {
            defs.put(rel.replace('/', '.'), Files.readAllBytes(stubDir.resolve(rel + ".class")));
        }
        ByteLoader cl = new ByteLoader(SelfTestW6UiMapsSocial.class.getClassLoader(), defs);
        Class<?> lau = cl.loadClass("com.sonicether.soundphysics.utils.LevelAccessUtils");
        Class<?> loggers = cl.loadClass("com.sonicether.soundphysics.Loggers");
        Class<?> mcCls = cl.loadClass("net.minecraft.client.Minecraft");
        Class<?> lvlCls = cl.loadClass("net.minecraft.client.multiplayer.ClientLevel");
        Class<?> playerCls = cl.loadClass("net.minecraft.client.player.LocalPlayer");

        Method logMissing = lau.getDeclaredMethod("oalgo$logMissingClone", lvlCls);
        logMissing.setAccessible(true);
        Method clearCached = lau.getDeclaredMethod("oalgo$clearIfCached");
        clearCached.setAccessible(true);
        Field fNanos = lau.getDeclaredField("oalgo$nullSinceNanos");
        fNanos.setAccessible(true);
        Field fWarns = loggers.getField("warns");
        Field fDebugs = loggers.getField("debugs");
        Object mc = mcCls.getMethod("getInstance").invoke(null);
        Field fPlayer = mcCls.getField("player");

        Object lvl1 = lvlCls.getDeclaredConstructor().newInstance();
        Object lvl2 = lvlCls.getDeclaredConstructor().newInstance();
        Object player = playerCls.getDeclaredConstructor().newInstance();

        // 1. Initial null logs debug, not warn
        logMissing.invoke(null, lvl1);
        if (fWarns.getInt(null) != 0 || fDebugs.getInt(null) != 1) throw new AssertionError("case1");

        // 2. Backdate >5s with player == null -> still debug, not warn
        fPlayer.set(mc, null);
        fNanos.setLong(null, System.nanoTime() - 6_000_000_000L);
        logMissing.invoke(null, lvl1);
        if (fWarns.getInt(null) != 0 || fDebugs.getInt(null) != 2) throw new AssertionError("case2");

        // 3. Same level >5s with player != null -> WARN once
        fPlayer.set(mc, player);
        logMissing.invoke(null, lvl1);
        if (fWarns.getInt(null) != 1 || fDebugs.getInt(null) != 2) throw new AssertionError("case3");

        // 4. Subsequent call on same level -> debug only (no spam)
        logMissing.invoke(null, lvl1);
        if (fWarns.getInt(null) != 1 || fDebugs.getInt(null) != 3) throw new AssertionError("case4");

        // 5. New level resets grace window
        logMissing.invoke(null, lvl2);
        if (fWarns.getInt(null) != 1 || fDebugs.getInt(null) != 4) throw new AssertionError("case5");

        // 6. clearIfCached resets state so >5s on lvl2 warns again once
        clearCached.invoke(null);
        logMissing.invoke(null, lvl2);
        fNanos.setLong(null, System.nanoTime() - 6_000_000_000L);
        logMissing.invoke(null, lvl2);
        if (fWarns.getInt(null) != 2) throw new AssertionError("case6");

        System.out.println("SELFTEST_VC_OK checks=6 warns=" + fWarns.getInt(null) + " debugs=" + fDebugs.getInt(null));
    }
}
"""

VC_STUBS = {
    "com/sonicether/soundphysics/Loggers.java": (
        "package com.sonicether.soundphysics;\n"
        "public class Loggers {\n"
        "  public static int warns, debugs;\n"
        "  public static void warn(String s, Object... a) { warns++; }\n"
        "  public static void logDebug(String s, Object... a) { debugs++; }\n"
        "  public static void logProfiling(String s, Object... a) {}\n"
        "}\n"
    ),
    "com/sonicether/soundphysics/profiling/TaskProfiler.java": (
        "package com.sonicether.soundphysics.profiling;\n"
        "public class TaskProfiler {\n"
        "  public static class TaskProfilerHandle { public void finish(){} public double getDuration(){return 0;} }\n"
        "  public TaskProfiler(String s) {}\n"
        "  public TaskProfilerHandle profile() { return new TaskProfilerHandle(); }\n"
        "  public void onTally(Runnable r) {}\n"
        "}\n"
    ),
    "com/sonicether/soundphysics/world/ClientLevelProxy.java": (
        "package com.sonicether.soundphysics.world;\npublic interface ClientLevelProxy {}\n"
    ),
    "com/sonicether/soundphysics/world/ClonedClientLevel.java": (
        "package com.sonicether.soundphysics.world;\npublic class ClonedClientLevel implements ClientLevelProxy {}\n"
    ),
    "com/sonicether/soundphysics/world/CachingClientLevel.java": (
        "package com.sonicether.soundphysics.world;\n"
        "public interface CachingClientLevel {\n"
        "  ClonedClientLevel sound_physics_remastered$getCachedClone();\n"
        "  void sound_physics_remastered$setCachedClone(ClonedClientLevel c);\n"
        "}\n"
    ),
    "com/sonicether/soundphysics/world/UnsafeClientLevel.java": (
        "package com.sonicether.soundphysics.world;\n"
        "public class UnsafeClientLevel implements ClientLevelProxy {}\n"
    ),
    "de/maxhenkel/sound_physics_remastered/configbuilder/entry/ConfigEntry.java": (
        "package de.maxhenkel.sound_physics_remastered.configbuilder.entry;\n"
        "public interface ConfigEntry<T> { T get(); }\n"
    ),
    "com/sonicether/soundphysics/config/SoundPhysicsConfig.java": (
        "package com.sonicether.soundphysics.config;\n"
        "import de.maxhenkel.sound_physics_remastered.configbuilder.entry.ConfigEntry;\n"
        "public class SoundPhysicsConfig { public ConfigEntry<Boolean> unsafeLevelAccess = () -> false; }\n"
    ),
    "com/sonicether/soundphysics/SoundPhysicsMod.java": (
        "package com.sonicether.soundphysics;\n"
        "import com.sonicether.soundphysics.config.SoundPhysicsConfig;\n"
        "public class SoundPhysicsMod { public static SoundPhysicsConfig CONFIG = new SoundPhysicsConfig(); }\n"
    ),
    "com/sonicether/soundphysics/utils/SoundRateManager.java": (
        "package com.sonicether.soundphysics.utils;\n"
        "import net.minecraft.client.multiplayer.ClientLevel;\n"
        "public class SoundRateManager { public static void onUnloadLevel(ClientLevel l) {} }\n"
    ),
    "net/minecraft/client/player/LocalPlayer.java": (
        "package net.minecraft.client.player;\npublic class LocalPlayer {}\n"
    ),
    "net/minecraft/client/multiplayer/ClientLevel.java": (
        "package net.minecraft.client.multiplayer;\npublic class ClientLevel {}\n"
    ),
    "net/minecraft/core/Vec3i.java": (
        "package net.minecraft.core;\npublic class Vec3i {}\n"
    ),
    "net/minecraft/core/Position.java": (
        "package net.minecraft.core;\npublic interface Position {}\n"
    ),
    "net/minecraft/core/BlockPos.java": (
        "package net.minecraft.core;\npublic class BlockPos extends Vec3i {}\n"
    ),
    "net/minecraft/client/Minecraft.java": (
        "package net.minecraft.client;\n"
        "import net.minecraft.client.multiplayer.ClientLevel;\n"
        "import net.minecraft.client.player.LocalPlayer;\n"
        "public class Minecraft {\n"
        "  private static final Minecraft INST = new Minecraft();\n"
        "  public ClientLevel level;\n"
        "  public LocalPlayer player;\n"
        "  public static Minecraft getInstance() { return INST; }\n"
        "}\n"
    ),
}


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    kept: list[str] = []
    for idx, sec in enumerate(text.split("\n\n")):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not any(
                ln.upper().startswith(p)
                for p in (
                    "SHA-256-DIGEST",
                    "SHA256-DIGEST",
                    "SHA-1-DIGEST",
                    "SHA1-DIGEST",
                    "MD5-DIGEST",
                )
            )
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        elif any(ln.strip() and not ln.startswith("Name:") for ln in lines):
            kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            has_sigs = any(is_signature_entry(info.filename) for info in zin.infolist())
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                    seen.add(name)
                    if name in updates:
                        data = updates[name]
                    else:
                        data = zin.read(name)
                        if has_sigs and name == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
                    out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.internal_attr = info.internal_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.extra = info.extra
                    if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _write_cp_argfile(path: Path, cp: str) -> Path:
    escaped = cp.replace("\\", "\\\\")
    path.write_text(f'-cp "{escaped}"\n', encoding="utf-8", newline="\n")
    return path


def _run_tool(jar_path: Path, key: str, entry: str, mode: str, asm_dir: str | None) -> tuple[int, dict[str, bytes], str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_w6_ui_maps_") as td:
        tdir = Path(td)
        src_dir = tdir / "src"
        tool_dir = tdir / "tool"
        src_dir.mkdir()
        tool_dir.mkdir()

        java_src = src_dir / "PatchW6UiMapsSocial.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        compile_af = _write_cp_argfile(tdir / "compile_cp.txt", asm_cp)
        rc_c = subprocess.run(
            [javac, f"@{compile_af}", "-d", str(tool_dir), str(java_src)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            if entry not in zf.namelist():
                raise RuntimeError(f"Missing {entry} in {jar_path.name}")
            class_file = tdir / Path(entry).name
            class_file.write_bytes(zf.read(entry))

        run_af = _write_cp_argfile(tdir / "run_cp.txt", str(tool_dir) + os.pathsep + asm_cp)
        rc_r = subprocess.run(
            [java, f"@{run_af}", "PatchW6UiMapsSocial", key, mode, str(class_file)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        out = (rc_r.stdout + rc_r.stderr).strip()
        if mode == "check":
            return rc_r.returncode, {}, out
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed for {jar_path.name}:\n{out}")
        return 0, {entry: class_file.read_bytes()}, out


def _run_selftest_vc(class_bytes: bytes) -> str:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="oalgo_w6_vc_st_") as td:
        tdir = Path(td)
        src = tdir / "src"
        out = tdir / "out"
        src.mkdir()
        out.mkdir()
        java_files = []
        for rel, code in VC_STUBS.items():
            fp = src / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(code, encoding="utf-8", newline="\n")
            java_files.append(str(fp))
        st_file = src / "SelfTestW6UiMapsSocial.java"
        st_file.write_text(JAVA_SELFTEST_SOURCE, encoding="utf-8", newline="\n")
        java_files.append(str(st_file))

        rc_c = subprocess.run(
            [javac, "-d", str(out), *java_files],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if rc_c.returncode != 0:
            raise RuntimeError(f"selftest javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")
        lau_file = tdir / "LevelAccessUtils.class"
        lau_file.write_bytes(class_bytes)
        rc_r = subprocess.run(
            [java, "-cp", str(out), "SelfTestW6UiMapsSocial", "vc", str(lau_file), str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        msg = (rc_r.stdout + rc_r.stderr).strip()
        if rc_r.returncode != 0:
            raise RuntimeError(f"vc selftest failed:\n{msg}")
        return msg


def _collect_targets(paths: list[str]) -> list[tuple[Path, str, str]]:
    found: list[tuple[Path, str, str]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for jn, entry in TARGETS.items():
                cand = p / jn
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append((cand, "vc" if "VoiceChat" in jn else "jm", entry))
        elif p.is_file() and p.name in TARGETS and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append((p, "vc" if "VoiceChat" in p.name else "jm", TARGETS[p.name]))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wave 6 patcher for VoiceChat-Suite LevelAccessUtils WARN and JourneyMap MapRenderer stdout lock."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if any pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    mode.add_argument("--self-test", action="store_true", help="Copy-only apply, idempotency, and runtime tests")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target jar path(s)")
    args = parser.parse_args(argv)

    targets = _collect_targets(args.paths)
    if not targets:
        print(f"[w6-ui-maps-social] ERROR: no target jars found in {args.paths}", file=sys.stderr)
        return 2

    pending = 0
    try:
        for jar, key, entry in targets:
            if args.self_test:
                with tempfile.TemporaryDirectory(prefix="oalgo_w6_st_copy_") as td:
                    work = Path(td) / jar.name
                    shutil.copy2(jar, work)
                    rc0, _, m0 = _run_tool(work, key, entry, "check", args.asm_dir)
                    _, upd1, m1 = _run_tool(work, key, entry, "apply", args.asm_dir)
                    rewrite_jar(work, upd1)
                    sha1 = sha256_file(work)
                    rc1, _, mpost = _run_tool(work, key, entry, "check", args.asm_dir)
                    if rc1 != 0:
                        raise RuntimeError(f"post-apply check failed for {jar.name}: {mpost}")
                    _, upd2, m2 = _run_tool(work, key, entry, "apply", args.asm_dir)
                    if "changed=false" not in m2:
                        raise RuntimeError(f"idempotency failed for {jar.name}: {m2}")
                    rewrite_jar(work, upd2)
                    sha2 = sha256_file(work)
                    if sha1 != sha2:
                        raise RuntimeError(f"idempotency SHA mismatch for {jar.name}: {sha1} != {sha2}")
                    verify_zip_integrity(work)
                    extra = ""
                    if key == "vc":
                        with zipfile.ZipFile(work, "r") as zf:
                            extra = " " + _run_selftest_vc(zf.read(entry))
                    print(
                        f"[w6-ui-maps-social] SELF-TEST PASS {jar.name}: "
                        f"init_rc={rc0} ({m0}) apply1=({m1}) apply2=({m2}) "
                        f"post=({mpost}){extra} sha256={sha2}"
                    )
                continue

            rc, _, detail = _run_tool(jar, key, entry, "check", args.asm_dir)
            if args.check:
                status = "OK" if rc == 0 else "PENDING"
                print(f"[w6-ui-maps-social] CHECK {status}: {jar.name} ({detail})")
                if rc != 0:
                    pending += 1
                continue
            if rc == 0:
                print(f"[w6-ui-maps-social] UP-TO-DATE: {jar.name} ({detail})")
                continue
            _, updates, msg = _run_tool(jar, key, entry, "apply", args.asm_dir)
            rewrite_jar(jar, updates)
            rc_after, _, detail_after = _run_tool(jar, key, entry, "check", args.asm_dir)
            if rc_after != 0:
                raise RuntimeError(f"post-apply check failed for {jar.name}: {detail_after}")
            print(f"[w6-ui-maps-social] APPLIED: {jar.name} ({msg}; {detail_after})")
    except Exception as exc:
        print(f"[w6-ui-maps-social] ERROR: {exc}", file=sys.stderr)
        return 2

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
