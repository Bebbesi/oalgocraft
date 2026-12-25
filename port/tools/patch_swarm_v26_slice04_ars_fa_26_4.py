#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 04 (MC 26.4).

Targets (canonical paths from client-v4-modlist.txt / server-v4-modlist.txt):
  1. merged-suites-v4/ArsNouveau-Suite-26.4.jar (19 classes, reuses OalgoArsMobAiHelper)
     - CatBehavior.sleepEvent: change early `return;` inside CAT_MAP loop (offline/non-player
       owner or 70% roll miss) to `continue;` so remaining cats still roll gifts and stale
       entries are still pruned.
     - MobJarTile.tick: replace `BlockPos == BlockPos` reference equality with Objects.equals.
     - AbstractPathJob.finalizePath: assign `pos = pos.offset(BLOCKPOS_DOWN)` when swimming
       instead of discarding the immutable BlockPos result.
     - WarpScrollData.addToTooltip: null-check Identifier.tryParse(dim) before dereferencing.
     - EffectBlink.warpEntity(Entity, WarpScrollData): guard null data / invalid scroll /
       non-ServerLevel entity.level before Optional.get() and ServerLevel cast.
     - StructureRitual.setup: guard missing template or empty palettes (mark setup done with
       empty lists so tick() finishes cleanly instead of throwing NPE/IOOBE).
     - StructureRitual.tick: null-check info.nbt() before writing LootTableSeed.
     - RitualWarp.tick: guard empty consumedItems list and null WarpScrollData.
     - DominionWand.inventoryTick: guard `entity instanceof ServerPlayer`, verify stored
       GlobalPos dimension matches serverLevel.dimension(), and use getLoadedBlockEntity.
     - AdvancedDominionWand.inventoryTick: use getLoadedBlockEntity on targetLevel.
     - PotionMelderTile.takeJarsValid: check level.isLoaded(pos) BEFORE getBlockEntity(pos).
     - EntityBookwyrm.getTile & EntityDrygmy.getHome: single getLoadedBlockEntity lookup.
     - EntityBookwyrm.tick & Whirlisprig.tick: use OalgoArsMobAiHelper.isMissingHomeTile so
       unloaded chunks neither force-load nor falsely kill the familiar.
     - EntityRitualProjectile.tick: skip lookup (without discarding) when tilePos is unloaded.
     - WixieCauldronTile.{findPotionStorage,findNeededPotion}: use getLoadedBlockEntity inside
       567-block betweenClosed scans.
     - FindNextItemGoal.{canUse,start,tick}, CompleteCraftingGoal.{canUse,tick},
       FindPotionGoal.{canUse,start,tick}, TransferGoal.tick: use getLoadedBlockEntity.

  2. merged-suites-v5/ForbiddenArcanus-Suite-26.4.jar (1 class + OalgoFaSlice04Helper)
     - QuantumInjectorBlockEntity:
       * lambda$serverTick$1: guard level.isLoaded(pos) before forge lookup.
       * lambda$serverTick$4: guard level.isLoaded(pos) and filter out empty jars.
       * serverTick: pick closest loaded non-empty jar via findLoadedNonEmptyJarPos so an
         empty jar neither starves other jars of the same type nor other essence types.
       * transferEssence: clamp transfer amount to forge remaining capacity so excess essence
         is not drained and discarded when the forge is nearly full; clear path if <= 0.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter(ClassWriter.COMPUTE_MAXS) with
explicit Opcodes.F_NEW frames, CheckClassAdapter, and BasicVerifier. Nested jarjar entries
keep ZIP_STORED compression.

Usage:
  python -B port/tools/patch_swarm_v26_slice04_ars_fa_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v26_slice04_ars_fa_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v26_slice04_ars_fa_26_4.py --self-test [jar]
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_ARS_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\ArsNouveau-Suite-26.4.jar")
DEFAULT_FA_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ForbiddenArcanus-Suite-26.4.jar")
FA_HELPER_ENTRY = "com/stal111/forbidden_arcanus/OalgoFaSlice04Helper.class"
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

FA_HELPER_JAVA = r"""
package com.stal111.forbidden_arcanus;

import com.stal111.forbidden_arcanus.common.block.entity.EssenceStorageBlockEntity;
import com.stal111.forbidden_arcanus.common.block.entity.EssenceUtremJarBlockEntity;
import com.stal111.forbidden_arcanus.common.block.entity.forge.HephaestusForgeBlockEntity;
import com.stal111.forbidden_arcanus.common.essence.EssenceType;
import com.stal111.forbidden_arcanus.common.essence.storage.EssenceStorage;
import com.stal111.forbidden_arcanus.core.init.ModBlockEntities;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.ai.village.poi.PoiManager;
import net.minecraft.world.entity.ai.village.poi.PoiType;
import net.minecraft.world.level.Level;

public final class OalgoFaSlice04Helper {
    private OalgoFaSlice04Helper() {}

    public static Optional<HephaestusForgeBlockEntity> getLoadedForge(ServerLevel level, BlockPos pos) {
        if (level == null || pos == null || !level.isLoaded(pos)) {
            return Optional.empty();
        }
        return level.getBlockEntity(pos, ModBlockEntities.HEPHAESTUS_FORGE.get());
    }

    public static Optional<EssenceUtremJarBlockEntity> getLoadedNonEmptyJar(Level level, BlockPos pos) {
        if (level == null || pos == null || !level.isLoaded(pos)) {
            return Optional.empty();
        }
        return level.getBlockEntity(pos, ModBlockEntities.ESSENCE_UTREM_JAR.get())
                .filter(jar -> !jar.getEssenceStorage().isEmpty());
    }

    public static Optional<BlockPos> findLoadedNonEmptyJarPos(
            PoiManager poiManager,
            Predicate<Holder<PoiType>> typePredicate,
            BlockPos origin,
            int radius,
            PoiManager.Occupancy occupancy,
            Level level
    ) {
        if (poiManager == null || level == null || origin == null) {
            return Optional.empty();
        }
        return poiManager.findClosest(
                typePredicate,
                pos -> getLoadedNonEmptyJar(level, pos).isPresent(),
                origin,
                radius,
                occupancy
        );
    }

    public static int computeClampedTransfer(
            HephaestusForgeBlockEntity forge,
            EssenceStorageBlockEntity jar,
            EssenceType type
    ) {
        if (forge == null || jar == null || type == null) {
            return 0;
        }
        EssenceStorage forgeStorage = forge.getEssence(type);
        EssenceStorage jarStorage = jar.getEssenceStorage();
        if (forgeStorage == null || jarStorage == null) {
            return 0;
        }
        int space = forgeStorage.limit() - forgeStorage.amount();
        if (space <= 0) {
            return 0;
        }
        int available = jarStorage.amount();
        if (available <= 0) {
            return 0;
        }
        return Math.min(5, Math.min(available, space));
    }
}
"""

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSlice04 implements Opcodes {
    static final String MARKER = "oalgo$slice04PatchedV1";

    static final String ARS_HELPER = "com/hollingsworth/arsnouveau/OalgoArsMobAiHelper";
    static final String FA_HELPER = "com/stal111/forbidden_arcanus/OalgoFaSlice04Helper";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String GLOBAL_POS = "net/minecraft/core/GlobalPos";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String GET_BE_DESC = "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;";
    static final String HELPER_GET_BE_DESC = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;";
    static final String HELPER_MISSING_HOME_DESC = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Ljava/lang/Class;)Z";

    static final String CAT_BEHAVIOR = "com/hollingsworth/arsnouveau/common/mob_jar/CatBehavior";
    static final String MOB_JAR_TILE = "com/hollingsworth/arsnouveau/common/block/tile/MobJarTile";
    static final String ABSTRACT_PATH_JOB = "com/hollingsworth/arsnouveau/common/entity/pathfinding/pathjobs/AbstractPathJob";
    static final String WARP_SCROLL_DATA = "com/hollingsworth/arsnouveau/common/items/data/WarpScrollData";
    static final String EFFECT_BLINK = "com/hollingsworth/arsnouveau/common/spell/effect/EffectBlink";
    static final String STRUCTURE_RITUAL = "com/hollingsworth/arsnouveau/api/ritual/StructureRitual";
    static final String RITUAL_WARP = "com/hollingsworth/arsnouveau/common/ritual/RitualWarp";
    static final String DOMINION_WAND = "com/hollingsworth/arsnouveau/common/items/DominionWand";
    static final String ADV_DOMINION_WAND = "com/github/jarva/arsadditions/common/item/AdvancedDominionWand";
    static final String POTION_MELDER = "com/hollingsworth/arsnouveau/common/block/tile/PotionMelderTile";
    static final String BOOKWYRM = "com/hollingsworth/arsnouveau/common/entity/EntityBookwyrm";
    static final String LECTERN_TILE = "com/hollingsworth/arsnouveau/common/block/tile/CraftingLecternTile";
    static final String DRYGMY = "com/hollingsworth/arsnouveau/common/entity/EntityDrygmy";
    static final String DRYGMY_TILE = "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile";
    static final String WHIRLI = "com/hollingsworth/arsnouveau/common/entity/Whirlisprig";
    static final String WHIRLI_TILE = "com/hollingsworth/arsnouveau/common/block/tile/WhirlisprigTile";
    static final String RITUAL_PROJ = "com/hollingsworth/arsnouveau/common/entity/EntityRitualProjectile";
    static final String WIXIE_CAULDRON = "com/hollingsworth/arsnouveau/common/block/tile/WixieCauldronTile";
    static final String FIND_NEXT_ITEM = "com/hollingsworth/arsnouveau/common/entity/goal/wixie/FindNextItemGoal";
    static final String COMPLETE_CRAFTING = "com/hollingsworth/arsnouveau/common/entity/goal/wixie/CompleteCraftingGoal";
    static final String FIND_POTION = "com/hollingsworth/arsnouveau/common/entity/goal/wixie/FindPotionGoal";
    static final String TRANSFER_GOAL = "com/hollingsworth/arsnouveau/common/entity/goal/bookwyrm/TransferGoal";

    static final String QUANTUM_INJECTOR = "com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity";

    static final String[] ARS_TARGETS = {
        CAT_BEHAVIOR,
        MOB_JAR_TILE,
        ABSTRACT_PATH_JOB,
        WARP_SCROLL_DATA,
        EFFECT_BLINK,
        STRUCTURE_RITUAL,
        RITUAL_WARP,
        DOMINION_WAND,
        ADV_DOMINION_WAND,
        POTION_MELDER,
        BOOKWYRM,
        DRYGMY,
        WHIRLI,
        RITUAL_PROJ,
        WIXIE_CAULDRON,
        FIND_NEXT_ITEM,
        COMPLETE_CRAFTING,
        FIND_POTION,
        TRANSFER_GOAL,
    };

    static final String[] FA_TARGETS = {QUANTUM_INJECTOR};

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String family = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        boolean checkOnly = mode.equals("check");

        String[] targets = switch (family) {
            case "ars" -> ARS_TARGETS;
            case "fa" -> FA_TARGETS;
            default -> throw new IllegalArgumentException("Unknown family: " + family);
        };

        int pending = 0;
        int already = 0;
        for (String cls : targets) {
            Path inFile = inDir.resolve(cls + ".class");
            byte[] orig = Files.readAllBytes(inFile);
            ClassNode cn = readClass(orig);
            int st = patchClass(cn, cls, checkOnly);
            if (st == 0) {
                already++;
            } else {
                pending++;
                if (!checkOnly) {
                    byte[] out = writeAndVerify(cn);
                    Path outFile = outDir.resolve(cls + ".class");
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, out);
                }
            }
        }
        System.out.println((checkOnly ? "CHECK " : "APPLY ") + family + " pending=" + pending + " already=" + already);
        if (checkOnly && pending > 0) {
            System.exit(1);
        }
    }

    static int patchClass(ClassNode cn, String cls, boolean checkOnly) {
        if (hasMarker(cn)) {
            return 0;
        }
        if (checkOnly) {
            return 1;
        }
        switch (cls) {
            case CAT_BEHAVIOR -> patchCatBehavior(cn);
            case MOB_JAR_TILE -> patchMobJarTile(cn);
            case ABSTRACT_PATH_JOB -> patchAbstractPathJob(cn);
            case WARP_SCROLL_DATA -> patchWarpScrollData(cn);
            case EFFECT_BLINK -> patchEffectBlink(cn);
            case STRUCTURE_RITUAL -> patchStructureRitual(cn);
            case RITUAL_WARP -> patchRitualWarp(cn);
            case DOMINION_WAND -> patchDominionWand(cn);
            case ADV_DOMINION_WAND -> replaceGetBeInMethod(cn, "inventoryTick",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V", 1);
            case POTION_MELDER -> patchPotionMelder(cn);
            case BOOKWYRM -> patchBookwyrm(cn);
            case DRYGMY -> patchDrygmy(cn);
            case WHIRLI -> patchWhirlisprig(cn);
            case RITUAL_PROJ -> patchRitualProjectile(cn);
            case WIXIE_CAULDRON -> {
                replaceGetBeInMethod(cn, "findPotionStorage",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/alchemy/PotionContents;)Lnet/minecraft/core/BlockPos;", 1);
                replaceGetBeInMethod(cn, "findNeededPotion",
                    "(Lnet/minecraft/world/item/alchemy/PotionContents;ILnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/BlockPos;", 1);
            }
            case FIND_NEXT_ITEM -> {
                replaceGetBeInMethod(cn, "canUse", "()Z", 1);
                replaceGetBeInMethod(cn, "start", "()V", 2);
                replaceGetBeInMethod(cn, "tick", "()V", 2);
            }
            case COMPLETE_CRAFTING -> {
                replaceGetBeInMethod(cn, "canUse", "()Z", 1);
                replaceGetBeInMethod(cn, "tick", "()V", 1);
            }
            case FIND_POTION -> {
                replaceGetBeInMethod(cn, "canUse", "()Z", 1);
                replaceGetBeInMethod(cn, "start", "()V", 1);
                replaceGetBeInMethod(cn, "tick", "()V", 2);
            }
            case TRANSFER_GOAL -> replaceGetBeInMethod(cn, "tick", "()V", 2);
            case QUANTUM_INJECTOR -> patchQuantumInjector(cn);
            default -> throw new IllegalStateException("Unhandled class: " + cls);
        }
        addMarker(cn);
        return 1;
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER.equals(fn.name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, Integer.valueOf(1)));
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void req(boolean cond, String msg) {
        if (!cond) throw new IllegalStateException(msg);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static void replaceGetBeInMethod(ClassNode cn, String name, String desc, int expected) {
        MethodNode mn = reqMethod(cn, name, desc);
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && (LEVEL.equals(mi.owner) || SERVER_LEVEL.equals(mi.owner))
                    && "getBlockEntity".equals(mi.name)
                    && GET_BE_DESC.equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = ARS_HELPER;
                mi.name = "getLoadedBlockEntity";
                mi.desc = HELPER_GET_BE_DESC;
                mi.itf = false;
                count++;
            }
        }
        req(count == expected, cn.name + "." + name + " getBlockEntity count=" + count + " expected=" + expected);
    }

    static void patchCatBehavior(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "sleepEvent", "(Lnet/neoforged/neoforge/event/level/SleepFinishedTimeEvent;)V");
        LabelNode loopHeader = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "java/util/Iterator".equals(mi.owner)
                    && "hasNext".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(n);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 5) {
                    AbstractInsnNode lbl = prev.getPrevious();
                    while (lbl != null && !(lbl instanceof LabelNode)) {
                        lbl = lbl.getPrevious();
                    }
                    if (lbl instanceof LabelNode ln) {
                        loopHeader = ln;
                        break;
                    }
                }
            }
        }
        req(loopHeader != null, "CatBehavior.sleepEvent loop header label not found");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Float f && Math.abs(f - 0.7f) < 1e-6f) {
                AbstractInsnNode cmp = nextReal(ldc);
                AbstractInsnNode branch = nextReal(cmp);
                AbstractInsnNode ret = nextReal(branch);
                req(cmp != null && cmp.getOpcode() == FCMPL
                    && branch instanceof JumpInsnNode && branch.getOpcode() == IFLE
                    && ret != null && ret.getOpcode() == RETURN,
                    "CatBehavior.sleepEvent unexpected 0.7f guard sequence");
                mn.instructions.set(ret, new JumpInsnNode(GOTO, loopHeader));
                patched++;
            }
        }
        req(patched == 1, "CatBehavior.sleepEvent patched=" + patched);
    }

    static void patchMobJarTile(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPNE) {
                AbstractInsnNode p1 = prevReal(n);
                if (p1 instanceof MethodInsnNode mi
                        && "net/minecraft/world/phys/BlockHitResult".equals(mi.owner)
                        && "getBlockPos".equals(mi.name)
                        && "()Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                    rep.add(new JumpInsnNode(IFEQ, ji.label));
                    mn.instructions.insertBefore(ji, rep);
                    mn.instructions.remove(ji);
                    patched++;
                    break;
                }
            }
        }
        req(patched == 1, "MobJarTile.tick BlockPos == patch count=" + patched);
    }

    static void patchAbstractPathJob(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "finalizePath", "(Lcom/hollingsworth/arsnouveau/common/entity/pathfinding/ModNode;)Lnet/minecraft/world/level/pathfinder/Path;");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && BLOCK_POS.equals(mi.owner)
                    && "offset".equals(mi.name)
                    && "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(n);
                AbstractInsnNode next = nextReal(n);
                if (prev instanceof FieldInsnNode fi
                        && fi.getOpcode() == GETSTATIC
                        && "BLOCKPOS_DOWN".equals(fi.name)
                        && next != null && next.getOpcode() == POP) {
                    AbstractInsnNode targetVar = prevReal(prev);
                    req(targetVar instanceof VarInsnNode vi && vi.getOpcode() == ALOAD,
                        "AbstractPathJob.finalizePath expected ALOAD pos before BLOCKPOS_DOWN");
                    int posSlot = ((VarInsnNode) targetVar).var;
                    mn.instructions.set(next, new VarInsnNode(ASTORE, posSlot));
                    patched++;
                }
            }
        }
        req(patched == 1, "AbstractPathJob.finalizePath patched=" + patched);
    }

    static void patchWarpScrollData(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "addToTooltip",
            "(Lnet/minecraft/world/item/Item$TooltipContext;Ljava/util/function/Consumer;Lnet/minecraft/world/item/TooltipFlag;Lnet/minecraft/core/component/DataComponentGetter;)V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/resources/Identifier".equals(mi.owner)
                    && "tryParse".equals(mi.name)
                    && "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;".equals(mi.desc)) {
                // Find enclosing `if (dim != null)` branch target before tryParse
                LabelNode skipLabel = null;
                for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                    if (b instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                        skipLabel = ji.label;
                        break;
                    }
                }
                AbstractInsnNode store = nextReal(n);
                req(skipLabel != null && store instanceof VarInsnNode vi && vi.getOpcode() == ASTORE,
                    "WarpScrollData.addToTooltip unexpected tryParse sequence");
                int idSlot = ((VarInsnNode) store).var;
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(ALOAD, idSlot));
                guard.add(new JumpInsnNode(IFNULL, skipLabel));
                mn.instructions.insert(store, guard);
                patched++;
                break;
            }
        }
        req(patched == 1, "WarpScrollData.addToTooltip patched=" + patched);
    }

    static void patchEffectBlink(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "warpEntity",
            "(Lnet/minecraft/world/entity/Entity;Lcom/hollingsworth/arsnouveau/common/items/data/WarpScrollData;)V");
        AbstractInsnNode first = nextReal(mn.instructions.getFirst() instanceof LabelNode ? mn.instructions.getFirst() : null);
        if (first == null) first = mn.instructions.getFirst();
        while (first instanceof LabelNode || first instanceof LineNumberNode || first instanceof FrameNode) {
            first = first.getNext();
        }
        LabelNode retLabel = new LabelNode();
        LabelNode contLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new JumpInsnNode(IFNULL, retLabel));
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new JumpInsnNode(IFNULL, retLabel));
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, WARP_SCROLL_DATA, "isValid", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, retLabel));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/Entity", "level", "Lnet/minecraft/world/level/Level;"));
        guard.add(new TypeInsnNode(INSTANCEOF, SERVER_LEVEL));
        guard.add(new JumpInsnNode(IFNE, contLabel));
        guard.add(retLabel);
        guard.add(new FrameNode(F_NEW, 2, new Object[]{"net/minecraft/world/entity/Entity", WARP_SCROLL_DATA}, 0, new Object[]{}));
        guard.add(new InsnNode(RETURN));
        guard.add(contLabel);
        guard.add(new FrameNode(F_NEW, 2, new Object[]{"net/minecraft/world/entity/Entity", WARP_SCROLL_DATA}, 0, new Object[]{}));
        mn.instructions.insertBefore(first, guard);
    }

    static void patchStructureRitual(ClassNode cn) {
        // 1. setup(): guard null template or empty palettes
        MethodNode setup = reqMethod(cn, "setup", "()V");
        int sPatched = 0;
        for (AbstractInsnNode n = setup.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETFIELD
                    && "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate".equals(fi.owner)
                    && "palettes".equals(fi.name)) {
                AbstractInsnNode aloadTpl = prevReal(fi);
                req(aloadTpl instanceof VarInsnNode vi && vi.getOpcode() == ALOAD,
                    "StructureRitual.setup expected ALOAD template before palettes");
                int tplSlot = ((VarInsnNode) aloadTpl).var;
                LabelNode missing = new LabelNode();
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(ALOAD, tplSlot));
                guard.add(new JumpInsnNode(IFNULL, missing));
                guard.add(new VarInsnNode(ALOAD, tplSlot));
                guard.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate", "palettes", "Ljava/util/List;"));
                guard.add(new JumpInsnNode(IFNULL, missing));
                guard.add(new VarInsnNode(ALOAD, tplSlot));
                guard.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate", "palettes", "Ljava/util/List;"));
                guard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(IFEQ, ok));
                guard.add(missing);
                guard.add(new FrameNode(F_NEW, 3, new Object[]{
                    STRUCTURE_RITUAL,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplateManager",
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate"
                }, 0, new Object[]{}));
                guard.add(new VarInsnNode(ALOAD, 0));
                guard.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                guard.add(new InsnNode(DUP));
                guard.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                guard.add(new FieldInsnNode(PUTFIELD, STRUCTURE_RITUAL, "blocks", "Ljava/util/List;"));
                guard.add(new VarInsnNode(ALOAD, 0));
                guard.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                guard.add(new InsnNode(DUP));
                guard.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                guard.add(new FieldInsnNode(PUTFIELD, STRUCTURE_RITUAL, "entityInfoList", "Ljava/util/List;"));
                guard.add(new VarInsnNode(ALOAD, 0));
                guard.add(new InsnNode(ICONST_1));
                guard.add(new FieldInsnNode(PUTFIELD, STRUCTURE_RITUAL, "hasDoneSetup", "Z"));
                guard.add(new InsnNode(RETURN));
                guard.add(ok);
                guard.add(new FrameNode(F_NEW, 3, new Object[]{
                    STRUCTURE_RITUAL,
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplateManager",
                    "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate"
                }, 0, new Object[]{}));
                setup.instructions.insertBefore(aloadTpl, guard);
                sPatched++;
                break;
            }
        }
        req(sPatched == 1, "StructureRitual.setup patched=" + sPatched);

        // 2. tick(): guard info.nbt() != null BEFORE putLong("LootTableSeed", ...)
        MethodNode tick = reqMethod(cn, "tick", "()V");
        int tPatched = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "LootTableSeed".equals(ldc.cst)) {
                AbstractInsnNode callNbt = prevReal(ldc);
                AbstractInsnNode aloadInfo = prevReal(callNbt);
                // Find the skip label used right after putLong: `if (info.nbt() != null) ... else goto skip`
                LabelNode skipLabel = null;
                for (AbstractInsnNode f = nextReal(ldc); f != null; f = nextReal(f)) {
                    if (f instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                        skipLabel = ji.label;
                        break;
                    }
                }
                req(callNbt instanceof MethodInsnNode && "nbt".equals(((MethodInsnNode) callNbt).name)
                    && aloadInfo instanceof VarInsnNode vi && vi.getOpcode() == ALOAD
                    && skipLabel != null,
                    "StructureRitual.tick unexpected LootTableSeed sequence");
                MethodInsnNode nbtMi = (MethodInsnNode) callNbt;
                int infoSlot = ((VarInsnNode) aloadInfo).var;
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(ALOAD, infoSlot));
                guard.add(new MethodInsnNode(INVOKEVIRTUAL, nbtMi.owner, "nbt", nbtMi.desc, false));
                guard.add(new JumpInsnNode(IFNULL, skipLabel));
                tick.instructions.insertBefore(aloadInfo, guard);
                tPatched++;
                break;
            }
        }
        req(tPatched == 1, "StructureRitual.tick patched=" + tPatched);
    }

    static void patchRitualWarp(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "getConsumedItems".equals(mi.name)
                    && "()Ljava/util/List;".equals(mi.desc)) {
                AbstractInsnNode aloadThis = prevReal(mi);
                AbstractInsnNode iconst0 = nextReal(mi);
                AbstractInsnNode listGet = nextReal(iconst0);
                AbstractInsnNode castStack = nextReal(listGet);
                AbstractInsnNode storeStack = nextReal(castStack);
                // Locate setFinished() label near end of tick()
                LabelNode finishLabel = null;
                for (AbstractInsnNode f = storeStack; f != null; f = f.getNext()) {
                    if (f instanceof MethodInsnNode fmi && "setFinished".equals(fmi.name)) {
                        AbstractInsnNode p = f.getPrevious();
                        while (p != null && !(p instanceof LabelNode)) {
                            p = p.getPrevious();
                        }
                        if (p instanceof LabelNode ln) finishLabel = ln;
                        break;
                    }
                }
                req(aloadThis instanceof VarInsnNode && iconst0 != null && iconst0.getOpcode() == ICONST_0
                    && listGet instanceof MethodInsnNode && "get".equals(((MethodInsnNode) listGet).name)
                    && storeStack instanceof VarInsnNode && finishLabel != null,
                    "RitualWarp.tick unexpected getConsumedItems sequence");
                int stackSlot = ((VarInsnNode) storeStack).var;
                // Find `data.pos().orElse(null)` right after
                MethodInsnNode posCall = null;
                for (AbstractInsnNode f = nextReal(storeStack); f != null; f = nextReal(f)) {
                    if (f instanceof MethodInsnNode fmi && WARP_SCROLL_DATA.equals(fmi.owner) && "pos".equals(fmi.name)) {
                        posCall = fmi;
                        break;
                    }
                }
                req(posCall != null, "RitualWarp.tick missing WarpScrollData.pos()");
                AbstractInsnNode aloadData = prevReal(posCall);
                AbstractInsnNode aconstNull = nextReal(posCall);
                AbstractInsnNode orElse = nextReal(aconstNull);
                AbstractInsnNode castPos = nextReal(orElse);
                AbstractInsnNode storePos = nextReal(castPos);
                req(aloadData instanceof VarInsnNode && storePos instanceof VarInsnNode,
                    "RitualWarp.tick unexpected WarpScrollData.pos().orElse sequence");
                int dataSlot = ((VarInsnNode) aloadData).var;
                int posSlot = ((VarInsnNode) storePos).var;

                // 1. Guard empty consumedItems list -> finish
                LabelNode hasItems = new LabelNode();
                InsnList emptyGuard = new InsnList();
                emptyGuard.add(new VarInsnNode(ALOAD, 0));
                emptyGuard.add(new MethodInsnNode(INVOKEVIRTUAL, mi.owner, "getConsumedItems", "()Ljava/util/List;", false));
                emptyGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                emptyGuard.add(new JumpInsnNode(IFEQ, hasItems));
                emptyGuard.add(new VarInsnNode(ALOAD, 0));
                emptyGuard.add(new MethodInsnNode(INVOKEVIRTUAL, RITUAL_WARP, "setFinished", "()V", false));
                emptyGuard.add(new InsnNode(RETURN));
                emptyGuard.add(hasItems);
                emptyGuard.add(new FrameNode(F_NEW, 3, new Object[]{
                    RITUAL_WARP, LEVEL, "java/util/List"
                }, 0, new Object[]{}));
                mn.instructions.insertBefore(aloadThis, emptyGuard);

                // 2. Guard null data or null data.pos()
                LabelNode nullPos = new LabelNode();
                LabelNode afterPos = new LabelNode();
                InsnList dataGuard = new InsnList();
                dataGuard.add(new VarInsnNode(ALOAD, dataSlot));
                dataGuard.add(new JumpInsnNode(IFNULL, nullPos));
                dataGuard.add(new VarInsnNode(ALOAD, dataSlot));
                dataGuard.add(new MethodInsnNode(INVOKEVIRTUAL, WARP_SCROLL_DATA, "pos", "()Ljava/util/Optional;", false));
                dataGuard.add(new JumpInsnNode(IFNULL, nullPos));
                mn.instructions.insertBefore(aloadData, dataGuard);

                InsnList after = new InsnList();
                after.add(new JumpInsnNode(GOTO, afterPos));
                after.add(nullPos);
                after.add(new FrameNode(F_NEW, 5, new Object[]{
                    RITUAL_WARP, LEVEL, "java/util/List", "net/minecraft/world/item/ItemStack", WARP_SCROLL_DATA
                }, 0, new Object[]{}));
                after.add(new InsnNode(ACONST_NULL));
                after.add(new VarInsnNode(ASTORE, posSlot));
                after.add(afterPos);
                after.add(new FrameNode(F_NEW, 6, new Object[]{
                    RITUAL_WARP, LEVEL, "java/util/List", "net/minecraft/world/item/ItemStack", WARP_SCROLL_DATA, BLOCK_POS
                }, 0, new Object[]{}));
                mn.instructions.insert(storePos, after);
                patched++;
                break;
            }
        }
        req(patched == 1, "RitualWarp.tick patched=" + patched);
    }

    static void patchDominionWand(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "inventoryTick",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        // 1. Insert `if (!(entity instanceof ServerPlayer)) return;` right before loading DOMINION_WAND component
        int pGuard = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && "DOMINION_WAND".equals(fi.name)) {
                AbstractInsnNode aloadStack = prevReal(fi);
                req(aloadStack instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 1,
                    "DominionWand.inventoryTick expected ALOAD 1 before DOMINION_WAND");
                LabelNode okPlayer = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(ALOAD, 3));
                guard.add(new TypeInsnNode(INSTANCEOF, SERVER_PLAYER));
                guard.add(new JumpInsnNode(IFNE, okPlayer));
                guard.add(new InsnNode(RETURN));
                guard.add(okPlayer);
                guard.add(new FrameNode(F_NEW, 5, new Object[]{
                    DOMINION_WAND,
                    "net/minecraft/world/item/ItemStack",
                    SERVER_LEVEL,
                    "net/minecraft/world/entity/Entity",
                    "net/minecraft/world/entity/EquipmentSlot"
                }, 0, new Object[]{}));
                mn.instructions.insertBefore(aloadStack, guard);
                pGuard++;
                break;
            }
        }
        req(pGuard == 1, "DominionWand.inventoryTick ServerPlayer guard=" + pGuard);

        // 2. Replace `serverLevel.getBlockEntity(data.storedPos().get().pos())` with dim check + getLoadedBlockEntity
        int pBe = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && SERVER_LEVEL.equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)
                    && GET_BE_DESC.equals(mi.desc)) {
                AbstractInsnNode gpPos = prevReal(mi);
                AbstractInsnNode castGp = prevReal(gpPos);
                AbstractInsnNode optGet = prevReal(castGp);
                AbstractInsnNode storedPos = prevReal(optGet);
                AbstractInsnNode aloadData = prevReal(storedPos);
                AbstractInsnNode aloadLevel = prevReal(aloadData);
                AbstractInsnNode storeBe = nextReal(mi);
                req(gpPos instanceof MethodInsnNode && "pos".equals(((MethodInsnNode) gpPos).name)
                    && aloadLevel instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 2
                    && storeBe instanceof VarInsnNode,
                    "DominionWand.inventoryTick unexpected getBlockEntity sequence");
                int beSlot = ((VarInsnNode) storeBe).var;
                int gpSlot = mn.maxLocals;
                mn.maxLocals = Math.max(mn.maxLocals, gpSlot + 1);
                // Find existing return label after `if (be instanceof IWandable)`
                LabelNode wrongDim = new LabelNode();
                LabelNode afterBe = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(ALOAD, 5));
                rep.add(new MethodInsnNode(INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/common/items/data/DominionWandData", "storedPos", "()Ljava/util/Optional;", false));
                rep.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
                rep.add(new TypeInsnNode(CHECKCAST, GLOBAL_POS));
                rep.add(new VarInsnNode(ASTORE, gpSlot));
                rep.add(new VarInsnNode(ALOAD, gpSlot));
                rep.add(new MethodInsnNode(INVOKEVIRTUAL, GLOBAL_POS, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                rep.add(new VarInsnNode(ALOAD, 2));
                rep.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_LEVEL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                rep.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "equals", "(Ljava/lang/Object;)Z", false));
                rep.add(new JumpInsnNode(IFEQ, wrongDim));
                rep.add(new VarInsnNode(ALOAD, 2));
                rep.add(new VarInsnNode(ALOAD, gpSlot));
                rep.add(new MethodInsnNode(INVOKEVIRTUAL, GLOBAL_POS, "pos", "()Lnet/minecraft/core/BlockPos;", false));
                rep.add(new MethodInsnNode(INVOKESTATIC, ARS_HELPER, "getLoadedBlockEntity", HELPER_GET_BE_DESC, false));
                rep.add(new VarInsnNode(ASTORE, beSlot));
                rep.add(new JumpInsnNode(GOTO, afterBe));
                rep.add(wrongDim);
                rep.add(new FrameNode(F_NEW, gpSlot + 1, new Object[]{
                    DOMINION_WAND,
                    "net/minecraft/world/item/ItemStack",
                    SERVER_LEVEL,
                    "net/minecraft/world/entity/Entity",
                    "net/minecraft/world/entity/EquipmentSlot",
                    "com/hollingsworth/arsnouveau/common/items/data/DominionWandData",
                    TOP, TOP, GLOBAL_POS
                }, 0, new Object[]{}));
                rep.add(new InsnNode(ACONST_NULL));
                rep.add(new VarInsnNode(ASTORE, beSlot));
                rep.add(afterBe);
                rep.add(new FrameNode(F_NEW, gpSlot + 1, new Object[]{
                    DOMINION_WAND,
                    "net/minecraft/world/item/ItemStack",
                    SERVER_LEVEL,
                    "net/minecraft/world/entity/Entity",
                    "net/minecraft/world/entity/EquipmentSlot",
                    "com/hollingsworth/arsnouveau/common/items/data/DominionWandData",
                    TOP, BLOCK_ENTITY, GLOBAL_POS
                }, 0, new Object[]{}));
                mn.instructions.insertBefore(aloadLevel, rep);
                // Remove original aloadLevel..storeBe
                AbstractInsnNode cur = aloadLevel;
                while (cur != storeBe) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                mn.instructions.remove(storeBe);
                pBe++;
                break;
            }
        }
        req(pBe == 1, "DominionWand.inventoryTick getBlockEntity patch=" + pBe);
    }

    static void patchPotionMelder(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "takeJarsValid", "()Z");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && LEVEL.equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)
                    && GET_BE_DESC.equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = ARS_HELPER;
                mi.name = "getLoadedBlockEntity";
                mi.desc = HELPER_GET_BE_DESC;
                mi.itf = false;
                patched++;
            }
        }
        req(patched == 1, "PotionMelderTile.takeJarsValid patched=" + patched);
    }

    static void patchBookwyrm(ClassNode cn) {
        // getTile(): single getLoadedBlockEntity lookup
        MethodNode getTile = reqMethod(cn, "getTile", "()L" + LECTERN_TILE + ";");
        InsnList body = new InsnList();
        LabelNode retNull = new LabelNode();
        body.add(new VarInsnNode(ALOAD, 0));
        body.add(new FieldInsnNode(GETFIELD, BOOKWYRM, "level", "Lnet/minecraft/world/level/Level;"));
        body.add(new VarInsnNode(ALOAD, 0));
        body.add(new FieldInsnNode(GETFIELD, BOOKWYRM, "lecternPos", "Lnet/minecraft/core/BlockPos;"));
        body.add(new MethodInsnNode(INVOKESTATIC, ARS_HELPER, "getLoadedBlockEntity", HELPER_GET_BE_DESC, false));
        body.add(new VarInsnNode(ASTORE, 1));
        body.add(new VarInsnNode(ALOAD, 1));
        body.add(new TypeInsnNode(INSTANCEOF, LECTERN_TILE));
        body.add(new JumpInsnNode(IFEQ, retNull));
        body.add(new VarInsnNode(ALOAD, 1));
        body.add(new TypeInsnNode(CHECKCAST, LECTERN_TILE));
        body.add(new InsnNode(ARETURN));
        body.add(retNull);
        body.add(new FrameNode(F_NEW, 2, new Object[]{BOOKWYRM, BLOCK_ENTITY}, 0, new Object[]{}));
        body.add(new InsnNode(ACONST_NULL));
        body.add(new InsnNode(ARETURN));
        getTile.instructions.clear();
        getTile.tryCatchBlocks.clear();
        getTile.localVariables = null;
        getTile.instructions.add(body);

        // tick(): replace getBlockEntity instanceof CraftingLecternTile with isMissingHomeTile
        replaceHomeCheckInTick(cn, BOOKWYRM, "lecternPos", LECTERN_TILE);
    }

    static void patchDrygmy(ClassNode cn) {
        MethodNode getHome = reqMethod(cn, "getHome", "()L" + DRYGMY_TILE + ";");
        InsnList body = new InsnList();
        LabelNode retNull = new LabelNode();
        body.add(new VarInsnNode(ALOAD, 0));
        body.add(new FieldInsnNode(GETFIELD, DRYGMY, "level", "Lnet/minecraft/world/level/Level;"));
        body.add(new VarInsnNode(ALOAD, 0));
        body.add(new FieldInsnNode(GETFIELD, DRYGMY, "homePos", "Lnet/minecraft/core/BlockPos;"));
        body.add(new MethodInsnNode(INVOKESTATIC, ARS_HELPER, "getLoadedBlockEntity", HELPER_GET_BE_DESC, false));
        body.add(new VarInsnNode(ASTORE, 1));
        body.add(new VarInsnNode(ALOAD, 1));
        body.add(new TypeInsnNode(INSTANCEOF, DRYGMY_TILE));
        body.add(new JumpInsnNode(IFEQ, retNull));
        body.add(new VarInsnNode(ALOAD, 1));
        body.add(new TypeInsnNode(CHECKCAST, DRYGMY_TILE));
        body.add(new InsnNode(ARETURN));
        body.add(retNull);
        body.add(new FrameNode(F_NEW, 2, new Object[]{DRYGMY, BLOCK_ENTITY}, 0, new Object[]{}));
        body.add(new InsnNode(ACONST_NULL));
        body.add(new InsnNode(ARETURN));
        getHome.instructions.clear();
        getHome.tryCatchBlocks.clear();
        getHome.localVariables = null;
        getHome.instructions.add(body);
    }

    static void patchWhirlisprig(ClassNode cn) {
        replaceHomeCheckInTick(cn, WHIRLI, "flowerPos", WHIRLI_TILE);
    }

    static void replaceHomeCheckInTick(ClassNode cn, String owner, String posField, String tileClass) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && LEVEL.equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)
                    && GET_BE_DESC.equals(mi.desc)) {
                AbstractInsnNode instOf = nextReal(mi);
                AbstractInsnNode branch = nextReal(instOf);
                AbstractInsnNode getPos = prevReal(mi);
                if (getPos instanceof FieldInsnNode fi && posField.equals(fi.name)
                        && instOf instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && tileClass.equals(ti.desc)
                        && branch instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    InsnList rep = new InsnList();
                    rep.add(new LdcInsnNode(Type.getObjectType(tileClass)));
                    rep.add(new MethodInsnNode(INVOKESTATIC, ARS_HELPER, "isMissingHomeTile", HELPER_MISSING_HOME_DESC, false));
                    rep.add(new JumpInsnNode(IFEQ, ji.label));
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(instOf);
                    mn.instructions.remove(branch);
                    patched++;
                    break;
                }
            }
        }
        req(patched == 1, owner + ".tick home check patched=" + patched);
    }

    static void patchRitualProjectile(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", "()V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && LEVEL.equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)
                    && GET_BE_DESC.equals(mi.desc)) {
                AbstractInsnNode getPos = prevReal(mi);
                AbstractInsnNode aloadPosThis = prevReal(getPos);
                AbstractInsnNode getLvl = prevReal(aloadPosThis);
                AbstractInsnNode aloadLvlThis = prevReal(getLvl);
                req(getPos instanceof FieldInsnNode fi && "tilePos".equals(fi.name)
                    && aloadLvlThis instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0,
                    "EntityRitualProjectile.tick unexpected getBlockEntity sequence");
                LabelNode loaded = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(ALOAD, 0));
                guard.add(new MethodInsnNode(INVOKEVIRTUAL, RITUAL_PROJ, "level", "()Lnet/minecraft/world/level/Level;", false));
                guard.add(new VarInsnNode(ALOAD, 0));
                guard.add(new FieldInsnNode(GETFIELD, RITUAL_PROJ, "tilePos", "Lnet/minecraft/core/BlockPos;"));
                guard.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                guard.add(new JumpInsnNode(IFNE, loaded));
                guard.add(new InsnNode(RETURN));
                guard.add(loaded);
                guard.add(new FrameNode(F_NEW, 1, new Object[]{RITUAL_PROJ}, 0, new Object[]{}));
                mn.instructions.insertBefore(aloadLvlThis, guard);
                patched++;
                break;
            }
        }
        req(patched == 1, "EntityRitualProjectile.tick patched=" + patched);
    }

    static void patchQuantumInjector(ClassNode cn) {
        // 1. lambda$serverTick$1(ServerLevel, BlockPos) -> OalgoFaSlice04Helper.getLoadedForge
        MethodNode l1 = reqMethod(cn, "lambda$serverTick$1", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Ljava/util/Optional;");
        InsnList l1Body = new InsnList();
        l1Body.add(new VarInsnNode(ALOAD, 0));
        l1Body.add(new VarInsnNode(ALOAD, 1));
        l1Body.add(new MethodInsnNode(INVOKESTATIC, FA_HELPER, "getLoadedForge",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Ljava/util/Optional;", false));
        l1Body.add(new InsnNode(ARETURN));
        l1.instructions.clear();
        l1.tryCatchBlocks.clear();
        l1.localVariables = null;
        l1.instructions.add(l1Body);

        // 2. lambda$serverTick$4(Level, BlockPos) -> OalgoFaSlice04Helper.getLoadedNonEmptyJar
        MethodNode l4 = reqMethod(cn, "lambda$serverTick$4", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Ljava/util/Optional;");
        InsnList l4Body = new InsnList();
        l4Body.add(new VarInsnNode(ALOAD, 0));
        l4Body.add(new VarInsnNode(ALOAD, 1));
        l4Body.add(new MethodInsnNode(INVOKESTATIC, FA_HELPER, "getLoadedNonEmptyJar",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Ljava/util/Optional;", false));
        l4Body.add(new InsnNode(ARETURN));
        l4.instructions.clear();
        l4.tryCatchBlocks.clear();
        l4.localVariables = null;
        l4.instructions.add(l4Body);

        // 3. serverTick: jar lookup (radius 8) uses OalgoFaSlice04Helper.findLoadedNonEmptyJarPos
        MethodNode st = reqMethod(cn, "serverTick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + QUANTUM_INJECTOR + ";)V");
        int sPatched = 0;
        for (AbstractInsnNode n = st.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "net/minecraft/world/entity/ai/village/poi/PoiManager".equals(mi.owner)
                    && "findClosest".equals(mi.name)
                    && "(Ljava/util/function/Predicate;Lnet/minecraft/core/BlockPos;ILnet/minecraft/world/entity/ai/village/poi/PoiManager$Occupancy;)Ljava/util/Optional;".equals(mi.desc)) {
                AbstractInsnNode occ = prevReal(mi);
                AbstractInsnNode rad = prevReal(occ);
                if (rad instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 8) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new MethodInsnNode(INVOKESTATIC, FA_HELPER, "findLoadedNonEmptyJarPos",
                        "(Lnet/minecraft/world/entity/ai/village/poi/PoiManager;Ljava/util/function/Predicate;Lnet/minecraft/core/BlockPos;ILnet/minecraft/world/entity/ai/village/poi/PoiManager$Occupancy;Lnet/minecraft/world/level/Level;)Ljava/util/Optional;",
                        false));
                    st.instructions.insertBefore(mi, rep);
                    st.instructions.remove(mi);
                    sPatched++;
                    break;
                }
            }
        }
        req(sPatched == 1, "QuantumInjectorBlockEntity.serverTick jar findClosest patched=" + sPatched);

        // 4. transferEssence: clamp transfer amount to forge remaining capacity; clear path if <= 0
        MethodNode te = reqMethod(cn, "transferEssence", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)V");
        LabelNode clearLabel = null;
        for (AbstractInsnNode n = te.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "com/stal111/forbidden_arcanus/common/essence/storage/EssenceStorage".equals(mi.owner)
                    && "isEmpty".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi);
                if (next instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    clearLabel = ji.label;
                    break;
                }
            }
        }
        // Wait: `if (isEmpty())` jumps to the clearLabel? No, bytecode is `ifeq 54` -> clearLabel is next real instruction (offset 27)!
        if (clearLabel == null) {
            for (AbstractInsnNode n = te.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && "essencePath".equals(fi.name)) {
                    AbstractInsnNode p = prevReal(fi);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                        AbstractInsnNode lbl = p.getPrevious();
                        while (lbl != null && !(lbl instanceof LabelNode)) {
                            lbl = lbl.getPrevious();
                        }
                        if (lbl instanceof LabelNode ln) {
                            clearLabel = ln;
                            break;
                        }
                    }
                }
            }
        }
        req(clearLabel != null, "QuantumInjectorBlockEntity.transferEssence clearLabel not found");

        int tPatched = 0;
        for (AbstractInsnNode n = te.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "java/lang/Math".equals(mi.owner)
                    && "min".equals(mi.name)
                    && "(II)I".equals(mi.desc)) {
                AbstractInsnNode storeAmt = nextReal(mi);
                // Walk backwards to ICONST_5
                AbstractInsnNode start = prevReal(mi);
                int steps = 0;
                while (start != null && start.getOpcode() != ICONST_5 && steps < 10) {
                    start = prevReal(start);
                    steps++;
                }
                req(start != null && start.getOpcode() == ICONST_5
                    && storeAmt instanceof VarInsnNode vi && vi.getOpcode() == ISTORE,
                    "QuantumInjectorBlockEntity.transferEssence unexpected Math.min sequence");
                int amtSlot = ((VarInsnNode) storeAmt).var;
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(ALOAD, 0));
                rep.add(new FieldInsnNode(GETFIELD, QUANTUM_INJECTOR, "forgeBlockEntity",
                    "Lcom/stal111/forbidden_arcanus/common/block/entity/forge/HephaestusForgeBlockEntity;"));
                rep.add(new VarInsnNode(ALOAD, 0));
                rep.add(new FieldInsnNode(GETFIELD, QUANTUM_INJECTOR, "jarBlockEntity",
                    "Lcom/stal111/forbidden_arcanus/common/block/entity/EssenceStorageBlockEntity;"));
                rep.add(new VarInsnNode(ALOAD, 3));
                rep.add(new MethodInsnNode(INVOKESTATIC, FA_HELPER, "computeClampedTransfer",
                    "(Lcom/stal111/forbidden_arcanus/common/block/entity/forge/HephaestusForgeBlockEntity;Lcom/stal111/forbidden_arcanus/common/block/entity/EssenceStorageBlockEntity;Lcom/stal111/forbidden_arcanus/common/essence/EssenceType;)I",
                    false));
                rep.add(new VarInsnNode(ISTORE, amtSlot));
                rep.add(new VarInsnNode(ILOAD, amtSlot));
                rep.add(new JumpInsnNode(IFLE, clearLabel));
                te.instructions.insertBefore(start, rep);
                AbstractInsnNode cur = start;
                while (cur != storeAmt) {
                    AbstractInsnNode nxt = cur.getNext();
                    te.instructions.remove(cur);
                    cur = nxt;
                }
                te.instructions.remove(storeAmt);
                tPatched++;
                break;
            }
        }
        req(tPatched == 1, "QuantumInjectorBlockEntity.transferEssence clamp patched=" + tPatched);
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        ClassNode vNode = new ClassNode();
        new ClassReader(out).accept(vNode, 0);
        for (MethodNode mn : vNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vNode.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + vNode.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }
}
"""


def find_mc_and_libs() -> tuple[Path, list[Path]]:
    mc_candidates = [
        Path(os.environ["MC_26_4_JAR"]) if os.environ.get("MC_26_4_JAR") else None,
        Path(r"C:\oalgocraft\_build\gpucraft-repo\port\mods-src\gpucraft\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
        Path(r"C:\oalgocraft\_build\port-src\aces-spell-utils\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
    ]
    mc_jar = next((p for p in mc_candidates if p and p.is_file()), None)
    if mc_jar is None:
        raise FileNotFoundError("Could not locate minecraft-patched-26.4.0.32-beta-merged.jar")

    lib_roots = [
        Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries"),
    ]
    lib_root = next((p for p in lib_roots if p.is_dir()), None)
    if lib_root is None:
        raise FileNotFoundError("Could not locate NeoForge 26.4 libraries directory")
    libs = sorted(p for p in lib_root.rglob("*.jar") if not p.name.endswith("-sources.jar"))
    return mc_jar, libs


def detect_family(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if "com/hollingsworth/arsnouveau/ArsNouveau.class" in names:
        return "ars"
    if "com/stal111/forbidden_arcanus/ForbiddenArcanus.class" in names:
        return "fa"
    raise ValueError(f"Unrecognized JAR for Slice 04 patcher: {jar_path}")


def extract_entries(jar_path: Path, entries: list[str], dst_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for e in entries:
            out = dst_dir / e
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(e))


def _check_jij_integrity(jar_path: Path) -> tuple[int, list[str]]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:not_stored")
                else:
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nz:
                            nb = nz.testzip()
                            if nb is not None:
                                bad.append(f"{info.filename}:{nb}")
                    except Exception as exc:
                        bad.append(f"{info.filename}:{exc}")
    return dups, bad


def _rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".slice04.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                if info.filename in replacements:
                    data = replacements[info.filename]
                elif info.filename in additions:
                    data = additions[info.filename]
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
            for name in sorted(additions.keys()):
                if name in seen:
                    continue
                out_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, additions[name])
        verify_zip_integrity(tmp_path)
        dups, bad_jij = _check_jij_integrity(tmp_path)
        if dups != 0 or bad_jij:
            raise RuntimeError(f"Output jar invalid: dups={dups} bad_jij={bad_jij}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def run_patcher(jar_path: Path, check_only: bool) -> int:
    family = detect_family(jar_path)
    javac_exe, java_exe = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths())

    ars_targets = [
        "com/hollingsworth/arsnouveau/common/mob_jar/CatBehavior.class",
        "com/hollingsworth/arsnouveau/common/block/tile/MobJarTile.class",
        "com/hollingsworth/arsnouveau/common/entity/pathfinding/pathjobs/AbstractPathJob.class",
        "com/hollingsworth/arsnouveau/common/items/data/WarpScrollData.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectBlink.class",
        "com/hollingsworth/arsnouveau/api/ritual/StructureRitual.class",
        "com/hollingsworth/arsnouveau/common/ritual/RitualWarp.class",
        "com/hollingsworth/arsnouveau/common/items/DominionWand.class",
        "com/github/jarva/arsadditions/common/item/AdvancedDominionWand.class",
        "com/hollingsworth/arsnouveau/common/block/tile/PotionMelderTile.class",
        "com/hollingsworth/arsnouveau/common/entity/EntityBookwyrm.class",
        "com/hollingsworth/arsnouveau/common/entity/EntityDrygmy.class",
        "com/hollingsworth/arsnouveau/common/entity/Whirlisprig.class",
        "com/hollingsworth/arsnouveau/common/entity/EntityRitualProjectile.class",
        "com/hollingsworth/arsnouveau/common/block/tile/WixieCauldronTile.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/wixie/FindNextItemGoal.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/wixie/CompleteCraftingGoal.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/wixie/FindPotionGoal.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/bookwyrm/TransferGoal.class",
    ]
    fa_targets = [
        "com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity.class",
    ]

    with tempfile.TemporaryDirectory(prefix="slice04_") as td:
        work = Path(td)
        pdir = work / "patcher"
        pdir.mkdir()
        (pdir / "PatchSlice04.java").write_text(JAVA_PATCHER, encoding="utf-8")
        res = subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, str(pdir / "PatchSlice04.java")], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"javac PatchSlice04 failed:\n{res.stdout}\n{res.stderr}")

        targets = ars_targets if family == "ars" else fa_targets
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        extract_entries(jar_path, targets, in_dir)

        helper_present = True
        if family == "fa":
            with zipfile.ZipFile(jar_path, "r") as zf:
                helper_present = FA_HELPER_ENTRY in zf.namelist()

        cmd = [java_exe, "-cp", f"{pdir}{os.pathsep}{asm_cp}", "PatchSlice04", "check" if check_only else "apply", family, str(in_dir), str(out_dir)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout.strip():
            print(res.stdout.strip())
        if check_only:
            ok = res.returncode == 0 and helper_present
            if not helper_present:
                print(f"MISSING_HELPER={FA_HELPER_ENTRY}")
            return 0 if ok else 1
        if res.returncode != 0:
            raise RuntimeError(f"PatchSlice04 {family} failed:\n{res.stdout}\n{res.stderr}")

        replacements: dict[str, bytes] = {}
        additions: dict[str, bytes] = {}
        for t in targets:
            p = out_dir / t
            if p.is_file():
                replacements[t] = p.read_bytes()

        if family == "fa" and (not helper_present or replacements):
            mc_jar, libs = find_mc_and_libs()
            hdir = work / "helper"
            hdir.mkdir()
            hsrc = hdir / "OalgoFaSlice04Helper.java"
            hsrc.write_text(FA_HELPER_JAVA, encoding="utf-8")
            compile_cp = os.pathsep.join([str(jar_path), str(mc_jar), *[str(l) for l in libs]])
            argfile = hdir / "javac.args"
            argfile.write_text(
                "\n".join([
                    "--release", "25",
                    "-cp", f'"{compile_cp.replace(os.sep, "/")}"',
                    "-d", f'"{str(hdir).replace(os.sep, "/")}"',
                    f'"{str(hsrc).replace(os.sep, "/")}"',
                ]),
                encoding="utf-8",
            )
            cres = subprocess.run([javac_exe, f"@{argfile}"], capture_output=True, text=True)
            if cres.returncode != 0:
                raise RuntimeError(f"javac OalgoFaSlice04Helper failed:\n{cres.stdout}\n{cres.stderr}")
            pkg_dir = hdir / "com" / "stal111" / "forbidden_arcanus"
            for cls_file in sorted(pkg_dir.glob("OalgoFaSlice04Helper*.class")):
                entry_name = cls_file.relative_to(hdir).as_posix()
                additions[entry_name] = cls_file.read_bytes()

        if not replacements and not additions:
            return 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            existing = set(zf.namelist())
        if not replacements and all(k in existing for k in additions):
            return 0
        _rewrite_jar_with_additions(jar_path, replacements, additions)
        return 0


def self_test(jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory(prefix="slice04_selftest_") as td:
        work = Path(td)
        for jar in jars:
            print(f"=== SELF-TEST {jar.name} ===")
            a = work / f"a_{jar.name}"
            b = work / f"b_{jar.name}"
            shutil.copy2(jar, a)
            shutil.copy2(jar, b)
            neg_rc = run_patcher(a, check_only=True)
            assert run_patcher(a, check_only=False) == 0
            sha1 = sha256_file(a)
            chk_rc = run_patcher(a, check_only=True)
            assert run_patcher(a, check_only=False) == 0
            sha2 = sha256_file(a)
            assert run_patcher(b, check_only=False) == 0
            shab = sha256_file(b)
            verify_zip_integrity(a)
            dups, bad_jij = _check_jij_integrity(a)
            idem = sha1 == sha2 and chk_rc == 0
            det = sha1 == shab
            neg = neg_rc == 1
            print(f"IDEM={idem} DET={det} NEG={neg} testzip=None dups={dups} bad_jij={bad_jij} sha={sha1}")
            if not (idem and det and dups == 0 and not bad_jij):
                return 1
            if not neg:
                print("NOTE: input jar was already patched (NEG requires unpatched baseline)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 4 Slice 04 patcher (ArsNouveau + ForbiddenArcanus)")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", type=Path, help="Check whether jar is already patched (0=patched, 1=unpatched)")
    group.add_argument("--apply", type=Path, help="Apply patch idempotently to jar")
    group.add_argument("--self-test", nargs="?", const="ALL", help="Run IDEM/DET/NEG/ZIP self-test on jar (or both defaults)")
    args = ap.parse_args()
    if args.check is not None:
        return run_patcher(args.check, check_only=True)
    if args.apply is not None:
        return run_patcher(args.apply, check_only=False)
    if args.self_test == "ALL":
        return self_test([DEFAULT_ARS_JAR, DEFAULT_FA_JAR])
    return self_test([Path(args.self_test)])


if __name__ == "__main__":
    raise SystemExit(main())
