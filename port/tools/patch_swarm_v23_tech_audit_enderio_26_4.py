#!/usr/bin/env python3
"""
Deep Tech-Mod Audit, Bad-Code Rework & Optimization patcher for EnderIO-Suite-26.4.jar.

Fixes verified via full Vineflower decompilation + javap + OW2 ASM 9.11
(ClassReader.EXPAND_FRAMES, explicit FrameNode(F_NEW), ClassWriter.COMPUTE_MAXS,
CheckClassAdapter, BasicVerifier, and real HotSpot JVM -Xverify:all):

P0 Bugs, Crashes, Duplication & Data-Loss:
  1. SolarPanelNode#addEnergyToNetwork: ISUB -> IADD energy dupe fix + early break.
  2. CapacitorBankNetwork#{receiveEnergy,extractEnergy}: createSnapshot() POP ->
     updateSnapshots(transaction) (stops simulated transactions permanently mutating
     totalEnergyStored and restores markDirty() on commit).
  3. CapacitorBankNetwork#onMerged: new ChunkPos(pos.getX(), pos.getZ()) ->
     ChunkPos.containing(pos) (fixes 16x wrong chunk coords leaking client bank data).
  4. CapacitorBankNetwork#onGraphSplit: BigInteger-safe division avoiding /0 and long overflow.
  5. FarmingStationBlockEntity#handleDrops: guard boundSoul.hasEntity() (fixes NPE when
     unbound) and instanceof ServerLevel; clientTick null-guard level.
  6. ObeliskBlockEntity#preRemoveSideEffects: guard level instanceof ServerLevel (fixes
     client ClassCastException on break/unload).
  7. PaintedBlockStateModel#paintWithRotation: guard state.hasProperty(FACING) (fixes
     IllegalArgumentException when painting with stone/planks/glass/etc.).
  8. Remaining unguarded ItemAccess.forStack(ItemStack) callers (NeoForge 26.4 empty crash):
     ShapedEntityStorageRecipe, SoulBindingRecipe, FluidTankBlockEntity,
     NiardBlockEntity, FluidTankBlockItem, ColdFireIgniter, LevitationStaffItem,
     PoweredToggledItem, TravelStaffItem, VoidVialItem, SoulBindableSubtypeInterpreter.
  9. RedstoneTimerFilter$Component.CODEC: fix "ticks" field getter (maxTicks -> ticks)
     and allow 0 via ExtraCodecs.NON_NEGATIVE_INT; clamp parsed ints >= 1 in
     RedstoneTimerFilterMenu#setTimer & RedstoneCountFilterMenu#setCount.
 10. ChunkBoundLookup: null-guard remove(T) and prune empty chunk sets in removeFromChunk.
 11. IOConfigOverlay: fix multiblock radius computed before max.sub(min), null-guard
     player/level, return true from mouseDragged when consumed, zero-stream ray hit min.
 12. AversionObeliskManager / RelocatorObeliskManager / MobSpawnTask: replace (int)
     truncation with BlockPos.containing(x, y, z) for negative coordinates.
 13. ConduitBundleBlockEntity#updateModel: null-guard level before level.dimension().
 14. SlicerRecipeManager: guard slot bounds and null currentServer.
 15. ConduitProbeItem: null-guard level, cache State.values() & reflected Field[].

Visual/Render Fixes & Hot-Path Zero-Alloc Optimizations:
 16. ConduitBlockStateModel#withColor: fix quad-doubling / Z-fighting bug
     (new ArrayList<>(quads) -> new ArrayList<>(quads.size())) + cached Direction[].
 17. PaintedBlockStateModel#collectParts: hoist model.collectParts out of 7-dir loop,
     cache Direction[]+null, eliminate 3 stream().flatMap().toList() pipelines.
 18. ConduitShape: assign discarded totalShape.optimize() return value, remove
     redundant joinUnoptimized(connector, connector), zero-stream distinct check
     (preserves Wave A OALGO_DIRECTIONS).
 19. RedstoneConduitNetworkContext: replace channelSignals stream().anyMatch with
     O(1) flag + cached DyeColor[].
 20. FluidConduitTicker, ItemConduitTicker, RedstoneConduitTicker: skip .toStack() +
     getCapability() on empty filter slots; skip zero-transfer compute lambda.
 21. ConduitNetworkSavedData: zero-stream getNetworks & onNetworkChunksChanged
     (preserves Wave A OalgoConduitTickOpt.pruneOrIdle).
 22. ConduitNetworkImpl: cached Direction[]/DyeColor[], hoist List.remove outside
     16x DyeColor loop in removeTickingNode, zero-stream onGraphSplit.
 23. CapacitorBankSavedData#tick: early-return on empty networks + zero-stream snapshot.
 24. SolarPanelNode#distributeEnergy: zero-stream HashSet push-target collection.
 25. AlloySmeltingRecipeManager#findRecipe: zero-stream loop avoiding 1,500+ RecipeHolder
     allocations per smelt lookup.
 26. FluidTankBlockEntity#{acceptItemFill,acceptItemDrain}: zero-stream tank recipe check.
 27. MobSpawnTask#isAreaClear: zero-load getChunkNow + BlockEntities scan replacing
     729-block betweenClosedStream.
 28. TreeHelper#getTree: zero-stream MutableBlockPos BFS.
 29. CuriosCompat#getActiveCurios: zero-stream handler loop.
 30. ConduitBundleBlockEntity & CapacitorBankBER: cached Direction[] (plus "I/0" -> "I/O"
     typo fix in CapacitorBankBER, preserving v22/v24 invariants).
 31. EnderIO.<init>: replace printStackTrace() with logger.error().

Preserves all prior EnderIO patchers (v21 assets, v21 itemaccess, v22 cap cache,
v23 itemaccess, v23 Wave A tick/shape, v24 gui text alpha).

Usage:
  python port/tools/patch_swarm_v23_tech_audit_enderio_26_4.py --check --jar <path>
  python port/tools/patch_swarm_v23_tech_audit_enderio_26_4.py --apply --jar <path>
  python port/tools/patch_swarm_v23_tech_audit_enderio_26_4.py --self-test --jar <path>
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "EnderIO-Suite-26.4.jar"
HELPER_ENTRY = "com/enderio/enderio/foundation/util/OalgoEnderIoAuditHelper.class"
MARKER_CLASS = HELPER_ENTRY
FIXED_ZIP_TIME = (2026, 12, 25, 0, 0, 0)

TARGET_CLASSES = [
    "com/enderio/enderio/content/machines/solar_panel/SolarPanelNode.class",
    "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork.class",
    "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class",
    "com/enderio/enderio/content/machines/farming_station/FarmingStationBlockEntity.class",
    "com/enderio/enderio/content/machines/obelisks/ObeliskBlockEntity.class",
    "com/enderio/enderio/content/machines/obelisks/aversion/AversionObeliskManager.class",
    "com/enderio/enderio/content/machines/obelisks/relocator/RelocatorObeliskManager.class",
    "com/enderio/enderio/content/machines/powered_spawner/MobSpawnTask.class",
    "com/enderio/enderio/content/machines/alloy/AlloySmeltingRecipeManager.class",
    "com/enderio/enderio/content/machines/slicer/SlicerRecipeManager.class",
    "com/enderio/enderio/content/storage/fluid_tank/FluidTankBlockEntity.class",
    "com/enderio/enderio/content/machines/niard/NiardBlockEntity.class",
    "com/enderio/enderio/foundation/soul/ShapedEntityStorageRecipe.class",
    "com/enderio/enderio/content/machines/soul_binder/SoulBindingRecipe.class",
    "com/enderio/enderio/content/storage/fluid_tank/FluidTankBlockItem.class",
    "com/enderio/enderio/content/cold_fire/ColdFireIgniter.class",
    "com/enderio/enderio/content/tools/LevitationStaffItem.class",
    "com/enderio/enderio/content/tools/PoweredToggledItem.class",
    "com/enderio/enderio/content/travel/TravelStaffItem.class",
    "com/enderio/enderio/content/tools/vials/VoidVialItem.class",
    "com/enderio/enderio/compat/jei/subtype/SoulBindableSubtypeInterpreter.class",
    "com/enderio/enderio/compat/curios/CuriosCompat.class",
    "com/enderio/enderio/content/filters/redstone/RedstoneTimerFilter$Component.class",
    "com/enderio/enderio/content/filters/redstone/RedstoneTimerFilterMenu.class",
    "com/enderio/enderio/content/filters/redstone/RedstoneCountFilterMenu.class",
    "com/enderio/core/common/util/ChunkBoundLookup.class",
    "com/enderio/enderio/client/content/conduits/model/bundle/port/ConduitBlockStateModel.class",
    "com/enderio/enderio/client/content/paint/model/port/PaintedBlockStateModel.class",
    "com/enderio/enderio/content/conduits/bundle/ConduitShape.class",
    "com/enderio/enderio/content/conduits/type/redstone/RedstoneConduitNetworkContext.class",
    "com/enderio/enderio/content/conduits/type/fluid/FluidConduitTicker.class",
    "com/enderio/enderio/content/conduits/type/item/ItemConduitTicker.class",
    "com/enderio/enderio/content/conduits/type/redstone/RedstoneConduitTicker.class",
    "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class",
    "com/enderio/enderio/content/conduits/network/ConduitNetworkImpl.class",
    "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity.class",
    "com/enderio/enderio/client/foundation/widgets/ioconfig/IOConfigOverlay.class",
    "com/enderio/enderio/client/content/machines/renderer/blockentity/CapacitorBankBER.class",
    "com/enderio/enderio/foundation/util/TreeHelper.class",
    "com/enderio/enderio/EnderIO.class",
    "com/enderio/enderio/content/conduits/probe/ConduitProbeItem.class",
]

STUB_FILES: dict[str, str] = {
    "com/google/common/collect/Multimap.java": """
package com.google.common.collect;
import java.util.Collection;
public interface Multimap<K, V> {
    Collection<V> get(K key);
    boolean put(K key, V value);
    boolean remove(Object key, Object value);
}
""",
    "com/mojang/datafixers/util/Pair.java": """
package com.mojang.datafixers.util;
public class Pair<F, S> {
    public static <F, S> Pair<F, S> of(F first, S second) { return null; }
}
""",
    "net/minecraft/core/Vec3i.java": """
package net.minecraft.core;
public class Vec3i {
    public int getX() { return 0; }
    public int getY() { return 0; }
    public int getZ() { return 0; }
}
""",
    "net/minecraft/core/Direction.java": """
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST; }
""",
    "net/minecraft/core/BlockPos.java": """
package net.minecraft.core;
public class BlockPos extends Vec3i {
    public BlockPos immutable() { return this; }
    public static class MutableBlockPos extends BlockPos {
        public MutableBlockPos() {}
        public MutableBlockPos set(int x, int y, int z) { return this; }
    }
}
""",
    "net/minecraft/resources/ResourceKey.java": """
package net.minecraft.resources;
public class ResourceKey<T> {}
""",
    "net/minecraft/world/phys/AABB.java": """
package net.minecraft.world.phys;
public class AABB {
    public double minX, minY, minZ, maxX, maxY, maxZ;
}
""",
    "net/minecraft/world/phys/Vec3.java": """
package net.minecraft.world.phys;
public class Vec3 {
    public double x, y, z;
}
""",
    "net/minecraft/world/phys/BlockHitResult.java": """
package net.minecraft.world.phys;
public class BlockHitResult {}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
import net.neoforged.neoforge.capabilities.ItemCapability;
public class ItemStack {
    public boolean isEmpty() { return true; }
    public <T> T getCapability(ItemCapability<T, ?> cap) { return null; }
}
""",
    "net/minecraft/world/item/crafting/Ingredient.java": """
package net.minecraft.world.item.crafting;
import net.minecraft.world.item.ItemStack;
public class Ingredient {
    public boolean test(ItemStack stack) { return false; }
}
""",
    "net/minecraft/world/item/crafting/RecipeInput.java": """
package net.minecraft.world.item.crafting;
public interface RecipeInput {}
""",
    "net/minecraft/world/item/crafting/Recipe.java": """
package net.minecraft.world.item.crafting;
public interface Recipe<I extends RecipeInput> {}
""",
    "net/minecraft/world/item/crafting/RecipeType.java": """
package net.minecraft.world.item.crafting;
public interface RecipeType<T extends Recipe<?>> {
    RecipeType<SmeltingRecipe> SMELTING = null;
}
""",
    "net/minecraft/world/item/crafting/SmeltingRecipe.java": """
package net.minecraft.world.item.crafting;
public class SmeltingRecipe implements Recipe<RecipeInput> {}
""",
    "net/minecraft/world/item/crafting/RecipeHolder.java": """
package net.minecraft.world.item.crafting;
import net.minecraft.resources.ResourceKey;
public record RecipeHolder<T extends Recipe<?>>(ResourceKey<Recipe<?>> id, T value) {}
""",
    "net/minecraft/world/item/crafting/RecipeMap.java": """
package net.minecraft.world.item.crafting;
import java.util.Collection;
public class RecipeMap {
    public <I extends RecipeInput, T extends Recipe<I>> Collection<RecipeHolder<T>> byType(RecipeType<T> type) { return null; }
}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
public class Level {}
""",
    "net/minecraft/world/level/BlockGetter.java": """
package net.minecraft.world.level;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
public interface BlockGetter {
    BlockState getBlockState(BlockPos pos);
}
""",
    "net/minecraft/world/level/block/state/BlockState.java": """
package net.minecraft.world.level.block.state;
public class BlockState {}
""",
    "net/minecraft/world/level/block/entity/BlockEntity.java": """
package net.minecraft.world.level.block.entity;
public class BlockEntity {}
""",
    "net/minecraft/world/level/chunk/LevelChunk.java": """
package net.minecraft.world.level.chunk;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntity;
public class LevelChunk {
    public Map<BlockPos, BlockEntity> getBlockEntities() { return null; }
}
""",
    "net/minecraft/server/level/ServerChunkCache.java": """
package net.minecraft.server.level;
import net.minecraft.world.level.chunk.LevelChunk;
public class ServerChunkCache {
    public LevelChunk getChunkNow(int x, int z) { return null; }
}
""",
    "net/minecraft/server/level/ServerLevel.java": """
package net.minecraft.server.level;
import net.minecraft.world.level.Level;
public class ServerLevel extends Level {
    public ServerChunkCache getChunkSource() { return null; }
}
""",
    "net/minecraft/client/resources/model/geometry/BakedQuad.java": """
package net.minecraft.client.resources.model.geometry;
import net.neoforged.neoforge.client.model.quad.BakedColors;
public class BakedQuad {
    public static class MaterialInfo {}
    public BakedColors bakedColors() { return null; }
    public MaterialInfo materialInfo() { return null; }
}
""",
    "net/minecraft/client/renderer/block/dispatch/BlockStateModelPart.java": """
package net.minecraft.client.renderer.block.dispatch;
import java.util.List;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.core.Direction;
public interface BlockStateModelPart {
    List<BakedQuad> getQuads(Direction side);
}
""",
    "net/neoforged/neoforge/capabilities/ItemCapability.java": """
package net.neoforged.neoforge.capabilities;
public class ItemCapability<T, C> {}
""",
    "net/neoforged/neoforge/client/model/quad/BakedColors.java": """
package net.neoforged.neoforge.client.model.quad;
public class BakedColors {}
""",
    "net/neoforged/neoforge/transfer/item/ItemResource.java": """
package net.neoforged.neoforge.transfer.item;
import net.minecraft.world.item.ItemStack;
public class ItemResource {
    public boolean isEmpty() { return true; }
    public ItemStack toStack() { return null; }
}
""",
    "com/enderio/enderio/foundation/util/TreeHelper.java": """
package com.enderio.enderio.foundation.util;
import net.minecraft.world.level.block.state.BlockState;
public class TreeHelper {
    public static boolean isTree(BlockState s) { return false; }
}
""",
    "com/enderio/enderio/content/machines/powered_spawner/PoweredSpawnerBlockEntity.java": """
package com.enderio.enderio.content.machines.powered_spawner;
import net.minecraft.world.level.block.entity.BlockEntity;
public class PoweredSpawnerBlockEntity extends BlockEntity {}
""",
    "com/enderio/enderio/content/machines/alloy/AlloySmeltingRecipe.java": """
package com.enderio.enderio.content.machines.alloy;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeInput;
import net.minecraft.world.level.Level;
public class AlloySmeltingRecipe implements Recipe<AlloySmeltingRecipe.Input> {
    public static class Input implements RecipeInput {}
    public boolean matches(Input input, Level level) { return false; }
}
""",
    "com/enderio/enderio/content/storage/fluid_tank/TankRecipe.java": """
package com.enderio.enderio.content.storage.fluid_tank;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeInput;
public class TankRecipe implements Recipe<TankRecipe.Input> {
    public static class Input implements RecipeInput {}
    public enum Mode { EMPTY, FILL }
    public Mode mode() { return null; }
    public Ingredient input() { return null; }
}
""",
    "com/enderio/enderio/content/conduits/network/ConduitNetworkImpl.java": """
package com.enderio.enderio.content.conduits.network;
import java.util.Set;
public class ConduitNetworkImpl {
    public boolean isValid() { return false; }
    public boolean isEmpty() { return true; }
    public Set<Long> allChunks() { return null; }
}
""",
}

HELPER_JAVA = r"""
package com.enderio.enderio.foundation.util;

import com.enderio.enderio.content.conduits.network.ConduitNetworkImpl;
import com.enderio.enderio.content.machines.alloy.AlloySmeltingRecipe;
import com.enderio.enderio.content.machines.powered_spawner.PoweredSpawnerBlockEntity;
import com.enderio.enderio.content.storage.fluid_tank.TankRecipe;
import com.google.common.collect.Multimap;
import com.mojang.datafixers.util.Pair;
import java.lang.reflect.Field;
import java.math.BigInteger;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Vec3i;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.SmeltingRecipe;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.capabilities.ItemCapability;
import net.neoforged.neoforge.client.model.quad.BakedColors;
import net.neoforged.neoforge.transfer.item.ItemResource;

public final class OalgoEnderIoAuditHelper {
    private static final ConcurrentHashMap<Class<?>, Field[]> DECLARED_FIELDS_CACHE = new ConcurrentHashMap<>();

    private OalgoEnderIoAuditHelper() {}

    public static long scaleLong(long energy, long part, long total) {
        if (total <= 0L || energy <= 0L || part <= 0L) {
            return 0L;
        }
        long hi = Math.multiplyHigh(energy, part);
        if (hi == 0L) {
            long prod = energy * part;
            if (prod >= 0L) {
                return prod / total;
            }
        }
        return BigInteger.valueOf(energy)
            .multiply(BigInteger.valueOf(part))
            .divide(BigInteger.valueOf(total))
            .longValue();
    }

    public static int countPoweredSpawners(ServerLevel level, AABB range) {
        if (level == null || range == null) {
            return 0;
        }
        int minX = (int) Math.floor(range.minX);
        int minY = (int) Math.floor(range.minY);
        int minZ = (int) Math.floor(range.minZ);
        int maxX = (int) Math.floor(range.maxX);
        int maxY = (int) Math.floor(range.maxY);
        int maxZ = (int) Math.floor(range.maxZ);
        int minCX = minX >> 4;
        int maxCX = maxX >> 4;
        int minCZ = minZ >> 4;
        int maxCZ = maxZ >> 4;
        ServerChunkCache chunkSource = level.getChunkSource();
        if (chunkSource == null) {
            return 0;
        }
        int count = 0;
        for (int cx = minCX; cx <= maxCX; cx++) {
            for (int cz = minCZ; cz <= maxCZ; cz++) {
                LevelChunk chunk = chunkSource.getChunkNow(cx, cz);
                if (chunk == null) {
                    continue;
                }
                Map<BlockPos, BlockEntity> bes = chunk.getBlockEntities();
                if (bes.isEmpty()) {
                    continue;
                }
                for (Map.Entry<BlockPos, BlockEntity> entry : bes.entrySet()) {
                    if (entry.getValue() instanceof PoweredSpawnerBlockEntity) {
                        BlockPos bp = entry.getKey();
                        int bx = bp.getX();
                        int by = bp.getY();
                        int bz = bp.getZ();
                        if (bx >= minX && bx <= maxX && by >= minY && by <= maxY && bz >= minZ && bz <= maxZ) {
                            count++;
                        }
                    }
                }
            }
        }
        return count;
    }

    public static Optional<RecipeHolder<AlloySmeltingRecipe>> findSmeltingRecipe(
        RecipeMap recipes,
        Map<SmeltingRecipe, AlloySmeltingRecipe> wrappers,
        AlloySmeltingRecipe.Input input,
        Level level
    ) {
        Collection<RecipeHolder<SmeltingRecipe>> list = recipes.byType(RecipeType.SMELTING);
        for (RecipeHolder<SmeltingRecipe> holder : list) {
            AlloySmeltingRecipe wrapper = wrappers.get(holder.value());
            if (wrapper != null && wrapper.matches(input, level)) {
                return Optional.of(new RecipeHolder<>(holder.id(), wrapper));
            }
        }
        return Optional.empty();
    }

    public static boolean hasMatchingTankRecipe(
        RecipeMap recipes,
        RecipeType<TankRecipe> type,
        TankRecipe.Mode mode,
        ItemStack stack
    ) {
        Collection<RecipeHolder<TankRecipe>> list = recipes.byType(type);
        for (RecipeHolder<TankRecipe> holder : list) {
            TankRecipe recipe = holder.value();
            if (recipe.mode() == mode && recipe.input().test(stack)) {
                return true;
            }
        }
        return false;
    }

    public static boolean hasDistinctVec3i(List<Vec3i> list) {
        int n = list.size();
        if (n <= 1) {
            return false;
        }
        Vec3i first = list.get(0);
        for (int i = 1; i < n; i++) {
            if (!first.equals(list.get(i))) {
                return true;
            }
        }
        return false;
    }

    public static List<BakedQuad> collectPartQuads(List<BlockStateModelPart> parts, Direction side) {
        int size = parts.size();
        if (size == 0) {
            return Collections.emptyList();
        }
        if (size == 1) {
            return parts.get(0).getQuads(side);
        }
        ArrayList<BakedQuad> out = null;
        for (int i = 0; i < size; i++) {
            List<BakedQuad> q = parts.get(i).getQuads(side);
            if (!q.isEmpty()) {
                if (out == null) {
                    out = new ArrayList<>(q.size());
                }
                out.addAll(q);
            }
        }
        return out == null ? Collections.emptyList() : out;
    }

    public static List<Pair<BakedColors, BakedQuad.MaterialInfo>> extractSpriteData(List<BakedQuad> quads) {
        int n = quads.size();
        if (n == 0) {
            return Collections.emptyList();
        }
        ArrayList<Pair<BakedColors, BakedQuad.MaterialInfo>> out = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            BakedQuad q = quads.get(i);
            out.add(Pair.of(q.bakedColors(), q.materialInfo()));
        }
        return out;
    }

    public static Set<BlockPos> getTreeZeroAlloc(BlockGetter level, BlockPos bottom, Predicate<BlockPos> inRange) {
        ArrayDeque<BlockPos> queue = new ArrayDeque<>();
        HashSet<BlockPos> tree = new HashSet<>();
        HashSet<BlockPos> seen = new HashSet<>();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        queue.add(bottom);
        while (!queue.isEmpty()) {
            BlockPos pos = queue.removeFirst();
            BlockState state = level.getBlockState(pos);
            if (TreeHelper.isTree(state) && inRange.test(pos)) {
                tree.add(pos);
                int px = pos.getX();
                int py = pos.getY();
                int pz = pos.getZ();
                for (int dx = -1; dx <= 1; dx++) {
                    for (int dy = -1; dy <= 1; dy++) {
                        for (int dz = -1; dz <= 1; dz++) {
                            cursor.set(px + dx, py + dy, pz + dz);
                            if (!seen.contains(cursor)) {
                                BlockPos imm = cursor.immutable();
                                seen.add(imm);
                                queue.add(imm);
                            }
                        }
                    }
                }
            }
        }
        return tree;
    }

    public static List<ConduitNetworkImpl> filterValidNetworks(Collection<ConduitNetworkImpl> networks) {
        if (networks.isEmpty()) {
            return Collections.emptyList();
        }
        ArrayList<ConduitNetworkImpl> out = new ArrayList<>(networks.size());
        for (ConduitNetworkImpl n : networks) {
            if (n.isValid() && !n.isEmpty()) {
                out.add(n);
            }
        }
        return out;
    }

    public static void syncNetworkChunks(
        Multimap<Long, ConduitNetworkImpl> networksByChunk,
        Multimap<ConduitNetworkImpl, Long> chunksByNetwork,
        ConduitNetworkImpl network
    ) {
        Collection<Long> knownChunks = chunksByNetwork.get(network);
        Set<Long> currentChunks = network.allChunks();
        if (!knownChunks.isEmpty()) {
            ArrayList<Long> removed = null;
            for (Long c : knownChunks) {
                if (!currentChunks.contains(c)) {
                    if (removed == null) {
                        removed = new ArrayList<>(4);
                    }
                    removed.add(c);
                }
            }
            if (removed != null) {
                for (int i = 0, n = removed.size(); i < n; i++) {
                    networksByChunk.remove(removed.get(i), network);
                }
            }
        }
        for (Long c : currentChunks) {
            if (!knownChunks.contains(c)) {
                networksByChunk.put(c, network);
            }
        }
        knownChunks.clear();
        knownChunks.addAll(currentChunks);
    }

    public static <T> T getFilterCap(ItemResource res, ItemCapability<T, ?> cap) {
        if (res == null || res.isEmpty()) {
            return null;
        }
        return res.toStack().getCapability(cap);
    }

    public static <K> void addInserted(Map<K, Integer> map, K key, int delta) {
        if (delta <= 0) {
            return;
        }
        Integer prev = map.get(key);
        map.put(key, prev == null ? delta : prev.intValue() + delta);
    }

    public static Field[] getCachedDeclaredFields(Class<?> cls) {
        Field[] cached = DECLARED_FIELDS_CACHE.get(cls);
        if (cached != null) {
            return cached;
        }
        Field[] fields = cls.getDeclaredFields();
        for (int i = 0; i < fields.length; i++) {
            fields[i].setAccessible(true);
        }
        Field[] prev = DECLARED_FIELDS_CACHE.putIfAbsent(cls, fields);
        return prev != null ? prev : fields;
    }

    public static int parsePositiveInt(String text) {
        return Math.max(1, Integer.parseInt(text));
    }

    public static <T> Set<T> unionWithSelf(T self, Set<T> others) {
        HashSet<T> set = new HashSet<>(others.size() + 1);
        set.add(self);
        set.addAll(others);
        return set;
    }

    public static Map.Entry<BlockHitResult, BlockPos> findClosestRayHit(
        Map<BlockHitResult, BlockPos> hits,
        Vec3 eye
    ) {
        Map.Entry<BlockHitResult, BlockPos> best = null;
        double bestDist = Double.POSITIVE_INFINITY;
        for (Map.Entry<BlockHitResult, BlockPos> e : hits.entrySet()) {
            BlockPos bp = e.getValue();
            double dx = (bp.getX() + 0.5) - eye.x;
            double dy = (bp.getY() + 0.5) - eye.y;
            double dz = (bp.getZ() + 0.5) - eye.z;
            double d = dx * dx + dy * dy + dz * dz;
            if (best == null || d < bestDist) {
                best = e;
                bestDist = d;
            }
        }
        return best;
    }

    public static void addDistinctVec3iPositions(
        List<Object> rendered,
        Map<Object, List<Vec3i>> offsets,
        Set<Vec3i> seen,
        List<Vec3i> outDuplicates
    ) {
        for (int i = 0, n = rendered.size(); i < n; i++) {
            List<Vec3i> list = offsets.get(rendered.get(i));
            if (list != null && !list.isEmpty()) {
                Vec3i first = list.get(0);
                if (!seen.add(first)) {
                    outDuplicates.add(first);
                }
            }
        }
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class TechAuditEnderIoPatcher implements Opcodes {
    static final String HELPER = "com/enderio/enderio/foundation/util/OalgoEnderIoAuditHelper";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_RESOURCE = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String DYE_COLOR = "net/minecraft/world/item/DyeColor";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String FACING_PROP = "net/minecraft/world/level/block/state/properties/BlockStateProperties";
    static final String CONDUIT_STATE_MODEL = "com/enderio/enderio/client/content/conduits/model/bundle/port/ConduitBlockStateModel";
    static final String PAINTED_STATE_MODEL = "com/enderio/enderio/client/content/paint/model/port/PaintedBlockStateModel";

    static int count = 0;

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Path helperCls = Path.of(args[3]);
        byte[] helperBytes = Files.readAllBytes(helperCls);
        verifyClass(helperBytes, HELPER);

        boolean checkOnly = "check".equals(mode);
        boolean allPatched = true;
        boolean anyUnpatched = false;
        Path existingHelper = inDir.resolve(HELPER + ".class");
        boolean helperNeedsWrite = !Files.exists(existingHelper) || isHelperAbiStale(Files.readAllBytes(existingHelper));
        if (helperNeedsWrite) {
            allPatched = false;
            anyUnpatched = true;
        }

        Map<String, byte[]> results = new LinkedHashMap<>();
        results.put(HELPER + ".class", helperBytes);

        String[] classes = {
            "com/enderio/enderio/content/machines/solar_panel/SolarPanelNode.class",
            "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork.class",
            "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class",
            "com/enderio/enderio/content/machines/farming_station/FarmingStationBlockEntity.class",
            "com/enderio/enderio/content/machines/obelisks/ObeliskBlockEntity.class",
            "com/enderio/enderio/content/machines/obelisks/aversion/AversionObeliskManager.class",
            "com/enderio/enderio/content/machines/obelisks/relocator/RelocatorObeliskManager.class",
            "com/enderio/enderio/content/machines/powered_spawner/MobSpawnTask.class",
            "com/enderio/enderio/content/machines/alloy/AlloySmeltingRecipeManager.class",
            "com/enderio/enderio/content/machines/slicer/SlicerRecipeManager.class",
            "com/enderio/enderio/content/storage/fluid_tank/FluidTankBlockEntity.class",
            "com/enderio/enderio/content/machines/niard/NiardBlockEntity.class",
            "com/enderio/enderio/foundation/soul/ShapedEntityStorageRecipe.class",
            "com/enderio/enderio/content/machines/soul_binder/SoulBindingRecipe.class",
            "com/enderio/enderio/content/storage/fluid_tank/FluidTankBlockItem.class",
            "com/enderio/enderio/content/cold_fire/ColdFireIgniter.class",
            "com/enderio/enderio/content/tools/LevitationStaffItem.class",
            "com/enderio/enderio/content/tools/PoweredToggledItem.class",
            "com/enderio/enderio/content/travel/TravelStaffItem.class",
            "com/enderio/enderio/content/tools/vials/VoidVialItem.class",
            "com/enderio/enderio/compat/jei/subtype/SoulBindableSubtypeInterpreter.class",
            "com/enderio/enderio/compat/curios/CuriosCompat.class",
            "com/enderio/enderio/content/filters/redstone/RedstoneTimerFilter$Component.class",
            "com/enderio/enderio/content/filters/redstone/RedstoneTimerFilterMenu.class",
            "com/enderio/enderio/content/filters/redstone/RedstoneCountFilterMenu.class",
            "com/enderio/core/common/util/ChunkBoundLookup.class",
            "com/enderio/enderio/client/content/conduits/model/bundle/port/ConduitBlockStateModel.class",
            "com/enderio/enderio/client/content/paint/model/port/PaintedBlockStateModel.class",
            "com/enderio/enderio/content/conduits/bundle/ConduitShape.class",
            "com/enderio/enderio/content/conduits/type/redstone/RedstoneConduitNetworkContext.class",
            "com/enderio/enderio/content/conduits/type/fluid/FluidConduitTicker.class",
            "com/enderio/enderio/content/conduits/type/item/ItemConduitTicker.class",
            "com/enderio/enderio/content/conduits/type/redstone/RedstoneConduitTicker.class",
            "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class",
            "com/enderio/enderio/content/conduits/network/ConduitNetworkImpl.class",
            "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity.class",
            "com/enderio/enderio/client/foundation/widgets/ioconfig/IOConfigOverlay.class",
            "com/enderio/enderio/client/content/machines/renderer/blockentity/CapacitorBankBER.class",
            "com/enderio/enderio/foundation/util/TreeHelper.class",
            "com/enderio/enderio/EnderIO.class",
            "com/enderio/enderio/content/conduits/probe/ConduitProbeItem.class",
        };

        int alreadyCount = 0;
        int patchedCount = 0;
        List<String> failures = new ArrayList<>();
        for (String entry : classes) {
            Path p = inDir.resolve(entry);
            byte[] orig = Files.readAllBytes(p);
            try {
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                boolean modified = applyTransform(entry, cn);
                if (!modified) {
                    alreadyCount++;
                    continue;
                }
                allPatched = false;
                anyUnpatched = true;
                if (!checkOnly) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyClass(out, entry);
                    results.put(entry, out);
                    patchedCount++;
                }
            } catch (Throwable ex) {
                failures.add(entry + " -> " + ex.getClass().getSimpleName() + ": " + ex.getMessage());
            }
        }
        if (!failures.isEmpty()) {
            for (String f : failures) System.err.println("FAIL: " + f);
            System.exit(2);
        }

        if (checkOnly) {
            if (!anyUnpatched) {
                System.out.println("PATCHED already=" + alreadyCount + "/" + classes.length + " helperAbi=OK");
                System.exit(0);
            } else {
                System.out.println("UNPATCHED already=" + alreadyCount + "/" + classes.length + " helperNeedsWrite=" + helperNeedsWrite);
                System.exit(1);
            }
        }

        if (patchedCount > 0 || helperNeedsWrite) {
            for (Map.Entry<String, byte[]> e : results.entrySet()) {
                Path dest = outDir.resolve(e.getKey());
                Files.createDirectories(dest.getParent());
                Files.write(dest, e.getValue());
            }
        }
        System.out.println("APPLIED patched=" + patchedCount + " helperUpdated=" + helperNeedsWrite + " already=" + alreadyCount + " total=" + classes.length + " edits=" + count);
    }

    static boolean isHelperAbiStale(byte[] helperBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(helperBytes).accept(cn, ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        boolean hasChunkCacheGetChunkNow = false;
        boolean hasRecipeHolderValue = false;
        boolean hasRecipeHolderInit = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi) {
                    if (SERVER_LEVEL.equals(mi.owner) && "getChunkNow".equals(mi.name)) {
                        return true;
                    }
                    if ("net/minecraft/world/item/crafting/RecipeHolder".equals(mi.owner)) {
                        if ("value".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                            return true;
                        }
                        if ("<init>".equals(mi.name) && "(Lnet/minecraft/resources/ResourceKey;Ljava/lang/Object;)V".equals(mi.desc)) {
                            return true;
                        }
                        if ("value".equals(mi.name) && "()Lnet/minecraft/world/item/crafting/Recipe;".equals(mi.desc)) {
                            hasRecipeHolderValue = true;
                        }
                        if ("<init>".equals(mi.name) && "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/world/item/crafting/Recipe;)V".equals(mi.desc)) {
                            hasRecipeHolderInit = true;
                        }
                    }
                    if ("net/minecraft/server/level/ServerChunkCache".equals(mi.owner)
                            && "getChunkNow".equals(mi.name)
                            && "(II)Lnet/minecraft/world/level/chunk/LevelChunk;".equals(mi.desc)) {
                        hasChunkCacheGetChunkNow = true;
                    }
                }
            }
        }
        return !(hasChunkCacheGetChunkNow && hasRecipeHolderValue && hasRecipeHolderInit);
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassNode cn = new ClassNode();
        try {
            new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        } catch (Throwable ex) {
            throw new IllegalStateException("CheckClassAdapter failed on " + name + ": " + ex.getMessage() + " at " + (ex.getStackTrace().length > 0 ? ex.getStackTrace()[0] : "?"), ex);
        }
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        throw new IllegalStateException("Method not found: " + cn.name + "#" + name + desc);
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean callsHelper(ClassNode cn, String helperMethod) {
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && HELPER.equals(mi.owner) && helperMethod.equals(mi.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean ensureEnumCacheField(ClassNode cn, String fieldName, String enumOwner, String enumArrayDesc) {
        if (hasField(cn, fieldName)) return false;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, fieldName, enumArrayDesc, null, null));
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(INVOKESTATIC, enumOwner, "values", "()" + enumArrayDesc, false));
            clinit.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, enumArrayDesc));
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(INVOKESTATIC, enumOwner, "values", "()" + enumArrayDesc, false));
            pre.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, enumArrayDesc));
            clinit.instructions.insert(pre);
        }
        count++;
        return true;
    }

    static boolean replaceEnumValues(ClassNode cn, String fieldName, String enumOwner, String enumArrayDesc, String onlyMethod) {
        boolean changed = ensureEnumCacheField(cn, fieldName, enumOwner, enumArrayDesc);
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            if (onlyMethod != null && !onlyMethod.equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESTATIC
                        && enumOwner.equals(mi.owner)
                        && "values".equals(mi.name)
                        && ("()" + enumArrayDesc).equals(mi.desc)) {
                    mn.instructions.set(mi, new FieldInsnNode(GETSTATIC, cn.name, fieldName, enumArrayDesc));
                    changed = true;
                    count++;
                }
                n = next;
            }
        }
        return changed;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static Object[] entryLocals(ClassNode cn, MethodNode mn) {
        List<Object> locals = new ArrayList<>();
        if ((mn.access & ACC_STATIC) == 0) {
            locals.add(cn.name);
        }
        for (Type t : Type.getArgumentTypes(mn.desc)) {
            switch (t.getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> locals.add(INTEGER);
                case Type.FLOAT -> locals.add(FLOAT);
                case Type.LONG -> locals.add(LONG);
                case Type.DOUBLE -> locals.add(DOUBLE);
                default -> locals.add(t.getInternalName());
            }
        }
        return locals.toArray();
    }

    static void prependNullEmptyGuard(ClassNode cn, MethodNode mn, int stackSlot, String stackOwner, String emptyMethod, int returnMode) {
        // returnMode: 0=RETURN, 1=ICONST_0 IRETURN, 2=ACONST_NULL ARETURN, 3=ALOAD stackSlot ARETURN
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        if (first instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == stackSlot) {
            AbstractInsnNode n2 = nextReal(vi.getNext());
            if (n2 instanceof JumpInsnNode j && j.getOpcode() == IFNULL) {
                return;
            }
        }
        LabelNode retLabel = new LabelNode();
        LabelNode contLabel = new LabelNode();
        Object[] locals = entryLocals(cn, mn);
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, stackSlot));
        guard.add(new JumpInsnNode(IFNULL, retLabel));
        guard.add(new VarInsnNode(ALOAD, stackSlot));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, stackOwner, emptyMethod, "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, contLabel));
        guard.add(retLabel);
        guard.add(new FrameNode(F_NEW, locals.length, locals, 0, new Object[0]));
        switch (returnMode) {
            case 0 -> guard.add(new InsnNode(RETURN));
            case 1 -> { guard.add(new InsnNode(ICONST_0)); guard.add(new InsnNode(IRETURN)); }
            case 2 -> { guard.add(new InsnNode(ACONST_NULL)); guard.add(new InsnNode(ARETURN)); }
            case 3 -> { guard.add(new VarInsnNode(ALOAD, stackSlot)); guard.add(new InsnNode(ARETURN)); }
            default -> throw new IllegalArgumentException();
        }
        guard.add(contLabel);
        guard.add(new FrameNode(F_NEW, locals.length, locals, 0, new Object[0]));
        mn.instructions.insert(guard);
        count++;
    }

    static boolean hasMarkerGuard(MethodNode mn, int stackSlot) {
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        if (first instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == stackSlot) {
            AbstractInsnNode n2 = nextReal(vi.getNext());
            return n2 instanceof JumpInsnNode j && j.getOpcode() == IFNULL;
        }
        return false;
    }

    static boolean hasAnyField(ClassNode cn, String name) {
        return hasField(cn, name);
    }

    static boolean applyTransform(String entry, ClassNode cn) throws Exception {
        return switch (entry) {
            case "com/enderio/enderio/content/machines/solar_panel/SolarPanelNode.class" -> patchSolarPanelNode(cn);
            case "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork.class" -> patchCapacitorBankNetwork(cn);
            case "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankSavedData.class" -> patchCapacitorBankSavedData(cn);
            case "com/enderio/enderio/content/machines/farming_station/FarmingStationBlockEntity.class" -> patchFarmingStation(cn);
            case "com/enderio/enderio/content/machines/obelisks/ObeliskBlockEntity.class" -> patchObelisk(cn);
            case "com/enderio/enderio/content/machines/obelisks/aversion/AversionObeliskManager.class" -> patchBlockPosContaining(cn, "onSpawnEvent");
            case "com/enderio/enderio/content/machines/obelisks/relocator/RelocatorObeliskManager.class" -> patchBlockPosContaining(cn, "onSpawnEvent");
            case "com/enderio/enderio/content/machines/powered_spawner/MobSpawnTask.class" -> patchMobSpawnTask(cn);
            case "com/enderio/enderio/content/machines/alloy/AlloySmeltingRecipeManager.class" -> patchAlloySmeltingRecipeManager(cn);
            case "com/enderio/enderio/content/machines/slicer/SlicerRecipeManager.class" -> patchSlicerRecipeManager(cn);
            case "com/enderio/enderio/content/storage/fluid_tank/FluidTankBlockEntity.class" -> patchFluidTankBE(cn);
            case "com/enderio/enderio/content/machines/niard/NiardBlockEntity.class" -> patchGuardOnly(cn, "acceptItemDrain", "(" + "L" + ITEM_STACK + ";" + ")Z", 1, ITEM_STACK, 1);
            case "com/enderio/enderio/foundation/soul/ShapedEntityStorageRecipe.class" -> patchShapedEntityStorageRecipe(cn);
            case "com/enderio/enderio/content/machines/soul_binder/SoulBindingRecipe.class" -> patchSoulBindingRecipe(cn);
            case "com/enderio/enderio/content/storage/fluid_tank/FluidTankBlockItem.class" -> patchGuardOnly(cn, "addCommonTooltips", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)V", 1, ITEM_STACK, 0);
            case "com/enderio/enderio/content/cold_fire/ColdFireIgniter.class" -> patchColdFireIgniter(cn);
            case "com/enderio/enderio/content/tools/LevitationStaffItem.class" -> patchLevitationStaff(cn);
            case "com/enderio/enderio/content/tools/PoweredToggledItem.class" -> patchGuardOnly(cn, "getBarWidth", "(Lnet/minecraft/world/item/ItemStack;)I", 1, ITEM_STACK, 1);
            case "com/enderio/enderio/content/travel/TravelStaffItem.class" -> patchGuardOnly(cn, "getBarWidth", "(Lnet/minecraft/world/item/ItemStack;)I", 1, ITEM_STACK, 1);
            case "com/enderio/enderio/content/tools/vials/VoidVialItem.class" -> patchVoidVial(cn);
            case "com/enderio/enderio/compat/jei/subtype/SoulBindableSubtypeInterpreter.class" -> patchGuardOnly(cn, "getSubtypeData", "(Lnet/minecraft/world/item/ItemStack;Lmezz/jei/api/ingredients/subtypes/UidContext;)Ljava/lang/Object;", 1, ITEM_STACK, 2);
            case "com/enderio/enderio/compat/curios/CuriosCompat.class" -> patchCuriosCompat(cn);
            case "com/enderio/enderio/content/filters/redstone/RedstoneTimerFilter$Component.class" -> patchRedstoneTimerComponent(cn);
            case "com/enderio/enderio/content/filters/redstone/RedstoneTimerFilterMenu.class" -> patchParsePositive(cn, "setTimer");
            case "com/enderio/enderio/content/filters/redstone/RedstoneCountFilterMenu.class" -> patchParsePositive(cn, "setCount");
            case "com/enderio/core/common/util/ChunkBoundLookup.class" -> patchChunkBoundLookup(cn);
            case "com/enderio/enderio/client/content/conduits/model/bundle/port/ConduitBlockStateModel.class" -> patchConduitBlockStateModel(cn);
            case "com/enderio/enderio/client/content/paint/model/port/PaintedBlockStateModel.class" -> patchPaintedBlockStateModel(cn);
            case "com/enderio/enderio/content/conduits/bundle/ConduitShape.class" -> patchConduitShape(cn);
            case "com/enderio/enderio/content/conduits/type/redstone/RedstoneConduitNetworkContext.class" -> patchRedstoneContext(cn);
            case "com/enderio/enderio/content/conduits/type/fluid/FluidConduitTicker.class" -> patchFluidConduitTicker(cn);
            case "com/enderio/enderio/content/conduits/type/item/ItemConduitTicker.class" -> patchItemConduitTicker(cn);
            case "com/enderio/enderio/content/conduits/type/redstone/RedstoneConduitTicker.class" -> patchRedstoneConduitTicker(cn);
            case "com/enderio/enderio/content/conduits/network/ConduitNetworkSavedData.class" -> patchConduitNetworkSavedData(cn);
            case "com/enderio/enderio/content/conduits/network/ConduitNetworkImpl.class" -> patchConduitNetworkImpl(cn);
            case "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity.class" -> patchConduitBundleBE(cn);
            case "com/enderio/enderio/client/foundation/widgets/ioconfig/IOConfigOverlay.class" -> patchIOConfigOverlay(cn);
            case "com/enderio/enderio/client/content/machines/renderer/blockentity/CapacitorBankBER.class" -> patchCapacitorBankBER(cn);
            case "com/enderio/enderio/foundation/util/TreeHelper.class" -> patchTreeHelper(cn);
            case "com/enderio/enderio/EnderIO.class" -> patchEnderIO(cn);
            case "com/enderio/enderio/content/conduits/probe/ConduitProbeItem.class" -> patchConduitProbeItem(cn);
            default -> throw new IllegalArgumentException("Unhandled entry: " + entry);
        };
    }

    static boolean patchGuardOnly(ClassNode cn, String name, String desc, int slot, String owner, int retMode) {
        MethodNode mn = findMethod(cn, name, desc);
        if (hasMarkerGuard(mn, slot)) return false;
        prependNullEmptyGuard(cn, mn, slot, owner, "isEmpty", retMode);
        return true;
    }

    static boolean patchColdFireIgniter(ClassNode cn) {
        boolean m = false;
        m |= patchGuardOnly(cn, "isBarVisible", "(Lnet/minecraft/world/item/ItemStack;)Z", 1, ITEM_STACK, 1);
        m |= patchGuardOnly(cn, "getBarWidth", "(Lnet/minecraft/world/item/ItemStack;)I", 1, ITEM_STACK, 1);
        m |= patchGuardOnly(cn, "appendHoverText", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/item/component/TooltipDisplay;Ljava/util/function/Consumer;Lnet/minecraft/world/item/TooltipFlag;)V", 1, ITEM_STACK, 0);
        return m;
    }

    static boolean patchLevitationStaff(ClassNode cn) {
        boolean m = false;
        m |= patchGuardOnly(cn, "hasCharge", "(Lnet/minecraft/world/item/ItemStack;)Z", 1, ITEM_STACK, 1);
        m |= patchGuardOnly(cn, "consumeCharge", "(Lnet/minecraft/world/item/ItemStack;)V", 1, ITEM_STACK, 0);
        m |= patchGuardOnly(cn, "setFullCharge", "(Lnet/minecraft/world/item/ItemStack;)V", 1, ITEM_STACK, 0);
        return m;
    }

    static boolean patchVoidVial(ClassNode cn) {
        boolean m = false;
        m |= patchGuardOnly(cn, "isFilled", "(Lnet/minecraft/world/item/ItemStack;)Z", 0, ITEM_STACK, 1);
        m |= patchGuardOnly(cn, "finishUsingItem", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/world/item/ItemStack;", 1, ITEM_STACK, 3);
        m |= patchGuardOnly(cn, "getBarWidth", "(Lnet/minecraft/world/item/ItemStack;)I", 1, ITEM_STACK, 1);
        m |= patchGuardOnly(cn, "appendHoverText", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/item/component/TooltipDisplay;Ljava/util/function/Consumer;Lnet/minecraft/world/item/TooltipFlag;)V", 1, ITEM_STACK, 0);
        return m;
    }

    // 1 + 24: SolarPanelNode
    static boolean patchSolarPanelNode(ClassNode cn) {
        boolean changed = false;
        MethodNode add = findMethod(cn, "addEnergyToNetwork", "(I)V");
        for (AbstractInsnNode n = add.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && cn.name.equals(mi.owner)
                    && "addEnergy".equals(mi.name)
                    && "(I)I".equals(mi.desc)) {
                AbstractInsnNode op = nextReal(mi.getNext());
                if (op != null && op.getOpcode() == ISUB) {
                    AbstractInsnNode store = nextReal(op.getNext());
                    if (store instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == 2) {
                        add.instructions.set(op, new InsnNode(IADD));
                        // Early exit when energyInserted >= energy
                        // Find enclosing loop exit label by checking GOTO back to loop head
                        AbstractInsnNode jmpBack = nextReal(store.getNext());
                        if (jmpBack instanceof JumpInsnNode g && g.getOpcode() == GOTO) {
                            // Find the loop condition IF_ICMPGE / IFEQ exit target
                            LabelNode exitTarget = null;
                            for (AbstractInsnNode scan = g.label; scan != null && scan != store; scan = scan.getNext()) {
                                if (scan instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                                    exitTarget = j.label;
                                    break;
                                }
                            }
                            if (exitTarget != null) {
                                InsnList br = new InsnList();
                                br.add(new VarInsnNode(ILOAD, 2));
                                br.add(new VarInsnNode(ILOAD, 1));
                                br.add(new JumpInsnNode(IF_ICMPGE, exitTarget));
                                add.instructions.insert(store, br);
                            }
                        }
                        changed = true;
                        count++;
                        break;
                    }
                }
            }
        }
        // distributeEnergy: replace stream().mapMulti(...).collect(Collectors.toSet())
        MethodNode dist = findMethod(cn, "distributeEnergy", "()V");
        if (!callsHelper(cn, "oalgo$collectTargets")) {
            // Check if stream() exists inside distributeEnergy
            AbstractInsnNode streamCall = null;
            for (AbstractInsnNode n = dist.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name)) {
                    streamCall = n;
                    break;
                }
            }
            if (streamCall != null) {
                // Find Collectors.toSet() -> collect(...)
                AbstractInsnNode collectCall = null;
                for (AbstractInsnNode n = streamCall; n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "collect".equals(mi.name)) {
                        collectCall = n;
                        break;
                    }
                }
                if (collectCall != null) {
                    AbstractInsnNode checkCast = nextReal(collectCall.getNext());
                    // Remove streamCall through collectCall (stack has Set<SolarPanelNode> right before streamCall)
                    AbstractInsnNode cur = streamCall;
                    AbstractInsnNode stop = collectCall.getNext();
                    while (cur != null && cur != stop) {
                        AbstractInsnNode nxt = cur.getNext();
                        dist.instructions.remove(cur);
                        cur = nxt;
                    }
                    AbstractInsnNode anchor = (checkCast instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "java/util/Set".equals(ti.desc))
                            ? checkCast : stop;
                    dist.instructions.insertBefore(anchor, new MethodInsnNode(
                        INVOKESTATIC, cn.name, "oalgo$collectTargets", "(Ljava/util/Set;)Ljava/util/Set;", false));
                    if (anchor == checkCast) {
                        dist.instructions.remove(checkCast);
                    }
                    // Add private static Set oalgo$collectTargets(Set nodes) directly on SolarPanelNode
                    MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$collectTargets", "(Ljava/util/Set;)Ljava/util/Set;", null, null);
                    LabelNode loopHead = new LabelNode();
                    LabelNode loopEnd = new LabelNode();
                    m.instructions.add(new TypeInsnNode(NEW, "java/util/HashSet"));
                    m.instructions.add(new InsnNode(DUP));
                    m.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
                    m.instructions.add(new VarInsnNode(ASTORE, 1));
                    m.instructions.add(new VarInsnNode(ALOAD, 0));
                    m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
                    m.instructions.add(new VarInsnNode(ASTORE, 2));
                    m.instructions.add(loopHead);
                    m.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"java/util/Set", "java/util/HashSet", "java/util/Iterator"}, 0, new Object[0]));
                    m.instructions.add(new VarInsnNode(ALOAD, 2));
                    m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    m.instructions.add(new JumpInsnNode(IFEQ, loopEnd));
                    m.instructions.add(new VarInsnNode(ALOAD, 2));
                    m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    m.instructions.add(new TypeInsnNode(CHECKCAST, cn.name));
                    m.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "blockEntity", "Lcom/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity;"));
                    m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "com/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity", "getValidPushTargets", "()Ljava/util/Set;", false));
                    m.instructions.add(new VarInsnNode(ASTORE, 3));
                    m.instructions.add(new VarInsnNode(ALOAD, 1));
                    m.instructions.add(new VarInsnNode(ALOAD, 3));
                    m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
                    m.instructions.add(new InsnNode(POP));
                    m.instructions.add(new JumpInsnNode(GOTO, loopHead));
                    m.instructions.add(loopEnd);
                    m.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"java/util/Set", "java/util/HashSet", "java/util/Iterator"}, 0, new Object[0]));
                    m.instructions.add(new VarInsnNode(ALOAD, 1));
                    m.instructions.add(new InsnNode(ARETURN));
                    cn.methods.add(m);
                    changed = true;
                    count++;
                }
            }
        }
        return changed;
    }

    // 2 + 3 + 4: CapacitorBankNetwork
    static boolean patchCapacitorBankNetwork(ClassNode cn) {
        boolean changed = false;
        String journal = "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork$EnergyJournal";
        for (String mname : new String[]{"receiveEnergy", "extractEnergy"}) {
            MethodNode mn = findMethod(cn, mname, "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && journal.equals(mi.owner)
                        && "createSnapshot".equals(mi.name)
                        && "()Ljava/lang/Long;".equals(mi.desc)) {
                    AbstractInsnNode pop = nextReal(mi.getNext());
                    if (pop != null && pop.getOpcode() == POP) {
                        mn.instructions.insertBefore(mi, new VarInsnNode(ALOAD, 4));
                        mn.instructions.set(mi, new MethodInsnNode(INVOKEVIRTUAL, journal, "updateSnapshots", "(Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)V", false));
                        mn.instructions.remove(pop);
                        changed = true;
                        count++;
                        break;
                    }
                }
            }
        }
        // onMerged: new ChunkPos(pos.getX(), pos.getZ()) -> ChunkPos.containing(pos)
        MethodNode onMerged = findMethod(cn, "onMerged", "(Lcom/enderio/enderio/content/machines/capacitor_bank/CapacitorBankNetwork;)V");
        for (AbstractInsnNode n = onMerged.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && CHUNK_POS.equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                AbstractInsnNode aloadN = nextReal(dup.getNext());
                AbstractInsnNode getPos1 = nextReal(aloadN.getNext());
                AbstractInsnNode getX = nextReal(getPos1.getNext());
                AbstractInsnNode aloadN2 = nextReal(getX.getNext());
                AbstractInsnNode getPos2 = nextReal(aloadN2.getNext());
                AbstractInsnNode getZ = nextReal(getPos2.getNext());
                AbstractInsnNode init = nextReal(getZ.getNext());
                if (init instanceof MethodInsnNode mi && CHUNK_POS.equals(mi.owner) && "<init>".equals(mi.name) && "(II)V".equals(mi.desc)) {
                    onMerged.instructions.remove(ti);
                    onMerged.instructions.remove(dup);
                    onMerged.instructions.remove(getX);
                    onMerged.instructions.remove(aloadN2);
                    onMerged.instructions.remove(getPos2);
                    onMerged.instructions.remove(getZ);
                    onMerged.instructions.set(init, new MethodInsnNode(INVOKESTATIC, CHUNK_POS, "containing", "(L" + BLOCK_POS + ";)L" + CHUNK_POS + ";", false));
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        // onGraphSplit: energy * n.getTotalMaxEnergyStored() / capacity -> OalgoEnderIoAuditHelper.scaleLong(energy, n.getTotalMaxEnergyStored(), capacity)
        MethodNode split = findMethod(cn, "onGraphSplit", "(Ljava/util/Set;)V");
        for (AbstractInsnNode n = split.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == LMUL) {
                AbstractInsnNode lloadCap = nextReal(n.getNext());
                AbstractInsnNode ldiv = nextReal(lloadCap != null ? lloadCap.getNext() : null);
                if (ldiv != null && ldiv.getOpcode() == LDIV) {
                    split.instructions.remove(n);
                    split.instructions.set(ldiv, new MethodInsnNode(INVOKESTATIC, HELPER, "scaleLong", "(JJJ)J", false));
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        return changed;
    }

    // 23: CapacitorBankSavedData
    static boolean patchCapacitorBankSavedData(ClassNode cn) {
        MethodNode tick = findMethod(cn, "tick", "(L" + SERVER_LEVEL + ";)V");
        AbstractInsnNode first = nextReal(tick.instructions.getFirst());
        if (first instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
            AbstractInsnNode n2 = nextReal(vi.getNext());
            AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
            if (n2 instanceof FieldInsnNode fi && "networks".equals(fi.name)
                    && n3 instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)) {
                return false; // already patched
            }
        }
        boolean changed = false;
        // Replace this.networks.stream().toList() with new ArrayList(this.networks)
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode toList = nextReal(mi.getNext());
                if (toList instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    rep.add(new InsnNode(DUP));
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new FieldInsnNode(GETFIELD, cn.name, "networks", "Ljava/util/Set;"));
                    rep.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
                    // Remove preceding aload 0; getfield networks
                    AbstractInsnNode gf = prevReal(mi.getPrevious());
                    AbstractInsnNode al = prevReal(gf.getPrevious());
                    tick.instructions.insertBefore(al, rep);
                    tick.instructions.remove(al);
                    tick.instructions.remove(gf);
                    tick.instructions.remove(mi);
                    tick.instructions.remove(toList);
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        // Early return if networks.isEmpty()
        LabelNode cont = new LabelNode();
        Object[] locals = entryLocals(cn, tick);
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(ALOAD, 0));
        pre.add(new FieldInsnNode(GETFIELD, cn.name, "networks", "Ljava/util/Set;"));
        pre.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(IFEQ, cont));
        pre.add(new InsnNode(RETURN));
        pre.add(cont);
        pre.add(new FrameNode(F_NEW, locals.length, locals, 0, new Object[0]));
        tick.instructions.insert(pre);
        count++;
        return true;
    }

    // 5: FarmingStationBlockEntity
    static boolean patchFarmingStation(ClassNode cn) {
        boolean changed = false;
        MethodNode hd = findMethod(cn, "handleDrops", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/neoforged/neoforge/transfer/item/ItemResource;)Z");
        // Guard this.level instanceof ServerLevel at top
        AbstractInsnNode first = nextReal(hd.instructions.getFirst());
        if (!(first instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0 && nextReal(vi.getNext()) instanceof FieldInsnNode fi && "level".equals(fi.name))) {
            LabelNode okLevel = new LabelNode();
            Object[] locals = entryLocals(cn, hd);
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(ALOAD, 0));
            pre.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
            pre.add(new TypeInsnNode(INSTANCEOF, SERVER_LEVEL));
            pre.add(new JumpInsnNode(IFNE, okLevel));
            pre.add(new InsnNode(ICONST_0));
            pre.add(new InsnNode(IRETURN));
            pre.add(okLevel);
            pre.add(new FrameNode(F_NEW, locals.length, locals, 0, new Object[0]));
            hd.instructions.insert(pre);
            changed = true;
            count++;
        }
        // Guard this.boundSoul.entityType().builtInRegistryHolder().getData(EIODataMaps.FARM_SOUL) with hasEntity()
        for (AbstractInsnNode n = hd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "com/enderio/enderio/api/soul/Soul".equals(mi.owner) && "entityType".equals(mi.name)) {
                AbstractInsnNode getFieldSoul = prevReal(mi.getPrevious());
                AbstractInsnNode aload0 = prevReal(getFieldSoul.getPrevious());
                AbstractInsnNode prevCheck = prevReal(aload0.getPrevious());
                if (prevCheck instanceof MethodInsnNode pm && "hasEntity".equals(pm.name)) {
                    break;
                }
                AbstractInsnNode brh = nextReal(mi.getNext());
                AbstractInsnNode getDataField = nextReal(brh.getNext());
                AbstractInsnNode getData = nextReal(getDataField.getNext());
                AbstractInsnNode cast = nextReal(getData.getNext());
                AbstractInsnNode store = nextReal(cast.getNext());
                if (store instanceof VarInsnNode sv && sv.getOpcode() == ASTORE) {
                    int soulDataVar = sv.var;
                    LabelNode noSoul = new LabelNode();
                    LabelNode afterSoul = new LabelNode();
                    // Check exact locals before soulData store: compute frame via Analyzer
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(ALOAD, 0));
                    pre.add(new FieldInsnNode(GETFIELD, cn.name, "boundSoul", "Lcom/enderio/enderio/api/soul/Soul;"));
                    pre.add(new MethodInsnNode(INVOKEVIRTUAL, "com/enderio/enderio/api/soul/Soul", "hasEntity", "()Z", false));
                    pre.add(new JumpInsnNode(IFEQ, noSoul));
                    hd.instructions.insertBefore(aload0, pre);
                    InsnList post = new InsnList();
                    post.add(new JumpInsnNode(GOTO, afterSoul));
                    post.add(noSoul);
                    // Locals at this point: this, plant, pos, soil, be, resource, dummy (ItemStack)
                    post.add(new FrameNode(F_NEW, 7, new Object[]{
                        cn.name,
                        "net/minecraft/world/level/block/state/BlockState",
                        BLOCK_POS,
                        BLOCK_POS,
                        "net/minecraft/world/level/block/entity/BlockEntity",
                        ITEM_RESOURCE,
                        ITEM_STACK
                    }, 0, new Object[0]));
                    post.add(new InsnNode(ACONST_NULL));
                    post.add(afterSoul);
                    post.add(new FrameNode(F_NEW, 7, new Object[]{
                        cn.name,
                        "net/minecraft/world/level/block/state/BlockState",
                        BLOCK_POS,
                        BLOCK_POS,
                        "net/minecraft/world/level/block/entity/BlockEntity",
                        ITEM_RESOURCE,
                        ITEM_STACK
                    }, 1, new Object[]{"com/enderio/enderio/foundation/datamap/FarmSoul"}));
                    hd.instructions.insertBefore(store, post);
                    changed = true;
                    count++;
                }
                break;
            }
        }
        // clientTick: null-guard this.level
        MethodNode ct = findMethod(cn, "clientTick", "()V");
        AbstractInsnNode ctFirst = nextReal(ct.instructions.getFirst());
        if (ctFirst instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
            AbstractInsnNode fi = nextReal(vi.getNext());
            AbstractInsnNode call = nextReal(fi.getNext());
            if (call instanceof MethodInsnNode mi && "isClientSide".equals(mi.name)) {
                LabelNode ret = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(ALOAD, 0));
                pre.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
                pre.add(new JumpInsnNode(IFNONNULL, ret));
                pre.add(new InsnNode(RETURN));
                pre.add(ret);
                pre.add(new FrameNode(F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
                ct.instructions.insert(pre);
                changed = true;
                count++;
            }
        }
        return changed;
    }

    // 6: ObeliskBlockEntity.preRemoveSideEffects
    static boolean patchObelisk(ClassNode cn) {
        MethodNode mn = findMethod(cn, "preRemoveSideEffects", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && SERVER_LEVEL.equals(ti.desc)) {
                return false;
            }
        }
        // Insert after super.preRemoveSideEffects(pos, state): if (!(this.level instanceof ServerLevel)) return;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL && "preRemoveSideEffects".equals(mi.name)) {
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(ALOAD, 0));
                guard.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
                guard.add(new TypeInsnNode(INSTANCEOF, SERVER_LEVEL));
                guard.add(new JumpInsnNode(IFNE, ok));
                guard.add(new InsnNode(RETURN));
                guard.add(ok);
                guard.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, BLOCK_POS, "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[0]));
                mn.instructions.insert(mi, guard);
                count++;
                return true;
            }
        }
        throw new IllegalStateException("Anchor not found in ObeliskBlockEntity#preRemoveSideEffects");
    }

    // 12: new BlockPos((int)x, (int)y, (int)z) -> BlockPos.containing(x, y, z)
    static boolean patchBlockPosContaining(ClassNode cn, String methodName) {
        MethodNode mn = findMethod(cn, methodName, null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && BLOCK_POS.equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti.getNext());
                if (dup == null || dup.getOpcode() != DUP) continue;
                // Collect D2I instructions until <init>(III)V
                List<AbstractInsnNode> d2is = new ArrayList<>();
                AbstractInsnNode scan = dup.getNext();
                MethodInsnNode init = null;
                int steps = 0;
                while (scan != null && steps < 25) {
                    if (scan.getOpcode() == D2I) d2is.add(scan);
                    if (scan instanceof MethodInsnNode mi && BLOCK_POS.equals(mi.owner) && "<init>".equals(mi.name) && "(III)V".equals(mi.desc)) {
                        init = mi;
                        break;
                    }
                    scan = scan.getNext();
                    steps++;
                }
                if (init != null && d2is.size() == 3) {
                    mn.instructions.remove(ti);
                    mn.instructions.remove(dup);
                    for (AbstractInsnNode d : d2is) mn.instructions.remove(d);
                    mn.instructions.set(init, new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "containing", "(DDD)L" + BLOCK_POS + ";", false));
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        return changed;
    }

    // 12 + 27: MobSpawnTask
    static boolean patchMobSpawnTask(ClassNode cn) {
        boolean changed = patchBlockPosContaining(cn, "trySpawnEntity");
        MethodNode isClear = findMethod(cn, "isAreaClear", "()Z");
        if (!callsHelper(cn, "countPoweredSpawners")) {
            AbstractInsnNode bcs = null;
            for (AbstractInsnNode n = isClear.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && BLOCK_POS.equals(mi.owner) && "betweenClosedStream".equals(mi.name)) {
                    bcs = n;
                    break;
                }
            }
            if (bcs != null) {
                AbstractInsnNode cnt = null;
                for (AbstractInsnNode n = bcs; n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "count".equals(mi.name)) {
                        cnt = n;
                        break;
                    }
                }
                if (cnt != null) {
                    // On stack before bcs: AABB range (local 1). Remove bcs..cnt and emit:
                    //   pop (AABB) -> aload_0; getfield blockEntity; getfield/invokevirtual getLevel(); checkcast ServerLevel; aload_1; invokestatic HELPER.countPoweredSpawners; i2l
                    InsnList rep = new InsnList();
                    rep.add(new InsnNode(POP));
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new FieldInsnNode(GETFIELD, cn.name, "blockEntity", "Lcom/enderio/enderio/content/machines/powered_spawner/PoweredSpawnerBlockEntity;"));
                    rep.add(new MethodInsnNode(INVOKEVIRTUAL, "com/enderio/enderio/content/machines/powered_spawner/PoweredSpawnerBlockEntity", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
                    rep.add(new TypeInsnNode(CHECKCAST, SERVER_LEVEL));
                    rep.add(new VarInsnNode(ALOAD, 1));
                    rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "countPoweredSpawners", "(L" + SERVER_LEVEL + ";Lnet/minecraft/world/phys/AABB;)I", false));
                    rep.add(new InsnNode(I2L));
                    isClear.instructions.insertBefore(bcs, rep);
                    AbstractInsnNode cur = bcs;
                    AbstractInsnNode stop = cnt.getNext();
                    while (cur != null && cur != stop) {
                        AbstractInsnNode nxt = cur.getNext();
                        isClear.instructions.remove(cur);
                        cur = nxt;
                    }
                    changed = true;
                    count++;
                }
            }
        }
        return changed;
    }

    // 25: AlloySmeltingRecipeManager
    static boolean patchAlloySmeltingRecipeManager(ClassNode cn) {
        if (callsHelper(cn, "findSmeltingRecipe")) return false;
        MethodNode mn = findMethod(cn, "findRecipe", "(Lnet/minecraft/world/item/crafting/RecipeMap;Lcom/enderio/enderio/content/machines/alloy/AlloySmeltingRecipe$Input;Lnet/minecraft/world/level/Level;)Ljava/util/Optional;");
        AbstractInsnNode byType = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/crafting/RecipeMap".equals(mi.owner) && "byType".equals(mi.name)) {
                byType = n;
                break;
            }
        }
        if (byType == null) throw new IllegalStateException("byType anchor not found in AlloySmeltingRecipeManager#findRecipe");
        AbstractInsnNode findFirst = null;
        for (AbstractInsnNode n = byType; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "findFirst".equals(mi.name)) {
                findFirst = n;
                break;
            }
        }
        if (findFirst == null) throw new IllegalStateException("findFirst anchor not found");
        // Before byType: aload_0; getstatic SMELTING. Replace aload_0..findFirst with helper call.
        AbstractInsnNode getStaticSmelt = prevReal(byType.getPrevious());
        AbstractInsnNode aload0 = prevReal(getStaticSmelt.getPrevious());
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new FieldInsnNode(GETSTATIC, cn.name, "WRAPPERS", "Ljava/util/concurrent/ConcurrentMap;"));
        rep.add(new VarInsnNode(ALOAD, 1));
        rep.add(new VarInsnNode(ALOAD, 2));
        rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "findSmeltingRecipe",
            "(Lnet/minecraft/world/item/crafting/RecipeMap;Ljava/util/Map;Lcom/enderio/enderio/content/machines/alloy/AlloySmeltingRecipe$Input;Lnet/minecraft/world/level/Level;)Ljava/util/Optional;",
            false));
        mn.instructions.insertBefore(aload0, rep);
        AbstractInsnNode cur = aload0;
        AbstractInsnNode stop = findFirst.getNext();
        while (cur != null && cur != stop) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        count++;
        return true;
    }

    // 14: SlicerRecipeManager
    static boolean patchSlicerRecipeManager(ClassNode cn) {
        boolean changed = false;
        MethodNode isValid = findMethod(cn, "isSlicerValid", "(Lnet/minecraft/world/item/ItemStack;I)Z");
        AbstractInsnNode first = nextReal(isValid.instructions.getFirst());
        if (!(first instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 1)) {
            LabelNode bad = new LabelNode();
            LabelNode ok = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(ILOAD, 1));
            pre.add(new JumpInsnNode(IFLT, bad));
            pre.add(new VarInsnNode(ILOAD, 1));
            pre.add(new FieldInsnNode(GETSTATIC, cn.name, "ITEMS", "Ljava/util/List;"));
            pre.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            pre.add(new JumpInsnNode(IF_ICMPLT, ok));
            pre.add(bad);
            pre.add(new FrameNode(F_NEW, 2, new Object[]{ITEM_STACK, INTEGER}, 0, new Object[0]));
            pre.add(new InsnNode(ICONST_0));
            pre.add(new InsnNode(IRETURN));
            pre.add(ok);
            pre.add(new FrameNode(F_NEW, 2, new Object[]{ITEM_STACK, INTEGER}, 0, new Object[0]));
            isValid.instructions.insert(pre);
            changed = true;
            count++;
        }
        MethodNode ccr = findMethod(cn, "checkCacheRebuild", "()V");
        for (AbstractInsnNode n = ccr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getCurrentServer".equals(mi.name)) {
                AbstractInsnNode next = nextReal(mi.getNext());
                if (next != null && next.getOpcode() == DUP && nextReal(next.getNext()) instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) break;
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(DUP));
                g.add(new JumpInsnNode(IFNONNULL, ok));
                g.add(new InsnNode(POP));
                g.add(new InsnNode(RETURN));
                g.add(ok);
                g.add(new FrameNode(F_NEW, 0, new Object[0], 1, new Object[]{"net/minecraft/server/MinecraftServer"}));
                ccr.instructions.insert(mi, g);
                changed = true;
                count++;
                break;
            }
        }
        return changed;
    }

    // 8 + 26: FluidTankBlockEntity
    static boolean patchFluidTankBE(ClassNode cn) {
        boolean changed = false;
        for (String[] spec : new String[][]{
            {"acceptItemFill", "EMPTY"},
            {"acceptItemDrain", "FILL"}
        }) {
            MethodNode mn = findMethod(cn, spec[0], "(L" + ITEM_RESOURCE + ";)Z");
            if (!hasMarkerGuard(mn, 1)) {
                prependNullEmptyGuard(cn, mn, 1, ITEM_RESOURCE, "isEmpty", 1);
                changed = true;
            }
            // Also guard this.level != null in acceptItemDrain before registryAccess?
            // Replace double stream: serverLevel.recipeAccess().recipeMap().byType(...).stream().toList() ... anyMatch(...)
            AbstractInsnNode stream1 = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                    stream1 = n;
                    break;
                }
            }
            if (stream1 != null) {
                AbstractInsnNode anyMatch = null;
                for (AbstractInsnNode n = stream1; n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "anyMatch".equals(mi.name)) {
                        anyMatch = n;
                        break;
                    }
                }
                if (anyMatch != null) {
                    // Right before stream1 is byType(RecipeType) returning Collection:
                    //   getstatic EIORecipeTypes.TANK; invokevirtual DeferredHolder.get(); checkcast RecipeType; invokevirtual RecipeMap.byType(...)
                    AbstractInsnNode byType = prevReal(stream1.getPrevious());
                    AbstractInsnNode checkCast = prevReal(byType.getPrevious());
                    AbstractInsnNode getCall = prevReal(checkCast.getPrevious());
                    AbstractInsnNode getTankField = prevReal(getCall.getPrevious());
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(GETSTATIC, "com/enderio/enderio/init/EIORecipeTypes", "TANK", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
                    rep.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
                    rep.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeType"));
                    rep.add(new FieldInsnNode(GETSTATIC, "com/enderio/enderio/content/storage/fluid_tank/TankRecipe$Mode", spec[1], "Lcom/enderio/enderio/content/storage/fluid_tank/TankRecipe$Mode;"));
                    rep.add(new VarInsnNode(ALOAD, "acceptItemFill".equals(spec[0]) ? 2 : 3));
                    rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "hasMatchingTankRecipe",
                        "(Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Lcom/enderio/enderio/content/storage/fluid_tank/TankRecipe$Mode;L" + ITEM_STACK + ";)Z",
                        false));
                    mn.instructions.insertBefore(getTankField, rep);
                    AbstractInsnNode cur = getTankField;
                    AbstractInsnNode stop = anyMatch.getNext();
                    while (cur != null && cur != stop) {
                        AbstractInsnNode nxt = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nxt;
                    }
                    changed = true;
                    count++;
                }
            }
        }
        return changed;
    }

    static LabelNode findOrCreateLabelBefore(MethodNode mn, AbstractInsnNode insn, Object[] frameLocals) {
        // Walk backwards across LineNumberNode / FrameNode to reuse an existing LabelNode at this exact offset
        AbstractInsnNode k = insn.getPrevious();
        while (k != null && (k instanceof LineNumberNode || k instanceof FrameNode || k instanceof LabelNode)) {
            if (k instanceof LabelNode ln) {
                return ln;
            }
            k = k.getPrevious();
        }
        LabelNode ln = new LabelNode();
        AbstractInsnNode anchor = insn;
        while (anchor.getPrevious() instanceof FrameNode || anchor.getPrevious() instanceof LineNumberNode) {
            anchor = anchor.getPrevious();
        }
        mn.instructions.insertBefore(anchor, ln);
        boolean hasFrame = false;
        for (AbstractInsnNode c = ln.getNext(); c != null && (c instanceof LineNumberNode || c instanceof FrameNode || c instanceof LabelNode); c = c.getNext()) {
            if (c instanceof FrameNode) { hasFrame = true; break; }
        }
        if (!hasFrame && frameLocals != null) {
            mn.instructions.insert(ln, new FrameNode(F_NEW, frameLocals.length, frameLocals, 0, new Object[0]));
        }
        return ln;
    }

    // 8: ShapedEntityStorageRecipe#getItemStoringEntity
    static boolean patchShapedEntityStorageRecipe(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getItemStoringEntity", "(Lnet/minecraft/world/item/crafting/CraftingInput;)Ljava/util/Optional;");
        if (callsMethod(mn, ITEM_STACK, "isEmpty")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/neoforged/neoforge/transfer/access/ItemAccess".equals(mi.owner) && "forStack".equals(mi.name)) {
                AbstractInsnNode aloadStack = prevReal(mi.getPrevious());
                if (aloadStack instanceof VarInsnNode vi && vi.getOpcode() == ALOAD) {
                    int stackVar = vi.var;
                    LabelNode incLabel = null;
                    for (AbstractInsnNode s = mi; s != null; s = s.getNext()) {
                        if (s instanceof IincInsnNode ii && ii.var == 2) {
                            incLabel = findOrCreateLabelBefore(mn, s, new Object[]{cn.name, "net/minecraft/world/item/crafting/CraftingInput", INTEGER});
                            break;
                        }
                    }
                    if (incLabel != null) {
                        LabelNode nonEmpty = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, stackVar));
                        g.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                        g.add(new JumpInsnNode(IFEQ, nonEmpty));
                        g.add(new JumpInsnNode(GOTO, incLabel));
                        g.add(nonEmpty);
                        g.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/item/crafting/CraftingInput", INTEGER, ITEM_STACK}, 0, new Object[0]));
                        mn.instructions.insertBefore(aloadStack, g);
                        count++;
                        return true;
                    }
                }
            }
        }
        throw new IllegalStateException("forStack anchor not found in ShapedEntityStorageRecipe");
    }

    // 8: SoulBindingRecipe#craft
    static boolean patchSoulBindingRecipe(ClassNode cn) {
        MethodNode mn = findMethod(cn, "craft", "(Lcom/enderio/enderio/content/machines/soul_binder/SoulBindingRecipe$Input;Lnet/minecraft/core/RegistryAccess;)Ljava/util/List;");
        if (callsMethod(mn, ITEM_STACK, "isEmpty")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/neoforged/neoforge/transfer/access/ItemAccess".equals(mi.owner) && "forStack".equals(mi.name)) {
                AbstractInsnNode aloadVial = prevReal(mi.getPrevious());
                Object[] locals = {
                    cn.name,
                    "com/enderio/enderio/content/machines/soul_binder/SoulBindingRecipe$Input",
                    "net/minecraft/core/RegistryAccess",
                    ITEM_STACK,
                    "java/util/List",
                    ITEM_STACK
                };
                LabelNode retEarly = new LabelNode();
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(ALOAD, 3));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                g.add(new JumpInsnNode(IFNE, retEarly));
                g.add(new VarInsnNode(ALOAD, 5));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                g.add(new JumpInsnNode(IFEQ, ok));
                g.add(retEarly);
                g.add(new FrameNode(F_NEW, locals.length, locals, 0, new Object[0]));
                g.add(new VarInsnNode(ALOAD, 4));
                g.add(new InsnNode(ARETURN));
                g.add(ok);
                g.add(new FrameNode(F_NEW, locals.length, locals, 0, new Object[0]));
                mn.instructions.insertBefore(aloadVial, g);
                count++;
                return true;
            }
        }
        throw new IllegalStateException("forStack anchor not found in SoulBindingRecipe#craft");
    }

    // 29: CuriosCompat#getActiveCurios
    static boolean patchCuriosCompat(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getActiveCurios", "(Lnet/minecraft/world/entity/player/Player;Ljava/util/function/Predicate;)Ljava/util/Optional;");
        AbstractInsnNode stream = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                stream = n;
                break;
            }
        }
        if (stream == null) return false;
        AbstractInsnNode toList = null;
        for (AbstractInsnNode n = stream; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "toList".equals(mi.name)) {
                toList = n;
                break;
            }
        }
        if (toList == null) throw new IllegalStateException("toList not found in CuriosCompat");
        // Remove stream..toList (leaving Collection<ICurioStacksHandler> on stack), change List.iterator -> Collection.iterator, insert ICurioStacksHandler.getStacks() right after CHECKCAST
        AbstractInsnNode store4 = nextReal(toList.getNext());
        AbstractInsnNode iterCall = null;
        for (AbstractInsnNode n = store4; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "iterator".equals(mi.name)) {
                iterCall = n;
                break;
            }
        }
        AbstractInsnNode castHandler = null;
        for (AbstractInsnNode n = iterCall; n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler".equals(ti.desc)) {
                castHandler = n;
                break;
            }
        }
        if (iterCall == null || castHandler == null) throw new IllegalStateException("CuriosCompat loop anchors not found");
        AbstractInsnNode cur = stream;
        AbstractInsnNode stop = toList.getNext();
        while (cur != null && cur != stop) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(iterCall, new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        InsnList conv = new InsnList();
        conv.add(new TypeInsnNode(CHECKCAST, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler"));
        conv.add(new MethodInsnNode(INVOKEINTERFACE, "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler", "getStacks", "()Ltop/theillusivec4/curios/api/type/inventory/IDynamicStackHandler;", true));
        mn.instructions.insertBefore(castHandler, conv);
        mn.instructions.remove(castHandler);
        // Update FrameNode local slot 4 if typed java/util/List -> java/util/Collection
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null) {
                for (int i = 0; i < fn.local.size(); i++) {
                    if ("java/util/List".equals(fn.local.get(i)) && i == 4) {
                        fn.local.set(i, "java/util/Collection");
                    }
                }
            }
        }
        count++;
        return true;
    }

    // 9: RedstoneTimerFilter$Component.CODEC
    static boolean patchRedstoneTimerComponent(ClassNode cn) {
        boolean changed = false;
        MethodNode ls0 = findMethod(cn, "lambda$static$0", null);
        // Find first ldc "ticks" and replace POSITIVE_INT right before it with NON_NEGATIVE_INT,
        // and check the invokedynamic Handle right after it to locate the ticks getter lambda.
        String ticksGetterName = null;
        for (AbstractInsnNode n = ls0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "ticks".equals(ldc.cst)) {
                AbstractInsnNode posInt = prevReal(ldc.getPrevious());
                if (posInt instanceof FieldInsnNode fi && "POSITIVE_INT".equals(fi.name)) {
                    fi.name = "NON_NEGATIVE_INT";
                    changed = true;
                    count++;
                }
                AbstractInsnNode fieldOf = nextReal(ldc.getNext());
                AbstractInsnNode indy = nextReal(fieldOf.getNext());
                if (indy instanceof InvokeDynamicInsnNode idn && idn.bsmArgs != null) {
                    for (Object arg : idn.bsmArgs) {
                        if (arg instanceof Handle h && cn.name.equals(h.getOwner())) {
                            ticksGetterName = h.getName();
                            break;
                        }
                    }
                }
                break;
            }
        }
        if (ticksGetterName != null) {
            MethodNode getter = findMethod(cn, ticksGetterName, null);
            for (AbstractInsnNode n = getter.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "maxTicks".equals(fi.name)) {
                    fi.name = "ticks";
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        return changed;
    }

    // 9: parsePositiveInt
    static boolean patchParsePositive(ClassNode cn, String methodName) {
        MethodNode mn = findMethod(cn, methodName, "(Ljava/lang/String;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Integer".equals(mi.owner) && "parseInt".equals(mi.name) && "(Ljava/lang/String;)I".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, HELPER, "parsePositiveInt", "(Ljava/lang/String;)I", false));
                count++;
                return true;
            }
        }
        return false;
    }

    // 10: ChunkBoundLookup
    static boolean patchChunkBoundLookup(ClassNode cn) {
        boolean changed = false;
        MethodNode rem = findMethod(cn, "remove", "(Ljava/lang/Object;)V");
        AbstractInsnNode first = nextReal(rem.instructions.getFirst());
        // Insert null-check after valueKeys.get(value) checkcast Set; astore 2
        if (!(first instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0 && nextReal(vi.getNext()) instanceof FieldInsnNode fi && "valueKeys".equals(fi.name))) {
            // Wait: leave existing entry check via scanning for IFNONNULL right after astore 2
        }
        boolean hasRemNullCheck = false;
        for (AbstractInsnNode n = rem.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) { hasRemNullCheck = true; break; }
        }
        if (!hasRemNullCheck) {
            for (AbstractInsnNode n = rem.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "java/util/Set".equals(ti.desc)) {
                    AbstractInsnNode store = nextReal(ti.getNext());
                    if (store instanceof VarInsnNode sv && sv.getOpcode() == ASTORE) {
                        LabelNode ok = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, sv.var));
                        g.add(new JumpInsnNode(IFNONNULL, ok));
                        g.add(new InsnNode(RETURN));
                        g.add(ok);
                        g.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, "java/lang/Object", "java/util/Set"}, 0, new Object[0]));
                        rem.instructions.insert(store, g);
                        changed = true;
                        count++;
                        break;
                    }
                }
            }
        }
        // removeFromChunk: remove empty set from chunkData
        MethodNode rfc = findMethod(cn, "removeFromChunk", "(L" + CHUNK_POS + ";Ljava/lang/Object;)V");
        boolean alreadyPrunes = false;
        for (AbstractInsnNode n = rfc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "it/unimi/dsi/fastutil/longs/Long2ObjectMap".equals(mi.owner) && "remove".equals(mi.name)) {
                alreadyPrunes = true;
                break;
            }
        }
        if (!alreadyPrunes) {
            for (AbstractInsnNode n = rfc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "remove".equals(mi.name)) {
                    AbstractInsnNode pop = nextReal(mi.getNext());
                    if (pop != null && pop.getOpcode() == POP) {
                        AbstractInsnNode nextAfterPop = nextReal(pop.getNext());
                        LabelNode keep = findOrCreateLabelBefore(rfc, nextAfterPop, new Object[]{cn.name, CHUNK_POS, "java/lang/Object"});
                        InsnList p = new InsnList();
                        p.add(new VarInsnNode(ALOAD, 0));
                        p.add(new FieldInsnNode(GETFIELD, cn.name, "chunkData", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
                        p.add(new VarInsnNode(ALOAD, 1));
                        p.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "pack", "()J", false));
                        p.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;", true));
                        p.add(new TypeInsnNode(CHECKCAST, "java/util/Set"));
                        p.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
                        p.add(new JumpInsnNode(IFEQ, keep));
                        p.add(new VarInsnNode(ALOAD, 0));
                        p.add(new FieldInsnNode(GETFIELD, cn.name, "chunkData", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
                        p.add(new VarInsnNode(ALOAD, 1));
                        p.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_POS, "pack", "()J", false));
                        p.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "remove", "(J)Ljava/lang/Object;", true));
                        p.add(new InsnNode(POP));
                        rfc.instructions.insert(pop, p);
                        changed = true;
                        count++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 16: ConduitBlockStateModel
    static boolean patchConduitBlockStateModel(ClassNode cn) {
        boolean changed = replaceEnumValues(cn, "OALGO_DIRECTIONS", DIRECTION, "[L" + DIRECTION + ";", null);
        // withColor: fix quad-doubling bug! new ArrayList<>(quads) -> new ArrayList<>(quads.size())
        MethodNode wc = findMethod(cn, "withColor", "(Ljava/util/List;L" + DYE_COLOR + ";L" + DYE_COLOR + ";)Ljava/util/List;");
        for (AbstractInsnNode n = wc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name) && "(Ljava/util/Collection;)V".equals(mi.desc)) {
                wc.instructions.insertBefore(mi, new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                wc.instructions.set(mi, new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                changed = true;
                count++;
                break;
            }
        }
        // Replace offsetsForType.stream().distinct().count() == 1L with !OalgoEnderIoAuditHelper.hasDistinctVec3i(offsetsForType)
        MethodNode cp = findMethod(cn, "collectParts", null);
        for (AbstractInsnNode n = cp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode d = nextReal(mi.getNext());
                AbstractInsnNode c = nextReal(d != null ? d.getNext() : null);
                if (d instanceof MethodInsnNode dm && "distinct".equals(dm.name)
                        && c instanceof MethodInsnNode cm && "count".equals(cm.name)) {
                    AbstractInsnNode l1 = nextReal(cm.getNext());
                    AbstractInsnNode lcmp = nextReal(l1 != null ? l1.getNext() : null);
                    if (l1 != null && l1.getOpcode() == LCONST_1 && lcmp != null && lcmp.getOpcode() == LCMP) {
                        cp.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, HELPER, "hasDistinctVec3i", "(Ljava/util/List;)Z", false));
                        cp.instructions.remove(d);
                        cp.instructions.remove(c);
                        cp.instructions.remove(l1);
                        cp.instructions.remove(lcmp);
                        // Wait: IFNE (count != 1L) should stay IFNE (hasDistinct == true)!
                        // Since hasDistinctVec3i returns true iff distinct >= 2 (i.e. != 1 for non-empty list), IFNE matches!
                        changed = true;
                        count++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 7 + 17: PaintedBlockStateModel
    static boolean patchPaintedBlockStateModel(ClassNode cn) {
        boolean changed = false;
        // 1. paintWithRotation: guard state.hasProperty(BlockStateProperties.FACING)
        MethodNode pwr = findMethod(cn, "paintWithRotation", "(Lnet/minecraft/world/level/block/Block;L" + DIRECTION + ";)Lnet/minecraft/world/level/block/state/BlockState;");
        boolean pwrGuarded = false;
        for (AbstractInsnNode n = pwr.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "hasProperty".equals(mi.name)) {
                pwrGuarded = true;
                break;
            }
        }
        if (!pwrGuarded) {
            for (AbstractInsnNode n = pwr.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "setValue".equals(mi.name)) {
                    AbstractInsnNode aloadRot = prevReal(mi.getPrevious());
                    AbstractInsnNode getFacing = prevReal(aloadRot.getPrevious());
                    AbstractInsnNode aloadState = prevReal(getFacing.getPrevious());
                    AbstractInsnNode cast = nextReal(mi.getNext());
                    AbstractInsnNode store = nextReal(cast != null && cast.getOpcode() == CHECKCAST ? cast.getNext() : mi.getNext());
                    LabelNode skip = findOrCreateLabelBefore(pwr, nextReal(store.getNext()), new Object[]{
                        cn.name, "net/minecraft/world/level/block/Block", DIRECTION, "net/minecraft/world/level/block/state/BlockState"
                    });
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(ALOAD, 3));
                    g.add(new FieldInsnNode(GETSTATIC, FACING_PROP, "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
                    g.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
                    g.add(new JumpInsnNode(IFEQ, skip));
                    pwr.instructions.insertBefore(aloadState, g);
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        // 2. Replace parts.stream().flatMap(capture).toList() in collectParts, getSpriteData, getSpriteFromModel
        for (MethodNode mn : cn.methods) {
            if ("collectParts".equals(mn.name) || "getSpriteData".equals(mn.name) || "getSpriteFromModel".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode next = n.getNext();
                    if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                        AbstractInsnNode arg1 = nextReal(mi.getNext());
                        AbstractInsnNode indy = (arg1 instanceof InvokeDynamicInsnNode) ? arg1 : nextReal(arg1 != null ? arg1.getNext() : null);
                        AbstractInsnNode op = nextReal(indy != null ? indy.getNext() : null);
                        AbstractInsnNode tl = nextReal(op != null ? op.getNext() : null);
                        if (indy instanceof InvokeDynamicInsnNode
                                && op instanceof MethodInsnNode fmm && "flatMap".equals(fmm.name)
                                && tl instanceof MethodInsnNode tlm && "toList".equals(tlm.name)) {
                            // arg1 is already the captured side (Direction) or shape (BakedQuad)!
                            if ("getSpriteFromModel".equals(mn.name)) {
                                mn.instructions.insert(arg1, new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/resources/model/geometry/BakedQuad", "direction", "()L" + DIRECTION + ";", false));
                            }
                            AbstractInsnNode afterTl = tl.getNext();
                            mn.instructions.remove(mi);
                            mn.instructions.remove(indy);
                            mn.instructions.set(fmm, new MethodInsnNode(INVOKESTATIC, HELPER, "collectPartQuads", "(Ljava/util/List;L" + DIRECTION + ";)Ljava/util/List;", false));
                            mn.instructions.remove(tl);
                            changed = true;
                            count++;
                            next = afterTl;
                        } else if (indy instanceof InvokeDynamicInsnNode
                                && op instanceof MethodInsnNode mm && "map".equals(mm.name)
                                && tl instanceof MethodInsnNode tlm && "toList".equals(tlm.name)) {
                            AbstractInsnNode afterTl = tl.getNext();
                            mn.instructions.remove(mi);
                            mn.instructions.remove(indy);
                            mn.instructions.set(mm, new MethodInsnNode(INVOKESTATIC, HELPER, "extractSpriteData", "(Ljava/util/List;)Ljava/util/List;", false));
                            mn.instructions.remove(tl);
                            changed = true;
                            count++;
                            next = afterTl;
                        }
                    }
                    n = next;
                }
            }
        }
        // Cache Direction.values() in collectParts
        changed |= replaceEnumValues(cn, "OALGO_DIRECTIONS", DIRECTION, "[L" + DIRECTION + ";", "collectParts");
        return changed;
    }

    // 18: ConduitShape (PRESERVING Wave A OALGO_DIRECTIONS!)
    static boolean patchConduitShape(ClassNode cn) {
        boolean changed = false;
        // 1. updateTotalShape: assign this.totalShape = this.totalShape.optimize();
        MethodNode uts = findMethod(cn, "updateTotalShape", "()V");
        for (AbstractInsnNode n = uts.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "optimize".equals(mi.name)) {
                AbstractInsnNode pop = nextReal(mi.getNext());
                if (pop != null && pop.getOpcode() == POP) {
                    AbstractInsnNode getTotal = prevReal(mi.getPrevious());
                    AbstractInsnNode aload0 = prevReal(getTotal.getPrevious());
                    uts.instructions.insertBefore(aload0, new VarInsnNode(ALOAD, 0));
                    uts.instructions.set(pop, new FieldInsnNode(PUTFIELD, cn.name, "totalShape", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
                    changed = true;
                    count++;
                }
                break;
            }
        }
        // 2. updateShapeForConduit: replace joinUnoptimized(connector, connector, OR) with connector
        //    and offsetsForConduit.stream().distinct().count() != 1L with hasDistinctVec3i
        MethodNode us = findMethod(cn, "updateShapeForConduit", null);
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "joinUnoptimized".equals(mi.name)) {
                AbstractInsnNode getOr = prevReal(mi.getPrevious());
                AbstractInsnNode a2 = prevReal(getOr.getPrevious());
                AbstractInsnNode a1 = prevReal(a2.getPrevious());
                if (a1 instanceof VarInsnNode v1 && a2 instanceof VarInsnNode v2
                        && v1.getOpcode() == ALOAD && v2.getOpcode() == ALOAD && v1.var == v2.var) {
                    us.instructions.remove(a2);
                    us.instructions.remove(getOr);
                    us.instructions.remove(mi);
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode d = nextReal(mi.getNext());
                AbstractInsnNode c = nextReal(d != null ? d.getNext() : null);
                AbstractInsnNode l1 = nextReal(c != null ? c.getNext() : null);
                AbstractInsnNode lcmp = nextReal(l1 != null ? l1.getNext() : null);
                if (d instanceof MethodInsnNode dm && "distinct".equals(dm.name)
                        && c instanceof MethodInsnNode cm && "count".equals(cm.name)
                        && l1 != null && l1.getOpcode() == LCONST_1
                        && lcmp != null && lcmp.getOpcode() == LCMP) {
                    us.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, HELPER, "hasDistinctVec3i", "(Ljava/util/List;)Z", false));
                    us.instructions.remove(d);
                    us.instructions.remove(c);
                    us.instructions.remove(l1);
                    us.instructions.remove(lcmp);
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        return changed;
    }

    // 19: RedstoneConduitNetworkContext
    static boolean patchRedstoneContext(ClassNode cn) {
        boolean changed = replaceEnumValues(cn, "OALGO_DYE_COLORS", DYE_COLOR, "[L" + DYE_COLOR + ";", "nextTick");
        MethodNode ss = findMethod(cn, "setSignal", "(L" + DYE_COLOR + ";I)V");
        for (AbstractInsnNode n = ss.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collection".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode anyMatch = nextReal(mi.getNext());
                if (anyMatch instanceof InvokeDynamicInsnNode) anyMatch = nextReal(anyMatch.getNext());
                AbstractInsnNode putActive = nextReal(anyMatch.getNext());
                if (anyMatch instanceof MethodInsnNode am && "anyMatch".equals(am.name)
                        && putActive instanceof FieldInsnNode fi && "isActive".equals(fi.name)) {
                    // Remove aload_0; aload_0; getfield channelSignals; invokeinterface values; stream; indy; anyMatch; putfield isActive
                    AbstractInsnNode vals = prevReal(mi.getPrevious());
                    AbstractInsnNode gf = prevReal(vals.getPrevious());
                    AbstractInsnNode al2 = prevReal(gf.getPrevious());
                    AbstractInsnNode al1 = prevReal(al2.getPrevious());
                    LabelNode skip = new LabelNode();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ILOAD, 2));
                    rep.add(new JumpInsnNode(IFLE, skip));
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new InsnNode(ICONST_1));
                    rep.add(new FieldInsnNode(PUTFIELD, cn.name, "isActive", "Z"));
                    rep.add(skip);
                    rep.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, DYE_COLOR, INTEGER}, 0, new Object[0]));
                    ss.instructions.insertBefore(al1, rep);
                    AbstractInsnNode cur = al1;
                    AbstractInsnNode stop = putActive.getNext();
                    while (cur != null && cur != stop) {
                        AbstractInsnNode nxt = cur.getNext();
                        ss.instructions.remove(cur);
                        cur = nxt;
                    }
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        return changed;
    }

    // 20: shared ticker filter capability fast-path
    static boolean patchTickerFilterCaps(ClassNode cn, String methodName) {
        MethodNode mn = findMethod(cn, methodName, null);
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && ITEM_RESOURCE.equals(mi.owner) && "toStack".equals(mi.name) && "()Lnet/minecraft/world/item/ItemStack;".equals(mi.desc)) {
                AbstractInsnNode gf = nextReal(mi.getNext());
                AbstractInsnNode gc = nextReal(gf != null ? gf.getNext() : null);
                if (gf instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && gc instanceof MethodInsnNode gcm && ITEM_STACK.equals(gcm.owner) && "getCapability".equals(gcm.name)
                        && "(Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;".equals(gcm.desc)) {
                    mn.instructions.remove(mi);
                    mn.instructions.set(gc, new MethodInsnNode(INVOKESTATIC, HELPER, "getFilterCap",
                        "(L" + ITEM_RESOURCE + ";Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;", false));
                    changed = true;
                    count++;
                }
            }
            n = next;
        }
        return changed;
    }

    static boolean patchFluidConduitTicker(ClassNode cn) {
        boolean changed = patchTickerFilterCaps(cn, "doFluidTransfer");
        // Replace insertedPerPath.compute(insertPath, lambda) with OalgoEnderIoAuditHelper.addInserted(insertedPerPath, insertPath, transferred)
        MethodNode mn = findMethod(cn, "doFluidTransfer", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "compute".equals(mi.name)) {
                AbstractInsnNode indy = prevReal(mi.getPrevious());
                AbstractInsnNode pop = nextReal(mi.getNext());
                if (indy instanceof InvokeDynamicInsnNode && pop != null && pop.getOpcode() == POP) {
                    mn.instructions.remove(indy);
                    mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, HELPER, "addInserted", "(Ljava/util/Map;Ljava/lang/Object;I)V", false));
                    // Wait: indy captured `int transferred` which was loaded RIGHT before indy! So removing indy leaves `transferred` on stack: (Map, Object, int) -> EXACT match!
                    mn.instructions.remove(pop);
                    changed = true;
                    count++;
                    break;
                }
            }
        }
        return changed;
    }

    static boolean patchItemConduitTicker(ClassNode cn) {
        return patchTickerFilterCaps(cn, "tickChannel");
    }

    static boolean patchRedstoneConduitTicker(ClassNode cn) {
        return patchTickerFilterCaps(cn, "tickNetwork");
    }

    // 21: ConduitNetworkSavedData (PRESERVING Wave A OalgoConduitTickOpt.pruneOrIdle!)
    static boolean patchConduitNetworkSavedData(ClassNode cn) {
        boolean changed = false;
        MethodNode gn = findMethod(cn, "getNetworks", "()Ljava/util/List;");
        if (!callsMethod(gn, HELPER, "filterValidNetworks")) {
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(ALOAD, 0));
            rep.add(new FieldInsnNode(GETFIELD, cn.name, "networks", "Lcom/google/common/collect/Multimap;"));
            rep.add(new MethodInsnNode(INVOKEINTERFACE, "com/google/common/collect/Multimap", "values", "()Ljava/util/Collection;", true));
            rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "filterValidNetworks", "(Ljava/util/Collection;)Ljava/util/List;", false));
            rep.add(new InsnNode(ARETURN));
            gn.instructions.clear();
            gn.instructions.add(rep);
            gn.tryCatchBlocks.clear();
            gn.localVariables = null;
            changed = true;
            count++;
        }
        MethodNode oncc = findMethod(cn, "onNetworkChunksChanged", "(Lcom/enderio/enderio/content/conduits/network/ConduitNetworkImpl;)V");
        if (!callsMethod(oncc, HELPER, "syncNetworkChunks")) {
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(ALOAD, 0));
            rep.add(new FieldInsnNode(GETFIELD, cn.name, "networksByChunk", "Lcom/google/common/collect/Multimap;"));
            rep.add(new VarInsnNode(ALOAD, 0));
            rep.add(new FieldInsnNode(GETFIELD, cn.name, "chunksByNetwork", "Lcom/google/common/collect/Multimap;"));
            rep.add(new VarInsnNode(ALOAD, 1));
            rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "syncNetworkChunks",
                "(Lcom/google/common/collect/Multimap;Lcom/google/common/collect/Multimap;Lcom/enderio/enderio/content/conduits/network/ConduitNetworkImpl;)V", false));
            rep.add(new InsnNode(RETURN));
            oncc.instructions.clear();
            oncc.instructions.add(rep);
            oncc.tryCatchBlocks.clear();
            oncc.localVariables = null;
            changed = true;
            count++;
        }
        return changed;
    }

    static boolean callsMethod(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) return true;
        }
        return false;
    }

    // 22: ConduitNetworkImpl
    static boolean patchConduitNetworkImpl(ClassNode cn) {
        boolean changed = replaceEnumValues(cn, "OALGO_DIRECTIONS", DIRECTION, "[L" + DIRECTION + ";", "addTickingNode");
        changed |= replaceEnumValues(cn, "OALGO_DYE_COLORS", DYE_COLOR, "[L" + DYE_COLOR + ";", "removeTickingNode");
        // onGraphSplit: replace Stream.concat(Stream.of(this), newNetworks.stream()).collect(Collectors.toSet()) with OalgoEnderIoAuditHelper.unionWithSelf(this, newNetworks)
        MethodNode gs = findMethod(cn, "onGraphSplit", "(Ljava/util/Set;)V");
        if (!callsMethod(gs, HELPER, "unionWithSelf")) {
            for (AbstractInsnNode n = gs.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "of".equals(mi.name)) {
                    AbstractInsnNode aload0 = prevReal(mi.getPrevious());
                    AbstractInsnNode collect = null;
                    for (AbstractInsnNode s = mi; s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode sm && "java/util/stream/Stream".equals(sm.owner) && "collect".equals(sm.name)) {
                            collect = s;
                            break;
                        }
                    }
                    if (collect != null) {
                        AbstractInsnNode cast = nextReal(collect.getNext());
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(ALOAD, 0));
                        rep.add(new VarInsnNode(ALOAD, 1));
                        rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "unionWithSelf", "(Ljava/lang/Object;Ljava/util/Set;)Ljava/util/Set;", false));
                        gs.instructions.insertBefore(aload0, rep);
                        AbstractInsnNode stop = (cast instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "java/util/Set".equals(ti.desc)) ? cast.getNext() : collect.getNext();
                        AbstractInsnNode cur = aload0;
                        while (cur != null && cur != stop) {
                            AbstractInsnNode nxt = cur.getNext();
                            gs.instructions.remove(cur);
                            cur = nxt;
                        }
                        changed = true;
                        count++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 13 + 30: ConduitBundleBlockEntity
    static boolean patchConduitBundleBE(ClassNode cn) {
        boolean changed = replaceEnumValues(cn, "OALGO_DIRECTIONS", DIRECTION, "[L" + DIRECTION + ";", null);
        // updateModel: guard this.level != null before this.level.dimension()
        MethodNode um = findMethod(cn, "updateModel", "()V");
        for (AbstractInsnNode n = um.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "hasFacade".equals(mi.name)) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                AbstractInsnNode p2 = prevReal(prev.getPrevious());
                if (p2 != null && p2.getOpcode() == RETURN) break;
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
                g.add(new JumpInsnNode(IFNONNULL, ok));
                g.add(new InsnNode(RETURN));
                g.add(ok);
                g.add(new FrameNode(F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
                um.instructions.insertBefore(prev, g);
                changed = true;
                count++;
                break;
            }
        }
        return changed;
    }

    // 11: IOConfigOverlay
    static boolean patchIOConfigOverlay(ClassNode cn) {
        boolean changed = replaceEnumValues(cn, "OALGO_DIRECTIONS", DIRECTION, "[L" + DIRECTION + ";", null);
        // 1. mouseDragged: return true when drag consumed (replace ICONST_0; IRETURN right after setPitch OR setSceneOrigin block!)
        MethodNode md = findMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
        for (AbstractInsnNode n = md.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setPitch".equals(mi.name)) {
                AbstractInsnNode i0 = nextReal(mi.getNext());
                if (i0 != null && i0.getOpcode() == ICONST_0 && nextReal(i0.getNext()) != null && nextReal(i0.getNext()).getOpcode() == IRETURN) {
                    md.instructions.set(i0, new InsnNode(ICONST_1));
                    changed = true;
                    count++;
                }
                break;
            }
        }
        // 2. mouseClicked, extractWidgetRenderState, extractSelectedModeLabel, raycast: guard Minecraft.getInstance().level != null
        MethodNode mc = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        for (AbstractInsnNode n = mc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && MINECRAFT.equals(fi.owner) && "level".equals(fi.name)) {
                AbstractInsnNode nxt = nextReal(fi.getNext());
                if (nxt instanceof MethodInsnNode mi && "getBlockEntity".equals(mi.name)) {
                    LabelNode ok = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new InsnNode(DUP));
                    g.add(new JumpInsnNode(IFNONNULL, ok));
                    g.add(new InsnNode(POP));
                    g.add(new InsnNode(ICONST_0));
                    g.add(new InsnNode(IRETURN));
                    g.add(ok);
                    g.add(new FrameNode(F_NEW, 4, new Object[]{
                        cn.name,
                        "net/minecraft/client/input/MouseButtonEvent",
                        INTEGER,
                        cn.name + "$SelectedFace"
                    }, 1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}));
                    mc.instructions.insert(fi, g);
                    changed = true;
                    count++;
                }
                break;
            }
        }
        // extractWidgetRenderState: guard level == null at top (after if (!this.visible) return)
        MethodNode ew = findMethod(cn, "extractWidgetRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (!callsMethod(ew, HELPER, "findClosestRayHit")) {
            LabelNode okLevel = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            pre.add(new FieldInsnNode(GETFIELD, MINECRAFT, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
            pre.add(new JumpInsnNode(IFNONNULL, okLevel));
            pre.add(new InsnNode(RETURN));
            pre.add(okLevel);
            pre.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor"}, 0, new Object[0]));
            ew.instructions.insert(pre);
            changed = true;
            count++;
            // Replace hits.entrySet().stream().min(...).map(...) with findClosestRayHit -> if != null new SelectedFace(...)
            AbstractInsnNode entrySet = null;
            for (AbstractInsnNode n = ew.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "entrySet".equals(mi.name)) {
                    entrySet = n;
                    break;
                }
            }
            if (entrySet != null) {
                AbstractInsnNode minCall = null;
                for (AbstractInsnNode n = entrySet; n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && "java/util/stream/Stream".equals(mi.owner) && "min".equals(mi.name)) {
                        minCall = n;
                        break;
                    }
                }
                if (minCall != null) {
                    // Replace entrySet..minCall (Map on stack) with: aload_eye; findClosestRayHit; invokestatic Optional.ofNullable
                    // Find eyePosition var right before `this.selection = hits.entrySet()`
                    AbstractInsnNode hitsLoad = prevReal(entrySet.getPrevious());
                    AbstractInsnNode eyeStore = prevReal(hitsLoad.getPrevious());
                    AbstractInsnNode eyeVarNode = prevReal(eyeStore.getPrevious());
                    int eyeVar = (eyeVarNode instanceof VarInsnNode ev) ? ev.var : 9;
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, eyeVar));
                    rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "findClosestRayHit",
                        "(Ljava/util/Map;Lnet/minecraft/world/phys/Vec3;)Ljava/util/Map$Entry;", false));
                    rep.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    ew.instructions.insertBefore(entrySet, rep);
                    AbstractInsnNode cur = entrySet;
                    AbstractInsnNode stop = minCall.getNext();
                    while (cur != null && cur != stop) {
                        AbstractInsnNode nxt = cur.getNext();
                        ew.instructions.remove(cur);
                        cur = nxt;
                    }
                    changed = true;
                    count++;
                }
            }
        }
        return changed;
    }

    // 30: CapacitorBankBER (preserving v24 GuiTextAlpha!)
    static boolean patchCapacitorBankBER(ClassNode cn) {
        boolean changed = replaceEnumValues(cn, "OALGO_DIRECTIONS", DIRECTION, "[L" + DIRECTION + ";", "extractRenderState");
        MethodNode rio = findMethod(cn, "renderIO", null);
        for (AbstractInsnNode n = rio.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "I/0".equals(ldc.cst)) {
                ldc.cst = "I/O";
                changed = true;
                count++;
            }
        }
        return changed;
    }

    // 28: TreeHelper#getTree
    static boolean patchTreeHelper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getTree", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";Ljava/util/function/Predicate;)Ljava/util/Set;");
        if (callsMethod(mn, HELPER, "getTreeZeroAlloc")) return false;
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new VarInsnNode(ALOAD, 1));
        rep.add(new VarInsnNode(ALOAD, 2));
        rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "getTreeZeroAlloc",
            "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";Ljava/util/function/Predicate;)Ljava/util/Set;", false));
        rep.add(new InsnNode(ARETURN));
        mn.instructions.clear();
        mn.instructions.add(rep);
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        count++;
        return true;
    }

    // 31: EnderIO.<init> printStackTrace -> logger.error
    static boolean patchEnderIO(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", null);
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/io/IOException".equals(mi.owner) && "printStackTrace".equals(mi.name) && "()V".equals(mi.desc)) {
                AbstractInsnNode aloadEx = prevReal(mi.getPrevious());
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(ALOAD, 0));
                rep.add(new FieldInsnNode(GETFIELD, cn.name, "logger", "Lorg/slf4j/Logger;"));
                rep.add(new LdcInsnNode("Failed to create EnderIO config directory"));
                rep.add(new VarInsnNode(ALOAD, ((VarInsnNode) aloadEx).var));
                rep.add(new MethodInsnNode(INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
                init.instructions.insertBefore(aloadEx, rep);
                init.instructions.remove(aloadEx);
                init.instructions.remove(mi);
                count++;
                return true;
            }
        }
        return false;
    }

    // 15: ConduitProbeItem
    static boolean patchConduitProbeItem(ClassNode cn) {
        boolean changed = false;
        // Cached field reflection in lambda$handleCopy$3
        MethodNode hc3 = findMethod(cn, "lambda$handleCopy$3", null);
        for (AbstractInsnNode n = hc3.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Class".equals(mi.owner) && "getDeclaredFields".equals(mi.name)) {
                hc3.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, HELPER, "getCachedDeclaredFields", "(Ljava/lang/Class;)[Ljava/lang/reflect/Field;", false));
                changed = true;
                count++;
                break;
            }
        }
        // Remove redundant setAccessible(true) in createFieldTextComponent (already done once in cache)
        MethodNode cft = findMethod(cn, "createFieldTextComponent", null);
        for (AbstractInsnNode n = cft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/reflect/Field".equals(mi.owner) && "setAccessible".equals(mi.name)) {
                AbstractInsnNode iconst1 = prevReal(mi.getPrevious());
                AbstractInsnNode aloadField = prevReal(iconst1.getPrevious());
                cft.instructions.remove(aloadField);
                cft.instructions.remove(iconst1);
                cft.instructions.remove(mi);
                changed = true;
                count++;
                break;
            }
        }
        // Guard conduitBlock.getLevel() in lambda$handleCopy$0
        MethodNode hc0 = findMethod(cn, "lambda$handleCopy$0", null);
        for (AbstractInsnNode n = hc0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getLevel".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt != null && nxt.getOpcode() == DUP && nextReal(nxt.getNext()) instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) break;
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(DUP));
                g.add(new JumpInsnNode(IFNONNULL, ok));
                g.add(new InsnNode(POP));
                g.add(new InsnNode(POP));
                g.add(new InsnNode(RETURN));
                g.add(ok);
                g.add(new FrameNode(F_NEW, 6, new Object[]{
                    "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity",
                    DIRECTION,
                    cn.name + "$ProbeConfigData",
                    "net/minecraft/core/Holder",
                    "com/enderio/enderio/api/conduits/connection/config/ConnectionConfig",
                    "net/minecraft/resources/Identifier"
                }, 2, new Object[]{"net/minecraft/nbt/NbtOps", "net/minecraft/world/level/Level"}));
                hc0.instructions.insert(mi, g);
                changed = true;
                count++;
                break;
            }
        }
        // Cache State.values() in switchState
        changed |= replaceEnumValues(cn, "OALGO_PROBE_STATES", cn.name + "$State", "[L" + cn.name + "$State;", "switchState");
        return changed;
    }
}
"""


def rewrite_jar_deterministic(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for zi in zin.infolist():
                    name = zi.filename
                    if is_signature_entry(name):
                        continue
                    data = updates[name] if name in updates else zin.read(name)
                    seen.add(name)
                    out_zi = zipfile.ZipInfo(name, date_time=zi.date_time)
                    out_zi.compress_type = zi.compress_type
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.extra = b""
                    if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    if out_zi.compress_type == zipfile.ZIP_STORED:
                        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
                for name in sorted(updates):
                    if name in seen:
                        continue
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    out_zi.external_attr = 0o100644 << 16
                    zout.writestr(out_zi, updates[name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError:
                import time
                time.sleep(0.5)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_bad_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def run_patcher(jar_path: Path, check_only: bool) -> int:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="eio_audit_") as td:
        tmp = Path(td)
        stub_dir = tmp / "stubs"
        helper_src_dir = tmp / "helper_src"
        helper_cls_dir = tmp / "helper_cls"
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        for d in (stub_dir, helper_src_dir, helper_cls_dir, in_dir, out_dir):
            d.mkdir(parents=True, exist_ok=True)

        # Write stubs and compile helper
        stub_files: list[str] = []
        for rel, body in STUB_FILES.items():
            p = stub_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
            stub_files.append(str(p))

        helper_src = helper_src_dir / "com/enderio/enderio/foundation/util/OalgoEnderIoAuditHelper.java"
        helper_src.parent.mkdir(parents=True, exist_ok=True)
        helper_src.write_text(HELPER_JAVA, encoding="utf-8")

        c_helper = subprocess.run(
            [javac, "--release", "25", "-encoding", "UTF-8", "-d", str(helper_cls_dir), *stub_files, str(helper_src)],
            capture_output=True, text=True,
        )
        if c_helper.returncode != 0:
            sys.stderr.write("Helper compile failed:\n" + c_helper.stdout + c_helper.stderr)
            return 2

        # Extract target classes
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in TARGET_CLASSES:
                if entry not in names:
                    sys.stderr.write(f"Missing target class: {entry}\n")
                    return 2
                dest = in_dir / entry
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(entry))
            if HELPER_ENTRY in names:
                dest = in_dir / HELPER_ENTRY
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(HELPER_ENTRY))

        # Compile patcher
        patcher_src = tmp / "TechAuditEnderIoPatcher.java"
        patcher_src.write_text(PATCHER_JAVA, encoding="utf-8")
        c_patcher = subprocess.run(
            [javac, "--release", "25", "-encoding", "UTF-8", "-cp", asm_cp, str(patcher_src)],
            cwd=str(tmp), capture_output=True, text=True,
        )
        if c_patcher.returncode != 0:
            sys.stderr.write("Patcher compile failed:\n" + c_patcher.stdout + c_patcher.stderr)
            return 2

        helper_cls = helper_cls_dir / HELPER_ENTRY
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            [java, "-cp", f"{tmp}{cp_sep}{asm_cp}", "TechAuditEnderIoPatcher", mode, str(in_dir), str(out_dir), str(helper_cls)],
            cwd=str(tmp), capture_output=True, text=True,
        )
        if res.stdout:
            print(res.stdout.strip())
        if res.stderr:
            print(res.stderr.strip(), file=sys.stderr)
        if res.returncode != 0:
            return res.returncode

        if not check_only:
            updates: dict[str, bytes] = {}
            for entry in [HELPER_ENTRY, *TARGET_CLASSES]:
                p = out_dir / entry
                if p.is_file():
                    updates[entry] = p.read_bytes()
            if updates:
                rewrite_jar_deterministic(jar_path, updates)
        return 0


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="eio_audit_st_") as td:
        tmp = Path(td)
        c1 = tmp / "copy1.jar"
        c2 = tmp / "copy2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r_pre = run_patcher(c1, check_only=True)
        r_app1 = run_patcher(c1, check_only=False)
        sha1 = sha256_file(c1)
        r_chk = run_patcher(c1, check_only=True)
        r_app2 = run_patcher(c1, check_only=False)
        sha2 = sha256_file(c1)

        r_app_b = run_patcher(c2, check_only=False)
        shab = sha256_file(c2)

        # Negative test: corrupt one byte of helper check / missing class
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(c1, "r") as zin, zipfile.ZipFile(neg_jar, "w", zipfile.ZIP_DEFLATED) as zout:
            for zi in zin.infolist():
                if zi.filename == TARGET_CLASSES[0]:
                    continue
                zout.writestr(zi, zin.read(zi.filename))
        r_neg = run_patcher(neg_jar, check_only=True)

        bad_jij = check_bad_jij(c1)
        tz = None
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()

        idem = (r_app1 == 0 and r_chk == 0 and r_app2 == 0 and sha1 == sha2)
        det = (r_app_b == 0 and sha1 == shab)
        neg = (r_neg == 2)
        print(
            f"SELF_TEST pre={r_pre} app1={r_app1} chk={r_chk} app2={r_app2} "
            f"IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha={sha1[:16]}"
        )
        return 0 if (idem and det and neg and tz is None and bad_jij == 0) else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jar", required=True, type=Path, help=f"Path to {TARGET_JAR}")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending, 2 on error")
    mode.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, negative, and zip checks on temp copies")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        return run_self_test(args.jar)
    return run_patcher(args.jar, check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
