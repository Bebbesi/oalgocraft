#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x performance patcher for Slice 9 suites (MC 26.4).

Implements verified audit fixes from opt-jar-b-9.md across 5 suite JARs:
  1. Placebo-Suite-26.4.jar
     - ApothSpawnerTile$SpawnerLogicExt: reuse LyingLevel per spawner, probe light 0/15 first,
       check maxNearbyEntities via EntityType before EntityType.loadEntityRecursive, replace
       entity.getSelfAndPassengers().forEach() Stream with iterative loop.
     - LootFabTileEntity: cache stored DataModel holder against ItemResource (no per-tick
       ItemUtil.getStack copy), throttle setChanged() during active fabrication, add 10-tick
       output-full retry cooldown (prevents per-tick Templates.create + simulate insert).
     - DataCenterTileEntity: throttle 7x7x7 (343-block) recheckShell from 20t -> 100t,
       replace redstone-off ItemUtil.getStack(i).isEmpty() with inventory.getResource(i).isEmpty().
  2. Darkhax-Suite-26.4.jar
     - BotanyPotBlockEntity (also covers TieredBotanyPotBlockEntity): smart 20-tick retry
       cooldown on hopper export when empty/unloaded/air-below/no-progress (0-tick harvest
       export latency preserved via reset on harvest), plus level.isLoaded(below) guard,
       plus 20-tick cache for Helpers.getRequiredGrowthTicks per (soil, crop).
  3. Cucumber-Suite-26.4.jar
     - EnderCrafterTileEntity & FluxCrafterTileEntity: cache alternator scan for 20 ticks
       (with isLoaded / !isRemoved validation), throttle sendAlternatorParticles to 5 Hz
       (gameTime % 4 == 0), cache recipe.assemble() mid-craft (fresh on start/completion).
  4. ProductiveBees-Suite-26.4.jar
     - modularbees TileMBModularCore: cache getComponents(Class) in IdentityHashMap using
       for-loop (zero Stream), cleared on unlink() and formStructure().
     - modularbees TileModularBeehive: skip getComponents(MEExportAction.class) when
       sending is empty/stuck, remove redundant ItemStack.copy() before non-mutating
       MBItemInventory.forceInsertItem.
     - AdvancedBeehiveScreen: deduplicate per-frame LOGGER.info spam for missing bee
       ingredients (bounded Set<String>, cap 256, skips tag formatting once logged).
     - AdvancedBeehiveBlockEntity: cache rejected filled BeeCage hash (item+patch+upgrades)
       for 200 ticks so rejected/SolitaryBee cages aren't reconstructed every 23t; rewrite
       acceptsBee() to hoist getIngredientKey, use List.of(), and early-return on match.
     - CatcherBlockEntity: skip upgrade queries when no bees in range, break immediately
       when cages run out, hoist getIngredientKey outside filter loops with early break.
  5. Mystical-Suite-26.4.jar
     - OreInfuserTileEntity, HarvesterTileEntity, EssenceFurnaceTileEntity,
       ReprocessorTileEntity, SoulExtractorTileEntity: throttle fuel-burn setChangedFast()
       (bc 181) to every 16 ticks or when fuelLeft <= 0 (item extraction stays immediate).
     - RecipeIngredientCache.cache: reuse one HashSet<Item> (.clear()) and iterate
       ingredient.items().iterator() directly without .toList().

Uses ClassWriter.COMPUTE_MAXS only (never COMPUTE_FRAMES or EXPAND_FRAMES), explicit
FrameNodes on any new control flow, strips signatures, preserves ZIP_STORED for
META-INF/jarjar/*.jar, and verifies every rewritten class with BasicVerifier.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tools

TARGET_JARS = (
    "Placebo-Suite-26.4.jar",
    "Darkhax-Suite-26.4.jar",
    "Cucumber-Suite-26.4.jar",
    "ProductiveBees-Suite-26.4.jar",
    "Mystical-Suite-26.4.jar",
)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchOptB9 {
    private static final int ACC_PSF = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int ACC_PTS = Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC;
    private static final int ACC_PS  = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int ACC_PSTS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC;

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        return null;
    }

    private static void addFieldIfAbsent(ClassNode cn, int access, String name, String desc, Object value) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(access, name, desc, null, value));
        }
    }

    private static void addMarker(ClassNode cn, String name) {
        addFieldIfAbsent(cn, ACC_PSF, name, "Z", Integer.valueOf(1));
    }

    private static void verifyClass(byte[] bytecode) {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(new org.objectweb.asm.util.CheckClassAdapter(check, true), 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean isIload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ILOAD && vn.var == var;
    }

    private static boolean isAload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ALOAD && vn.var == var;
    }

    private static boolean isMethodCall(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m && m.getOpcode() == opcode
            && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc);
    }

    private static boolean isFieldOp(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f && f.getOpcode() == opcode
            && f.owner.equals(owner) && f.name.equals(name) && f.desc.equals(desc);
    }

    private static void prependStaticCall(MethodNode mn, String owner, String name, String desc, int varLoad) {
        InsnList il = new InsnList();
        if (varLoad >= 0) il.add(new VarInsnNode(Opcodes.ALOAD, varLoad));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, name, desc, false));
        mn.instructions.insert(il);
    }

    // =========================================================================
    // 1. PLACEBO-SUITE: ApothSpawnerTile$SpawnerLogicExt
    // =========================================================================
    private static byte[] patchApothSpawner(byte[] raw, boolean checkOnly) {
        final String C = "dev/shadowsoffire/apothic_spawners/block/ApothSpawnerTile$SpawnerLogicExt";
        final String LY = "dev/shadowsoffire/apothic_spawners/block/LyingLevel";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String ENT = "net/minecraft/world/entity/Entity";
        final String ET = "net/minecraft/world/entity/EntityType";
        final String VI = "net/minecraft/world/level/storage/ValueInput";
        final String ESR = "net/minecraft/world/entity/EntitySpawnReason";
        final String EP = "net/minecraft/world/entity/EntityProcessor";
        final String AABB = "net/minecraft/world/phys/AABB";
        final String SEL = "net/minecraft/world/entity/EntitySelector";
        final String ETT = "net/minecraft/world/level/entity/EntityTypeTest";
        final String MARKER = "oalgo$optB9Spawner";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode st = findMethod(cn, "serverTick", "(L" + SL + ";L" + POS + ";)V");
        if (st == null) throw new IllegalStateException("Missing serverTick in " + C);

        addFieldIfAbsent(cn, ACC_PTS, "oalgo$lyingLevel", "L" + LY + ";", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$lyingOwner", "L" + SL + ";", null);
        addFieldIfAbsent(cn, ACC_PSF, "oalgo$LIGHT_ORDER", "[I", null);

        // Initialize oalgo$LIGHT_ORDER in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList arrInit = new InsnList();
        int[] order = {0, 15, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14};
        arrInit.add(new IntInsnNode(Opcodes.BIPUSH, order.length));
        arrInit.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_INT));
        for (int i = 0; i < order.length; i++) {
            arrInit.add(new InsnNode(Opcodes.DUP));
            arrInit.add(new IntInsnNode(Opcodes.BIPUSH, i));
            arrInit.add(new IntInsnNode(Opcodes.BIPUSH, order[i]));
            arrInit.add(new InsnNode(Opcodes.IASTORE));
        }
        arrInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, C, "oalgo$LIGHT_ORDER", "[I"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            arrInit.add(new InsnNode(Opcodes.RETURN));
            clinit.instructions.add(arrInit);
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(arrInit);
        }

        // 1a. Reuse LyingLevel instance
        int lyingHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && tin.desc.equals(LY)) {
                AbstractInsnNode n1 = nextReal(tin.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP && isAload(n2, 1)
                    && isMethodCall(n3, Opcodes.INVOKESPECIAL, LY, "<init>", "(L" + SL + ";)V")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C, "oalgo$getLyingLevel",
                        "(L" + C + ";L" + SL + ";)L" + LY + ";", false));
                    st.instructions.insertBefore(tin, rep);
                    st.instructions.remove(tin);
                    st.instructions.remove(n1);
                    st.instructions.remove(n2);
                    AbstractInsnNode after = n3.getNext();
                    st.instructions.remove(n3);
                    n = after != null ? after : st.instructions.getLast();
                    lyingHits++;
                    if (n == null) break;
                    continue;
                }
            }
        }
        if (lyingHits == 0) throw new IllegalStateException("LyingLevel pattern not found in " + C);

        // 1b. Probe light 0 and 15 first
        int lightHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, LY, "setFakeLightLevel", "(I)V")) {
                AbstractInsnNode prev = prevReal(n.getPrevious());
                if (prev instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ILOAD) {
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, C, "oalgo$LIGHT_ORDER", "[I"));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, vn.var));
                    rep.add(new InsnNode(Opcodes.IALOAD));
                    st.instructions.insertBefore(prev, rep);
                    st.instructions.remove(prev);
                    lightHits++;
                }
            }
        }
        if (lightHits == 0) throw new IllegalStateException("setFakeLightLevel pattern not found in " + C);

        // 1c. Check maxNearbyEntities before loadEntityRecursive
        int loadHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKESTATIC, ET, "loadEntityRecursive",
                "(L" + VI + ";L" + LVL + ";L" + ESR + ";L" + EP + ";)L" + ENT + ";")) {
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new VarInsnNode(Opcodes.ALOAD, 8));
                pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                st.instructions.insertBefore(n, pre);
                MethodInsnNode m = (MethodInsnNode) n;
                m.owner = C;
                m.name = "oalgo$loadIfUnderCap";
                m.desc = "(L" + VI + ";L" + LVL + ";L" + ESR + ";L" + EP + ";L" + C + ";L" + ET + ";L" + POS + ";)L" + ENT + ";";
                loadHits++;
            }
        }
        if (loadHits == 0) throw new IllegalStateException("loadEntityRecursive pattern not found in " + C);

        // 1d. Replace getSelfAndPassengers().forEach(this::lambda$serverTick$2)
        int streamHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, ENT, "getSelfAndPassengers", "()Ljava/util/stream/Stream;")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (isAload(n1, 0) && n2 instanceof InvokeDynamicInsnNode
                    && isMethodCall(n3, Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "forEach", "(Ljava/util/function/Consumer;)V")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C, "oalgo$applySelfAndPassengers",
                        "(L" + ENT + ";L" + C + ";)V", false));
                    st.instructions.insertBefore(n, rep);
                    st.instructions.remove(n);
                    st.instructions.remove(n1);
                    st.instructions.remove(n2);
                    AbstractInsnNode after = n3.getNext();
                    st.instructions.remove(n3);
                    streamHits++;
                    if (after == null) break;
                    n = after;
                    continue;
                }
            }
        }
        if (streamHits == 0) throw new IllegalStateException("getSelfAndPassengers stream not found in " + C);

        // Helper: oalgo$getLyingLevel(self, level)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$getLyingLevel", "(L" + C + ";L" + SL + ";)L" + LY + ";", null, null);
            LabelNode lNew = new LabelNode();
            LabelNode lNotNull = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$lyingOwner", "L" + SL + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNew));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$lyingLevel", "L" + LY + ";"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
            m.instructions.add(new InsnNode(Opcodes.POP));
            m.instructions.add(lNew);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, LY));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LY, "<init>", "(L" + SL + ";)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$lyingOwner", "L" + SL + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$lyingLevel", "L" + LY + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNotNull);
            m.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{LY}));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$loadIfUnderCap(vi, level, reason, proc, self, entityType, pos)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$loadIfUnderCap",
                "(L" + VI + ";L" + LVL + ";L" + ESR + ";L" + EP + ";L" + C + ";L" + ET + ";L" + POS + ";)L" + ENT + ";", null, null);
            LabelNode lLoad = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SL));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoad));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lLoad));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SL));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, AABB));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getX", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getY", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getZ", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getX", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getY", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POS, "getZ", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "spawnRange", "I"));
            m.instructions.add(new InsnNode(Opcodes.I2D));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "inflate", "(D)L" + AABB + ";", false));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SEL, "NO_SPECTATORS", "Ljava/util/function/Predicate;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getEntities",
                "(L" + ETT + ";L" + AABB + ";Ljava/util/function/Predicate;)Ljava/util/List;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "maxNearbyEntities", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lLoad));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lLoad);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ET, "loadEntityRecursive",
                "(L" + VI + ";L" + LVL + ";L" + ESR + ";L" + EP + ";)L" + ENT + ";", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$applySelfAndPassengers(entity, self) — recursive, zero Stream
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$applySelfAndPassengers", "(L" + ENT + ";L" + C + ";)V", null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "lambda$serverTick$2", "(L" + ENT + ";)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENT, "getPassengers", "()Ljava/util/List;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(lLoop);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{ENT, C, "java/util/List", Opcodes.INTEGER}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C, "oalgo$applySelfAndPassengers",
                "(L" + ENT + ";L" + C + ";)V", false));
            m.instructions.add(new IincInsnNode(3, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lEnd);
            m.instructions.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 1b. PLACEBO-SUITE: LootFabTileEntity
    // =========================================================================
    private static byte[] patchLootFab(byte[] raw, boolean checkOnly) {
        final String C = "dev/shadowsoffire/hostilenetworks/tile/LootFabTileEntity";
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String RH = "net/neoforged/neoforge/transfer/ResourceHandler";
        final String IR = "net/neoforged/neoforge/transfer/item/ItemResource";
        final String IU = "net/neoforged/neoforge/transfer/item/ItemUtil";
        final String DMI = "dev/shadowsoffire/hostilenetworks/item/DataModelItem";
        final String DH = "dev/shadowsoffire/placebo/dynreg/DynamicHolder";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String MARKER = "oalgo$optB9LootFab";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        String stDesc = "(L" + LVL + ";L" + POS + ";L" + BS + ";)V";
        MethodNode st = findMethod(cn, "serverTick", stDesc);
        if (st == null) throw new IllegalStateException("Missing serverTick in " + C);

        addFieldIfAbsent(cn, ACC_PTS, "oalgo$fullCooldown", "I", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$lastInputRes", "L" + IR + ";", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$lastModel", "L" + DH + ";", null);

        // Replace ItemUtil.getStack + DataModelItem.getStoredModel with resource-cached helper
        int modelHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKESTATIC, IU, "getStack", "(L" + RH + ";I)L" + IS + ";")) {
                AbstractInsnNode next = nextReal(n.getNext());
                if (isMethodCall(next, Opcodes.INVOKESTATIC, DMI, "getStoredModel", "(L" + IS + ";)L" + DH + ";")) {
                    st.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                    MethodInsnNode m = (MethodInsnNode) n;
                    m.owner = C;
                    m.name = "oalgo$getStoredModelFast";
                    m.desc = "(L" + RH + ";IL" + C + ";)L" + DH + ";";
                    AbstractInsnNode after = next.getNext();
                    st.instructions.remove(next);
                    modelHits++;
                    if (after == null) break;
                    n = after;
                    continue;
                }
            }
        }
        if (modelHits == 0) throw new IllegalStateException("getStoredModel pattern not found in " + C);

        // Throttle setChanged() only on the runtime++ site (preceded by PUTFIELD runtime)
        int scHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, C, "setChanged", "()V")) {
                AbstractInsnNode p1 = prevReal(n.getPrevious());
                AbstractInsnNode p2 = prevReal(p1 != null ? p1.getPrevious() : null);
                if (isFieldOp(p2, Opcodes.PUTFIELD, C, "runtime", "I")) {
                    MethodInsnNode m = (MethodInsnNode) n;
                    m.setOpcode(Opcodes.INVOKESTATIC);
                    m.owner = C;
                    m.name = "oalgo$setChangedThrottled";
                    m.desc = "(L" + C + ";)V";
                    scHits++;
                }
            }
        }
        if (scHits == 0) throw new IllegalStateException("runtime setChanged pattern not found in " + C);

        // Rename serverTick -> oalgo$serverTickImpl and wrap with output-full cooldown
        st.name = "oalgo$serverTickImpl";
        st.access = (st.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        {
            MethodNode w = new MethodNode(Opcodes.ACC_PUBLIC, "serverTick", stDesc, null, null);
            LabelNode lRun = new LabelNode();
            LabelNode lDone = new LabelNode();
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "runtime", "I"));
            w.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 60));
            w.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lRun));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$fullCooldown", "I"));
            w.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRun));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w.instructions.add(new InsnNode(Opcodes.DUP));
            w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$fullCooldown", "I"));
            w.instructions.add(new InsnNode(Opcodes.ICONST_1));
            w.instructions.add(new InsnNode(Opcodes.ISUB));
            w.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$fullCooldown", "I"));
            w.instructions.add(new InsnNode(Opcodes.RETURN));
            w.instructions.add(lRun);
            w.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            w.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, C, "oalgo$serverTickImpl", stDesc, false));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "runtime", "I"));
            w.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 60));
            w.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDone));
            w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            w.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            w.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$fullCooldown", "I"));
            w.instructions.add(lDone);
            w.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            w.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(w);
        }

        // Helper: oalgo$getStoredModelFast(handler, slot, self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$getStoredModelFast",
                "(L" + RH + ";IL" + C + ";)L" + DH + ";", null, null);
            LabelNode lMiss = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RH, "getResource",
                "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IR));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$lastModel", "L" + DH + ";"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$lastInputRes", "L" + IR + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lMiss));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$lastModel", "L" + DH + ";"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lMiss);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{IR}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IU, "getStack", "(L" + RH + ";I)L" + IS + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DMI, "getStoredModel", "(L" + IS + ";)L" + DH + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$lastInputRes", "L" + IR + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$lastModel", "L" + DH + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$setChangedThrottled(self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$setChangedThrottled", "(L" + C + ";)V", null, null);
            LabelNode lCall = new LabelNode();
            LabelNode lRet = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "runtime", "I"));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lCall));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 60));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCall));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            m.instructions.add(new InsnNode(Opcodes.IREM));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            m.instructions.add(lCall);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "setChanged", "()V", false));
            m.instructions.add(lRet);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 1c. PLACEBO-SUITE: DataCenterTileEntity
    // =========================================================================
    private static byte[] patchDataCenter(byte[] raw, boolean checkOnly) {
        final String C = "dev/shadowsoffire/hostilenetworks/tile/DataCenterTileEntity";
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String RH = "net/neoforged/neoforge/transfer/ResourceHandler";
        final String IU = "net/neoforged/neoforge/transfer/item/ItemUtil";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String MARKER = "oalgo$optB9DataCenter";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode st = findMethod(cn, "serverTick", "(L" + LVL + ";L" + POS + ";L" + BS + ";)V");
        if (st == null) throw new IllegalStateException("Missing serverTick in " + C);

        // 1. Throttle shellRecheckTimer 20 -> 100 ticks
        int timerHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isFieldOp(n, Opcodes.PUTFIELD, C, "shellRecheckTimer", "I")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                if (p instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 20) {
                    ii.operand = 100;
                    timerHits++;
                }
            }
        }
        if (timerHits == 0) throw new IllegalStateException("shellRecheckTimer=20 not found in " + C);

        // 2. Replace ItemUtil.getStack(handler, slot).isEmpty() -> handler.getResource(slot).isEmpty()
        int isEmptyHits = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKESTATIC, IU, "getStack", "(L" + RH + ";I)L" + IS + ";")) {
                AbstractInsnNode next = nextReal(n.getNext());
                if (isMethodCall(next, Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z")) {
                    MethodInsnNode m = (MethodInsnNode) n;
                    m.setOpcode(Opcodes.INVOKEINTERFACE);
                    m.owner = RH;
                    m.name = "getResource";
                    m.desc = "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;";
                    m.itf = true;
                    MethodInsnNode m2 = (MethodInsnNode) next;
                    m2.setOpcode(Opcodes.INVOKEINTERFACE);
                    m2.owner = "net/neoforged/neoforge/transfer/resource/Resource";
                    m2.name = "isEmpty";
                    m2.desc = "()Z";
                    m2.itf = true;
                    isEmptyHits++;
                }
            }
        }
        if (isEmptyHits == 0) throw new IllegalStateException("ItemUtil.getStack().isEmpty() not found in " + C);

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 2. DARKHAX-SUITE: BotanyPotBlockEntity
    // =========================================================================
    private static byte[] patchBotanyPot(byte[] raw, boolean checkOnly) {
        final String C = "net/darkhax/botanypots/common/impl/block/entity/BotanyPotBlockEntity";
        final String ABS = "net/darkhax/botanypots/common/impl/block/entity/AbstractBotanyPotBlockEntity";
        final String LVL = "net/minecraft/world/level/Level";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String DIR = "net/minecraft/core/Direction";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String TA = "net/darkhax/bookshelf/common/api/util/TickAccumulator";
        final String CS = "net/darkhax/bookshelf/common/api/function/CachedSupplier";
        final String CTX = "net/darkhax/botanypots/common/api/context/BotanyPotContext";
        final String CROP = "net/darkhax/botanypots/common/api/data/recipes/crop/Crop";
        final String SOIL = "net/darkhax/botanypots/common/api/data/recipes/soil/Soil";
        final String HLP = "net/darkhax/botanypots/common/impl/Helpers";
        final String GH = "net/darkhax/bookshelf/common/api/util/IGameplayHelper";
        final String MARKER = "oalgo$optB9Pot";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode tp = findMethod(cn, "tickPot", "(L" + LVL + ";L" + POS + ";L" + BS + ";L" + C + ";)V");
        if (tp == null) throw new IllegalStateException("Missing tickPot in " + C);

        addFieldIfAbsent(cn, ACC_PTS, "oalgo$exportRetryCd", "I", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$didExport", "Z", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$reqSoil", "Ljava/lang/Object;", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$reqCrop", "Ljava/lang/Object;", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$reqTicks", "I", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$reqNextCheckTick", "J", null);

        // 2a. Cache Helpers.getRequiredGrowthTicks (20t TTL or soil/crop change)
        int reqHits = 0;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKESTATIC, HLP, "getRequiredGrowthTicks",
                "(L" + CTX + ";L" + LVL + ";L" + CROP + ";L" + SOIL + ";)I")) {
                tp.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                MethodInsnNode m = (MethodInsnNode) n;
                m.owner = C;
                m.name = "oalgo$getReqGrowthTicksCached";
                m.desc = "(L" + CTX + ";L" + LVL + ";L" + CROP + ";L" + SOIL + ";L" + C + ";)I";
                reqHits++;
            }
        }
        if (reqHits == 0) throw new IllegalStateException("getRequiredGrowthTicks not found in " + C);

        // 2b. Reset exportRetryCd when growthTime.reset() runs on harvest
        int harvestResetHits = 0;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, TA, "reset", "()V")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                if (isFieldOp(p, Opcodes.GETFIELD, C, "growthTime", "L" + TA + ";")) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$exportRetryCd", "I"));
                    tp.instructions.insert(n, il);
                    harvestResetHits++;
                }
            }
        }
        if (harvestResetHits == 0) throw new IllegalStateException("growthTime.reset not found in " + C);

        // 2c. Smart exportCooldown.getTicks() gate (skip if cooling down, unloaded, or all STORAGE_SLOTS empty)
        int expCheckHits = 0;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, TA, "getTicks", "()F")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                if (isFieldOp(p, Opcodes.GETFIELD, C, "exportCooldown", "L" + TA + ";")) {
                    tp.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                    tp.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 0));
                    MethodInsnNode m = (MethodInsnNode) n;
                    m.setOpcode(Opcodes.INVOKESTATIC);
                    m.owner = C;
                    m.name = "oalgo$checkExportCooldown";
                    m.desc = "(L" + TA + ";L" + C + ";L" + LVL + ";)F";
                    expCheckHits++;
                }
            }
        }
        if (expCheckHits == 0) throw new IllegalStateException("exportCooldown.getTicks not found in " + C);

        // 2d. Track whether inventoryInsert made progress
        int insHits = 0;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEINTERFACE, GH, "inventoryInsert",
                "(L" + SL + ";L" + POS + ";L" + DIR + ";L" + IS + ";)L" + IS + ";")) {
                tp.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                MethodInsnNode m = (MethodInsnNode) n;
                m.setOpcode(Opcodes.INVOKESTATIC);
                m.owner = C;
                m.name = "oalgo$insertTracked";
                m.desc = "(L" + GH + ";L" + SL + ";L" + POS + ";L" + DIR + ";L" + IS + ";L" + C + ";)L" + IS + ";";
                m.itf = false;
                insHits++;
            }
        }
        if (insHits == 0) throw new IllegalStateException("inventoryInsert not found in " + C);

        // 2e. On exportCooldown.reset(), back off 20t if nothing exported
        int expResetHits = 0;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, TA, "reset", "()V")) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                if (isFieldOp(p, Opcodes.GETFIELD, C, "exportCooldown", "L" + TA + ";")) {
                    tp.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                    MethodInsnNode m = (MethodInsnNode) n;
                    m.setOpcode(Opcodes.INVOKESTATIC);
                    m.owner = C;
                    m.name = "oalgo$finishExport";
                    m.desc = "(L" + TA + ";L" + C + ";)V";
                    expResetHits++;
                }
            }
        }
        if (expResetHits == 0) throw new IllegalStateException("exportCooldown.reset not found in " + C);

        // Helper: oalgo$getReqGrowthTicksCached(ctx, level, crop, soil, self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$getReqGrowthTicksCached",
                "(L" + CTX + ";L" + LVL + ";L" + CROP + ";L" + SOIL + ";L" + C + ";)I", null, null);
            LabelNode lRecomp = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getGameTime", "()J", false));
            m.instructions.add(new VarInsnNode(Opcodes.LSTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$reqSoil", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$reqCrop", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$reqNextCheckTick", "J"));
            m.instructions.add(new InsnNode(Opcodes.LCMP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFGE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$reqTicks", "I"));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lRecomp);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.LONG}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HLP, "getRequiredGrowthTicks",
                "(L" + CTX + ";L" + LVL + ";L" + CROP + ";L" + SOIL + ";)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$reqSoil", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$reqCrop", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$reqTicks", "I"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 5));
            m.instructions.add(new LdcInsnNode(Long.valueOf(20L)));
            m.instructions.add(new InsnNode(Opcodes.LADD));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$reqNextCheckTick", "J"));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$checkExportCooldown(acc, self, level) -> >0 skips export
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$checkExportCooldown",
                "(L" + TA + ";L" + C + ";L" + LVL + ";)F", null, null);
            LabelNode lReady = new LabelNode();
            LabelNode lSkip20 = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lHasItem = new LabelNode();
            // if (self.oalgo$exportRetryCd > 0) { self.oalgo$exportRetryCd--; return 1f; }
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$exportRetryCd", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lReady));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$exportRetryCd", "I"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.ISUB));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$exportRetryCd", "I"));
            m.instructions.add(new InsnNode(Opcodes.FCONST_1));
            m.instructions.add(new InsnNode(Opcodes.FRETURN));
            // if (!level.isLoaded(self.below.get())) { cd=20; return 1f; }
            m.instructions.add(lReady);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ABS, "below", "L" + CS + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CS, "get", "()Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, POS));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isLoaded", "(L" + POS + ";)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkip20));
            // check any STORAGE_SLOTS non-empty
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ABS, "STORAGE_SLOTS", "[I"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            m.instructions.add(lLoop);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"[I", Opcodes.INTEGER}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkip20));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            m.instructions.add(new InsnNode(Opcodes.IALOAD));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getItem", "(I)L" + IS + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lHasItem));
            m.instructions.add(new IincInsnNode(4, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lHasItem);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$didExport", "Z"));
            m.instructions.add(new InsnNode(Opcodes.FCONST_0));
            m.instructions.add(new InsnNode(Opcodes.FRETURN));
            m.instructions.add(lSkip20);
            m.instructions.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$exportRetryCd", "I"));
            m.instructions.add(new InsnNode(Opcodes.FCONST_1));
            m.instructions.add(new InsnNode(Opcodes.FRETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$insertTracked(helper, sl, pos, dir, stack, self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$insertTracked",
                "(L" + GH + ";L" + SL + ";L" + POS + ";L" + DIR + ";L" + IS + ";L" + C + ";)L" + IS + ";", null, null);
            LabelNode lDone = new LabelNode();
            LabelNode lMoved = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getCount", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GH, "inventoryInsert",
                "(L" + SL + ";L" + POS + ";L" + DIR + ";L" + IS + ";)L" + IS + ";", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lMoved));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getCount", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lDone));
            m.instructions.add(lMoved);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, IS}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$didExport", "Z"));
            m.instructions.add(lDone);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$finishExport(acc, self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$finishExport", "(L" + TA + ";L" + C + ";)V", null, null);
            LabelNode lEnd = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TA, "reset", "()V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$didExport", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$exportRetryCd", "I"));
            m.instructions.add(lEnd);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 3. CUCUMBER-SUITE: EnderCrafterTileEntity & FluxCrafterTileEntity
    // =========================================================================
    private static byte[] patchCrafter(byte[] raw, boolean isFlux, boolean checkOnly) {
        final String C = isFlux
            ? "com/blakebr0/extendedcrafting/tileentity/FluxCrafterTileEntity"
            : "com/blakebr0/extendedcrafting/tileentity/EnderCrafterTileEntity";
        final String REC = isFlux
            ? "com/blakebr0/extendedcrafting/api/crafting/IFluxCrafterRecipe"
            : "com/blakebr0/extendedcrafting/api/crafting/IEnderCrafterRecipe";
        final String ALT_M = isFlux ? "getAlternators" : "getAlternatorPositions";
        final String ALT_T = isFlux
            ? "com/blakebr0/extendedcrafting/tileentity/FluxAlternatorTileEntity"
            : "net/minecraft/core/BlockPos";
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String DIR = "net/minecraft/core/Direction";
        final String RI = "net/minecraft/world/item/crafting/RecipeInput";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String MARKER = "oalgo$optB9Crafter";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode tick = findMethod(cn, "tick", "(L" + LVL + ";L" + POS + ";L" + BS + ";L" + C + ";)V");
        if (tick == null) throw new IllegalStateException("Missing tick in " + C);

        addFieldIfAbsent(cn, ACC_PTS, "oalgo$cachedAlts", "Ljava/util/List;", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$altCd", "I", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$cachedOut", "L" + IS + ";", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$cachedOutRecipe", "Ljava/lang/Object;", null);

        // 3a. Alternator cache
        int altHits = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, C, ALT_M, "()Ljava/util/List;")) {
                MethodInsnNode m = (MethodInsnNode) n;
                m.setOpcode(Opcodes.INVOKESTATIC);
                m.name = "oalgo$getCachedAlts";
                m.desc = "(L" + C + ";)Ljava/util/List;";
                altHits++;
            }
        }
        if (altHits == 0) throw new IllegalStateException(ALT_M + " not found in " + C);

        // 3b. Particle throttle (5 Hz: gameTime % 4 == 0)
        int partHits = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, C, "sendAlternatorParticles", "(L" + POS + ";L" + DIR + ";)V")) {
                MethodInsnNode m = (MethodInsnNode) n;
                m.setOpcode(Opcodes.INVOKESTATIC);
                m.name = "oalgo$sendParticlesThrottled";
                m.desc = "(L" + C + ";L" + POS + ";L" + DIR + ";)V";
                partHits++;
            }
        }
        if (partHits == 0) throw new IllegalStateException("sendAlternatorParticles not found in " + C);

        // 3c. Cache recipe.assemble() mid-craft
        int asmHits = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEINTERFACE, REC, "assemble", "(L" + RI + ";)L" + IS + ";")) {
                tick.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                MethodInsnNode m = (MethodInsnNode) n;
                m.setOpcode(Opcodes.INVOKESTATIC);
                m.owner = C;
                m.name = "oalgo$assembleCached";
                m.desc = "(L" + REC + ";L" + RI + ";L" + C + ";)L" + IS + ";";
                m.itf = false;
                asmHits++;
            }
        }
        if (asmHits == 0) throw new IllegalStateException("assemble not found in " + C);

        // Helper: oalgo$getCachedAlts(self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$getCachedAlts", "(L" + C + ";)Ljava/util/List;", null, null);
            LabelNode lRefresh = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lCheckOk = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$cachedAlts", "Ljava/util/List;"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRefresh));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$altCd", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRefresh));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$altCd", "I"));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.ISUB));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$altCd", "I"));
            // Quick validate cached entries are still loaded (and not removed for FluxAlternator)
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getLevel", "()L" + LVL + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRefresh));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(lLoop);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"java/util/List", LVL, Opcodes.INTEGER}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCheckOk));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ALT_T));
            if (isFlux) {
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALT_T, "isRemoved", "()Z", false));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRefresh));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALT_T, "getBlockPos", "()L" + POS + ";", false));
            } else {
                m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            }
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "isLoaded", "(L" + POS + ";)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRefresh));
            m.instructions.add(new IincInsnNode(3, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lCheckOk);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lRefresh);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{C}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, ALT_M, "()Ljava/util/List;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$cachedAlts", "Ljava/util/List;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$altCd", "I"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$sendParticlesThrottled(self, pos, dir)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$sendParticlesThrottled",
                "(L" + C + ";L" + POS + ";L" + DIR + ";)V", null, null);
            LabelNode lSkip = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getLevel", "()L" + LVL + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getGameTime", "()J", false));
            m.instructions.add(new LdcInsnNode(Long.valueOf(3L)));
            m.instructions.add(new InsnNode(Opcodes.LAND));
            m.instructions.add(new InsnNode(Opcodes.LCONST_0));
            m.instructions.add(new InsnNode(Opcodes.LCMP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "sendAlternatorParticles",
                "(L" + POS + ";L" + DIR + ";)V", false));
            m.instructions.add(lSkip);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{LVL}, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$assembleCached(recipe, input, self)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$assembleCached",
                "(L" + REC + ";L" + RI + ";L" + C + ";)L" + IS + ";", null, null);
            LabelNode lRecomp = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "isGridChanged", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "progress", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "progress", "I"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "progressReq", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$cachedOutRecipe", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$cachedOut", "L" + IS + ";"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRecomp));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$cachedOut", "L" + IS + ";"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lRecomp);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REC, "assemble", "(L" + RI + ";)L" + IS + ";", true));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$cachedOutRecipe", "Ljava/lang/Object;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$cachedOut", "L" + IS + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 4a. PRODUCTIVEBEES-SUITE (modularbees): TileMBModularCore
    // =========================================================================
    private static byte[] patchMbCore(byte[] raw, boolean checkOnly) {
        final String C = "com/glodblock/github/modularbees/common/tileentities/base/TileMBModularCore";
        final String TRY = "com/glodblock/github/modularbees/util/TryResult";
        final String MARKER = "oalgo$optB9MbCore";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode gc = findMethod(cn, "getComponents", "(Ljava/lang/Class;)Ljava/util/List;");
        MethodNode ul = findMethod(cn, "unlink", "()V");
        MethodNode fs = findMethod(cn, "formStructure", "()V");
        if (gc == null || ul == null || fs == null) throw new IllegalStateException("Missing methods in " + C);

        addFieldIfAbsent(cn, ACC_PTS, "oalgo$compCache", "Ljava/util/IdentityHashMap;", null);

        // Replace getComponents with cached IdentityHashMap + for-loop (zero Stream)
        gc.instructions.clear();
        gc.tryCatchBlocks.clear();
        gc.localVariables = null;
        LabelNode lHasMap = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lSkipAdd = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "formed", "L" + TRY + ";"));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TRY, "ok", "()Z", false));
        LabelNode lFormed = new LabelNode();
        gc.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFormed));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        gc.instructions.add(new InsnNode(Opcodes.ARETURN));
        gc.instructions.add(lFormed);
        gc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$compCache", "Ljava/util/IdentityHashMap;"));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gc.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasMap));
        gc.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        gc.instructions.add(new InsnNode(Opcodes.DUP));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gc.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$compCache", "Ljava/util/IdentityHashMap;"));
        gc.instructions.add(lHasMap);
        gc.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/IdentityHashMap"}, 0, null));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gc.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gc.instructions.add(new InsnNode(Opcodes.ARETURN));
        gc.instructions.add(lMiss);
        gc.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        gc.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        gc.instructions.add(new InsnNode(Opcodes.DUP));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "components", "Ljava/util/List;"));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        gc.instructions.add(new InsnNode(Opcodes.ICONST_0));
        gc.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        gc.instructions.add(lLoop);
        gc.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"java/util/ArrayList", "java/util/List", Opcodes.INTEGER}, 0, null));
        gc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        gc.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoopEnd));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        gc.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkipAdd));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        gc.instructions.add(new InsnNode(Opcodes.POP));
        gc.instructions.add(lSkipAdd);
        gc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        gc.instructions.add(new IincInsnNode(6, 1));
        gc.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        gc.instructions.add(lLoopEnd);
        gc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lStore = new LabelNode();
        gc.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        gc.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));
        gc.instructions.add(lNonEmpty);
        gc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "unmodifiableList",
            "(Ljava/util/List;)Ljava/util/List;", false));
        gc.instructions.add(lStore);
        gc.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/util/List"}));
        gc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        gc.instructions.add(new InsnNode(Opcodes.POP));
        gc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gc.instructions.add(new InsnNode(Opcodes.ARETURN));

        // Clear cache in unlink() and formStructure()
        prependStaticCall(ul, C, "oalgo$clearCompCache", "(L" + C + ";)V", 0);
        prependStaticCall(fs, C, "oalgo$clearCompCache", "(L" + C + ";)V", 0);

        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$clearCompCache", "(L" + C + ";)V", null, null);
            LabelNode lEnd = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$compCache", "Ljava/util/IdentityHashMap;"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$compCache", "Ljava/util/IdentityHashMap;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "clear", "()V", false));
            m.instructions.add(lEnd);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 4b. PRODUCTIVEBEES-SUITE (modularbees): TileModularBeehive
    // =========================================================================
    private static byte[] patchMbHive(byte[] raw, boolean checkOnly) {
        final String C = "com/glodblock/github/modularbees/common/tileentities/hive/TileModularBeehive";
        final String LVL = "net/minecraft/world/level/Level";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String BIG = "com/glodblock/github/modularbees/common/inventory/MBBigItemInventory";
        final String MARKER = "oalgo$optB9MbHive";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode lt = findMethod(cn, "logicTick", "(L" + LVL + ";L" + BS + ";Ljava/util/List;)V");
        if (lt == null) throw new IllegalStateException("Missing logicTick in " + C);

        // 1. Replace getComponents(Class) with oalgo$getExportIfSending
        int gcHits = 0;
        for (AbstractInsnNode n = lt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, C, "getComponents", "(Ljava/lang/Class;)Ljava/util/List;")) {
                MethodInsnNode m = (MethodInsnNode) n;
                m.setOpcode(Opcodes.INVOKESTATIC);
                m.name = "oalgo$getExportIfSending";
                m.desc = "(L" + C + ";Ljava/lang/Class;)Ljava/util/List;";
                gcHits++;
            }
        }
        if (gcHits == 0) throw new IllegalStateException("getComponents not found in " + C);

        // 2. Remove redundant ItemStack.copy() directly before forceInsertItem (non-mutating) and outer ASTORE 7
        int copyRemoved = 0;
        for (AbstractInsnNode n = lt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, IS, "copy", "()L" + IS + ";")) {
                AbstractInsnNode next = nextReal(n.getNext());
                if (next instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ASTORE && vn.var == 7) {
                    AbstractInsnNode after = n.getNext();
                    lt.instructions.remove(n);
                    copyRemoved++;
                    n = after;
                    if (n == null) break;
                    continue;
                }
                if (next != null && next.getOpcode() == Opcodes.ICONST_0) {
                    AbstractInsnNode n2 = nextReal(next.getNext());
                    if (isMethodCall(n2, Opcodes.INVOKEVIRTUAL, BIG, "forceInsertItem", "(IL" + IS + ";Z)L" + IS + ";")) {
                        AbstractInsnNode after = n.getNext();
                        lt.instructions.remove(n);
                        copyRemoved++;
                        n = after;
                        if (n == null) break;
                        continue;
                    }
                }
            }
        }
        if (copyRemoved == 0) throw new IllegalStateException("ItemStack.copy() not found in " + C);

        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$getExportIfSending", "(L" + C + ";Ljava/lang/Class;)Ljava/util/List;", null, null);
            LabelNode lFetch = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "stuck", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFetch));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "sending", "Ljava/util/List;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            LabelNode lNotEmpty = new LabelNode();
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
            m.instructions.add(lFetch);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNotEmpty);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getComponents", "(Ljava/lang/Class;)Ljava/util/List;", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 4c. PRODUCTIVEBEES-SUITE: AdvancedBeehiveScreen (per-frame LOGGER.info)
    // =========================================================================
    private static byte[] patchBeehiveScreen(byte[] raw, boolean checkOnly) {
        final String C = "cy/jdkdigital/productivebees/container/gui/AdvancedBeehiveScreen";
        final String LOG = "org/apache/logging/log4j/Logger";
        final String PB = "cy/jdkdigital/productivebees/ProductiveBees";
        final String CTAG = "net/minecraft/nbt/CompoundTag";
        final String MARKER = "oalgo$optB9Screen";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode eb = findMethod(cn, "extractBackground", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (eb == null) throw new IllegalStateException("Missing extractBackground in " + C);

        addFieldIfAbsent(cn, ACC_PSTS, "oalgo$loggedMissing", "Ljava/util/Set;", null);

        // Replace GETSTATIC ProductiveBees.LOGGER .. INVOKEINTERFACE Logger.info(String)V
        // with ALOAD 11 (beeType); ALOAD 10 (tag); ALOAD 5 (posMap); ILOAD 7 (idx); INVOKESTATIC oalgo$logMissingBee(...)V
        int hits = 0;
        for (AbstractInsnNode n = eb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isFieldOp(n, Opcodes.GETSTATIC, PB, "LOGGER", "L" + LOG + ";")) {
                AbstractInsnNode end = n;
                boolean found = false;
                for (int step = 0; step < 24 && end != null; step++) {
                    end = end.getNext();
                    if (isMethodCall(end, Opcodes.INVOKEINTERFACE, LOG, "info", "(Ljava/lang/String;)V")) {
                        found = true;
                        break;
                    }
                }
                if (found) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 11));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 10));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C, "oalgo$logMissingBee",
                        "(Ljava/lang/String;L" + CTAG + ";Ljava/util/HashMap;I)V", false));
                    eb.instructions.insertBefore(n, rep);
                    AbstractInsnNode cur = n;
                    AbstractInsnNode after = end.getNext();
                    while (cur != after) {
                        AbstractInsnNode nx = cur.getNext();
                        eb.instructions.remove(cur);
                        cur = nx;
                    }
                    hits++;
                    n = after;
                    if (n == null) break;
                    continue;
                }
            }
        }
        if (hits == 0) throw new IllegalStateException("LOGGER.info spam site not found in " + C);

        // Helper: oalgo$logMissingBee(beeType, tag, posMap, idx) — dedupe by beeType, cap 256
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$logMissingBee",
                "(Ljava/lang/String;L" + CTAG + ";Ljava/util/HashMap;I)V", null, null);
            LabelNode lHasSet = new LabelNode();
            LabelNode lSkip = new LabelNode();
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C, "oalgo$loggedMissing", "Ljava/util/Set;"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasSet));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedSet",
                "(Ljava/util/Set;)Ljava/util/Set;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, C, "oalgo$loggedMissing", "Ljava/util/Set;"));
            m.instructions.add(lHasSet);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Set"}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            m.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkip));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PB, "LOGGER", "L" + LOG + ";"));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new LdcInsnNode("Missing bee ingredient in hive GUI slot "));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
            m.instructions.add(new LdcInsnNode(" type="));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            m.instructions.add(new LdcInsnNode(" tag="));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOG, "info", "(Ljava/lang/String;)V", true));
            m.instructions.add(lSkip);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 4d. PRODUCTIVEBEES-SUITE: AdvancedBeehiveBlockEntity
    // =========================================================================
    private static byte[] patchAdvBeehive(byte[] raw, boolean checkOnly) {
        final String C = "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity";
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String BEE = "net/minecraft/world/entity/animal/bee/Bee";
        final String SOL = "cy/jdkdigital/productivebees/common/entity/bee/SolitaryBee";
        final String CAGE = "cy/jdkdigital/productivebees/common/item/BeeCage";
        final String BIF = "cy/jdkdigital/productivebees/common/crafting/ingredient/BeeIngredientFactory";
        final String UH = "cy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$UpgradeHandler";
        final String LI = "cy/jdkdigital/productivelib/registry/LibItems";
        final String MDC = "cy/jdkdigital/productivelib/registry/ModDataComponents";
        final String DI = "net/neoforged/neoforge/registries/DeferredItem";
        final String IT = "net/minecraft/world/item/Item";
        final String ID = "net/minecraft/resources/Identifier";
        final String MARKER = "oalgo$optB9Hive";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode tick = findMethod(cn, "tick", "(L" + LVL + ";L" + POS + ";L" + BS + ";L" + C + ";)V");
        MethodNode acc = findMethod(cn, "acceptsBee", "(L" + BEE + ";)Z");
        if (tick == null || acc == null) throw new IllegalStateException("Missing tick/acceptsBee in " + C);

        addFieldIfAbsent(cn, ACC_PTS, "oalgo$rejCageHash", "I", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$rejUpgHash", "I", null);
        addFieldIfAbsent(cn, ACC_PTS, "oalgo$rejUntilTick", "J", null);

        // 4d-1. Cache rejected filled BeeCage lookup in tick()
        int hits = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKESTATIC, CAGE, "getEntityFromStack", "(L" + IS + ";L" + LVL + ";Z)L" + BEE + ";")) {
                tick.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 3));
                MethodInsnNode m = (MethodInsnNode) n;
                m.owner = C;
                m.name = "oalgo$getEntityCached";
                m.desc = "(L" + IS + ";L" + LVL + ";ZL" + C + ";)L" + BEE + ";";
                hits++;
            }
        }
        if (hits == 0) throw new IllegalStateException("getEntityFromStack not found in " + C);

        // 4d-2. Rewrite acceptsBee(Bee): List.of(), hoist getIngredientKey, early return true
        acc.instructions.clear();
        acc.tryCatchBlocks.clear();
        acc.localVariables = null;
        LabelNode lHasFilters = new LabelNode();
        LabelNode lUpgLoop = new LabelNode();
        LabelNode lIdLoop = new LabelNode();
        LabelNode lNextUpg = new LabelNode();
        LabelNode lReturnFalse = new LabelNode();
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        acc.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, LI, "UPGRADE_ENTITY_FILTER", "L" + DI + ";"));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DI, "get", "()Ljava/lang/Object;", false));
        acc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IT));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getInstalledUpgrades", "(L" + IT + ";)Ljava/util/List;", false));
        acc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        acc.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lHasFilters));
        acc.instructions.add(new InsnNode(Opcodes.ICONST_1));
        acc.instructions.add(new InsnNode(Opcodes.IRETURN));
        acc.instructions.add(lHasFilters);
        acc.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BIF, "getIngredientKey", "(L" + BEE + ";)Ljava/lang/String;", false));
        acc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        acc.instructions.add(new InsnNode(Opcodes.ICONST_0));
        acc.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        acc.instructions.add(lUpgLoop);
        acc.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, null));
        acc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        acc.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReturnFalse));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        acc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        acc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IS));
        acc.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MDC, "ENTITY_TYPE_LIST", "Ljava/util/function/Supplier;"));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getOrDefault",
            "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
        acc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        acc.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        acc.instructions.add(new InsnNode(Opcodes.ICONST_0));
        acc.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        acc.instructions.add(lIdLoop);
        acc.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, null));
        acc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        acc.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextUpg));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        acc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        acc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ID));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "toString", "()Ljava/lang/String;", false));
        acc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        acc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        LabelNode lNoMatch = new LabelNode();
        acc.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoMatch));
        acc.instructions.add(new InsnNode(Opcodes.ICONST_1));
        acc.instructions.add(new InsnNode(Opcodes.IRETURN));
        acc.instructions.add(lNoMatch);
        acc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        acc.instructions.add(new IincInsnNode(6, 1));
        acc.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIdLoop));
        acc.instructions.add(lNextUpg);
        acc.instructions.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        acc.instructions.add(new IincInsnNode(4, 1));
        acc.instructions.add(new JumpInsnNode(Opcodes.GOTO, lUpgLoop));
        acc.instructions.add(lReturnFalse);
        acc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        acc.instructions.add(new InsnNode(Opcodes.ICONST_0));
        acc.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Helper: oalgo$upgradeHash(hive)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$upgradeHash", "(L" + C + ";)I", null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "upgradeHandler", "L" + UH + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(lLoop);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, UH, Opcodes.INTEGER}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UH, "getSlots", "()I", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, UH, "getStackInSlot", "(I)L" + IS + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
            m.instructions.add(new InsnNode(Opcodes.IMUL));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getItem", "()L" + IT + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I", false));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
            m.instructions.add(new InsnNode(Opcodes.IMUL));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getComponentsPatch",
                "()Lnet/minecraft/core/component/DataComponentPatch;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "hashCode", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
            m.instructions.add(new IincInsnNode(3, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lEnd);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{C, Opcodes.INTEGER}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // Helper: oalgo$getEntityCached(cage, level, withData, hive)
        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$getEntityCached",
                "(L" + IS + ";L" + LVL + ";ZL" + C + ";)L" + BEE + ";", null, null);
            LabelNode lLookup = new LabelNode();
            LabelNode lReject = new LabelNode();
            LabelNode lAccept = new LabelNode();
            // cageHash = identityHash(item)*31 + patch.hashCode()
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getItem", "()L" + IT + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I", false));
            m.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 31));
            m.instructions.add(new InsnNode(Opcodes.IMUL));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getComponentsPatch",
                "()Lnet/minecraft/core/component/DataComponentPatch;", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "hashCode", "()I", false));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C, "oalgo$upgradeHash", "(L" + C + ";)I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getGameTime", "()J", false));
            m.instructions.add(new VarInsnNode(Opcodes.LSTORE, 6));
            // if (now < rejUntil && cageHash == rejCage && upgHash == rejUpg) return null;
            m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$rejUntilTick", "J"));
            m.instructions.add(new InsnNode(Opcodes.LCMP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFGE, lLookup));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$rejCageHash", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLookup));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "oalgo$rejUpgHash", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLookup));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lLookup);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CAGE, "getEntityFromStack",
                "(L" + IS + ";L" + LVL + ";Z)L" + BEE + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lReject));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SOL));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lReject));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "acceptsBee", "(L" + BEE + ";)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAccept));
            m.instructions.add(lReject);
            m.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{BEE}, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$rejCageHash", "I"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$rejUpgHash", "I"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 6));
            m.instructions.add(new LdcInsnNode(Long.valueOf(200L)));
            m.instructions.add(new InsnNode(Opcodes.LADD));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "oalgo$rejUntilTick", "J"));
            m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lAccept);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 4e. PRODUCTIVEBEES-SUITE: CatcherBlockEntity
    // =========================================================================
    private static byte[] patchCatcher(byte[] raw, boolean checkOnly) {
        final String C = "cy/jdkdigital/productivebees/common/block/entity/CatcherBlockEntity";
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String IS = "net/minecraft/world/item/ItemStack";
        final String IT = "net/minecraft/world/item/Item";
        final String BEE = "net/minecraft/world/entity/animal/bee/Bee";
        final String CAGE = "cy/jdkdigital/productivebees/common/item/BeeCage";
        final String BIF = "cy/jdkdigital/productivebees/common/crafting/ingredient/BeeIngredientFactory";
        final String INV = "cy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$BlockEntityItemStackHandler";
        final String LI = "cy/jdkdigital/productivelib/registry/LibItems";
        final String MDC = "cy/jdkdigital/productivelib/registry/ModDataComponents";
        final String DI = "net/neoforged/neoforge/registries/DeferredItem";
        final String ID = "net/minecraft/resources/Identifier";
        final String MARKER = "oalgo$optB9Catcher";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode tick = findMethod(cn, "tick", "(L" + LVL + ";L" + POS + ";L" + BS + ";L" + C + ";)V");
        if (tick == null) throw new IllegalStateException("Missing tick in " + C);

        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        tick.localVariables = null;
        LabelNode lRet = new LabelNode();
        LabelNode lSlotLoop = new LabelNode();
        LabelNode lHaveEmpty = new LabelNode();
        LabelNode lNextSlot = new LabelNode();
        LabelNode lBeeLoop = new LabelNode();
        LabelNode lNextBee = new LabelNode();
        LabelNode lCheckBaby = new LabelNode();
        LabelNode lCheckFilter = new LabelNode();
        LabelNode lUpgLoop = new LabelNode();
        LabelNode lIdLoop = new LabelNode();
        LabelNode lNextUpg = new LabelNode();
        LabelNode lMatched = new LabelNode();
        LabelNode lDoCapture = new LabelNode();

        // tickCounter++; if (tickCounter % 69 != 0) return;
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new InsnNode(Opcodes.DUP));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "tickCounter", "I"));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tick.instructions.add(new InsnNode(Opcodes.IADD));
        tick.instructions.add(new InsnNode(Opcodes.DUP_X1));
        tick.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, C, "tickCounter", "I"));
        tick.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 69));
        tick.instructions.add(new InsnNode(Opcodes.IREM));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        // ItemStack cage = be.inventoryHandler.getStackInSlot(0);
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "inventoryHandler", "L" + INV + ";"));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV, "getStackInSlot", "(I)L" + IS + ";", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getItem", "()L" + IT + ";", false));
        tick.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, CAGE));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CAGE, "isFilled", "(L" + IS + ";)Z", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        // Check at least one empty output slot (1..slots-1)
        tick.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        tick.instructions.add(lSlotLoop);
        tick.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{IS, Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "inventoryHandler", "L" + INV + ";"));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV, "getSlots", "()I", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lHaveEmpty));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "inventoryHandler", "L" + INV + ";"));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV, "getStackInSlot", "(I)L" + IS + ";", false));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNextSlot));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        tick.instructions.add(new JumpInsnNode(Opcodes.GOTO, lHaveEmpty));
        tick.instructions.add(lNextSlot);
        tick.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.add(new IincInsnNode(6, 1));
        tick.instructions.add(new JumpInsnNode(Opcodes.GOTO, lSlotLoop));
        tick.instructions.add(lHaveEmpty);
        tick.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        // Query bees FIRST; skip upgrades if none
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tick.instructions.add(new LdcInsnNode(Type.getType("L" + BEE + ";")));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        // Query upgrades once
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, LI, "UPGRADE_CHILD", "L" + DI + ";"));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DI, "get", "()Ljava/lang/Object;", false));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IT));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getUpgradeCount", "(L" + IT + ";)I", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, LI, "UPGRADE_ADULT", "L" + DI + ";"));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DI, "get", "()Ljava/lang/Object;", false));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IT));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getUpgradeCount", "(L" + IT + ";)I", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, LI, "UPGRADE_ENTITY_FILTER", "L" + DI + ";"));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DI, "get", "()Ljava/lang/Object;", false));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IT));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C, "getInstalledUpgrades", "(L" + IT + ";)Ljava/util/List;", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        // Indexed loop over bees
        tick.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        tick.instructions.add(lBeeLoop);
        tick.instructions.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LVL, POS, BS, C, IS, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER},
            0, new Object[]{}));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        tick.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        // Early break when cages exhausted
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getCount", "()I", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BEE));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFLE, lCheckBaby));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEE, "isBaby", "()Z", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNextBee));
        tick.instructions.add(lCheckBaby);
        tick.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{BEE}, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFLE, lCheckFilter));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEE, "isBaby", "()Z", false));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNextBee));
        tick.instructions.add(lCheckFilter);
        tick.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDoCapture));
        // Hoist beeKey outside upgrade/filter loops with early break
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BIF, "getIngredientKey", "(L" + BEE + ";)Ljava/lang/String;", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 13));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 14));
        tick.instructions.add(lUpgLoop);
        tick.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{"java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        tick.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lMatched));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IS));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MDC, "ENTITY_TYPE_LIST", "Ljava/util/function/Supplier;"));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getOrDefault",
            "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 15));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_0));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 16));
        tick.instructions.add(lIdLoop);
        tick.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 16));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        tick.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextUpg));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 15));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 16));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        tick.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ID));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "toString", "()Ljava/lang/String;", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        LabelNode lNoIdMatch = new LabelNode();
        tick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNoIdMatch));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tick.instructions.add(new VarInsnNode(Opcodes.ISTORE, 13));
        tick.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMatched));
        tick.instructions.add(lNoIdMatch);
        tick.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.add(new IincInsnNode(16, 1));
        tick.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIdLoop));
        tick.instructions.add(lNextUpg);
        tick.instructions.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        tick.instructions.add(new IincInsnNode(14, 1));
        tick.instructions.add(new JumpInsnNode(Opcodes.GOTO, lUpgLoop));
        tick.instructions.add(lMatched);
        tick.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
        tick.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNextBee));
        // Capture bee into new cage stack
        tick.instructions.add(lDoCapture);
        tick.instructions.add(new FrameNode(Opcodes.F_FULL, 12,
            new Object[]{LVL, POS, BS, C, IS, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, BEE},
            0, new Object[]{}));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEE, "setSavedFlowerPos", "(L" + POS + ";)V", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        tick.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, BEE, "hivePos", "L" + POS + ";"));
        tick.instructions.add(new TypeInsnNode(Opcodes.NEW, IS));
        tick.instructions.add(new InsnNode(Opcodes.DUP));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getItem", "()L" + IT + ";", false));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IS, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CAGE, "captureEntity", "(L" + BEE + ";L" + IS + ";)V", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tick.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "inventoryHandler", "L" + INV + ";"));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INV, "addOutput", "(L" + IS + ";)L" + IS + ";", false));
        tick.instructions.add(new InsnNode(Opcodes.POP));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BEE, "discard", "()V", false));
        tick.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tick.instructions.add(new InsnNode(Opcodes.ICONST_1));
        tick.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "shrink", "(I)V", false));
        tick.instructions.add(lNextBee);
        tick.instructions.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{LVL, POS, BS, C, IS, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER},
            0, new Object[]{}));
        tick.instructions.add(new IincInsnNode(10, 1));
        tick.instructions.add(new JumpInsnNode(Opcodes.GOTO, lBeeLoop));
        tick.instructions.add(lRet);
        tick.instructions.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{LVL, POS, BS, C}, 0, new Object[]{}));
        tick.instructions.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 5a. MYSTICAL-SUITE: 5 machine BEs fuel-burn setChangedFast throttle
    // =========================================================================
    private static byte[] patchMysticalMachine(byte[] raw, String internalName, boolean checkOnly) {
        final String LVL = "net/minecraft/world/level/Level";
        final String POS = "net/minecraft/core/BlockPos";
        final String BS = "net/minecraft/world/level/block/state/BlockState";
        final String MARKER = "oalgo$optB9Machine";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + internalName);

        MethodNode tick = findMethod(cn, "tick", "(L" + LVL + ";L" + POS + ";L" + BS + ";L" + internalName + ";)V");
        if (tick == null) throw new IllegalStateException("Missing tick in " + internalName);

        // Replace ONLY the 2nd setChangedFast() call (inside fuelLeft > 0 burn block, preceded by PUTFIELD fuelItemValue)
        int hits = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, internalName, "setChangedFast", "()V")) {
                AbstractInsnNode p1 = prevReal(n.getPrevious()); // ALOAD 3
                AbstractInsnNode p2 = prevReal(p1 != null ? p1.getPrevious() : null); // PUTFIELD fuelItemValue
                if (isFieldOp(p2, Opcodes.PUTFIELD, internalName, "fuelItemValue", "I")) {
                    MethodInsnNode m = (MethodInsnNode) n;
                    m.setOpcode(Opcodes.INVOKESTATIC);
                    m.owner = internalName;
                    m.name = "oalgo$setChangedBurn";
                    m.desc = "(L" + internalName + ";)V";
                    hits++;
                }
            }
        }
        if (hits == 0) throw new IllegalStateException("fuel-burn setChangedFast not found in " + internalName);

        {
            MethodNode m = new MethodNode(ACC_PS, "oalgo$setChangedBurn", "(L" + internalName + ";)V", null, null);
            LabelNode lCall = new LabelNode();
            LabelNode lRet = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "fuelLeft", "I"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lCall));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, internalName, "getLevel", "()L" + LVL + ";", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL, "getGameTime", "()J", false));
            m.instructions.add(new LdcInsnNode(Long.valueOf(15L)));
            m.instructions.add(new InsnNode(Opcodes.LAND));
            m.instructions.add(new InsnNode(Opcodes.LCONST_0));
            m.instructions.add(new InsnNode(Opcodes.LCMP));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            m.instructions.add(lCall);
            m.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{internalName}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, internalName, "setChangedFast", "()V", false));
            m.instructions.add(lRet);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // 5b. MYSTICAL-SUITE: RecipeIngredientCache.cache
    // =========================================================================
    private static byte[] patchRecipeIngredientCache(byte[] raw, boolean checkOnly) {
        final String C = "com/blakebr0/mysticalagriculture/util/RecipeIngredientCache";
        final String RM = "net/minecraft/world/item/crafting/RecipeManager";
        final String RMAP = "net/minecraft/world/item/crafting/RecipeMap";
        final String RT = "net/minecraft/world/item/crafting/RecipeType";
        final String RH = "net/minecraft/world/item/crafting/RecipeHolder";
        final String ING = "net/minecraft/world/item/crafting/Ingredient";
        final String HL = "net/minecraft/core/Holder";
        final String IT = "net/minecraft/world/item/Item";
        final String FN = "com/google/common/base/Function";
        final String MARKER = "oalgo$optB9RecCache";

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return null;
        if (checkOnly) throw new IllegalStateException("UNPATCHED: " + C);

        MethodNode cache = findMethod(cn, "cache", "(L" + RM + ";L" + RT + ";L" + FN + ";)V");
        if (cache == null) throw new IllegalStateException("Missing cache in " + C);

        cache.instructions.clear();
        cache.tryCatchBlocks.clear();
        cache.localVariables = null;
        LabelNode lRecLoop = new LabelNode();
        LabelNode lIngLoop = new LabelNode();
        LabelNode lItemLoop = new LabelNode();
        LabelNode lNextItem = new LabelNode();
        LabelNode lEnd = new LabelNode();

        // Map<Item, List<Ingredient>> typeMap = new HashMap<>(); INSTANCE.caches.put(type, typeMap);
        cache.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        cache.instructions.add(new InsnNode(Opcodes.DUP));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        cache.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, C, "INSTANCE", "L" + C + ";"));
        cache.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, C, "caches", "Ljava/util/Map;"));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        cache.instructions.add(new InsnNode(Opcodes.POP));
        // Reuse ONE HashSet<Item> across the whole cache() call
        cache.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        cache.instructions.add(new InsnNode(Opcodes.DUP));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // Iterator<RecipeHolder<T>> recIt = mgr.recipeMap().byType(type).iterator();
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RM, "recipeMap", "()L" + RMAP + ";", false));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RMAP, "byType", "(L" + RT + ";)Ljava/util/Collection;", false));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        cache.instructions.add(lRecLoop);
        cache.instructions.add(new FrameNode(Opcodes.F_APPEND, 3,
            new Object[]{"java/util/HashMap", "java/util/HashSet", "java/util/Iterator"}, 0, null));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        cache.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cache.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RH));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RH, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FN, "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        cache.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        cache.instructions.add(lIngLoop);
        cache.instructions.add(new FrameNode(Opcodes.F_FULL, 8,
            new Object[]{RM, RT, FN, "java/util/HashMap", "java/util/HashSet", "java/util/Iterator", RH, "java/util/Iterator"},
            0, new Object[]{}));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        cache.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRecLoop));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cache.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "clear", "()V", false));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "items", "()Ljava/util/stream/Stream;", false));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        cache.instructions.add(lItemLoop);
        cache.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{ING, "java/util/Iterator"}, 0, null));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        LabelNode lIngDone = new LabelNode();
        cache.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lIngDone));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cache.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HL));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HL, "value", "()Ljava/lang/Object;", true));
        cache.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, IT));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        // if (seen.add(item)) { list = typeMap.get(item); if (list == null) { list = new ArrayList(); typeMap.put(item, list); } list.add(ing); }
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        cache.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNextItem));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        cache.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        LabelNode lHaveList = new LabelNode();
        cache.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveList));
        cache.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        cache.instructions.add(new InsnNode(Opcodes.DUP));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        cache.instructions.add(new VarInsnNode(Opcodes.ASTORE, 11));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        cache.instructions.add(new InsnNode(Opcodes.POP));
        cache.instructions.add(lHaveList);
        cache.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{IT, "java/util/List"}, 0, null));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 11));
        cache.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cache.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        cache.instructions.add(new InsnNode(Opcodes.POP));
        cache.instructions.add(lNextItem);
        cache.instructions.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        cache.instructions.add(new JumpInsnNode(Opcodes.GOTO, lItemLoop));
        cache.instructions.add(lIngDone);
        cache.instructions.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        cache.instructions.add(new JumpInsnNode(Opcodes.GOTO, lIngLoop));
        cache.instructions.add(lEnd);
        cache.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{RM, RT, FN, "java/util/HashMap", "java/util/HashSet", "java/util/Iterator"}, 0, new Object[]{}));
        cache.instructions.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, MARKER);
        return writeAndVerify(cr, cn);
    }

    // =========================================================================
    // Dispatcher
    // =========================================================================
    private static byte[] transform(String jarName, String entryName, byte[] raw, boolean checkOnly) {
        if ("Placebo-Suite-26.4.jar".equals(jarName)) {
            if ("dev/shadowsoffire/apothic_spawners/block/ApothSpawnerTile$SpawnerLogicExt.class".equals(entryName))
                return patchApothSpawner(raw, checkOnly);
            if ("dev/shadowsoffire/hostilenetworks/tile/LootFabTileEntity.class".equals(entryName))
                return patchLootFab(raw, checkOnly);
            if ("dev/shadowsoffire/hostilenetworks/tile/DataCenterTileEntity.class".equals(entryName))
                return patchDataCenter(raw, checkOnly);
        } else if ("Darkhax-Suite-26.4.jar".equals(jarName)) {
            if ("net/darkhax/botanypots/common/impl/block/entity/BotanyPotBlockEntity.class".equals(entryName))
                return patchBotanyPot(raw, checkOnly);
        } else if ("Cucumber-Suite-26.4.jar".equals(jarName)) {
            if ("com/blakebr0/extendedcrafting/tileentity/EnderCrafterTileEntity.class".equals(entryName))
                return patchCrafter(raw, false, checkOnly);
            if ("com/blakebr0/extendedcrafting/tileentity/FluxCrafterTileEntity.class".equals(entryName))
                return patchCrafter(raw, true, checkOnly);
        } else if ("ProductiveBees-Suite-26.4.jar".equals(jarName)) {
            if ("com/glodblock/github/modularbees/common/tileentities/base/TileMBModularCore.class".equals(entryName))
                return patchMbCore(raw, checkOnly);
            if ("com/glodblock/github/modularbees/common/tileentities/hive/TileModularBeehive.class".equals(entryName))
                return patchMbHive(raw, checkOnly);
            if ("cy/jdkdigital/productivebees/container/gui/AdvancedBeehiveScreen.class".equals(entryName))
                return patchBeehiveScreen(raw, checkOnly);
            if ("cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity.class".equals(entryName))
                return patchAdvBeehive(raw, checkOnly);
            if ("cy/jdkdigital/productivebees/common/block/entity/CatcherBlockEntity.class".equals(entryName))
                return patchCatcher(raw, checkOnly);
        } else if ("Mystical-Suite-26.4.jar".equals(jarName)) {
            String[] machines = {
                "com/blakebr0/mysticalagriculture/tileentity/OreInfuserTileEntity",
                "com/blakebr0/mysticalagriculture/tileentity/HarvesterTileEntity",
                "com/blakebr0/mysticalagriculture/tileentity/EssenceFurnaceTileEntity",
                "com/blakebr0/mysticalagriculture/tileentity/ReprocessorTileEntity",
                "com/blakebr0/mysticalagriculture/tileentity/SoulExtractorTileEntity",
            };
            for (String m : machines) {
                if ((m + ".class").equals(entryName)) return patchMysticalMachine(raw, m, checkOnly);
            }
            if ("com/blakebr0/mysticalagriculture/util/RecipeIngredientCache.class".equals(entryName))
                return patchRecipeIngredientCache(raw, checkOnly);
        }
        return null;
    }

    private static Set<String> targetsFor(String jarName) {
        return switch (jarName) {
            case "Placebo-Suite-26.4.jar" -> Set.of(
                "dev/shadowsoffire/apothic_spawners/block/ApothSpawnerTile$SpawnerLogicExt.class",
                "dev/shadowsoffire/hostilenetworks/tile/LootFabTileEntity.class",
                "dev/shadowsoffire/hostilenetworks/tile/DataCenterTileEntity.class");
            case "Darkhax-Suite-26.4.jar" -> Set.of(
                "net/darkhax/botanypots/common/impl/block/entity/BotanyPotBlockEntity.class");
            case "Cucumber-Suite-26.4.jar" -> Set.of(
                "com/blakebr0/extendedcrafting/tileentity/EnderCrafterTileEntity.class",
                "com/blakebr0/extendedcrafting/tileentity/FluxCrafterTileEntity.class");
            case "ProductiveBees-Suite-26.4.jar" -> Set.of(
                "com/glodblock/github/modularbees/common/tileentities/base/TileMBModularCore.class",
                "com/glodblock/github/modularbees/common/tileentities/hive/TileModularBeehive.class",
                "cy/jdkdigital/productivebees/container/gui/AdvancedBeehiveScreen.class",
                "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity.class",
                "cy/jdkdigital/productivebees/common/block/entity/CatcherBlockEntity.class");
            case "Mystical-Suite-26.4.jar" -> Set.of(
                "com/blakebr0/mysticalagriculture/tileentity/OreInfuserTileEntity.class",
                "com/blakebr0/mysticalagriculture/tileentity/HarvesterTileEntity.class",
                "com/blakebr0/mysticalagriculture/tileentity/EssenceFurnaceTileEntity.class",
                "com/blakebr0/mysticalagriculture/tileentity/ReprocessorTileEntity.class",
                "com/blakebr0/mysticalagriculture/tileentity/SoulExtractorTileEntity.class",
                "com/blakebr0/mysticalagriculture/util/RecipeIngredientCache.class");
            default -> Set.of();
        };
    }

    private static int processJar(Path jarPath, boolean checkOnly) throws Exception {
        String jarName = jarPath.getFileName().toString();
        Set<String> targets = targetsFor(jarName);
        if (targets.isEmpty()) return 0;

        Map<String, byte[]> replacements = new HashMap<>();
        int seenTargets = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String t : targets) {
                ZipEntry ze = zf.getEntry(t);
                if (ze == null) throw new IllegalStateException("Missing class " + t + " in " + jarName);
                seenTargets++;
                byte[] raw;
                try (InputStream is = zf.getInputStream(ze)) { raw = readAll(is); }
                byte[] patched = transform(jarName, t, raw, checkOnly);
                if (patched != null) replacements.put(t, patched);
            }
        }
        if (replacements.isEmpty()) {
            System.out.println((checkOnly ? "CHECK " : "APPLY ") + jarName + ": ALREADY_APPLIED (" + seenTargets + " classes)");
            return 0;
        }
        if (checkOnly) {
            System.out.println("CHECK " + jarName + ": MISSING (" + replacements.size() + "/" + seenTargets + ")");
            return 1;
        }

        Path tmp = jarPath.resolveSibling(jarName + ".oalgo_tmp");
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Enumeration<? extends ZipEntry> en = zin.entries();
                Set<String> written = new HashSet<>();
                while (en.hasMoreElements()) {
                    ZipEntry info = en.nextElement();
                    String fn = info.getName();
                    if (isSigEntry(fn)) continue;
                    if (!written.add(fn)) throw new IllegalStateException("Duplicate entry " + fn + " in " + jarName);
                    byte[] data = replacements.get(fn);
                    if (data == null) {
                        try (InputStream is = zin.getInputStream(info)) { data = readAll(is); }
                    }
                    String low = fn.toLowerCase(Locale.ROOT);
                    boolean store = info.isDirectory()
                        || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"));
                    ZipEntry out = new ZipEntry(fn);
                    out.setTime(info.getTime());
                    if (store) {
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(out);
                    if (!info.isDirectory()) zout.write(data);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmp);
        }
        System.out.println("APPLY " + jarName + ": PATCHED (" + replacements.size() + "/" + seenTargets + " classes)");
        return 0;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchOptB9 <check|apply> <jar>...");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        int rc = 0;
        for (int i = 1; i < args.length; i++) {
            Path p = Path.of(args[i]);
            if (!Files.isRegularFile(p)) {
                System.err.println("SKIP (missing): " + p);
                continue;
            }
            try {
                rc |= processJar(p, checkOnly);
            } catch (IllegalStateException ex) {
                if (checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:")) {
                    System.out.println("CHECK " + p.getFileName() + ": MISSING (" + ex.getMessage() + ")");
                    rc |= 1;
                } else {
                    throw ex;
                }
            }
        }
        System.exit(rc);
    }
}
"""


def collect_target_jars(args: argparse.Namespace) -> list[Path]:
    jars: list[Path] = []
    if args.mods:
        mdir = Path(args.mods)
        if not mdir.is_dir():
            raise SystemExit(f"ERROR: --mods dir not found: {mdir}")
        for name in TARGET_JARS:
            p = mdir / name
            if p.is_file():
                jars.append(p)
    for item in args.jars:
        p = Path(item)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    jars.append(cand)
        elif p.is_file():
            jars.append(p)
        else:
            raise SystemExit(f"ERROR: target not found: {p}")
    # Preserve order, deduplicate
    seen: set[Path] = set()
    uniq: list[Path] = []
    for j in jars:
        rj = j.resolve()
        if rj not in seen:
            seen.add(rj)
            uniq.append(j)
    if not uniq:
        raise SystemExit("ERROR: no matching Slice 9 suite JARs found.")
    return uniq


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Slice 9 performance bytecode patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff all patches present)")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically (idempotent)")
    parser.add_argument("--mods", help="Directory containing the 5 target suite JARs")
    parser.add_argument("--asm-dir", help="Optional folder containing OW2 ASM 9.x jars")
    parser.add_argument("jars", nargs="*", help="Explicit jar file(s) or directories")
    args = parser.parse_args()

    jars = collect_target_jars(args)
    javac, java = find_java_tools()
    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_opt_b9_") as td:
        tdir = Path(td)
        src = tdir / "PatchOptB9.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2
        cmd = [java, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchOptB9", "check" if args.check else "apply"]
        cmd.extend(str(j) for j in jars)
        run = subprocess.run(cmd, capture_output=True, text=True)
        sys.stdout.write(run.stdout)
        sys.stderr.write(run.stderr)
        return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
