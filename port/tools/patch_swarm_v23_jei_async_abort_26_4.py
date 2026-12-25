#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for JEI-Suite-26.4.jar (MC 26.4).

Fixes `#3850` P0 disconnect/reload storm (29,155 ERRORs / 45 MB on `asus-rog` + `flyinguwu` NPE):
When a player disconnects or reloads while `JEI-AsyncStart` is running, `OalgoJeiAsyncStart`
previously kept running all remaining plugins on a disconnected client (`mc.level == null` /
`mc.player == null`), spamming `irons_spellbooks:arcane_anvil`, `enderio:alloy_smelting`,
`rftoolsutility:SyringeSlotDisplay`, and `AnvilHelper.getFakeAnvilMenu` NPEs.

Changes (5 classes, preserves `patch_swarm_v23_perf_jei_async_start_26_4.py` `--check rc=0`):
1. `mezz/jei/library/startup/OalgoJeiAsyncStart`:
   - Adds `public static volatile boolean CANCELLED;` and `public static volatile Minecraft ACTIVE_MC;`.
   - Adds `public static void cancel()` (sets `CANCELLED = true` and interrupts `ACTIVE_THREAD`).
   - Adds `public static boolean isAborted()` (true on `ACTIVE_THREAD` when `CANCELLED` or
     `ACTIVE_MC.level == null || ACTIVE_MC.player == null`).
   - Resets `CANCELLED = false; ACTIVE_MC = mc;` in `launch(...)`.
   - Short-circuits `invokePlugin(...)` immediately when `isAborted()`.
   - In `run()` (`mode == 0`): checks abort at entry, before `mc.execute(...)`, and in
     `catch (Throwable)`, calling `NeoForgeGuiPlugin.oalgo$discardPendingEvents()` and
     `starter.oalgo$markAsyncAborted()` instead of scheduling commit or logging disconnect errors.
2. `mezz/jei/library/load/PluginCaller`:
   - Short-circuits `callOnPlugins(...)` at entry (avoiding `PluginCallerTimer` thread creation)
     and breaks out of the plugin loop immediately when `OalgoJeiAsyncStart.isAborted()`.
3. `mezz/jei/library/startup/JeiStarter`:
   - Calls `OalgoJeiAsyncStart.cancel()` at entry to `stop()`.
   - Adds `public void oalgo$markAsyncAborted()` (clears `oalgo$asyncActive = false` and calls
     `NeoForgeGuiPlugin.oalgo$discardPendingEvents()`).
4. `mezz/jei/library/plugins/vanilla/anvil/AnvilHelper`:
   - `getFakeAnvilMenu()`: returns `null` instead of `Objects.requireNonNull(mc.player)` NPE.
   - `findLevelsCost(...)`: returns `-1` if `getFakeAnvilMenu()` returns `null`.
5. `mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker`:
   - `getAnvilRecipes(IVanillaRecipeFactory, IIngredientManager, ContextMap)`: returns `List.of()`
     if `AnvilHelper.getFakeAnvilMenu()` returns `null`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_v23_jei_async_abort_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_v23_jei_async_abort_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_v23_jei_async_abort_26_4.py --self-test <jar_or_dir>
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

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "JEI-Suite-26.4.jar"

TARGET_CLASSES = [
    "mezz/jei/library/startup/OalgoJeiAsyncStart.class",
    "mezz/jei/library/load/PluginCaller.class",
    "mezz/jei/library/startup/JeiStarter.class",
    "mezz/jei/library/plugins/vanilla/anvil/AnvilHelper.class",
    "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class JeiAsyncAbortPatcher {
    static final String OAS = "mezz/jei/library/startup/OalgoJeiAsyncStart";
    static final String PC = "mezz/jei/library/load/PluginCaller";
    static final String JS = "mezz/jei/library/startup/JeiStarter";
    static final String AH = "mezz/jei/library/plugins/vanilla/anvil/AnvilHelper";
    static final String ARM = "mezz/jei/library/plugins/vanilla/anvil/AnvilRecipeMaker";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String NFP = "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin";

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        int already = 0, changed = 0;

        for (String cls : new String[]{OAS, PC, JS, AH, ARM}) {
            Path p = dir.resolve(cls.replace('/', File.separatorChar) + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean done = switch (cls) {
                case OAS -> patchOalgoJeiAsyncStart(cn, checkOnly);
                case PC -> patchPluginCaller(cn, checkOnly);
                case JS -> patchJeiStarter(cn, checkOnly);
                case AH -> patchAnvilHelper(cn, checkOnly);
                case ARM -> patchAnvilRecipeMaker(cn, checkOnly);
                default -> throw new IllegalStateException(cls);
            };
            if (done) {
                already++;
            } else if (checkOnly) {
                changed++;
            } else {
                Files.write(p, emitAndVerify(cn));
                changed++;
            }
        }
        System.out.println("MODE=" + args[0] + " ALREADY=" + already + " CHANGED=" + changed);
        if (checkOnly && changed > 0) System.exit(1);
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassWriter sink = new ClassWriter(0);
        new ClassReader(bytes).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            try {
                analyzer.analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed for " + vn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    // 1. OalgoJeiAsyncStart
    static boolean patchOalgoJeiAsyncStart(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "isAborted")) return true;
        MethodNode invoke = findMethod(cn, "invokePlugin", "(Ljava/util/function/Consumer;Lmezz/jei/api/IModPlugin;)V");
        MethodNode launch = findMethod(cn, "launch",
            "(Lmezz/jei/library/startup/JeiStarter;JLnet/minecraft/client/Minecraft;Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/util/context/ContextMap;)V");
        MethodNode run = findMethod(cn, "run", "()V");
        if (invoke == null || launch == null || run == null) {
            System.err.println("MISSING_METHOD: " + OAS);
            System.exit(2);
        }
        if (checkOnly) return false;

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "CANCELLED", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "ACTIVE_MC", "L" + MC + ";", null, null));

        // public static void cancel()
        MethodNode cancel = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "cancel", "()V", null, null);
        InsnList ci = cancel.instructions;
        LabelNode cRet = new LabelNode();
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "CANCELLED", "Z"));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new JumpInsnNode(Opcodes.IFNULL, cRet));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
        ci.add(cRet);
        ci.add(fnew(new Object[]{"java/lang/Thread"}, new Object[]{}));
        ci.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cancel);

        // public static boolean isAborted()
        MethodNode isAb = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isAborted", "()Z", null, null);
        InsnList ai = isAb.instructions;
        LabelNode aFalse = new LabelNode(), aTrue = new LabelNode(), aCheckMc = new LabelNode();
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        ai.add(new JumpInsnNode(Opcodes.IF_ACMPNE, aFalse));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "CANCELLED", "Z"));
        ai.add(new JumpInsnNode(Opcodes.IFEQ, aCheckMc));
        ai.add(aTrue);
        ai.add(fnew(new Object[]{}, new Object[]{}));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new InsnNode(Opcodes.IRETURN));
        ai.add(aCheckMc);
        ai.add(fnew(new Object[]{}, new Object[]{}));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aTrue));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aTrue));
        ai.add(aFalse);
        ai.add(fnew(new Object[]{}, new Object[]{}));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(isAb);

        // private static boolean oalgo$isMcDisconnected(Minecraft)
        MethodNode disc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$isMcDisconnected", "(L" + MC + ";)Z", null, null);
        InsnList di = disc.instructions;
        LabelNode dTrue = new LabelNode();
        di.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "CANCELLED", "Z"));
        di.add(new JumpInsnNode(Opcodes.IFNE, dTrue));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new JumpInsnNode(Opcodes.IFNULL, dTrue));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        di.add(new JumpInsnNode(Opcodes.IFNULL, dTrue));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        di.add(new JumpInsnNode(Opcodes.IFNULL, dTrue));
        di.add(new InsnNode(Opcodes.ICONST_0));
        di.add(new InsnNode(Opcodes.IRETURN));
        di.add(dTrue);
        di.add(fnew(new Object[]{MC}, new Object[]{}));
        di.add(new InsnNode(Opcodes.ICONST_1));
        di.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(disc);

        // In launch(...): reset CANCELLED = false; ACTIVE_MC = mc; before creating/starting thread
        InsnList lPre = new InsnList();
        lPre.add(new InsnNode(Opcodes.ICONST_0));
        lPre.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "CANCELLED", "Z"));
        lPre.add(new VarInsnNode(Opcodes.ALOAD, 3)); // Minecraft mc (0=starter, 1..2=long gen, 3=mc)
        lPre.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        launch.instructions.insert(lPre);

        // In invokePlugin(Consumer, IModPlugin): if (isAborted()) return;
        InsnList invPre = new InsnList();
        LabelNode invGo = new LabelNode();
        invPre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAborted", "()Z", false));
        invPre.add(new JumpInsnNode(Opcodes.IFEQ, invGo));
        invPre.add(new InsnNode(Opcodes.RETURN));
        invPre.add(invGo);
        invPre.add(fnew(new Object[]{"java/util/function/Consumer", "mezz/jei/api/IModPlugin"}, new Object[]{}));
        invoke.instructions.insert(invPre);

        // Rewrite run() cleanly preserving exact mode 0/1/2 semantics + abort checks
        run.instructions.clear();
        run.tryCatchBlocks.clear();
        if (run.localVariables != null) run.localVariables.clear();
        InsnList ri = run.instructions;
        LabelNode rMode12 = new LabelNode(), rMode2 = new LabelNode();
        LabelNode rTryS = new LabelNode(), rTryE = new LabelNode(), rCatch = new LabelNode();
        LabelNode rProceed = new LabelNode(), rPreCommitOk = new LabelNode(), rCatchLog = new LabelNode();
        run.tryCatchBlocks.add(new TryCatchBlockNode(rTryS, rTryE, rCatch, "java/lang/Throwable"));

        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mode", "I"));
        ri.add(new JumpInsnNode(Opcodes.IFNE, rMode12));

        ri.add(rTryS);
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, rProceed));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAborted", "()V", false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rProceed);
        ri.add(fnew(new Object[]{OAS}, new Object[]{}));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "reg", "Lnet/minecraft/core/RegistryAccess;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "ctx", "Lnet/minecraft/util/context/ContextMap;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$runAsyncPrepare",
            "(L" + MC + ";Lnet/minecraft/client/multiplayer/ClientLevel;Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/util/context/ContextMap;)[Ljava/lang/Object;", false));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));

        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, rPreCommitOk));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAborted", "()V", false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rPreCommitOk);
        ri.add(fnew(new Object[]{OAS, "[Ljava/lang/Object;"}, new Object[]{}));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new TypeInsnNode(Opcodes.NEW, OAS));
        ri.add(new InsnNode(Opcodes.DUP));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OAS, "<init>", "(L" + JS + ";JL" + MC + ";[Ljava/lang/Object;)V", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));
        ri.add(rTryE);
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rCatch);
        ri.add(fnew(new Object[]{OAS}, new Object[]{"java/lang/Throwable"}));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, rCatchLog));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAborted", "()V", false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rCatchLog);
        ri.add(fnew(new Object[]{OAS, "java/lang/Throwable"}, new Object[]{}));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$onAsyncError", "(Ljava/lang/Throwable;)V", false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rMode12);
        ri.add(fnew(new Object[]{OAS}, new Object[]{}));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mode", "I"));
        ri.add(new InsnNode(Opcodes.ICONST_1));
        ri.add(new JumpInsnNode(Opcodes.IF_ICMPNE, rMode2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "result", "[Ljava/lang/Object;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$commitOnMain", "(JL" + MC + ";[Ljava/lang/Object;)V", false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rMode2);
        ri.add(fnew(new Object[]{OAS}, new Object[]{}));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "pluginConsumer", "Ljava/util/function/Consumer;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "plugin", "Lmezz/jei/api/IModPlugin;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        ri.add(new InsnNode(Opcodes.RETURN));
        return false;
    }

    // 2. PluginCaller#callOnPlugins: abort at entry & inside loop when OalgoJeiAsyncStart.isAborted()
    static boolean patchPluginCaller(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "callOnPlugins", "(Ljava/lang/String;Ljava/util/List;Ljava/util/function/Consumer;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + PC + "#callOnPlugins");
            System.exit(2);
        }
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals(OAS) && mi.name.equals("isAborted")) {
                return true;
            }
        }
        if (checkOnly) return false;

        // Entry guard (avoids creating PluginCallerTimer executor after disconnect)
        InsnList pre = new InsnList();
        LabelNode lGo = new LabelNode();
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAborted", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lGo));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lGo);
        pre.add(fnew(new Object[]{"java/lang/String", "java/util/List", "java/util/function/Consumer"}, new Object[]{}));
        mn.instructions.insert(pre);

        // Find loop exit target (from `IFEQ <exit>` after `Iterator.hasNext()`)
        LabelNode loopExit = null;
        AbstractInsnNode timerBeginOwner = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext")
                    && ins.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                loopExit = ji.label;
            } else if (loopExit != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("mezz/jei/library/load/PluginCallerTimer") && mi.name.equals("begin")) {
                // Walk backwards to `ALOAD 4` (timer)
                AbstractInsnNode cur = ins;
                while (cur != null) {
                    if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                        timerBeginOwner = vi;
                        break;
                    }
                    cur = cur.getPrevious();
                }
                break;
            }
        }
        if (loopExit == null || timerBeginOwner == null) {
            System.err.println("PATTERN_MISMATCH: " + PC + "#callOnPlugins loop");
            System.exit(2);
        }
        InsnList lp = new InsnList();
        LabelNode lCont = new LabelNode();
        lp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAborted", "()Z", false));
        lp.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        lp.add(new JumpInsnNode(Opcodes.GOTO, loopExit));
        lp.add(lCont);
        lp.add(fnew(new Object[]{
            "java/lang/String", "java/util/List", "java/util/function/Consumer",
            "com/google/common/base/Stopwatch", "mezz/jei/library/load/PluginCallerTimer",
            "java/util/Iterator", "mezz/jei/api/IModPlugin", "net/minecraft/resources/Identifier"
        }, new Object[]{}));
        mn.instructions.insertBefore(timerBeginOwner, lp);
        return false;
    }

    // 3. JeiStarter: call OalgoJeiAsyncStart.cancel() in stop() + add oalgo$markAsyncAborted()
    static boolean patchJeiStarter(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$markAsyncAborted")) return true;
        MethodNode stop = findMethod(cn, "stop", "()V");
        if (stop == null) {
            System.err.println("MISSING_METHOD: " + JS + "#stop");
            System.exit(2);
        }
        if (checkOnly) return false;

        stop.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "cancel", "()V", false));

        MethodNode ma = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$markAsyncAborted", "()V", null, null);
        InsnList il = ma.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, JS, "oalgo$asyncActive", "Z"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NFP, "oalgo$discardPendingEvents", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ma);
        return false;
    }

    // 4. AnvilHelper: null-safe getFakeAnvilMenu() and findLevelsCost()
    static boolean patchAnvilHelper(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$nullSafeAnvil")) return true;
        MethodNode get = findMethod(cn, "getFakeAnvilMenu", "()Lnet/minecraft/world/inventory/AnvilMenu;");
        MethodNode cost = findMethod(cn, "findLevelsCost",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)I");
        if (get == null || cost == null) {
            System.err.println("MISSING_METHOD: " + AH);
            System.exit(2);
        }
        if (checkOnly) return false;

        get.instructions.clear();
        if (get.localVariables != null) get.localVariables.clear();
        InsnList gi = get.instructions;
        LabelNode lRet = new LabelNode(), lOk = new LabelNode();
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, AH, "ANVIL_MENU", "Lnet/minecraft/world/inventory/AnvilMenu;"));
        gi.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        gi.add(new InsnNode(Opcodes.ACONST_NULL));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(lOk);
        gi.add(fnew(new Object[]{MC, "net/minecraft/client/player/LocalPlayer"}, new Object[]{}));
        gi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/entity/player/Inventory"));
        gi.add(new InsnNode(Opcodes.DUP));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/entity/EntityEquipment"));
        gi.add(new InsnNode(Opcodes.DUP));
        gi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/EntityEquipment", "<init>", "()V", false));
        gi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/player/Inventory",
            "<init>", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/entity/EntityEquipment;)V", false));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/inventory/AnvilMenu"));
        gi.add(new InsnNode(Opcodes.DUP));
        gi.add(new InsnNode(Opcodes.ICONST_0));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/inventory/AnvilMenu",
            "<init>", "(ILnet/minecraft/world/entity/player/Inventory;)V", false));
        gi.add(new FieldInsnNode(Opcodes.PUTSTATIC, AH, "ANVIL_MENU", "Lnet/minecraft/world/inventory/AnvilMenu;"));
        gi.add(lRet);
        gi.add(fnew(new Object[]{}, new Object[]{}));
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, AH, "ANVIL_MENU", "Lnet/minecraft/world/inventory/AnvilMenu;"));
        gi.add(new InsnNode(Opcodes.ARETURN));

        // Guard findLevelsCost against null menu
        AbstractInsnNode store2 = null;
        for (AbstractInsnNode ins = cost.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                store2 = ins;
                break;
            }
        }
        if (store2 == null) {
            System.err.println("PATTERN_MISMATCH: " + AH + "#findLevelsCost");
            System.exit(2);
        }
        InsnList guard = new InsnList();
        LabelNode lMenuOk = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lMenuOk));
        guard.add(new InsnNode(Opcodes.ICONST_M1));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lMenuOk);
        guard.add(fnew(new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/inventory/AnvilMenu"}, new Object[]{}));
        cost.instructions.insert(store2, guard);

        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$nullSafeAnvil", "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return false;
    }

    // 5. AnvilRecipeMaker: return List.of() if AnvilHelper.getFakeAnvilMenu() returns null
    static boolean patchAnvilRecipeMaker(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$nullSafeAnvil")) return true;
        MethodNode mn = findMethod(cn, "getAnvilRecipes",
            "(Lmezz/jei/api/recipe/vanilla/IVanillaRecipeFactory;Lmezz/jei/api/runtime/IIngredientManager;Lnet/minecraft/util/context/ContextMap;)Ljava/util/List;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + ARM + "#getAnvilRecipes");
            System.exit(2);
        }
        AbstractInsnNode store3 = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                store3 = ins;
                break;
            }
        }
        if (store3 == null) {
            System.err.println("PATTERN_MISMATCH: " + ARM + "#getAnvilRecipes");
            System.exit(2);
        }
        if (checkOnly) return false;

        InsnList guard = new InsnList();
        LabelNode lOk = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lOk);
        guard.add(fnew(new Object[]{
            "mezz/jei/api/recipe/vanilla/IVanillaRecipeFactory",
            "mezz/jei/api/runtime/IIngredientManager",
            "net/minecraft/util/context/ContextMap",
            "net/minecraft/world/inventory/AnvilMenu"
        }, new Object[]{}));
        mn.instructions.insert(store3, guard);

        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$nullSafeAnvil", "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return false;
    }
}
"""


def resolve_jar(arg: Path) -> Path:
    return arg / TARGET_JAR if arg.is_dir() else arg


def run_patcher(jar_path: Path, mode: str, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths(asm_dir))

    with tempfile.TemporaryDirectory(prefix="jei_abort_") as td:
        tmp = Path(td)
        cls_dir = tmp / "classes"
        cls_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"MISSING_ENTRY: {rel}", file=sys.stderr)
                    return 2
                dst = cls_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        src_file = tmp / "JeiAsyncAbortPatcher.java"
        src_file.write_text(JAVA_SRC, encoding="utf-8")
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        res = subprocess.run([javac, "-cp", asm_cp, "-d", str(bin_dir), str(src_file)],
                             capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return 2

        run = subprocess.run([java, "-cp", asm_cp + os.pathsep + str(bin_dir),
                              "JeiAsyncAbortPatcher", mode, str(cls_dir)],
                             capture_output=True, text=True)
        if run.stdout:
            print(run.stdout.strip())
        if run.stderr:
            print(run.stderr.strip(), file=sys.stderr)
        if run.returncode != 0:
            return run.returncode

        if mode == "apply":
            if "CHANGED=0" in run.stdout:
                return 0
            replacements = {rel: (cls_dir / rel).read_bytes() for rel in TARGET_CLASSES}
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name} SHA256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="jei_abort_st_") as td:
        tmp = Path(td)
        c1, c2, neg = tmp / "c1.jar", tmp / "c2.jar", tmp / "neg.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r1 = run_patcher(c1, "apply", asm_dir)
        h1 = sha256_file(c1)
        chk = run_patcher(c1, "check", asm_dir)
        r_idem = run_patcher(c1, "apply", asm_dir)
        h1_idem = sha256_file(c1)
        r2 = run_patcher(c2, "apply", asm_dir)
        h2 = sha256_file(c2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        r_neg = run_patcher(neg, "check", asm_dir)

        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()

        idem = (r1 == 0 and chk == 0 and r_idem == 0 and h1 == h1_idem)
        det = (r2 == 0 and h1 == h2)
        neg_ok = (r_neg == 2)
        print(f"SELF_TEST r1={r1} chk={chk} r_idem={r_idem} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} SHA256={h1}")
        return 0 if (idem and det and neg_ok and tz is None) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target")
    args = ap.parse_args()
    jar = resolve_jar(Path(args.target))
    if args.self_test:
        return self_test(jar, args.asm_dir)
    return run_patcher(jar, "check" if args.check else "apply", args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
