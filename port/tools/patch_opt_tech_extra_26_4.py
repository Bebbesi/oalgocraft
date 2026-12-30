#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset optimizer for Slice 6 tech JARs (MC 26.4 / Java 25).

Covers 5 JARs:
  1. McJty-Suite-26.4.jar:
     - ScreenControllerTileEntity#tickServer: guard both level.getBlockEntity(pos) loops with
       level.isLoaded(pos) (fixes sync chunk force-loading and accidental screen unlinking).
  2. EnderIO-Suite-26.4.jar:
     - CapacitorBankNetwork#tick: skip ClientBoundSyncCapacitorBankPacket broadcast when
       (stored, max, added/10, send/10, positions.size) unchanged (still calls reset(gameTime)).
     - CapacitorBankNetwork#distributeEnergy: early-exit before ArrayList alloc & sort when
       Math.min(getEnergyToDistribute(), getTotalEnergyStored()) <= 0L.
     - CapacitorBankSavedData#tick: iterate networks directly with lazy discard list instead of
       unconditional per-tick new ArrayList<>(this.networks).
     - WirelessChargerBlockEntity#chargeItem: stagger scan to every 5 ticks with scaled budget
       (leaves per-tick energyUpkeep draw identical).
     - ConduitBlockStateModel#collectParts: cache the 5 direct this.baker SimpleModelWrapper.bake
       calls per (Identifier, ModelState) on the model instance (leaves ConduitBaker calls alone).
     - Remove dead MC 1.20.4 plural data/enderio/recipes/darksteel_upgrade.json.
  3. AdAstra-Suite-26.4.jar:
     - PlanetHandler#{setOxygen,setTemperature,setGravity}(ServerLevel, Collection, *): replace
       per-BlockPos computeIfAbsent(capturing lambda) with direct map.get/put and hoisted defaults.
     - OxygenDistributorBlockEntity#saveAdditional: serialize "LastDistributedBlocks" long[]
       (matching loadAdditional; fixes orphaned oxygen/temp blocks on restart).
     - {OxygenDistributor,GravityNormalizer}BlockEntity#serverTick: stagger refresh tick by
       pos.hashCode() to break synchronized herd spikes.
     - FloodFill3D#run: cap initial fastutil set/queue capacity at Math.min(limit, 256)
       (preserves oalgo$w3_s33 guards).
     - Remove build-time .cache/* entries (keeps META-INF/jars/jlayer-1.0.1.jar because
       AdAstra's Mp3AudioStream actively references unshaded javazoom.*).
  4. Draconic-Suite-26.4.jar:
     - ShieldHudElement#tick: replace getEntitiesByType().map().findAny().orElse(null) stream
       pipeline with direct indexed loop over ModuleHost#getModuleEntities().
     - Magnet#updateMagnet: avoid double AABB allocation (init+inflate -> direct bounds) and
       throttle inner 5-block else scan to even ticks.
     - TileGrinder#handleLootCollection: guard unconditional debug makeConcatWithConstants string
       allocation with debugEnabled().
     - Remove unreferenced banner.png, byte-identical unused particle/todo/particles.png, and
       build-time .cache/* entries.
  5. ExtremeReactors-Suite-26.4.jar:
     - Remove unreferenced logo_bigreactors.png (479.9 KB = 12.3% of JAR).

Uses OW2 ASM 9.x (ClassReader.EXPAND_FRAMES, explicit F_NEW FrameNodes,
ClassWriter.COMPUTE_MAXS only, CheckClassAdapter, Analyzer<BasicVerifier>).
Preserves ZIP_STORED on nested JARs.

Usage:
  py -3.14 port/tools/patch_opt_tech_extra_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_opt_tech_extra_26_4.py --mods <dir> --apply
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
    find_java_tool,
    is_signature_entry,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_JARS = (
    "McJty-Suite-26.4.jar",
    "EnderIO-Suite-26.4.jar",
    "AdAstra-Suite-26.4.jar",
    "Draconic-Suite-26.4.jar",
    "ExtremeReactors-Suite-26.4.jar",
)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchOptTechExtra {
    static final String MARKER_PREFIX = "oalgo$opt_b6";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER_PREFIX)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER_PREFIX, "Z", null, Integer.valueOf(1)));
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (n = n.getNext(); n != null && n.getOpcode() < 0; n = n.getNext()) {}
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        for (n = n.getPrevious(); n != null && n.getOpcode() < 0; n = n.getPrevious()) {}
        return n;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // CheckClassAdapter structural check
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassNode(), true);
        cr.accept(cca, 0);
        // BasicVerifier bytecode verification per method
        ClassNode ver = new ClassNode();
        cr.accept(ver, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : ver.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(ver.name, mn);
            } catch (AnalyzerException ex) {
                throw new RuntimeException("BasicVerifier failed on " + ver.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    // -------------------------------------------------------------------------
    // 1. McJty-Suite: ScreenControllerTileEntity.tickServer isLoaded guards
    // -------------------------------------------------------------------------
    static byte[] patchScreenController(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        MethodNode mn = findMethod(cn, "tickServer", "()V");
        if (mn == null) throw new IllegalStateException("ScreenControllerTileEntity.tickServer missing");

        final String LEVEL = "net/minecraft/world/level/Level";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String BE = "net/minecraft/world/level/block/entity/BlockEntity";
        final String SCTE = "mcjty/rftoolsutility/modules/screen/blocks/ScreenControllerTileEntity";

        // Find all calls to Level.getBlockEntity(BlockPos)
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && LEVEL.equals(mi.owner) && "getBlockEntity".equals(mi.name)
                && ("(L" + BPOS + ";)L" + BE + ";").equals(mi.desc)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 2) {
            throw new IllegalStateException("Expected 2 getBlockEntity calls in ScreenControllerTileEntity.tickServer, got " + calls.size());
        }

        // Helper: find loop header LabelNode for a loop containing target (walk forward to GOTO back-edge)
        for (int idx = 1; idx >= 0; idx--) {
            MethodInsnNode call = calls.get(idx);
            AbstractInsnNode aloadPos = prevReal(call);
            AbstractInsnNode getLevel = prevReal(aloadPos);
            AbstractInsnNode aloadThis = prevReal(getLevel);
            if (!(aloadPos instanceof VarInsnNode vPos && vPos.getOpcode() == Opcodes.ALOAD)
                || !(getLevel instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "level".equals(fi.name))
                || !(aloadThis instanceof VarInsnNode vThis && vThis.getOpcode() == Opcodes.ALOAD && vThis.var == 0)) {
                throw new IllegalStateException("Unexpected pattern before getBlockEntity #" + idx);
            }
            // Find the loop-back GOTO after call whose target label precedes aloadThis
            Set<LabelNode> seenBefore = new HashSet<>();
            for (AbstractInsnNode c = aloadThis; c != null; c = c.getPrevious()) {
                if (c instanceof LabelNode ln) seenBefore.add(ln);
            }
            LabelNode loopHead = null;
            for (AbstractInsnNode c = call.getNext(); c != null; c = c.getNext()) {
                if (c instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO && seenBefore.contains(ji.label)) {
                    loopHead = ji.label;
                    break;
                }
            }
            if (loopHead == null) throw new IllegalStateException("No loop back-edge found for getBlockEntity #" + idx);

            LabelNode loadedLabel = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, SCTE, "level", "L" + LEVEL + ";"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, vPos.var));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, loadedLabel));
            if (idx == 1) {
                // Cleanup loop: preserve unloaded screen pos in new list (local 6)
                guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
                guard.add(new VarInsnNode(Opcodes.ALOAD, vPos.var));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
                guard.add(new InsnNode(Opcodes.POP));
            }
            guard.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
            guard.add(loadedLabel);
            Object[] liveLocals = (idx == 0)
                ? new Object[]{SCTE, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, "java/util/Iterator", BPOS}
                : new Object[]{SCTE, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, "java/util/List", "java/util/Iterator", BPOS};
            guard.add(new FrameNode(Opcodes.F_NEW, liveLocals.length, liveLocals, 0, new Object[0]));
            mn.instructions.insertBefore(aloadThis, guard);
        }

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2. EnderIO-Suite
    // -------------------------------------------------------------------------
    static byte[] patchCapacitorBankNetwork(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String CBN = "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork";
        final String SL = "net/minecraft/server/level/ServerLevel";

        // Add state fields for dirty sync check
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$hasSynced", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastEnergy", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastMax", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastAdded", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastSend", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$lastCount", "I", null, null));

        // private boolean oalgo$shouldSync()
        MethodNode ss = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$shouldSync", "()Z", null, null);
        LabelNode lSend = new LabelNode();
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "getTotalEnergyStored", "()J", false));
        ss.instructions.add(new VarInsnNode(Opcodes.LSTORE, 1));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "getTotalMaxEnergyStored", "()J", false));
        ss.instructions.add(new VarInsnNode(Opcodes.LSTORE, 3));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "getAddedEnergy", "()J", false));
        ss.instructions.add(new LdcInsnNode(10L));
        ss.instructions.add(new InsnNode(Opcodes.LDIV));
        ss.instructions.add(new VarInsnNode(Opcodes.LSTORE, 5));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "getSendEnergy", "()J", false));
        ss.instructions.add(new LdcInsnNode(10L));
        ss.instructions.add(new InsnNode(Opcodes.LDIV));
        ss.instructions.add(new VarInsnNode(Opcodes.LSTORE, 7));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "positions", "()Ljava/util/List;", false));
        ss.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ss.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));

        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBN, "oalgo$hasSynced", "Z"));
        ss.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSend));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBN, "oalgo$lastEnergy", "J"));
        ss.instructions.add(new InsnNode(Opcodes.LCMP));
        ss.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSend));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBN, "oalgo$lastMax", "J"));
        ss.instructions.add(new InsnNode(Opcodes.LCMP));
        ss.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSend));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 5));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBN, "oalgo$lastAdded", "J"));
        ss.instructions.add(new InsnNode(Opcodes.LCMP));
        ss.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSend));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 7));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBN, "oalgo$lastSend", "J"));
        ss.instructions.add(new InsnNode(Opcodes.LCMP));
        ss.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSend));
        ss.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBN, "oalgo$lastCount", "I"));
        ss.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSend));
        ss.instructions.add(new InsnNode(Opcodes.ICONST_0));
        ss.instructions.add(new InsnNode(Opcodes.IRETURN));

        ss.instructions.add(lSend);
        ss.instructions.add(new FrameNode(Opcodes.F_NEW, 6,
            new Object[]{CBN, Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER},
            0, new Object[0]));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new InsnNode(Opcodes.ICONST_1));
        ss.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CBN, "oalgo$hasSynced", "Z"));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ss.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CBN, "oalgo$lastEnergy", "J"));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 3));
        ss.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CBN, "oalgo$lastMax", "J"));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 5));
        ss.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CBN, "oalgo$lastAdded", "J"));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new VarInsnNode(Opcodes.LLOAD, 7));
        ss.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CBN, "oalgo$lastSend", "J"));
        ss.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ss.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ss.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, CBN, "oalgo$lastCount", "I"));
        ss.instructions.add(new InsnNode(Opcodes.ICONST_1));
        ss.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(ss);

        // Patch tick(ServerLevel)V: guard packet creation/send with oalgo$shouldSync()
        MethodNode tick = findMethod(cn, "tick", "(L" + SL + ";)V");
        if (tick == null) throw new IllegalStateException("CapacitorBankNetwork.tick missing");
        AbstractInsnNode sendStart = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && "com/enderio/enderio/foundation/network/packets/ClientBoundSyncCapacitorBankPacket".equals(ti.desc)) {
                sendStart = prevReal(n); // ALOAD 1 (serverLevel arg to sendToPlayersInDimension)
                break;
            }
        }
        if (sendStart == null) throw new IllegalStateException("ClientBoundSyncCapacitorBankPacket site missing");
        LabelNode doSend = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "oalgo$shouldSync", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, doSend));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getGameTime", "()J", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "reset", "(J)V", false));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(doSend);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CBN, SL}, 0, new Object[0]));
        tick.instructions.insertBefore(sendStart, guard);

        // Patch distributeEnergy()V: hoist toSend <= 0L early return before new ArrayList<>()
        MethodNode dist = findMethod(cn, "distributeEnergy", "()V");
        if (dist == null) throw new IllegalStateException("CapacitorBankNetwork.distributeEnergy missing");
        AbstractInsnNode newList = null;
        for (AbstractInsnNode n = dist.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc)) {
                newList = n;
                break;
            }
        }
        if (newList == null) throw new IllegalStateException("distributeEnergy ArrayList alloc missing");
        LabelNode goDist = new LabelNode();
        InsnList early = new InsnList();
        early.add(new VarInsnNode(Opcodes.ALOAD, 0));
        early.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "getEnergyToDistribute", "()J", false));
        early.add(new VarInsnNode(Opcodes.ALOAD, 0));
        early.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "getTotalEnergyStored", "()J", false));
        early.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        early.add(new InsnNode(Opcodes.LCONST_0));
        early.add(new InsnNode(Opcodes.LCMP));
        early.add(new JumpInsnNode(Opcodes.IFGT, goDist));
        early.add(new InsnNode(Opcodes.RETURN));
        early.add(goDist);
        early.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{CBN}, 0, new Object[0]));
        dist.instructions.insertBefore(newList, early);

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchCapacitorBankSavedData(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String CBSD = "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData";
        final String CBN = "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork";
        final String SL = "net/minecraft/server/level/ServerLevel";

        MethodNode tick = findMethod(cn, "tick", "(L" + SL + ";)V");
        if (tick == null) throw new IllegalStateException("CapacitorBankSavedData.tick missing");
        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;

        LabelNode lStart = new LabelNode();
        LabelNode lIter1 = new LabelNode();
        LabelNode lPrep = new LabelNode();
        LabelNode lAlloc = new LabelNode();
        LabelNode lAfter1 = new LabelNode();
        LabelNode lDiscardLoop = new LabelNode();
        LabelNode lTickPhase = new LabelNode();
        LabelNode lIter2 = new LabelNode();
        LabelNode lEnd = new LabelNode();

        InsnList il = tick.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CBSD, "networks", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStart));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lStart);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CBSD, SL}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // ArrayList toDiscard = null
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CBSD, "networks", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lIter1);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{CBSD, SL, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfter1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CBN));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "isValid", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAlloc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPrep));

        il.add(lAlloc);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{CBSD, SL, "java/util/ArrayList", "java/util/Iterator", CBN}, 0, new Object[0]));
        LabelNode lAddDiscard = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lAddDiscard));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lAddDiscard);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{CBSD, SL, "java/util/ArrayList", "java/util/Iterator", CBN}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lIter1));

        il.add(lPrep);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{CBSD, SL, "java/util/ArrayList", "java/util/Iterator", CBN}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "prepareEnergyToDistribute", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lIter1));

        il.add(lAfter1);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CBSD, SL, "java/util/ArrayList"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lTickPhase));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lDiscardLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{CBSD, SL, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTickPhase));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CBN));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CBSD, "onNetworkDiscarded", "(L" + SL + ";L" + CBN + ";)V", false));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDiscardLoop));

        il.add(lTickPhase);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CBSD, SL}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CBSD, "networks", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lIter2);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{CBSD, SL, "java/util/Iterator"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CBN));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBN, "tick", "(L" + SL + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lIter2));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CBSD, SL}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchWirelessCharger(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String WC = "com/enderio/enderio/content/machines/wireless_charger/WirelessChargerBlockEntity";
        final String LV = "net/minecraft/world/level/Level";
        final String BP = "net/minecraft/core/BlockPos";

        // Helper: private static int oalgo$scaleBudget(int stored, int maxUse)
        MethodNode sb = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$scaleBudget", "(II)I", null, null);
        sb.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        sb.instructions.add(new InsnNode(Opcodes.I2L));
        sb.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sb.instructions.add(new InsnNode(Opcodes.I2L));
        sb.instructions.add(new LdcInsnNode(5L));
        sb.instructions.add(new InsnNode(Opcodes.LMUL));
        sb.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        sb.instructions.add(new InsnNode(Opcodes.L2I));
        sb.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(sb);

        MethodNode ci = findMethod(cn, "chargeItem", "()V");
        if (ci == null) throw new IllegalStateException("WirelessChargerBlockEntity.chargeItem missing");
        // Insert staggered 5-tick check right after method entry
        LabelNode lRun = new LabelNode();
        InsnList gate = new InsnList();
        gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gate.add(new FieldInsnNode(Opcodes.GETFIELD, WC, "level", "L" + LV + ";"));
        gate.add(new JumpInsnNode(Opcodes.IFNULL, lRun)); // let original null check return
        gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gate.add(new FieldInsnNode(Opcodes.GETFIELD, WC, "level", "L" + LV + ";"));
        gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LV, "getGameTime", "()J", false));
        gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WC, "getBlockPos", "()L" + BP + ";", false));
        gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "hashCode", "()I", false));
        gate.add(new LdcInsnNode(0x7fffffff));
        gate.add(new InsnNode(Opcodes.IAND));
        gate.add(new InsnNode(Opcodes.I2L));
        gate.add(new InsnNode(Opcodes.LADD));
        gate.add(new LdcInsnNode(5L));
        gate.add(new InsnNode(Opcodes.LREM));
        gate.add(new InsnNode(Opcodes.LCONST_0));
        gate.add(new InsnNode(Opcodes.LCMP));
        gate.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        gate.add(new InsnNode(Opcodes.RETURN));
        gate.add(lRun);
        gate.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{WC}, 0, new Object[0]));
        ci.instructions.insert(gate);

        // Replace Math.min(stored, maxUse) with oalgo$scaleBudget(stored, maxUse)
        int replaced = 0;
        for (AbstractInsnNode n = ci.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "java/lang/Math".equals(mi.owner) && "min".equals(mi.name) && "(II)I".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof MethodInsnNode pm && "getMaxEnergyUse".equals(pm.name)) {
                    mi.owner = WC;
                    mi.name = "oalgo$scaleBudget";
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) throw new IllegalStateException("Expected 1 Math.min(stored, getMaxEnergyUse()) in chargeItem, got " + replaced);

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchConduitBlockStateModel(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String CBSM = "com/enderio/enderio/client/content/conduits/model/bundle/port/ConduitBlockStateModel";
        final String BAKER = "net/minecraft/client/resources/model/ModelBaker";
        final String ID = "net/minecraft/resources/Identifier";
        final String MS = "net/minecraft/client/renderer/block/dispatch/ModelState";
        final String PART = "net/minecraft/client/renderer/block/dispatch/BlockStateModelPart";
        final String SMW = "net/minecraft/client/resources/model/SimpleModelWrapper";
        final String CHM = "java/util/concurrent/ConcurrentHashMap";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$partCache", "L" + CHM + ";", null, null));

        // Init field in <init>(ModelBaker)V
        MethodNode init = findMethod(cn, "<init>", "(L" + BAKER + ";)V");
        if (init == null) throw new IllegalStateException("ConduitBlockStateModel.<init> missing");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList set = new InsnList();
                set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                set.add(new TypeInsnNode(Opcodes.NEW, CHM));
                set.add(new InsnNode(Opcodes.DUP));
                set.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
                set.add(new FieldInsnNode(Opcodes.PUTFIELD, CBSM, "oalgo$partCache", "L" + CHM + ";"));
                init.instructions.insertBefore(n, set);
                break;
            }
        }

        // Helper: private BlockStateModelPart oalgo$bakeCached(Identifier id, ModelState state)
        MethodNode bc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            "oalgo$bakeCached", "(L" + ID + ";L" + MS + ";)L" + PART + ";", null, null);
        LabelNode lHaveMap = new LabelNode();
        LabelNode lHavePart = new LabelNode();
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBSM, "oalgo$partCache", "L" + CHM + ";"));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bc.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        bc.instructions.add(new TypeInsnNode(Opcodes.NEW, CHM));
        bc.instructions.add(new InsnNode(Opcodes.DUP));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBSM, "oalgo$partCache", "L" + CHM + ";"));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        bc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bc.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lHaveMap));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        bc.instructions.add(lHaveMap);
        bc.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{CBSM, ID, MS, CHM}, 0, new Object[0]));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PART));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bc.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHavePart));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, CBSM, "baker", "L" + BAKER + ";"));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SMW, "bake",
            "(L" + BAKER + ";L" + ID + ";L" + MS + ";)L" + PART + ";", false));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        bc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PART));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bc.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lHavePart));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        bc.instructions.add(lHavePart);
        bc.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{CBSM, ID, MS, CHM, PART}, 0, new Object[0]));
        bc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bc.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(bc);

        // Replace the 5 direct `this.baker, id, state -> SimpleModelWrapper.bake` call sites
        MethodNode cp = findMethod(cn, "collectParts", null);
        if (cp == null) throw new IllegalStateException("ConduitBlockStateModel.collectParts missing");
        int patched = 0;
        for (AbstractInsnNode n = cp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && SMW.equals(mi.owner) && "bake".equals(mi.name)) {
                AbstractInsnNode stLoad = prevReal(mi);
                AbstractInsnNode idLoad = prevReal(stLoad);
                AbstractInsnNode getBaker = prevReal(idLoad);
                AbstractInsnNode aloadThis = prevReal(getBaker);
                if (getBaker instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && CBSM.equals(fi.owner) && "baker".equals(fi.name)
                    && aloadThis instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    cp.instructions.remove(getBaker);
                    mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                    mi.owner = CBSM;
                    mi.name = "oalgo$bakeCached";
                    mi.desc = "(L" + ID + ";L" + MS + ";)L" + PART + ";";
                    patched++;
                }
            }
        }
        if (patched != 5) throw new IllegalStateException("Expected 5 direct this.baker bake sites, got " + patched);

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 3. AdAstra-Suite
    // -------------------------------------------------------------------------
    static void rewriteBulkSetter(MethodNode mn, int kind) {
        // kind: 0 = setOxygen(SL, Coll, Z), 1 = setTemperature(SL, Coll, S), 2 = setGravity(SL, Coll, F)
        final String PH = "earth/terrarium/adastra/common/handlers/PlanetHandler";
        final String PD = "earth/terrarium/adastra/api/systems/PlanetData";
        final String BP = "net/minecraft/core/BlockPos";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String LV = "net/minecraft/world/level/Level";
        final String OAPI = "earth/terrarium/adastra/api/systems/OxygenApi";
        final String TAPI = "earth/terrarium/adastra/api/systems/TemperatureApi";
        final String GAPI = "earth/terrarium/adastra/api/systems/GravityApi";

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        // PlanetHandler h = PlanetHandler.read(level);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PH, "read", "(L" + SL + ";)L" + PH + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, PH, "planetData", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // Map map

        // Hoist dimension defaults once outside the loop (0=oxy,1=temp,2=grav)
        if (kind != 0) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OAPI, "API", "L" + OAPI + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OAPI, "hasOxygen", "(L" + LV + ";)Z", true));
        } else {
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        }
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // defOxy

        if (kind != 1) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, TAPI, "API", "L" + TAPI + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TAPI, "getTemperature", "(L" + LV + ";)S", true));
        } else {
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        }
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // defTemp

        if (kind != 2) {
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, GAPI, "API", "L" + GAPI + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GAPI, "getGravity", "(L" + LV + ";)F", true));
        } else {
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        }
        il.add(new VarInsnNode(Opcodes.FSTORE, 6)); // defGrav

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lHave = new LabelNode();
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8,
            new Object[]{SL, "java/util/Collection", kind == 2 ? Opcodes.FLOAT : Opcodes.INTEGER,
                "java/util/Map", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, "java/util/Iterator"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));

        il.add(new TypeInsnNode(Opcodes.NEW, PD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.I2S));
        il.add(new VarInsnNode(Opcodes.FLOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PD, "<init>", "(ZSF)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lHave);
        il.add(new FrameNode(Opcodes.F_NEW, 10,
            new Object[]{SL, "java/util/Collection", kind == 2 ? Opcodes.FLOAT : Opcodes.INTEGER,
                "java/util/Map", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, "java/util/Iterator", BP, PD},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        if (kind == 0) {
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PD, "setOxygen", "(Z)V", false));
        } else if (kind == 1) {
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PD, "setTemperature", "(S)V", false));
        } else {
            il.add(new VarInsnNode(Opcodes.FLOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PD, "setGravity", "(F)V", false));
        }
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 8,
            new Object[]{SL, "java/util/Collection", kind == 2 ? Opcodes.FLOAT : Opcodes.INTEGER,
                "java/util/Map", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT, "java/util/Iterator"},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    static byte[] patchPlanetHandler(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String SL = "net/minecraft/server/level/ServerLevel";
        MethodNode mO = findMethod(cn, "setOxygen", "(L" + SL + ";Ljava/util/Collection;Z)V");
        MethodNode mT = findMethod(cn, "setTemperature", "(L" + SL + ";Ljava/util/Collection;S)V");
        MethodNode mG = findMethod(cn, "setGravity", "(L" + SL + ";Ljava/util/Collection;F)V");
        if (mO == null || mT == null || mG == null) {
            throw new IllegalStateException("PlanetHandler bulk setters missing");
        }
        rewriteBulkSetter(mO, 0);
        rewriteBulkSetter(mT, 1);
        rewriteBulkSetter(mG, 2);
        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static void injectStaggerHelper(ClassNode cn, String owner) {
        // private static boolean oalgo$shouldRefresh(long gameTime, int rate, BlockPos pos)
        final String BP = "net/minecraft/core/BlockPos";
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$shouldRefresh", "(JIL" + BP + ";)Z", null, null);
        LabelNode lFalse = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "hashCode", "()I", false));
        m.instructions.add(new LdcInsnNode(0x7fffffff));
        m.instructions.add(new InsnNode(Opcodes.IAND));
        m.instructions.add(new InsnNode(Opcodes.I2L));
        m.instructions.add(new InsnNode(Opcodes.LADD));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.I2L));
        m.instructions.add(new InsnNode(Opcodes.LREM));
        m.instructions.add(new InsnNode(Opcodes.LCONST_0));
        m.instructions.add(new InsnNode(Opcodes.LCMP));
        LabelNode lTrue = new LabelNode();
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        m.instructions.add(lFalse);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, Opcodes.INTEGER, BP}, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        m.instructions.add(lTrue);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, Opcodes.INTEGER, BP}, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
    }

    static void patchRefreshCheck(ClassNode cn, String owner) {
        injectStaggerHelper(cn, owner);
        MethodNode st = findMethod(cn, "serverTick", null);
        if (st == null) throw new IllegalStateException(owner + ".serverTick missing");
        final String BP = "net/minecraft/core/BlockPos";
        boolean done = false;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "earth/terrarium/adastra/common/config/MachineConfig".equals(fi.owner)
                && "distributionRefreshRate".equals(fi.name)) {
                AbstractInsnNode i2l = nextReal(fi);
                AbstractInsnNode lrem = nextReal(i2l);
                AbstractInsnNode lconst0 = nextReal(lrem);
                AbstractInsnNode lcmp = nextReal(lconst0);
                AbstractInsnNode ifne = nextReal(lcmp);
                if (i2l.getOpcode() == Opcodes.I2L && lrem.getOpcode() == Opcodes.LREM
                    && lconst0.getOpcode() == Opcodes.LCONST_0 && lcmp.getOpcode() == Opcodes.LCMP
                    && ifne instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    st.instructions.insertBefore(i2l, new VarInsnNode(Opcodes.ALOAD, 5));
                    st.instructions.remove(i2l);
                    st.instructions.remove(lrem);
                    st.instructions.remove(lconst0);
                    st.instructions.remove(lcmp);
                    st.instructions.insertBefore(ji,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$shouldRefresh", "(JIL" + BP + ";)Z", false));
                    ji.setOpcode(Opcodes.IFEQ);
                    done = true;
                    break;
                }
            }
        }
        if (!done) throw new IllegalStateException("distributionRefreshRate modulo not found in " + owner + ".serverTick");
    }

    static byte[] patchOxygenDistributor(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String OX = "earth/terrarium/adastra/common/blockentities/machines/OxygenDistributorBlockEntity";
        final String TAG = "net/minecraft/nbt/CompoundTag";
        final String BP = "net/minecraft/core/BlockPos";

        // 1. Stagger refresh tick
        patchRefreshCheck(cn, OX);

        // 2. Add static helper to save lastDistributedBlocks long[]
        MethodNode saveH = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$saveLastBlocks", "(Ljava/util/Set;L" + TAG + ";)V", null, null);
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lPut = new LabelNode();
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        saveH.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        saveH.instructions.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_LONG));
        saveH.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        saveH.instructions.add(new InsnNode(Opcodes.ICONST_0));
        saveH.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        saveH.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        saveH.instructions.add(lLoop);
        saveH.instructions.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Set", TAG, "[J", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        saveH.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPut));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        saveH.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        saveH.instructions.add(new IincInsnNode(3, 1));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        saveH.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BP));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "asLong", "()J", false));
        saveH.instructions.add(new InsnNode(Opcodes.LASTORE));
        saveH.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        saveH.instructions.add(lPut);
        saveH.instructions.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{"java/util/Set", TAG, "[J", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[0]));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        saveH.instructions.add(new LdcInsnNode("LastDistributedBlocks"));
        saveH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        saveH.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAG, "putLongArray", "(Ljava/lang/String;[J)V", false));
        saveH.instructions.add(lRet);
        saveH.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/Set", TAG}, 0, new Object[0]));
        saveH.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(saveH);

        MethodNode sa = findMethod(cn, "saveAdditional", "(L" + TAG + ";Lnet/minecraft/core/HolderLookup$Provider;)V");
        if (sa == null) throw new IllegalStateException("OxygenDistributorBlockEntity.saveAdditional missing");
        boolean saved = false;
        for (AbstractInsnNode n = sa.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new FieldInsnNode(Opcodes.GETFIELD, OX, "lastDistributedBlocks", "Ljava/util/Set;"));
                call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OX, "oalgo$saveLastBlocks", "(Ljava/util/Set;L" + TAG + ";)V", false));
                sa.instructions.insertBefore(n, call);
                saved = true;
            }
        }
        if (!saved) throw new IllegalStateException("OxygenDistributorBlockEntity.saveAdditional RETURN missing");

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchGravityNormalizer(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        patchRefreshCheck(cn, "earth/terrarium/adastra/common/blockentities/machines/GravityNormalizerBlockEntity");
        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchFloodFill3D(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String FF = "earth/terrarium/adastra/common/utils/floodfill/FloodFill3D";

        MethodNode cap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$initCap", "(I)I", null, null);
        cap.instructions.add(new InsnNode(Opcodes.ICONST_1));
        cap.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        cap.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        cap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        cap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        cap.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(cap);

        MethodNode run = findMethod(cn, "run", null);
        if (run == null) throw new IllegalStateException("FloodFill3D.run missing");
        int capped = 0;
        Set<String> targets = Set.of(
            "it/unimi/dsi/fastutil/longs/LongLinkedOpenHashSet",
            "it/unimi/dsi/fastutil/longs/LongOpenHashSet",
            "it/unimi/dsi/fastutil/longs/LongArrayFIFOQueue"
        );
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && "<init>".equals(mi.name) && "(I)V".equals(mi.desc) && targets.contains(mi.owner)) {
                run.instructions.insertBefore(mi,
                    new MethodInsnNode(Opcodes.INVOKESTATIC, FF, "oalgo$initCap", "(I)I", false));
                capped++;
            }
        }
        if (capped != 3) throw new IllegalStateException("Expected 3 fastutil (I)V inits in FloodFill3D.run, got " + capped);

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 4. Draconic-Suite
    // -------------------------------------------------------------------------
    static byte[] patchShieldHudElement(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String SH = "com/brandon3055/draconicevolution/client/render/hud/ShieldHudElement";
        final String MH = "com/brandon3055/draconicevolution/api/capability/ModuleHost";
        final String ME = "com/brandon3055/draconicevolution/api/modules/lib/ModuleEntity";
        final String MOD = "com/brandon3055/draconicevolution/api/modules/Module";
        final String MT = "com/brandon3055/draconicevolution/api/modules/ModuleType";
        final String SCE = "com/brandon3055/draconicevolution/api/modules/entities/ShieldControlEntity";

        // private static ShieldControlEntity oalgo$findShieldCtrl(ModuleHost host, ModuleType type)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findShieldCtrl", "(L" + MH + ";L" + MT + ";)L" + SCE + ";", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lNotFound = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MH, "getModuleEntities", "()Ljava/util/List;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        h.instructions.add(lLoop);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{MH, MT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNotFound));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ME));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SCE));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ME, "getModule", "()L" + MOD + ";", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MOD, "getType", "()L" + MT + ";", true));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SCE));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNext);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{MH, MT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lNotFound);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 5,
            new Object[]{MH, MT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        MethodNode tick = findMethod(cn, "tick", "(Z)V");
        if (tick == null) throw new IllegalStateException("ShieldHudElement.tick missing");
        boolean replaced = false;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && MH.equals(mi.owner) && "getEntitiesByType".equals(mi.name)) {
                AbstractInsnNode indy = nextReal(mi);
                AbstractInsnNode map = nextReal(indy);
                AbstractInsnNode findAny = nextReal(map);
                AbstractInsnNode aconstNull = nextReal(findAny);
                AbstractInsnNode orElse = nextReal(aconstNull);
                AbstractInsnNode checkcast = nextReal(orElse);
                if (map instanceof MethodInsnNode mm && "map".equals(mm.name)
                    && findAny instanceof MethodInsnNode mf && "findAny".equals(mf.name)
                    && orElse instanceof MethodInsnNode mo && "orElse".equals(mo.name)
                    && checkcast instanceof TypeInsnNode cc && cc.getOpcode() == Opcodes.CHECKCAST && SCE.equals(cc.desc)) {
                    tick.instructions.remove(indy);
                    tick.instructions.remove(map);
                    tick.instructions.remove(findAny);
                    tick.instructions.remove(aconstNull);
                    tick.instructions.remove(orElse);
                    tick.instructions.remove(checkcast);
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = SH;
                    mi.name = "oalgo$findShieldCtrl";
                    mi.desc = "(L" + MH + ";L" + MT + ";)L" + SCE + ";";
                    mi.itf = false;
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("SHIELD_CONTROLLER stream pipeline not found in ShieldHudElement.tick");

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchMagnet(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String MAG = "com/brandon3055/draconicevolution/items/tools/Magnet";
        final String ENT = "net/minecraft/world/entity/Entity";
        final String AABB = "net/minecraft/world/phys/AABB";

        // private static AABB oalgo$entityBox(Entity e, double r)
        MethodNode box = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$entityBox", "(L" + ENT + ";D)L" + AABB + ";", null, null);
        box.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        box.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "getX", "()D", false));
        box.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
        box.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        box.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "getY", "()D", false));
        box.instructions.add(new VarInsnNode(Opcodes.DSTORE, 5));
        box.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        box.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "getZ", "()D", false));
        box.instructions.add(new VarInsnNode(Opcodes.DSTORE, 7));
        box.instructions.add(new TypeInsnNode(Opcodes.NEW, AABB));
        box.instructions.add(new InsnNode(Opcodes.DUP));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        box.instructions.add(new InsnNode(Opcodes.DSUB));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 5));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        box.instructions.add(new InsnNode(Opcodes.DSUB));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 7));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        box.instructions.add(new InsnNode(Opcodes.DSUB));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        box.instructions.add(new InsnNode(Opcodes.DADD));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 5));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        box.instructions.add(new InsnNode(Opcodes.DADD));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 7));
        box.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        box.instructions.add(new InsnNode(Opcodes.DADD));
        box.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
        box.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(box);

        MethodNode um = findMethod(cn, "updateMagnet", null);
        if (um == null) throw new IllegalStateException("Magnet.updateMagnet missing");

        // 1. Replace all 3 `new AABB(e.getX..).inflate(r,r,r)` with `oalgo$entityBox(e, r)`
        int aabbHits = 0;
        List<AbstractInsnNode> toScan = new ArrayList<>();
        for (AbstractInsnNode n = um.instructions.getFirst(); n != null; n = n.getNext()) toScan.add(n);
        for (AbstractInsnNode n : toScan) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && AABB.equals(ti.desc)) {
                AbstractInsnNode cur = n;
                MethodInsnNode inflate = null;
                boolean isRangeBranch = false;
                Double ldcRadius = null;
                for (int k = 0; k < 32 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof FieldInsnNode fi && "range".equals(fi.name)) isRangeBranch = true;
                    if (cur instanceof LdcInsnNode ldc && ldc.cst instanceof Double d) ldcRadius = d;
                    if (cur instanceof MethodInsnNode mi && AABB.equals(mi.owner) && "inflate".equals(mi.name)) {
                        inflate = mi;
                        break;
                    }
                }
                if (inflate == null || (!isRangeBranch && ldcRadius == null)) continue;
                AbstractInsnNode del = n;
                while (del != inflate) {
                    AbstractInsnNode nxt = del.getNext();
                    um.instructions.remove(del);
                    del = nxt;
                }
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2)); // Entity
                if (isRangeBranch) {
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, MAG, "range", "I"));
                    rep.add(new InsnNode(Opcodes.I2D));
                } else {
                    rep.add(new LdcInsnNode(ldcRadius));
                }
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAG, "oalgo$entityBox", "(L" + ENT + ";D)L" + AABB + ";", false));
                um.instructions.insertBefore(inflate, rep);
                um.instructions.remove(inflate);
                aabbHits++;
            }
        }
        if (aabbHits != 3) throw new IllegalStateException("Expected 3 AABB.inflate boxes in Magnet.updateMagnet, got " + aabbHits);

        // 2. Throttle the inner 5-block else branch (target of tickCount % 10 != 0) to even ticks only
        boolean throttled = false;
        for (AbstractInsnNode n = um.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InsnNode ii && ii.getOpcode() == Opcodes.IREM) {
                AbstractInsnNode next = nextReal(ii);
                if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    LabelNode innerTarget = ji.label;
                    LabelNode proceed = new LabelNode();
                    FrameNode baseFrame = new FrameNode(Opcodes.F_NEW, 5,
                        new Object[]{MAG, "net/minecraft/world/item/ItemStack", ENT,
                            "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level"},
                        0, new Object[0]);
                    InsnList th = new InsnList();
                    th.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    th.add(new FieldInsnNode(Opcodes.GETFIELD, ENT, "tickCount", "I"));
                    th.add(new InsnNode(Opcodes.ICONST_1));
                    th.add(new InsnNode(Opcodes.IAND));
                    th.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
                    th.add(new InsnNode(Opcodes.RETURN));
                    th.add(proceed);
                    th.add(baseFrame);
                    AbstractInsnNode insAt = nextReal(innerTarget);
                    um.instructions.insertBefore(insAt, th);
                    throttled = true;
                    break;
                }
            }
        }
        if (!throttled) throw new IllegalStateException("Magnet tickCount%10 else target not found");

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    static byte[] patchTileGrinder(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARKER_PREFIX)) return in;
        final String TG = "com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder";
        MethodNode mn = findMethod(cn, "handleLootCollection", "()V");
        if (mn == null) throw new IllegalStateException("TileGrinder.handleLootCollection missing");

        boolean guarded = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "debug".equals(mi.name) && "(Ljava/lang/Object;)V".equals(mi.desc)) {
                AbstractInsnNode indy = prevReal(mi);
                AbstractInsnNode listSize = prevReal(indy);
                AbstractInsnNode aloadList = prevReal(listSize);
                AbstractInsnNode aloadThis = prevReal(aloadList);
                if (indy instanceof InvokeDynamicInsnNode && "makeConcatWithConstants".equals(((InvokeDynamicInsnNode) indy).name)
                    && aloadThis instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    LabelNode skip = new LabelNode();
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TG, "debugEnabled", "()Z", false));
                    pre.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                    mn.instructions.insertBefore(aloadThis, pre);
                    InsnList post = new InsnList();
                    post.add(skip);
                    post.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{TG, "java/util/List"}, 0, new Object[0]));
                    mn.instructions.insert(mi, post);
                    guarded = true;
                    break;
                }
            }
        }
        if (!guarded) throw new IllegalStateException("Unconditional debug(makeConcatWithConstants) not found in TileGrinder.handleLootCollection");

        addMarker(cn);
        changed[0] = true;
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String suite = args[0];
        String className = args[1];
        Path inFile = Path.of(args[2]);
        Path outFile = Path.of(args[3]);
        byte[] data = Files.readAllBytes(inFile);
        boolean[] changed = {false};
        byte[] out;
        switch (suite + ":" + className) {
            case "mcjty:ScreenControllerTileEntity" -> out = patchScreenController(data, changed);
            case "enderio:CapacitorBankNetwork" -> out = patchCapacitorBankNetwork(data, changed);
            case "enderio:CapacitorBankSavedData" -> out = patchCapacitorBankSavedData(data, changed);
            case "enderio:WirelessChargerBlockEntity" -> out = patchWirelessCharger(data, changed);
            case "enderio:ConduitBlockStateModel" -> out = patchConduitBlockStateModel(data, changed);
            case "adastra:PlanetHandler" -> out = patchPlanetHandler(data, changed);
            case "adastra:OxygenDistributorBlockEntity" -> out = patchOxygenDistributor(data, changed);
            case "adastra:GravityNormalizerBlockEntity" -> out = patchGravityNormalizer(data, changed);
            case "adastra:FloodFill3D" -> out = patchFloodFill3D(data, changed);
            case "draconic:ShieldHudElement" -> out = patchShieldHudElement(data, changed);
            case "draconic:Magnet" -> out = patchMagnet(data, changed);
            case "draconic:TileGrinder" -> out = patchTileGrinder(data, changed);
            default -> throw new IllegalArgumentException("Unknown target: " + suite + ":" + className);
        }
        if (changed[0]) {
            Files.write(outFile, out);
            System.out.println("PATCHED");
        } else {
            System.out.println("ALREADY_PATCHED");
        }
    }
}
"""

CLASS_TARGETS: dict[str, list[tuple[str, str, str]]] = {
    "McJty-Suite-26.4.jar": [
        ("mcjty", "ScreenControllerTileEntity", "mcjty/rftoolsutility/modules/screen/blocks/ScreenControllerTileEntity.class"),
    ],
    "EnderIO-Suite-26.4.jar": [
        ("enderio", "CapacitorBankNetwork", "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork.class"),
        ("enderio", "CapacitorBankSavedData", "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class"),
        ("enderio", "WirelessChargerBlockEntity", "com/enderio/enderio/content/machines/wireless_charger/WirelessChargerBlockEntity.class"),
        ("enderio", "ConduitBlockStateModel", "com/enderio/enderio/client/content/conduits/model/bundle/port/ConduitBlockStateModel.class"),
    ],
    "AdAstra-Suite-26.4.jar": [
        ("adastra", "PlanetHandler", "earth/terrarium/adastra/common/handlers/PlanetHandler.class"),
        ("adastra", "OxygenDistributorBlockEntity", "earth/terrarium/adastra/common/blockentities/machines/OxygenDistributorBlockEntity.class"),
        ("adastra", "GravityNormalizerBlockEntity", "earth/terrarium/adastra/common/blockentities/machines/GravityNormalizerBlockEntity.class"),
        ("adastra", "FloodFill3D", "earth/terrarium/adastra/common/utils/floodfill/FloodFill3D.class"),
    ],
    "Draconic-Suite-26.4.jar": [
        ("draconic", "ShieldHudElement", "com/brandon3055/draconicevolution/client/render/hud/ShieldHudElement.class"),
        ("draconic", "Magnet", "com/brandon3055/draconicevolution/items/tools/Magnet.class"),
        ("draconic", "TileGrinder", "com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder.class"),
    ],
    "ExtremeReactors-Suite-26.4.jar": [],
}

REMOVED_ENTRIES: dict[str, set[str]] = {
    "EnderIO-Suite-26.4.jar": {
        "data/enderio/recipes/darksteel_upgrade.json",
    },
    "Draconic-Suite-26.4.jar": {
        "banner.png",
        "assets/draconicevolution/textures/particle/todo/particles.png",
    },
    "ExtremeReactors-Suite-26.4.jar": {
        "logo_bigreactors.png",
    },
}

STRIP_CACHE_PREFIX_JARS = {"AdAstra-Suite-26.4.jar", "Draconic-Suite-26.4.jar"}


def compile_helper(td: Path, asm_cp: str) -> Path:
    src = td / "PatchOptTechExtra.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    out = td / "classes"
    out.mkdir()
    subprocess.check_call([find_java_tool("javac"), "-cp", asm_cp, "-d", str(out), str(src)])
    return out


def should_remove(jar_name: str, entry_name: str) -> bool:
    if entry_name in REMOVED_ENTRIES.get(jar_name, ()):
        return True
    if jar_name in STRIP_CACHE_PREFIX_JARS and entry_name.startswith(".cache/"):
        return True
    return False


def rewrite_jar_with_removals(jar_path: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in removals or is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        oi.compress_type = zipfile.ZIP_STORED
                    else:
                        oi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def process_jar(jar_path: Path, check_only: bool, helper_dir: Path, asm_cp: str) -> tuple[str, int]:
    jar_name = jar_path.name
    cp = str(helper_dir) + os.pathsep + asm_cp
    java_exe = find_java_tool("java")
    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    needs_patch = False
    before_size = jar_path.stat().st_size

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = zf.namelist()
            for n in names:
                if should_remove(jar_name, n):
                    removals.add(n)
                    needs_patch = True
            for suite, short, entry in CLASS_TARGETS.get(jar_name, []):
                if entry not in names:
                    raise FileNotFoundError(f"Missing {entry} in {jar_name}")
                in_f = tdir / f"{short}.in.class"
                out_f = tdir / f"{short}.out.class"
                in_f.write_bytes(zf.read(entry))
                st = subprocess.check_output(
                    [java_exe, "-cp", cp, "PatchOptTechExtra", suite, short, str(in_f), str(out_f)],
                    text=True,
                ).strip()
                if st == "PATCHED":
                    replacements[entry] = out_f.read_bytes()
                    needs_patch = True
                elif st != "ALREADY_PATCHED":
                    raise RuntimeError(f"Unexpected status {st} for {jar_name}:{short}")

    if not needs_patch:
        return "ALREADY_PATCHED", 0
    if check_only:
        return "NEEDS_PATCH", 0
    rewrite_jar_with_removals(jar_path, replacements, removals)
    delta = jar_path.stat().st_size - before_size
    return f"PATCHED (cls={len([k for k in replacements if k.endswith('.class')])}, rm={len(removals)}, delta={delta:+}B)", delta


def main() -> int:
    ap = argparse.ArgumentParser(description="Slice 6 tech suites bytecode & bloat optimizer (MC 26.4)")
    ap.add_argument("--mods", type=Path, required=True, help="Directory containing suite JARs")
    ap.add_argument("--check", action="store_true", help="Check only (exit 0 if all already patched, 1 otherwise)")
    ap.add_argument("--apply", action="store_true", help="Apply patches in-place (atomic rewrite)")
    args = ap.parse_args()
    if not args.mods.is_dir():
        print(f"Mods dir not found: {args.mods}", file=sys.stderr)
        return 2
    check_only = args.check and not args.apply
    present = [args.mods / name for name in TARGET_JARS if (args.mods / name).is_file()]
    if not present:
        print(f"No target Slice 6 JARs found in {args.mods}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath()
    any_needed = False
    with tempfile.TemporaryDirectory() as td:
        helper_dir = compile_helper(Path(td), asm_cp)
        for jar in present:
            st, _ = process_jar(jar, check_only, helper_dir, asm_cp)
            print(f"{jar.name}: {st}")
            if st == "NEEDS_PATCH":
                any_needed = True
    if check_only:
        return 1 if any_needed else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
