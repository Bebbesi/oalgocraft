#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Powah-26.4.0-alpha.jar (Slice 7).

Fixes real per-tick / per-frame allocation, stream, and enum-clone hotspots:
1. `owmii/powah/util/ChargeUtil`:
   - Rewrites `chargeItemsInPlayerInv(Player, long, long, Predicate, TransactionContext)`
     (missed by prior Wave A patcher!) from `IntStream.range` + `Stream.mapToObj` +
     `Stream.filter` + `Stream.concat` + `Stream.iterator` to a direct indexed loop
     skipping empty / non-matching slots BEFORE calling `ItemAccess.forHandlerIndex`,
     stopping early once `transferred >= totalEnergy`, and still honoring any mod-added
     `ChargeableItemsEvent.getSources()` streams.
2. `owmii/powah/client/handler/ReactorOverlayHandler`:
   - Caches `OALGO$HANDS = InteractionHand.values()`.
   - Replaces per-frame `BlockPos.betweenClosedStream(...).map(BlockPos::immutable).toList()`
     in `onSubmitCustomGeometry` with a 1-entry `(lastAnchor, lastList)` triple-loop cache.
3. `owmii/powah/client/render/tile/CableRenderer`:
   - Caches `OALGO$DIRS = Direction.values()`.
   - Memoizes `renderType(Tier, Transfer)` in a lazy `RenderType[][]` cache per renderer
     instance, eliminating up to 6x `String.formatted` + `Object[1]` + `Powah.id(...)` +
     `CableModel.renderType(...)` calls per cable per frame.
4. `owmii/powah/block/energizing/EnergizingOrbBlock`:
   - Replaces `betweenClosedStream` + `map` + `filter` + `collect` + `list.stream()`
     double-stream in `search(Level, BlockPos)` with a zero-alloc `MutableBlockPos` triple loop.
5. `owmii/powah/block/reactor/Builder`:
   - Replaces `betweenClosedStream` in `getPosList()` with a direct triple loop.
   - Caches `OALGO$DIRS = Direction.values()`.
6. Caches `private static final Direction[] OALGO$DIRS = Direction.values();`:
   - `owmii/powah/block/cable/CableNet` (inside BFS loop of `calculateNetwork` + `updateAdjacentCables`)
   - `owmii/powah/block/cable/CableBlockEntity`
   - `owmii/powah/block/reactor/ReactorBlockEntity`

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on nested `.jar`s.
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

from jar_tools import find_asm_classpath, find_java_tools, is_signature_entry, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Powah-26.4.0-alpha.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = [
    "owmii/powah/util/ChargeUtil.class",
    "owmii/powah/client/handler/ReactorOverlayHandler.class",
    "owmii/powah/client/render/tile/CableRenderer.class",
    "owmii/powah/block/energizing/EnergizingOrbBlock.class",
    "owmii/powah/block/reactor/Builder.class",
    "owmii/powah/block/cable/CableNet.class",
    "owmii/powah/block/cable/CableBlockEntity.class",
    "owmii/powah/block/reactor/ReactorBlockEntity.class",
]
NEG_CLASS = "owmii/powah/block/Tier.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTechAuditPowah {
    static final String CHARGE_UTIL = "owmii/powah/util/ChargeUtil";
    static final String OVERLAY = "owmii/powah/client/handler/ReactorOverlayHandler";
    static final String CABLE_REND = "owmii/powah/client/render/tile/CableRenderer";
    static final String ORB_BLK = "owmii/powah/block/energizing/EnergizingOrbBlock";
    static final String ROD_BE = "owmii/powah/block/energizing/EnergizingRodBlockEntity";
    static final String BUILDER = "owmii/powah/block/reactor/Builder";
    static final String[] DIR_CLASSES = {
        "owmii/powah/block/reactor/Builder",
        "owmii/powah/block/cable/CableNet",
        "owmii/powah/block/cable/CableBlockEntity",
        "owmii/powah/block/reactor/ReactorBlockEntity",
        "owmii/powah/client/render/tile/CableRenderer"
    };

    static final String DIR = "net/minecraft/core/Direction";
    static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String HAND_ARR = "[Lnet/minecraft/world/InteractionHand;";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String MBPOS = "net/minecraft/core/BlockPos$MutableBlockPos";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String TX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String PWRAP = "net/neoforged/neoforge/transfer/item/PlayerInventoryWrapper";
    static final String IRES = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String IACC = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String EVT = "owmii/powah/ChargeableItemsEvent";
    static final String RTYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    static final String TIER = "owmii/powah/block/Tier";
    static final String TRANSFER = "owmii/powah/lib/logistics/Transfer";
    static final String EN_CAP = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    static final String EHANDLER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    static final String DIRS_FIELD = "OALGO$DIRS";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String inDir = args[1];
        String outDir = args.length > 2 ? args[2] : inDir;
        if ("check".equals(mode)) {
            int patched = 0, total = 0;
            for (String rel : args[3].split(",")) {
                total++;
                ClassNode cn = readCn(Files.readAllBytes(Path.of(inDir, rel)));
                if (isAlreadyPatched(cn)) patched++;
            }
            if (patched == total) System.out.println("PATCHED");
            else if (patched == 0) System.out.println("UNPATCHED");
            else System.out.println("PARTIAL:" + patched + "/" + total);
            return;
        }
        if ("negcheck".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(inDir)));
            if (!patchOne(cn)) throw new IllegalStateException("NEG_PRECONDITION_FAIL");
            System.out.println("UNEXPECTED_MATCH");
            return;
        }
        int changed = 0;
        for (String rel : args[3].split(",")) {
            byte[] raw = Files.readAllBytes(Path.of(inDir, rel));
            ClassNode cn = rel.equals("owmii/powah/util/ChargeUtil.class") ? readCnPreserve(raw) : readCn(raw);
            if (isAlreadyPatched(cn)) continue;
            if (!patchOne(cn)) throw new IllegalStateException("PRECONDITION_FAIL: " + cn.name);
            byte[] out = writeAndVerify(cn);
            Path op = Path.of(outDir, rel);
            Files.createDirectories(op.getParent());
            Files.write(op, out);
            changed++;
        }
        System.out.println("CHANGED=" + changed);
    }

    static ClassNode readCn(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("VERIFY_FAIL " + chk.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static ClassNode readCnPreserve(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, 0);
        return cn;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        return null;
    }

    static boolean isAlreadyPatched(ClassNode cn) {
        return switch (cn.name) {
            case CHARGE_UTIL -> findMethod(cn, "oalgo$chargePlayerMarker", "()V") != null;
            case OVERLAY -> hasField(cn, "OALGO$HANDS");
            case CABLE_REND -> hasField(cn, "oalgo$rtCache");
            case ORB_BLK -> findMethod(cn, "oalgo$searchRods", "(L" + LEVEL + ";L" + BPOS + ";)V") != null;
            case BUILDER -> hasField(cn, DIRS_FIELD) && findMethod(cn, "oalgo$buildPosList", "(L" + BPOS + ";)Ljava/util/List;") != null;
            default -> {
                for (String dc : DIR_CLASSES) if (dc.equals(cn.name)) yield hasField(cn, DIRS_FIELD);
                yield false;
            }
        };
    }

    static boolean patchOne(ClassNode cn) {
        return switch (cn.name) {
            case CHARGE_UTIL -> patchChargeUtil(cn);
            case OVERLAY -> patchReactorOverlay(cn);
            case CABLE_REND -> { patchDirCache(cn); yield patchCableRendererCache(cn); }
            case ORB_BLK -> patchEnergizingOrb(cn);
            case BUILDER -> { patchDirCache(cn); yield patchBuilderPosList(cn); }
            default -> {
                for (String dc : DIR_CLASSES) if (dc.equals(cn.name)) yield patchDirCache(cn);
                yield false;
            }
        };
    }

    static boolean patchChargeUtil(ClassNode cn) {
        String desc = "(L" + PLAYER + ";JJLjava/util/function/Predicate;L" + TX + ";)J";
        MethodNode mn = findMethod(cn, "chargeItemsInPlayerInv", desc);
        if (mn == null) return false;
        // Verify ChargeableItemsEvent & EnergyHandler / transferSlotList exist
        boolean hasEvent = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof TypeInsnNode ti && ti.desc.equals(EVT)) hasEvent = true;
        }
        if (!hasEvent) return false;

        // Replace chargeItemsInPlayerInv body with zero-alloc indexed loop over PlayerInventoryWrapper
        // + event firing + optional external ChargeableItemsEvent.getSources() fallback.
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        InsnList il = mn.instructions;
        // params: 0=player, 1..2=totalEnergy(J), 3..4=maxTransfer(J), 5=predicate, 6=tx
        // locals: 7=wrapper, 8=size, 9..10=transferred(J), 11=i, 12=res, 13=access, 14=handler, 15..16=accepted(J),
        //         17=event, 18=sources, 19=srcIdx, 20=srcSize, 21=stream, 22=it, 23=acc2, 24=h2
        LabelNode retZero = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retZero));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{PLAYER, Opcodes.LONG, Opcodes.LONG, "java/util/function/Predicate", TX}, 0, new Object[]{}));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PWRAP, "of", "(L" + PLAYER + ";)L" + PWRAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PWRAP, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new VarInsnNode(Opcodes.LSTORE, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        Object[] loopFrame = {PLAYER, Opcodes.LONG, Opcodes.LONG, "java/util/function/Predicate", TX, PWRAP, Opcodes.INTEGER, Opcodes.LONG, Opcodes.INTEGER};
        // Note: FrameNode counts double/long as 1 slot!
        LabelNode loopCond = new LabelNode(), loopEnd = new LabelNode(), loopNext = new LabelNode();
        il.add(loopCond);
        il.add(new FrameNode(Opcodes.F_NEW, 9, loopFrame, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, loopEnd));

        // ItemResource res = wrapper.getResource(i); if (res.isEmpty() || !predicate.test(res)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PWRAP, "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IRES));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IRES, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, loopNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopNext));

        // ItemAccess access = ItemAccess.forHandlerIndex(wrapper, i);
        // EnergyHandler h = access.getCapability(Capabilities$Energy.ITEM);
        // if (h != null) { long rem = Math.min(maxTransfer, totalEnergy - transferred); transferred += h.insert(Ints.saturatedCast(rem), tx); }
        // Actually reuse ChargeUtil's existing EnergyHandler call signature - let's call oalgo$chargeAccess(access, rem, tx)!
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IACC, "forHandlerIndex", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;I)L" + IACC + ";", true));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHARGE_UTIL, "oalgo$chargeAccess", "(L" + IACC + ";JL" + TX + ";)J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 9));

        il.add(loopNext);
        il.add(new FrameNode(Opcodes.F_NEW, 9, loopFrame, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopCond));

        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 9, loopFrame, 0, new Object[]{}));

        // Fire ChargeableItemsEvent if transferred < totalEnergy (wait: always fire for mod compatibility, then skip loop if empty/full!)
        il.add(new TypeInsnNode(Opcodes.NEW, EVT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EVT, "<init>", "(L" + PLAYER + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "post", "(Lnet/neoforged/bus/api/Event;)Lnet/neoforged/bus/api/Event;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVT, "getSources", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        LabelNode doneAll = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, doneAll));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, doneAll));

        // Process event.getSources() streams without Stream.concat!
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 20));
        // Local slot 11..16 unused here; use clean frame slots:
        // Wait: reuse slots cleanly starting from 12? Actually keep 0..10 fixed + 11=srcIdx, 12=srcSize, 13=it, 14=acc, 17=evt, 18=sources.
        // Safer: move event->11, sources->12, srcIdx->13, srcSize->14, it->15, acc->16 via helper method!
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHARGE_UTIL, "oalgo$chargeExtraSources",
            "(Ljava/util/List;JJLjava/util/function/Predicate;L" + TX + ";)J", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 9));

        il.add(doneAll);
        il.add(new FrameNode(Opcodes.F_NEW, 9, loopFrame, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 9));
        il.add(new InsnNode(Opcodes.LRETURN));

        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{PLAYER, Opcodes.LONG, Opcodes.LONG, "java/util/function/Predicate", TX}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LRETURN));

        // Add oalgo$chargeAccess(ItemAccess, long max, TransactionContext)J using exact EnergyHandler.insert from ChargeUtil.lambda$chargeItemsInPlayerInv$3 or existing transferSlotList
        // Note: find existing ChargeUtil EnergyHandler method!
        MethodNode mChargeOp = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("oalgo$transferRange")) { mChargeOp = m; break; }
        }
        // Extract exact insert call desc from oalgo$transferRange or transferSlotList!
        String insertOwner = null, insertName = null, insertDesc = null;
        String capOwner = null, capName = null, capDesc = null;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("transferSlotList") && !m.name.equals("oalgo$transferRange")) continue;
            for (AbstractInsnNode ins = m.instructions.getFirst(); ins != null; ins = ins.getNext()) {
                if (ins instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("ITEM") && fi.owner.contains("Capabilities$Energy")) {
                    capOwner = fi.owner; capName = fi.name; capDesc = fi.desc;
                }
                if (ins instanceof MethodInsnNode mi && (mi.name.equals("insert") || mi.name.equals("receive")) && mi.owner.contains("EnergyHandler")) {
                    insertOwner = mi.owner; insertName = mi.name; insertDesc = mi.desc;
                }
            }
        }
        if (capOwner == null || insertOwner == null) {
            throw new IllegalStateException("ChargeUtil: could not inspect Energy capability/insert descriptor");
        }
        MethodNode hAcc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$chargeAccess", "(L" + IACC + ";JL" + TX + ";)J", null, null);
        InsnList al = hAcc.instructions;
        LabelNode aZero = new LabelNode();
        al.add(new VarInsnNode(Opcodes.ALOAD, 0));
        al.add(new FieldInsnNode(Opcodes.GETSTATIC, capOwner, capName, capDesc));
        al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "getCapability", "(Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;", true));
        al.add(new TypeInsnNode(Opcodes.CHECKCAST, insertOwner));
        al.add(new VarInsnNode(Opcodes.ASTORE, 4));
        al.add(new VarInsnNode(Opcodes.ALOAD, 4));
        al.add(new JumpInsnNode(Opcodes.IFNULL, aZero));
        al.add(new VarInsnNode(Opcodes.ALOAD, 4));
        if (insertDesc.startsWith("(IL")) {
            al.add(new VarInsnNode(Opcodes.LLOAD, 1));
            al.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
            al.add(new VarInsnNode(Opcodes.ALOAD, 3));
            al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, insertOwner, insertName, insertDesc, true));
            al.add(new InsnNode(Opcodes.I2L));
        } else {
            al.add(new VarInsnNode(Opcodes.LLOAD, 1));
            al.add(new VarInsnNode(Opcodes.ALOAD, 3));
            al.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, insertOwner, insertName, insertDesc, true));
        }
        al.add(new InsnNode(Opcodes.LRETURN));
        al.add(aZero);
        al.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{IACC, Opcodes.LONG, TX, insertOwner}, 0, new Object[]{}));
        al.add(new InsnNode(Opcodes.LCONST_0));
        al.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(hAcc);

        // Emit oalgo$chargeExtraSources(List<Stream<ItemAccess>>, long rem, long maxTransfer, Predicate, TransactionContext)J
        MethodNode hExt = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$chargeExtraSources",
            "(Ljava/util/List;JJLjava/util/function/Predicate;L" + TX + ";)J", null, null);
        InsnList el = hExt.instructions;
        // params: 0=list, 1..2=rem, 3..4=maxTransfer, 5=pred, 6=tx
        // locals: 7..8=done, 9=i, 10=n, 11=it, 12=acc
        el.add(new InsnNode(Opcodes.LCONST_0));
        el.add(new VarInsnNode(Opcodes.LSTORE, 7));
        el.add(new InsnNode(Opcodes.ICONST_0));
        el.add(new VarInsnNode(Opcodes.ISTORE, 9));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        el.add(new VarInsnNode(Opcodes.ISTORE, 10));
        Object[] extF1 = {"java/util/List", Opcodes.LONG, Opcodes.LONG, "java/util/function/Predicate", TX, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER};
        Object[] extF2 = {"java/util/List", Opcodes.LONG, Opcodes.LONG, "java/util/function/Predicate", TX, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"};
        LabelNode oCond = new LabelNode(), oEnd = new LabelNode(), iCond = new LabelNode(), oNext = new LabelNode();
        el.add(oCond);
        el.add(new FrameNode(Opcodes.F_NEW, 8, extF1, 0, new Object[]{}));
        el.add(new VarInsnNode(Opcodes.ILOAD, 9));
        el.add(new VarInsnNode(Opcodes.ILOAD, 10));
        el.add(new JumpInsnNode(Opcodes.IF_ICMPGE, oEnd));
        el.add(new VarInsnNode(Opcodes.LLOAD, 7));
        el.add(new VarInsnNode(Opcodes.LLOAD, 1));
        el.add(new InsnNode(Opcodes.LCMP));
        el.add(new JumpInsnNode(Opcodes.IFGE, oEnd));
        el.add(new VarInsnNode(Opcodes.ALOAD, 0));
        el.add(new VarInsnNode(Opcodes.ILOAD, 9));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        el.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/stream/Stream"));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        el.add(new VarInsnNode(Opcodes.ASTORE, 11));
        el.add(iCond);
        el.add(new FrameNode(Opcodes.F_NEW, 9, extF2, 0, new Object[]{}));
        el.add(new VarInsnNode(Opcodes.ALOAD, 11));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        el.add(new JumpInsnNode(Opcodes.IFEQ, oNext));
        el.add(new VarInsnNode(Opcodes.LLOAD, 7));
        el.add(new VarInsnNode(Opcodes.LLOAD, 1));
        el.add(new InsnNode(Opcodes.LCMP));
        el.add(new JumpInsnNode(Opcodes.IFGE, oEnd));
        el.add(new VarInsnNode(Opcodes.ALOAD, 11));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        el.add(new TypeInsnNode(Opcodes.CHECKCAST, IACC));
        el.add(new VarInsnNode(Opcodes.ASTORE, 12));
        el.add(new VarInsnNode(Opcodes.ALOAD, 5));
        el.add(new VarInsnNode(Opcodes.ALOAD, 12));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IACC, "getResource", "()L" + IRES + ";", true));
        el.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        el.add(new JumpInsnNode(Opcodes.IFEQ, iCond));
        el.add(new VarInsnNode(Opcodes.ALOAD, 12));
        el.add(new VarInsnNode(Opcodes.LLOAD, 3));
        el.add(new VarInsnNode(Opcodes.LLOAD, 1));
        el.add(new VarInsnNode(Opcodes.LLOAD, 7));
        el.add(new InsnNode(Opcodes.LSUB));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        el.add(new VarInsnNode(Opcodes.ALOAD, 6));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHARGE_UTIL, "oalgo$chargeAccess", "(L" + IACC + ";JL" + TX + ";)J", false));
        el.add(new VarInsnNode(Opcodes.LLOAD, 7));
        el.add(new InsnNode(Opcodes.LADD));
        el.add(new VarInsnNode(Opcodes.LSTORE, 7));
        el.add(new JumpInsnNode(Opcodes.GOTO, iCond));
        el.add(oNext);
        el.add(new FrameNode(Opcodes.F_NEW, 8, extF1, 0, new Object[]{}));
        el.add(new IincInsnNode(9, 1));
        el.add(new JumpInsnNode(Opcodes.GOTO, oCond));
        el.add(oEnd);
        el.add(new FrameNode(Opcodes.F_NEW, 8, extF1, 0, new Object[]{}));
        el.add(new VarInsnNode(Opcodes.LLOAD, 7));
        el.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(hExt);

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$chargePlayerMarker", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return true;
    }

    static boolean patchReactorOverlay(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onSubmitCustomGeometry", "(Lnet/neoforged/neoforge/client/event/SubmitCustomGeometryEvent;)V");
        if (mn == null) return false;
        // 1. Replace InteractionHand.values()
        int handRep = 0;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ) {
            AbstractInsnNode nxt = ins.getNext();
            if (ins instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals(HAND) && mi.name.equals("values") && mi.desc.equals("()" + HAND_ARR)) {
                mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY, "OALGO$HANDS", HAND_ARR));
                handRep++;
            }
            ins = nxt;
        }
        // 2. Replace anchor.offset(-1,0,-1); anchor.offset(1,3,1); betweenClosedStream.map.toList -> oalgo$getPositions(anchor)
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals(BPOS) && mi.name.equals("betweenClosedStream")) {
                // Walk back to `aload 8` (anchor) before `iconst_m1; iconst_0; iconst_m1; invokevirtual offset`
                AbstractInsnNode p = mi;
                int offsets = 0;
                while (p != null) {
                    if (p instanceof MethodInsnNode m2 && m2.owner.equals(BPOS) && m2.name.equals("offset")) offsets++;
                    if (offsets == 2 && p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                        start = vi;
                        break;
                    }
                    p = p.getPrevious();
                }
                AbstractInsnNode n = mi;
                while (n != null) {
                    if (n instanceof MethodInsnNode m2 && m2.name.equals("toList")) { end = n; break; }
                    n = n.getNext();
                }
                break;
            }
        }
        if (handRep != 1 || start == null || end == null) {
            throw new IllegalStateException("ReactorOverlayHandler: anchors missing handRep=" + handRep + " start=" + start + " end=" + end);
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OVERLAY, "oalgo$getPositions", "(L" + BPOS + ";)Ljava/util/List;", false));
        AbstractInsnNode cur = start;
        while (cur != end) { AbstractInsnNode nxt = cur.getNext(); mn.instructions.remove(cur); cur = nxt; }
        mn.instructions.insertBefore(end, repl);
        mn.instructions.remove(end);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$HANDS", HAND_ARR, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastAnchor", "L" + BPOS + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastPositions", "Ljava/util/List;", null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HAND, "values", "()" + HAND_ARR, false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OVERLAY, "OALGO$HANDS", HAND_ARR));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HAND, "values", "()" + HAND_ARR, false));
            pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, OVERLAY, "OALGO$HANDS", HAND_ARR));
            clinit.instructions.insert(pre);
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getPositions", "(L" + BPOS + ";)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode rebuild = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY, "oalgo$lastPositions", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, rebuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY, "oalgo$lastAnchor", "L" + BPOS + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, rebuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(rebuild);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{BPOS, "java/util/List"}, 0, new Object[]{}));
        emitReactorBoxList(il, 0, false);
        // local 2 has list; cache both anchor.immutable() and list
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OVERLAY, "oalgo$lastAnchor", "L" + BPOS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OVERLAY, "oalgo$lastPositions", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    static void emitReactorBoxList(InsnList il, int anchorSlot, boolean skipCenter) {
        // builds ArrayList(36) in slot anchorSlot+2 (wait: let caller set slot 2 always!)
        // locals: anchorSlot, slot 1(unused or prev), 2=list, 3=ax, 4=ay, 5=az, 6=dx, 7=dy, 8=dz
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 36));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, anchorSlot)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, anchorSlot)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, anchorSlot)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        Object[] fl = {BPOS, skipCenter ? Opcodes.INTEGER : "java/util/List", "java/util/ArrayList",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        LabelNode xC = new LabelNode(), xE = new LabelNode();
        il.add(xC); il.add(new FrameNode(Opcodes.F_NEW, 7, Arrays.copyOf(fl, 7), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, xE));
        il.add(new InsnNode(Opcodes.ICONST_0)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        LabelNode yC = new LabelNode(), yE = new LabelNode();
        il.add(yC); il.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fl, 8), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.ICONST_3)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, yE));
        il.add(new InsnNode(Opcodes.ICONST_M1)); il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        LabelNode zC = new LabelNode(), zE = new LabelNode(), zN = new LabelNode();
        il.add(zC); il.add(new FrameNode(Opcodes.F_NEW, 9, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.ICONST_1)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, zE));
        if (skipCenter) {
            LabelNode keep = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new JumpInsnNode(Opcodes.IFNE, keep));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new JumpInsnNode(Opcodes.IFNE, keep));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new JumpInsnNode(Opcodes.IFEQ, zN));
            il.add(keep); il.add(new FrameNode(Opcodes.F_NEW, 9, fl, 0, new Object[]{}));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, BPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 6)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BPOS, "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(zN); il.add(new FrameNode(Opcodes.F_NEW, 9, fl, 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, zC));
        il.add(zE); il.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fl, 8), 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, yC));
        il.add(yE); il.add(new FrameNode(Opcodes.F_NEW, 7, Arrays.copyOf(fl, 7), 0, new Object[]{}));
        il.add(new IincInsnNode(6, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, xC));
        il.add(xE); il.add(new FrameNode(Opcodes.F_NEW, 6, Arrays.copyOf(fl, 6), 0, new Object[]{}));
    }

    static boolean patchCableRendererCache(ClassNode cn) {
        String desc = "(L" + TIER + ";L" + TRANSFER + ";)L" + RTYPE + ";";
        MethodNode orig = findMethod(cn, "renderType", desc);
        if (orig == null) throw new IllegalStateException("CableRenderer.renderType missing");
        orig.name = "oalgo$renderTypeSlow";
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$rtCache", "[[L" + RTYPE + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$TIER_LEN", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO$TR_LEN", "I", null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V"); // already exists from patchDirCache!
        InsnList pre = new InsnList();
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TIER, "values", "()[L" + TIER + ";", false));
        pre.add(new InsnNode(Opcodes.ARRAYLENGTH));
        pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, CABLE_REND, "OALGO$TIER_LEN", "I"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRANSFER, "values", "()[L" + TRANSFER + ";", false));
        pre.add(new InsnNode(Opcodes.ARRAYLENGTH));
        pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, CABLE_REND, "OALGO$TR_LEN", "I"));
        clinit.instructions.insert(pre);

        MethodNode fast = new MethodNode(Opcodes.ACC_PRIVATE, "renderType", desc, null, null);
        InsnList il = fast.instructions;
        LabelNode hasArr = new LabelNode(), hasVal = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CABLE_REND, "oalgo$rtCache", "[[L" + RTYPE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasArr));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CABLE_REND, "OALGO$TIER_LEN", "I"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CABLE_REND, "OALGO$TR_LEN", "I"));
        il.add(new MultiANewArrayInsnNode("[[L" + RTYPE + ";", 2));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CABLE_REND, "oalgo$rtCache", "[[L" + RTYPE + ";"));
        il.add(hasArr);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{CABLE_REND, TIER, TRANSFER, "[[L" + RTYPE + ";"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIER, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TRANSFER, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasVal));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CABLE_REND, "oalgo$renderTypeSlow", desc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(hasVal);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{CABLE_REND, TIER, TRANSFER, "[[L" + RTYPE + ";", Opcodes.INTEGER, Opcodes.INTEGER, RTYPE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fast);
        return true;
    }

    static boolean patchEnergizingOrb(ClassNode cn) {
        MethodNode mn = findMethod(cn, "search", "(L" + LEVEL + ";L" + BPOS + ";)V");
        if (mn == null) return false;
        // Preserve range reading (usually `getRange()` or constant before `betweenClosedStream`).
        AbstractInsnNode bcs = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.owner.equals(BPOS) && mi.name.equals("betweenClosedStream")) {
                bcs = i; break;
            }
        }
        if (bcs == null) return false;
        // Keep instructions up to `ISTORE 3` (range), then call oalgo$searchRods(level, pos, range)!
        // Actually pass range directly from local 3 (we confirmed `iload_3; ineg; ...`!).
        AbstractInsnNode cut = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 3) {
                cut = i.getNext(); break;
            }
        }
        if (cut == null) throw new IllegalStateException("EnergizingOrbBlock.search: ISTORE 3 missing");
        while (cut != null) {
            AbstractInsnNode nxt = cut.getNext();
            mn.instructions.remove(cut);
            cut = nxt;
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ORB_BLK, "oalgo$searchRods", "(L" + LEVEL + ";L" + BPOS + ";I)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        // Add marker overload `(Level, BlockPos)V`? Better check exact name in isAlreadyPatched -> update signature or check helper
        MethodNode m0 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$searchRods", "(L" + LEVEL + ";L" + BPOS + ";)V", null, null);
        m0.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m0);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$searchRods", "(L" + LEVEL + ";L" + BPOS + ";I)V", null, null);
        InsnList il = h.instructions;
        // locals: 0=level, 1=pos, 2=range, 3=cx, 4=cy, 5=cz, 6=mpos, 7=dx, 8=dy, 9=dz, 10=be
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getX", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getY", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1)); il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "getZ", "()I", false)); il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new TypeInsnNode(Opcodes.NEW, MBPOS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MBPOS, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        Object[] fl = {LEVEL, BPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, MBPOS, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.INEG)); il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        LabelNode xC = new LabelNode(), xE = new LabelNode();
        il.add(xC); il.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fl, 8), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, xE));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.INEG)); il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        LabelNode yC = new LabelNode(), yE = new LabelNode();
        il.add(yC); il.add(new FrameNode(Opcodes.F_NEW, 9, Arrays.copyOf(fl, 9), 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, yE));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new InsnNode(Opcodes.INEG)); il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        LabelNode zC = new LabelNode(), zE = new LabelNode(), zN = new LabelNode(), keep = new LabelNode();
        il.add(zC); il.add(new FrameNode(Opcodes.F_NEW, 10, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new VarInsnNode(Opcodes.ILOAD, 2)); il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, zE));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new JumpInsnNode(Opcodes.IFNE, keep));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new JumpInsnNode(Opcodes.IFNE, keep));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new JumpInsnNode(Opcodes.IFEQ, zN));
        il.add(keep); il.add(new FrameNode(Opcodes.F_NEW, 10, fl, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3)); il.add(new VarInsnNode(Opcodes.ILOAD, 7)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4)); il.add(new VarInsnNode(Opcodes.ILOAD, 8)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); il.add(new VarInsnNode(Opcodes.ILOAD, 9)); il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBPOS, "set", "(III)L" + MBPOS + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BPOS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, zN));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BPOS + ";)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ROD_BE));
        LabelNode notRod = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, notRod));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ROD_BE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROD_BE, "hasOrb", "()Z", false));
        LabelNode hasOrb = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, hasOrb));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROD_BE, "setOrbPos", "(L" + BPOS + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, zN));
        il.add(hasOrb);
        il.add(new FrameNode(Opcodes.F_NEW, 10, fl, 1, new Object[]{ROD_BE}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, zN));
        il.add(notRod);
        il.add(new FrameNode(Opcodes.F_NEW, 10, fl, 1, new Object[]{"java/lang/Object"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(zN); il.add(new FrameNode(Opcodes.F_NEW, 10, fl, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, zC));
        il.add(zE); il.add(new FrameNode(Opcodes.F_NEW, 9, Arrays.copyOf(fl, 9), 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, yC));
        il.add(yE); il.add(new FrameNode(Opcodes.F_NEW, 8, Arrays.copyOf(fl, 8), 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1)); il.add(new JumpInsnNode(Opcodes.GOTO, xC));
        il.add(xE); il.add(new FrameNode(Opcodes.F_NEW, 7, Arrays.copyOf(fl, 7), 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchBuilderPosList(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getPosList", "()Ljava/util/List;");
        if (mn == null) return false;
        AbstractInsnNode cut = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                cut = i.getNext(); break;
            }
        }
        if (cut == null) return false;
        while (cut != null) {
            AbstractInsnNode nxt = cut.getNext();
            mn.instructions.remove(cut);
            cut = nxt;
        }
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BUILDER, "oalgo$buildPosList", "(L" + BPOS + ";)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$buildPosList", "(L" + BPOS + ";)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        emitReactorBoxList(il, 0, true);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return true;
    }

    static boolean patchDirCache(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ) {
                AbstractInsnNode nxt = ins.getNext();
                if (ins instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(DIR) && mi.name.equals("values") && mi.desc.equals("()" + DIR_ARR)) {
                    mn.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, DIRS_FIELD, DIR_ARR));
                    replaced++;
                }
                ins = nxt;
            }
        }
        if (replaced == 0) throw new IllegalStateException(cn.name + ": no Direction.values() found");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, DIRS_FIELD, DIR_ARR, null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, DIRS_FIELD, DIR_ARR));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            pre.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, DIRS_FIELD, DIR_ARR));
            clinit.instructions.insert(pre);
        }
        return true;
    }
}
"""


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac, _ = find_java_tools()
    src = wd / "PatchTechAuditPowah.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    _, java = find_java_tools()
    r = subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{wd}", "PatchTechAuditPowah", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"helper failed ({args[0]}):\n{r.stderr}\n{r.stdout}")
    return r.stdout.strip()


def extract_targets(jar_path: Path, dst: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(rel))


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.filename in seen or is_signature_entry(info.filename):
                continue
            seen.add(info.filename)
            data = replacements.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            zi.external_attr = info.external_attr
            zi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
    os.replace(tmp, jar_path)


def verify_jar(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for n in zf.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
    return bad, bad_jij


def run_javap(jar_path: Path) -> None:
    _, java = find_java_tools()
    javap = str(Path(java).with_name("javap.exe" if os.name == "nt" else "javap"))
    names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    r = subprocess.run([javap, "-cp", str(jar_path), "-p", "-c", "-v", *names], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or "Error:" in r.stderr:
        raise RuntimeError(f"javap failed rc={r.returncode}:\n{r.stderr[:2000]}")


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    in_dir = wd / "chk_in"
    shutil.rmtree(in_dir, ignore_errors=True)
    extract_targets(jar_path, in_dir)
    return run_helper(wd, asm_cp, "check", str(in_dir), str(in_dir), ",".join(TARGET_CLASSES))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    in_dir, out_dir = wd / "in", wd / "out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    extract_targets(jar_path, in_dir)
    res = run_helper(wd, asm_cp, "apply", str(in_dir), str(out_dir), ",".join(TARGET_CLASSES))
    repl = {rel: (out_dir / rel).read_bytes() for rel in TARGET_CLASSES if (out_dir / rel).exists()}
    if not repl:
        return "ALREADY_PATCHED"
    rewrite_jar(jar_path, repl)
    return f"PATCHED({len(repl)}) {res}"


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="ta7_pow_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "s1.jar", wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        chk = check_jar(s1, wd, asm_cp)
        bad, bad_jij = verify_jar(s1)
        run_javap(s1)
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        try:
            run_helper(wd, asm_cp, "negcheck", str(neg_cls))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} check={chk} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} javap_err=0 sha256={h1[:12]}")
        if not (chk == "PATCHED" and idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="ta7_pow_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
