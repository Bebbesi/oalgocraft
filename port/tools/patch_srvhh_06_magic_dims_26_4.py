#!/usr/bin/env python3
"""Server Deep Bottleneck & Bug Hunt (srvhh-a-6) — Magic, Rituals & Custom Dimensions
OW2 ASM 9.x bytecode patcher (MC 26.4, NeoForge 26.4.0.32-beta, Temurin JDK 25).

Deterministic, idempotent --check / --apply patcher covering 5 JARs / 16 classes
(ZERO overlap with `patch_xhbh_magic_dims_26_4.py`; `WixieCauldronTile.rotateCraft`
is untouched to preserve AE2/arseng `WixieCauldronTileMixin`):

1. ArsNouveau-Suite-26.4.jar (7 classes)
   - com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData.tick(ServerLevel)V:
     Empty-dim tick waste / hot-path allocation — runs via LevelTickEvent.Post on
     all 42 dimensions every tick (840x/s) and allocates `new ArrayList<>()` +
     `values().iterator()` even when `SIGNAL_MAP` is empty. Early-returns when empty.
   - com/hollingsworth/arsnouveau/api/source/SourceManager.tick(Level)V:
     Empty-dim tick waste / map bloat — runs every 60 ticks on all 42 dimensions,
     calling `getSetForLevel(level)` twice (allocating `Identifier.toString()` and
     inserting empty `HashSet` entries into `posMap` for empty dimensions) and
     allocating `new HashSet<>()` unconditionally. Looks up `posMap` once via
     `oalgo$getExistingSet(Level)`, early-returns if null/empty, and reuses the set.
   - com/hollingsworth/arsnouveau/common/block/tile/IntangibleAirTile.tick()V:
     Packet spam — returns immediately after `setBlockAndUpdate` restores the
     original block (eliminates redundant post-restore 2x `getBlockState` +
     `sendBlockUpdated`), and throttles intermediate `sendBlockUpdated` packets to
     `duration % 5 == 0` (cutting packet spam by ~80%) while reading `getBlockState` once.
   - com/github/jarva/arsadditions/common/util/SourceSpawner.getEntities(ServerLevel,BlockPos):
     Unloaded-chunk force-load — guards `getBlockEntity(pos)` inside the
     21x21x21 (9,261-block) `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.
   - com/hollingsworth/arsnouveau/common/ritual/RitualWildenSummoning.tick()V:
     Unloaded-chunk force-load — guards `canEntityGrief`/`getBlockState(pos)` inside
     the 11x5x11 (605-block) `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.
   - com/hollingsworth/arsnouveau/common/entity/statemachine/alakarkinos/FindBlockState.tick():
     Unloaded-chunk force-load — guards `getBlockState(pos)` inside the
     `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.
   - com/hollingsworth/arsnouveau/common/block/PortalBlock.setType(Level,BlockPos,Z)V:
     Unloaded-chunk force-load — guards `getBlockState(pos)` inside the
     `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.

2. Occultism-Suite-26.4.jar (3 classes)
   - com/klikli_dev/occultism/network/messages/MessageOpenStorageRemote.onServerReceived:
     Remote chunk force-load exploit + missing-dimension NPE — guards
     `if (remoteLevel == null || !remoteLevel.hasChunkAt(pos)) return;` before
     `remoteLevel.getBlockEntity(pos)` (matching `MessageRequestOrder`).
   - com/klikli_dev/occultism/network/messages/MessageRequestOrder.onServerReceived:
     Unchecked `server.getLevel(dimKey)` NPE — guards `if (remoteLevel == null) return;`
     before `remoteLevel.hasChunkAt(pos)`.
   - com/klikli_dev/occultism/common/item/storage/StorageRemoteItem.use:
     Unchecked `level.getServer()` and `server.getLevel(dimKey)` NPE — falls back to
     `super.use(level, player, hand)` when either is null.

3. IronsSpellbooks-Suite-26.4.jar (1 class)
   - io/redspace/ironsspellbooks/capabilities/magic/PocketDimensionManager.maybeGeneratePocketRoom:
     Unchecked `server.getLevel(POCKET_DIMENSION)` NPE — guards
     `if (pocketLevel == null) return false;` before `pocketLevel.getBlockState(pos)`.

4. TwilightForest-Suite-26.4.jar (3 classes)
   - twilightforest/entity/projectile/CubeOfAnnihilation.tick()V:
     Discarded immutable `Vec3.multiply(0.5, 0.5, 0.5)` — passes result to
     `setDeltaMovement(Vec3)` instead of `POP`ing it.
   - twilightforest/enchantment/SmashBlocksEffect.apply:
     Unloaded-chunk force-load — guards `getBlockState(pos)` inside the
     `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.
   - twilightforest/item/MagicMapItem:
     Unbounded static memory leak — wraps `CACHE` in `Collections.synchronizedMap`
     and evicts via `oalgo$clearCacheIfOversized()` when `CACHE.size() > 4096`.

5. Aether-Suite-26.4.jar (2 classes)
   - com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen.tearDownRoom()V:
     Unloaded-chunk force-load — guards `getBlockState(pos)` inside the
     `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.
   - com/aetherteam/aether/entity/AetherBossMob.evaporate:
     Unloaded-chunk force-load — guards `getBlockState(pos)` inside the
     `betweenClosed` loop with `if (!level.isLoaded(pos)) continue;`.

Usage:
  py port/tools/patch_srvhh_06_magic_dims_26_4.py --check <mods_dir_or_jar>... [--asm-dir <dir>]
  py port/tools/patch_srvhh_06_magic_dims_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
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
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

TARGET_JARS = (
    "ArsNouveau-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "TwilightForest-Suite-26.4.jar",
    "Aether-Suite-26.4.jar",
)

JAR_CLASSES: dict[str, tuple[str, ...]] = {
    "ArsNouveau-Suite-26.4.jar": (
        "com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData.class",
        "com/hollingsworth/arsnouveau/api/source/SourceManager.class",
        "com/hollingsworth/arsnouveau/common/block/tile/IntangibleAirTile.class",
        "com/github/jarva/arsadditions/common/util/SourceSpawner.class",
        "com/hollingsworth/arsnouveau/common/ritual/RitualWildenSummoning.class",
        "com/hollingsworth/arsnouveau/common/entity/statemachine/alakarkinos/FindBlockState.class",
        "com/hollingsworth/arsnouveau/common/block/PortalBlock.class",
    ),
    "Occultism-Suite-26.4.jar": (
        "com/klikli_dev/occultism/network/messages/MessageOpenStorageRemote.class",
        "com/klikli_dev/occultism/network/messages/MessageRequestOrder.class",
        "com/klikli_dev/occultism/common/item/storage/StorageRemoteItem.class",
    ),
    "IronsSpellbooks-Suite-26.4.jar": (
        "io/redspace/ironsspellbooks/capabilities/magic/PocketDimensionManager.class",
    ),
    "TwilightForest-Suite-26.4.jar": (
        "twilightforest/entity/projectile/CubeOfAnnihilation.class",
        "twilightforest/enchantment/SmashBlocksEffect.class",
        "twilightforest/item/MagicMapItem.class",
    ),
    "Aether-Suite-26.4.jar": (
        "com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen.class",
        "com/aetherteam/aether/entity/AetherBossMob.class",
    ),
}

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Srvhh06MagicDimsAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Srvhh06MagicDimsAsmPatcher (--check|--apply) <classFile>...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        int pending = 0;
        for (int i = 1; i < args.length; i++) {
            Path path = Paths.get(args[i]);
            byte[] orig = Files.readAllBytes(path);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode(ASM_API);
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            List<String> changes = new ArrayList<>();
            patchClass(cn, changes);

            if (!changes.isEmpty()) {
                pending++;
                if (apply) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] updated = cw.toByteArray();
                    verifyClass(updated, cn.name);
                    Files.write(path, updated);
                    System.out.println("PATCHED " + cn.name + ": " + String.join("; ", changes));
                } else {
                    System.out.println("PENDING " + cn.name + ": " + String.join("; ", changes));
                }
            }
        }
        if (!apply && pending > 0) {
            System.exit(10);
        }
    }

    private static void verifyClass(byte[] bytecode, String expectedName) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + expectedName + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && c.getOpcode() == -1) {
            c = c.getNext();
        }
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && c.getOpcode() == -1) {
            c = c.getPrevious();
        }
        return c;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals(owner)
                && mi.name.equals(name)
                && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasMethodCallName(MethodNode mn, String name) {
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi && mi.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static LabelNode findLoopHeaderBefore(AbstractInsnNode insn) {
        // Walk backward to the loop header label whose next real instruction is
        // ALOAD iter; INVOKEINTERFACE java/util/Iterator.hasNext()Z
        AbstractInsnNode cur = insn;
        while (cur != null) {
            if (cur instanceof LabelNode ln) {
                AbstractInsnNode a = nextReal(ln);
                AbstractInsnNode b = nextReal(a);
                if (a instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD
                    && b instanceof MethodInsnNode mb
                    && mb.owner.equals("java/util/Iterator")
                    && mb.name.equals("hasNext")
                    && mb.desc.equals("()Z")) {
                    return ln;
                }
            }
            cur = cur.getPrevious();
        }
        return null;
    }

    private static LabelNode findTrailingReturnLabel(MethodNode mn) {
        AbstractInsnNode last = mn.instructions.getLast();
        while (last != null && last.getOpcode() == -1) {
            last = last.getPrevious();
        }
        if (last == null || last.getOpcode() != Opcodes.RETURN) {
            return null;
        }
        AbstractInsnNode prev = last.getPrevious();
        while (prev != null) {
            if (prev instanceof LabelNode ln) {
                return ln;
            }
            if (prev.getOpcode() != -1) {
                break;
            }
            prev = prev.getPrevious();
        }
        return null;
    }

    private static void patchClass(ClassNode cn, List<String> changes) {
        switch (cn.name) {
            case "com/hollingsworth/arsnouveau/common/world/saved_data/RedstoneSavedData" ->
                patchRedstoneSavedData(cn, changes);
            case "com/hollingsworth/arsnouveau/api/source/SourceManager" ->
                patchSourceManager(cn, changes);
            case "com/hollingsworth/arsnouveau/common/block/tile/IntangibleAirTile" ->
                patchIntangibleAirTile(cn, changes);
            case "com/github/jarva/arsadditions/common/util/SourceSpawner" ->
                patchLoopIsLoadedAfterNext(cn, "getEntities",
                    "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/util/random/WeightedList;",
                    1, 5, "net/minecraft/server/level/ServerLevel", false, changes,
                    "SourceSpawner.getEntities isLoaded guard");
            case "com/hollingsworth/arsnouveau/common/ritual/RitualWildenSummoning" ->
                patchLoopIsLoadedAfterNext(cn, "tick", "()V",
                    1, 5, "net/minecraft/server/level/ServerLevel", false, changes,
                    "RitualWildenSummoning.tick isLoaded guard");
            case "com/hollingsworth/arsnouveau/common/entity/statemachine/alakarkinos/FindBlockState" ->
                patchFindBlockState(cn, changes);
            case "com/hollingsworth/arsnouveau/common/block/PortalBlock" ->
                patchLoopIsLoadedAfterNext(cn, "setType",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Z)V",
                    1, 5, "net/minecraft/world/level/Level", false, changes,
                    "PortalBlock.setType isLoaded guard");
            case "com/klikli_dev/occultism/network/messages/MessageOpenStorageRemote" ->
                patchMessageOpenStorageRemote(cn, changes);
            case "com/klikli_dev/occultism/network/messages/MessageRequestOrder" ->
                patchMessageRequestOrder(cn, changes);
            case "com/klikli_dev/occultism/common/item/storage/StorageRemoteItem" ->
                patchStorageRemoteItem(cn, changes);
            case "io/redspace/ironsspellbooks/capabilities/magic/PocketDimensionManager" ->
                patchPocketDimensionManager(cn, changes);
            case "twilightforest/entity/projectile/CubeOfAnnihilation" ->
                patchCubeOfAnnihilation(cn, changes);
            case "twilightforest/enchantment/SmashBlocksEffect" ->
                patchLoopIsLoadedAfterNext(cn, "apply",
                    "(Lnet/minecraft/server/level/ServerLevel;ILnet/minecraft/world/item/enchantment/EnchantedItemInUse;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;)V",
                    1, 12, "net/minecraft/server/level/ServerLevel", false, changes,
                    "SmashBlocksEffect.apply isLoaded guard");
            case "twilightforest/item/MagicMapItem" ->
                patchMagicMapItem(cn, changes);
            case "com/aetherteam/aether/entity/monster/dungeon/boss/ValkyrieQueen" ->
                patchValkyrieQueen(cn, changes);
            case "com/aetherteam/aether/entity/AetherBossMob" ->
                patchLoopIsLoadedAfterNext(cn, "evaporate",
                    "(Lnet/minecraft/world/entity/Mob;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Ljava/util/function/Predicate;)V",
                    5, 8, "net/minecraft/world/level/Level", false, changes,
                    "AetherBossMob.evaporate isLoaded guard");
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
    }

    // 1. RedstoneSavedData.tick(ServerLevel): skip ArrayList/iterator alloc when SIGNAL_MAP is empty
    private static void patchRedstoneSavedData(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/server/level/ServerLevel;)V");
        if (mn == null) throw new IllegalStateException("Missing RedstoneSavedData.tick");
        if (hasMethodCall(mn, "java/util/Map", "isEmpty", "()Z")) {
            // Check if already guarded at entry (getFirst() itself may be ALOAD 0)
            AbstractInsnNode f = mn.instructions.getFirst();
            while (f != null && f.getOpcode() == -1) {
                f = f.getNext();
            }
            if (f instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                AbstractInsnNode f2 = nextReal(f);
                if (f2 instanceof FieldInsnNode fi && fi.name.equals("SIGNAL_MAP")) {
                    return;
                }
            }
        }
        LabelNode proceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "SIGNAL_MAP", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(proceed);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            2,
            new Object[]{cn.name, "net/minecraft/server/level/ServerLevel"},
            0,
            new Object[]{}
        ));
        mn.instructions.insert(guard);
        changes.add("tick SIGNAL_MAP.isEmpty early-return");
    }

    // 2. SourceManager.tick(Level): look up posMap once without allocating empty HashSets on empty dims
    private static void patchSourceManager(ClassNode cn, List<String> changes) {
        String helperName = "oalgo$getExistingSet";
        String helperDesc = "(Lnet/minecraft/world/level/Level;)Ljava/util/Set;";
        if (findMethod(cn, helperName, helperDesc) != null) {
            return;
        }
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;)V");
        if (mn == null) throw new IllegalStateException("Missing SourceManager.tick");

        // Replace tick() body — remove unused retLabel/newHashSet/getSetCalls? Keep checks above for anchor safety.

        // Find the `NEW java/util/HashSet` right after the `getGameTime() % 60 == 0` check
        AbstractInsnNode newHashSet = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in.getOpcode() == Opcodes.NEW
                && in instanceof org.objectweb.asm.tree.TypeInsnNode ti
                && ti.desc.equals("java/util/HashSet")) {
                newHashSet = in;
                break;
            }
        }
        if (newHashSet == null) {
            throw new IllegalStateException("Missing new HashSet in SourceManager.tick");
        }

        // Find BOTH calls to `this.getSetForLevel(level)` inside tick()
        List<MethodInsnNode> getSetCalls = new ArrayList<>();
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals(cn.name)
                && mi.name.equals("getSetForLevel")
                && mi.desc.equals("(Lnet/minecraft/world/level/Level;)Ljava/util/Set;")) {
                getSetCalls.add(mi);
            }
        }
        if (getSetCalls.size() != 2) {
            throw new IllegalStateException("Expected 2 getSetForLevel calls in SourceManager.tick, got " + getSetCalls.size());
        }

        // Add helper:
        // private Set oalgo$getExistingSet(Level level) {
        //   Set s = (Set) this.posMap.get(level.dimension().identifier().toString());
        //   return (s == null || s.isEmpty()) ? null : s;
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, helperName, helperDesc, null, null);
        LabelNode nullRet = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "posMap", "Ljava/util/Map;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        helper.instructions.add(new org.objectweb.asm.tree.TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, nullRet));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, nullRet));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(nullRet);
        helper.instructions.add(new FrameNode(
            Opcodes.F_NEW,
            3,
            new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/Set"},
            0,
            new Object[]{}
        ));
        helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // Replace tick() body with zero-alloc fast path:
        //   if (level.getGameTime() % 60L != 0L) return;
        //   Set set = this.oalgo$getExistingSet(level);
        //   if (set == null) return;
        //   Set toRemove = null;
        //   for (Object o : set) {
        //     if (!((ISpecialSourceProvider) o).isValid()) {
        //       if (toRemove == null) toRemove = new HashSet();
        //       toRemove.add(o);
        //     }
        //   }
        //   if (toRemove != null) set.removeAll(toRemove);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lValid = new LabelNode();
        LabelNode lHasSet = new LabelNode();

        InsnList body = mn.instructions;
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        body.add(new LdcInsnNode(60L));
        body.add(new InsnNode(Opcodes.LREM));
        body.add(new InsnNode(Opcodes.LCONST_0));
        body.add(new InsnNode(Opcodes.LCMP));
        body.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, helperName, helperDesc, false));
        body.add(new VarInsnNode(Opcodes.ASTORE, 2));
        body.add(new VarInsnNode(Opcodes.ALOAD, 2));
        body.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        body.add(new InsnNode(Opcodes.ACONST_NULL));
        body.add(new VarInsnNode(Opcodes.ASTORE, 3));
        body.add(new VarInsnNode(Opcodes.ALOAD, 2));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        body.add(new VarInsnNode(Opcodes.ASTORE, 4));

        body.add(lLoop);
        body.add(new FrameNode(
            Opcodes.F_NEW,
            5,
            new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/Set", "java/util/Set", "java/util/Iterator"},
            0,
            new Object[]{}
        ));
        body.add(new VarInsnNode(Opcodes.ALOAD, 4));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        body.add(new JumpInsnNode(Opcodes.IFEQ, lAfterLoop));
        body.add(new VarInsnNode(Opcodes.ALOAD, 4));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        body.add(new org.objectweb.asm.tree.TypeInsnNode(Opcodes.CHECKCAST, "com/hollingsworth/arsnouveau/api/source/ISpecialSourceProvider"));
        body.add(new VarInsnNode(Opcodes.ASTORE, 5));
        body.add(new VarInsnNode(Opcodes.ALOAD, 5));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/hollingsworth/arsnouveau/api/source/ISpecialSourceProvider", "isValid", "()Z", true));
        body.add(new JumpInsnNode(Opcodes.IFNE, lValid));
        body.add(new VarInsnNode(Opcodes.ALOAD, 3));
        body.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasSet));
        body.add(new org.objectweb.asm.tree.TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        body.add(new InsnNode(Opcodes.DUP));
        body.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        body.add(new VarInsnNode(Opcodes.ASTORE, 3));
        body.add(lHasSet);
        body.add(new FrameNode(
            Opcodes.F_NEW,
            6,
            new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/Set", "java/util/Set", "java/util/Iterator", "com/hollingsworth/arsnouveau/api/source/ISpecialSourceProvider"},
            0,
            new Object[]{}
        ));
        body.add(new VarInsnNode(Opcodes.ALOAD, 3));
        body.add(new VarInsnNode(Opcodes.ALOAD, 5));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        body.add(new InsnNode(Opcodes.POP));
        body.add(lValid);
        body.add(new FrameNode(
            Opcodes.F_NEW,
            5,
            new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/Set", "java/util/Set", "java/util/Iterator"},
            0,
            new Object[]{}
        ));
        body.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        body.add(lAfterLoop);
        body.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/Set", "java/util/Set"},
            0,
            new Object[]{}
        ));
        body.add(new VarInsnNode(Opcodes.ALOAD, 3));
        body.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        body.add(new VarInsnNode(Opcodes.ALOAD, 2));
        body.add(new VarInsnNode(Opcodes.ALOAD, 3));
        body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "removeAll", "(Ljava/util/Collection;)Z", true));
        body.add(new InsnNode(Opcodes.POP));

        body.add(lRet);
        body.add(new FrameNode(
            Opcodes.F_NEW,
            2,
            new Object[]{cn.name, "net/minecraft/world/level/Level"},
            0,
            new Object[]{}
        ));
        body.add(new InsnNode(Opcodes.RETURN));

        changes.add("tick zero-alloc empty-dim early-return & lazy toRemove");
    }

    // 3. IntangibleAirTile.tick()V: return after setBlockAndUpdate, throttle sendBlockUpdated to % 5 == 0
    private static void patchIntangibleAirTile(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing IntangibleAirTile.tick");
        if (hasMethodCall(mn, cn.name, "oalgo$shouldSendUpdate", "()Z")) {
            return;
        }
        // Remove unused retLabel check since gate uses explicit sendNow frame
        AbstractInsnNode setBlockCall = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/level/Level")
                && mi.name.equals("setBlockAndUpdate")) {
                setBlockCall = in;
                break;
            }
        }
        if (setBlockCall == null) {
            throw new IllegalStateException("Missing setBlockAndUpdate in IntangibleAirTile.tick");
        }
        AbstractInsnNode popAfterSet = nextReal(setBlockCall);
        if (popAfterSet == null || popAfterSet.getOpcode() != Opcodes.POP) {
            throw new IllegalStateException("Expected POP after setBlockAndUpdate in IntangibleAirTile.tick");
        }
        // Check right before the sendBlockUpdated block (immediately after POP)
        AbstractInsnNode sendBlockStart = nextReal(popAfterSet);
        if (sendBlockStart == null) {
            throw new IllegalStateException("Missing instructions after POP in IntangibleAirTile.tick");
        }

        // Add tiny helper to avoid new labels inside tick():
        // private boolean oalgo$shouldSendUpdate() { return this.duration % 5 == 0; }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$shouldSendUpdate", "()Z", null, null);
        LabelNode falseLbl = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "duration", "I"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_5));
        helper.instructions.add(new InsnNode(Opcodes.IREM));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, falseLbl));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(falseLbl);
        helper.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Return immediately after restoring the block (setBlockAndUpdate already notified clients)
        mn.instructions.insert(popAfterSet, new InsnNode(Opcodes.RETURN));

        // On intermediate ticks, throttle sendBlockUpdated to every 5 ticks (with explicit F_NEW frame)
        LabelNode sendNow = new LabelNode();
        InsnList gate = new InsnList();
        gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$shouldSendUpdate", "()Z", false));
        gate.add(new JumpInsnNode(Opcodes.IFNE, sendNow));
        gate.add(new InsnNode(Opcodes.RETURN));
        gate.add(sendNow);
        gate.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        mn.instructions.insertBefore(sendBlockStart, gate);

        changes.add("tick return after setBlockAndUpdate & throttle sendBlockUpdated (% 5 == 0)");
    }

    // Generic loop guard: right after `ASTORE posVar` inside a `betweenClosed` loop,
    // emit `ALOAD levelVar; ALOAD posVar; INVOKEVIRTUAL levelOwner.isLoaded(BlockPos)Z; IFEQ loopHeader`.
    private static void patchLoopIsLoadedAfterNext(
        ClassNode cn,
        String methodName,
        String methodDesc,
        int levelLocal,
        int posLocal,
        String levelOwner,
        boolean isInterface,
        List<String> changes,
        String label
    ) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + methodName + methodDesc);
        }
        if (hasMethodCallName(mn, "isLoaded")) {
            return;
        }
        VarInsnNode targetStore = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == posLocal) {
                AbstractInsnNode p1 = prevReal(vi);
                AbstractInsnNode p0 = prevReal(p1);
                if (p1 != null && p1.getOpcode() == Opcodes.CHECKCAST
                    && p0 instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/Iterator")
                    && mi.name.equals("next")) {
                    targetStore = vi;
                    break;
                }
            }
        }
        if (targetStore == null) {
            throw new IllegalStateException("Could not locate loop ASTORE " + posLocal + " in " + cn.name + "." + methodName);
        }
        LabelNode loopHeader = findLoopHeaderBefore(targetStore);
        if (loopHeader == null) {
            throw new IllegalStateException("Could not locate loop header in " + cn.name + "." + methodName);
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, levelLocal));
        guard.add(new VarInsnNode(Opcodes.ALOAD, posLocal));
        guard.add(new MethodInsnNode(
            isInterface ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL,
            levelOwner,
            "isLoaded",
            "(Lnet/minecraft/core/BlockPos;)Z",
            isInterface
        ));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHeader));
        mn.instructions.insert(targetStore, guard);
        changes.add(label);
    }

    // FindBlockState.tick: level is `this.alakarkinos.level` (field read), pos is local 4
    private static void patchFindBlockState(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "tick", "()Lcom/hollingsworth/arsnouveau/common/entity/statemachine/alakarkinos/CrabState;");
        if (mn == null) throw new IllegalStateException("Missing FindBlockState.tick");
        if (hasMethodCallName(mn, "isLoaded")) return;

        VarInsnNode targetStore = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                AbstractInsnNode p1 = prevReal(vi);
                AbstractInsnNode p0 = prevReal(p1);
                if (p1 != null && p1.getOpcode() == Opcodes.CHECKCAST
                    && p0 instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/Iterator")
                    && mi.name.equals("next")) {
                    targetStore = vi;
                    break;
                }
            }
        }
        if (targetStore == null) throw new IllegalStateException("Missing ASTORE 4 in FindBlockState.tick");
        LabelNode loopHeader = findLoopHeaderBefore(targetStore);
        if (loopHeader == null) throw new IllegalStateException("Missing loop header in FindBlockState.tick");

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "alakarkinos", "Lcom/hollingsworth/arsnouveau/common/entity/Alakarkinos;"));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "com/hollingsworth/arsnouveau/common/entity/Alakarkinos", "level", "Lnet/minecraft/world/level/Level;"));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHeader));
        mn.instructions.insert(targetStore, guard);
        changes.add("FindBlockState.tick isLoaded guard");
    }

    // ValkyrieQueen.tearDownRoom: level is `this.level()`, pos is local 2
    private static void patchValkyrieQueen(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "tearDownRoom", "()V");
        if (mn == null) throw new IllegalStateException("Missing ValkyrieQueen.tearDownRoom");
        if (hasMethodCallName(mn, "isLoaded")) return;

        VarInsnNode targetStore = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                AbstractInsnNode p1 = prevReal(vi);
                AbstractInsnNode p0 = prevReal(p1);
                if (p1 != null && p1.getOpcode() == Opcodes.CHECKCAST
                    && p0 instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/Iterator")
                    && mi.name.equals("next")) {
                    targetStore = vi;
                    break;
                }
            }
        }
        if (targetStore == null) throw new IllegalStateException("Missing ASTORE 2 in ValkyrieQueen.tearDownRoom");
        LabelNode loopHeader = findLoopHeaderBefore(targetStore);
        if (loopHeader == null) throw new IllegalStateException("Missing loop header in ValkyrieQueen.tearDownRoom");

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHeader));
        mn.instructions.insert(targetStore, guard);
        changes.add("ValkyrieQueen.tearDownRoom isLoaded guard");
    }

    // MessageOpenStorageRemote.onServerReceived: guard `remoteLevel == null || !remoteLevel.hasChunkAt(pos)`
    private static void patchMessageOpenStorageRemote(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        if (mn == null) throw new IllegalStateException("Missing MessageOpenStorageRemote.onServerReceived");
        if (hasMethodCallName(mn, "hasChunkAt")) return;

        LabelNode retLabel = findTrailingReturnLabel(mn);
        if (retLabel == null) throw new IllegalStateException("Missing trailing return label in MessageOpenStorageRemote.onServerReceived");

        VarInsnNode storeLevel = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/server/MinecraftServer")
                && mi.name.equals("getLevel")) {
                AbstractInsnNode next = nextReal(in);
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                    storeLevel = vi;
                    break;
                }
            }
        }
        if (storeLevel == null) throw new IllegalStateException("Missing getLevel store in MessageOpenStorageRemote.onServerReceived");

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/api/common/data/GlobalBlockPos", "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "hasChunkAt", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, retLabel));
        mn.instructions.insert(storeLevel, guard);
        changes.add("onServerReceived null-level + hasChunkAt guard (blocks remote force-load)");
    }

    // MessageRequestOrder.onServerReceived: guard `remoteLevel == null` before `remoteLevel.hasChunkAt(pos)`
    private static void patchMessageRequestOrder(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        if (mn == null) throw new IllegalStateException("Missing MessageRequestOrder.onServerReceived");

        VarInsnNode storeLevel = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/server/MinecraftServer")
                && mi.name.equals("getLevel")) {
                AbstractInsnNode next = nextReal(in);
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                    storeLevel = vi;
                    break;
                }
            }
        }
        if (storeLevel == null) throw new IllegalStateException("Missing getLevel store in MessageRequestOrder.onServerReceived");
        AbstractInsnNode afterStore = nextReal(storeLevel);
        if (afterStore instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3
            && nextReal(afterStore) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
            return;
        }
        // Emit explicit `if (remoteLevel == null) return;` with F_NEW frame
        LabelNode lvlOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lvlOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lvlOk);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[]{
                cn.name,
                "net/minecraft/server/MinecraftServer",
                "net/minecraft/server/level/ServerPlayer",
                "net/minecraft/server/level/ServerLevel"
            },
            0,
            new Object[]{}
        ));
        mn.instructions.insert(storeLevel, guard);
        changes.add("onServerReceived null-level guard");
    }

    // StorageRemoteItem.use: guard `level.getServer() == null` and `remoteLevel == null` -> fallback to super.use
    private static void patchStorageRemoteItem(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "use", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        if (mn == null) throw new IllegalStateException("Missing StorageRemoteItem.use");

        MethodInsnNode getServerCall = null;
        MethodInsnNode getLevelCall = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi) {
                if (mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("getServer")) {
                    getServerCall = mi;
                } else if (mi.owner.equals("net/minecraft/server/MinecraftServer") && mi.name.equals("getLevel")) {
                    getLevelCall = mi;
                }
            }
        }
        if (getServerCall == null || getLevelCall == null) {
            throw new IllegalStateException("Missing getServer/getLevel in StorageRemoteItem.use");
        }
        AbstractInsnNode storeLevel = nextReal(getLevelCall);
        if (!(storeLevel instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 6)) {
            throw new IllegalStateException("Expected ASTORE 6 after getLevel in StorageRemoteItem.use");
        }
        // Check idempotency
        AbstractInsnNode after = nextReal(storeLevel);
        if (after instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 6
            && nextReal(after) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
            return;
        }
        // Find the existing `aload_0; aload_1; aload_2; aload_3; invokespecial Item.use; areturn` label at the start
        LabelNode superUseLabel = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                AbstractInsnNode target = nextReal(ji.label);
                if (target instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                    superUseLabel = ji.label;
                    break;
                }
            }
        }
        if (superUseLabel == null) {
            throw new IllegalStateException("Could not find super.use fallback label in StorageRemoteItem.use");
        }
        // Guard right after ASTORE 6 for remoteLevel == null, AND guard getServer() == null before getLevel()
        InsnList srvGuard = new InsnList();
        LabelNode srvOk = new LabelNode();
        srvGuard.add(new InsnNode(Opcodes.DUP));
        srvGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, srvOk));
        srvGuard.add(new InsnNode(Opcodes.POP));
        srvGuard.add(new JumpInsnNode(Opcodes.GOTO, superUseLabel));
        srvGuard.add(srvOk);
        srvGuard.add(new FrameNode(
            Opcodes.F_NEW,
            6,
            new Object[]{
                cn.name,
                "net/minecraft/world/level/Level",
                "net/minecraft/world/entity/player/Player",
                "net/minecraft/world/InteractionHand",
                "net/minecraft/world/item/ItemStack",
                "com/klikli_dev/occultism/api/common/data/GlobalBlockPos"
            },
            1,
            new Object[]{"net/minecraft/server/MinecraftServer"}
        ));
        mn.instructions.insert(getServerCall, srvGuard);

        InsnList lvlGuard = new InsnList();
        lvlGuard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        lvlGuard.add(new JumpInsnNode(Opcodes.IFNULL, superUseLabel));
        mn.instructions.insert(storeLevel, lvlGuard);
        changes.add("use null-server & null-remoteLevel guards");
    }

    // PocketDimensionManager.maybeGeneratePocketRoom: guard `pocketLevel == null` -> return false
    private static void patchPocketDimensionManager(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "maybeGeneratePocketRoom", "(Lnet/minecraft/server/level/ServerPlayer;)Z");
        if (mn == null) throw new IllegalStateException("Missing PocketDimensionManager.maybeGeneratePocketRoom");

        VarInsnNode storeLevel = null;
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/server/MinecraftServer")
                && mi.name.equals("getLevel")) {
                AbstractInsnNode next = nextReal(in);
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                    storeLevel = vi;
                    break;
                }
            }
        }
        if (storeLevel == null) throw new IllegalStateException("Missing getLevel store in maybeGeneratePocketRoom");
        AbstractInsnNode after = nextReal(storeLevel);
        if (after instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4
            && nextReal(after) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
            return;
        }
        LabelNode ok = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(ok);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            5,
            new Object[]{
                cn.name,
                "net/minecraft/server/level/ServerPlayer",
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/core/BlockPos",
                "net/minecraft/server/level/ServerLevel"
            },
            0,
            new Object[]{}
        ));
        mn.instructions.insert(storeLevel, guard);
        changes.add("maybeGeneratePocketRoom null pocketLevel guard");
    }

    // CubeOfAnnihilation.tick()V: apply discarded `this.getDeltaMovement().multiply(0.5, 0.5, 0.5)` via setDeltaMovement
    private static void patchCubeOfAnnihilation(ClassNode cn, List<String> changes) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing CubeOfAnnihilation.tick");

        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/phys/Vec3")
                && mi.name.equals("multiply")
                && mi.desc.equals("(DDD)Lnet/minecraft/world/phys/Vec3;")) {
                AbstractInsnNode next = nextReal(mi);
                if (next != null && next.getOpcode() == Opcodes.POP) {
                    // Replace POP with `ALOAD 0; SWAP; INVOKEVIRTUAL setDeltaMovement(Vec3)V`
                    InsnList fix = new InsnList();
                    fix.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    fix.add(new InsnNode(Opcodes.SWAP));
                    fix.add(new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL,
                        cn.name,
                        "setDeltaMovement",
                        "(Lnet/minecraft/world/phys/Vec3;)V",
                        false
                    ));
                    mn.instructions.insert(mi, fix);
                    mn.instructions.remove(next);
                    changes.add("tick apply discarded Vec3.multiply via setDeltaMovement");
                    return;
                }
            }
        }
    }

    // MagicMapItem: wrap static CACHE in Collections.synchronizedMap and clear when size > 4096
    private static void patchMagicMapItem(ClassNode cn, List<String> changes) {
        String helperName = "oalgo$clearCacheIfOversized";
        String helperDesc = "()V";
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing MagicMapItem.<clinit>");
        if (!hasMethodCall(clinit, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;")) {
            for (AbstractInsnNode in : clinit.instructions) {
                if (in instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(cn.name)
                    && fi.name.equals("CACHE")) {
                    clinit.instructions.insertBefore(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "java/util/Collections",
                        "synchronizedMap",
                        "(Ljava/util/Map;)Ljava/util/Map;",
                        false
                    ));
                    changes.add("<clinit> wrap CACHE in synchronizedMap");
                    break;
                }
            }
        }

        if (!hasHelper) {
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode done = new LabelNode();
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, done));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CACHE", "Ljava/util/Map;"));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            helper.instructions.add(done);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
            helper.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(helper);

            MethodNode update = findMethod(
                cn,
                "update",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/level/saveddata/maps/MapItemSavedData;)V"
            );
            if (update == null) throw new IllegalStateException("Missing MagicMapItem.update");
            boolean hooked = false;
            for (AbstractInsnNode in : update.instructions) {
                if (in instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(cn.name)
                    && fi.name.equals("CACHE")) {
                    update.instructions.insertBefore(fi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false
                    ));
                    hooked = true;
                    break;
                }
            }
            if (!hooked) throw new IllegalStateException("Missing GETSTATIC CACHE in MagicMapItem.update");
            changes.add("update evict CACHE when size > 4096");
        }
    }
}
"""


def collect_target_jars(targets: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for t in targets:
        if t.is_file() and t.name in JAR_CLASSES:
            rp = t.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(rp)
        elif t.is_dir():
            for name in TARGET_JARS:
                cand = t / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(rp)
    return found


def run_patcher(targets: list[Path], apply: bool, asm_dir: str | None) -> int:
    jars = collect_target_jars(targets)
    if not jars:
        print("No matching target JARs found.", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
    javac_exe, java_exe = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="srvhh_06_magic_dims_") as td:
        tmp = Path(td)
        src_file = tmp / "Srvhh06MagicDimsAsmPatcher.java"
        src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8")

        comp = subprocess.run(
            [javac_exe, "-cp", cp, "-d", str(tmp), str(src_file)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print(f"javac failed:\n{comp.stderr}", file=sys.stderr)
            return 2

        run_cp = cp + os.pathsep + str(tmp)
        mode_flag = "--apply" if apply else "--check"
        any_pending = False

        for jar_path in jars:
            wanted = JAR_CLASSES[jar_path.name]
            work_dir = tmp / jar_path.stem
            work_dir.mkdir(parents=True, exist_ok=True)
            class_files: list[Path] = []
            orig_bytes: dict[str, bytes] = {}
            sig_entries: list[str] = []

            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for entry in names:
                    if is_signature_entry(entry):
                        sig_entries.append(entry)
                for entry in wanted:
                    if entry not in names:
                        print(f"[ERROR] {jar_path.name}: missing class {entry}", file=sys.stderr)
                        return 2
                    data = zf.read(entry)
                    orig_bytes[entry] = data
                    out_file = work_dir / entry.replace("/", "_")
                    out_file.write_bytes(data)
                    class_files.append(out_file)

            run = subprocess.run(
                [java_exe, "-Xverify:all", "-cp", run_cp, "Srvhh06MagicDimsAsmPatcher", mode_flag]
                + [str(cf) for cf in class_files],
                capture_output=True,
                text=True,
            )
            if run.stdout.strip():
                for line in run.stdout.strip().splitlines():
                    print(f"[{jar_path.name}] {line}")

            if run.returncode == 0:
                if apply:
                    replacements: dict[str, bytes] = {}
                    for entry, cf in zip(wanted, class_files):
                        new_data = cf.read_bytes()
                        if new_data != orig_bytes[entry]:
                            replacements[entry] = new_data
                    if replacements:
                        if sig_entries:
                            # Strip META-INF signatures atomically when modifying a signed JAR
                            tmp_jar = jar_path.with_name(jar_path.name + ".srvhh06.tmp")
                            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
                                tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
                            ) as zout:
                                for info in zin.infolist():
                                    if is_signature_entry(info.filename):
                                        continue
                                    data = replacements.get(info.filename)
                                    if data is None:
                                        data = zin.read(info.filename)
                                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                                    out_info.external_attr = info.external_attr
                                    out_info.internal_attr = info.internal_attr
                                    out_info.create_system = info.create_system
                                    out_info.comment = info.comment
                                    out_info.extra = info.extra
                                    out_info.compress_type = (
                                        zipfile.ZIP_STORED
                                        if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                                        else zipfile.ZIP_DEFLATED
                                    )
                                    zout.writestr(out_info, data)
                            os.replace(tmp_jar, jar_path)
                        else:
                            rewrite_jar_atomic(jar_path, replacements)
                        verify_zip_integrity(jar_path)
                        print(f"[APPLIED] {jar_path.name}: {len(replacements)} class(es) updated")
                    else:
                        print(f"[OK] {jar_path.name}: already patched")
                else:
                    print(f"[OK] {jar_path.name}: already patched")
            elif run.returncode == 10:
                any_pending = True
            else:
                print(
                    f"[ERROR] {jar_path.name}: patcher exited {run.returncode}\n{run.stderr}",
                    file=sys.stderr,
                )
                return 2

    return 1 if (not apply and any_pending) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="srvhh-a-6 Magic, Rituals & Custom Dimensions OW2 ASM 9.x patcher."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patches are applied.")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs.")
    parser.add_argument("targets", nargs="+", type=Path, help="Mods directory or target JAR path(s).")
    args = parser.parse_args(argv)
    return run_patcher(args.targets, apply=args.apply, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
