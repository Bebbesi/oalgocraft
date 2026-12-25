#!/usr/bin/env python3
"""Wave-2 deterministic, idempotent OW2 ASM 9.x patcher for JEI-Suite-26.4.jar (MC 26.4).

Fixes ALL JEI-AsyncStart lifecycle races on rapid world-join / datapack-reload restarts:
1. Overlapping JEI-AsyncStart worker threads (`StartEventObserver.restart()` ->
   `JeiStarter.stop()` -> `JeiStarter.start()`):
   - Previously `stop()` set `CANCELLED = true` and called `Thread.interrupt()`, then
     immediately `start()` reset `CANCELLED = false` and spawned a new `JEI-AsyncStart`
     thread that overwrote `ACTIVE_THREAD` without stopping or serializing the prior one.
   - Any superseded thread saw `Thread.currentThread() != ACTIVE_THREAD`, so:
     * `OalgoJeiAsyncStart.isAborted()` returned `false` (zombie ran to completion).
     * `ErrorUtil.assertMainThread()` threw `IllegalStateException` on plugins calling
       `removeIngredientsAtRuntime` (`delightful`, `createcasing`, `ars_nouveau`, `enderio`)
       or `hideRecipes` (`alexscaves`).
     * `Thread.interrupt()` left the superseded worker interrupted into `mezz_config`
       `SortingConfig.save()` -> `ClosedByInterruptException`.
     * Two overlapping workers both ran `NeoForgeGuiPlugin.registerRuntime()`, logging
       `JEI GUI is already running.` and clearing live `runtimeSubscriptions`.
2. Root-cause fix (3 classes, compatible before OR after `patch_swarm_v25_s06_26_4.py`,
   preserves `--check == 0` for `v23_perf_jei_async_start`, `v23_jei_async_abort`, and `v25_s06`):
   - `mezz/jei/library/startup/OalgoJeiAsyncStart`:
     * Adds `LAUNCH_SEQ` (`AtomicLong`), `ACTIVE_SEQ` (`volatile long`), `THREAD_SEQ`
       (`ThreadLocal<Long>`), `PREPARE_LOCK` (`ReentrantLock`), and per-task `oalgo$seq`.
     * `launch(...)` and `cancel()` synchronize on `OalgoJeiAsyncStart.class` and use pure
       cooperative sequence cancellation (NO `Thread.interrupt()`, eliminating
       `ClosedByInterruptException` in `SortingConfig.save()`). Sets `ACTIVE_THREAD = t`
       before `t.start()`.
     * `run()` (mode 0) tags `THREAD_SEQ`, waits cooperatively on `PREPARE_LOCK.tryLock(50ms)`
       so at most ONE `JEI-AsyncStart` worker ever executes `oalgo$runAsyncPrepare(...)`,
       immediately exits if superseded while waiting, clears any stale interrupt flag before
       prepare, discards orphan pending GUI events while still holding `PREPARE_LOCK` if
       stale after prepare, and clears `ACTIVE_THREAD`/`ACTIVE_MC` only when owned.
     * `isAborted()` checks `THREAD_SEQ` so superseded workers ALWAYS see `true` even after
       `launch()` resets `CANCELLED = false` and overwrites `ACTIVE_THREAD`.
     * `isAsyncWorker()` returns `THREAD_SEQ.get() != null`.
     * `invokePlugin(...)` checks `Thread.currentThread() == ACTIVE_THREAD || isAsyncWorker()`,
       and skips main-thread retry if `isAborted()`.
   - `mezz/jei/common/util/ErrorUtil`:
     * `assertMainThread()` also allows `OalgoJeiAsyncStart.isAsyncWorker()` so a single
       draining worker finishing its in-flight plugin callback (still serialized by
       `PREPARE_LOCK` on its thread-private managers) never throws `IllegalStateException`.
   - `mezz/jei/library/startup/JeiStarter`:
     * If `oalgo$isStaleGen(long)` is not yet present (pre-`v25_s06` JAR), adds the exact
       generation-guarded methods (`oalgo$isStaleGen`, `oalgo$discardIfCurrentGen`,
       `oalgo$markAsyncAbortedGen`, `oalgo$onAsyncErrorGen`) and guards `oalgo$commitOnMain`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_w2_jei_async_lifecycle_26_4.py --check <jar>
  python -B port/tools/patch_w2_jei_async_lifecycle_26_4.py --apply <jar>
  python -B port/tools/patch_w2_jei_async_lifecycle_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import io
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
    "mezz/jei/common/util/ErrorUtil.class",
    "mezz/jei/library/startup/JeiStarter.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class W2JeiAsyncLifecyclePatcher {
    static final String OAS = "mezz/jei/library/startup/OalgoJeiAsyncStart";
    static final String ERR = "mezz/jei/common/util/ErrorUtil";
    static final String JS = "mezz/jei/library/startup/JeiStarter";
    static final String NFP = "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin";

    static final String MC = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String CTX_MAP = "net/minecraft/util/context/ContextMap";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String I_MOD_PLUGIN = "mezz/jei/api/IModPlugin";
    static final String THREAD = "java/lang/Thread";
    static final String LONG_OBJ = "java/lang/Long";
    static final String OBJECT = "java/lang/Object";
    static final String THROWABLE = "java/lang/Throwable";
    static final String CONSUMER = "java/util/function/Consumer";
    static final String ATOMIC_LONG = "java/util/concurrent/atomic/AtomicLong";
    static final String THREAD_LOCAL = "java/lang/ThreadLocal";
    static final String REENTRANT_LOCK = "java/util/concurrent/locks/ReentrantLock";
    static final String TIME_UNIT = "java/util/concurrent/TimeUnit";
    static final String COMPLETABLE = "java/util/concurrent/CompletableFuture";
    static final String STRING = "java/lang/String";

    static final String LAUNCH_DESC =
        "(L" + JS + ";JL" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CTX_MAP + ";)V";
    static final String INIT0_DESC = LAUNCH_DESC;
    static final String INIT1_DESC =
        "(L" + JS + ";JL" + MC + ";[Ljava/lang/Object;)V";
    static final String COMMIT_DESC =
        "(JL" + MC + ";[Ljava/lang/Object;)V";
    static final String INIT2_DESC =
        "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V";
    static final String STALE_DESC =
        "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + JS + ";JJ)Z";
    static final String RUN_PREPARE_DESC =
        "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CTX_MAP + ";)[Ljava/lang/Object;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("usage: W2JeiAsyncLifecyclePatcher <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int already = 0;
        int changed = 0;
        for (String rel : new String[]{OAS + ".class", ERR + ".class", JS + ".class"}) {
            Path src = inDir.resolve(rel);
            if (!Files.isRegularFile(src)) {
                System.err.println("MISSING_CLASS: " + rel);
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(src)).accept(cn, ClassReader.EXPAND_FRAMES);

            boolean did = switch (cn.name) {
                case OAS -> patchOalgoJeiAsyncStart(cn);
                case ERR -> patchErrorUtil(cn);
                case JS -> patchJeiStarter(cn);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            };
            if (!did) {
                already++;
                continue;
            }
            changed++;
            if (!checkOnly) {
                verifyNode(cn);
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                try {
                    verifyBytes(out);
                } catch (RuntimeException ex) {
                    throw new IllegalStateException("verifyBytes failed on " + cn.name + ": " + ex, ex);
                }
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
            }
        }
        System.out.println("MODE=" + args[0] + " ALREADY=" + already + " CHANGED=" + changed);
        if (checkOnly && changed > 0) {
            System.exit(1);
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static void ensureField(ClassNode cn, int access, String name, String desc) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(access, name, desc, null, null));
        }
    }

    static void removeMethodIfPresent(ClassNode cn, String name, String desc) {
        cn.methods.removeIf(m -> m.name.equals(name) && m.desc.equals(desc));
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    // 1. OalgoJeiAsyncStart
    static boolean patchOalgoJeiAsyncStart(ClassNode cn) {
        if (hasMethod(cn, "isAsyncWorker", "()Z")
                && hasField(cn, "PREPARE_LOCK")
                && hasField(cn, "THREAD_SEQ")
                && hasField(cn, "LAUNCH_SEQ")
                && hasField(cn, "ACTIVE_SEQ")
                && hasMethod(cn, "oalgo$clearActiveIfCurrent", "()V")) {
            return false;
        }

        // Verify expected pre-existing fields & constructors from v23_perf_jei_async_start / v23_jei_async_abort
        for (String req : new String[]{"ACTIVE_THREAD", "CANCELLED", "ACTIVE_MC", "mode", "starter", "gen", "mc", "level", "reg", "ctx", "result", "pluginConsumer", "plugin"}) {
            if (!hasField(cn, req)) {
                throw new IllegalStateException("Missing expected OalgoJeiAsyncStart field: " + req);
            }
        }
        if (!hasMethod(cn, "<init>", INIT0_DESC)
                || !hasMethod(cn, "<init>", INIT1_DESC)
                || !hasMethod(cn, "<init>", INIT2_DESC)
                || !hasMethod(cn, "oalgo$isMcDisconnected", "(L" + MC + ";)Z")) {
            throw new IllegalStateException("Missing expected OalgoJeiAsyncStart constructors/helper");
        }

        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "LAUNCH_SEQ", "L" + ATOMIC_LONG + ";");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "ACTIVE_SEQ", "J");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "THREAD_SEQ", "L" + THREAD_LOCAL + ";");
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "PREPARE_LOCK", "L" + REENTRANT_LOCK + ";");
        ensureField(cn, Opcodes.ACC_PRIVATE, "oalgo$seq", "J");

        // <clinit>
        removeMethodIfPresent(cn, "<clinit>", "()V");
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        InsnList cl = clinit.instructions;
        cl.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_LONG));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_LONG, "<init>", "()V", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "LAUNCH_SEQ", "L" + ATOMIC_LONG + ";"));
        cl.add(new TypeInsnNode(Opcodes.NEW, THREAD_LOCAL));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD_LOCAL, "<init>", "()V", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "THREAD_SEQ", "L" + THREAD_LOCAL + ";"));
        cl.add(new TypeInsnNode(Opcodes.NEW, REENTRANT_LOCK));
        cl.add(new InsnNode(Opcodes.DUP));
        cl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, REENTRANT_LOCK, "<init>", "()V", false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "PREPARE_LOCK", "L" + REENTRANT_LOCK + ";"));
        cl.add(new InsnNode(Opcodes.RETURN));
        clinit.maxStack = 2;
        clinit.maxLocals = 0;
        cn.methods.add(clinit);

        // public static boolean isAsyncWorker()
        removeMethodIfPresent(cn, "isAsyncWorker", "()Z");
        MethodNode isWorker = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isAsyncWorker", "()Z", null, null);
        InsnList wi = isWorker.instructions;
        LabelNode wFalse = new LabelNode();
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "THREAD_SEQ", "L" + THREAD_LOCAL + ";"));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
        wi.add(new JumpInsnNode(Opcodes.IFNULL, wFalse));
        wi.add(new InsnNode(Opcodes.ICONST_1));
        wi.add(new InsnNode(Opcodes.IRETURN));
        wi.add(wFalse);
        wi.add(fnew(new Object[0], new Object[0]));
        wi.add(new InsnNode(Opcodes.ICONST_0));
        wi.add(new InsnNode(Opcodes.IRETURN));
        isWorker.maxStack = 1;
        isWorker.maxLocals = 0;
        cn.methods.add(isWorker);

        // private static boolean oalgo$isWorkerSuperseded(long seq)
        removeMethodIfPresent(cn, "oalgo$isWorkerSuperseded", "(J)Z");
        MethodNode sup = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isWorkerSuperseded", "(J)Z", null, null);
        InsnList si = sup.instructions;
        LabelNode sYes = new LabelNode();
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "CANCELLED", "Z"));
        si.add(new JumpInsnNode(Opcodes.IFNE, sYes));
        si.add(new VarInsnNode(Opcodes.LLOAD, 0));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_SEQ", "J"));
        si.add(new InsnNode(Opcodes.LCMP));
        si.add(new JumpInsnNode(Opcodes.IFNE, sYes));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_THREAD", "L" + THREAD + ";"));
        si.add(new JumpInsnNode(Opcodes.IF_ACMPNE, sYes));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new InsnNode(Opcodes.IRETURN));
        si.add(sYes);
        si.add(fnew(new Object[]{Opcodes.LONG}, new Object[0]));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new InsnNode(Opcodes.IRETURN));
        sup.maxStack = 4;
        sup.maxLocals = 2;
        cn.methods.add(sup);

        // public static boolean isAborted()
        removeMethodIfPresent(cn, "isAborted", "()Z");
        MethodNode aborted = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isAborted", "()Z", null, null);
        InsnList ai = aborted.instructions;
        LabelNode aFalse = new LabelNode();
        LabelNode aTrue = new LabelNode();
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "THREAD_SEQ", "L" + THREAD_LOCAL + ";"));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "get", "()Ljava/lang/Object;", false));
        ai.add(new TypeInsnNode(Opcodes.CHECKCAST, LONG_OBJ));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LONG_OBJ, "longValue", "()J", false));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isWorkerSuperseded", "(J)Z", false));
        ai.add(new JumpInsnNode(Opcodes.IFNE, aTrue));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aTrue));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aTrue));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aTrue));
        ai.add(aFalse);
        ai.add(fnew(new Object[]{LONG_OBJ}, new Object[0]));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new InsnNode(Opcodes.IRETURN));
        ai.add(aTrue);
        ai.add(fnew(new Object[]{LONG_OBJ}, new Object[0]));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new InsnNode(Opcodes.IRETURN));
        aborted.maxStack = 2;
        aborted.maxLocals = 2;
        cn.methods.add(aborted);

        // private static boolean oalgo$isStale(Minecraft mc, ClientLevel level, JeiStarter starter, long gen, long seq)
        removeMethodIfPresent(cn, "oalgo$isStale", STALE_DESC);
        MethodNode stale = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isStale", STALE_DESC, null, null);
        InsnList sti = stale.instructions;
        LabelNode stYes = new LabelNode();
        sti.add(new VarInsnNode(Opcodes.LLOAD, 5));
        sti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isWorkerSuperseded", "(J)Z", false));
        sti.add(new JumpInsnNode(Opcodes.IFNE, stYes));
        sti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        sti.add(new JumpInsnNode(Opcodes.IFNE, stYes));
        sti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sti.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        sti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sti.add(new JumpInsnNode(Opcodes.IF_ACMPNE, stYes));
        sti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sti.add(new VarInsnNode(Opcodes.LLOAD, 3));
        sti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$isStaleGen", "(J)Z", false));
        sti.add(new JumpInsnNode(Opcodes.IFNE, stYes));
        sti.add(new InsnNode(Opcodes.ICONST_0));
        sti.add(new InsnNode(Opcodes.IRETURN));
        sti.add(stYes);
        sti.add(fnew(new Object[]{MC, CLIENT_LEVEL, JS, Opcodes.LONG, Opcodes.LONG}, new Object[0]));
        sti.add(new InsnNode(Opcodes.ICONST_1));
        sti.add(new InsnNode(Opcodes.IRETURN));
        stale.maxStack = 3;
        stale.maxLocals = 7;
        cn.methods.add(stale);

        // private static void oalgo$clearActiveIfCurrent() (synchronized)
        removeMethodIfPresent(cn, "oalgo$clearActiveIfCurrent", "()V");
        MethodNode clr = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "oalgo$clearActiveIfCurrent", "()V", null, null);
        InsnList cli = clr.instructions;
        LabelNode cDone = new LabelNode();
        cli.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_THREAD", "L" + THREAD + ";"));
        cli.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        cli.add(new JumpInsnNode(Opcodes.IF_ACMPNE, cDone));
        cli.add(new InsnNode(Opcodes.ACONST_NULL));
        cli.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_THREAD", "L" + THREAD + ";"));
        cli.add(new InsnNode(Opcodes.ACONST_NULL));
        cli.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        cli.add(cDone);
        cli.add(fnew(new Object[0], new Object[0]));
        cli.add(new InsnNode(Opcodes.RETURN));
        clr.maxStack = 2;
        clr.maxLocals = 0;
        cn.methods.add(clr);

        // public static synchronized void cancel() (cooperative only - NO Thread.interrupt!)
        removeMethodIfPresent(cn, "cancel", "()V");
        MethodNode cancel = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "cancel", "()V", null, null);
        InsnList cni = cancel.instructions;
        cni.add(new InsnNode(Opcodes.ICONST_1));
        cni.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "CANCELLED", "Z"));
        cni.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "LAUNCH_SEQ", "L" + ATOMIC_LONG + ";"));
        cni.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        cni.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_SEQ", "J"));
        cni.add(new InsnNode(Opcodes.RETURN));
        cancel.maxStack = 2;
        cancel.maxLocals = 0;
        cn.methods.add(cancel);

        // public static synchronized void launch(...) (cooperative supersede, set ACTIVE_THREAD before start())
        removeMethodIfPresent(cn, "launch", LAUNCH_DESC);
        MethodNode launch = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "launch", LAUNCH_DESC, null, null);
        InsnList li = launch.instructions;
        // locals: 0=starter, 1=gen(long 1..2), 3=mc, 4=level, 5=reg, 6=ctx, 7=seq(long 7..8), 9=task, 10=thread
        li.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "LAUNCH_SEQ", "L" + ATOMIC_LONG + ";"));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
        li.add(new VarInsnNode(Opcodes.LSTORE, 7));
        li.add(new VarInsnNode(Opcodes.LLOAD, 7));
        li.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_SEQ", "J"));
        li.add(new InsnNode(Opcodes.ICONST_0));
        li.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "CANCELLED", "Z"));
        li.add(new VarInsnNode(Opcodes.ALOAD, 3));
        li.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_MC", "L" + MC + ";"));
        li.add(new TypeInsnNode(Opcodes.NEW, OAS));
        li.add(new InsnNode(Opcodes.DUP));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new VarInsnNode(Opcodes.LLOAD, 1));
        li.add(new VarInsnNode(Opcodes.ALOAD, 3));
        li.add(new VarInsnNode(Opcodes.ALOAD, 4));
        li.add(new VarInsnNode(Opcodes.ALOAD, 5));
        li.add(new VarInsnNode(Opcodes.ALOAD, 6));
        li.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OAS, "<init>", INIT0_DESC, false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 9));
        li.add(new VarInsnNode(Opcodes.ALOAD, 9));
        li.add(new VarInsnNode(Opcodes.LLOAD, 7));
        li.add(new FieldInsnNode(Opcodes.PUTFIELD, OAS, "oalgo$seq", "J"));
        li.add(new TypeInsnNode(Opcodes.NEW, THREAD));
        li.add(new InsnNode(Opcodes.DUP));
        li.add(new VarInsnNode(Opcodes.ALOAD, 9));
        li.add(new LdcInsnNode("JEI-AsyncStart"));
        li.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD, "<init>", "(Ljava/lang/Runnable;L" + STRING + ";)V", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 10));
        li.add(new VarInsnNode(Opcodes.ALOAD, 10));
        li.add(new InsnNode(Opcodes.ICONST_1));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "setDaemon", "(Z)V", false));
        li.add(new VarInsnNode(Opcodes.ALOAD, 10));
        li.add(new InsnNode(Opcodes.ICONST_4));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "setPriority", "(I)V", false));
        li.add(new VarInsnNode(Opcodes.ALOAD, 10));
        li.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "ACTIVE_THREAD", "L" + THREAD + ";"));
        li.add(new VarInsnNode(Opcodes.ALOAD, 10));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "start", "()V", false));
        li.add(new InsnNode(Opcodes.RETURN));
        launch.maxStack = 9;
        launch.maxLocals = 11;
        cn.methods.add(launch);

        // public static void invokePlugin(Consumer, IModPlugin)
        removeMethodIfPresent(cn, "invokePlugin", "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V");
        MethodNode inv = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "invokePlugin",
            "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V", null, null);
        InsnList ii = inv.instructions;
        LabelNode iDirect = new LabelNode();
        LabelNode iWorker = new LabelNode();
        LabelNode iNotJeed = new LabelNode();
        LabelNode iTryStart = new LabelNode();
        LabelNode iTryEnd = new LabelNode();
        LabelNode iCatch = new LabelNode();
        inv.tryCatchBlocks.add(new TryCatchBlockNode(iTryStart, iTryEnd, iCatch, "java/lang/IllegalStateException"));

        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAborted", "()Z", false));
        LabelNode iNotAborted0 = new LabelNode();
        ii.add(new JumpInsnNode(Opcodes.IFEQ, iNotAborted0));
        ii.add(new InsnNode(Opcodes.RETURN));
        ii.add(iNotAborted0);
        ii.add(fnew(new Object[]{CONSUMER, I_MOD_PLUGIN}, new Object[0]));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        ii.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "ACTIVE_THREAD", "L" + THREAD + ";"));
        ii.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, iWorker));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAsyncWorker", "()Z", false));
        ii.add(new JumpInsnNode(Opcodes.IFEQ, iDirect));

        ii.add(iWorker);
        ii.add(fnew(new Object[]{CONSUMER, I_MOD_PLUGIN}, new Object[0]));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_MOD_PLUGIN, "getPluginUid", "()L" + IDENT + ";", true));
        ii.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ii.add(new JumpInsnNode(Opcodes.IFNULL, iNotJeed));
        ii.add(new LdcInsnNode("jeed"));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "getNamespace", "()L" + STRING + ";", false));
        ii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRING, "equals", "(Ljava/lang/Object;)Z", false));
        ii.add(new JumpInsnNode(Opcodes.IFEQ, iNotJeed));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        ii.add(new TypeInsnNode(Opcodes.NEW, OAS));
        ii.add(new InsnNode(Opcodes.DUP));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OAS, "<init>", INIT2_DESC, false));
        ii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "submit", "(Ljava/lang/Runnable;)L" + COMPLETABLE + ";", false));
        ii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPLETABLE, "join", "()Ljava/lang/Object;", false));
        ii.add(new InsnNode(Opcodes.POP));
        ii.add(new InsnNode(Opcodes.RETURN));

        ii.add(iNotJeed);
        ii.add(fnew(new Object[]{CONSUMER, I_MOD_PLUGIN, IDENT}, new Object[0]));
        ii.add(iTryStart);
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));
        ii.add(iTryEnd);
        ii.add(new InsnNode(Opcodes.RETURN));

        ii.add(iCatch);
        ii.add(fnew(new Object[]{CONSUMER, I_MOD_PLUGIN, IDENT}, new Object[]{"java/lang/IllegalStateException"}));
        ii.add(new InsnNode(Opcodes.POP));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAborted", "()Z", false));
        LabelNode iRetry = new LabelNode();
        ii.add(new JumpInsnNode(Opcodes.IFEQ, iRetry));
        ii.add(new InsnNode(Opcodes.RETURN));
        ii.add(iRetry);
        ii.add(fnew(new Object[]{CONSUMER, I_MOD_PLUGIN, IDENT}, new Object[0]));
        ii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        ii.add(new TypeInsnNode(Opcodes.NEW, OAS));
        ii.add(new InsnNode(Opcodes.DUP));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OAS, "<init>", INIT2_DESC, false));
        ii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "submit", "(Ljava/lang/Runnable;)L" + COMPLETABLE + ";", false));
        ii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPLETABLE, "join", "()Ljava/lang/Object;", false));
        ii.add(new InsnNode(Opcodes.POP));
        ii.add(new InsnNode(Opcodes.RETURN));

        ii.add(iDirect);
        ii.add(fnew(new Object[]{CONSUMER, I_MOD_PLUGIN}, new Object[0]));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ii.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ii.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));
        ii.add(new InsnNode(Opcodes.RETURN));
        inv.maxStack = 5;
        inv.maxLocals = 3;
        cn.methods.add(inv);

        // private boolean oalgo$acquirePrepareLock(long mySeq)
        removeMethodIfPresent(cn, "oalgo$acquirePrepareLock", "(J)Z");
        MethodNode acq = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$acquirePrepareLock", "(J)Z", null, null);
        InsnList aci = acq.instructions;
        LabelNode aLoop = new LabelNode();
        LabelNode aNotStale = new LabelNode();
        LabelNode aTryS = new LabelNode();
        LabelNode aTryE = new LabelNode();
        LabelNode aCatch = new LabelNode();
        LabelNode aAfterTry = new LabelNode();
        acq.tryCatchBlocks.add(new TryCatchBlockNode(aTryS, aTryE, aCatch, "java/lang/InterruptedException"));

        aci.add(aLoop);
        aci.add(fnew(new Object[]{OAS, Opcodes.LONG}, new Object[0]));
        aci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aci.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        aci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aci.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "level", "L" + CLIENT_LEVEL + ";"));
        aci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aci.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        aci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aci.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        aci.add(new VarInsnNode(Opcodes.LLOAD, 1));
        aci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isStale", STALE_DESC, false));
        aci.add(new JumpInsnNode(Opcodes.IFEQ, aNotStale));
        aci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        aci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aci.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        aci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aci.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        aci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAbortedGen", "(J)V", false));
        aci.add(new InsnNode(Opcodes.ICONST_0));
        aci.add(new InsnNode(Opcodes.IRETURN));

        aci.add(aNotStale);
        aci.add(fnew(new Object[]{OAS, Opcodes.LONG}, new Object[0]));
        aci.add(aTryS);
        aci.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "PREPARE_LOCK", "L" + REENTRANT_LOCK + ";"));
        aci.add(new LdcInsnNode(50L));
        aci.add(new FieldInsnNode(Opcodes.GETSTATIC, TIME_UNIT, "MILLISECONDS", "L" + TIME_UNIT + ";"));
        aci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REENTRANT_LOCK, "tryLock", "(JL" + TIME_UNIT + ";)Z", false));
        aci.add(aTryE);
        aci.add(new JumpInsnNode(Opcodes.IFEQ, aAfterTry));
        aci.add(new InsnNode(Opcodes.ICONST_1));
        aci.add(new InsnNode(Opcodes.IRETURN));

        aci.add(aCatch);
        aci.add(fnew(new Object[]{OAS, Opcodes.LONG}, new Object[]{"java/lang/InterruptedException"}));
        aci.add(new InsnNode(Opcodes.POP));
        aci.add(aAfterTry);
        aci.add(fnew(new Object[]{OAS, Opcodes.LONG}, new Object[0]));
        aci.add(new JumpInsnNode(Opcodes.GOTO, aLoop));
        acq.maxStack = 7;
        acq.maxLocals = 3;
        cn.methods.add(acq);

        // private void oalgo$executeLockedPrepare(long mySeq)
        removeMethodIfPresent(cn, "oalgo$executeLockedPrepare", "(J)V");
        MethodNode exec = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$executeLockedPrepare", "(J)V", null, null);
        InsnList ei = exec.instructions;
        LabelNode eTryS = new LabelNode();
        LabelNode eTryE = new LabelNode();
        LabelNode eCatch = new LabelNode();
        LabelNode eStartOk = new LabelNode();
        LabelNode ePrepStale = new LabelNode();
        LabelNode ePrepOk = new LabelNode();
        LabelNode eErrLog = new LabelNode();
        exec.tryCatchBlocks.add(new TryCatchBlockNode(eTryS, eTryE, eCatch, THROWABLE));

        ei.add(eTryS);
        // Check stale after lock acquired
        emitIsStaleCheck(ei, 1);
        ei.add(new JumpInsnNode(Opcodes.IFEQ, eStartOk));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAbortedGen", "(J)V", false));
        ei.add(new InsnNode(Opcodes.RETURN));

        ei.add(eStartOk);
        ei.add(fnew(new Object[]{OAS, Opcodes.LONG}, new Object[0]));
        // Clear any stale interrupt flag before running plugins / SortingConfig NIO writes
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "interrupted", "()Z", false));
        ei.add(new InsnNode(Opcodes.POP));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "level", "L" + CLIENT_LEVEL + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "reg", "L" + REG_ACCESS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "ctx", "L" + CTX_MAP + ";"));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$runAsyncPrepare", RUN_PREPARE_DESC, false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new JumpInsnNode(Opcodes.IFNULL, ePrepStale));
        emitIsStaleCheck(ei, 1);
        ei.add(new JumpInsnNode(Opcodes.IFEQ, ePrepOk));

        ei.add(ePrepStale);
        ei.add(fnew(new Object[]{OAS, Opcodes.LONG, "[Ljava/lang/Object;"}, new Object[0]));
        // Safe to discard orphan pendingHandlers here: we still hold PREPARE_LOCK
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NFP, "oalgo$discardPendingEvents", "()V", false));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAbortedGen", "(J)V", false));
        ei.add(new InsnNode(Opcodes.RETURN));

        ei.add(ePrepOk);
        ei.add(fnew(new Object[]{OAS, Opcodes.LONG, "[Ljava/lang/Object;"}, new Object[0]));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ei.add(new TypeInsnNode(Opcodes.NEW, OAS));
        ei.add(new InsnNode(Opcodes.DUP));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OAS, "<init>", INIT1_DESC, false));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));
        ei.add(eTryE);
        ei.add(new InsnNode(Opcodes.RETURN));

        ei.add(eCatch);
        ei.add(fnew(new Object[]{OAS, Opcodes.LONG}, new Object[]{THROWABLE}));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 3));
        emitIsStaleCheck(ei, 1);
        ei.add(new JumpInsnNode(Opcodes.IFEQ, eErrLog));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NFP, "oalgo$discardPendingEvents", "()V", false));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAbortedGen", "(J)V", false));
        ei.add(new InsnNode(Opcodes.RETURN));

        ei.add(eErrLog);
        ei.add(fnew(new Object[]{OAS, Opcodes.LONG, THROWABLE}, new Object[0]));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$onAsyncErrorGen", "(JL" + THROWABLE + ";)V", false));
        ei.add(new InsnNode(Opcodes.RETURN));
        exec.maxStack = 8;
        exec.maxLocals = 4;
        cn.methods.add(exec);

        // private static void oalgo$finishPrepareWorker(boolean locked)
        removeMethodIfPresent(cn, "oalgo$finishPrepareWorker", "(Z)V");
        MethodNode fin = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$finishPrepareWorker", "(Z)V", null, null);
        InsnList fi = fin.instructions;
        LabelNode fUnlocked = new LabelNode();
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$clearActiveIfCurrent", "()V", false));
        fi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, fUnlocked));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "PREPARE_LOCK", "L" + REENTRANT_LOCK + ";"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REENTRANT_LOCK, "unlock", "()V", false));
        fi.add(fUnlocked);
        fi.add(fnew(new Object[]{Opcodes.INTEGER}, new Object[0]));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "THREAD_SEQ", "L" + THREAD_LOCAL + ";"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "remove", "()V", false));
        fi.add(new InsnNode(Opcodes.RETURN));
        fin.maxStack = 1;
        fin.maxLocals = 1;
        cn.methods.add(fin);

        // public void run()
        removeMethodIfPresent(cn, "run", "()V");
        MethodNode run = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
        InsnList ri = run.instructions;
        LabelNode rMode12 = new LabelNode();
        LabelNode rMode2 = new LabelNode();
        LabelNode rTryS = new LabelNode();
        LabelNode rTryE = new LabelNode();
        LabelNode rFin = new LabelNode();
        LabelNode rNoLockRet = new LabelNode();
        run.tryCatchBlocks.add(new TryCatchBlockNode(rTryS, rTryE, rFin, null));

        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mode", "I"));
        ri.add(new JumpInsnNode(Opcodes.IFNE, rMode12));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "oalgo$seq", "J"));
        ri.add(new VarInsnNode(Opcodes.LSTORE, 1));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "THREAD_SEQ", "L" + THREAD_LOCAL + ";"));
        ri.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LONG_OBJ, "valueOf", "(J)L" + LONG_OBJ + ";", false));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD_LOCAL, "set", "(Ljava/lang/Object;)V", false));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ri.add(rTryS);
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OAS, "oalgo$acquirePrepareLock", "(J)Z", false));
        ri.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ri.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, rNoLockRet));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OAS, "oalgo$executeLockedPrepare", "(J)V", false));
        ri.add(rNoLockRet);
        ri.add(fnew(new Object[]{OAS, Opcodes.LONG, Opcodes.INTEGER}, new Object[0]));
        ri.add(rTryE);
        ri.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$finishPrepareWorker", "(Z)V", false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rFin);
        ri.add(fnew(new Object[]{OAS, Opcodes.LONG, Opcodes.INTEGER}, new Object[]{THROWABLE}));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ri.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$finishPrepareWorker", "(Z)V", false));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ri.add(new InsnNode(Opcodes.ATHROW));

        ri.add(rMode12);
        ri.add(fnew(new Object[]{OAS}, new Object[0]));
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
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$commitOnMain", COMMIT_DESC, false));
        ri.add(new InsnNode(Opcodes.RETURN));

        ri.add(rMode2);
        ri.add(fnew(new Object[]{OAS}, new Object[0]));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "pluginConsumer", "L" + CONSUMER + ";"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "plugin", "L" + I_MOD_PLUGIN + ";"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));
        ri.add(new InsnNode(Opcodes.RETURN));
        run.maxStack = 5;
        run.maxLocals = 5;
        cn.methods.add(run);
        return true;
    }

    static void emitIsStaleCheck(InsnList il, int seqSlot) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "mc", "L" + MC + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "level", "L" + CLIENT_LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "starter", "L" + JS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OAS, "gen", "J"));
        il.add(new VarInsnNode(Opcodes.LLOAD, seqSlot));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$isStale", STALE_DESC, false));
    }

    // 2. ErrorUtil.assertMainThread(): allow serialized JEI-AsyncStart worker via isAsyncWorker()
    static boolean patchErrorUtil(ClassNode cn) {
        MethodNode mn = findMethod(cn, "assertMainThread", "()V");
        if (mn == null) {
            throw new IllegalStateException("Missing ErrorUtil.assertMainThread()V");
        }
        boolean hasActiveThreadCheck = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && OAS.equals(mi.owner) && "isAsyncWorker".equals(mi.name)) {
                return false;
            }
            if (n instanceof FieldInsnNode fi && OAS.equals(fi.owner) && "ACTIVE_THREAD".equals(fi.name)) {
                hasActiveThreadCheck = true;
            }
        }
        if (!hasActiveThreadCheck) {
            throw new IllegalStateException("ErrorUtil.assertMainThread missing v23 ACTIVE_THREAD check");
        }
        // Keep existing GETSTATIC OalgoJeiAsyncStart.ACTIVE_THREAD check verbatim for v23 --check compat;
        // add isAsyncWorker() check right after the existing early-return branch.
        // Insert right before Minecraft.getInstance() (after existing lContinue + FrameNode)
        // so we never create two consecutive FrameNodes at the same bytecode offset.
        AbstractInsnNode insertBefore = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && MC.equals(mi.owner) && "getInstance".equals(mi.name)) {
                insertBefore = n;
                break;
            }
        }
        if (insertBefore == null) {
            throw new IllegalStateException("ErrorUtil.assertMainThread Minecraft.getInstance anchor not found");
        }
        InsnList add = new InsnList();
        LabelNode lCont = new LabelNode();
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "isAsyncWorker", "()Z", false));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        add.add(new InsnNode(Opcodes.RETURN));
        add.add(lCont);
        add.add(fnew(new Object[0], new Object[0]));
        mn.instructions.insertBefore(insertBefore, add);
        return true;
    }

    // 3. JeiStarter: ensure v25_s06 generation-guarded helpers exist (no-op if v25_s06 already applied)
    static boolean patchJeiStarter(ClassNode cn) {
        if (hasMethod(cn, "oalgo$isStaleGen", "(J)Z")
                && hasMethod(cn, "oalgo$markAsyncAbortedGen", "(J)V")
                && hasMethod(cn, "oalgo$onAsyncErrorGen", "(JL" + THROWABLE + ";)V")) {
            return false;
        }
        MethodNode commit = findMethod(cn, "oalgo$commitOnMain", COMMIT_DESC);
        if (commit == null) {
            throw new IllegalStateException("JeiStarter.oalgo$commitOnMain not found");
        }
        boolean patchedDiscard = false;
        for (AbstractInsnNode insn = commit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && NFP.equals(mi.owner)
                && "oalgo$discardPendingEvents".equals(mi.name)
                && "()V".equals(mi.desc)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.LLOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$discardIfCurrentGen", "(J)V", false));
                commit.instructions.insertBefore(mi, rep);
                commit.instructions.remove(mi);
                patchedDiscard = true;
                break;
            }
        }
        if (!patchedDiscard) {
            throw new IllegalStateException("JeiStarter.oalgo$commitOnMain discardPendingEvents not found");
        }

        MethodNode isStale = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isStaleGen", "(J)Z", null, null);
        InsnList sil = isStale.instructions;
        LabelNode notStale = new LabelNode();
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, JS, "oalgo$generation", "L" + ATOMIC_LONG + ";"));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_LONG, "get", "()J", false));
        sil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        sil.add(new InsnNode(Opcodes.LCMP));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, notStale));
        sil.add(new InsnNode(Opcodes.ICONST_1));
        sil.add(new InsnNode(Opcodes.IRETURN));
        sil.add(notStale);
        sil.add(fnew(new Object[]{JS, Opcodes.LONG}, new Object[0]));
        sil.add(new InsnNode(Opcodes.ICONST_0));
        sil.add(new InsnNode(Opcodes.IRETURN));
        isStale.maxStack = 4;
        isStale.maxLocals = 3;
        cn.methods.add(isStale);

        MethodNode disc = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$discardIfCurrentGen", "(J)V", null, null);
        InsnList dil = disc.instructions;
        LabelNode skipD = new LabelNode();
        dil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        dil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$isStaleGen", "(J)Z", false));
        dil.add(new JumpInsnNode(Opcodes.IFNE, skipD));
        dil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NFP, "oalgo$discardPendingEvents", "()V", false));
        dil.add(skipD);
        dil.add(fnew(new Object[]{JS, Opcodes.LONG}, new Object[0]));
        dil.add(new InsnNode(Opcodes.RETURN));
        disc.maxStack = 3;
        disc.maxLocals = 3;
        cn.methods.add(disc);

        MethodNode abortGen = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$markAsyncAbortedGen", "(J)V", null, null);
        InsnList ail = abortGen.instructions;
        LabelNode skipA = new LabelNode();
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$isStaleGen", "(J)Z", false));
        ail.add(new JumpInsnNode(Opcodes.IFNE, skipA));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$markAsyncAborted", "()V", false));
        ail.add(skipA);
        ail.add(fnew(new Object[]{JS, Opcodes.LONG}, new Object[0]));
        ail.add(new InsnNode(Opcodes.RETURN));
        abortGen.maxStack = 3;
        abortGen.maxLocals = 3;
        cn.methods.add(abortGen);

        MethodNode errGen = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$onAsyncErrorGen", "(JL" + THROWABLE + ";)V", null, null);
        InsnList eil = errGen.instructions;
        LabelNode skipE = new LabelNode();
        eil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$isStaleGen", "(J)Z", false));
        eil.add(new JumpInsnNode(Opcodes.IFNE, skipE));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JS, "oalgo$onAsyncError", "(L" + THROWABLE + ";)V", false));
        eil.add(skipE);
        eil.add(fnew(new Object[]{JS, Opcodes.LONG, THROWABLE}, new Object[0]));
        eil.add(new InsnNode(Opcodes.RETURN));
        errGen.maxStack = 3;
        errGen.maxLocals = 4;
        cn.methods.add(errGen);
        return true;
    }

    static void verifyNode(ClassNode cn) throws Exception {
        for (MethodNode mn : cn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
        }
    }

    static void verifyBytes(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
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

    with tempfile.TemporaryDirectory(prefix="w2_jei_lc_") as td:
        tmp = Path(td)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        bin_dir = tmp / "bin"
        in_dir.mkdir()
        out_dir.mkdir()
        bin_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"MISSING_ENTRY: {rel}", file=sys.stderr)
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        src = tmp / "W2JeiAsyncLifecyclePatcher.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        res = subprocess.run([javac, "-cp", asm_cp, "-d", str(bin_dir), str(src)],
                             capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return 2

        run = subprocess.run([java, "-cp", asm_cp + os.pathsep + str(bin_dir),
                              "W2JeiAsyncLifecyclePatcher", mode, str(in_dir), str(out_dir)],
                             capture_output=True, text=True)
        if run.stdout.strip():
            print(f"[{jar_path.name}] {run.stdout.strip()}")
        if run.stderr.strip():
            print(run.stderr.strip(), file=sys.stderr)
        if run.returncode != 0:
            return run.returncode

        if mode == "apply":
            repls = {
                p.relative_to(out_dir).as_posix(): p.read_bytes()
                for p in sorted(out_dir.rglob("*.class"))
            }
            if repls:
                rewrite_jar_atomic(jar_path, repls)
                verify_zip_integrity(jar_path)
                print(f"APPLIED {jar_path.name} CLASSES={len(repls)} SHA256={sha256_file(jar_path)}")
        return 0


def _check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        for n in z.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as jz:
                        if jz.testzip() is not None:
                            bad += 1
                except Exception:
                    bad += 1
    return bad


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="w2_jei_lc_st_") as td:
        tmp = Path(td)
        c1, c2, neg = tmp / "c1.jar", tmp / "c2.jar", tmp / "neg.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r0 = run_patcher(c1, "check", asm_dir)
        r1 = run_patcher(c1, "apply", asm_dir)
        h1 = sha256_file(c1)
        chk = run_patcher(c1, "check", asm_dir)
        r2 = run_patcher(c1, "apply", asm_dir)
        h2 = sha256_file(c1)
        run_patcher(c2, "apply", asm_dir)
        h_det = sha256_file(c2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        r_neg = run_patcher(neg, "check", asm_dir)

        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
            dups = len(zf.namelist()) - len(set(zf.namelist()))
        jij_bad = _check_jij(c1)

        idem = (r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)
        det = (h1 == h_det)
        neg_ok = (r0 == 1 and r_neg == 2)
        print(f"PASS={idem and det and neg_ok and tz is None and dups == 0 and jij_bad == 0}: "
              f"BEFORE={r0} APPLY1={r1} AFTER={chk} APPLY2={r2} "
              f"IDEM={idem} DET={det} NEG=rc{r_neg} testzip={tz} dups={dups} JIJ_BAD={jij_bad} SHA256={h1}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and jij_bad == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave-2 JEI-AsyncStart lifecycle patcher for JEI-Suite-26.4.jar.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("--jar", default=None)
    ap.add_argument("target", nargs="?")
    args = ap.parse_args()
    raw = args.jar or args.target
    if not raw:
        ap.error("Provide a JAR path or directory")
    jar = resolve_jar(Path(raw))
    if args.self_test:
        return self_test(jar, args.asm_dir)
    return run_patcher(jar, "check" if args.check else "apply", args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
