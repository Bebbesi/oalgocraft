#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x rework & perf patcher for ClientQoL-Suite-26.4.jar.

Fixes (merged-suites-v5/ClientQoL-Suite-26.4.jar):
1. `FallingLeafParticle`: adds reusable `BlockPos.MutableBlockPos oalgo$pos` field initialized in
   `<init>` and replaces per-tick `new BlockPos((int) x, (int) y, (int) z)` in `tick()` and
   `checkGroundCollision()` with `oalgo$pos.set(x, y, z)` (fixes negative-coord `d2i` truncation
   bug and eliminates 2 BlockPos allocations per leaf particle per tick).
2. `ParticleEngineAsyncMixin`: replaces nested `getParticles().parallelStream().map(...).toList()`
   inside `asyncTickParticles(ParticleGroup)` with a direct `Iterator` loop into a pre-sized
   `ArrayList` (eliminates `ForkJoinPool.commonPool()` oversubscription on 4-core CPUs and
   Spliterator/Stream/Lambda allocations per particle group tick; preserves `p3i` profiler fixes).
3. `BetterAdvancementsScreen`: replaces all 4 `tabs.values().stream().skip(s).limit(l).toList()`
   pipelines with zero-stream `oalgo$pageSlice(Collection, int, int)`.
4. `GraphicsModule`: replaces `list.stream().map(Identifier::toString).collect(Collectors.joining(...))`
   with zero-stream `oalgo$joinIds(List, String)` using `StringBuilder`.

Usage:
  python -B port/tools/patch_swarm_v23_clientqol_rework_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_v23_clientqol_rework_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_v23_clientqol_rework_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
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
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ClientQoL-Suite-26.4.jar")
JAR_NAME = "ClientQoL-Suite-26.4.jar"

TARGET_CLASSES = (
    "de/cheaterpaul/fallingleaves/leaves/mod/FallingLeafParticle.class",
    "me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin.class",
    "betteradvancements/common/gui/BetterAdvancementsScreen.class",
    "me/cominixo/betterf3/modules/GraphicsModule.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class PatchClientQoLRework {
    static final String MARKER_LEAF = "oalgo$pos";
    static final String MARKER_ADV = "oalgo$pageSlice";
    static final String MARKER_GFX = "oalgo$joinIds";

    static void ensureInnerClass(ClassNode cn, String name, String outer, String inner, int access) {
        if (cn.innerClasses == null) cn.innerClasses = new ArrayList<>();
        for (InnerClassNode ic : cn.innerClasses) {
            if (name.equals(ic.name)) return;
        }
        cn.innerClasses.add(new InnerClassNode(name, outer, inner, access));
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (name.equals(fn.name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (name.equals(mn.name)) return true;
        return false;
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // 1. FallingLeafParticle: reusable MutableBlockPos field + set(DDD)
    static int patchFallingLeaf(ClassNode cn) {
        boolean already = hasField(cn, MARKER_LEAF);
        if (already) return 0;
        String mutDesc = "Lnet/minecraft/core/BlockPos$MutableBlockPos;";
        String mutOwner = "net/minecraft/core/BlockPos$MutableBlockPos";
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, MARKER_LEAF, mutDesc, null, null));
        ensureInnerClass(cn, mutOwner, "net/minecraft/core/BlockPos", "MutableBlockPos", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC);

        int initPatched = 0;
        int sites = 0;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) {
                for (AbstractInsnNode in : mn.instructions.toArray()) {
                    if (in.getOpcode() == Opcodes.RETURN) {
                        InsnList add = new InsnList();
                        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        add.add(new TypeInsnNode(Opcodes.NEW, mutOwner));
                        add.add(new InsnNode(Opcodes.DUP));
                        add.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, mutOwner, "<init>", "()V", false));
                        add.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, MARKER_LEAF, mutDesc));
                        mn.instructions.insertBefore(in, add);
                        initPatched++;
                    }
                }
            } else if ("tick".equals(mn.name) && "()V".equals(mn.desc) || "checkGroundCollision".equals(mn.name) && "()Z".equals(mn.desc)) {
                AbstractInsnNode[] arr = mn.instructions.toArray();
                for (int i = 0; i <= arr.length - 12; i++) {
                    // Match: NEW BlockPos, DUP, ALOAD 0, GETFIELD x, D2I, ALOAD 0, GETFIELD y, D2I, ALOAD 0, GETFIELD z, D2I, INVOKESPECIAL BlockPos.<init>(III)V
                    if (arr[i] instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && "net/minecraft/core/BlockPos".equals(t.desc)
                        && arr[i+1].getOpcode() == Opcodes.DUP
                        && arr[i+2] instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && arr[i+3] instanceof FieldInsnNode fx && fx.getOpcode() == Opcodes.GETFIELD && "x".equals(fx.name) && "D".equals(fx.desc)
                        && arr[i+4].getOpcode() == Opcodes.D2I
                        && arr[i+5] instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 0
                        && arr[i+6] instanceof FieldInsnNode fy && fy.getOpcode() == Opcodes.GETFIELD && "y".equals(fy.name) && "D".equals(fy.desc)
                        && arr[i+7].getOpcode() == Opcodes.D2I
                        && arr[i+8] instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0
                        && arr[i+9] instanceof FieldInsnNode fz && fz.getOpcode() == Opcodes.GETFIELD && "z".equals(fz.name) && "D".equals(fz.desc)
                        && arr[i+10].getOpcode() == Opcodes.D2I
                        && arr[i+11] instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "net/minecraft/core/BlockPos".equals(mi.owner) && "<init>".equals(mi.name) && "(III)V".equals(mi.desc)) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, MARKER_LEAF, mutDesc));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, fx.owner, fx.name, fx.desc));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, fy.owner, fy.name, fy.desc));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        rep.add(new FieldInsnNode(Opcodes.GETFIELD, fz.owner, fz.name, fz.desc));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mutOwner, "set", "(DDD)" + mutDesc, false));
                        mn.instructions.insertBefore(arr[i], rep);
                        for (int k = 0; k < 12; k++) mn.instructions.remove(arr[i + k]);
                        sites++;
                        i += 11;
                    }
                }
            }
        }
        if (initPatched < 1 || sites != 2) {
            throw new IllegalStateException("FallingLeafParticle precondition mismatch: initPatched=" + initPatched + " sites=" + sites);
        }
        return 1;
    }

    // 2. ParticleEngineAsyncMixin: replace nested parallelStream().map(...).toList() with direct Iterator loop
    static int patchParticleCore(ClassNode cn) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("asyncTickParticles".equals(m.name) && m.desc.equals("(Lnet/minecraft/client/particle/ParticleGroup;)Lme/fzzyhmstrs/particle_core/interfaces/TickResult$Results;")) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("ParticleEngineAsyncMixin.asyncTickParticles not found");
        boolean hasParallel = false;
        for (AbstractInsnNode in : mn.instructions.toArray()) {
            if (in instanceof MethodInsnNode mi && "parallelStream".equals(mi.name)) hasParallel = true;
        }
        if (!hasParallel) {
            // Check already patched marker
            for (AbstractInsnNode in : mn.instructions.toArray()) {
                if (in instanceof TypeInsnNode ti && "java/util/ArrayList".equals(ti.desc)) return 0;
            }
            throw new IllegalStateException("ParticleEngineAsyncMixin.asyncTickParticles unexpected bytecode");
        }

        // Preserve bytecodes up to ASTORE 2 (consumer setup), find getParticles() .. ASTORE 3
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int startIdx = -1, endIdx = -1;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof MethodInsnNode mi && "getParticles".equals(mi.name) && "()Ljava/util/Queue;".equals(mi.desc)) {
                startIdx = i - 2; // ALOAD 1; CHECKCAST ParticleGroupAccessor; INVOKEINTERFACE getParticles
                break;
            }
        }
        for (int i = Math.max(0, startIdx); i < arr.length; i++) {
            if (arr[i] instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                endIdx = i;
                break;
            }
        }
        if (startIdx < 0 || endIdx < 0) {
            throw new IllegalStateException("ParticleEngineAsyncMixin range mismatch: " + startIdx + ".." + endIdx);
        }

        String resDesc = "Lme/fzzyhmstrs/particle_core/interfaces/TickResult;";
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList rep = new InsnList();
        // Queue q = ((ParticleGroupAccessor) group).getParticles();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "me/fzzyhmstrs/particle_core/mixins/ParticleGroupAccessor"));
        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "me/fzzyhmstrs/particle_core/mixins/ParticleGroupAccessor", "getParticles", "()Ljava/util/Queue;", true));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // ArrayList results = new ArrayList(q.size());
        rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        rep.add(new InsnNode(Opcodes.DUP));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "size", "()I", true));
        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // Iterator it = q.iterator();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "iterator", "()Ljava/util/Iterator;", true));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // while (it.hasNext()) { results.add(this.tickParticleSafe(consumer, (Particle) it.next())); }
        rep.add(lLoop);
        rep.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            cn.name,
            "net/minecraft/client/particle/ParticleGroup",
            "java/util/function/Consumer",
            "java/util/ArrayList",
            "java/util/Queue",
            "java/util/Iterator"
        }, 0, new Object[]{}));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        rep.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/particle/Particle"));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "tickParticleSafe", "(Ljava/util/function/Consumer;Lnet/minecraft/client/particle/Particle;)" + resDesc, false));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        rep.add(new InsnNode(Opcodes.POP));
        rep.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        rep.add(lDone);
        rep.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            cn.name,
            "net/minecraft/client/particle/ParticleGroup",
            "java/util/function/Consumer",
            "java/util/ArrayList",
            "java/util/Queue",
            "java/util/Iterator"
        }, 0, new Object[]{}));

        mn.instructions.insertBefore(arr[startIdx], rep);
        for (int i = startIdx; i <= endIdx; i++) mn.instructions.remove(arr[i]);
        // Clear stale local var debug metadata for narrowed/changed locals
        if (mn.localVariables != null) {
            mn.localVariables.removeIf(lv -> lv.index >= 3);
        }
        return 1;
    }

    // 3. BetterAdvancementsScreen: replace 4x values.stream().skip(s).limit(l).toList() with oalgo$pageSlice
    static int patchBetterAdvancements(ClassNode cn) {
        if (hasMethod(cn, MARKER_ADV)) return 0;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            AbstractInsnNode[] arr = mn.instructions.toArray();
            for (int i = 0; i <= arr.length - 8; i++) {
                // Match: INVOKEINTERFACE Collection.stream(), ILOAD s, I2L, INVOKEINTERFACE Stream.skip(J), ILOAD l, I2L, INVOKEINTERFACE Stream.limit(J), INVOKEINTERFACE Stream.toList()
                if (arr[i] instanceof MethodInsnNode m0 && "java/util/Collection".equals(m0.owner) && "stream".equals(m0.name)
                    && arr[i+1] instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ILOAD
                    && arr[i+2].getOpcode() == Opcodes.I2L
                    && arr[i+3] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "skip".equals(m1.name)
                    && arr[i+4] instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ILOAD
                    && arr[i+5].getOpcode() == Opcodes.I2L
                    && arr[i+6] instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "limit".equals(m2.name)
                    && arr[i+7] instanceof MethodInsnNode m3 && "java/util/stream/Stream".equals(m3.owner) && "toList".equals(m3.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ILOAD, vs.var));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, vl.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_ADV, "(Ljava/util/Collection;II)Ljava/util/List;", false));
                    mn.instructions.insertBefore(arr[i], rep);
                    for (int k = 0; k < 8; k++) mn.instructions.remove(arr[i + k]);
                    replaced++;
                    i += 7;
                }
            }
        }
        if (replaced != 4) {
            throw new IllegalStateException("BetterAdvancementsScreen expected 4 stream slices, got " + replaced);
        }

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_ADV, "(Ljava/util/Collection;II)Ljava/util/List;", null, null);
        LabelNode lCapOk = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lSkipCheck = new LabelNode();
        LabelNode lTake = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList il = helper.instructions;
        // if (limit <= 0) return Collections.emptyList();
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFGT, lCapOk));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // ArrayList out = new ArrayList(limit);
        il.add(lCapOk);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // int idx = 0;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        // Iterator it = values.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // while (it.hasNext()) {
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        // if (idx++ < skip) continue;
        il.add(lSkipCheck);
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new IincInsnNode(4, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lLoop));
        // out.add(item); if (out.size() >= limit) break;
        il.add(lTake);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return 1;
    }

    // 4. GraphicsModule: replace stream().map(Identifier::toString).collect(Collectors.joining(delim))
    static int patchGraphicsModule(ClassNode cn) {
        if (hasMethod(cn, MARKER_GFX)) return 0;
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"update".equals(mn.name)) continue;
            AbstractInsnNode[] arr = mn.instructions.toArray();
            for (int i = 0; i <= arr.length - 6; i++) {
                if (arr[i] instanceof MethodInsnNode m0 && "java/util/List".equals(m0.owner) && "stream".equals(m0.name)
                    && arr[i+1] instanceof InvokeDynamicInsnNode id && "apply".equals(id.name)
                    && arr[i+2] instanceof MethodInsnNode m1 && "java/util/stream/Stream".equals(m1.owner) && "map".equals(m1.name)
                    && arr[i+3] instanceof LdcInsnNode ldc && ldc.cst instanceof String
                    && arr[i+4] instanceof MethodInsnNode m2 && "java/util/stream/Collectors".equals(m2.owner) && "joining".equals(m2.name)
                    && arr[i+5] instanceof MethodInsnNode m3 && "java/util/stream/Stream".equals(m3.owner) && "collect".equals(m3.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new LdcInsnNode(ldc.cst));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_GFX, "(Ljava/util/List;Ljava/lang/String;)Ljava/lang/String;", false));
                    mn.instructions.insertBefore(arr[i], rep);
                    for (int k = 0; k < 6; k++) mn.instructions.remove(arr[i + k]);
                    replaced++;
                    i += 5;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("GraphicsModule expected 1 stream join, got " + replaced);
        }

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_GFX, "(Ljava/util/List;Ljava/lang/String;)Ljava/lang/String;", null, null);
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNoDelim = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFGT, lNonEmpty));
        il.add(new LdcInsnNode(""));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNonEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, "java/lang/StringBuilder", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNoDelim));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNoDelim);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, "java/lang/StringBuilder", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, "java/lang/StringBuilder", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] targets = {
            "de/cheaterpaul/fallingleaves/leaves/mod/FallingLeafParticle.class",
            "me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin.class",
            "betteradvancements/common/gui/BetterAdvancementsScreen.class",
            "me/cominixo/betterf3/modules/GraphicsModule.class"
        };

        int pending = 0, already = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) { orig = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int changed;
                if (entry.endsWith("FallingLeafParticle.class")) changed = patchFallingLeaf(cn);
                else if (entry.endsWith("ParticleEngineAsyncMixin.class")) changed = patchParticleCore(cn);
                else if (entry.endsWith("BetterAdvancementsScreen.class")) changed = patchBetterAdvancements(cn);
                else changed = patchGraphicsModule(cn);

                if (changed == 0) {
                    already++;
                } else {
                    pending++;
                    if ("apply".equals(mode)) {
                        byte[] out = writeClass(cn);
                        verifyClass(out, entry);
                        Path dst = outDir.resolve(entry);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, out);
                    }
                }
            }
        }
        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already);
        if ("check".equals(mode) && pending > 0) System.exit(1);
    }
}
"""


def resolve_jar(arg: str | None) -> Path:
    if not arg:
        return DEFAULT_JAR
    p = Path(arg)
    if p.is_file():
        return p
    if p.is_dir():
        cand = p / JAR_NAME
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Cannot locate {JAR_NAME} from {arg}")


def compile_helper(tmp: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchClientQoLRework.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    rc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if rc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{rc.stderr}\n{rc.stdout}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def apply_jar(jar_path: Path, mode: str) -> int:
    with tempfile.TemporaryDirectory(prefix="cql_rework_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp)
        out_dir = tmp / "out"
        rc = subprocess.run([java, "-cp", cp, "PatchClientQoLRework", mode, str(jar_path), str(out_dir)], capture_output=True, text=True)
        print(rc.stdout.strip())
        if rc.stderr.strip():
            print(rc.stderr.strip(), file=sys.stderr)
        if mode == "check":
            return rc.returncode
        if rc.returncode != 0:
            return 2
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            f = out_dir / rel
            if f.is_file():
                replacements[rel] = f.read_bytes()
        if not replacements:
            return 0
        # Drop signatures when mutating jar
        with zipfile.ZipFile(jar_path, "r") as zf:
            has_sig = any(is_signature_entry(n) for n in zf.namelist())
        if has_sig:
            tmp_jar = jar_path.with_name(jar_path.name + ".nosig.tmp")
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
            os.replace(tmp_jar, jar_path)
        else:
            rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="cql_selftest_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1 = apply_jar(a, "apply")
        h1 = sha256_file(a)
        chk = apply_jar(a, "check")
        r2 = apply_jar(a, "apply")
        h2 = sha256_file(a)
        r3 = apply_jar(b, "apply")
        h3 = sha256_file(b)
        idem = (r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)
        det = (r3 == 0 and h1 == h3)
        # Negative test: corrupt a class missing target should fail with rc=2
        bad = tmp / "bad.jar"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("dummy.txt", b"x")
        neg = (apply_jar(bad, "apply") == 2)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            bad_jij = 0
            for info in z.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and bad_jij == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?")
    args = ap.parse_args()
    try:
        jar = resolve_jar(args.target)
        if args.self_test:
            return self_test(jar)
        return apply_jar(jar, "check" if args.check else "apply")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
