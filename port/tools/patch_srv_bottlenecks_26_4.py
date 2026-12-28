#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for live server autosave stalls,
42-dimension SavedData dirty-write storms, and join/autosave log spam (MC 26.4).

Confirmed bytecode fixes (8 JARs, 9 classes):

1. `sable-neoforge-26.4-2.0.7.jar`:
   - `dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap`:
     Adds lossless `oalgo$hadData` transition guard in `saveAll()` so empty
     dimensions (0 holding sublevels, 0 loaded/dirty holding chunks, 0 queued
     unloads/deletions, 0 pending chunk loads/unloads, 0 sublevels, 0 tickets)
     return immediately in O(1) instead of logging 42x `Saving sub-levels`,
     running `storage.flush()` (`FileChannel.force(true)`) + `pruneCache()`,
     and unconditionally calling `SubLevelTicketsSavedData.getOrLoad(level).setDirty()`
     (which previously forced 42x `sable_sub_level_force_load_tickets.dat` NTFS
     writes every 5-minute autosave).

2. `AntiqueAtlas-Suite-26.4.jar`:
   - `hunternif/mc/impl/atlas/core/TileDataStorage`:
     Early-returns in `syncToPlayer(Player, ResourceKey)` when `this.tiles.isEmpty()`
     (skipping `Stream` + `Streams.chunked` allocations across ~30-42 empty dimensions
     on every player join) and demotes `Log.info("Sent custom biome data to player %s", ...)`
     to `Log.debug(...)` (eliminating 30+ INFO spam lines in 1ms per login).

3. `ArsNouveau-Suite-26.4.jar`:
   - `com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData`:
     - Early-returns in `tick(ServerLevel)` when `SIGNAL_MAP.isEmpty()` (eliminates
       840 `ArrayList` allocations/sec across 42 empty dimensions).
     - Replaces hardcoded `isDirty() { return true; }` with a lossless
       `oalgo$hadSignals` transition guard delegating to `super.isDirty()` when
       empty (eliminates 42x `an_redstone_signals.dat` writes per autosave).

4. `EnderIO-Suite-26.4.jar`:
   - `com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData`:
     Replaces hardcoded `isDirty() { return true; }` with a lossless `oalgo$hadData`
     transition guard checking `networks.isEmpty() && unloadedNodes.isEmpty()`
     before delegating to `super.isDirty()` (eliminates 42x `conduit_network.dat`
     writes per autosave; leaves `tick`/`getNetworks`/`onNetworkChunksChanged`
     untouched for zero conflict with v23 EnderIO patchers).
   - `com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData`:
     Replaces hardcoded `isDirty() { return true; }` with a lossless `oalgo$hadData`
     transition guard checking `networks.isEmpty() && unclaimedNodes.isEmpty()`
     before delegating to `super.isDirty()` (eliminates 42x
     `capacitor_bank_network.dat` writes per autosave).

5. `SuperMartijn642-Suite-26.4.jar`:
   - `com/supermartijn642/chunkloaders/capability/ChunkLoadingCapabilitySaveData`:
     Replaces hardcoded `isDirty() { return true; }` with a lossless `oalgo$hadData`
     transition guard checking whether `capability`'s chunk-loader maps are empty
     before delegating to `super.isDirty()` (eliminates 42x `loaded_chunks.dat`
     writes per autosave).

6. `Balm-Suite-26.4.jar`:
   - `net/blay09/mods/farmingforblockheads/HydratedFarmlandData`:
     Moves `setDirty()` inside `if (!this.positions.isEmpty())` in `dailyReset()`
     so empty dimensions do not rewrite `hydrated_farmland.dat` 42x on day rollover.

7. `Create-Suite-26.4.jar`:
   - `com/george_vi/electroenergetics/devices/device/DevicesSavedData`:
     Early-returns in `tick()` when `devicesToInitialize`, `devicesToAddSable`,
     and `DEVICES_BY_POS` are all empty (`removeDevice`/`addDevice` already call
     `setDirty()`), eliminating 840x/sec unconditional `setDirty()` calls and
     42x `simulated_devices.dat` NTFS writes on every autosave.

8. `compactmachines-neoforge-7.0.89.jar`:
   - `dev/compactmods/machines/data/manager/CMSingletonDataFileManager`:
     Caches `oalgo$lastSavedTag` in `save()` and skips `ensureFileReady()` +
     synchronous `IOUtilities.writeNbtCompressed(...)` when the serialized
     `CompoundTag` is unchanged (eliminating ~120-317ms synchronous Server-thread
     NTFS stalls during `compact_world`'s `LevelEvent.Save` on every autosave).

Usage:
  py -B port/tools/patch_srv_bottlenecks_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_srv_bottlenecks_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

JAR_SPEC: dict[str, list[tuple[str, str]]] = {
    "sable-neoforge-26.4-2.0.7.jar": [
        ("sable_save", "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap.class"),
    ],
    "AntiqueAtlas-Suite-26.4.jar": [
        ("atlas_sync", "hunternif/mc/impl/atlas/core/TileDataStorage.class"),
    ],
    "ArsNouveau-Suite-26.4.jar": [
        ("ars_redstone", "com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData.class"),
    ],
    "EnderIO-Suite-26.4.jar": [
        ("eio_conduit", "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class"),
        ("eio_capbank", "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class"),
    ],
    "SuperMartijn642-Suite-26.4.jar": [
        ("sm_chunkloaders", "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapabilitySaveData.class"),
    ],
    "Balm-Suite-26.4.jar": [
        ("ffb_farmland", "net/blay09/mods/farmingforblockheads/HydratedFarmlandData.class"),
    ],
    "Create-Suite-26.4.jar": [
        ("cee_devices", "com/george_vi/electroenergetics/devices/device/DevicesSavedData.class"),
    ],
    "compactmachines-neoforge-7.0.89.jar": [
        ("cm_singleton", "dev/compactmods/machines/data/manager/CMSingletonDataFileManager.class"),
    ],
}

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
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
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSrvBottlenecks {

    static ClassNode readClass(Path p, String expectedName) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!expectedName.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name + " (expected " + expectedName + ")");
        }
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return f;
            }
        }
        return null;
    }

    static boolean startsWithFrame(InsnList list) {
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode) {
                continue;
            }
            return n instanceof FrameNode;
        }
        return false;
    }

    static void verifyAndWrite(ClassNode cn, Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        ClassReader cr = new ClassReader(bytes);
        ClassNode verified = new ClassNode();
        cr.accept(new CheckClassAdapter(verified, true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : verified.methods) {
            if (m.instructions.size() == 0) {
                continue;
            }
            try {
                analyzer.analyze(verified.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + verified.name + "#" + m.name + m.desc + ":\n" + sw, t);
            }
        }
        Files.write(out, bytes);
    }

    // 1. Sable SubLevelHoldingChunkMap.saveAll()
    static boolean patchSableSave(ClassNode cn) {
        final String owner = "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap";
        if (findField(cn, "oalgo$hadData") != null) {
            return false;
        }
        MethodNode m = findMethod(cn, "saveAll", "()V");
        if (m == null) {
            throw new IllegalStateException("Missing SubLevelHoldingChunkMap#saveAll()V");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$hadData", "Z", null, null));

        InsnList prefix = new InsnList();
        LabelNode markHad = new LabelNode();
        LabelNode clearHad = new LabelNode();
        LabelNode proceed = new LabelNode();

        String[][] directChecks = new String[][] {
            {"allHoldingSubLevels", "Lit/unimi/dsi/fastutil/objects/Object2ObjectMap;", "it/unimi/dsi/fastutil/objects/Object2ObjectMap"},
            {"loadedHoldingChunks", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;", "it/unimi/dsi/fastutil/longs/Long2ObjectMap"},
            {"dirtyHoldingChunks", "Lit/unimi/dsi/fastutil/longs/LongSet;", "it/unimi/dsi/fastutil/longs/LongSet"},
            {"queuedUnloads", "Lit/unimi/dsi/fastutil/objects/ObjectSet;", "it/unimi/dsi/fastutil/objects/ObjectSet"},
            {"queuedDeletion", "Lit/unimi/dsi/fastutil/objects/ObjectSet;", "it/unimi/dsi/fastutil/objects/ObjectSet"},
            {"chunksToUnload", "Lit/unimi/dsi/fastutil/longs/LongSet;", "it/unimi/dsi/fastutil/longs/LongSet"},
            {"chunksToLoad", "Lit/unimi/dsi/fastutil/longs/LongSet;", "it/unimi/dsi/fastutil/longs/LongSet"},
        };
        for (String[] spec : directChecks) {
            prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
            prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, spec[0], spec[1]));
            prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, spec[2], "isEmpty", "()Z", true));
            prefix.add(new JumpInsnNode(Opcodes.IFEQ, markHad));
        }

        // container.getAllSubLevels().isEmpty()
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "container", "Ldev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer;"));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer", "getAllSubLevels", "()Ljava/util/List;", false));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, markHad));

        // container.getAllTickets().isEmpty()
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "container", "Ldev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer;"));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer", "getAllTickets", "()Ljava/util/Map;", false));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, markHad));

        // All empty: if oalgo$hadData was true, clear it and do one final save; else return immediately.
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$hadData", "Z"));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, clearHad));
        prefix.add(new InsnNode(Opcodes.RETURN));

        prefix.add(clearHad);
        prefix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new InsnNode(Opcodes.ICONST_0));
        prefix.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadData", "Z"));
        prefix.add(new JumpInsnNode(Opcodes.GOTO, proceed));

        prefix.add(markHad);
        prefix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new InsnNode(Opcodes.ICONST_1));
        prefix.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadData", "Z"));

        prefix.add(proceed);
        if (!startsWithFrame(m.instructions)) {
            prefix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        }

        m.instructions.insert(prefix);
        return true;
    }

    // 2. AntiqueAtlas TileDataStorage.syncToPlayer
    static boolean patchAtlasSync(ClassNode cn) {
        final String owner = "hunternif/mc/impl/atlas/core/TileDataStorage";
        MethodNode m = findMethod(cn, "syncToPlayer",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/resources/ResourceKey;)V");
        if (m == null) {
            throw new IllegalStateException("Missing TileDataStorage#syncToPlayer");
        }
        boolean hasEmptyGuard = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "java/util/Map".equals(mi.owner)
                    && "isEmpty".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                hasEmptyGuard = true;
                break;
            }
        }
        boolean changed = false;
        if (!hasEmptyGuard) {
            InsnList prefix = new InsnList();
            LabelNode proceed = new LabelNode();
            prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
            prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "tiles", "Ljava/util/Map;"));
            prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            prefix.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
            prefix.add(new InsnNode(Opcodes.RETURN));
            prefix.add(proceed);
            if (!startsWithFrame(m.instructions)) {
                prefix.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                    owner,
                    "net/minecraft/world/entity/player/Player",
                    "net/minecraft/resources/ResourceKey"
                }, 0, new Object[0]));
            }
            m.instructions.insert(prefix);
            changed = true;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "hunternif/mc/impl/atlas/util/Log".equals(mi.owner)
                    && "info".equals(mi.name)
                    && "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(mi.desc)) {
                mi.name = "debug";
                changed = true;
            }
        }
        return changed;
    }

    // 3. ArsNouveau RedstoneSavedData (tick early-return + lossless isDirty)
    static boolean patchArsRedstone(ClassNode cn) {
        final String owner = "com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData";
        if (findField(cn, "oalgo$hadSignals") != null) {
            return false;
        }
        MethodNode tick = findMethod(cn, "tick", "(Lnet/minecraft/server/level/ServerLevel;)V");
        MethodNode isDirty = findMethod(cn, "isDirty", "()Z");
        if (tick == null || isDirty == null) {
            throw new IllegalStateException("Missing RedstoneSavedData#tick or #isDirty");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$hadSignals", "Z", null, null));

        // 3a. tick(): if (SIGNAL_MAP.isEmpty()) return;
        InsnList tickPrefix = new InsnList();
        LabelNode tickProceed = new LabelNode();
        tickPrefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tickPrefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "SIGNAL_MAP", "Ljava/util/Map;"));
        tickPrefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        tickPrefix.add(new JumpInsnNode(Opcodes.IFEQ, tickProceed));
        tickPrefix.add(new InsnNode(Opcodes.RETURN));
        tickPrefix.add(tickProceed);
        if (!startsWithFrame(tick.instructions)) {
            tickPrefix.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {
                owner, "net/minecraft/server/level/ServerLevel"
            }, 0, new Object[0]));
        }
        tick.instructions.insert(tickPrefix);

        // 3b. isDirty(): lossless transition guard
        isDirty.instructions.clear();
        isDirty.tryCatchBlocks.clear();
        isDirty.localVariables = null;
        LabelNode empty = new LabelNode();
        LabelNode checkSuper = new LabelNode();
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "SIGNAL_MAP", "Ljava/util/Map;"));
        isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFNE, empty));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadSignals", "Z"));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));

        isDirty.instructions.add(empty);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$hadSignals", "Z"));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkSuper));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadSignals", "Z"));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));

        isDirty.instructions.add(checkSuper);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "isDirty", "()Z", false));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // Helper for 2-collection SavedData lossless isDirty() replacement (EnderIO)
    static boolean patchTwoFieldIsDirty(
            ClassNode cn,
            String f1Name, String f1Desc, String f1Itf,
            String f2Name, String f2Desc, String f2Itf) {
        if (findField(cn, "oalgo$hadData") != null) {
            return false;
        }
        MethodNode isDirty = findMethod(cn, "isDirty", "()Z");
        if (isDirty == null) {
            throw new IllegalStateException("Missing isDirty()Z in " + cn.name);
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$hadData", "Z", null, null));

        String owner = cn.name;
        isDirty.instructions.clear();
        isDirty.tryCatchBlocks.clear();
        isDirty.localVariables = null;

        LabelNode hasData = new LabelNode();
        LabelNode checkSuper = new LabelNode();

        // if (!f1.isEmpty()) goto hasData
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, f1Name, f1Desc));
        isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, f1Itf, "isEmpty", "()Z", true));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFEQ, hasData));

        // if (!f2.isEmpty()) goto hasData
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, f2Name, f2Desc));
        isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, f2Itf, "isEmpty", "()Z", true));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFEQ, hasData));

        // Both empty: check oalgo$hadData
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$hadData", "Z"));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkSuper));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadData", "Z"));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));

        isDirty.instructions.add(checkSuper);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "isDirty", "()Z", false));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));

        isDirty.instructions.add(hasData);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadData", "Z"));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 5. SuperMartijn642 ChunkLoadingCapabilitySaveData.isDirty()
    static boolean patchSmChunkloaders(ClassNode cn) {
        final String owner = "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapabilitySaveData";
        final String capType = "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapability";
        if (findField(cn, "oalgo$hadData") != null) {
            return false;
        }
        MethodNode isDirty = findMethod(cn, "isDirty", "()Z");
        if (isDirty == null) {
            throw new IllegalStateException("Missing ChunkLoadingCapabilitySaveData#isDirty()Z");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$hadData", "Z", null, null));

        isDirty.instructions.clear();
        isDirty.tryCatchBlocks.clear();
        isDirty.localVariables = null;

        LabelNode hasData = new LabelNode();
        LabelNode empty = new LabelNode();
        LabelNode checkSuper = new LabelNode();

        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "capability", "L" + capType + ";"));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFNULL, empty));

        String[] mapFields = new String[] {
            "chunkLoaderCacheMap",
            "loadedChunksPerPlayer",
            "availableChunksPerPlayer",
            "chunkLoadersPerPlayer",
        };
        for (String mf : mapFields) {
            isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, capType, mf, "Ljava/util/Map;"));
            isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            isDirty.instructions.add(new JumpInsnNode(Opcodes.IFEQ, hasData));
        }

        isDirty.instructions.add(empty);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {owner, capType}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$hadData", "Z"));
        isDirty.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkSuper));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_0));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadData", "Z"));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));

        isDirty.instructions.add(checkSuper);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {owner, capType}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "isDirty", "()Z", false));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));

        isDirty.instructions.add(hasData);
        isDirty.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {owner, capType}, 0, new Object[0]));
        isDirty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$hadData", "Z"));
        isDirty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        isDirty.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 6. FarmingForBlockheads HydratedFarmlandData.dailyReset(ServerLevel)
    static boolean patchFfbFarmland(ClassNode cn) {
        final String owner = "net/blay09/mods/farmingforblockheads/HydratedFarmlandData";
        MethodNode m = findMethod(cn, "dailyReset", "(Lnet/minecraft/server/level/ServerLevel;)V");
        if (m == null) {
            throw new IllegalStateException("Missing HydratedFarmlandData#dailyReset");
        }
        // Check if already patched: IFNE jumps past setDirty (so setDirty is directly after clear with no intervening label)
        boolean alreadyPatched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "clear".equals(mi.name) && "java/util/Set".equals(mi.owner)) {
                AbstractInsnNode next = n.getNext();
                if (next instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    AbstractInsnNode next2 = next.getNext();
                    if (next2 instanceof MethodInsnNode mi2 && "setDirty".equals(mi2.name)) {
                        alreadyPatched = true;
                    }
                }
                break;
            }
        }
        if (alreadyPatched) {
            return false;
        }
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        LabelNode done = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getOverworldClockTime", "()J", false));
        m.instructions.add(new LdcInsnNode(24000L));
        m.instructions.add(new InsnNode(Opcodes.LDIV));
        m.instructions.add(new VarInsnNode(Opcodes.LSTORE, 2));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "lastDay", "J"));
        m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.LCMP));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "lastDay", "J"));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "positions", "Ljava/util/Set;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "positions", "Ljava/util/Set;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "setDirty", "()V", false));

        m.instructions.add(done);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
            owner, "net/minecraft/server/level/ServerLevel", Opcodes.LONG
        }, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 7. Create/ElectroEnergetics DevicesSavedData.tick()
    static boolean patchCeeDevices(ClassNode cn) {
        final String owner = "com/george_vi/electroenergetics/devices/device/DevicesSavedData";
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) {
            throw new IllegalStateException("Missing DevicesSavedData#tick()V");
        }
        // Idempotency: original tick() never reads DEVICES_BY_POS directly.
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "DEVICES_BY_POS".equals(fi.name)) {
                return false;
            }
        }
        InsnList prefix = new InsnList();
        LabelNode proceed = new LabelNode();

        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "devicesToInitialize", "Ljava/util/Deque;"));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "isEmpty", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, proceed));

        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "devicesToAddSable", "Ljava/util/Deque;"));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "isEmpty", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, proceed));

        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "DEVICES_BY_POS", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, proceed));

        prefix.add(new InsnNode(Opcodes.RETURN));

        prefix.add(proceed);
        if (!startsWithFrame(m.instructions)) {
            prefix.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {owner}, 0, new Object[0]));
        }
        m.instructions.insert(prefix);
        return true;
    }

    // 8. CompactMachines CMSingletonDataFileManager.save()
    static boolean patchCmSingleton(ClassNode cn) {
        final String owner = "dev/compactmods/machines/data/manager/CMSingletonDataFileManager";
        if (findField(cn, "oalgo$lastSavedTag") != null) {
            return false;
        }
        MethodNode m = findMethod(cn, "save", "()V");
        if (m == null) {
            throw new IllegalStateException("Missing CMSingletonDataFileManager#save()V");
        }

        MethodInsnNode ensureCall = null;
        MethodInsnNode storeCall = null;
        MethodInsnNode writeCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (owner.equals(mi.owner) && "ensureFileReady".equals(mi.name) && "()V".equals(mi.desc)) {
                    ensureCall = mi;
                } else if ("net/minecraft/nbt/CompoundTag".equals(mi.owner) && "store".equals(mi.name)) {
                    storeCall = mi;
                } else if ("net/neoforged/neoforge/common/IOUtilities".equals(mi.owner)
                        && "writeNbtCompressed".equals(mi.name)) {
                    writeCall = mi;
                }
            }
        }
        if (ensureCall == null || storeCall == null || writeCall == null) {
            throw new IllegalStateException("Unexpected CMSingletonDataFileManager#save() bytecode shape");
        }
        AbstractInsnNode prevEnsure = ensureCall.getPrevious();
        if (!(prevEnsure instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0)) {
            throw new IllegalStateException("Expected ALOAD 0 before ensureFileReady()");
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastSavedTag", "Lnet/minecraft/nbt/CompoundTag;", null, null));

        // Remove early ensureFileReady() call; we invoke it only when tag actually changed.
        m.instructions.remove(prevEnsure);
        m.instructions.remove(ensureCall);

        // After tag.store(...), skip filesystem I/O if tag equals oalgo$lastSavedTag.
        InsnList guard = new InsnList();
        LabelNode doWrite = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$lastSavedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "equals", "(Ljava/lang/Object;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, doWrite));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(doWrite);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {owner, "net/minecraft/nbt/CompoundTag"}, 0, new Object[0]));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "ensureFileReady", "()V", false));
        m.instructions.insert(storeCall, guard);

        // After writeNbtCompressed succeeds, remember tag in oalgo$lastSavedTag.
        InsnList record = new InsnList();
        record.add(new VarInsnNode(Opcodes.ALOAD, 0));
        record.add(new VarInsnNode(Opcodes.ALOAD, 1));
        record.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$lastSavedTag", "Lnet/minecraft/nbt/CompoundTag;"));
        m.instructions.insert(writeCall, record);
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 0 || args.length % 3 != 0) {
            throw new IllegalArgumentException("Expected triples: <mode> <in.class> <out.class> ...");
        }
        for (int i = 0; i < args.length; i += 3) {
            String mode = args[i];
            Path in = Path.of(args[i + 1]);
            Path out = Path.of(args[i + 2]);
            ClassNode cn;
            boolean changed;
            switch (mode) {
                case "sable_save" -> {
                    cn = readClass(in, "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap");
                    changed = patchSableSave(cn);
                }
                case "atlas_sync" -> {
                    cn = readClass(in, "hunternif/mc/impl/atlas/core/TileDataStorage");
                    changed = patchAtlasSync(cn);
                }
                case "ars_redstone" -> {
                    cn = readClass(in, "com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData");
                    changed = patchArsRedstone(cn);
                }
                case "eio_conduit" -> {
                    cn = readClass(in, "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData");
                    changed = patchTwoFieldIsDirty(
                        cn,
                        "networks", "Lcom/google/common/collect/Multimap;", "com/google/common/collect/Multimap",
                        "unloadedNodes", "Ljava/util/Map;", "java/util/Map");
                }
                case "eio_capbank" -> {
                    cn = readClass(in, "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData");
                    changed = patchTwoFieldIsDirty(
                        cn,
                        "networks", "Ljava/util/Set;", "java/util/Set",
                        "unclaimedNodes", "Ljava/util/Map;", "java/util/Map");
                }
                case "sm_chunkloaders" -> {
                    cn = readClass(in, "com/supermartijn642/chunkloaders/capability/ChunkLoadingCapabilitySaveData");
                    changed = patchSmChunkloaders(cn);
                }
                case "ffb_farmland" -> {
                    cn = readClass(in, "net/blay09/mods/farmingforblockheads/HydratedFarmlandData");
                    changed = patchFfbFarmland(cn);
                }
                case "cee_devices" -> {
                    cn = readClass(in, "com/george_vi/electroenergetics/devices/device/DevicesSavedData");
                    changed = patchCeeDevices(cn);
                }
                case "cm_singleton" -> {
                    cn = readClass(in, "dev/compactmods/machines/data/manager/CMSingletonDataFileManager");
                    changed = patchCmSingleton(cn);
                }
                default -> throw new IllegalArgumentException("Unknown mode: " + mode);
            }
            if (changed) {
                verifyAndWrite(cn, out);
            }
            System.out.println(mode + "=" + (changed ? "1" : "0"));
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str]]]]:
    found: list[tuple[Path, list[tuple[str, str]]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_dir():
            for jar_name, classes in JAR_SPEC.items():
                jar = (p / jar_name).resolve()
                if jar.is_file() and jar not in seen:
                    seen.add(jar)
                    found.append((jar, classes))
        elif p.is_file() and p.name in JAR_SPEC:
            jar = p.resolve()
            if jar not in seen:
                seen.add(jar)
                found.append((jar, JAR_SPEC[p.name]))
    return found


def rewrite_jar_drop_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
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
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Server autosave / SavedData dirty-storm / join log-spam OW2 ASM 9.x patcher (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if patches are pending, 0 if up to date.")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically and verify.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9 jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or target JAR path(s).")
    args = parser.parse_args()

    targets = resolve_targets(args.targets)
    if not targets:
        print(
            "No target jars found (" + ", ".join(JAR_SPEC.keys()) + ").",
            file=sys.stderr,
        )
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    pending_total = 0
    with tempfile.TemporaryDirectory(prefix="patch_srv_bottlenecks_") as td:
        tmp = Path(td)
        java_file = tmp / "PatchSrvBottlenecks.java"
        java_file.write_text(JAVA_SRC, encoding="utf-8")
        compile_res = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp), str(java_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if compile_res.returncode != 0:
            print(compile_res.stdout + compile_res.stderr, file=sys.stderr)
            return 2

        full_cp = str(tmp) + os.pathsep + asm_cp

        for jar, class_specs in targets:
            cli_args: list[str] = []
            io_map: dict[str, tuple[str, Path, int]] = {}
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
                for mode, cls_entry in class_specs:
                    if cls_entry not in names:
                        print(f"[{jar.name}] Missing {cls_entry}", file=sys.stderr)
                        return 2
                    raw = zf.read(cls_entry)
                    in_cls = tmp / f"{mode}.in.class"
                    out_cls = tmp / f"{mode}.out.class"
                    in_cls.write_bytes(raw)
                    if out_cls.exists():
                        out_cls.unlink()
                    cli_args.extend([mode, str(in_cls), str(out_cls)])
                    io_map[mode] = (cls_entry, out_cls, len(raw))

            res = subprocess.run(
                [java, "-cp", full_cp, "PatchSrvBottlenecks", *cli_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if res.returncode != 0:
                print(f"[{jar.name}] FAILED:\n{res.stdout}{res.stderr}", file=sys.stderr)
                return 2

            results: dict[str, bool] = {}
            for line in res.stdout.splitlines():
                line = line.strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    results[k] = v == "1"
            if len(results) != len(class_specs):
                print(f"[{jar.name}] Unexpected transformer output:\n{res.stdout}", file=sys.stderr)
                return 2

            changed_modes = [mode for mode, _ in class_specs if results.get(mode)]
            if args.check:
                if changed_modes:
                    pending_total += len(changed_modes)
                    print(f"[{jar.name}] PENDING ({len(changed_modes)}/{len(class_specs)}: {', '.join(changed_modes)})")
                else:
                    print(f"[{jar.name}] OK ({len(class_specs)}/{len(class_specs)})")
            else:
                if changed_modes:
                    replacements: dict[str, bytes] = {}
                    details: list[str] = []
                    for mode in changed_modes:
                        cls_entry, out_cls, orig_len = io_map[mode]
                        patched = out_cls.read_bytes()
                        replacements[cls_entry] = patched
                        details.append(f"{mode}:{orig_len}->{len(patched)}")
                    rewrite_jar_drop_sigs(jar, replacements)
                    print(f"[{jar.name}] PATCHED ({len(changed_modes)}/{len(class_specs)}: {', '.join(details)})")
                else:
                    print(f"[{jar.name}] ALREADY_PATCHED ({len(class_specs)}/{len(class_specs)})")

    if args.check:
        return 1 if pending_total > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
