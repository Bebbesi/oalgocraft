#!/usr/bin/env python3
"""p3i MC 26.4 patcher: fix Particle Core async particle ticking ProfilerFiller mismatch.

Root cause (board #364 / #366):
  In `particle_core-0.3.3+26.4+neoforge.jar`,
  `me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin.particle_core_asyncParticleTicking`
  pushes `Profiler.get().push(entry.getKey().toString())` for every entry in Loop 1,
  spawns async `CompletableFuture`s for groups above `threshold`, then in Loop 2
  re-evaluates `group.isEmpty() || threshold >= group.size()` concurrently and calls
  `Profiler.get().pop()`, and in Loop 3 calls `Profiler.get().pop()` again per future.
  That nests N profiler sections inside each other, leaks pushes on exceptions, and
  races on shrinking particle groups to double-pop `Profiler.get()`, corrupting the
  client `ActiveProfiler` stack (`621x Tried to pop one too many times!` when F3+1
  profiler pie chart is open).

Fix (`particle_core-0.3.3+26.4+neoforge.jar`, `ParticleEngineAsyncMixin.class`, MIT):
  Rewrites `particle_core_asyncParticleTicking` via OW2 ASM 9.x (preserving the
  exact existing `@WrapOperation` annotation and `InvokeDynamic` lambda bootstrap):
    1. Partitions non-empty `this.particles.entrySet()` into mutually exclusive
       `futures` (`size > threshold`) and `syncEntries` (`size <= threshold`) in one
       pass — zero concurrent re-evaluation, zero double-tick, zero double-pop.
    2. Wraps each sync group in a strict 1:1 `profiler.push(key); try { syncTickParticles(group); } finally { profiler.pop(); }`.
    3. Wraps async join/finalization (when `!futures.isEmpty()`) in a strict 1:1
       `profiler.push("particle_core_async"); try { allOf().join(); finalize... } finally { profiler.pop(); }`.
    4. Verifies transformed bytecode with `CheckClassAdapter` (`ClassWriter.COMPUTE_FRAMES`).

Usage:
  python -B port/tools/patch_swarm_p3i_particle_core_profiler_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p3i_particle_core_profiler_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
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

TARGET_JAR = "particle_core-0.3.3+26.4+neoforge.jar"
MIXIN_CLASS = "me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin.class"
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchParticleCoreProfiler {
    private static final String MIXIN = "me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin";
    private static final String TARGET_NAME = "particle_core_asyncParticleTicking";
    private static final String TARGET_DESC =
            "(Ljava/util/Map;Ljava/util/function/BiConsumer;"
                    + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)V";
    private static final String MARKER = "particle_core_async";

    private static final String PC_CONFIG = "me/fzzyhmstrs/particle_core/PcConfig";
    private static final String PC_CONFIG_IMPL = "me/fzzyhmstrs/particle_core/PcConfigImpl";
    private static final String VALIDATED_BOOL = "me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedBoolean";
    private static final String VALIDATED_INT = "me/fzzyhmstrs/fzzy_config/validation/number/ValidatedInt";
    private static final String OPERATION = "com/llamalad7/mixinextras/injector/wrapoperation/Operation";
    private static final String PROFILER = "net/minecraft/util/profiling/Profiler";
    private static final String PROFILER_FILLER = "net/minecraft/util/profiling/ProfilerFiller";
    private static final String PARTICLE_RENDER_TYPE = "net/minecraft/client/particle/ParticleRenderType";
    private static final String PARTICLE_GROUP = "net/minecraft/client/particle/ParticleGroup";
    private static final String TICK_RESULTS = "me/fzzyhmstrs/particle_core/interfaces/TickResult$Results";
    private static final String LOGGER = "org/slf4j/Logger";

    private static boolean alreadyPatched(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && MARKER.equals(ldc.cst)) {
                return true;
            }
        }
        return false;
    }

    private static InvokeDynamicInsnNode findSupplyAsyncIndy(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy
                    && "get".equals(indy.name)
                    && ("(L" + MIXIN + ";Ljava/util/Map$Entry;)Ljava/util/function/Supplier;").equals(indy.desc)) {
                return new InvokeDynamicInsnNode(indy.name, indy.desc, indy.bsm, indy.bsmArgs);
            }
        }
        throw new IllegalStateException("Expected supplyAsync InvokeDynamic not found in " + TARGET_NAME);
    }

    private static void rewriteMethod(MethodNode m, InvokeDynamicInsnNode supplyIndy) {
        InsnList ins = new InsnList();
        ArrayList<TryCatchBlockNode> tcb = new ArrayList<>();

        LabelNode lAsyncEnabled = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lMonStart = new LabelNode();
        LabelNode lLoop1Head = new LabelNode();
        LabelNode lLoop1Next = new LabelNode();
        LabelNode lLoop1Sync = new LabelNode();
        LabelNode lLoop1End = new LabelNode();
        LabelNode lLoop2Head = new LabelNode();
        LabelNode lSyncTryStart = new LabelNode();
        LabelNode lSyncTryEnd = new LabelNode();
        LabelNode lSyncCatch = new LabelNode();
        LabelNode lLoop2End = new LabelNode();
        LabelNode lAsyncTryStart = new LabelNode();
        LabelNode lLoop3Head = new LabelNode();
        LabelNode lLoop3End = new LabelNode();
        LabelNode lAsyncTryEnd = new LabelNode();
        LabelNode lAsyncCatch = new LabelNode();
        LabelNode lAfterAsync = new LabelNode();
        LabelNode lMonEnd = new LabelNode();
        LabelNode lMonCatch = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchExc = new LabelNode();
        LabelNode lRet = new LabelNode();

        // if (!PcConfig.INSTANCE.getImpl().getAsynchronousTicking().get()) { original.call(instance, action); return; }
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, PC_CONFIG, "INSTANCE", "L" + PC_CONFIG + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG, "getImpl", "()L" + PC_CONFIG_IMPL + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG_IMPL, "getAsynchronousTicking", "()L" + VALIDATED_BOOL + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VALIDATED_BOOL, "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lAsyncEnabled));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new InsnNode(Opcodes.ICONST_2));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.AASTORE));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.AASTORE));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OPERATION, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        ins.add(lAsyncEnabled);
        ins.add(lTryStart);

        // Set entries = this.particles.entrySet(); (var 4)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN, "particles", "Ljava/util/Map;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // synchronized (this.particles) (var 5)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN, "particles", "Ljava/util/Map;"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new InsnNode(Opcodes.MONITORENTER));

        ins.add(lMonStart);

        // List futures = new ArrayList(entries.size()); (var 6)
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // List syncEntries = new ArrayList(entries.size()); (var 7)
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // float threshold = PcConfig.INSTANCE.getImpl().getMaxParticlesPerSheet().get() * 0.35f; (var 8)
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, PC_CONFIG, "INSTANCE", "L" + PC_CONFIG + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG, "getImpl", "()L" + PC_CONFIG_IMPL + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG_IMPL, "getMaxParticlesPerSheet", "()L" + VALIDATED_INT + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VALIDATED_INT, "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        ins.add(new InsnNode(Opcodes.I2F));
        ins.add(new LdcInsnNode(0.35f));
        ins.add(new InsnNode(Opcodes.FMUL));
        ins.add(new VarInsnNode(Opcodes.FSTORE, 8));

        // Loop 1: partition non-empty entries into futures (size > threshold) vs syncEntries (size <= threshold)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 9));

        ins.add(lLoop1Head);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1End));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, PARTICLE_GROUP));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PARTICLE_GROUP, "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lLoop1Next));

        ins.add(new VarInsnNode(Opcodes.FLOAD, 8));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PARTICLE_GROUP, "size", "()I", false));
        ins.add(new InsnNode(Opcodes.I2F));
        ins.add(new InsnNode(Opcodes.FCMPG));
        ins.add(new JumpInsnNode(Opcodes.IFGE, lLoop1Sync));

        // async branch: futures.add(CompletableFuture.supplyAsync(() -> asyncTickParticles(entry.getValue())))
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(supplyIndy);
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/util/concurrent/CompletableFuture",
                "supplyAsync",
                "(Ljava/util/function/Supplier;)Ljava/util/concurrent/CompletableFuture;",
                false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop1Next));

        // sync branch: syncEntries.add(entry)
        ins.add(lLoop1Sync);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lLoop1Next);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop1Head));
        ins.add(lLoop1End);

        // Loop 2: tick syncEntries with strict 1:1 push / finally { pop }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 9));

        ins.add(lLoop2Head);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lLoop2End));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));

        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PROFILER, "get", "()L" + PROFILER_FILLER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, PARTICLE_RENDER_TYPE));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PARTICLE_RENDER_TYPE, "toString", "()Ljava/lang/String;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "push", "(Ljava/lang/String;)V", true));

        ins.add(lSyncTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, PARTICLE_GROUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN, "syncTickParticles", "(L" + PARTICLE_GROUP + ";)V", false));
        ins.add(lSyncTryEnd);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "pop", "()V", true));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop2Head));

        ins.add(lSyncCatch);
        ins.add(new VarInsnNode(Opcodes.ASTORE, 12));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "pop", "()V", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new InsnNode(Opcodes.ATHROW));

        ins.add(lLoop2End);

        // Loop 3: if (!futures.isEmpty()) { push("particle_core_async"); try { allOf().join(); finalize... } finally { pop(); } }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lAfterAsync));

        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PROFILER, "get", "()L" + PROFILER_FILLER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new LdcInsnNode(MARKER));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "push", "(Ljava/lang/String;)V", true));

        ins.add(lAsyncTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/util/concurrent/CompletableFuture"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/util/concurrent/CompletableFuture;"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/util/concurrent/CompletableFuture",
                "allOf",
                "([Ljava/util/concurrent/CompletableFuture;)Ljava/util/concurrent/CompletableFuture;",
                false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "join", "()Ljava/lang/Object;", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 9));

        ins.add(lLoop3Head);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lLoop3End));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/CompletableFuture"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture", "join", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, TICK_RESULTS));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN, "finalizeParticles", "(L" + TICK_RESULTS + ";)V", false));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop3Head));

        ins.add(lLoop3End);
        ins.add(lAsyncTryEnd);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "pop", "()V", true));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterAsync));

        ins.add(lAsyncCatch);
        ins.add(new VarInsnNode(Opcodes.ASTORE, 12));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PROFILER_FILLER, "pop", "()V", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new InsnNode(Opcodes.ATHROW));

        ins.add(lAfterAsync);
        ins.add(lMonEnd);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new InsnNode(Opcodes.MONITOREXIT));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lTryEnd));

        ins.add(lMonCatch);
        ins.add(new VarInsnNode(Opcodes.ASTORE, 12));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new InsnNode(Opcodes.MONITOREXIT));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new InsnNode(Opcodes.ATHROW));

        ins.add(lTryEnd);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        // catch (Exception e) { logger.error(...); getAsynchronousTicking().validateAndSet(false); }
        ins.add(lCatchExc);
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, PC_CONFIG, "INSTANCE", "L" + PC_CONFIG + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG, "getLogger", "()L" + LOGGER + ";", false));
        ins.add(new LdcInsnNode("Asynchronous particle ticking may have encountered a concurrency problem; disabling"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, PC_CONFIG, "INSTANCE", "L" + PC_CONFIG + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG, "getImpl", "()L" + PC_CONFIG_IMPL + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PC_CONFIG_IMPL, "getAsynchronousTicking", "()L" + VALIDATED_BOOL + ";", false));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                VALIDATED_BOOL,
                "validateAndSet",
                "(Ljava/lang/Object;)Lme/fzzyhmstrs/fzzy_config/util/ValidationResult;",
                false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lRet);
        ins.add(new InsnNode(Opcodes.RETURN));

        // Inner handlers first, outer handlers last
        tcb.add(new TryCatchBlockNode(lSyncTryStart, lSyncTryEnd, lSyncCatch, null));
        tcb.add(new TryCatchBlockNode(lAsyncTryStart, lAsyncTryEnd, lAsyncCatch, null));
        tcb.add(new TryCatchBlockNode(lMonStart, lMonEnd, lMonCatch, null));
        tcb.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchExc, "java/lang/Exception"));

        m.instructions = ins;
        m.tryCatchBlocks = tcb;
        m.localVariables = null;
        m.maxStack = 0;
        m.maxLocals = 0;
    }

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.SKIP_FRAMES);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (TARGET_NAME.equals(m.name) && TARGET_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Method not found: " + TARGET_NAME + TARGET_DESC);
        }
        if (alreadyPatched(target)) {
            System.out.println("0");
            return;
        }

        InvokeDynamicInsnNode indy = findSupplyAsyncIndy(target);
        rewriteMethod(target, indy);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                try {
                    return super.getCommonSuperClass(type1, type2);
                } catch (Throwable ignored) {
                    return "java/lang/Object";
                }
            }
        };
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println("1");
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\oalgocraft\_build")):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchParticleCoreProfiler.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for cand in cands:
            try:
                with zipfile.ZipFile(cand, "r") as z:
                    if MIXIN_CLASS not in z.namelist():
                        continue
            except zipfile.BadZipFile:
                continue
            rp = cand.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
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


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if MIXIN_CLASS not in z.namelist():
            raise RuntimeError(f"Expected {MIXIN_CLASS} not found in {jar_path}")
        raw_mixin = z.read(MIXIN_CLASS)

    f_mixin = tmp / "ParticleEngineAsyncMixin.class"
    f_mixin.write_bytes(raw_mixin)

    res = subprocess.run(
        [java, "-cp", cp, "PatchParticleCoreProfiler", str(f_mixin)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = res.stdout.strip() == "1"
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (ParticleEngineAsyncMixin profiler mismatch)")
        return 1

    patched_bytes = f_mixin.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3i_pc_prof_", suffix=".jar", dir=str(jar_path.parent))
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
                data = patched_bytes if info.filename == MIXIN_CLASS else zin.read(info.filename)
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
        print(f"PATCHED: {jar_path} (ParticleEngineAsyncMixin {len(raw_mixin)}->{len(patched_bytes)}B)")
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
    ap.add_argument("targets", nargs="+", help="mods directory or particle_core jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3i_pc_prof_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
