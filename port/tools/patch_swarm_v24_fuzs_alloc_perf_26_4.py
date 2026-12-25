#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Fuzs-Suite-26.4.jar hot-path allocations.

Targets `Fuzs-Suite-26.4.jar` (canonical: `C:\\oalgocraft\\_release_staging\\v1.0.15\\mods\\`):
  1. `EndersoulFragmentRenderer.extractRenderState`:
     Replaces per-frame `Arrays.stream(stickRotations).map(a -> Arrays.copyOf(a, a.length)).toArray(...)`
     with `oalgo$copyStickRotations(float[][], float[][])`, reusing `reusedState.stickRotations`
     whenever outer and inner array lengths match (zero heap alloc per frame in steady state).
  2. `DisplayEntry.getRelativeRemainingTicks(Collection, float)`:
     Replaces per-frame `values.stream().mapToDouble(...).average().orElse(0.0) * values.size()`
     with a zero-stream loop (eliminates Stream, lambda, DoubleStream, and OptionalDouble).
  3. `DrawEntriesHandler.renderPickUpEntries`:
     - Replaces `values.stream().mapToInt(e -> e.getEntryWidth(font)).max().orElse(0)` with
       zero-stream `oalgo$maxWidth(Collection, Font)`.
     - Eliminates per-frame `new ArrayList(collector.values()).reversed()` allocation when
       `!anchorPoint.isTop()` by reusing a cleared `oalgo$reversedBuf` `ArrayList` and clearing
       it on exit (zero Entry retention / zero leak).
     - Caches `PickUpNotifier.CONFIG.get(ClientConfig.class)` in a local variable instead of
       performing up to 5+ lookups per rendered frame.
  4. `MutantMonster.aiStep`:
     Replaces `BlockPos.betweenClosed(minX..maxZ).iterator()` with a zero-alloc nested `(x, y, z)`
     loop using a single `BlockPos.MutableBlockPos` (`oalgo$breakNearbyLeaves`).

Preserves all prior patches (incl. `patch_swarm_p2j_fuzs_throwable_26_4.py` and
`patch_swarm_v23_mutantmonsters_nan_26_4.py`). Uses `ClassReader.EXPAND_FRAMES`,
`ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames (never `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Fuzs-Suite-26.4.jar")

TARGET_CLASSES = (
    "fuzs/mutantmonsters/common/client/renderer/entity/EndersoulFragmentRenderer.class",
    "fuzs/pickupnotifier/common/client/gui/entry/DisplayEntry.class",
    "fuzs/pickupnotifier/common/client/handler/DrawEntriesHandler.class",
    "fuzs/mutantmonsters/common/world/entity/mutant/MutantMonster.class",
)

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchFuzsAllocPerf {
    static final String FRAG_CLS = "fuzs/mutantmonsters/common/client/renderer/entity/EndersoulFragmentRenderer";
    static final String FRAG_STATE = "fuzs/mutantmonsters/common/client/renderer/entity/state/EndersoulFragmentRenderState";
    static final String FRAG_ENTITY = "fuzs/mutantmonsters/common/world/entity/EndersoulFragment";
    static final String DISP_CLS = "fuzs/pickupnotifier/common/client/gui/entry/DisplayEntry";
    static final String DRAW_CLS = "fuzs/pickupnotifier/common/client/handler/DrawEntriesHandler";
    static final String CFG_HOLDER = "fuzs/puzzleslib/common/api/config/v3/ConfigHolder";
    static final String CFG_CORE = "fuzs/puzzleslib/common/api/config/v3/ConfigCore";
    static final String CFG_CLS = "fuzs/pickupnotifier/common/config/ClientConfig";
    static final String MUTANT_CLS = "fuzs/mutantmonsters/common/world/entity/mutant/MutantMonster";

    static final String M_COPY_STICKS = "oalgo$copyStickRotations";
    static final String M_MAX_WIDTH = "oalgo$maxWidth";
    static final String M_FILL_REV = "oalgo$fillReversed";
    static final String M_BREAK_LEAVES = "oalgo$breakNearbyLeaves";
    static final String F_REV_BUF = "oalgo$reversedBuf";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    // 1. EndersoulFragmentRenderer.extractRenderState
    static byte[] patchFragRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_COPY_STICKS)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "extractRenderState",
            "(L" + FRAG_ENTITY + ";L" + FRAG_STATE + ";F)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "net/minecraft/client/renderer/entity/EntityRenderer",
            "extractRenderState",
            "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/client/renderer/entity/state/EntityRenderState;F)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FRAG_ENTITY, "stickRotations", "[[F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FRAG_STATE, "stickRotations", "[[F"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FRAG_CLS, M_COPY_STICKS, "([[F[[F)[[F", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, FRAG_STATE, "stickRotations", "[[F"));
        il.add(new InsnNode(Opcodes.RETURN));

        // private static float[][] oalgo$copyStickRotations(float[][] src, float[][] dst)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_COPY_STICKS, "([[F[[F)[[F", null, null);
        InsnList hl = helper.instructions;
        LabelNode lAllocOuter = new LabelNode();
        LabelNode lHaveOuter = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lRowOk = new LabelNode();
        LabelNode lRowNonNull = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 2)); // n = src.length
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lAllocOuter));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lHaveOuter));

        hl.add(lAllocOuter);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "[F"));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));

        hl.add(lHaveOuter);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER}, new Object[]{}));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i = 0

        hl.add(lLoop);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new InsnNode(Opcodes.AALOAD));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 4)); // row = src[i]
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lRowNonNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new InsnNode(Opcodes.ACONST_NULL));
        hl.add(new InsnNode(Opcodes.AASTORE));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        hl.add(lRowNonNull);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER, Opcodes.INTEGER, "[F"}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new InsnNode(Opcodes.AALOAD));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 5)); // drow = dst[i]
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lRowOk));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        LabelNode lCopy = new LabelNode();
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lCopy));

        hl.add(lRowOk);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER, Opcodes.INTEGER, "[F", "[F"}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hl.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_FLOAT));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new InsnNode(Opcodes.AASTORE));

        hl.add(lCopy);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER, Opcodes.INTEGER, "[F", "[F"}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hl.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));

        hl.add(lNext);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hl.add(new IincInsnNode(3, 1));
        hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hl.add(lDone);
        hl.add(fNew(new Object[]{"[[F", "[[F", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(helper);
        return emitVerified(cn);
    }

    // 2. DisplayEntry.getRelativeRemainingTicks(Collection, float)
    static byte[] patchDisplayEntry(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "getRelativeRemainingTicks", "(Ljava/util/Collection;F)D");
        boolean already = true;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("stream")) { already = false; break; }
        }
        if (already) return null;
        if (checkOnly) return new byte[0];

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.DSTORE, 2)); // sum = 0.0
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lLoop);
        il.add(fNew(new Object[]{"java/util/Collection", Opcodes.FLOAT, Opcodes.DOUBLE, "java/util/Iterator"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DISP_CLS));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DISP_CLS, "getRelativeRemainingTicks", "(F)F", false));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new InsnNode(Opcodes.SWAP)); // Wait: double is 2 slots! Use DSTORE/DLOAD cleanly instead!
        il.clear();

        // Clean zero-swap version: sum += 1.0 - entry.getRelativeRemainingTicks(partialTick)
        LabelNode lLoop2 = new LabelNode();
        LabelNode lDone2 = new LabelNode();
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.DSTORE, 2)); // sum
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lLoop2);
        il.add(fNew(new Object[]{"java/util/Collection", Opcodes.FLOAT, Opcodes.DOUBLE, "java/util/Iterator"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone2));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DISP_CLS));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DISP_CLS, "getRelativeRemainingTicks", "(F)F", false));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));
        il.add(lDone2);
        il.add(fNew(new Object[]{"java/util/Collection", Opcodes.FLOAT, Opcodes.DOUBLE, "java/util/Iterator"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new InsnNode(Opcodes.DRETURN));

        return emitVerified(cn);
    }

    // 3. DrawEntriesHandler.renderPickUpEntries
    static byte[] patchDrawEntries(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_MAX_WIDTH)) return null;
        if (checkOnly) return new byte[0];

        if (!hasField(cn, F_REV_BUF)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_REV_BUF, "Ljava/util/ArrayList;", null, null));
            // Initialize in <init>
            MethodNode init = findMethod(cn, "<init>", "()V");
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pre.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    pre.add(new InsnNode(Opcodes.DUP));
                    pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                    pre.add(new FieldInsnNode(Opcodes.PUTFIELD, DRAW_CLS, F_REV_BUF, "Ljava/util/ArrayList;"));
                    init.instructions.insertBefore(n, pre);
                    break;
                }
            }
        }

        MethodNode mn = findMethod(cn, "renderPickUpEntries",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/DeltaTracker;)V");

        // Replace: new ArrayList(values).reversed() -> oalgo$fillReversed(this.oalgo$reversedBuf, values)
        int replacedRev = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode a1 = ti.getNext(); // DUP
                AbstractInsnNode a2 = a1 != null ? a1.getNext() : null; // ALOAD 9
                AbstractInsnNode a3 = a2 != null ? a2.getNext() : null; // INVOKESPECIAL ArrayList.<init>(Collection)
                AbstractInsnNode a4 = a3 != null ? a3.getNext() : null; // INVOKEVIRTUAL ArrayList.reversed()List
                if (a1 != null && a1.getOpcode() == Opcodes.DUP
                    && a2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD
                    && a3 instanceof MethodInsnNode mi && mi.owner.equals("java/util/ArrayList") && mi.name.equals("<init>")
                    && a4 instanceof MethodInsnNode mr && mr.name.equals("reversed")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, DRAW_CLS, F_REV_BUF, "Ljava/util/ArrayList;"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, v.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DRAW_CLS, M_FILL_REV, "(Ljava/util/ArrayList;Ljava/util/Collection;)Ljava/util/List;", false));
                    mn.instructions.insertBefore(ti, rep);
                    mn.instructions.remove(ti);
                    mn.instructions.remove(a1);
                    mn.instructions.remove(a2);
                    mn.instructions.remove(a3);
                    mn.instructions.remove(a4);
                    replacedRev++;
                    break;
                }
            }
        }
        if (replacedRev != 1) throw new IllegalStateException("Expected 1 ArrayList.reversed() site, got " + replacedRev);

        // Replace: values.stream().mapToInt(...).max().orElse(0) -> oalgo$maxWidth(values, font)
        int replacedStream = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection") && mi.name.equals("stream")) {
                AbstractInsnNode cur = mi.getNext();
                List<AbstractInsnNode> del = new ArrayList<>();
                del.add(mi);
                boolean found = false;
                for (int k = 0; k < 12 && cur != null; k++) {
                    AbstractInsnNode nx = cur.getNext();
                    del.add(cur);
                    if (cur instanceof MethodInsnNode m2 && m2.owner.equals("java/util/OptionalInt") && m2.name.equals("orElse")) {
                        found = true;
                        break;
                    }
                    cur = nx;
                }
                if (found) {
                    AbstractInsnNode anchor = del.get(0);
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3)); // font
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DRAW_CLS, M_MAX_WIDTH, "(Ljava/util/Collection;Lnet/minecraft/client/gui/Font;)I", false));
                    mn.instructions.insertBefore(anchor, rep);
                    for (AbstractInsnNode d : del) mn.instructions.remove(d);
                    replacedStream++;
                    break;
                }
            }
        }
        if (replacedStream != 1) throw new IllegalStateException("Expected 1 stream().mapToInt().max() site, got " + replacedStream);

        // Cache ClientConfig in local 23 instead of repeating PickUpNotifier.CONFIG.get(ClientConfig.class)
        int cfgLocal = 23;
        int cfgCount = 0;
        // Prepend: ClientConfig cfg = (ClientConfig) PickUpNotifier.CONFIG.get(ClientConfig.class);
        InsnList cfgInit = new InsnList();
        cfgInit.add(new FieldInsnNode(Opcodes.GETSTATIC, "fuzs/pickupnotifier/common/PickUpNotifier", "CONFIG", "L" + CFG_HOLDER + ";"));
        cfgInit.add(new LdcInsnNode(Type.getType("L" + CFG_CLS + ";")));
        cfgInit.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CFG_HOLDER, "get", "(Ljava/lang/Class;)L" + CFG_CORE + ";", true));
        cfgInit.add(new TypeInsnNode(Opcodes.CHECKCAST, CFG_CLS));
        cfgInit.add(new VarInsnNode(Opcodes.ASTORE, cfgLocal));
        // Insert after the initial isEmpty() early return!
        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN && insertAfter == null) {
                insertAfter = n.getNext();
                break;
            }
        }
        if (insertAfter == null) throw new IllegalStateException("Could not find early RETURN in renderPickUpEntries");
        // Skip past label/frame
        AbstractInsnNode firstBody = insertAfter;
        while (firstBody != null && (firstBody instanceof LabelNode || firstBody instanceof LineNumberNode || firstBody instanceof FrameNode)) {
            firstBody = firstBody.getNext();
        }
        // Append cfgLocal to every FrameNode AFTER cfgInit!
        boolean afterCfg = false;
        mn.instructions.insertBefore(firstBody, cfgInit);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n == firstBody) afterCfg = true;
            if (!afterCfg) continue;
            if (n instanceof FrameNode fn && (fn.type == Opcodes.F_NEW || fn.type == Opcodes.F_FULL)) {
                List<Object> locs = new ArrayList<>(fn.local);
                while (locs.size() < cfgLocal) locs.add(Opcodes.TOP);
                locs.add(CFG_CLS);
                fn.local = locs;
            }
        }
        // Replace every repeated CONFIG.get(ClientConfig.class) CHECKCAST ClientConfig with ALOAD cfgLocal
        AbstractInsnNode cur = firstBody;
        while (cur != null) {
            AbstractInsnNode nx = cur.getNext();
            if (cur instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("fuzs/pickupnotifier/common/PickUpNotifier") && fi.name.equals("CONFIG")) {
                AbstractInsnNode p1 = cur.getNext();
                while (p1 instanceof LineNumberNode || p1 instanceof LabelNode) p1 = p1.getNext();
                AbstractInsnNode p2 = p1 != null ? p1.getNext() : null;
                while (p2 instanceof LineNumberNode || p2 instanceof LabelNode) p2 = p2.getNext();
                AbstractInsnNode p3 = p2 != null ? p2.getNext() : null;
                while (p3 instanceof LineNumberNode || p3 instanceof LabelNode) p3 = p3.getNext();
                if (p1 instanceof LdcInsnNode && p2 instanceof MethodInsnNode pm && pm.name.equals("get")
                    && p3 instanceof TypeInsnNode pt && pt.getOpcode() == Opcodes.CHECKCAST && pt.desc.equals(CFG_CLS)) {
                    nx = p3.getNext();
                    mn.instructions.insertBefore(cur, new VarInsnNode(Opcodes.ALOAD, cfgLocal));
                    mn.instructions.remove(cur);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p3);
                    cfgCount++;
                }
            }
            cur = nx;
        }
        if (cfgCount < 5) throw new IllegalStateException("Expected >=5 repeated CONFIG.get sites, got " + cfgCount);

        // Clear oalgo$reversedBuf before final RETURN
        AbstractInsnNode lastRet = mn.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
        if (lastRet == null) throw new IllegalStateException("Missing final RETURN");
        InsnList clr = new InsnList();
        clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clr.add(new FieldInsnNode(Opcodes.GETFIELD, DRAW_CLS, F_REV_BUF, "Ljava/util/ArrayList;"));
        clr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        mn.instructions.insertBefore(lastRet, clr);

        // Remove stale dead local variable table so BasicVerifier/JVM stay crisp
        mn.localVariables = null;

        // Add helper: private static int oalgo$maxWidth(Collection, Font)
        MethodNode mMax = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_MAX_WIDTH, "(Ljava/util/Collection;Lnet/minecraft/client/gui/Font;)I", null, null);
        InsnList ml = mMax.instructions;
        LabelNode lmLoop = new LabelNode(), lmNext = new LabelNode(), lmDone = new LabelNode();
        ml.add(new InsnNode(Opcodes.ICONST_0));
        ml.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ml.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ml.add(lmLoop);
        ml.add(fNew(new Object[]{"java/util/Collection", "net/minecraft/client/gui/Font", Opcodes.INTEGER, "java/util/Iterator"}, new Object[]{}));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ml.add(new JumpInsnNode(Opcodes.IFEQ, lmDone));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ml.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ml.add(new TypeInsnNode(Opcodes.CHECKCAST, DISP_CLS));
        ml.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ml.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DISP_CLS, "getEntryWidth", "(Lnet/minecraft/client/gui/Font;)I", false));
        ml.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ml.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ml.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ml.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lmNext));
        ml.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ml.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ml.add(lmNext);
        ml.add(fNew(new Object[]{"java/util/Collection", "net/minecraft/client/gui/Font", Opcodes.INTEGER, "java/util/Iterator", Opcodes.INTEGER}, new Object[]{}));
        ml.add(new JumpInsnNode(Opcodes.GOTO, lmLoop));
        ml.add(lmDone);
        ml.add(fNew(new Object[]{"java/util/Collection", "net/minecraft/client/gui/Font", Opcodes.INTEGER, "java/util/Iterator"}, new Object[]{}));
        ml.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ml.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mMax);

        // Add helper: private static List oalgo$fillReversed(ArrayList buf, Collection src)
        MethodNode mRev = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_FILL_REV, "(Ljava/util/ArrayList;Ljava/util/Collection;)Ljava/util/List;", null, null);
        InsnList rl = mRev.instructions;
        LabelNode lrLoop = new LabelNode(), lrDone = new LabelNode();
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false));
        rl.add(new InsnNode(Opcodes.POP));
        rl.add(new InsnNode(Opcodes.ICONST_0));
        rl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        rl.add(new InsnNode(Opcodes.ICONST_1));
        rl.add(new InsnNode(Opcodes.ISUB));
        rl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        rl.add(lrLoop);
        rl.add(fNew(new Object[]{"java/util/ArrayList", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lrDone));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        rl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        rl.add(new InsnNode(Opcodes.POP));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        rl.add(new InsnNode(Opcodes.POP));
        rl.add(new IincInsnNode(2, 1));
        rl.add(new IincInsnNode(3, -1));
        rl.add(new JumpInsnNode(Opcodes.GOTO, lrLoop));
        rl.add(lrDone);
        rl.add(fNew(new Object[]{"java/util/ArrayList", "java/util/Collection", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        rl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mRev);

        return emitVerified(cn);
    }

    // 4. MutantMonster.aiStep
    static byte[] patchMutantMonster(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_BREAK_LEAVES)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "aiStep", "()V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/monster/Monster", "aiStep", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTANT_CLS, "isAlive", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTANT_CLS, "getTarget", "()Lnet/minecraft/world/entity/LivingEntity;", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTANT_CLS, "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MUTANT_CLS, "horizontalCollision", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "fuzs/puzzleslib/common/api/util/v1/EntityHelper", "isMobGriefingAllowed",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUTANT_CLS, M_BREAK_LEAVES, "(Lnet/minecraft/server/level/ServerLevel;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTANT_CLS, "onGround", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTANT_CLS, "jumpFromGround", "()V", false));
        il.add(lEnd);
        il.add(fNew(new Object[]{MUTANT_CLS}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        // private boolean oalgo$breakNearbyLeaves(ServerLevel level)
        MethodNode mbl = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            M_BREAK_LEAVES, "(Lnet/minecraft/server/level/ServerLevel;)Z", null, null);
        InsnList bl = mbl.instructions;
        LabelNode lx = new LabelNode(), ly = new LabelNode(), lz = new LabelNode();
        LabelNode lzNext = new LabelNode(), lyNext = new LabelNode(), lxDone = new LabelNode();
        bl.add(new InsnNode(Opcodes.ICONST_0));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 2)); // broke = false
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUTANT_CLS, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        bl.add(new LdcInsnNode(0.2D));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        bl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minX", "D"));
        bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 4));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minY", "D"));
        bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 5));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minZ", "D"));
        bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 6));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxX", "D"));
        bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 7));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxY", "D"));
        bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 8));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxZ", "D"));
        bl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 9));
        bl.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        bl.add(new InsnNode(Opcodes.DUP));
        bl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        bl.add(new VarInsnNode(Opcodes.ASTORE, 10));

        Object[] fLoc = new Object[]{MUTANT_CLS, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
            "net/minecraft/world/phys/AABB", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        bl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 11)); // x = minX
        bl.add(lx);
        bl.add(fNew(new Object[]{MUTANT_CLS, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
            "net/minecraft/world/phys/AABB", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER}, new Object[]{}));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        bl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lxDone));

        bl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 12)); // y = minY
        bl.add(ly);
        bl.add(fNew(new Object[]{MUTANT_CLS, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
            "net/minecraft/world/phys/AABB", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 8));
        bl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lyNext));

        bl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 13)); // z = minZ
        bl.add(lz);
        bl.add(fNew(fLoc, new Object[]{}));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 13));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        bl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lzNext));

        bl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 13));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
            "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        bl.add(new InsnNode(Opcodes.POP));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock",
            "()Lnet/minecraft/world/level/block/Block;", false));
        bl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/block/LeavesBlock"));
        LabelNode lSkip = new LabelNode();
        bl.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 10));
        bl.add(new InsnNode(Opcodes.ICONST_1));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "destroyBlock",
            "(Lnet/minecraft/core/BlockPos;ZLnet/minecraft/world/entity/Entity;)Z", false));
        bl.add(new InsnNode(Opcodes.IOR));
        bl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        bl.add(lSkip);
        bl.add(fNew(fLoc, new Object[]{}));
        bl.add(new IincInsnNode(13, 1));
        bl.add(new JumpInsnNode(Opcodes.GOTO, lz));

        bl.add(lzNext);
        bl.add(fNew(new Object[]{MUTANT_CLS, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
            "net/minecraft/world/phys/AABB", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        bl.add(new IincInsnNode(12, 1));
        bl.add(new JumpInsnNode(Opcodes.GOTO, ly));

        bl.add(lyNext);
        bl.add(fNew(new Object[]{MUTANT_CLS, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
            "net/minecraft/world/phys/AABB", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER}, new Object[]{}));
        bl.add(new IincInsnNode(11, 1));
        bl.add(new JumpInsnNode(Opcodes.GOTO, lx));

        bl.add(lxDone);
        bl.add(fNew(new Object[]{MUTANT_CLS, "net/minecraft/server/level/ServerLevel", Opcodes.INTEGER,
            "net/minecraft/world/phys/AABB", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER}, new Object[]{}));
        bl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bl.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(mbl);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path workDir = Path.of(args[1]);
        String[] names = {
            "fuzs/mutantmonsters/common/client/renderer/entity/EndersoulFragmentRenderer.class",
            "fuzs/pickupnotifier/common/client/gui/entry/DisplayEntry.class",
            "fuzs/pickupnotifier/common/client/handler/DrawEntriesHandler.class",
            "fuzs/mutantmonsters/common/world/entity/mutant/MutantMonster.class"
        };
        int pending = 0, already = 0;
        for (int i = 0; i < names.length; i++) {
            Path p = workDir.resolve("in_" + i + ".class");
            byte[] data = Files.readAllBytes(p);
            byte[] out = switch (i) {
                case 0 -> patchFragRenderer(data, checkOnly);
                case 1 -> patchDisplayEntry(data, checkOnly);
                case 2 -> patchDrawEntries(data, checkOnly);
                case 3 -> patchMutantMonster(data, checkOnly);
                default -> throw new AssertionError();
            };
            if (out == null) {
                already++;
            } else {
                pending++;
                if (!checkOnly) Files.write(workDir.resolve("out_" + i + ".class"), out);
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="fuzs_alloc_") as td:
        work = Path(td)
        src = work / "PatchFuzsAllocPerf.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for i, name in enumerate(TARGET_CLASSES):
                if name not in zf.namelist():
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {name} in {jar_path}")
                (work / f"in_{i}.class").write_bytes(zf.read(name))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchFuzsAllocPerf", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchFuzsAllocPerf failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        parts = dict(tok.split("=") for tok in line.split()[1:])
        pending = int(parts["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, name in enumerate(TARGET_CLASSES):
                op = work / f"out_{i}.class"
                if op.exists():
                    replacements[name] = op.read_bytes()
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    if pending == 0:
        print(f"PATCHED {jar_path.name} (pending=0, already={len(TARGET_CLASSES)})")
        return 0
    print(f"UNPATCHED {jar_path.name} (pending={pending}, already={len(TARGET_CLASSES) - pending})")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="fuzs_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = apply_jar(a)
        chk = check_jar(a)
        h1 = sha256_file(a)
        rc2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)

        # Negative test: corrupt class missing precondition
        neg = False
        c = tdir / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(c, "w") as zout:
            for info in zin.infolist():
                if info.filename == TARGET_CLASSES[0]:
                    continue
                zout.writestr(info, zin.read(info.filename))
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)

        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={h1}")
        return 0 if (idem and det and neg and tz is None) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
