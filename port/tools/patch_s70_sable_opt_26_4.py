#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimizer for sable-neoforge-26.4-2.0.7.jar (s70-opt-10).

Complements (zero overlap with) #1308 patch_opt_sable_26_4.py, patch_opt_models_veil_etf_26_4.py
(nested veil), and s70-fix-10 patch_s70_sable_udp_26_4.py (SableUDPChannelHandlerClient.channelRead0):

  1. dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem:
     - sendMovementUpdates: empty fast-path when allSubLevels, currentlyUpdatingPlayers, and plugins
       are empty (just increments interpolationTick and returns; skips new Object2ObjectOpenHashMap(),
       System.currentTimeMillis(), pluginNeededPlayers.clear(), and 4 iterators per tick across all
       48+ idle dimensions = ~960+ allocs/sec saved).
     - sendBoundsUpdates: early-return when allSubLevels is empty (skips Iterator alloc per tick/dim).
  2. dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem:
     - tick: replaces empty allSubLevels.iterator() with Collections.emptyIterator() singleton.
     - updatePose: reuses instance field oalgo$tempQuat (eliminates new Quaterniond() per sub-level
       per physics substep; safe single server thread per level, difference() overwrites all 4 fields).
     - handleBlockChange: replaces SectionPos.chunk() + SubLevelContainer.getPlot(ChunkPos) with
       container.getPlot(sectionPos.x(), sectionPos.z()) (eliminates new ChunkPos on every block
       change across the entire server!).
  3. dev/ryanhcode/sable/network/udp/SableUDPServer:
     - sendPings: reuses static singleton SableUDPClientboundKeepAlivePacket (stateless empty record).
  4. dev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket:
     - lambda$handleClient$0: reuses static singleton SableUDPServerboundAlivePacket.
     - lambda$static$1: reuses static singleton SableUDPClientboundKeepAlivePacket on decode.
  5. dev/ryanhcode/sable/network/packets/udp/SableUDPServerboundAlivePacket:
     - lambda$static$1: reuses static singleton SableUDPServerboundAlivePacket on decode.
  6. dev/ryanhcode/sable/sublevel/water_occlusion/ClientWaterOcclusionContainer:
     - addRegion: replaces BlockPos.betweenClosedStream(min, max).map(immutable).filter(occupied).toList()
       with direct (x, y, z) loop checking volume.getOccupied(x, y, z) before allocating BlockPos.

Strict ASM invariants:
  - ClassReader.accept(cn, 0) ONLY (no EXPAND_FRAMES)
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (no COMPUTE_FRAMES)
  - Explicit FrameNode on every new branch target
  - CheckClassAdapter + BasicVerifier + duplicate (name, desc) check
  - Strips .SF/.RSA/.DSA/.EC, preserves ZIP_STORED on META-INF/jarjar/*.jar and META-INF/jars/*.jar
  - Deterministic, idempotent, atomic replace

Usage:
  py -3.14 -B port/tools/patch_s70_sable_opt_26_4.py --check <jar_or_dir> [--asm-dir <path>]
  py -3.14 -B port/tools/patch_s70_sable_opt_26_4.py --apply <jar_or_dir> [--asm-dir <path>]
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

TARGET_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
MARKER = b"oalgo$s70SableOpt"

TARGETS: list[tuple[str, str]] = [
    ("tracking", "dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem.class"),
    ("physics", "dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem.class"),
    ("udp_server", "dev/ryanhcode/sable/network/udp/SableUDPServer.class"),
    ("keepalive_cb", "dev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket.class"),
    ("alive_sb", "dev/ryanhcode/sable/network/packets/udp/SableUDPServerboundAlivePacket.class"),
    ("water_occ", "dev/ryanhcode/sable/sublevel/water_occlusion/ClientWaterOcclusionContainer.class"),
]

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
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

public final class PatchS70SableOpt264 {
    static final String MARKER = "oalgo$s70SableOpt";
    static final String CONTAINER = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    static final String LEVEL_PLOT = "dev/ryanhcode/sable/sublevel/plot/LevelPlot";
    static final String SECTION_POS = "net/minecraft/core/SectionPos";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String QUATD = "org/joml/Quaterniond";
    static final String PKT_KA = "dev/ryanhcode/sable/network/packets/udp/SableUDPClientboundKeepAlivePacket";
    static final String PKT_ALIVE = "dev/ryanhcode/sable/network/packets/udp/SableUDPServerboundAlivePacket";
    static final String BBV3 = "dev/ryanhcode/sable/util/BoundedBitVolume3i";

    static final int PRIV_STAT_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    static final int PRIV_STAT_FIN_SYN = PRIV_STAT_SYN | Opcodes.ACC_FINAL;
    static final int PRIV_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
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

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static MethodNode renameToImpl(ClassNode cn, String name, String desc, String implName) {
        MethodNode orig = requireMethod(cn, name, desc);
        int wrapperAccess = orig.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC);
        orig.access = ((orig.access & Opcodes.ACC_STATIC) != 0 ? PRIV_STAT_SYN : PRIV_SYN);
        orig.name = implName;
        MethodNode wrapper = new MethodNode(wrapperAccess, name, desc, orig.signature,
            orig.exceptions == null ? null : orig.exceptions.toArray(new String[0]));
        cn.methods.add(cn.methods.indexOf(orig), wrapper);
        return wrapper;
    }

    static MethodNode addLazySingleton(ClassNode cn, String fieldName, String helperName, String targetInternal) {
        String desc = "L" + targetInternal + ";";
        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(PRIV_STAT_SYN, fieldName, desc, null, null));
        }
        if (hasMethod(cn, helperName, "()" + desc)) {
            return requireMethod(cn, helperName, "()" + desc);
        }
        MethodNode m = new MethodNode(PRIV_STAT_SYN, helperName, "()" + desc, null, null);
        InsnList il = m.instructions;
        LabelNode hit = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, desc));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new TypeInsnNode(Opcodes.NEW, targetInternal));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, targetInternal, "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, desc));
        il.add(hit);
        il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 1, new Object[] { targetInternal }));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(m);
        return m;
    }

    static int replaceNewNoArgWithHelper(MethodNode m, String targetInternal, String helperOwner, String helperName) {
        int replaced = 0;
        String desc = "()L" + targetInternal + ";";
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && targetInternal.equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                if (dup instanceof InsnNode && dup.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && targetInternal.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    m.instructions.insertBefore(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, helperOwner, helperName, desc, false));
                    m.instructions.remove(ti);
                    m.instructions.remove(dup);
                    m.instructions.remove(init);
                    replaced++;
                }
            }
        }
        return replaced;
    }

    // 1. SubLevelTrackingSystem: empty fast-paths in sendMovementUpdates & sendBoundsUpdates
    static void patchTracking(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String cDesc = "(L" + CONTAINER + ";)V";

        // sendBoundsUpdates: skip Iterator when allSubLevels is empty
        {
            MethodNode w = renameToImpl(cn, "sendBoundsUpdates", cDesc, "oalgo$sendBoundsUpdatesImpl");
            InsnList il = w.instructions;
            LabelNode run = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getAllSubLevels", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, run));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(run);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, CONTAINER }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$sendBoundsUpdatesImpl", cDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // sendMovementUpdates: skip Object2ObjectOpenHashMap + currentTimeMillis + clears when idle
        {
            MethodNode w = renameToImpl(cn, "sendMovementUpdates", cDesc, "oalgo$sendMovementUpdatesImpl");
            InsnList il = w.instructions;
            LabelNode run = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getAllSubLevels", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, run));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "currentlyUpdatingPlayers", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, run));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "plugins", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, run));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "interpolationTick", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "interpolationTick", "I"));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(run);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { cn.name, CONTAINER }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$sendMovementUpdatesImpl", cDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        addMarker(cn);
    }

    // 2. SubLevelPhysicsSystem: empty iterator, reused Quaterniond, zero-ChunkPos handleBlockChange
    static void patchPhysics(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 2a. Helper: oalgo$iterIfNonEmpty(List) -> Iterator (returns Collections.emptyIterator() when empty)
        MethodNode iterFn = new MethodNode(PRIV_STAT_SYN, "oalgo$iterIfNonEmpty", "(Ljava/util/List;)Ljava/util/Iterator;", null, null);
        {
            InsnList il = iterFn.instructions;
            LabelNode nonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyIterator", "()Ljava/util/Iterator;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(nonEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "java/util/List" }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(iterFn);
        }

        MethodNode tick = requireMethod(cn, "tick", "(L" + CONTAINER + ";)V");
        int iterRep = 0;
        for (AbstractInsnNode n : tick.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(mi.owner)
                    && "iterator".equals(mi.name)
                    && "()Ljava/util/Iterator;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                if (prev instanceof MethodInsnNode pm && "getAllSubLevels".equals(pm.name)) {
                    tick.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$iterIfNonEmpty", "(Ljava/util/List;)Ljava/util/Iterator;", false));
                    iterRep++;
                    break;
                }
            }
        }
        if (iterRep != 1) {
            throw new IllegalStateException("Expected 1 getAllSubLevels().iterator() in SubLevelPhysicsSystem.tick, got " + iterRep);
        }

        // 2b. Reuse Quaterniond in updatePose (lazy instance field, single server thread per level)
        cn.fields.add(new FieldNode(PRIV_SYN, "oalgo$tempQuat", "L" + QUATD + ";", null, null));
        MethodNode qFn = new MethodNode(PRIV_SYN, "oalgo$tempQuat", "()L" + QUATD + ";", null, null);
        {
            InsnList il = qFn.instructions;
            LabelNode ok = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$tempQuat", "L" + QUATD + ";"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new TypeInsnNode(Opcodes.NEW, QUATD));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QUATD, "<init>", "()V", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.SWAP));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$tempQuat", "L" + QUATD + ";"));
            il.add(ok);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name }, 1, new Object[] { QUATD }));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(qFn);
        }

        MethodNode up = requireMethod(cn, "updatePose", "(Ldev/ryanhcode/sable/sublevel/ServerSubLevel;)V");
        int qRep = 0;
        for (AbstractInsnNode n : up.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && QUATD.equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode init = dup != null ? nextReal(dup.getNext()) : null;
                if (dup instanceof InsnNode && dup.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi
                        && QUATD.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$tempQuat", "()L" + QUATD + ";", false));
                    up.instructions.insertBefore(ti, rep);
                    up.instructions.remove(ti);
                    up.instructions.remove(dup);
                    up.instructions.remove(init);
                    qRep++;
                }
            }
        }
        if (qRep != 1) {
            throw new IllegalStateException("Expected 1 new Quaterniond() in SubLevelPhysicsSystem.updatePose, got " + qRep);
        }

        // 2c. Eliminate SectionPos.chunk() (new ChunkPos) in handleBlockChange
        MethodNode hbc = requireMethod(cn, "handleBlockChange",
            "(Lnet/minecraft/core/SectionPos;Lnet/minecraft/world/level/chunk/LevelChunkSection;IIILnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;)V");
        int chunkSlot = -1;
        MethodInsnNode chunkCall = null;
        MethodInsnNode getPlotCall = null;
        for (AbstractInsnNode n : hbc.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && SECTION_POS.equals(mi.owner) && "chunk".equals(mi.name)
                    && ("()L" + CHUNK_POS + ";").equals(mi.desc)) {
                AbstractInsnNode st = nextReal(mi.getNext());
                if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                    chunkCall = mi;
                    chunkSlot = vs.var;
                }
            } else if (n instanceof MethodInsnNode mi && CONTAINER.equals(mi.owner) && "getPlot".equals(mi.name)
                    && ("(L" + CHUNK_POS + ";)L" + LEVEL_PLOT + ";").equals(mi.desc)) {
                getPlotCall = mi;
            }
        }
        if (chunkCall == null || getPlotCall == null || chunkSlot < 0) {
            throw new IllegalStateException("Expected SectionPos.chunk() + getPlot(ChunkPos) in SubLevelPhysicsSystem.handleBlockChange");
        }
        // Verify chunkSlot is used ONLY at that single load before getPlotCall
        int slotUses = 0;
        AbstractInsnNode slotLoad = null;
        for (AbstractInsnNode n : hbc.instructions.toArray()) {
            if (n instanceof VarInsnNode v && v.var == chunkSlot) {
                slotUses++;
                if (v.getOpcode() == Opcodes.ALOAD) slotLoad = v;
            }
        }
        if (slotUses != 2 || slotLoad == null || nextReal(slotLoad.getNext()) != getPlotCall) {
            throw new IllegalStateException("Unexpected ChunkPos slot uses=" + slotUses + " in handleBlockChange");
        }
        AbstractInsnNode aloadSec = prevReal(chunkCall.getPrevious());
        if (!(aloadSec instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ALOAD && vs.var == 1)) {
            throw new IllegalStateException("Expected aload_1 before SectionPos.chunk() in handleBlockChange");
        }
        // Replace `aload_1; SectionPos.chunk()` -> `aconst_null` (keeps slot 8 null & local/frame untouched)
        hbc.instructions.remove(aloadSec);
        hbc.instructions.set(chunkCall, new InsnNode(Opcodes.ACONST_NULL));
        // Replace `aload 8; getPlot(ChunkPos)` -> `aload_1; SectionPos.x(); aload_1; SectionPos.z(); getPlot(II)`
        InsnList gp = new InsnList();
        gp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SECTION_POS, "x", "()I", false));
        gp.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SECTION_POS, "z", "()I", false));
        gp.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getPlot", "(II)L" + LEVEL_PLOT + ";", false));
        hbc.instructions.insertBefore(slotLoad, gp);
        hbc.instructions.remove(slotLoad);
        hbc.instructions.remove(getPlotCall);

        addMarker(cn);
    }

    // 3. SableUDPServer.sendPings: reuse singleton KeepAlive packet
    static void patchUdpServer(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addLazySingleton(cn, "oalgo$keepAliveInst", "oalgo$keepAlive", PKT_KA);
        MethodNode m = requireMethod(cn, "sendPings", "()V");
        int n = replaceNewNoArgWithHelper(m, PKT_KA, cn.name, "oalgo$keepAlive");
        if (n != 1) {
            throw new IllegalStateException("Expected 1 new KeepAlivePacket in SableUDPServer.sendPings, got " + n);
        }
        addMarker(cn);
    }

    // 4. SableUDPClientboundKeepAlivePacket: singleton AlivePacket + singleton decode
    static void patchKeepAliveCb(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addLazySingleton(cn, "oalgo$aliveInst", "oalgo$alive", PKT_ALIVE);
        addLazySingleton(cn, "oalgo$selfInst", "oalgo$self", PKT_KA);
        MethodNode lam = requireMethod(cn, "lambda$handleClient$0", "(Ljava/net/InetSocketAddress;Lio/netty/channel/Channel;)V");
        int n1 = replaceNewNoArgWithHelper(lam, PKT_ALIVE, cn.name, "oalgo$alive");
        MethodNode dec = requireMethod(cn, "lambda$static$1", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)L" + PKT_KA + ";");
        int n2 = replaceNewNoArgWithHelper(dec, PKT_KA, cn.name, "oalgo$self");
        if (n1 != 1 || n2 != 1) {
            throw new IllegalStateException("Unexpected KeepAlivePacket singleton replacements: n1=" + n1 + " n2=" + n2);
        }
        addMarker(cn);
    }

    // 5. SableUDPServerboundAlivePacket: singleton decode
    static void patchAliveSb(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addLazySingleton(cn, "oalgo$selfInst", "oalgo$self", PKT_ALIVE);
        MethodNode dec = requireMethod(cn, "lambda$static$1", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)L" + PKT_ALIVE + ";");
        int n = replaceNewNoArgWithHelper(dec, PKT_ALIVE, cn.name, "oalgo$self");
        if (n != 1) {
            throw new IllegalStateException("Expected 1 new AlivePacket in lambda$static$1, got " + n);
        }
        addMarker(cn);
    }

    // 6. ClientWaterOcclusionContainer.addRegion: direct (x,y,z) occupied-only BlockPos loop
    static void patchWaterOcc(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String helperDesc = "(L" + BBV3 + ";)Ljava/util/List;";
        MethodNode h = new MethodNode(PRIV_STAT_SYN, "oalgo$collectOccupied", helperDesc, null, null);
        {
            InsnList il = h.instructions;
            // locals: 0=vol, 1=min, 2=max, 3=list, 4=minX, 5=minY, 6=minZ, 7=maxX, 8=maxY, 9=maxZ, 10=x, 11=y, 12=z
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBV3, "getMinBlockPos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBV3, "getMaxBlockPos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));

            LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
            LabelNode nextZ = new LabelNode(), endZ = new LabelNode(), endY = new LabelNode(), endX = new LabelNode();

            Object[] fx = new Object[] { BBV3, BLOCK_POS, BLOCK_POS, "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER };
            Object[] fy = new Object[] { BBV3, BLOCK_POS, BLOCK_POS, "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER };
            Object[] fz = new Object[] { BBV3, BLOCK_POS, BLOCK_POS, "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER };

            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(lX);
            il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endX));

            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(lY);
            il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));

            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12));
            il.add(lZ);
            il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBV3, "getOccupied", "(III)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, BLOCK_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_POS, "<init>", "(III)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(nextZ);
            il.add(new FrameNode(Opcodes.F_NEW, fz.length, fz, 0, new Object[0]));
            il.add(new IincInsnNode(12, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lZ));

            il.add(endZ);
            il.add(new FrameNode(Opcodes.F_NEW, fy.length, fy, 0, new Object[0]));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lY));

            il.add(endY);
            il.add(new FrameNode(Opcodes.F_NEW, fx.length, fx, 0, new Object[0]));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lX));

            il.add(endX);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] { BBV3, BLOCK_POS, BLOCK_POS, "java/util/ArrayList" }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        MethodNode m = requireMethod(cn, "addRegion",
            "(L" + BBV3 + ";)Ldev/ryanhcode/sable/sublevel/water_occlusion/ClientWaterOcclusionContainer$ClientWaterOcclusionRegion;");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && BBV3.equals(mi.owner) && "getMinBlockPos".equals(mi.name)) {
                start = prevReal(mi.getPrevious()); // aload 3
            } else if (start != null && n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "toList".equals(mi.name)) {
                end = mi;
                break;
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Could not find betweenClosedStream().toList() range in ClientWaterOcclusionContainer.addRegion");
        }
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectOccupied", helperDesc, false));
        m.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }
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
            case "tracking" -> patchTracking(cn);
            case "physics" -> patchPhysics(cn);
            case "udp_server" -> patchUdpServer(cn);
            case "keepalive_cb" -> patchKeepAliveCb(cn);
            case "alive_sb" -> patchAliveSb(cn);
            case "water_occ" -> patchWaterOcc(cn);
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
    with tempfile.TemporaryDirectory(prefix="s70_sable_opt_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70SableOpt264.java"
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
                    [java, "-cp", run_cp, "PatchS70SableOpt264", mode, str(in_c), str(out_c)],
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
