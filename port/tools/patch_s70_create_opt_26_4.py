#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimizer for Create-Suite-26.4.jar (s70-opt-10).

Post-#1356 (preserves BlockBreakingKineticBlockEntity.isBreakable negative/NaN hardness fix,
copycats @Unique silence, NativeEndSeaLayers.prepare() null-EndSeaPhysics early-return, and all
#1325-#1333 fixes). Zero overlap with patch_opt_create_26_4.py, s70-fix-9, or s70-vram-4 (zero
PNG/asset edits):

  1. dev/simulated_team/simulated/content/end_sea/EndSeaRenderer:
     - Pre-normalizes the 16 immutable LAYER_COLORS Vec3 constants once in <clinit> into
       oalgo$NORM_COLORS and removes 48x Vec3.normalize() (sqrt + new Vec3) allocations per frame
       in render(...).
  2. com/simibubi/create/content/kinetics/KineticNetwork:
     - remove(KineticBlockEntity): replaces members.keySet().stream().findFirst().map(lambda)
       with zero-alloc Iterator helper oalgo$markFirstDirty() (zero Stream/Optional/Boolean box/lambda).
  3. com/simibubi/create/content/trains/track/TrackVisual:
     - collectConnections(): replaces connections.values().stream().map(createInstance).filter(nonNull).forEach(add)
       with direct zero-stream Iterator loop (zero Stream + 3 lambdas per track block update/visual init).
  4. net/createmod/ponder/impl/client/gui/PonderUI:
     - renderWidgets(...): replaces IntStream.range(0, tagButtons.size()).forEach(9-arg capturing lambda)
       with indexed for-loop helper oalgo$renderTagButtons(...) invoking lambda$renderWidgets$3 directly
       (runs EVERY frame while Ponder GUI is open; zero IntStream/Spliterator/lambda allocs per frame).

Strict ASM invariants:
  - ClassReader.accept(cn, 0) ONLY (no EXPAND_FRAMES)
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (no COMPUTE_FRAMES)
  - Explicit FrameNode on every new branch target
  - CheckClassAdapter + BasicVerifier + duplicate (name, desc) check
  - Strips .SF/.RSA/.DSA/.EC, preserves ZIP_STORED on META-INF/jarjar/*.jar and META-INF/jars/*.jar
  - Deterministic, idempotent, atomic replace

Usage:
  py -3.14 -B port/tools/patch_s70_create_opt_26_4.py --check <jar_or_dir> [--asm-dir <path>]
  py -3.14 -B port/tools/patch_s70_create_opt_26_4.py --apply <jar_or_dir> [--asm-dir <path>]
Exit codes: 0 patched/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
MARKER = b"oalgo$s70CreateOpt"

TARGETS: list[tuple[str, str]] = [
    ("endsea_renderer", "dev/simulated_team/simulated/content/end_sea/EndSeaRenderer.class"),
    ("kinetic_net", "com/simibubi/create/content/kinetics/KineticNetwork.class"),
    ("track_visual", "com/simibubi/create/content/trains/track/TrackVisual.class"),
    ("ponder_ui", "net/createmod/ponder/impl/client/gui/PonderUI.class"),
]

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS70CreateOpt264 {
    static final String MARKER = "oalgo$s70CreateOpt";
    static final int PRIV_STAT_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    static final int PRIV_STAT_FIN_SYN = PRIV_STAT_SYN | Opcodes.ACC_FINAL;
    static final int PRIV_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(PRIV_STAT_FIN_SYN, MARKER, "Z", null, Boolean.TRUE));
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static void removeRange(InsnList list, AbstractInsnNode start, AbstractInsnNode endInclusive) {
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            list.remove(cur);
            if (cur == endInclusive) break;
            cur = nxt;
        }
    }

    // 1. EndSeaRenderer: pre-normalize LAYER_COLORS once in <clinit>
    static void patchEndSeaRenderer(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String vec3 = "net/minecraft/world/phys/Vec3";
        String vecArr = "[L" + vec3 + ";";
        cn.fields.add(new FieldNode(PRIV_STAT_FIN_SYN, "oalgo$NORM_COLORS", vecArr, null, null));

        MethodNode normFn = new MethodNode(PRIV_STAT_SYN, "oalgo$normalizeAll", "(" + vecArr + ")" + vecArr, null, null);
        {
            InsnList il = normFn.instructions;
            LabelNode loop = new LabelNode(), done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, vec3));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { vecArr, vecArr, Opcodes.INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, vec3, "normalize", "()L" + vec3 + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { vecArr, vecArr, Opcodes.INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(normFn);
        }

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        int clHits = 0;
        for (AbstractInsnNode n : clinit.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner) && "LAYER_COLORS".equals(fi.name)) {
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LAYER_COLORS", vecArr));
                add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$normalizeAll", "(" + vecArr + ")" + vecArr, false));
                add.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$NORM_COLORS", vecArr));
                clinit.instructions.insert(fi, add);
                clHits++;
                break;
            }
        }
        if (clHits != 1) throw new IllegalStateException("Expected 1 putstatic LAYER_COLORS in EndSeaRenderer.<clinit>");

        MethodNode render = requireMethod(cn, "render",
            "(Lfoundry/veil/api/event/VeilRenderLevelStageEvent$Stage;Lfoundry/veil/api/event/VeilRenderLevelStageEvent$Context;)V");
        int normRemoved = 0;
        for (AbstractInsnNode n : render.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && vec3.equals(mi.owner) && "normalize".equals(mi.name) && ("()L" + vec3 + ";").equals(mi.desc)) {
                AbstractInsnNode aaload = prevReal(mi.getPrevious());
                AbstractInsnNode irem = aaload != null ? prevReal(aaload.getPrevious()) : null;
                AbstractInsnNode arrlen = irem != null ? prevReal(irem.getPrevious()) : null;
                AbstractInsnNode gs2 = arrlen != null ? prevReal(arrlen.getPrevious()) : null;
                AbstractInsnNode iload = gs2 != null ? prevReal(gs2.getPrevious()) : null;
                AbstractInsnNode gs1 = iload != null ? prevReal(iload.getPrevious()) : null;
                if (aaload != null && aaload.getOpcode() == Opcodes.AALOAD
                        && gs1 instanceof FieldInsnNode f1 && "LAYER_COLORS".equals(f1.name)
                        && gs2 instanceof FieldInsnNode f2 && "LAYER_COLORS".equals(f2.name)) {
                    f1.name = "oalgo$NORM_COLORS";
                    f2.name = "oalgo$NORM_COLORS";
                    render.instructions.remove(mi);
                    normRemoved++;
                }
            }
        }
        if (normRemoved != 1) throw new IllegalStateException("Expected 1 LAYER_COLORS.normalize() in EndSeaRenderer.render, got " + normRemoved);
        addMarker(cn);
    }

    // 2. KineticNetwork.remove: zero-alloc Iterator replacing stream().findFirst().map(lambda)
    static void patchKineticNet(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String kbe = "com/simibubi/create/content/kinetics/base/KineticBlockEntity";
        MethodNode helper = new MethodNode(PRIV_SYN, "oalgo$markFirstDirty", "()V", null, null);
        {
            InsnList il = helper.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "members", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, kbe));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, kbe, "networkDirty", "Z"));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, "java/util/Iterator" }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(helper);
        }

        MethodNode rm = requireMethod(cn, "remove", "(L" + kbe + ";)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n : rm.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode ks = prevReal(mi.getPrevious());
                AbstractInsnNode gf = ks != null ? prevReal(ks.getPrevious()) : null;
                AbstractInsnNode al0 = gf != null ? prevReal(gf.getPrevious()) : null;
                if (al0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    start = al0;
                }
            } else if (start != null && n instanceof InsnNode in && in.getOpcode() == Opcodes.POP) {
                end = in;
                break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Could not find stream().findFirst().map().pop() in KineticNetwork.remove");
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$markFirstDirty", "()V", false));
        rm.instructions.insertBefore(start, rep);
        removeRange(rm.instructions, start, end);
        addMarker(cn);
    }

    // 3. TrackVisual.collectConnections: zero-stream Iterator loop
    static void patchTrackVisual(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String tbe = "com/simibubi/create/content/trains/track/TrackBlockEntity";
        String bc = "com/simibubi/create/content/trains/track/BezierConnection";
        String btv = "com/simibubi/create/content/trains/track/TrackVisual$BezierTrackVisual";
        MethodNode m = requireMethod(cn, "collectConnections", "()V");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode loop = new LabelNode(), done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "blockEntity", "L" + tbe + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, tbe, "connections", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, "java/util/Iterator" }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, bc));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "createInstance", "(L" + bc + ";)L" + btv + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, loop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "visuals", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, "java/util/Iterator" }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
    }

    // 4. PonderUI.renderWidgets: replace IntStream.range(0, tagButtons.size()).forEach(9-arg lambda)
    //    with static indexed loop helper calling lambda$renderWidgets$3 directly (zero alloc/frame!)
    static void patchPonderUi(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String mat = "org/joml/Matrix3x2fStack";
        String gfx = "net/minecraft/client/gui/GuiGraphicsExtractor";
        String lamDesc = "(L" + mat + ";IIZLjava/util/List;FFL" + gfx + ";I)V";
        String hDesc = "(IIL" + mat + ";IIZLjava/util/List;FFL" + gfx + ";)V";

        // Confirm lambda$renderWidgets$3 exists with exact descriptor
        requireMethod(cn, "lambda$renderWidgets$3", lamDesc);

        MethodNode h = new MethodNode(PRIV_SYN, "oalgo$renderTagButtons", hDesc, null, null);
        {
            // locals: 0=this, 1=start, 2=end, 3=mat, 4=mx, 5=my, 6=bool, 7=list, 8=f1, 9=f2, 10=gfx, 11=i
            InsnList il = h.instructions;
            LabelNode loop = new LabelNode(), done = new LabelNode();
            Object[] locals = new Object[] {
                cn.name, Opcodes.INTEGER, Opcodes.INTEGER, mat,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "java/util/List", Opcodes.FLOAT, Opcodes.FLOAT, gfx,
                Opcodes.INTEGER
            };
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.FLOAD, 8));
            il.add(new VarInsnNode(Opcodes.FLOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$renderWidgets$3", lamDesc, false));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        MethodNode rw = requireMethod(cn, "renderWidgets", "(L" + gfx + ";IIF)V");
        AbstractInsnNode rangeCall = null, indyCall = null, forEachCall = null;
        for (AbstractInsnNode n : rw.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/util/stream/IntStream".equals(mi.owner) && "range".equals(mi.name)) {
                // Verify the following InvokeDynamic matches our 9-arg tag button lambda
                AbstractInsnNode cur = nextReal(mi.getNext());
                for (int i = 0; i < 12 && cur != null; i++, cur = nextReal(cur.getNext())) {
                    if (cur instanceof InvokeDynamicInsnNode indy
                            && indy.desc.endsWith(")Ljava/util/function/IntConsumer;")
                            && indy.desc.contains(mat)
                            && indy.desc.contains(gfx)) {
                        AbstractInsnNode fe = nextReal(indy.getNext());
                        if (fe instanceof MethodInsnNode fem && "java/util/stream/IntStream".equals(fem.owner) && "forEach".equals(fem.name)) {
                            rangeCall = mi;
                            indyCall = indy;
                            forEachCall = fem;
                            break;
                        }
                    }
                }
                if (rangeCall != null) break;
            }
        }
        if (rangeCall == null || indyCall == null || forEachCall == null) {
            throw new IllegalStateException("Could not find tagButtons IntStream.range().forEach() in PonderUI.renderWidgets");
        }
        // Stack right before rangeCall: [0, size]
        // Insert aload 0; swap2? Simpler: remove rangeCall, insert `istore 19; istore 18`? No — don't touch FrameNode locals!
        // Instead remove rangeCall and load start/end via a clean stack order:
        // Wait: before rangeCall we have `[iconst_0, aload_0, getfield tagButtons, List.size()]`.
        // Putting `aload_0` before `iconst_0` puts `[this, 0, size, this, mat, ...]` — wait `this` is pushed twice!
        // Even cleaner: static helper `(II, this, mat, ...)` matches the EXACT stack produced by existing instructions!
        h.access = PRIV_STAT_SYN;
        h.name = "oalgo$renderTagButtonsStatic";
        h.desc = "(IIL" + cn.name + ";L" + mat + ";IIZLjava/util/List;FFL" + gfx + ";)V";
        h.instructions.clear();
        {
            // locals: 0=start, 1=end, 2=self, 3=mat, 4=mx, 5=my, 6=bool, 7=list, 8=f1, 9=f2, 10=gfx, 11=i
            InsnList il = h.instructions;
            LabelNode loop = new LabelNode(), done = new LabelNode();
            Object[] locals = new Object[] {
                Opcodes.INTEGER, Opcodes.INTEGER, cn.name, mat,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "java/util/List", Opcodes.FLOAT, Opcodes.FLOAT, gfx,
                Opcodes.INTEGER
            };
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.FLOAD, 8));
            il.add(new VarInsnNode(Opcodes.FLOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$renderWidgets$3", lamDesc, false));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        rw.instructions.remove(rangeCall);
        rw.instructions.remove(indyCall);
        rw.instructions.set(forEachCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, h.name, h.desc, false));
        addMarker(cn);
    }

    static byte[] verifyAndWrite(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader vr = new ClassReader(out);
        vr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, 0);
        Set<String> seenF = new HashSet<>();
        for (FieldNode f : vcn.fields) {
            if (!seenF.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + vcn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> seenM = new HashSet<>();
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if (!seenM.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + vcn.name + "." + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        ClassReader cr = new ClassReader(Files.readAllBytes(inPath));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        switch (mode) {
            case "endsea_renderer" -> patchEndSeaRenderer(cn);
            case "kinetic_net" -> patchKineticNet(cn);
            case "track_visual" -> patchTrackVisual(cn);
            case "ponder_ui" -> patchPonderUi(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        byte[] out = verifyAndWrite(cr, cn);
        Files.write(outPath, out);
        System.out.println("PATCHED " + mode + " " + cn.name + " (" + out.length + "B)");
    }
}
"""


def resolve_jar(target: str) -> Path | None:
    p = Path(target)
    if p.is_file():
        return p
    if p.is_dir():
        cand = p / TARGET_JAR_NAME
        if cand.is_file():
            return cand
    return None


def check_jar(jar_path: Path) -> tuple[int, list[str]]:
    pending: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for _, cls in TARGETS:
            if cls not in names:
                pending.append(f"MISSING_CLASS: {cls}")
            elif MARKER not in zf.read(cls):
                pending.append(f"UNPATCHED: {cls}")
    return (0 if not pending else 1), pending


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    rc, pending = check_jar(jar_path)
    if rc == 0:
        print(f"ALREADY_APPLIED: {jar_path.name}")
        return 0
    if any(p.startswith("MISSING_CLASS:") for p in pending):
        print("\n".join(pending), file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="s70_create_opt_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70CreateOpt264.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], check=True)
        run_cp = f"{tdir}{os.pathsep}{asm_cp}"
        with zipfile.ZipFile(jar_path, "r") as zin:
            for mode, cls in TARGETS:
                raw = zin.read(cls)
                if MARKER in raw:
                    continue
                in_c = tdir / "in.class"
                out_c = tdir / "out.class"
                in_c.write_bytes(raw)
                res = subprocess.run(
                    [java, "-cp", run_cp, "PatchS70CreateOpt264", mode, str(in_c), str(out_c)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                if res.returncode != 0:
                    print(res.stdout, file=sys.stderr)
                    print(res.stderr, file=sys.stderr)
                    return 2
                print("  " + res.stdout.strip())
                replacements[cls] = out_c.read_bytes()

    if not replacements:
        print(f"ALREADY_APPLIED: {jar_path.name}")
        return 0

    fd, tmp_name = tempfile.mkstemp(dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".oalgo_tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        before = sha256_file(jar_path)
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", allowZip64=True) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen or is_signature_entry(fn):
                    continue
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                fn_low = fn.lower()
                is_jij = (fn_low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and fn_low.endswith(".jar"))
                ctype = zipfile.ZIP_STORED if (info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                zi.compress_type = ctype
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b"" if ctype == zipfile.ZIP_STORED else info.extra
                zout.writestr(zi, data, compress_type=ctype)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    post_rc, post_pending = check_jar(jar_path)
    if post_rc != 0:
        print(f"POST-CHECK FAILED: {post_pending}", file=sys.stderr)
        return 2
    after = sha256_file(jar_path)
    print(f"PATCHED {jar_path.name} ({len(replacements)} classes) sha256 {before[:16]} -> {after[:16]}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", metavar="JAR_OR_DIR")
    grp.add_argument("--apply", metavar="JAR_OR_DIR")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args(argv)

    jar = resolve_jar(args.check or args.apply)
    if jar is None:
        print(f"ERROR: {TARGET_JAR_NAME} not found at {args.check or args.apply}", file=sys.stderr)
        return 2
    if args.check:
        rc, pending = check_jar(jar)
        if rc == 0:
            print(f"CHECK OK: {jar.name} ({len(TARGETS)}/{len(TARGETS)} classes)")
            return 0
        print(f"CHECK PENDING: {jar.name} ({len(pending)}/{len(TARGETS)})")
        for p in pending:
            print("  " + p)
        return 1
    return apply_jar(jar, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
