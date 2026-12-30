#!/usr/bin/env python3
"""Optimization & reliability OW2 ASM 9.x patcher for Mekanism-Suite-26.4.jar.

Implements opt-jar-b-2 Phase B optimizations (MC 26.4 / NeoForge 26.4.0.32-beta):
  1. remotedesk AntennaOnTickUpdateProcedure.execute:
     - Guard targetPos with ServerLevel.isLoaded(targetPos) right after reading
       BlockPosX/Y/Z so linked/unlinked antennas never force-load unloaded chunks
       at 20 Hz.
     - At all 5 transition branches (ANTENNA_SON_IOFF, ANTENNA_SOFF_IOFF_A,
       ANTENNA_SOFF_ION, ANTENNA_SON_ION, ANTENNA_OFF), skip
       saveWithFullMetadata + setRemoved + setBlock(...,3) + loadBlockEntity
       when currentState.getBlock() == newState.getBlock() (jumping straight to
       the Sound beep check).
     - Hoist Identifier.parse("remotedesk:beep") to a static final cached field.

  2. mekanism EmitUtils.getHandlersFromCaches(Collection):
     - Replace hot-path stream().map(BlockCapabilityCache::getCapability)
       .filter(Objects::nonNull).toList() (whose LambdaMetafactory handle bypassed
       prior INVOKEVIRTUAL-only IllegalStateException guards) with a zero-stream
       ArrayList loop routing through synthetic oalgo$safeCapGet().

  3. Nested NeoForge Transaction safety (all 50 remaining Transaction.openRoot()
     callsites across core DynamicBufferedNetwork.addTransmitterFromCommit and
     bundled addons mekaf, meklg, meklm, mekmm, mekapumps, awg, water_provider):
     - Replace Transaction.openRoot() with
       Transaction.open(Transaction.getCurrentOpenedTransaction()).

  4. Remaining unguarded BlockCapabilityCache.getCapability() callsites (5 sites
     across 3 classes: TileEntitySolarHeatGenerator,
     TileEntityWirelessTransmissionStation, TileEntityMoreMachineGenerator):
     - Route through per-class synthetic oalgo$safeCapGet() returning null on
       null cache or IllegalStateException.

  5. Per-tick allocation & O(N*B) tag-scan eliminations:
     - OreGeneratorBlockEntity.getRandomDrop(): cache filtered c:ores Item[]
       keyed by (HolderSet identity, size, boundary holders, blacklist snapshot)
       with HashSet O(1) blacklist lookup + ThreadLocalRandom (zero stream/Optional/
       RandomSource.create per drop cycle).
     - TileEntityWirelessTransmissionStation.closeInvalidScreens(): two-pass lazy
       ArrayList replacing unconditional per-tick new HashSet<>(playersUsing) on
       both client and server.
     - LogisticalTransporterBase.tickTransit() &
       ExtraLogisticalTransporter.tickExtraTransit(): start local IntSet at
       IntSets.EMPTY_SET and lazily upgrade to IntOpenHashSet via oalgo$addLazy().
     - AtmosphericWaterGeneratorBlockEntity.serverTick() &
       TileEntityHyperPump.onUpdateServer(): hoist read-only Direction.values()
       into synthetic static final oalgo$dirs initialized in <clinit>.

  6. Asset cleanup & atlas VRAM reduction:
     - Strip 3 verified zero-reference PNGs:
       * assets/mekmm/textures/block/large_machine/large_wind_generator/base.png
         (1024x1024, 0 refs, ~4.0 MiB RGBA on blocks.png atlas)
       * assets/atmosphericwatergenerator/textures/mekanism_logob.png (0 refs)
       * assets/remotedesk/textures/remotelinkdesk.png (0 refs, exact CRC dup
         of assets/remotedesk/logo.png)
     - Downscale 2 oversized non-POT item textures from 944x944 -> 256x256
       (LANCZOS RGBA, optimize=True, saves ~6.3 MiB RGBA on item atlas):
       * assets/atmosphericwatergenerator/textures/item/awg_air_filtera.png
       * assets/atmosphericwatergenerator/textures/item/awg_water_filtera.png

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_NEW frames (never mixed with F_FULL), CheckClassAdapter, BasicVerifier, deterministic atomic
JAR rewriting preserving entry order/dates/attrs/ZIP_STORED entries, and
signature stripping.

Usage:
  py -3.14 port/tools/patch_opt_mekanism_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_opt_mekanism_26_4.py --apply --mods <dir>
  py -3.14 port/tools/patch_opt_mekanism_26_4.py --check <jar_or_dir>...
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR = "Mekanism-Suite-26.4.jar"

DEAD_ENTRIES = (
    "assets/mekmm/textures/block/large_machine/large_wind_generator/base.png",
    "assets/atmosphericwatergenerator/textures/mekanism_logob.png",
    "assets/remotedesk/textures/remotelinkdesk.png",
)

DOWNSCALE_PNGS = {
    "assets/atmosphericwatergenerator/textures/item/awg_air_filtera.png": (256, 256),
    "assets/atmosphericwatergenerator/textures/item/awg_water_filtera.png": (256, 256),
}

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptMekanism implements Opcodes {
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String ISE = "java/lang/IllegalStateException";
    private static final String LIST = "java/util/List";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String COLLECTION = "java/util/Collection";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String ITER = "java/util/Iterator";
    private static final String SET = "java/util/Set";
    private static final String HASH_SET = "java/util/HashSet";
    private static final String OPTIONAL = "java/util/Optional";
    private static final String TLR = "java/util/concurrent/ThreadLocalRandom";

    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String SAFE_CAP_NAME = "oalgo$safeCapGet";
    private static final String SAFE_CAP_DESC = "(L" + BCC + ";)L" + OBJ + ";";

    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[L" + DIR + ";";
    private static final String DIR_FIELD = "oalgo$optDirs";

    private static final String LEVEL_ACC = "net/minecraft/world/level/LevelAccessor";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    private static final String REGISTRY_BUILT = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEF_REGISTRY = "net/minecraft/core/DefaultedRegistry";
    private static final String TAGS_BI = "net/neoforged/neoforge/common/Tags$BlockItems";
    private static final String BI_TAG_ID = "net/minecraft/tags/BlockItemTagId";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String CFG_VAL = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";

    private static final String ANTENNA = "net/mamaemdl/remotedesk/procedures/AntennaOnTickUpdateProcedure";
    private static final String EMIT_UTILS = "mekanism/common/util/EmitUtils";
    private static final String ORE_GEN = "com/folumo/mekanism_lasers/common/block_entity/OreGeneratorBlockEntity";
    private static final String MEK_LASERS = "com/folumo/mekanism_lasers/Mekanism_lasers";
    private static final String ML_CFG = "com/folumo/mekanism_lasers/Config";
    private static final String WTS = "com/jerry/mekmm/common/tile/machine/TileEntityWirelessTransmissionStation";
    private static final String WTS_CONTAINER = "com/jerry/mekmm/common/inventory/container/tile/WirelessTransmissionStationConfigContainer";
    private static final String TILE_MEK = "mekanism/common/tile/base/TileEntityMekanism";
    private static final String SOLAR_HEAT = "com/jerry/meklg/common/tile/generator/TileEntitySolarHeatGenerator";
    private static final String MORE_GEN = "com/jerry/mekmm/common/tile/prefab/TileEntityMoreMachineGenerator";
    private static final String TRANSPORTER = "mekanism/common/content/network/transmitter/LogisticalTransporterBase";
    private static final String EXTRA_TRANSPORTER = "com/jerry/mekextras/common/content/network/transmitter/ExtraLogisticalTransporter";
    private static final String AWG = "net/mamaemdl/awg/block/entity/AtmosphericWaterGeneratorBlockEntity";
    private static final String HYPER_PUMP = "com/mekapumps/tile/TileEntityHyperPump";

    private static final String INT_SET = "it/unimi/dsi/fastutil/ints/IntSet";
    private static final String INT_SETS = "it/unimi/dsi/fastutil/ints/IntSets";
    private static final String INT_EMPTY = "it/unimi/dsi/fastutil/ints/IntSets$EmptySet";
    private static final String INT_OPEN = "it/unimi/dsi/fastutil/ints/IntOpenHashSet";

    private static final java.util.Set<String> SAFE_CAP_CLASSES = java.util.Set.of(
        SOLAR_HEAT, WTS, MORE_GEN
    );
    private static final java.util.Set<String> DIR_CACHE_CLASSES = java.util.Set.of(
        AWG, HYPER_PUMP
    );
    private static final java.util.Set<String> LAZY_SET_CLASSES = java.util.Set.of(
        TRANSPORTER, EXTRA_TRANSPORTER
    );

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static MethodNode ensureClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    private static void prependInClinit(ClassNode cn, InsnList prefix) {
        MethodNode cl = ensureClinit(cn);
        cl.instructions.insert(prefix);
    }

    private static boolean ensureSafeCapHelper(ClassNode cn) {
        if (findMethod(cn, SAFE_CAP_NAME, SAFE_CAP_DESC) != null) return false;
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, SAFE_CAP_NAME, SAFE_CAP_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRetNull = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRetNull));
        il.add(lTryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", "()L" + OBJ + ";", false));
        il.add(lTryEnd);
        il.add(new InsnNode(ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(F_NEW, 1, new Object[]{BCC}, 1, new Object[]{ISE}));
        il.add(new InsnNode(POP));
        il.add(lRetNull);
        il.add(new FrameNode(F_NEW, 1, new Object[]{BCC}, 0, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
        return true;
    }

    // 1. remotedesk AntennaOnTickUpdateProcedure
    private static int patchAntenna(ClassNode cn) {
        MethodNode mn = findMethod(cn, "execute", "(L" + LEVEL_ACC + ";DDD)V");
        if (mn == null) throw new IllegalStateException("Missing AntennaOnTickUpdateProcedure.execute");
        int changes = 0;

        // 1a. Hoist remotedesk:beep Identifier.parse to static final field
        if (!hasField(cn, "oalgo$beepId")) {
            boolean foundBeep = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "remotedesk:beep".equals(ldc.cst)) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                            && IDENTIFIER.equals(mi.owner) && "parse".equals(mi.name)
                            && ("(L" + STR + ";)L" + IDENTIFIER + ";").equals(mi.desc)) {
                        foundBeep = true;
                        break;
                    }
                }
            }
            if (foundBeep) {
                cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                        "oalgo$beepId", "L" + IDENTIFIER + ";", null, null));
                InsnList init = new InsnList();
                init.add(new LdcInsnNode("remotedesk:beep"));
                init.add(new MethodInsnNode(INVOKESTATIC, IDENTIFIER, "parse", "(L" + STR + ";)L" + IDENTIFIER + ";", false));
                init.add(new FieldInsnNode(PUTSTATIC, ANTENNA, "oalgo$beepId", "L" + IDENTIFIER + ";"));
                prependInClinit(cn, init);
                List<LdcInsnNode> targets = new ArrayList<>();
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof LdcInsnNode ldc && "remotedesk:beep".equals(ldc.cst)) {
                        AbstractInsnNode nxt = nextReal(n);
                        if (nxt instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                                && IDENTIFIER.equals(mi.owner) && "parse".equals(mi.name)) {
                            targets.add(ldc);
                        }
                    }
                }
                for (LdcInsnNode ldc : targets) {
                    AbstractInsnNode nxt = nextReal(ldc);
                    mn.instructions.set(ldc, new FieldInsnNode(GETSTATIC, ANTENNA, "oalgo$beepId", "L" + IDENTIFIER + ";"));
                    mn.instructions.remove(nxt);
                    changes++;
                }
            }
        }

        // 1b. Insert ServerLevel.isLoaded(targetPos) guard right after the real BlockPosZ DSTORE 11 (bc 64, after getBlockNBTNumber)
        AbstractInsnNode dstore11 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == DSTORE && vi.var == 11) {
                AbstractInsnNode prev = prevReal(vi);
                if (prev instanceof MethodInsnNode pmi && "getBlockNBTNumber".equals(pmi.name)) {
                    dstore11 = vi;
                    break;
                }
            }
        }
        if (dstore11 == null) throw new IllegalStateException("Missing BlockPosZ DSTORE 11 in AntennaOnTickUpdateProcedure.execute");
        AbstractInsnNode afterD11 = nextReal(dstore11);
        boolean hasLoadedGuard = afterD11 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0
                && nextReal(afterD11) instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF
                && SERVER_LEVEL.equals(ti.desc);
        if (!hasLoadedGuard) {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new TypeInsnNode(INSTANCEOF, SERVER_LEVEL));
            guard.add(new JumpInsnNode(IFEQ, lCont));
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new TypeInsnNode(CHECKCAST, SERVER_LEVEL));
            guard.add(new VarInsnNode(DLOAD, 7));
            guard.add(new VarInsnNode(DLOAD, 9));
            guard.add(new VarInsnNode(DLOAD, 11));
            guard.add(new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "containing", "(DDD)L" + BLOCK_POS + ";", false));
            guard.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            guard.add(new JumpInsnNode(IFNE, lCont));
            guard.add(new InsnNode(RETURN));
            guard.add(lCont);
            guard.add(new FrameNode(F_NEW, 11,
                    new Object[]{LEVEL_ACC, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, INTEGER, INTEGER, INTEGER, INTEGER},
                    0, new Object[]{}));
            mn.instructions.insert(dstore11, guard);
            changes++;
        }

        // 1c. Find labelSound (LabelNode right before tail ILOAD 16; IFEQ ...)
        LabelNode labelSound = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 16
                    && nextReal(vi) instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                AbstractInsnNode p = vi.getPrevious();
                while (p != null && !(p instanceof LabelNode)) {
                    if (p.getOpcode() >= 0) break;
                    p = p.getPrevious();
                }
                if (p instanceof LabelNode ln) {
                    labelSound = ln;
                    break;
                }
            }
        }
        if (labelSound == null) throw new IllegalStateException("Missing Sound label in AntennaOnTickUpdateProcedure.execute");

        // 1d. Short-circuit all 5 transition blocks when currentState.getBlock() == newState.getBlock()
        List<VarInsnNode> transitionStores = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 19) {
                AbstractInsnNode p = prevReal(vi);
                AbstractInsnNode a1 = nextReal(vi);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                if (p instanceof MethodInsnNode pmi && "getBlockState".equals(pmi.name)
                        && a1 instanceof VarInsnNode avi && avi.getOpcode() == ALOAD && avi.var == 19
                        && a2 instanceof MethodInsnNode ami && "getProperties".equals(ami.name)) {
                    transitionStores.add(vi);
                }
            }
        }
        if (transitionStores.size() > 0) {
            if (transitionStores.size() != 5) {
                throw new IllegalStateException("Expected 5 Antenna transition sites, found " + transitionStores.size());
            }
            for (VarInsnNode st : transitionStores) {
                LabelNode lDiff = new LabelNode();
                InsnList skip = new InsnList();
                skip.add(new VarInsnNode(ALOAD, 19));
                skip.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
                skip.add(new VarInsnNode(ALOAD, 18));
                skip.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
                skip.add(new JumpInsnNode(IF_ACMPNE, lDiff));
                skip.add(new JumpInsnNode(GOTO, labelSound));
                skip.add(lDiff);
                skip.add(new FrameNode(F_NEW, 14,
                        new Object[]{LEVEL_ACC, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE,
                                INTEGER, INTEGER, INTEGER, INTEGER, BLOCK_POS, BLOCK_STATE, BLOCK_STATE},
                        0, new Object[]{}));
                mn.instructions.insert(st, skip);
                changes++;
            }
        } else {
            // Verify already patched (idempotency)
            int already = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 19) {
                    AbstractInsnNode a1 = nextReal(vi);
                    AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                    if (a1 instanceof VarInsnNode avi && avi.getOpcode() == ALOAD && avi.var == 19
                            && a2 instanceof MethodInsnNode ami && BLOCK_STATE.equals(ami.owner) && "getBlock".equals(ami.name)) {
                        already++;
                    }
                }
            }
            if (already != 5) {
                throw new IllegalStateException("Antenna transition sites neither unpatched nor patched (already=" + already + ")");
            }
        }
        return changes;
    }

    // 2. EmitUtils.getHandlersFromCaches
    private static int patchEmitUtils(ClassNode cn) {
        if (findMethod(cn, SAFE_CAP_NAME, SAFE_CAP_DESC) != null) return 0;
        MethodNode mn = findMethod(cn, "getHandlersFromCaches", "(L" + COLLECTION + ";)L" + LIST + ";");
        if (mn == null) throw new IllegalStateException("Missing EmitUtils.getHandlersFromCaches");
        ensureSafeCapHelper(cn);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lSkip = new LabelNode();
        LabelNode lHasRes = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lEmpty));

        il.add(new TypeInsnNode(NEW, ARRAY_LIST));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 1));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(F_NEW, 3, new Object[]{COLLECTION, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lLoopEnd));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(CHECKCAST, BCC));
        il.add(new MethodInsnNode(INVOKESTATIC, EMIT_UTILS, SAFE_CAP_NAME, SAFE_CAP_DESC, false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lSkip));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(POP));

        il.add(lSkip);
        il.add(new FrameNode(F_NEW, 4, new Object[]{COLLECTION, ARRAY_LIST, ITER, OBJ}, 0, new Object[]{}));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lLoopEnd);
        il.add(new FrameNode(F_NEW, 3, new Object[]{COLLECTION, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lHasRes));

        il.add(lEmpty);
        il.add(new FrameNode(F_NEW, 1, new Object[]{COLLECTION}, 0, new Object[]{}));
        il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
        il.add(new InsnNode(ARETURN));

        il.add(lHasRes);
        il.add(new FrameNode(F_NEW, 3, new Object[]{COLLECTION, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        return 1;
    }

    // 3. Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction())
    private static int patchOpenRoot(ClassNode cn) {
        int changes = 0;
        for (MethodNode mn : cn.methods) {
            List<MethodInsnNode> hits = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                        && TX.equals(mi.owner) && "openRoot".equals(mi.name)
                        && ("()L" + TX + ";").equals(mi.desc)) {
                    hits.add(mi);
                }
            }
            for (MethodInsnNode mi : hits) {
                mn.instructions.insertBefore(mi, new MethodInsnNode(
                        INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                mi.name = "open";
                mi.desc = "(L" + TX_CTX + ";)L" + TX + ";";
                changes++;
            }
        }
        return changes;
    }

    // 4. Unguarded BlockCapabilityCache.getCapability()
    private static int patchSafeCap(ClassNode cn) {
        List<MethodInsnNode> hits = new ArrayList<>();
        for (MethodNode mn : cn.methods) {
            if (SAFE_CAP_NAME.equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && BCC.equals(mi.owner) && "getCapability".equals(mi.name)
                        && ("()L" + OBJ + ";").equals(mi.desc)) {
                    hits.add(mi);
                }
            }
        }
        if (hits.isEmpty()) return 0;
        ensureSafeCapHelper(cn);
        for (MethodInsnNode mi : hits) {
            mnReplaceStatic(cn, mi);
        }
        return hits.size();
    }

    private static void mnReplaceStatic(ClassNode cn, MethodInsnNode mi) {
        mi.setOpcode(INVOKESTATIC);
        mi.owner = cn.name;
        mi.name = SAFE_CAP_NAME;
        mi.desc = SAFE_CAP_DESC;
        mi.itf = false;
    }

    // 5a. OreGeneratorBlockEntity.getRandomDrop() single-volatile-snapshot cache
    private static int patchOreGenerator(ClassNode cn) {
        if (hasField(cn, "oalgo$oreCache")) return 0;
        MethodNode mn = findMethod(cn, "getRandomDrop", "()L" + ITEM_STACK + ";");
        if (mn == null) throw new IllegalStateException("Missing OreGeneratorBlockEntity.getRandomDrop");

        // Atomic snapshot: Object[6] = {HolderSet$Named tag, Integer tagSize, Holder first, Holder last, String[] blacklist, Item[] items}
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$oreCache", "[L" + OBJ + ";", null, null));

        // Helper: private static boolean oalgo$sameBlacklist(String[] cached, List list)
        MethodNode sameBl = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$sameBlacklist", "([L" + STR + ";L" + LIST + ";)Z", null, null);
        {
            LabelNode lFalse = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lTrue = new LabelNode();
            InsnList il = sameBl.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPNE, lFalse));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 3, new Object[]{"[L" + STR + ";", LIST, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lTrue));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "equals", "(L" + OBJ + ";L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lTrue);
            il.add(new FrameNode(F_NEW, 3, new Object[]{"[L" + STR + ";", LIST, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(F_NEW, 2, new Object[]{"[L" + STR + ";", LIST}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(sameBl);
        }

        // Helper: private static Item[] oalgo$buildOreItems(HolderSet$Named tag, List blacklist)
        MethodNode build = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$buildOreItems", "(L" + HOLDER_SET_NAMED + ";L" + LIST + ";)[L" + ITEM + ";", null, null);
        {
            // locals: 0=tag, 1=blacklist, 2=blSize, 3=blArr, 4=blSet, 5=out, 6=i, 7=holder/items, 8=optKey/snap, 9=idStr
            LabelNode lBlLoop = new LabelNode();
            LabelNode lBlDone = new LabelNode();
            LabelNode lTagLoop = new LabelNode();
            LabelNode lTagSkip = new LabelNode();
            LabelNode lTagDone = new LabelNode();
            LabelNode lPublish = new LabelNode();

            InsnList il = build.instructions;
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new TypeInsnNode(ANEWARRAY, STR));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new TypeInsnNode(NEW, HASH_SET));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, HASH_SET, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(lBlLoop);
            il.add(new FrameNode(F_NEW, 7,
                    new Object[]{HOLDER_SET_NAMED, LIST, INTEGER, "[L" + STR + ";", HASH_SET, TOP, INTEGER},
                    0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lBlDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, STR));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_SET, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(POP));
            il.add(new org.objectweb.asm.tree.IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lBlLoop));

            il.add(lBlDone);
            il.add(new FrameNode(F_NEW, 5,
                    new Object[]{HOLDER_SET_NAMED, LIST, INTEGER, "[L" + STR + ";", HASH_SET},
                    0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "size", "()I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(lTagLoop);
            il.add(new FrameNode(F_NEW, 7,
                    new Object[]{HOLDER_SET_NAMED, LIST, INTEGER, "[L" + STR + ";", HASH_SET, ARRAY_LIST, INTEGER},
                    0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "size", "()I", false));
            il.add(new JumpInsnNode(IF_ICMPGE, lTagDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "get", "(I)L" + HOLDER + ";", false));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, HOLDER, "unwrapKey", "()L" + OPTIONAL + ";", true));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lTagSkip));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, RES_KEY));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENTIFIER + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IDENTIFIER, "toString", "()L" + STR + ";", false));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HASH_SET, "contains", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lTagSkip));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new FieldInsnNode(GETSTATIC, MEK_LASERS, "ORE_BLACKLIST", "L" + TAG_KEY + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, HOLDER, "is", "(L" + TAG_KEY + ";)Z", true));
            il.add(new JumpInsnNode(IFNE, lTagSkip));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK, "asItem", "()L" + ITEM + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(POP));

            il.add(lTagSkip);
            il.add(new FrameNode(F_NEW, 7,
                    new Object[]{HOLDER_SET_NAMED, LIST, INTEGER, "[L" + STR + ";", HASH_SET, ARRAY_LIST, INTEGER},
                    0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(6, 1));
            il.add(new JumpInsnNode(GOTO, lTagLoop));

            il.add(lTagDone);
            il.add(new FrameNode(F_NEW, 6,
                    new Object[]{HOLDER_SET_NAMED, LIST, INTEGER, "[L" + STR + ";", HASH_SET, ARRAY_LIST},
                    0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, ITEM));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "toArray", "([L" + OBJ + ";)[L" + OBJ + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, "[L" + ITEM + ";"));
            il.add(new VarInsnNode(ASTORE, 7));

            // Build atomic Object[6] snapshot
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 6));
            il.add(new InsnNode(ICONST_5));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new TypeInsnNode(ANEWARRAY, OBJ));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_5));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(AASTORE));

            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new JumpInsnNode(IFLE, lPublish));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "get", "(I)L" + HOLDER + ";", false));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ICONST_3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "get", "(I)L" + HOLDER + ";", false));
            il.add(new InsnNode(AASTORE));

            il.add(lPublish);
            il.add(new FrameNode(F_NEW, 9,
                    new Object[]{HOLDER_SET_NAMED, LIST, INTEGER, "[L" + STR + ";", HASH_SET, ARRAY_LIST, INTEGER, "[L" + ITEM + ";", "[L" + OBJ + ";"},
                    0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(PUTSTATIC, ORE_GEN, "oalgo$oreCache", "[L" + OBJ + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(build);
        }

        // Rewrite getRandomDrop() reading single volatile snapshot once
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lRebuild = new LabelNode();
        LabelNode lHaveItems = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        InsnList il = mn.instructions;
        // 0=tag, 1=blacklist, 2=snap, 3=items/sz
        il.add(new FieldInsnNode(GETSTATIC, REGISTRY_BUILT, "BLOCK", "L" + DEF_REGISTRY + ";"));
        il.add(new FieldInsnNode(GETSTATIC, TAGS_BI, "ORES", "L" + BI_TAG_ID + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BI_TAG_ID, "block", "()L" + TAG_KEY + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, DEF_REGISTRY, "get", "(L" + TAG_KEY + ";)L" + OPTIONAL + ";", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "orElseThrow", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, HOLDER_SET_NAMED));
        il.add(new VarInsnNode(ASTORE, 0));

        il.add(new FieldInsnNode(GETSTATIC, ML_CFG, "blacklistedOres", "L" + CFG_VAL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CFG_VAL, "get", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, LIST));
        il.add(new VarInsnNode(ASTORE, 1));

        il.add(new FieldInsnNode(GETSTATIC, ORE_GEN, "oalgo$oreCache", "[L" + OBJ + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRebuild));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new JumpInsnNode(IF_ACMPNE, lRebuild));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPNE, lRebuild));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IFLE, lRebuild));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "get", "(I)L" + HOLDER + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(AALOAD));
        il.add(new JumpInsnNode(IF_ACMPNE, lRebuild));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, HOLDER_SET_NAMED, "get", "(I)L" + HOLDER + ";", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_3));
        il.add(new InsnNode(AALOAD));
        il.add(new JumpInsnNode(IF_ACMPNE, lRebuild));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "[L" + STR + ";"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, ORE_GEN, "oalgo$sameBlacklist", "([L" + STR + ";L" + LIST + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lRebuild));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_5));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "[L" + ITEM + ";"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new JumpInsnNode(GOTO, lHaveItems));

        il.add(lRebuild);
        il.add(new FrameNode(F_NEW, 3, new Object[]{HOLDER_SET_NAMED, LIST, "[L" + OBJ + ";"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, ORE_GEN, "oalgo$buildOreItems", "(L" + HOLDER_SET_NAMED + ";L" + LIST + ";)[L" + ITEM + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(lHaveItems);
        il.add(new FrameNode(F_NEW, 4, new Object[]{HOLDER_SET_NAMED, LIST, "[L" + OBJ + ";", "[L" + ITEM + ";"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IFGT, lNonEmpty));
        il.add(new TypeInsnNode(NEW, ISE));
        il.add(new InsnNode(DUP));
        il.add(new LdcInsnNode("No ores available to generate!"));
        il.add(new MethodInsnNode(INVOKESPECIAL, ISE, "<init>", "(L" + STR + ";)V", false));
        il.add(new InsnNode(ATHROW));

        il.add(lNonEmpty);
        il.add(new FrameNode(F_NEW, 4, new Object[]{HOLDER_SET_NAMED, LIST, "[L" + OBJ + ";", "[L" + ITEM + ";"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(NEW, ITEM_STACK));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, TLR, "current", "()L" + TLR + ";", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TLR, "nextInt", "(I)I", false));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        il.add(new InsnNode(ARETURN));
        return 1;
    }

    // 5b. TileEntityWirelessTransmissionStation.closeInvalidScreens()
    private static int patchWtsCloseScreens(ClassNode cn) {
        MethodNode mn = findMethod(cn, "closeInvalidScreens", "()V");
        if (mn == null) throw new IllegalStateException("Missing WTS.closeInvalidScreens");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ARRAY_LIST.equals(ti.desc)) {
                return 0; // already patched
            }
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lHaveList = new LabelNode();
        LabelNode lCloseLoop = new LabelNode();

        // locals: 0=this, 1=toClose(ArrayList), 2=it(Iterator), 3=player(Player)
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, WTS, "getActive", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WTS, "playersUsing", "L" + SET + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lRet));

        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WTS, "playersUsing", "L" + SET + ";"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(F_NEW, 3, new Object[]{WTS, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lAfterLoop));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(CHECKCAST, PLAYER));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, PLAYER, "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new TypeInsnNode(INSTANCEOF, WTS_CONTAINER));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lHaveList));
        il.add(new TypeInsnNode(NEW, ARRAY_LIST));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(lHaveList);
        il.add(new FrameNode(F_NEW, 4, new Object[]{WTS, ARRAY_LIST, ITER, PLAYER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(lNext);
        il.add(new FrameNode(F_NEW, 3, new Object[]{WTS, ARRAY_LIST, ITER}, 0, new Object[]{}));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lAfterLoop);
        il.add(new FrameNode(F_NEW, 2, new Object[]{WTS, ARRAY_LIST}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(lCloseLoop);
        il.add(new FrameNode(F_NEW, 3, new Object[]{WTS, ARRAY_LIST, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)L" + OBJ + ";", false));
        il.add(new TypeInsnNode(CHECKCAST, PLAYER));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, PLAYER, "closeContainer", "()V", false));
        il.add(new org.objectweb.asm.tree.IincInsnNode(2, 1));
        il.add(new JumpInsnNode(GOTO, lCloseLoop));

        il.add(lRet);
        il.add(new FrameNode(F_NEW, 1, new Object[]{WTS}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        return 1;
    }

    // 5c. LogisticalTransporterBase.tickTransit & ExtraLogisticalTransporter.tickExtraTransit
    private static int patchLazyIntSet(ClassNode cn, String methodName) {
        if (findMethod(cn, "oalgo$addLazy", "(L" + INT_SET + ";I)L" + INT_SET + ";") != null) return 0;
        MethodNode mn = null;
        for (MethodNode cand : cn.methods) {
            if (methodName.equals(cand.name)) {
                mn = cand;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "." + methodName);

        AbstractInsnNode newNode = nextRealOrSelf(mn.instructions.getFirst());
        AbstractInsnNode dupNode = newNode != null ? nextReal(newNode) : null;
        AbstractInsnNode initNode = dupNode != null ? nextReal(dupNode) : null;
        AbstractInsnNode storeNode = initNode != null ? nextReal(initNode) : null;
        if (!(newNode instanceof TypeInsnNode ti && ti.getOpcode() == NEW && INT_OPEN.equals(ti.desc)
                && dupNode != null && dupNode.getOpcode() == DUP
                && initNode instanceof MethodInsnNode imi && imi.getOpcode() == INVOKESPECIAL
                && INT_OPEN.equals(imi.owner) && "<init>".equals(imi.name) && "()V".equals(imi.desc)
                && storeNode instanceof VarInsnNode svi && svi.getOpcode() == ASTORE && svi.var == 6)) {
            throw new IllegalStateException("Unexpected start sequence in " + cn.name + "." + methodName);
        }

        List<MethodInsnNode> adds = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && INT_SET.equals(mi.owner) && "add".equals(mi.name) && "(I)Z".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt == null || nxt.getOpcode() != POP) {
                    throw new IllegalStateException("IntSet.add not followed by POP in " + cn.name + "." + methodName);
                }
                adds.add(mi);
            }
        }
        if (adds.isEmpty()) throw new IllegalStateException("No IntSet.add calls found in " + cn.name + "." + methodName);

        // Add helper
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$addLazy", "(L" + INT_SET + ";I)L" + INT_SET + ";", null, null);
        {
            LabelNode lAdd = new LabelNode();
            InsnList il = helper.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, INT_SETS, "EMPTY_SET", "L" + INT_EMPTY + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lAdd));
            il.add(new TypeInsnNode(NEW, INT_OPEN));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, INT_OPEN, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 0));
            il.add(lAdd);
            il.add(new FrameNode(F_NEW, 2, new Object[]{INT_SET, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, INT_SET, "add", "(I)Z", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(helper);
        }

        mn.instructions.set(newNode, new FieldInsnNode(GETSTATIC, INT_SETS, "EMPTY_SET", "L" + INT_EMPTY + ";"));
        mn.instructions.remove(dupNode);
        mn.instructions.remove(initNode);

        for (MethodInsnNode mi : adds) {
            AbstractInsnNode popNode = nextReal(mi);
            mn.instructions.set(mi, new MethodInsnNode(
                    INVOKESTATIC, cn.name, "oalgo$addLazy", "(L" + INT_SET + ";I)L" + INT_SET + ";", false));
            mn.instructions.set(popNode, new VarInsnNode(ASTORE, 6));
        }
        return 1 + adds.size();
    }

    private static AbstractInsnNode nextRealOrSelf(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    // 5d. Hoist Direction.values() in AWG & HyperPump
    private static int patchDirCache(ClassNode cn, String targetMethod) {
        if (hasField(cn, DIR_FIELD)) return 0;
        MethodNode mn = null;
        for (MethodNode cand : cn.methods) {
            if (targetMethod.equals(cand.name)) {
                mn = cand;
                break;
            }
        }
        if (mn == null) return 0;
        List<MethodInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && DIR.equals(mi.owner) && "values".equals(mi.name) && ("()" + DIR_ARR).equals(mi.desc)) {
                hits.add(mi);
            }
        }
        if (hits.isEmpty()) return 0;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                DIR_FIELD, DIR_ARR, null, null));
        InsnList init = new InsnList();
        init.add(new MethodInsnNode(INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
        init.add(new FieldInsnNode(PUTSTATIC, cn.name, DIR_FIELD, DIR_ARR));
        prependInClinit(cn, init);
        for (MethodInsnNode mi : hits) {
            mn.instructions.set(mi, new FieldInsnNode(GETSTATIC, cn.name, DIR_FIELD, DIR_ARR));
        }
        return hits.size();
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter (non-reflective) + BasicVerifier
        ClassReader vr = new ClassReader(out);
        ClassNode vn = new ClassNode();
        vr.accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<BasicValue>(verifier).analyze(vn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Usage: PatchOptMekanism <check|apply> <outDir> <jarPath>");
        }
        boolean checkOnly = "check".equals(args[0]);
        Path outDir = Path.of(args[1]);
        Path jarPath = Path.of(args[2]);

        int pending = 0;
        int openRootCount = 0;
        int safeCapCount = 0;
        int dirCount = 0;
        Map<String, Integer> stats = new LinkedHashMap<>();
        List<String> modified = new ArrayList<>();

        try (JarFile jf = new JarFile(jarPath.toFile())) {
            Enumeration<JarEntry> en = jf.entries();
            while (en.hasMoreElements()) {
                JarEntry je = en.nextElement();
                String name = je.getName();
                if (!name.endsWith(".class")) continue;
                String internal = name.substring(0, name.length() - 6);
                byte[] bytes;
                try (InputStream is = jf.getInputStream(je)) {
                    bytes = is.readAllBytes();
                }

                // Fast check: skip unrelated classes without openRoot bytecode reference
                boolean targeted = ANTENNA.equals(internal)
                        || EMIT_UTILS.equals(internal)
                        || ORE_GEN.equals(internal)
                        || SAFE_CAP_CLASSES.contains(internal)
                        || DIR_CACHE_CLASSES.contains(internal)
                        || LAZY_SET_CLASSES.contains(internal);
                if (!targeted && !containsAscii(bytes, "openRoot")) {
                    continue;
                }

                ClassReader cr = new ClassReader(bytes);
                ClassNode cn = new ClassNode();
                cr.accept(cn, ClassReader.EXPAND_FRAMES);

                int c = 0;
                if (ANTENNA.equals(internal)) {
                    int n = patchAntenna(cn);
                    if (n > 0) stats.put("antenna", n);
                    c += n;
                }
                if (EMIT_UTILS.equals(internal)) {
                    int n = patchEmitUtils(cn);
                    if (n > 0) stats.put("emitUtils", n);
                    c += n;
                }
                if (ORE_GEN.equals(internal)) {
                    int n = patchOreGenerator(cn);
                    if (n > 0) stats.put("oreGen", n);
                    c += n;
                }
                if (WTS.equals(internal)) {
                    int n = patchWtsCloseScreens(cn);
                    if (n > 0) stats.put("wtsCloseScreens", n);
                    c += n;
                }
                if (TRANSPORTER.equals(internal)) {
                    int n = patchLazyIntSet(cn, "tickTransit");
                    if (n > 0) stats.put("lazySet_core", n);
                    c += n;
                }
                if (EXTRA_TRANSPORTER.equals(internal)) {
                    int n = patchLazyIntSet(cn, "tickExtraTransit");
                    if (n > 0) stats.put("lazySet_extra", n);
                    c += n;
                }
                if (SAFE_CAP_CLASSES.contains(internal)) {
                    int n = patchSafeCap(cn);
                    safeCapCount += n;
                    c += n;
                }
                if (DIR_CACHE_CLASSES.contains(internal)) {
                    String m = AWG.equals(internal) ? "serverTick" : "onUpdateServer";
                    int n = patchDirCache(cn, m);
                    dirCount += n;
                    c += n;
                }
                int or = patchOpenRoot(cn);
                openRootCount += or;
                c += or;

                if (c > 0) {
                    pending += c;
                    modified.add(name);
                    if (!checkOnly) {
                        byte[] out = writeAndVerify(cn);
                        Path dst = outDir.resolve(name);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, out);
                    }
                }
            }
        }

        if (openRootCount > 0) stats.put("openRoot", openRootCount);
        if (safeCapCount > 0) stats.put("safeCap", safeCapCount);
        if (dirCount > 0) stats.put("dirCache", dirCount);

        System.out.println("BYTECODE_STATS=" + stats);
        System.out.println("BYTECODE_MODIFIED_CLASSES=" + modified.size());
        System.out.println("BYTECODE_PENDING_CHANGES=" + pending);

        if (!checkOnly && !modified.isEmpty()) {
            Path manifest = outDir.resolve("_manifest.txt");
            Files.createDirectories(outDir);
            Files.writeString(manifest, String.join("\n", modified) + "\n");
        }
        if (checkOnly && pending > 0) {
            System.exit(1);
        }
    }

    private static boolean containsAscii(byte[] hay, String needle) {
        byte[] nb = needle.getBytes(java.nio.charset.StandardCharsets.ISO_8859_1);
        outer:
        for (int i = 0; i <= hay.length - nb.length; i++) {
            for (int j = 0; j < nb.length; j++) {
                if (hay[i + j] != nb[j]) continue outer;
            }
            return true;
        }
        return false;
    }
}
"""


def resolve_jar(mods_dir: Path | None, targets: list[str]) -> Path:
    cands: list[Path] = []
    if mods_dir is not None:
        cands.append(mods_dir / TARGET_JAR)
    for raw in targets:
        p = Path(raw)
        if p.is_dir():
            cands.append(p / TARGET_JAR)
        elif p.is_file():
            if p.name != TARGET_JAR:
                raise ValueError(f"Unsupported JAR argument: {p.name} (expected {TARGET_JAR})")
            cands.append(p)
        else:
            raise FileNotFoundError(f"Path does not exist: {p}")
    for c in cands:
        if c.is_file():
            return c.resolve()
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in provided paths.")


def check_or_build_assets(jar_path: Path, apply_mode: bool) -> tuple[set[str], dict[str, bytes], int]:
    """Return (deletions, replacements, pending_count) for Group 6 PNG optimizations."""
    deletions: set[str] = set()
    replacements: dict[str, bytes] = {}
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for dead in DEAD_ENTRIES:
            if dead in names:
                deletions.add(dead)
                pending += 1
        for png_name, target_size in DOWNSCALE_PNGS.items():
            if png_name not in names:
                continue
            raw = zin.read(png_name)
            try:
                from PIL import Image
            except ImportError as exc:
                raise RuntimeError("Pillow is required for PNG downscaling in patch_opt_mekanism_26_4.py") from exc
            with Image.open(io.BytesIO(raw)) as im:
                if im.size == target_size:
                    continue
                pending += 1
                if apply_mode:
                    rgba = im.convert("RGBA")
                    resized = rgba.resize(target_size, Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    resized.save(buf, format="PNG", optimize=True)
                    replacements[png_name] = buf.getvalue()
    return deletions, replacements, pending


def rewrite_jar_preserving(jar_path: Path, deletions: set[str], replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".optmek.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename) or info.filename in seen or info.filename in deletions:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all sites/assets patched, 1 if pending.")
    mode.add_argument("--apply", action="store_true", help="Apply deterministic patches idempotently in place.")
    parser.add_argument("--mods", type=Path, default=None, help="Directory containing Mekanism-Suite-26.4.jar.")
    parser.add_argument("targets", nargs="*", help="Optional explicit JAR or mods dir path(s).")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    args = parser.parse_args(argv)

    if args.mods is None and not args.targets:
        parser.error("Provide --mods <dir> or at least one JAR/dir target.")

    try:
        jar_path = resolve_jar(args.mods, args.targets)
        javac_exe, java_exe = find_java_tools()
        asm_jars = find_asm_jars(args.asm_dir)
        deletions, asset_replacements, asset_pending = check_or_build_assets(jar_path, apply_mode=args.apply)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"ASSETS_DELETE={len(deletions)} ASSETS_DOWNSCALE={len(asset_replacements) if args.apply else (asset_pending - len(deletions))} ASSETS_PENDING={asset_pending}")

    cp_asm = os.pathsep.join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="optmek_") as td:
        tmp = Path(td)
        out_dir = tmp / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        src = tmp / "PatchOptMekanism.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        comp = subprocess.run(
            [javac_exe, "-cp", cp_asm, "-d", str(tmp), str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            print("ERROR: Failed to compile PatchOptMekanism.java:\n" + comp.stdout, file=sys.stderr)
            return 2

        run_mode = "apply" if args.apply else "check"
        cmd = [java_exe, "-cp", f"{tmp}{os.pathsep}{cp_asm}", "PatchOptMekanism", run_mode, str(out_dir), str(jar_path)]
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if res.stdout:
            print(res.stdout, end="")

        if args.check:
            if res.returncode not in (0, 1):
                return res.returncode
            return 1 if (res.returncode == 1 or asset_pending > 0) else 0

        if res.returncode != 0:
            return res.returncode

        replacements: dict[str, bytes] = dict(asset_replacements)
        manifest = out_dir / "_manifest.txt"
        if manifest.is_file():
            entries = [line.strip() for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
            for entry in entries:
                replacements[entry] = (out_dir / entry).read_bytes()

        if deletions or replacements:
            rewrite_jar_preserving(jar_path, deletions, replacements)
            print(f"REWRITTEN={jar_path.name} deleted={len(deletions)} replaced={len(replacements)}")
        else:
            print(f"UNCHANGED={jar_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
