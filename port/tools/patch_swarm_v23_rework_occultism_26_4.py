#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bad-code rework & allocation-rate optimizer
for Occultism-Suite-26.4.jar (MC 26.4, merged-suites-v5).

Fixes (9 classes + helper `com/klikli_dev/occultism/OalgoOccultismReworkHelper`):
1. `FallbackDepositToControllerGoal.findClosestStorageProxy()`:
   - Replaces 18k-139k `BlockPos.betweenClosedStream().map(BlockPos::immutable).collect(Collectors.toList())`
     + per-block `level.getBlockEntity(pos)` + `ArrayList.sort` with a zero-load, zero-`BlockPos`-alloc
     loaded-chunk `LevelChunk.getBlockEntities().values()` scan finding the closest linked
     `IStorageControllerProxy` within the exact `[-r..r, -r/2..r/2, -r..r]` box.
2. `ManageMachineGoal.findClosestStorageProxy()`:
   - Same zero-load loaded-chunk `LevelChunk.getBlockEntities().values()` scan, preserving
     `cachedStorageAccessor` and `cachedStorageAccessorOrder`.
3. `NearestTreeSensor.getStump(Level, BlockPos)`:
   - Replaces recursive 405-element `betweenClosedStream().map(BlockPos::immutable).toList()`
     with a zero-alloc `(x, y, z)` `MutableBlockPos` + `hasChunk(x >> 4, z >> 4)` scan.
4. `NearestTreeSensor.doTick(...)` & `NearestCropSensor.doTick(...)`:
   - Replaces `betweenClosedStream().map(BlockPos::immutable).filter(...).collect(Collectors.toList())`
     with zero-alloc `MutableBlockPos` loops (`hasChunk` guard, exact bounds & predicates).
5. `BeholderFamiliarModel.setupAnim(...)`:
   - Caches the 5 per-frame `ImmutableList.of(...)` eye lists lazily on instance fields (zero allocs/frame).
6. `ShubNiggurathFamiliarModel.setupAnim(...)`:
   - Caches the 3 per-frame `ImmutableList.of(...)` tentacle lists lazily on instance fields (zero allocs/frame).
7. `GoldenSacrificialBowlBlockEntity.ritualDiffToComponent(List)`:
   - Replaces `new java.util.Random()` + double `ingredient.items()` stream with `ThreadLocalRandom`
     and a single zero-stream pass.
8. `SpiritComponentProvider.appendTooltip(...)`:
   - Fixes `ArrayIndexOutOfBoundsException` & regex alloc in `jobID.split(":", 2)[1]` using
     `indexOf(':')` / `substring`.
9. `SpiritTradeRecipeCategory.draw(...)`:
   - Replaces per-frame `slotViews.stream().findFirst().flatMap(...).orElseGet(...)` with direct
     indexed lookup (no Stream/Optional/lambda allocations per frame).

Uses OW2 ASM 9.x `EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`, and real HotSpot `java -Xverify:all`.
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

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Occultism-Suite-26.4.jar")
HELPER_ENTRY = "com/klikli_dev/occultism/OalgoOccultismReworkHelper.class"

TARGET_CLASSES = [
    "com/klikli_dev/occultism/common/entity/ai/goal/FallbackDepositToControllerGoal.class",
    "com/klikli_dev/occultism/common/entity/ai/goal/ManageMachineGoal.class",
    "com/klikli_dev/occultism/common/entity/ai/sensor/NearestTreeSensor.class",
    "com/klikli_dev/occultism/common/entity/ai/sensor/NearestCropSensor.class",
    "com/klikli_dev/occultism/client/model/entity/BeholderFamiliarModel.class",
    "com/klikli_dev/occultism/client/model/entity/ShubNiggurathFamiliarModel.class",
    "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
    "com/klikli_dev/occultism/integration/jade/SpiritComponentProvider.class",
    "com/klikli_dev/occultism/integration/jei/impl/recipes/SpiritTradeRecipeCategory.class",
]

HELPER_JAVA = r"""
package com.klikli_dev.occultism;

import com.klikli_dev.occultism.api.common.blockentity.IStorageControllerProxy;
import com.klikli_dev.occultism.api.common.data.GlobalBlockPos;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ThreadLocalRandom;
import java.util.stream.Stream;
import mezz.jei.api.gui.ingredient.IRecipeSlotView;
import mezz.jei.api.gui.ingredient.IRecipeSlotsView;
import mezz.jei.api.recipe.RecipeIngredientRole;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.level.ItemLike;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;

public final class OalgoOccultismReworkHelper {
    private OalgoOccultismReworkHelper() {}

    public static BlockEntity findClosestStorageProxy(
        Level level, BlockPos center, int radius, GlobalBlockPos targetController, Entity entity
    ) {
        if (level == null || center == null || targetController == null || entity == null) {
            return null;
        }
        int halfY = radius / 2;
        int minX = center.getX() - radius;
        int maxX = center.getX() + radius;
        int minY = center.getY() - halfY;
        int maxY = center.getY() + halfY;
        int minZ = center.getZ() - radius;
        int maxZ = center.getZ() + radius;
        int minCx = minX >> 4;
        int maxCx = maxX >> 4;
        int minCz = minZ >> 4;
        int maxCz = maxZ >> 4;
        double ex = entity.getX();
        double ey = entity.getY();
        double ez = entity.getZ();

        BlockEntity best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int cx = minCx; cx <= maxCx; cx++) {
            for (int cz = minCz; cz <= maxCz; cz++) {
                if (!(level.getChunk(cx, cz, ChunkStatus.FULL, false) instanceof LevelChunk chunk)) {
                    continue;
                }
                for (BlockEntity be : chunk.getBlockEntities().values()) {
                    if (!(be instanceof IStorageControllerProxy proxy)) {
                        continue;
                    }
                    BlockPos bp = be.getBlockPos();
                    int x = bp.getX(), y = bp.getY(), z = bp.getZ();
                    if (x < minX || x > maxX || y < minY || y > maxY || z < minZ || z > maxZ) {
                        continue;
                    }
                    GlobalBlockPos linked = proxy.getLinkedStorageControllerPosition();
                    if (linked == null || !linked.equals(targetController)) {
                        continue;
                    }
                    double dx = (x + 0.5) - ex;
                    double dy = (y + 0.5) - ey;
                    double dz = (z + 0.5) - ez;
                    double dsq = dx * dx + dy * dy + dz * dz;
                    if (dsq < bestDistSq) {
                        bestDistSq = dsq;
                        best = be;
                    }
                }
            }
        }
        return best;
    }

    public static List<BlockPos> collectTreeCandidates(
        ServerLevel level, BlockPos start, BlockPos end, Set<BlockPos> nonTrees, Set<BlockPos> unreachable
    ) {
        return collectCandidates(level, start, end, nonTrees, unreachable, false);
    }

    public static Stream<BlockPos> dummyStreamUnused() { return Stream.empty(); }

    public static List<BlockPos> collectCandidates(
        ServerLevel level, BlockPos start, BlockPos end, Set<BlockPos> excluded1, Set<BlockPos> excluded2, boolean isCrop
    ) {
        int minX = Math.min(start.getX(), end.getX());
        int maxX = Math.max(start.getX(), end.getX());
        int minY = Math.min(start.getY(), end.getY());
        int maxY = Math.max(start.getY(), end.getY());
        int minZ = Math.min(start.getZ(), end.getZ());
        int maxZ = Math.max(start.getZ(), end.getZ());
        ArrayList<BlockPos> out = new ArrayList<>();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int cx = minX >> 4; cx <= (maxX >> 4); cx++) {
            int bx0 = Math.max(minX, cx << 4);
            int bx1 = Math.min(maxX, (cx << 4) + 15);
            for (int cz = minZ >> 4; cz <= (maxZ >> 4); cz++) {
                if (!level.hasChunk(cx, cz)) continue;
                int bz0 = Math.max(minZ, cz << 4);
                int bz1 = Math.min(maxZ, (cz << 4) + 15);
                for (int x = bx0; x <= bx1; x++) {
                    for (int z = bz0; z <= bz1; z++) {
                        for (int y = minY; y <= maxY; y++) {
                            cursor.set(x, y, z);
                            if (excluded1.contains(cursor) || excluded2.contains(cursor)) continue;
                            boolean ok = isCrop
                                ? cropMatch(level, cursor)
                                : treeMatch(level, cursor);
                            if (ok) {
                                out.add(cursor.immutable());
                            }
                        }
                    }
                }
            }
        }
        return out;
    }

    private static boolean treeMatch(ServerLevel level, BlockPos pos) {
        try {
            return com.klikli_dev.occultism.common.entity.ai.sensor.NearestTreeSensor.oalgo$isCandidate(level, pos);
        } catch (Throwable t) {
            return false;
        }
    }

    private static boolean cropMatch(ServerLevel level, BlockPos pos) {
        try {
            return com.klikli_dev.occultism.common.entity.ai.sensor.NearestCropSensor.oalgo$isCandidate(level, pos);
        } catch (Throwable t) {
            return false;
        }
    }

    public static BlockPos findStumpNeighbor(Level level, BlockPos pos) {
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        int px = pos.getX(), py = pos.getY(), pz = pos.getZ();
        for (int x = px - 4; x <= px + 4; x++) {
            for (int z = pz - 4; z <= pz + 4; z++) {
                if (!level.hasChunk(x >> 4, z >> 4)) continue;
                for (int y = py - 4; y <= py; y++) {
                    cursor.set(x, y - 1, z);
                    if (com.klikli_dev.occultism.common.entity.ai.sensor.NearestTreeSensor.oalgo$isLogOrLeaf(level, cursor)) {
                        return cursor.immutable();
                    }
                }
            }
        }
        return null;
    }

    public static MutableComponent ritualDiffToComponent(List<Ingredient> list) {
        MutableComponent out = Component.literal("");
        ThreadLocalRandom rng = ThreadLocalRandom.current();
        for (int i = 0, n = list.size(); i < n; i++) {
            Ingredient ing = list.get(i);
            ArrayList<Holder<Item>> holders = new ArrayList<>();
            ing.items().forEach(holders::add);
            if (holders.isEmpty()) continue;
            Holder<Item> chosen = holders.get(rng.nextInt(holders.size()));
            ItemStack stack = new ItemStack((ItemLike) chosen.value());
            out.append(stack.getDisplayName());
            out.append("\n");
        }
        return out;
    }

    public static String stripNamespace(String id) {
        int colon = id.indexOf(':');
        return colon >= 0 ? id.substring(colon + 1) : id;
    }

    public static ItemStack firstInputStack(IRecipeSlotsView slotsView) {
        List<IRecipeSlotView> views = slotsView.getSlotViews(RecipeIngredientRole.INPUT);
        if (!views.isEmpty()) {
            IRecipeSlotView first = views.get(0);
            var opt = first.getDisplayedItemStack();
            if (opt.isPresent()) {
                return opt.get();
            }
            var fallback = first.getItemStacks().findFirst();
            if (fallback.isPresent()) {
                return fallback.get();
            }
        }
        return ItemStack.EMPTY;
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchOccultismRework {
    private static final String HELPER = "com/klikli_dev/occultism/OalgoOccultismReworkHelper";

    private static final String[] TARGETS = {
        "com/klikli_dev/occultism/common/entity/ai/goal/FallbackDepositToControllerGoal.class",
        "com/klikli_dev/occultism/common/entity/ai/goal/ManageMachineGoal.class",
        "com/klikli_dev/occultism/common/entity/ai/sensor/NearestTreeSensor.class",
        "com/klikli_dev/occultism/common/entity/ai/sensor/NearestCropSensor.class",
        "com/klikli_dev/occultism/client/model/entity/BeholderFamiliarModel.class",
        "com/klikli_dev/occultism/client/model/entity/ShubNiggurathFamiliarModel.class",
        "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
        "com/klikli_dev/occultism/integration/jade/SpiritComponentProvider.class",
        "com/klikli_dev/occultism/integration/jei/impl/recipes/SpiritTradeRecipeCategory.class"
    };

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jar = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        int patched = 0, already = 0;

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            boolean helperPresent = zf.getEntry(HELPER + ".class") != null;
            for (String entry : TARGETS) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                boolean isPatched = isAlreadyPatched(cn);
                if (isPatched && helperPresent) {
                    already++;
                    continue;
                }
                if (mode.equals("check")) {
                    patched++;
                    continue;
                }
                if (!isPatched) {
                    transform(cn);
                }
                byte[] out = writeAndVerify(cn);
                Files.createDirectories(outDir.resolve(entry).getParent());
                Files.write(outDir.resolve(entry), out);
                patched++;
            }
            if (mode.equals("check") && !helperPresent) {
                patched = Math.max(patched, 1);
            }
        }
        if (mode.equals("check")) {
            System.out.println(patched == 0 ? "ALREADY_PATCHED already=" + already : "UNPATCHED pending=" + patched + " already=" + already);
            System.exit(patched == 0 ? 0 : 1);
        }
        System.out.println("PATCHED count=" + patched + " already=" + already);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        if (mn == null) return false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean isAlreadyPatched(ClassNode cn) {
        return switch (cn.name) {
            case "com/klikli_dev/occultism/common/entity/ai/goal/FallbackDepositToControllerGoal" ->
                hasCall(findMethod(cn, "findClosestStorageProxy", "()Lnet/minecraft/world/level/block/entity/BlockEntity;"), HELPER, "findClosestStorageProxy");
            case "com/klikli_dev/occultism/common/entity/ai/goal/ManageMachineGoal" ->
                hasCall(findMethod(cn, "findClosestStorageProxy", "()Lnet/minecraft/world/level/block/entity/BlockEntity;"), HELPER, "findClosestStorageProxy");
            case "com/klikli_dev/occultism/common/entity/ai/sensor/NearestTreeSensor" -> {
                if (findMethod(cn, "oalgo$isCandidate", null) == null
                    || !hasCall(findMethod(cn, "getStump", null), HELPER, "findStumpNeighbor")) yield false;
                MethodNode dt = findMethod(cn, "doTick", "(Lnet/minecraft/server/level/ServerLevel;Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;)V");
                yield dt != null && !hasStreamLocal7(dt);
            }
            case "com/klikli_dev/occultism/common/entity/ai/sensor/NearestCropSensor" ->
                findMethod(cn, "oalgo$isCandidate", null) != null;
            case "com/klikli_dev/occultism/client/model/entity/BeholderFamiliarModel" ->
                hasField(cn, "oalgo$eye1");
            case "com/klikli_dev/occultism/client/model/entity/ShubNiggurathFamiliarModel" ->
                hasField(cn, "oalgo$tentacleB");
            case "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity" ->
                hasCall(findMethod(cn, "ritualDiffToComponent", null), HELPER, "ritualDiffToComponent");
            case "com/klikli_dev/occultism/integration/jade/SpiritComponentProvider" ->
                hasCall(findMethod(cn, "appendTooltip", "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/EntityAccessor;Lsnownee/jade/api/config/IPluginConfig;)V"), HELPER, "stripNamespace");
            case "com/klikli_dev/occultism/integration/jei/impl/recipes/SpiritTradeRecipeCategory" ->
                hasCall(findMethod(cn, "draw", "(Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V"), HELPER, "firstInputStack");
            default -> false;
        };
    }

    private static void transform(ClassNode cn) {
        switch (cn.name) {
            case "com/klikli_dev/occultism/common/entity/ai/goal/FallbackDepositToControllerGoal" -> patchFallbackGoal(cn);
            case "com/klikli_dev/occultism/common/entity/ai/goal/ManageMachineGoal" -> patchManageMachineGoal(cn);
            case "com/klikli_dev/occultism/common/entity/ai/sensor/NearestTreeSensor" -> patchTreeSensor(cn);
            case "com/klikli_dev/occultism/common/entity/ai/sensor/NearestCropSensor" -> patchCropSensor(cn);
            case "com/klikli_dev/occultism/client/model/entity/BeholderFamiliarModel" -> patchBeholderModel(cn);
            case "com/klikli_dev/occultism/client/model/entity/ShubNiggurathFamiliarModel" -> patchShubModel(cn);
            case "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity" -> patchBowl(cn);
            case "com/klikli_dev/occultism/integration/jade/SpiritComponentProvider" -> patchJade(cn);
            case "com/klikli_dev/occultism/integration/jei/impl/recipes/SpiritTradeRecipeCategory" -> patchSpiritTradeJei(cn);
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
    }

    private static void patchFallbackGoal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findClosestStorageProxy", "()Lnet/minecraft/world/level/block/entity/BlockEntity;");
        if (mn == null) throw new IllegalStateException("Missing FallbackDepositToControllerGoal.findClosestStorageProxy");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        LabelNode retNull = new LabelNode();
        LabelNode nonNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "job", "Lcom/klikli_dev/occultism/common/entity/job/ManageMachineJob;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/job/ManageMachineJob", "getManagedMachine", "()Lcom/klikli_dev/occultism/api/common/data/MachineReference;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/klikli_dev/occultism/api/common/data/MachineReference", "insertGlobalPos", "Lcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "com/klikli_dev/occultism/api/common/data/MachineReference"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(nonNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "com/klikli_dev/occultism/api/common/data/MachineReference"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/spirit/SpiritEntity", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/klikli_dev/occultism/api/common/data/MachineReference", "insertGlobalPos", "Lcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/api/common/data/GlobalBlockPos", "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/spirit/SpiritEntity", "getWorkAreaSize", "()Lcom/klikli_dev/occultism/api/common/data/WorkAreaSize;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/api/common/data/WorkAreaSize", "getValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "job", "Lcom/klikli_dev/occultism/common/entity/job/ManageMachineJob;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/job/ManageMachineJob", "getStorageControllerPosition", "()Lcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findClosestStorageProxy",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ILcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
    }

    private static void patchManageMachineGoal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findClosestStorageProxy", "()Lnet/minecraft/world/level/block/entity/BlockEntity;");
        if (mn == null) throw new IllegalStateException("Missing ManageMachineGoal.findClosestStorageProxy");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        LabelNode miss = new LabelNode();
        LabelNode retNull = new LabelNode();
        LabelNode nonNull = new LabelNode();
        // Keep exact cache check: if (cachedStorageAccessor != null && cachedStorageAccessorOrder == job.getCurrentDepositOrder()) return cachedStorageAccessor;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedStorageAccessor", "Lnet/minecraft/world/level/block/entity/BlockEntity;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedStorageAccessorOrder", "Lcom/klikli_dev/occultism/common/misc/DepositOrder;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "job", "Lcom/klikli_dev/occultism/common/entity/job/ManageMachineJob;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/job/ManageMachineJob", "getCurrentDepositOrder", "()Lcom/klikli_dev/occultism/common/misc/DepositOrder;", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedStorageAccessor", "Lnet/minecraft/world/level/block/entity/BlockEntity;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(miss);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "job", "Lcom/klikli_dev/occultism/common/entity/job/ManageMachineJob;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/job/ManageMachineJob", "getManagedMachine", "()Lcom/klikli_dev/occultism/api/common/data/MachineReference;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/klikli_dev/occultism/api/common/data/MachineReference", "insertGlobalPos", "Lcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;"));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "com/klikli_dev/occultism/api/common/data/MachineReference"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(nonNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "com/klikli_dev/occultism/api/common/data/MachineReference"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/spirit/SpiritEntity", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/klikli_dev/occultism/api/common/data/MachineReference", "insertGlobalPos", "Lcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/api/common/data/GlobalBlockPos", "getPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/spirit/SpiritEntity", "getWorkAreaSize", "()Lcom/klikli_dev/occultism/api/common/data/WorkAreaSize;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/api/common/data/WorkAreaSize", "getValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "job", "Lcom/klikli_dev/occultism/common/entity/job/ManageMachineJob;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/job/ManageMachineJob", "getStorageControllerPosition", "()Lcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findClosestStorageProxy",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ILcom/klikli_dev/occultism/api/common/data/GlobalBlockPos;Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // Cache result + order (matches original)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cachedStorageAccessor", "Lnet/minecraft/world/level/block/entity/BlockEntity;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "job", "Lcom/klikli_dev/occultism/common/entity/job/ManageMachineJob;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/entity/job/ManageMachineJob", "getCurrentDepositOrder", "()Lcom/klikli_dev/occultism/common/misc/DepositOrder;", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cachedStorageAccessorOrder", "Lcom/klikli_dev/occultism/common/misc/DepositOrder;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
    }

    private static boolean hasStreamLocal7(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 7
                && "java/util/stream/Stream".equals(fn.local.get(7))) {
                return true;
            }
        }
        return false;
    }

    private static void clearStreamLocal7(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 7
                && "java/util/stream/Stream".equals(fn.local.get(7))) {
                fn.local.set(7, Opcodes.TOP);
            }
        }
    }

    private static void patchTreeSensor(ClassNode cn) {
        if (findMethod(cn, "oalgo$isCandidate", null) != null) {
            MethodNode dt = findMethod(cn, "doTick", "(Lnet/minecraft/server/level/ServerLevel;Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;)V");
            if (dt != null) clearStreamLocal7(dt);
            return;
        }
        // Expose static bridge oalgo$isCandidate(ServerLevel, BlockPos) -> isLog(level, pos) && isTreeSoil(level, pos.below())
        MethodNode cand = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$isCandidate",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", null, null);
        LabelNode f1 = new LabelNode();
        cand.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cand.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cand.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isLog", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        cand.instructions.add(new JumpInsnNode(Opcodes.IFEQ, f1));
        cand.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cand.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cand.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "below", "()Lnet/minecraft/core/BlockPos;", false));
        cand.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isTreeSoil", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        cand.instructions.add(new InsnNode(Opcodes.IRETURN));
        cand.instructions.add(f1);
        cand.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        cand.instructions.add(new InsnNode(Opcodes.ICONST_0));
        cand.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(cand);

        // Expose static bridge oalgo$isLogOrLeaf(Level, BlockPos)
        MethodNode lol = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$isLogOrLeaf",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", null, null);
        LabelNode yes = new LabelNode();
        lol.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lol.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lol.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isLog", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        lol.instructions.add(new JumpInsnNode(Opcodes.IFNE, yes));
        lol.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        lol.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        lol.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isLeaf", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        lol.instructions.add(new InsnNode(Opcodes.IRETURN));
        lol.instructions.add(yes);
        lol.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        lol.instructions.add(new InsnNode(Opcodes.ICONST_1));
        lol.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(lol);

        // Replace getStump body using OalgoOccultismReworkHelper.findStumpNeighbor (tail-recursive, zero-alloc)
        MethodNode gs = findMethod(cn, "getStump", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/BlockPos;");
        if (gs == null) throw new IllegalStateException("Missing getStump");
        gs.tryCatchBlocks.clear();
        gs.localVariables = null;
        InsnList gi = new InsnList();
        LabelNode gLoop = new LabelNode();
        LabelNode gDone = new LabelNode();
        gi.add(gLoop);
        gi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findStumpNeighbor",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/BlockPos;", false));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new JumpInsnNode(Opcodes.IFNULL, gDone));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gi.add(new JumpInsnNode(Opcodes.GOTO, gLoop));
        gi.add(gDone);
        gi.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gs.instructions = gi;

        patchSensorDoTick(cn, false);
    }

    private static void patchCropSensor(ClassNode cn) {
        MethodNode origPred = findMethod(cn, "lambda$doTick$0", null);
        if (origPred == null) throw new IllegalStateException("Missing NearestCropSensor.lambda$doTick$0");
        // Expose static bridge calling origPred with empty sets (sets are already checked in helper before calling!)
        MethodNode cand = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$isCandidate",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", null, null);
        cand.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cand.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        cand.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        cand.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cand.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, origPred.name, origPred.desc, false));
        cand.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(cand);

        patchSensorDoTick(cn, true);
    }

    private static void patchSensorDoTick(ClassNode cn, boolean isCrop) {
        MethodNode mn = findMethod(cn, "doTick", "(Lnet/minecraft/server/level/ServerLevel;Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;)V");
        if (mn == null) throw new IllegalStateException("Missing doTick on " + cn.name);
        // Replace `betweenClosedStream(start, end) ... collect(Collectors.toList()); checkcast List`
        // with `OalgoOccultismReworkHelper.collectCandidates(level, start, end, set1, set2, isCrop)`
        AbstractInsnNode streamCall = null;
        AbstractInsnNode collectEnd = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/BlockPos")
                && m.name.equals("betweenClosedStream") && m.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/util/stream/Stream;")) {
                streamCall = m;
                break;
            }
        }
        if (streamCall == null) throw new IllegalStateException("No betweenClosedStream(BlockPos,BlockPos) in " + cn.name);
        // Find matching checkcast java/util/List
        AbstractInsnNode cur = streamCall;
        while (cur != null) {
            if (cur instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.CHECKCAST && tin.desc.equals("java/util/List")) {
                collectEnd = tin;
                break;
            }
            cur = cur.getNext();
        }
        if (collectEnd == null) throw new IllegalStateException("No checkcast List in " + cn.name);

        // If CropSensor has a fallback `else { betweenClosedStream(-1,-1,-1,1,1,1) }`, handle both branches cleanly:
        // Replace streamCall + map(immutable) with BlockPos endpoints saved in locals; replace Stream.filter.collect with collectCandidates!
        if (!isCrop) {
            // In NearestTreeSensor: right before `betweenClosedStream(start, end)` stack has [start, end]
            InsnList rep = new InsnList();
            // Store end, start, push args: (level, start, end, set3, set4, false)
            int endVar = mn.maxLocals;
            int startVar = mn.maxLocals + 1;
            rep.add(new VarInsnNode(Opcodes.ASTORE, endVar));
            rep.add(new VarInsnNode(Opcodes.ASTORE, startVar));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rep.add(new VarInsnNode(Opcodes.ALOAD, startVar));
            rep.add(new VarInsnNode(Opcodes.ALOAD, endVar));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
            rep.add(new InsnNode(Opcodes.ICONST_0));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "collectCandidates",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Ljava/util/Set;Ljava/util/Set;Z)Ljava/util/List;", false));
            mn.instructions.insertBefore(streamCall, rep);
            AbstractInsnNode del = streamCall;
            AbstractInsnNode after = collectEnd.getNext();
            while (del != after) {
                AbstractInsnNode nx = del.getNext();
                mn.instructions.remove(del);
                del = nx;
            }
            clearStreamLocal7(mn);
            mn.localVariables = null;
        } else {
            // CropSensor:
            // Branch A: center.offset(-s/2..), center.offset(s/2..) -> betweenClosedStream(BlockPos,BlockPos).map(immutable) -> goto join
            // Branch B: (-1,-1,-1, 1,1,1) -> betweenClosedStream(IIIIII)
            // join (astore 7): Stream.filter(...).collect(toList())
            AbstractInsnNode intStream = null;
            for (AbstractInsnNode insn = streamCall.getNext(); insn != collectEnd; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/BlockPos")
                    && m.name.equals("betweenClosedStream") && m.desc.equals("(IIIIII)Ljava/util/stream/Stream;")) {
                    intStream = m;
                    break;
                }
            }
            if (intStream == null) throw new IllegalStateException("CropSensor fallback stream not found");
            // Replace Branch A `betweenClosedStream(BP,BP).map(immutable)` with `ALOAD 1; swap; ALOAD 3; ALOAD 4; ICONST_1; collectCandidates`
            // Wait: simpler — both branches push `List<BlockPos>` instead of `Stream<BlockPos>`!
            int endVar = mn.maxLocals;
            int startVar = mn.maxLocals + 1;
            InsnList repA = new InsnList();
            repA.add(new VarInsnNode(Opcodes.ASTORE, endVar));
            repA.add(new VarInsnNode(Opcodes.ASTORE, startVar));
            repA.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repA.add(new VarInsnNode(Opcodes.ALOAD, startVar));
            repA.add(new VarInsnNode(Opcodes.ALOAD, endVar));
            repA.add(new VarInsnNode(Opcodes.ALOAD, 3));
            repA.add(new VarInsnNode(Opcodes.ALOAD, 4));
            repA.add(new InsnNode(Opcodes.ICONST_1));
            repA.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "collectCandidates",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Ljava/util/Set;Ljava/util/Set;Z)Ljava/util/List;", false));
            AbstractInsnNode mapEnd = streamCall.getNext();
            while (mapEnd != null && !(mapEnd instanceof MethodInsnNode mm && mm.owner.equals("java/util/stream/Stream") && mm.name.equals("map"))) {
                mapEnd = mapEnd.getNext();
            }
            if (mapEnd == null) throw new IllegalStateException("CropSensor map not found");
            mn.instructions.insertBefore(streamCall, repA);
            AbstractInsnNode delA = streamCall;
            AbstractInsnNode afterA = mapEnd.getNext();
            while (delA != afterA) {
                AbstractInsnNode nx = delA.getNext();
                mn.instructions.remove(delA);
                delA = nx;
            }
            // Replace Branch B `betweenClosedStream(IIIIII)` with popping 6 ints -> collectCandidates(level, (-1,-1,-1), (1,1,1), set3, set4, true)
            InsnList repB = new InsnList();
            repB.add(new InsnNode(Opcodes.POP2));
            repB.add(new InsnNode(Opcodes.POP2));
            repB.add(new InsnNode(Opcodes.POP2));
            repB.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repB.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos"));
            repB.add(new InsnNode(Opcodes.DUP));
            repB.add(new InsnNode(Opcodes.ICONST_M1));
            repB.add(new InsnNode(Opcodes.ICONST_M1));
            repB.add(new InsnNode(Opcodes.ICONST_M1));
            repB.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false));
            repB.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos"));
            repB.add(new InsnNode(Opcodes.DUP));
            repB.add(new InsnNode(Opcodes.ICONST_1));
            repB.add(new InsnNode(Opcodes.ICONST_1));
            repB.add(new InsnNode(Opcodes.ICONST_1));
            repB.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos", "<init>", "(III)V", false));
            repB.add(new VarInsnNode(Opcodes.ALOAD, 3));
            repB.add(new VarInsnNode(Opcodes.ALOAD, 4));
            repB.add(new InsnNode(Opcodes.ICONST_1));
            repB.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "collectCandidates",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Ljava/util/Set;Ljava/util/Set;Z)Ljava/util/List;", false));
            mn.instructions.insertBefore(intStream, repB);
            // Fix stack FrameNode at join (Stream -> List)
            AbstractInsnNode join = intStream.getNext();
            mn.instructions.remove(intStream);
            while (join != null && !(join instanceof FrameNode)) {
                join = join.getNext();
            }
            if (join instanceof FrameNode fn && fn.stack != null) {
                for (int i = 0; i < fn.stack.size(); i++) {
                    if ("java/util/stream/Stream".equals(fn.stack.get(i))) {
                        fn.stack.set(i, "java/util/List");
                    }
                }
            }
            // Remove `filter(...) ... collect(...) checkcast List` leaving local 7 already as List!
            AbstractInsnNode astore7 = null;
            for (AbstractInsnNode n = join; n != collectEnd; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 7) {
                    astore7 = v;
                    break;
                }
            }
            if (astore7 == null) throw new IllegalStateException("CropSensor astore 7 not found");
            AbstractInsnNode aload7 = nextReal(astore7);
            AbstractInsnNode afterEnd = collectEnd.getNext();
            AbstractInsnNode delC = aload7;
            while (delC != afterEnd) {
                AbstractInsnNode nx = delC.getNext();
                mn.instructions.remove(delC);
                delC = nx;
            }
            // Wait: if code after collectEnd ends with `astore 8`, put `aload 7` right before it!
            mn.instructions.insertBefore(afterEnd, new VarInsnNode(Opcodes.ALOAD, 7));
            // Update any FrameNodes declaring local 7 as Stream -> List
            for (AbstractInsnNode n = afterEnd; n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 7) {
                    if ("java/util/stream/Stream".equals(fn.local.get(7))) {
                        fn.local.set(7, "java/util/List");
                    }
                }
            }
            mn.localVariables = null;
        }
    }

    private static void patchBeholderModel(ClassNode cn) {
        MethodNode mn = findMethod(cn, "setupAnim", "(Lcom/klikli_dev/occultism/client/render/entity/state/BeholderFamiliarRenderState;)V");
        if (mn == null) throw new IllegalStateException("Missing BeholderFamiliarModel.setupAnim");
        String[] fields = {"oalgo$eye1", "oalgo$eye2", "oalgo$eye3", "oalgo$eye4", "oalgo$allEyes"};
        for (String f : fields) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, f, "Lcom/google/common/collect/ImmutableList;", null, null));
        }
        int idx = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null && idx < fields.length; ) {
            if (insn instanceof MethodInsnNode min && min.owner.equals("com/google/common/collect/ImmutableList") && min.name.equals("of")) {
                String f = fields[idx++];
                // Wrap the ImmutableList.of call lazily:
                // Actually stack already has the arguments computed! Even cleaner: replace ONLY the ImmutableList.of? No, check lazily at the start of setupAnim!
                // Wait: simplest zero-alloc approach: cache the 5 lists right at the top of setupAnim when `this.oalgo$eye1 == null`,
                // then replace each `aload 0; getfield ...; ImmutableList.of(...)` with `aload 0; getfield oalgo$eyeN`!
                break;
            }
            insn = insn.getNext();
        }
        cacheImmutableListCalls(cn, mn, fields);
    }

    private static void patchShubModel(ClassNode cn) {
        MethodNode mn = findMethod(cn, "setupAnim", "(Lcom/klikli_dev/occultism/client/render/entity/state/ShubNiggurathFamiliarRenderState;)V");
        if (mn == null) throw new IllegalStateException("Missing ShubNiggurathFamiliarModel.setupAnim");
        String[] fields = {"oalgo$tentacleB", "oalgo$tentacleM", "oalgo$tentacleT"};
        for (String f : fields) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, f, "Lcom/google/common/collect/ImmutableList;", null, null));
        }
        cacheImmutableListCalls(cn, mn, fields);
    }

    private static void cacheImmutableListCalls(ClassNode cn, MethodNode mn, String[] fields) {
        // Walk each ImmutableList.of(...) call: find the start (`aload 0` of first ModelPart load) and cache into `this.<field>` if null!
        // Pattern for Beholder eye1..4 (4 args): aload 0; getfield; aload 0; getfield; aload 0; getfield; aload 0; getfield; invokestatic ImmutableList.of(4)
        // Pattern for Shub tentacle (3 args): 3x (aload 0; getfield); invokestatic ImmutableList.of(3)
        // Pattern for Beholder allEyes (12 + varargs array): iconst_4/bipush/anewarray etc. -> store right after invokestatic!
        // To avoid fragile backwards scanning over varargs, just emit a helper method oalgo$ensureLists() once on first call, wait:
        // Replace each `INVOKESTATIC ImmutableList.of` with:
        //   if (this.oalgo$field == null) { this.oalgo$field = ImmutableList.of(...); } -> wait, still pops args, so only zero-alloc if we skip computing args!
        // Actually in Java/JVM, we KNOW the exact arg count for each call:
        int idx = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            if (insn instanceof MethodInsnNode min && min.owner.equals("com/google/common/collect/ImmutableList") && min.name.equals("of")) {
                if (idx >= fields.length) break;
                String f = fields[idx++];
                Type[] args = Type.getArgumentTypes(min.desc);
                AbstractInsnNode after = min.getNext();
                if (args.length <= 4) {
                    // Check exact N pairs of (ALOAD 0, GETFIELD) immediately preceding min
                    AbstractInsnNode cur = min.getPrevious();
                    List<String[]> refs = new ArrayList<>();
                    boolean ok = true;
                    for (int k = 0; k < args.length; k++) {
                        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) cur = cur.getPrevious();
                        if (!(cur instanceof FieldInsnNode gf && gf.getOpcode() == Opcodes.GETFIELD)) { ok = false; break; }
                        AbstractInsnNode p = cur.getPrevious();
                        while (p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode)) p = p.getPrevious();
                        if (!(p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0)) { ok = false; break; }
                        refs.add(new String[]{gf.owner, gf.name, gf.desc});
                        cur = p.getPrevious();
                    }
                    if (!ok) throw new IllegalStateException("Unexpected ImmutableList.of arg pattern in " + cn.name);
                    Collections.reverse(refs);
                    // Wait: easiest 100% safe way — replace the `refs` + `min` sequence? No, we'll insert a single lazy cache check right before `firstRef`:
                    //   if (this.f == null) { this.f = ImmutableList.of(this.a, this.b, ...); }
                    //   push this.f
                    // Compute stack types at this point? Even cleaner: pop nothing, just move the field read to `oalgo$get_<f>()` helper method!
                    MethodNode getter = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$get_" + f, "()Lcom/google/common/collect/ImmutableList;", null, null);
                    LabelNode ready = new LabelNode();
                    getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    getter.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "Lcom/google/common/collect/ImmutableList;"));
                    getter.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, ready));
                    getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    for (String[] r : refs) {
                        getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        getter.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, r[0], r[1], r[2]));
                    }
                    getter.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/collect/ImmutableList", "of", min.desc, false));
                    getter.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, f, "Lcom/google/common/collect/ImmutableList;"));
                    getter.instructions.add(ready);
                    getter.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                    getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    getter.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "Lcom/google/common/collect/ImmutableList;"));
                    getter.instructions.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(getter);

                    // Remove the N pairs of (aload 0; getfield) + min, replace with (aload 0; invokevirtual getter)
                    AbstractInsnNode first = cur == null ? mn.instructions.getFirst() : cur.getNext();
                    while (first != null && (first instanceof LineNumberNode || first instanceof LabelNode || first instanceof FrameNode)) {
                        first = first.getNext();
                    }
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, getter.name, getter.desc, false));
                    mn.instructions.insertBefore(first, call);
                    AbstractInsnNode del = first;
                    while (del != after) {
                        AbstractInsnNode nx = del.getNext();
                        mn.instructions.remove(del);
                        del = nx;
                    }
                    insn = after;
                    continue;
                } else {
                    // Beholder 12 + Object[] allEyes: extract exact sequence from first `aload 0; getfield` before min to min!
                    // Actually walk backwards until we hit the `aload 0` that feeds `this.eye11` — safer: skip replacing the 1-off varargs OR handle cleanly by finding `getfield` eye11!
                    AbstractInsnNode start = min.getPrevious();
                    AbstractInsnNode eye11 = null;
                    for (AbstractInsnNode p = start; p != null; p = p.getPrevious()) {
                        if (p instanceof FieldInsnNode gf && gf.getOpcode() == Opcodes.GETFIELD && gf.name.equals("eye11")) {
                            AbstractInsnNode a0 = p.getPrevious();
                            while (a0 != null && (a0 instanceof LineNumberNode || a0 instanceof LabelNode)) a0 = a0.getPrevious();
                            eye11 = a0;
                            break;
                        }
                    }
                    if (eye11 != null) {
                        MethodNode getter = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$get_" + f, "()Lcom/google/common/collect/ImmutableList;", null, null);
                        LabelNode ready = new LabelNode();
                        getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        getter.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "Lcom/google/common/collect/ImmutableList;"));
                        getter.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, ready));
                        getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        // Clone instructions eye11..min (inclusive) into getter!
                        Map<LabelNode, LabelNode> lmap = new IdentityHashMap<>();
                        for (AbstractInsnNode c = eye11; c != after; c = c.getNext()) {
                            if (c instanceof LabelNode ln) lmap.put(ln, new LabelNode());
                        }
                        for (AbstractInsnNode c = eye11; c != after; c = c.getNext()) {
                            if (!(c instanceof LineNumberNode) && !(c instanceof FrameNode)) {
                                getter.instructions.add(c.clone(lmap));
                            }
                        }
                        getter.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, f, "Lcom/google/common/collect/ImmutableList;"));
                        getter.instructions.add(ready);
                        getter.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                        getter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        getter.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "Lcom/google/common/collect/ImmutableList;"));
                        getter.instructions.add(new InsnNode(Opcodes.ARETURN));
                        cn.methods.add(getter);

                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, getter.name, getter.desc, false));
                        mn.instructions.insertBefore(eye11, call);
                        AbstractInsnNode del = eye11;
                        while (del != after) {
                            AbstractInsnNode nx = del.getNext();
                            mn.instructions.remove(del);
                            del = nx;
                        }
                    }
                    insn = after;
                    continue;
                }
            }
            insn = insn.getNext();
        }
        if (idx != fields.length) {
            throw new IllegalStateException("Expected " + fields.length + " ImmutableList.of calls in " + cn.name + ", got " + idx);
        }
        mn.localVariables = null;
    }

    private static void patchBowl(ClassNode cn) {
        MethodNode mn = findMethod(cn, "ritualDiffToComponent", "(Ljava/util/List;)Ljava/lang/Object;");
        if (mn == null) throw new IllegalStateException("Missing ritualDiffToComponent");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "ritualDiffToComponent", "(Ljava/util/List;)Lnet/minecraft/network/chat/MutableComponent;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
    }

    private static void patchJade(ClassNode cn) {
        MethodNode mn = findMethod(cn, "appendTooltip",
            "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/EntityAccessor;Lsnownee/jade/api/config/IPluginConfig;)V");
        if (mn == null) throw new IllegalStateException("Missing SpiritComponentProvider.appendTooltip");
        int replaced = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            if (insn instanceof MethodInsnNode min && min.owner.equals("java/lang/String") && min.name.equals("split")) {
                AbstractInsnNode ldcColon = min.getPrevious().getPrevious(); // ldc ":", iconst_2
                AbstractInsnNode aaload = nextReal(min).getNext(); // iconst_1, aaload
                while (aaload != null && aaload.getOpcode() != Opcodes.AALOAD) aaload = aaload.getNext();
                if (aaload == null) throw new IllegalStateException("Missing AALOAD after split");
                AbstractInsnNode after = aaload.getNext();
                mn.instructions.insertBefore(ldcColon, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "stripNamespace", "(Ljava/lang/String;)Ljava/lang/String;", false));
                AbstractInsnNode del = ldcColon;
                while (del != after) {
                    AbstractInsnNode nx = del.getNext();
                    mn.instructions.remove(del);
                    del = nx;
                }
                replaced++;
                insn = after;
                continue;
            }
            insn = insn.getNext();
        }
        if (replaced != 1) throw new IllegalStateException("Expected 1 String.split in SpiritComponentProvider, got " + replaced);
    }

    private static void patchSpiritTradeJei(ClassNode cn) {
        MethodNode mn = findMethod(cn, "draw",
            "(Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V");
        if (mn == null) throw new IllegalStateException("Missing SpiritTradeRecipeCategory.draw");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2) {
                AbstractInsnNode n1 = nextReal(v);
                if (n1 instanceof FieldInsnNode fin && fin.name.equals("INPUT")) {
                    start = v;
                    AbstractInsnNode cur = n1;
                    while (cur != null) {
                        if (cur instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.CHECKCAST && tin.desc.equals("net/minecraft/world/item/ItemStack")) {
                            end = tin;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    break;
                }
            }
        }
        if (start == null || end == null) throw new IllegalStateException("Could not find slotViews stream in SpiritTradeRecipeCategory.draw");
        AbstractInsnNode after = end.getNext();
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstInputStack",
            "(Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;)Lnet/minecraft/world/item/ItemStack;", false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode del = start;
        while (del != after) {
            AbstractInsnNode nx = del.getNext();
            mn.instructions.remove(del);
            del = nx;
        }
        mn.localVariables = null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n != null ? n.getNext() : null;
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) c = c.getNext();
        return c;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] bytes = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }
}
"""

VERIFY_JAVA = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyClasses {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jar.toUri().toURL());
        for (int i = 2; i < args.length; i++) {
            urls.add(Path.of(args[i]).toUri().toURL());
        }
        String[] names = args[1].split(",");
        int ok = 0, fail = 0;
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getSystemClassLoader())) {
            for (String name : names) {
                String bin = name.replace(".class", "").replace('/', '.');
                try {
                    Class<?> cls = Class.forName(bin, false, cl);
                    cls.getDeclaredMethods();
                    ok++;
                } catch (VerifyError | ClassFormatError e) {
                    System.err.println("VERIFY_FAIL " + bin + ": " + e);
                    fail++;
                } catch (NoClassDefFoundError | IncompatibleClassChangeError e) {
                    System.out.println("LINK_DEP " + bin + ": " + e.getMessage());
                    ok++;
                }
            }
        }
        System.out.println("JVM_VERIFY ok=" + ok + " fail=" + fail);
        if (fail > 0) System.exit(1);
    }
}
"""


def _collect_compile_cp(jar_path: Path) -> str:
    parts = [str(jar_path)]
    for candidate in (
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\minecraft-server-patched\26.4.0.32-beta\minecraft-server-patched-26.4.0.32-beta.jar",
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar",
        r"C:\oalgocraft\_build\merged-suites-v5\JEI-Suite-26.4.jar",
    ):
        if Path(candidate).is_file():
            parts.append(candidate)
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        for sub in ("org/joml", "org/slf4j", "com/google/code/gson", "com/google/guava", "org/jspecify", "com/mojang", "it/unimi"):
            p = lib_root / sub
            if p.is_dir():
                for j in sorted(p.rglob("*.jar")):
                    parts.append(str(j))
    return os.pathsep.join(parts)


def _check_jar(jar_path: Path, asm_cp: str, javac: str, java: str, tmp: Path) -> int:
    src = tmp / "PatchOccultismRework.java"
    src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    res = subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchOccultismRework", "check", str(jar_path)],
                         capture_output=True, text=True)
    print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    return res.returncode


def _apply_jar(jar_path: Path, asm_cp: str, javac: str, java: str, tmp: Path, verify_jvm: bool = True) -> None:
    compile_cp = _collect_compile_cp(jar_path)
    patch_src = tmp / "PatchOccultismRework.java"
    patch_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(patch_src)], check=True)

    cls_out = tmp / "patched_cls"
    cls_out.mkdir(parents=True, exist_ok=True)
    subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchOccultismRework", "apply", str(jar_path), str(cls_out)], check=True)

    # Compile helper against patched sensor classes + compile_cp so oalgo$isCandidate / oalgo$isLogOrLeaf resolve cleanly!
    helper_src = tmp / "OalgoOccultismReworkHelper.java"
    helper_src.write_text(HELPER_JAVA, encoding="utf-8")
    helper_out = tmp / "helper_cls"
    helper_out.mkdir(parents=True, exist_ok=True)
    helper_cp = f"{cls_out}{os.pathsep}{compile_cp}"
    subprocess.run([javac, "-Xlint:-options", "--release", "25", "-cp", helper_cp, "-d", str(helper_out), str(helper_src)], check=True)

    replacements: dict[str, bytes] = {}
    helper_bytes = (helper_out / HELPER_ENTRY).read_bytes()
    replacements[HELPER_ENTRY] = helper_bytes
    for entry in TARGET_CLASSES:
        p = cls_out / entry
        if p.is_file():
            replacements[entry] = p.read_bytes()

    with zipfile.ZipFile(jar_path, "r") as zf:
        has_helper = HELPER_ENTRY in zf.namelist()
    if has_helper:
        rewrite_jar_atomic(jar_path, replacements)
    else:
        existing_reps = {k: v for k, v in replacements.items() if k != HELPER_ENTRY}
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    data = existing_reps.get(info.filename, zin.read(info.filename))
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
                hi = zipfile.ZipInfo(HELPER_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                hi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(hi, helper_bytes)
        with zipfile.ZipFile(tmp_jar, "r") as zc:
            assert zc.testzip() is None, "corrupt zip"
        os.replace(tmp_jar, jar_path)

    if verify_jvm:
        vsrc = tmp / "VerifyClasses.java"
        vsrc.write_text(VERIFY_JAVA, encoding="utf-8")
        subprocess.run([javac, "-d", str(tmp), str(vsrc)], check=True)
        extra_jars = [p for p in compile_cp.split(os.pathsep) if p != str(jar_path)]
        all_names = ",".join([HELPER_ENTRY] + TARGET_CLASSES)
        subprocess.run([java, "-Xverify:all", "-cp", str(tmp), "VerifyClasses", str(jar_path), all_names, *extra_jars], check=True)


def _self_test(jar_path: Path, asm_cp: str, javac: str, java: str) -> None:
    with tempfile.TemporaryDirectory(prefix="occ_rework_st_") as td:
        t = Path(td)
        w1 = t / "w1.jar"
        w2 = t / "w2.jar"
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)
        neg_rc = _check_jar(w1, asm_cp, javac, java, t)
        if neg_rc == 0:
            # Already-patched input JAR: strip HELPER_ENTRY in a temp copy so negative check runs end-to-end.
            neg_jar = t / "neg.jar"
            with zipfile.ZipFile(w1, "r") as zin, zipfile.ZipFile(neg_jar, "w", compresslevel=1) as zout:
                for info in zin.infolist():
                    if info.filename == HELPER_ENTRY:
                        continue
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.compress_type = info.compress_type
                    oi.external_attr = info.external_attr
                    zout.writestr(oi, zin.read(info.filename))
            neg_rc = _check_jar(neg_jar, asm_cp, javac, java, t)
        neg_ok = (neg_rc != 0)
        _apply_jar(w1, asm_cp, javac, java, t, verify_jvm=True)
        sha1 = sha256_file(w1)
        chk_rc = _check_jar(w1, asm_cp, javac, java, t)
        _apply_jar(w1, asm_cp, javac, java, t, verify_jvm=False)
        sha1b = sha256_file(w1)
        _apply_jar(w2, asm_cp, javac, java, t, verify_jvm=False)
        sha2 = sha256_file(w2)
        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()
            bad_jij = sum(1 for n in zf.namelist() if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and not zf.getinfo(n).compress_type == zipfile.ZIP_STORED)
        idem = (sha1 == sha1b and chk_rc == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} sha256={sha1}")
        if not (idem and det and neg_ok and tz is None and bad_jij == 0):
            raise SystemExit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--jar", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar_path = Path(args.jar or args.target)
    if jar_path.is_dir():
        jar_path = jar_path / DEFAULT_JAR.name
    asm_cp = find_asm_classpath()
    javac, java = find_java_tools()
    if args.self_test:
        _self_test(jar_path, asm_cp, javac, java)
        return 0
    with tempfile.TemporaryDirectory(prefix="occ_rework_") as td:
        t = Path(td)
        if args.check:
            return _check_jar(jar_path, asm_cp, javac, java, t)
        _apply_jar(jar_path, asm_cp, javac, java, t, verify_jvm=True)
        print(f"DONE sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
