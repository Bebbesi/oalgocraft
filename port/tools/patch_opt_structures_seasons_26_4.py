#!/usr/bin/env python3
"""Deterministic, idempotent Phase B optimizer for Slice 2 suites (MC 26.4 / Java 25):
  - Moogs-Suite-26.4.jar
  - GlitchCore-Suite-26.4.jar
  - Abnormals-Suite-26.4.jar
  - Yungs-Suite-26.4.jar

Pure Python 3.12 stdlib + OW2 ASM 9.x (ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS,
explicit F_NEW frames, CheckClassAdapter + BasicVerifier). Never uses COMPUTE_FRAMES.
Preserves ZIP_STORED on META-INF/jarjar/*.jar and .ogg entries; strips signature files;
writes deterministic sorted entries with fixed timestamp (1980-01-01 00:00:00).

Optimizations & bugfixes:
  1. Moogs-Suite-26.4.jar:
     - Collapse multi-version `locations` maps in template_pool JSONs to the single MC 26.4
       default `location` entry and remove proven-unreachable legacy 1.21.x `.nbt` files
       (~14.04 MB raw / ~5.51 MB compressed, ~46.6% JAR reduction).
     - Remove dead `ov_*` overlay directories when `pack.mcmeta` has no `overlays` key and
       zero classes reference them.
     - Fix 32-bit `int` overflow in `AdvancedRandomSpread.isPlacementChunk` by computing
       distance-squared from world origin in 64-bit `long`.
  2. GlitchCore-Suite-26.4.jar:
     - Add `sereneseasons/util/OalgoSereneOptHelper` with:
       * `saturateRgbPrimitive(int, float)` (bit-exact RGB<->HSV, zero heap allocs)
       * Thread-local `Biome -> Holder.Reference<Biome>` cache + per-tick season state cache
         for `SeasonColorHandlers.resolveColors` (skips `lookupOrThrow`, 2 Optionals, lambda,
         and empty `HashMultimap` iterator on every grass/foliage color query)
       * Per-dimension `(lastDimension, lastSubSeason)` tracking for
         `SeasonHandlerClient.onClientTick` (eliminates spurious `allChanged()` chunk rebuilds
         on dimension switch + eliminates `new SeasonTime(tick)` every tick)
       * `IdentityHashMap<Block, Integer>` / `IdentityHashMap<Item, Integer>` bitmask caches
         rebuilt from `ModFertility.populate()` for zero-String crop tick & tooltip checks
         plus `BlockPos.MutableBlockPos` greenhouse-glass scan (0 `BlockPos` allocs)
       * Single-lookup `meltInChunkFast` reading `LevelChunk.getHeight` & `chunk.getBlockState`
         directly (eliminates double `getBlockState` and extra `BlockPos` allocs; preserves
         `RandomUpdateHandler.oalgo$S50_J24_SS_MELT4` and `OalgoGlitchCoreHelper`)
     - Add `EventManager.hasListeners(Class)` and guard `glitchcore.mixin.MixinItemStack`
       (`onFinishUsingItemBegin`, `onFinishUsingItem`, `onUse`) so unused events skip
       `ItemStack.copy()`, retained references, and event object allocations.
     - Remove dead `.cache/*` datagen cache files (~447 KB raw).
  3. Abnormals-Suite-26.4.jar:
     - Add `com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper`:
       * Fix `AutumnityEvents.onSnailShellChestplateSneak` (fetch `AttributeInstance` once,
         only add/remove modifier when state actually changes — eliminates per-entity tick
         churn & 20 Hz attribute packet spam while sneaking in snail armor).
       * Optimize `AtmosphericClientEvents.onRenderFog` (single `blockPosition()`, check
         `GRIMWOODS` before sky-light lookup).
       * Optimize `BubbleColumnBlockMixin.randomTick` (check `renewableSand` &
         `BUBBLE_COLUMN_RENEWABLES` data map BEFORE `new AABB` + `getEntitiesOfClass`).
     - Cache `living.getPersistentData()` once in `AtmosphericEvents.livingTick` and skip
       the 3 tag reads when `isEmpty()` (preserving the `ServerPlayer` `PERSISTENCE` check).
     - Add staggered `((entity.tickCount + entity.getId()) & mask) != 0` throttle guards to
       18 additional un-throttled Abnormals `Goal.canUse()` methods (beyond v23's 11).
     - Losslessly minify `data/*/blueprint/modded_biome_slices/*.json` (21 files, 46 MB raw
       -> ~19 MB raw, >57% less Gson parse input on world load/reload).
     - Downscale oversized 8-bit RGBA `logo.png` / `suite_logo_*.png` (>1000 px wide) to
       800 px wide using pure-stdlib box-average resampling (~1.4 MB smaller JAR + lower
       Mods-screen GPU VRAM).
  4. Yungs-Suite-26.4.jar:
     - Add `com/yungnickyoung/OalgoYungsOptHelper`:
       * Cache `BETTER_FORTRESS` `Structure` keyed on `RegistryAccess` identity for
         `FixMobSpawningMixin.betterfortresses_fixMobSpawning`.
       * Zero-alloc `BlockPos.MutableBlockPos` rewrites for
         `TheEndGatewayBlockEntityMixin.{betterendisland_findTallestBlock, betterendisland_findValidSpawnInChunk}`.
     - Fix upstream double-increment bug in `EnderDragonFightMixin.betterendisland_tickFight`
       (`ticksSinceLastPlayerScan` -> `ticksSinceDragonSeen`) and replace `new ChunkPos(0, 0)`
       allocations with `ChunkPos.ZERO`.

Exit codes:
  0: success (--apply) or already fully patched (--check)
  1: one or more target JARs unpatched or partially patched (--check)
  2: precondition mismatch / verification failure
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import atomic_replace, find_asm_classpath, find_game_classpath, find_java_tool, verify_zip_integrity  # noqa: E402

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
TARGET_JARS = (
    "Moogs-Suite-26.4.jar",
    "GlitchCore-Suite-26.4.jar",
    "Abnormals-Suite-26.4.jar",
    "Yungs-Suite-26.4.jar",
)

# ---------------------------------------------------------------------------
# Compiled Java Runtime Helpers
# ---------------------------------------------------------------------------

GLITCHCORE_HELPER_JAVA = r"""
package sereneseasons.util;

import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.levelgen.Heightmap;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import sereneseasons.api.season.Season;
import sereneseasons.api.season.SeasonHelper;
import sereneseasons.init.ModConfig;
import sereneseasons.init.ModTags;
import sereneseasons.season.SeasonHooks;
import sereneseasons.season.SeasonTime;

public final class OalgoSereneOptHelper {
    public static final boolean OALGO_OPT_V1 = true;

    private static volatile Map<Block, Integer> blockMasks = Collections.emptyMap();
    private static volatile Map<Item, Integer> itemMasks = Collections.emptyMap();

    private OalgoSereneOptHelper() {}

    public static int saturateRgbPrimitive(int rgb, float mul) {
        double r = ((rgb >> 16) & 255) / 255.0;
        double g = ((rgb >> 8) & 255) / 255.0;
        double b = (rgb & 255) / 255.0;

        double min = r < g ? r : g;
        if (b < min) min = b;
        double max = r > g ? r : g;
        if (b > max) max = b;

        double v = max;
        double delta = max - min;
        double h;
        double s;
        if (delta < 1.0e-5) {
            s = 0.0;
            h = 0.0;
        } else if (max > 0.0) {
            s = delta / max;
            if (r >= max) {
                h = (g - b) / delta;
            } else if (g >= max) {
                h = 2.0 + (b - r) / delta;
            } else {
                h = 4.0 + (r - g) / delta;
            }
            h *= 60.0;
            if (h < 0.0) h += 360.0;
        } else {
            s = 0.0;
            h = -1.0;
        }

        s *= (double) mul;

        double rr, gg, bb;
        if (s <= 0.0) {
            rr = v;
            gg = v;
            bb = v;
        } else {
            double hh = h;
            if (hh >= 360.0) hh = 0.0;
            hh /= 60.0;
            int i = (int) hh;
            double ff = hh - i;
            double p = v * (1.0 - s);
            double q = v * (1.0 - (s * ff));
            double t = v * (1.0 - (s * (1.0 - ff)));
            switch (i) {
                case 0 -> { rr = v; gg = t; bb = p; }
                case 1 -> { rr = q; gg = v; bb = p; }
                case 2 -> { rr = p; gg = v; bb = t; }
                case 3 -> { rr = p; gg = q; bb = v; }
                case 4 -> { rr = t; gg = p; bb = v; }
                default -> { rr = v; gg = p; bb = q; }
            }
        }
        int ri = ((int) (rr * 255.0)) & 255;
        int gi = ((int) (gg * 255.0)) & 255;
        int bi = ((int) (bb * 255.0)) & 255;
        return (ri << 16) | (gi << 8) | bi;
    }

    public static Season.SubSeason computeSubSeasonNoAlloc(int ticks) {
        int dur = SeasonTime.ZERO.getSubSeasonDuration();
        Season.SubSeason[] vals = Season.SubSeason.VALUES;
        if (dur <= 0) return vals[0];
        int idx = (ticks / dur) % vals.length;
        return vals[idx];
    }

    public static void rebuildFertilityCache() {
        IdentityHashMap<Block, Integer> bm = new IdentityHashMap<>(64);
        IdentityHashMap<Item, Integer> im = new IdentityHashMap<>(64);
        addBlockTag(bm, ModTags.Blocks.SPRING_CROPS, 1);
        addBlockTag(bm, ModTags.Blocks.SUMMER_CROPS, 2);
        addBlockTag(bm, ModTags.Blocks.AUTUMN_CROPS, 4);
        addBlockTag(bm, ModTags.Blocks.WINTER_CROPS, 8);
        addItemTag(im, ModTags.Items.SPRING_CROPS, 1);
        addItemTag(im, ModTags.Items.SUMMER_CROPS, 2);
        addItemTag(im, ModTags.Items.AUTUMN_CROPS, 4);
        addItemTag(im, ModTags.Items.WINTER_CROPS, 8);
        blockMasks = bm;
        itemMasks = im;
    }

    private static void addBlockTag(IdentityHashMap<Block, Integer> map, TagKey<Block> tag, int bit) {
        BuiltInRegistries.BLOCK.get(tag).ifPresent((HolderSet.Named<Block> set) -> {
            for (Holder<Block> h : set) {
                Block b = h.value();
                Integer prev = map.get(b);
                map.put(b, prev == null ? bit : (prev.intValue() | bit));
            }
        });
    }

    private static void addItemTag(IdentityHashMap<Item, Integer> map, TagKey<Item> tag, int bit) {
        BuiltInRegistries.ITEM.get(tag).ifPresent((HolderSet.Named<Item> set) -> {
            for (Holder<Item> h : set) {
                Item it = h.value();
                Integer prev = map.get(it);
                map.put(it, prev == null ? bit : (prev.intValue() | bit));
            }
        });
    }

    public static int getSeedSeasonMask(Item item) {
        Integer mask = itemMasks.get(item);
        return mask == null ? 0 : mask.intValue();
    }

    public static boolean isCropFast(BlockState state) {
        return blockMasks.containsKey(state.getBlock());
    }

    public static boolean isGlassAboveBlockFast(Level level, BlockPos pos) {
        BlockPos.MutableBlockPos m = new BlockPos.MutableBlockPos();
        int x = pos.getX();
        int y = pos.getY();
        int z = pos.getZ();
        for (int i = 1; i <= 16; i++) {
            m.set(x, y + i, z);
            if (level.getBlockState(m).is(ModTags.Blocks.GREENHOUSE_GLASS)) {
                return true;
            }
        }
        return false;
    }

    public static void onCropGrowthFast(Level level, BlockPos pos, BlockState state, CallbackInfo ci) {
        if (!ModConfig.fertility.seasonalCrops) return;
        Integer maskObj = blockMasks.get(state.getBlock());
        if (maskObj == null) return;
        int mask = maskObj.intValue();

        if (!isCropFertileFast(mask, level, pos) && !isGlassAboveBlockFast(level, pos)) {
            int behavior = ModConfig.fertility.outOfSeasonCropBehavior;
            if (behavior == 0) {
                if (level.getRandom().nextInt(6) != 0) {
                    ci.cancel();
                }
            } else if (behavior == 1) {
                ci.cancel();
            } else if (behavior == 2) {
                if (!state.is(ModTags.Blocks.UNBREAKABLE_INFERTILE_CROPS)) {
                    level.destroyBlock(pos, false);
                }
                ci.cancel();
            }
        }
    }

    private static boolean isCropFertileFast(int mask, Level level, BlockPos pos) {
        if (pos.getY() < ModConfig.fertility.undergroundFertilityLevel && !level.canSeeSky(pos)) {
            return true;
        }
        if (!ModConfig.seasons.isDimensionWhitelisted(level.dimension())) {
            return true;
        }
        Holder<Biome> biome = level.getBiome(pos);
        if (biome.is(ModTags.Biomes.INFERTILE_BIOMES)) {
            return false;
        }
        if (biome.is(ModTags.Biomes.BLACKLISTED_BIOMES)) {
            return true;
        }
        if (biome.is(ModTags.Biomes.TROPICAL_BIOMES)) {
            return (mask & 2) != 0;
        }
        if (!biome.value().warmEnoughToRain(pos, level.getSeaLevel())) {
            return (mask & 8) != 0;
        }
        Season season = SeasonHelper.getSeasonState(level).getSeason();
        int bit = switch (season) {
            case SPRING -> 1;
            case SUMMER -> 2;
            case AUTUMN -> 4;
            case WINTER -> 8;
        };
        return (mask & bit) != 0;
    }

    public static BlockPos meltInChunkFast(ServerLevel level, LevelChunk chunk, float chance) {
        if (chance <= 0.0f) return null;
        if (level.getRandom().nextFloat() >= chance) return null;

        boolean genSnow = ModConfig.seasons.generateSnow;
        boolean genIce = ModConfig.seasons.generateIce;
        if (!genSnow && !genIce) return null;

        int rx = level.getRandom().nextInt(16);
        int rz = level.getRandom().nextInt(16);
        int y = chunk.getHeight(Heightmap.Types.MOTION_BLOCKING, rx, rz) + 1;
        ChunkPos cp = chunk.getPos();
        int wx = cp.getMinBlockX() + rx;
        int wz = cp.getMinBlockZ() + rz;

        BlockPos.MutableBlockPos m = new BlockPos.MutableBlockPos(wx, y, wz);
        if (genSnow) {
            BlockState top = chunk.getBlockState(m);
            if (top.getBlock() == Blocks.SNOW) {
                BlockPos pos = m.immutable();
                Holder<Biome> biome = level.getBiome(pos);
                if (!biome.is(ModTags.Biomes.BLACKLISTED_BIOMES)) {
                    BlockPos below = pos.below();
                    if (SeasonHooks.getBiomeTemperature(level, biome, below, level.getSeaLevel()) >= 0.15f) {
                        level.setBlockAndUpdate(pos, Blocks.AIR.defaultBlockState());
                    }
                }
            }
        }
        if (genIce) {
            m.set(wx, y - 1, wz);
            BlockState belowState = chunk.getBlockState(m);
            if (belowState.getBlock() == Blocks.ICE) {
                BlockPos below = m.immutable();
                Holder<Biome> biome = level.getBiome(below);
                if (!biome.is(ModTags.Biomes.BLACKLISTED_BIOMES)
                        && SeasonHooks.getBiomeTemperature(level, biome, below, level.getSeaLevel()) >= 0.15f) {
                    return below;
                }
            }
        }
        return null;
    }
}
"""

GLITCHCORE_CLIENT_HELPER_JAVA = r"""
package sereneseasons.util;

import com.google.common.collect.Multimap;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.Iterator;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.Holder;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import sereneseasons.api.season.ISeasonColorProvider;
import sereneseasons.api.season.ISeasonState;
import sereneseasons.api.season.Season;
import sereneseasons.api.season.SeasonHelper;
import sereneseasons.init.ModConfig;
import sereneseasons.init.ModTags;
import sereneseasons.season.SeasonColorHandlers;

public final class OalgoSereneClientHelper {
    public static final boolean OALGO_OPT_V1 = true;

    private static volatile ResourceKey<Level> lastDimension;
    private static volatile Season.SubSeason lastSubSeason;

    private static final ThreadLocal<ColorCache> COLOR_CACHE = ThreadLocal.withInitial(ColorCache::new);

    private static final class ColorCache {
        Registry<Biome> registry;
        final IdentityHashMap<Biome, Holder.Reference<Biome>> holders = new IdentityHashMap<>(128);
        ClientLevel level;
        long gameTime = Long.MIN_VALUE;
        boolean whitelisted;
        ISeasonState seasonState;
    }

    private OalgoSereneClientHelper() {}

    public static int resolveSeasonalColor(
            SeasonColorHandlers.ResolverType type,
            Biome biome,
            double x,
            double z,
            int baseColor,
            Multimap<SeasonColorHandlers.ResolverType, SeasonColorHandlers.ColorOverride> overrides) {
        ClientLevel level = Minecraft.getInstance().level;
        if (level == null) return baseColor;

        ColorCache cache = COLOR_CACHE.get();
        long gt = level.getGameTime();
        if (cache.level != level || cache.gameTime != gt) {
            cache.level = level;
            cache.gameTime = gt;
            cache.whitelisted = ModConfig.seasons.isDimensionWhitelisted(level.dimension());
            cache.seasonState = cache.whitelisted ? SeasonHelper.getSeasonState(level) : null;
        }
        if (!cache.whitelisted && (overrides == null || overrides.isEmpty())) {
            return baseColor;
        }

        Registry<Biome> reg = level.registryAccess().lookupOrThrow(Registries.BIOME);
        if (cache.registry != reg) {
            cache.registry = reg;
            cache.holders.clear();
        }
        Holder.Reference<Biome> holder = cache.holders.get(biome);
        if (holder == null) {
            holder = reg.getResourceKey(biome).flatMap(reg::get).orElse(null);
            if (holder == null) return baseColor;
            cache.holders.put(biome, holder);
        }

        ISeasonState state = cache.seasonState != null ? cache.seasonState : SeasonHelper.getSeasonState(level);
        ISeasonColorProvider provider = holder.is(ModTags.Biomes.TROPICAL_BIOMES)
                ? state.getTropicalSeason()
                : state.getSubSeason();

        int seasonal;
        if (!cache.whitelisted || holder.is(ModTags.Biomes.BLACKLISTED_BIOMES)) {
            seasonal = baseColor;
        } else {
            int overlay;
            float sat;
            if (type == SeasonColorHandlers.ResolverType.GRASS) {
                if (ModConfig.seasons.changeGrassColor) {
                    overlay = provider.getGrassOverlay();
                    sat = provider.getGrassSaturationMultiplier();
                } else {
                    overlay = Season.SubSeason.MID_SUMMER.getGrassOverlay();
                    sat = Season.SubSeason.MID_SUMMER.getGrassSaturationMultiplier();
                }
            } else {
                if (ModConfig.seasons.changeFoliageColor) {
                    overlay = provider.getFoliageOverlay();
                    sat = provider.getFoliageSaturationMultiplier();
                } else {
                    overlay = Season.SubSeason.MID_SUMMER.getFoliageOverlay();
                    sat = Season.SubSeason.MID_SUMMER.getFoliageSaturationMultiplier();
                }
            }
            int blended = (overlay == 0xFFFFFF) ? baseColor : SeasonColorUtil.overlayBlend(baseColor, overlay);
            if (holder.is(ModTags.Biomes.LESSER_COLOR_CHANGE_BIOMES)) {
                blended = SeasonColorUtil.mixColours(blended, baseColor, 0.75f);
            }
            seasonal = (sat != -1.0f) ? OalgoSereneOptHelper.saturateRgbPrimitive(blended, sat) : blended;
        }

        if (overrides == null || overrides.isEmpty()) {
            return seasonal;
        }
        int out = seasonal;
        Collection<SeasonColorHandlers.ColorOverride> list = overrides.get(type);
        if (!list.isEmpty()) {
            Iterator<SeasonColorHandlers.ColorOverride> it = list.iterator();
            while (it.hasNext()) {
                out = it.next().apply(baseColor, seasonal, out, holder, x, z);
            }
        }
        return out;
    }

    public static void handleClientSeasonTick(ResourceKey<Level> dim, int nextTick) {
        Season.SubSeason current = OalgoSereneOptHelper.computeSubSeasonNoAlloc(nextTick);
        ResourceKey<Level> prevDim = lastDimension;
        Season.SubSeason prevSeason = lastSubSeason;
        if (prevDim != dim) {
            lastDimension = dim;
            lastSubSeason = current;
            return;
        }
        if (current != prevSeason) {
            Minecraft mc = Minecraft.getInstance();
            if (mc.levelExtractor != null) {
                mc.levelExtractor.allChanged();
            }
            lastSubSeason = current;
        }
    }
}
"""

ABNORMALS_HELPER_JAVA = r"""
package com.teamabnormals.blueprint.core.util;

import com.teamabnormals.autumnity.core.registry.AutumnityItems;
import com.teamabnormals.upgrade_aquatic.core.UAConfig;
import com.teamabnormals.upgrade_aquatic.core.other.UADataMaps;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.level.block.Block;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

public final class OalgoAbnormalsOptHelper {
    public static final boolean OALGO_OPT_V1 = true;

    private OalgoAbnormalsOptHelper() {}

    public static void updateSnailShellKnockback(EntityTickEvent.Post event, AttributeModifier mod) {
        Entity e = event.getEntity();
        if (!(e instanceof LivingEntity living)) return;
        AttributeInstance attr = living.getAttribute(Attributes.KNOCKBACK_RESISTANCE);
        if (attr == null) return;
        boolean shouldHave = living.isCrouching()
                && living.getItemBySlot(EquipmentSlot.CHEST).getItem() == AutumnityItems.SNAIL_SHELL_CHESTPLATE.get();
        boolean has = attr.hasModifier(mod.id());
        if (shouldHave) {
            if (!has) attr.addTransientModifier(mod);
        } else if (has) {
            attr.removeModifier(mod);
        }
    }

    public static boolean isBubbleColumnRenewableCandidate(Block block) {
        if (!UAConfig.COMMON.renewableSand.get()) return false;
        return block.builtInRegistryHolder().getData(UADataMaps.BUBBLE_COLUMN_RENEWABLES) != null;
    }
}
"""

ABNORMALS_CLIENT_HELPER_JAVA = r"""
package com.teamabnormals.blueprint.core.util;

import com.teamabnormals.atmospheric.core.registry.datapack.AtmosphericBiomes;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.biome.Biome;
import net.neoforged.neoforge.client.event.ViewportEvent;

public final class OalgoAbnormalsClientHelper {
    public static final boolean OALGO_OPT_V1 = true;

    private OalgoAbnormalsClientHelper() {}

    public static void onRenderFogFast(ViewportEvent.RenderFog event) {
        Entity entity = event.getCamera().entity();
        if (!(entity instanceof LocalPlayer player)) return;
        Level level = player.level();
        BlockPos pos = player.blockPosition();
        Holder<Biome> biome = level.getBiome(pos);
        if (biome.is(AtmosphericBiomes.GRIMWOODS) && level.getBrightness(LightLayer.SKY, pos) > 0) {
            event.setNearPlaneDistance(0.0f);
            event.setFarPlaneDistance(Math.min(event.getFarPlaneDistance(), 48.0f));
        }
    }
}
"""

YUNGS_HELPER_JAVA = r"""
package com.yungnickyoung;

import net.minecraft.core.BlockPos;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.TagKey;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.levelgen.structure.Structure;

public final class OalgoYungsOptHelper {
    public static final boolean OALGO_OPT_V1 = true;

    private static volatile RegistryAccess cachedAccess;
    private static volatile Structure cachedFortress;

    private OalgoYungsOptHelper() {}

    public static Structure getBetterFortress(ServerLevel level, ResourceKey<Structure> key) {
        RegistryAccess ra = level.registryAccess();
        if (ra == cachedAccess) {
            return cachedFortress;
        }
        Structure s = ra.lookupOrThrow(Registries.STRUCTURE).getValue(key);
        cachedFortress = s;
        cachedAccess = ra;
        return s;
    }

    public static BlockPos findTallestBlock(BlockGetter level, BlockPos origin, int radius, boolean allowUnplaceable, TagKey<Block> cannotPlaceOn) {
        BlockPos best = null;
        int bestY = level.getMinY();
        int maxY = level.getMaxY() - 1;
        int ox = origin.getX();
        int oz = origin.getZ();
        BlockPos.MutableBlockPos m = new BlockPos.MutableBlockPos();
        for (int dx = -radius; dx <= radius; dx++) {
            int wx = ox + dx;
            for (int dz = -radius; dz <= radius; dz++) {
                if (dx == 0 && dz == 0 && !allowUnplaceable) continue;
                int wz = oz + dz;
                int stopY = best == null ? level.getMinY() : bestY;
                for (int y = maxY; y > stopY; y--) {
                    m.set(wx, y, wz);
                    BlockState bs = level.getBlockState(m);
                    if (bs.isCollisionShapeFullBlock(level, m) && (allowUnplaceable || !bs.is(cannotPlaceOn))) {
                        best = m.immutable();
                        bestY = y;
                        break;
                    }
                }
            }
        }
        return best == null ? origin : best;
    }

    public static BlockPos findValidSpawnInChunk(LevelChunk chunk) {
        int minX = chunk.getPos().getMinBlockX();
        int maxX = chunk.getPos().getMaxBlockX();
        int minZ = chunk.getPos().getMinBlockZ();
        int maxZ = chunk.getPos().getMaxBlockZ();
        int maxY = chunk.getHighestSectionPosition() + 15;
        BlockPos best = null;
        double bestDist = 0.0;
        BlockPos.MutableBlockPos m = new BlockPos.MutableBlockPos();
        BlockPos.MutableBlockPos mUp = new BlockPos.MutableBlockPos();
        for (int y = 30; y <= maxY; y++) {
            for (int z = minZ; z <= maxZ; z++) {
                for (int x = minX; x <= maxX; x++) {
                    m.set(x, y, z);
                    BlockState bs = chunk.getBlockState(m);
                    if (!bs.is(Blocks.END_STONE)) continue;
                    mUp.set(x, y + 1, z);
                    if (!chunk.getBlockState(mUp).isAir()) continue;
                    mUp.set(x, y + 2, z);
                    if (!chunk.getBlockState(mUp).isAir()) continue;
                    double dx = (x + 0.5);
                    double dy = (y + 0.5);
                    double dz = (z + 0.5);
                    double dist = dx * dx + dy * dy + dz * dz;
                    if (best == null || dist < bestDist) {
                        best = m.immutable();
                        bestDist = dist;
                    }
                }
            }
        }
        return best;
    }
}
"""

# ---------------------------------------------------------------------------
# Java ASM Patcher Tool (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS)
# ---------------------------------------------------------------------------

ASM_PATCHER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchOptStructuresSeasons {
    public static void main(String[] args) throws Exception {
        String op = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        byte[] result;
        switch (op) {
            case "moogs_ars" -> result = patchMoogsArs(raw);
            case "gc_event_mgr" -> result = patchGcEventManager(raw);
            case "gc_mixin_item" -> result = patchGcMixinItemStack(raw);
            case "gc_color_handlers" -> result = patchGcColorHandlers(raw);
            case "gc_color_util" -> result = patchGcColorUtil(raw);
            case "gc_season_client" -> result = patchGcSeasonClient(raw);
            case "gc_mod_fertility" -> result = patchGcModFertility(raw);
            case "gc_crop_handler" -> result = patchGcCropHandler(raw);
            case "gc_random_update" -> result = patchGcRandomUpdate(raw);
            case "gc_glitchcore_helper" -> result = patchGcGlitchCoreHelper(raw);
            case "abn_autumnity" -> result = patchAbnAutumnity(raw);
            case "abn_atm_events" -> result = patchAbnAtmosphericEvents(raw);
            case "abn_atm_client" -> result = patchAbnAtmosphericClient(raw);
            case "abn_bubble_col" -> result = patchAbnBubbleColumn(raw);
            case "abn_goal" -> result = patchAbnGoal(raw, args[3], args[4], args[5], args[6], Integer.parseInt(args[7]), Integer.parseInt(args[8]));
            case "yung_dragon" -> result = patchYungDragon(raw);
            case "yung_fortress_spawn" -> result = patchYungFortressSpawn(raw);
            case "yung_gateway" -> result = patchYungGateway(raw);
            case "retarget_static" -> result = patchRetargetStatic(raw, args[3], args[4], args[5]);
            default -> throw new IllegalArgumentException("Unknown op: " + op);
        }
        verify(result);
        Files.write(outPath, result);
    }

    private static ClassNode read(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] write(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(cn.name, mn);
        }
    }

    private static byte[] patchRetargetStatic(byte[] raw, String oldOwner, String newOwner, String methodName) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && oldOwner.equals(mi.owner) && methodName.equals(mi.name)) {
                    mi.owner = newOwner;
                    changed++;
                }
            }
        }
        if (changed == 0) {
            return raw;
        }
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    // 1. Moogs AdvancedRandomSpread.isPlacementChunk — fix 32-bit int overflow
    private static byte[] patchMoogsArs(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "isPlacementChunk", "(Lnet/minecraft/world/level/chunk/ChunkGeneratorStructureState;II)Z");
        // Find exact sequence: ALOAD 0; GETFIELD minDistanceFromWorldOrigin; INVOKEVIRTUAL Optional.isPresent; IFEQ target
        AbstractInsnNode targetStart = null;
        JumpInsnNode ifeq = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && "minDistanceFromWorldOrigin".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 instanceof MethodInsnNode mi && "isPresent".equals(mi.name) && n2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    targetStart = fi;
                    ifeq = ji;
                    break;
                }
            }
        }
        if (targetStart == null || ifeq == null) throw new IllegalStateException("Unexpected isPlacementChunk layout");
        // Remove instructions strictly between ifeq and ifeq.label (keep ifeq.label + frame!)
        AbstractInsnNode cur = ifeq.getNext();
        while (cur != null && cur != ifeq.label) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        InsnList repl = new InsnList();
        // long bx = ((long) chunkX) * 16L;
        // long bz = ((long) chunkZ) * 16L;
        // long d = ((long) ((Integer) this.minDistanceFromWorldOrigin.get()).intValue());
        // if (bx * bx + bz * bz < d * d) return false;
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new InsnNode(Opcodes.I2L));
        repl.add(new LdcInsnNode(16L));
        repl.add(new InsnNode(Opcodes.LMUL));
        repl.add(new VarInsnNode(Opcodes.LSTORE, 4));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        repl.add(new InsnNode(Opcodes.I2L));
        repl.add(new LdcInsnNode(16L));
        repl.add(new InsnNode(Opcodes.LMUL));
        repl.add(new VarInsnNode(Opcodes.LSTORE, 6));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "minDistanceFromWorldOrigin", "Ljava/util/Optional;"));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        repl.add(new InsnNode(Opcodes.I2L));
        repl.add(new VarInsnNode(Opcodes.LSTORE, 8));
        // if (d > 0L && bx*bx + bz*bz < d*d) return false;
        repl.add(new VarInsnNode(Opcodes.LLOAD, 8));
        repl.add(new InsnNode(Opcodes.LCONST_0));
        repl.add(new InsnNode(Opcodes.LCMP));
        repl.add(new JumpInsnNode(Opcodes.IFLE, ifeq.label));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 4));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 4));
        repl.add(new InsnNode(Opcodes.LMUL));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 6));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 6));
        repl.add(new InsnNode(Opcodes.LMUL));
        repl.add(new InsnNode(Opcodes.LADD));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 8));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 8));
        repl.add(new InsnNode(Opcodes.LMUL));
        repl.add(new InsnNode(Opcodes.LCMP));
        repl.add(new JumpInsnNode(Opcodes.IFGE, ifeq.label));
        repl.add(new InsnNode(Opcodes.ICONST_0));
        repl.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.insert(ifeq, repl);
        if (mn.localVariables != null) mn.localVariables.clear();
        return write(cn);
    }

    // 2. GlitchCore EventManager — add hasListeners(Class)Z
    private static byte[] patchGcEventManager(byte[] raw) {
        ClassNode cn = read(raw);
        for (MethodNode m : cn.methods) {
            if ("hasListeners".equals(m.name) && "(Ljava/lang/Class;)Z".equals(m.desc)) return raw;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "hasListeners", "(Ljava/lang/Class;)Z", null, null);
        LabelNode yes = new LabelNode();
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "glitchcore/event/EventManager", "listeners", "Ljava/util/Map;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, yes));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(yes);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/Class"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
        return write(cn);
    }

    // 3. GlitchCore MixinItemStack — guard copy() & event allocs with hasListeners()
    private static byte[] patchGcMixinItemStack(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mUse = reqMethod(cn, "onUse", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        LabelNode p1 = new LabelNode();
        InsnList g1 = new InsnList();
        g1.add(new LdcInsnNode(Type.getObjectType("glitchcore/event/player/PlayerInteractEvent$UseItem")));
        g1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "glitchcore/event/EventManager", "hasListeners", "(Ljava/lang/Class;)Z", false));
        g1.add(new JumpInsnNode(Opcodes.IFNE, p1));
        g1.add(new InsnNode(Opcodes.RETURN));
        g1.add(p1);
        g1.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/entity/player/Player", "net/minecraft/world/InteractionHand", "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, 0, new Object[]{}));
        mUse.instructions.insert(g1);

        MethodNode mBeg = reqMethod(cn, "onFinishUsingItemBegin", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        clearBody(mBeg);
        LabelNode p2 = new LabelNode();
        mBeg.instructions.add(new LdcInsnNode(Type.getObjectType("glitchcore/event/entity/LivingEntityUseItemEvent$Finish")));
        mBeg.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "glitchcore/event/EventManager", "hasListeners", "(Ljava/lang/Class;)Z", false));
        mBeg.instructions.add(new JumpInsnNode(Opcodes.IFNE, p2));
        mBeg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mBeg.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mBeg.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "finishUsingItemCopy", "Lnet/minecraft/world/item/ItemStack;"));
        mBeg.instructions.add(new InsnNode(Opcodes.RETURN));
        mBeg.instructions.add(p2);
        mBeg.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/entity/LivingEntity", "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, 0, new Object[]{}));
        mBeg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mBeg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mBeg.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        mBeg.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "finishUsingItemCopy", "Lnet/minecraft/world/item/ItemStack;"));
        mBeg.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode mEnd = reqMethod(cn, "onFinishUsingItem", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        clearBody(mEnd);
        LabelNode p3 = new LabelNode();
        mEnd.instructions.add(new LdcInsnNode(Type.getObjectType("glitchcore/event/entity/LivingEntityUseItemEvent$Finish")));
        mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "glitchcore/event/EventManager", "hasListeners", "(Ljava/lang/Class;)Z", false));
        mEnd.instructions.add(new JumpInsnNode(Opcodes.IFNE, p3));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mEnd.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mEnd.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "finishUsingItemCopy", "Lnet/minecraft/world/item/ItemStack;"));
        mEnd.instructions.add(new InsnNode(Opcodes.RETURN));
        mEnd.instructions.add(p3);
        mEnd.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/entity/LivingEntity", "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, 0, new Object[]{}));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mEnd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "finishUsingItemCopy", "Lnet/minecraft/world/item/ItemStack;"));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mEnd.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mEnd.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "finishUsingItemCopy", "Lnet/minecraft/world/item/ItemStack;"));
        mEnd.instructions.add(new TypeInsnNode(Opcodes.NEW, "glitchcore/event/entity/LivingEntityUseItemEvent$Finish"));
        mEnd.instructions.add(new InsnNode(Opcodes.DUP));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "getReturnValue", "()Ljava/lang/Object;", false));
        mEnd.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "glitchcore/event/entity/LivingEntityUseItemEvent$Finish", "<init>", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)V", false));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "glitchcore/event/EventManager", "fire", "(Lglitchcore/event/Event;)V", false));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mEnd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "glitchcore/event/entity/LivingEntityUseItemEvent$Finish", "getResult", "()Lnet/minecraft/world/item/ItemStack;", false));
        mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
        mEnd.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    // 4. SereneSeasons SeasonColorHandlers.resolveColors -> OalgoSereneOptHelper.resolveSeasonalColor
    private static byte[] patchGcColorHandlers(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "resolveColors", "(Lsereneseasons/season/SeasonColorHandlers$ResolverType;Lnet/minecraft/world/level/biome/Biome;DD)I");
        clearBody(mn);
        LabelNode foliage = new LabelNode();
        LabelNode afterBase = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonColorHandlers$ResolverType", "GRASS", "Lsereneseasons/season/SeasonColorHandlers$ResolverType;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, foliage));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "originalGrassColorResolver", "Lnet/minecraft/world/level/ColorResolver;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ColorResolver", "getColor", "(Lnet/minecraft/world/level/biome/Biome;DD)I", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, afterBase));
        mn.instructions.add(foliage);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"sereneseasons/season/SeasonColorHandlers$ResolverType", "net/minecraft/world/level/biome/Biome", Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "originalFoliageColorResolver", "Lnet/minecraft/world/level/ColorResolver;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ColorResolver", "getColor", "(Lnet/minecraft/world/level/biome/Biome;DD)I", true));
        mn.instructions.add(afterBase);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"sereneseasons/season/SeasonColorHandlers$ResolverType", "net/minecraft/world/level/biome/Biome", Opcodes.DOUBLE, Opcodes.DOUBLE}, 1, new Object[]{Opcodes.INTEGER}));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "resolverOverrides", "Lcom/google/common/collect/Multimap;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneClientHelper", "resolveSeasonalColor", "(Lsereneseasons/season/SeasonColorHandlers$ResolverType;Lnet/minecraft/world/level/biome/Biome;DDI" + "Lcom/google/common/collect/Multimap;)I", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return write(cn);
    }

    // 5. SereneSeasons SeasonColorUtil.saturateColour -> primitive zero-alloc
    private static byte[] patchGcColorUtil(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "saturateColour", "(IF)I");
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.FLOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneOptHelper", "saturateRgbPrimitive", "(IF)I", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return write(cn);
    }

    // 6. SereneSeasons SeasonHandlerClient.onClientTick -> per-dimension lastSeason, no SeasonTime alloc
    private static byte[] patchGcSeasonClient(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "onClientTick", "(Lglitchcore/event/TickEvent$Client;)V");
        clearBody(mn);
        LabelNode ret = new LabelNode();
        LabelNode isZero = new LabelNode();
        LabelNode afterTick = new LabelNode();
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "glitchcore/event/TickEvent$Client", "getPhase", "()Lglitchcore/event/TickEvent$Phase;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "glitchcore/event/TickEvent$Phase", "END", "Lglitchcore/event/TickEvent$Phase;"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, ret));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/init/ModConfig", "seasons", "Lsereneseasons/config/SeasonsConfig;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "sereneseasons/config/SeasonsConfig", "isDimensionWhitelisted", "(Lnet/minecraft/resources/ResourceKey;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, ret));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clientSeasonCycleTicks", "Ljava/util/HashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, isZero));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IADD));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "sereneseasons/season/SeasonTime", "ZERO", "Lsereneseasons/season/SeasonTime;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "sereneseasons/season/SeasonTime", "getCycleDuration", "()I", false));
        mn.instructions.add(new InsnNode(Opcodes.IREM));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, afterTick));
        mn.instructions.add(isZero);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"glitchcore/event/TickEvent$Client", "net/minecraft/client/player/LocalPlayer", "net/minecraft/resources/ResourceKey", "java/lang/Integer"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(afterTick);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"glitchcore/event/TickEvent$Client", "net/minecraft/client/player/LocalPlayer", "net/minecraft/resources/ResourceKey", "java/lang/Integer"}, 1, new Object[]{Opcodes.INTEGER}));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clientSeasonCycleTicks", "Ljava/util/HashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneClientHelper", "handleClientSeasonTick", "(Lnet/minecraft/resources/ResourceKey;I)V", false));
        mn.instructions.add(ret);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"glitchcore/event/TickEvent$Client"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    // 7. SereneSeasons ModFertility: hook populate() -> rebuildFertilityCache(), fast tooltip lookup
    private static byte[] patchGcModFertility(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mPop = reqMethod(cn, "populate", "()V");
        for (AbstractInsnNode n = mPop.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                mPop.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneOptHelper", "rebuildFertilityCache", "()V", false));
            }
        }
        // Replace setupTooltips String lookup: BuiltInRegistries.ITEM.getKey(item).toString() + seedSeasons.containsKey/get
        MethodNode mTip = reqMethod(cn, "setupTooltips", "(Lglitchcore/event/client/ItemTooltipEvent;)V");
        LabelNode skip = new LabelNode();
        AbstractInsnNode afterMask = null;
        for (AbstractInsnNode n = mTip.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "intValue".equals(mi.name) && "java/lang/Integer".equals(mi.owner)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 2) {
                    afterMask = vi.getNext();
                    break;
                }
            }
        }
        if (afterMask == null) throw new IllegalStateException("Unexpected setupTooltips layout");
        // Replace `if (!seasonalCrops) return;` target: cut [BuiltInRegistries.ITEM, afterMask)
        AbstractInsnNode startCut = null;
        for (AbstractInsnNode n = mTip.instructions.getFirst(); n != afterMask; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "ITEM".equals(fi.name) && "net/minecraft/core/registries/BuiltInRegistries".equals(fi.owner)) {
                startCut = fi;
                break;
            }
        }
        if (startCut == null) throw new IllegalStateException("Missing BuiltInRegistries.ITEM in setupTooltips");
        AbstractInsnNode cur = startCut;
        while (cur != null && cur != afterMask) {
            AbstractInsnNode nx = cur.getNext();
            mTip.instructions.remove(cur);
            cur = nx;
        }
        // Any remaining FrameNode after afterMask still declares slot 1 as java/lang/String; change it to TOP (never read again).
        for (AbstractInsnNode n = afterMask; n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 1 && "java/lang/String".equals(fn.local.get(1))) {
                fn.local.set(1, Opcodes.TOP);
            }
        }
        LabelNode proceed = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "glitchcore/event/client/ItemTooltipEvent", "getStack", "()Lnet/minecraft/world/item/ItemStack;", false));
        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        fast.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneOptHelper", "getSeedSeasonMask", "(Lnet/minecraft/world/item/Item;)I", false));
        fast.add(new VarInsnNode(Opcodes.ISTORE, 2));
        fast.add(new VarInsnNode(Opcodes.ILOAD, 2));
        fast.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        fast.add(new InsnNode(Opcodes.RETURN));
        fast.add(proceed);
        fast.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"glitchcore/event/client/ItemTooltipEvent", Opcodes.TOP, Opcodes.INTEGER}, 0, new Object[]{}));
        mTip.instructions.insertBefore(afterMask, fast);
        // Clean local variable table (slot 1 was String, no longer assigned)
        if (mTip.localVariables != null) mTip.localVariables.clear();
        return write(cn);
    }

    // 8. SeasonalCropGrowthHandler.onCropGrowth -> OalgoSereneOptHelper.onCropGrowthFast
    private static byte[] patchGcCropHandler(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "onCropGrowth", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneOptHelper", "onCropGrowthFast", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    // 9. RandomUpdateHandler.meltInChunk -> OalgoGlitchCoreHelper.findMeltCandidate (single-lookup, satisfies v23_glitchcore_rework!)
    private static byte[] patchGcRandomUpdate(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "meltInChunk", "(Lnet/minecraft/server/level/ChunkMap;Lnet/minecraft/world/level/chunk/LevelChunk;F)V");
        clearBody(mn);
        LabelNode done = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ChunkMap", "level", "Lnet/minecraft/server/level/ServerLevel;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoGlitchCoreHelper", "findMeltCandidate", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/chunk/LevelChunk;F)Lnet/minecraft/core/BlockPos;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "ICE", "Lnet/minecraft/world/level/block/Block;"));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/IceBlock"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/IceBlock", "melt", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", false));
        mn.instructions.add(done);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/server/level/ChunkMap", "net/minecraft/world/level/chunk/LevelChunk", Opcodes.FLOAT, "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    // 9b. OalgoGlitchCoreHelper.findMeltCandidate -> delegate directly to OalgoSereneOptHelper.meltInChunkFast
    private static byte[] patchGcGlitchCoreHelper(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "findMeltCandidate", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/chunk/LevelChunk;F)Lnet/minecraft/core/BlockPos;");
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "sereneseasons/util/OalgoSereneOptHelper", "meltInChunkFast", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/chunk/LevelChunk;F)Lnet/minecraft/core/BlockPos;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return write(cn);
    }

    // 10. Abnormals AutumnityEvents.onSnailShellChestplateSneak
    private static byte[] patchAbnAutumnity(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "onSnailShellChestplateSneak", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Post;)V");
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "KNOCKBACK_MODIFIER", "Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper", "updateSnailShellKnockback", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Post;Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    // 11. Abnormals AtmosphericEvents.livingTick — fetch getPersistentData() ONCE, skip 3 lookups if empty
    private static byte[] patchAbnAtmosphericEvents(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "livingTick", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)V");
        // Find exact instructions: ALOAD 1; INVOKEVIRTUAL getPersistentData -> LDC "IncomingDamage" ... up to offset 79 (ALOAD 0; getEntity; ServerPlayer)
        AbstractInsnNode firstGetPd = null;
        AbstractInsnNode serverPlayerCheck = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (firstGetPd == null && n instanceof MethodInsnNode mi && "getPersistentData".equals(mi.name)) {
                firstGetPd = n.getPrevious(); // ALOAD 1
            } else if (firstGetPd != null && serverPlayerCheck == null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                // Step back to ALOAD 0 (event.getEntity())
                AbstractInsnNode back = n.getPrevious();
                while (back != null && !(back instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
                    back = back.getPrevious();
                }
                serverPlayerCheck = back;
                break;
            }
        }
        if (firstGetPd == null || serverPlayerCheck == null) {
            throw new IllegalStateException("Unexpected AtmosphericEvents.livingTick layout");
        }
        // Replace all getPersistentData() inside [firstGetPd, serverPlayerCheck) with ALOAD 6 (cached CompoundTag)
        // First insert `CompoundTag pd = living.getPersistentData(); if (!pd.isEmpty()) { ... }`
        LabelNode skipPd = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getPersistentData", "()Lnet/minecraft/nbt/CompoundTag;", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 6));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 6));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "isEmpty", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, skipPd));
        mn.instructions.insertBefore(firstGetPd, pre);

        for (AbstractInsnNode n = firstGetPd; n != null && n != serverPlayerCheck; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mi && "getPersistentData".equals(mi.name)) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    mn.instructions.set(prev, new VarInsnNode(Opcodes.ALOAD, 6));
                    mn.instructions.remove(n);
                }
            }
            n = nx;
        }
        // Remove any existing FrameNode sitting right before serverPlayerCheck (prevents duplicate frame at same offset -> bad delta!).
        for (AbstractInsnNode b = serverPlayerCheck.getPrevious(); b != null && (b instanceof FrameNode || b instanceof LineNumberNode || b instanceof LabelNode); ) {
            AbstractInsnNode bp = b.getPrevious();
            if (b instanceof FrameNode) mn.instructions.remove(b);
            b = bp;
        }
        InsnList post = new InsnList();
        post.add(skipPd);
        post.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/neoforged/neoforge/event/tick/EntityTickEvent$Pre", "net/minecraft/world/entity/LivingEntity"}, 0, new Object[]{}));
        mn.instructions.insertBefore(serverPlayerCheck, post);
        if (mn.localVariables != null) mn.localVariables.clear();
        return write(cn);
    }

    // 12. Abnormals AtmosphericClientEvents.onRenderFog
    private static byte[] patchAbnAtmosphericClient(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "onRenderFog", "(Lnet/neoforged/neoforge/client/event/ViewportEvent$RenderFog;)V");
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/teamabnormals/blueprint/core/util/OalgoAbnormalsClientHelper", "onRenderFogFast", "(Lnet/neoforged/neoforge/client/event/ViewportEvent$RenderFog;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    // 13. Abnormals BubbleColumnBlockMixin.randomTick — check renewableSand & data map BEFORE AABB + getEntitiesOfClass
    private static byte[] patchAbnBubbleColumn(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "randomTick", "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V");
        // Find `astore 6` (Block blockAbove) and inject early-return right after it!
        AbstractInsnNode afterBlock = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 6) {
                afterBlock = n;
                break;
            }
        }
        if (afterBlock == null) throw new IllegalStateException("Unexpected BubbleColumnBlockMixin.randomTick layout");
        LabelNode proceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper", "isBubbleColumnRenewableCandidate", "(Lnet/minecraft/world/level/block/Block;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, proceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(proceed);
        guard.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{cn.name, "net/minecraft/world/level/block/state/BlockState", "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos", "net/minecraft/util/RandomSource", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/Block"}, 0, new Object[]{}));
        mn.instructions.insert(afterBlock, guard);
        return write(cn);
    }

    // 14. Abnormals Goal.canUse()Z staggered tick-throttle guard (skips optional cooldown header if present)
    private static byte[] patchAbnGoal(byte[] raw, String expectedCls, String fieldOwner, String fieldName, String fieldDesc, int mask, int skipTimerHeader) {
        ClassNode cn = read(raw);
        if (!expectedCls.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
        MethodNode mn = reqMethod(cn, "canUse", "()Z");
        // Idempotency guard
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && "tickCount".equals(fi.name) && "I".equals(fi.desc)) {
                AbstractInsnNode nx = insn;
                for (int k = 0; k < 8 && nx != null; k++, nx = nx.getNext()) {
                    if (nx.getOpcode() == Opcodes.IAND) return raw;
                }
            }
        }
        AbstractInsnNode insertPos = mn.instructions.getFirst();
        if (skipTimerHeader == 1) {
            // Skip `if (this.timer > 0) { this.timer--; return false; }` at method entry
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE) {
                    // Confirm a RETURN occurs before ji.label
                    boolean hasRet = false;
                    for (AbstractInsnNode t = ji.getNext(); t != null && t != ji.label; t = t.getNext()) {
                        if (t.getOpcode() == Opcodes.IRETURN) { hasRet = true; break; }
                    }
                    if (hasRet) {
                        // Insert AFTER the FrameNode at ji.label (if any)
                        AbstractInsnNode after = ji.label.getNext();
                        while (after instanceof FrameNode || after instanceof LineNumberNode) after = after.getNext();
                        if (after != null) {
                            insertPos = after;
                            break;
                        }
                    }
                }
            }
        }
        String entityInternal = fieldDesc.substring(1, fieldDesc.length() - 1);
        LabelNode proceed = new LabelNode();
        InsnList inj = new InsnList();
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, fieldOwner, fieldName, fieldDesc));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, entityInternal, "tickCount", "I"));
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, fieldOwner, fieldName, fieldDesc));
        inj.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityInternal, "getId", "()I", false));
        inj.add(new InsnNode(Opcodes.IADD));
        inj.add(mask == 3 ? new InsnNode(Opcodes.ICONST_3) : new IntInsnNode(Opcodes.BIPUSH, mask));
        inj.add(new InsnNode(Opcodes.IAND));
        inj.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        inj.add(new InsnNode(Opcodes.ICONST_0));
        inj.add(new InsnNode(Opcodes.IRETURN));
        inj.add(proceed);
        inj.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{expectedCls}, 0, new Object[]{}));
        mn.instructions.insertBefore(insertPos, inj);
        return write(cn);
    }

    // 15. Yungs EnderDragonFightMixin.betterendisland_tickFight — fix ticksSinceLastPlayerScan -> ticksSinceDragonSeen + ChunkPos.ZERO
    private static byte[] patchYungDragon(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "betterendisland_tickFight", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        int fixedRefs = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "MAX_TICKS_BEFORE_DRAGON_RESPAWN".equals(fi.name)) {
                // Walk backwards to replace the immediately preceding GETFIELD & PUTFIELD ticksSinceLastPlayerScan
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof FieldInsnNode bf && "ticksSinceLastPlayerScan".equals(bf.name)) {
                        bf.name = "ticksSinceDragonSeen";
                        fixedRefs++;
                        if (fixedRefs == 2) break;
                    }
                }
            }
        }
        if (fixedRefs != 2) throw new IllegalStateException("Expected 2 ticksSinceLastPlayerScan fixes, got " + fixedRefs);
        // Replace `NEW ChunkPos; DUP; ICONST_0; ICONST_0; INVOKESPECIAL ChunkPos.<init>(II)V` with `GETSTATIC ChunkPos.ZERO`
        int chunkZeroCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/level/ChunkPos".equals(ti.desc)) {
                AbstractInsnNode a1 = nextReal(ti);
                AbstractInsnNode a2 = a1 == null ? null : nextReal(a1);
                AbstractInsnNode a3 = a2 == null ? null : nextReal(a2);
                AbstractInsnNode a4 = a3 == null ? null : nextReal(a3);
                if (a1 != null && a1.getOpcode() == Opcodes.DUP
                        && a2 != null && a2.getOpcode() == Opcodes.ICONST_0
                        && a3 != null && a3.getOpcode() == Opcodes.ICONST_0
                        && a4 instanceof MethodInsnNode mi && "<init>".equals(mi.name) && "(II)V".equals(mi.desc)) {
                    nx = a4.getNext();
                    mn.instructions.set(ti, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/ChunkPos", "ZERO", "Lnet/minecraft/world/level/ChunkPos;"));
                    mn.instructions.remove(a1);
                    mn.instructions.remove(a2);
                    mn.instructions.remove(a3);
                    mn.instructions.remove(a4);
                    chunkZeroCount++;
                }
            }
            n = nx;
        }
        if (chunkZeroCount < 1) throw new IllegalStateException("Expected ChunkPos(0,0) replacement");
        return write(cn);
    }

    // 16. Yungs FixMobSpawningMixin.betterfortresses_fixMobSpawning — cache Structure lookup per RegistryAccess
    private static byte[] patchYungFortressSpawn(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mn = reqMethod(cn, "betterfortresses_fixMobSpawning", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/MobCategory;Lnet/minecraft/world/level/StructureManager;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (start == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode mi && "registryAccess".equals(mi.name)) {
                    start = n;
                }
            } else if (start != null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "net/minecraft/world/level/levelgen/structure/Structure".equals(ti.desc)) {
                end = ti;
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("Unexpected FixMobSpawningMixin layout");
        AbstractInsnNode cur = start.getNext();
        while (cur != null && cur != end) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        InsnList repl = new InsnList();
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BETTER_FORTRESS", "Lnet/minecraft/resources/ResourceKey;"));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/yungnickyoung/OalgoYungsOptHelper", "getBetterFortress", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/world/level/levelgen/structure/Structure;", false));
        mn.instructions.insert(start, repl);
        mn.instructions.remove(end);
        return write(cn);
    }

    // 17. Yungs TheEndGatewayBlockEntityMixin -> MutableBlockPos helpers
    private static byte[] patchYungGateway(byte[] raw) {
        ClassNode cn = read(raw);
        MethodNode mTall = reqMethod(cn, "betterendisland_findTallestBlock", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;IZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        clearBody(mTall);
        mTall.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mTall.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mTall.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mTall.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mTall.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mTall.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CANNOT_PLACE_ON", "Lnet/minecraft/tags/TagKey;"));
        mTall.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/yungnickyoung/OalgoYungsOptHelper", "findTallestBlock", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;IZLnet/minecraft/tags/TagKey;)Lnet/minecraft/core/BlockPos;", false));
        mTall.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
        mTall.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode mSpawn = reqMethod(cn, "betterendisland_findValidSpawnInChunk", "(Lnet/minecraft/world/level/chunk/LevelChunk;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        clearBody(mSpawn);
        mSpawn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mSpawn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mSpawn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/yungnickyoung/OalgoYungsOptHelper", "findValidSpawnInChunk", "(Lnet/minecraft/world/level/chunk/LevelChunk;)Lnet/minecraft/core/BlockPos;", false));
        mSpawn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
        mSpawn.instructions.add(new InsnNode(Opcodes.RETURN));
        return write(cn);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }
}
"""

# (class_internal, field_owner, field_name, field_desc, mask, skip_timer_header)
ABNORMALS_GOALS = (
    # Combat / flee / target (mask = 3, 5 Hz)
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpAvoidEntityGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpAvoidEntityGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 3, 0),
    ("com/teamabnormals/environmental/common/entity/ai/goal/zebroid/ZebraFleeGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/zebroid/ZebraFleeGoal",
     "zebra", "Lcom/teamabnormals/environmental/common/entity/animal/zebroid/Zebra;", 3, 1),
    ("com/teamabnormals/upgrade_aquatic/common/entity/monster/Flare$AttackLivingEntityGoal",
     "com/teamabnormals/upgrade_aquatic/common/entity/monster/Flare$AttackLivingEntityGoal",
     "this$0", "Lcom/teamabnormals/upgrade_aquatic/common/entity/monster/Flare;", 3, 1),
    ("com/teamabnormals/blueprint/common/entity/ai/PredicateAttackGoal",
     "net/minecraft/world/entity/ai/goal/target/TargetGoal",
     "mob", "Lnet/minecraft/world/entity/Mob;", 3, 0),
    # Passive herd / item / tempt / block-search (mask = 7, 2.5 Hz)
    ("com/teamabnormals/buzzier_bees/common/entity/ai/goal/BearFindItemsGoal",
     "com/teamabnormals/buzzier_bees/common/entity/ai/goal/BearFindItemsGoal",
     "bear", "Lcom/teamabnormals/buzzier_bees/common/entity/animal/GrizzlyBear;", 7, 0),
    ("com/teamabnormals/atmospheric/common/entity/ai/goal/CochinealEatDragonFruitGoal",
     "com/teamabnormals/atmospheric/common/entity/ai/goal/CochinealEatDragonFruitGoal",
     "cochineal", "Lcom/teamabnormals/atmospheric/common/entity/Cochineal;", 7, 0),
    ("com/teamabnormals/environmental/common/entity/ai/goal/slabfish/SlabbyFollowParentGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/slabfish/SlabbyFollowParentGoal",
     "childAnimal", "Lcom/teamabnormals/environmental/common/entity/animal/slabfish/Slabfish;", 7, 0),
    ("com/teamabnormals/environmental/common/entity/ai/goal/tapir/TapirTemptGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/tapir/TapirTemptGoal",
     "tapir", "Lcom/teamabnormals/environmental/common/entity/animal/Tapir;", 7, 1),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpGroomGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpGroomGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 0),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpShareBananaGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpShareBananaGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 0),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpSitGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpSitGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 1),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpTemptBananaGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpTemptBananaGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 1),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpJumpOnBouncyGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpJumpOnBouncyGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 0),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpPlayNoteBlockGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpPlayNoteBlockGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 0),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpShakeBundleGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpShakeBundleGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7, 0),
    ("com/teamabnormals/environmental/common/entity/ai/goal/CatLeapAtDwarfSpruceGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/CatLeapAtDwarfSpruceGoal",
     "cat", "Lnet/minecraft/world/entity/animal/feline/Cat;", 7, 1),
    ("com/teamabnormals/upgrade_aquatic/common/entity/ai/goal/pike/PikeTemptGoal",
     "com/teamabnormals/upgrade_aquatic/common/entity/ai/goal/pike/PikeTemptGoal",
     "pike", "Lcom/teamabnormals/upgrade_aquatic/common/entity/animal/Pike;", 7, 1),
    ("com/teamabnormals/upgrade_aquatic/common/entity/ai/goal/thrasher/ThrasherFindDetectionPointGoal",
     "com/teamabnormals/upgrade_aquatic/common/entity/ai/goal/thrasher/ThrasherFindDetectionPointGoal",
     "thrasher", "Lcom/teamabnormals/upgrade_aquatic/common/entity/monster/Thrasher;", 7, 0),
)

# ---------------------------------------------------------------------------
# Pure-stdlib PNG RGBA8 downscaler (box-average area filter, deterministic)
# ---------------------------------------------------------------------------

def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def downscale_rgba_png(raw: bytes, max_width: int = 800) -> bytes | None:
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    idat = bytearray()
    w = h = bd = ct = inter = 0
    while pos < len(raw):
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        tag = raw[pos + 4:pos + 8]
        data = raw[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            w, h, bd, ct, _comp, _flt, inter = struct.unpack(">IIBBBBB", data)
            if bd != 8 or ct != 6 or inter != 0 or w <= max_width:
                return None
        elif tag == b"IDAT":
            idat.extend(data)
        elif tag == b"IEND":
            break
    if w <= max_width or h <= 0:
        return None
    stride = w * 4
    decompressed = zlib.decompress(bytes(idat))
    if len(decompressed) != h * (1 + stride):
        return None
    img = bytearray(h * stride)
    for y in range(h):
        ft = decompressed[y * (1 + stride)]
        src_off = y * (1 + stride) + 1
        dst_off = y * stride
        prev_off = (y - 1) * stride
        for x in range(stride):
            val = decompressed[src_off + x]
            a = img[dst_off + x - 4] if x >= 4 else 0
            b = img[prev_off + x] if y > 0 else 0
            c = img[prev_off + x - 4] if (y > 0 and x >= 4) else 0
            if ft == 1:
                val = (val + a) & 0xFF
            elif ft == 2:
                val = (val + b) & 0xFF
            elif ft == 3:
                val = (val + ((a + b) >> 1)) & 0xFF
            elif ft == 4:
                val = (val + _paeth(a, b, c)) & 0xFF
            elif ft != 0:
                return None
            img[dst_off + x] = val

    nw = max_width
    nh = max(1, round(h * (nw / w)))
    out_rows = bytearray()
    for ny in range(nh):
        y0 = ny * h // nh
        y1 = max(y0 + 1, (ny + 1) * h // nh)
        out_rows.append(0)  # filter None
        for nx in range(nw):
            x0 = nx * w // nw
            x1 = max(x0 + 1, (nx + 1) * w // nw)
            sr = sg = sb = sa = cnt = 0
            for yy in range(y0, y1):
                row_off = yy * stride
                for xx in range(x0, x1):
                    p = row_off + xx * 4
                    a = img[p + 3]
                    # Premultiplied alpha weighting prevents dark haloing on transparent edges
                    sr += img[p] * a
                    sg += img[p + 1] * a
                    sb += img[p + 2] * a
                    sa += a
                    cnt += 1
            if sa > 0:
                out_rows.append((sr + sa // 2) // sa)
                out_rows.append((sg + sa // 2) // sa)
                out_rows.append((sb + sa // 2) // sa)
                out_rows.append((sa + cnt // 2) // cnt)
            else:
                out_rows.extend((0, 0, 0, 0))
    ihdr = struct.pack(">IIBBBBB", nw, nh, 8, 6, 0, 0, 0)
    comp = zlib.compress(bytes(out_rows), 9)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", comp) + _png_chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# Zip helpers
# ---------------------------------------------------------------------------

def is_sig_file(name: str) -> bool:
    u = name.upper()
    return u.startswith("META-INF/") and u.endswith((".SF", ".RSA", ".DSA", ".EC"))


def write_deterministic_jar(src_jar: Path, replacements: dict[str, bytes], deletions: set[str], additions: dict[str, bytes]) -> None:
    tmp = src_jar.with_suffix(src_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries: dict[str, tuple[bytes, int]] = {}
        for info in zin.infolist():
            fn = info.filename
            if fn.endswith("/") or is_sig_file(fn) or fn in deletions:
                continue
            data = replacements[fn] if fn in replacements else zin.read(fn)
            if fn.startswith(("META-INF/jarjar/", "META-INF/jars/")) and fn.endswith(".jar"):
                ctype = zipfile.ZIP_STORED
            elif fn.lower().endswith(".ogg"):
                ctype = info.compress_type
            else:
                ctype = zipfile.ZIP_DEFLATED
            entries[fn] = (data, ctype)
        for fn, data in additions.items():
            if fn not in deletions:
                entries[fn] = (data, zipfile.ZIP_DEFLATED)

    with zipfile.ZipFile(tmp, "w", allowZip64=True) as zout:
        for fn in sorted(entries.keys()):
            data, ctype = entries[fn]
            zi = zipfile.ZipInfo(fn, date_time=FIXED_ZIP_TIME)
            zi.compress_type = ctype
            zi.external_attr = 0o100644 << 16
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=6)
            else:
                zout.writestr(zi, data, compress_type=ctype)
    verify_zip_integrity(tmp)
    atomic_replace(tmp, src_jar)


def _parse_hi(rng: str) -> tuple[int, int, int]:
    part = rng.split("-")[-1].strip()
    nums = [int(x) for x in re.findall(r"\d+", part)]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


def _collapse_moogs_locations(obj: object, active_out: set[str]) -> bool:
    changed = False
    if isinstance(obj, dict):
        if "locations" in obj and isinstance(obj["locations"], dict):
            loc = obj.get("location")
            locs = obj["locations"]
            if not isinstance(loc, str) or not locs:
                raise RuntimeError("Moogs versioned element missing single 'location' or empty 'locations'")
            best_k = max(locs.keys(), key=_parse_hi)
            if locs[best_k] != loc:
                raise RuntimeError(f"Moogs location mismatch: location={loc} vs highest[{best_k}]={locs[best_k]}")
            if len(locs) > 1:
                obj["locations"] = {best_k: loc}
                changed = True
            ns, p = loc.split(":", 1) if ":" in loc else ("minecraft", loc)
            active_out.add(f"data/{ns}/structure/{p}.nbt")
        elif "location" in obj and isinstance(obj["location"], str):
            loc = obj["location"]
            ns, p = loc.split(":", 1) if ":" in loc else ("minecraft", loc)
            active_out.add(f"data/{ns}/structure/{p}.nbt")
        for v in obj.values():
            if _collapse_moogs_locations(v, active_out):
                changed = True
    elif isinstance(obj, list):
        for v in obj:
            if _collapse_moogs_locations(v, active_out):
                changed = True
    return changed


# ---------------------------------------------------------------------------
# Per-JAR Check & Apply
# ---------------------------------------------------------------------------

class AsmEnv:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.javac = find_java_tool("javac")
        self.java = find_java_tool("java")
        self.asm_cp = find_asm_classpath()
        self.game_cp = find_game_classpath()
        self.tool_cls = tmp / "tool_classes"
        self.tool_cls.mkdir(parents=True, exist_ok=True)
        src = tmp / "PatchOptStructuresSeasons.java"
        src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
        subprocess.run([self.javac, "--release", "21", "-cp", self.asm_cp, "-d", str(self.tool_cls), str(src)], check=True)

    def compile_helper(self, jar_path: Path, pkg_rel: str, java_src: str) -> dict[str, bytes]:
        return self.compile_helpers(jar_path, [(pkg_rel, java_src)])

    def compile_helpers(self, jar_path: Path, specs: list[tuple[str, str]]) -> dict[str, bytes]:
        out_dir = self.tmp / f"helper_{jar_path.stem}"
        out_dir.mkdir(parents=True, exist_ok=True)
        src_paths: list[str] = []
        for pkg_rel, java_src in specs:
            src = self.tmp / f"{Path(pkg_rel).name}.java"
            src.write_text(java_src, encoding="utf-8")
            src_paths.append(str(src))
        cp = os.pathsep.join([str(jar_path), self.game_cp])
        subprocess.run([self.javac, "--release", "21", "-cp", cp, "-d", str(out_dir), *src_paths], check=True)
        result: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            result[rel] = p.read_bytes()
        return result

    def run_op(self, op: str, cls_bytes: bytes, *extra: str) -> bytes:
        in_p = self.tmp / f"{op}_in.class"
        out_p = self.tmp / f"{op}_out.class"
        in_p.write_bytes(cls_bytes)
        cp = os.pathsep.join([str(self.tool_cls), self.asm_cp])
        subprocess.run([self.java, "-cp", cp, "PatchOptStructuresSeasons", op, str(in_p), str(out_p), *extra], check=True)
        return out_p.read_bytes()


def check_moogs(jar: Path) -> bool:
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        if any(n.startswith("ov_") for n in names):
            return False
        active: set[str] = set()
        for n in names:
            if "/worldgen/template_pool/" in n and n.endswith(".json"):
                d = json.loads(z.read(n).decode("utf-8", "replace"))
                if _collapse_moogs_locations(d, active):
                    return False
        dead = [n for n in names if n.endswith(".nbt") and n not in active]
        if dead:
            return False
        ars = z.read("com/finndog/moogs_structures/world/structures/placements/AdvancedRandomSpread.class")
        # Presence of 16L constant in constant pool marks 64-bit long promotion
        return b"\x00\x00\x00\x00\x00\x00\x00\x10" in ars and b"\x05\x00\x00\x00\x00\x00\x00\x00\x10" in ars


def apply_moogs(jar: Path, env: AsmEnv) -> str:
    repl: dict[str, bytes] = {}
    dels: set[str] = set()
    active: set[str] = set()
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        pack_meta = json.loads(z.read("pack.mcmeta").decode("utf-8", "replace")) if "pack.mcmeta" in names else {}
        has_overlays = "overlays" in pack_meta
        for n in sorted(names):
            if "/worldgen/template_pool/" in n and n.endswith(".json"):
                d = json.loads(z.read(n).decode("utf-8", "replace"))
                if _collapse_moogs_locations(d, active):
                    repl[n] = json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        # Check non-template-pool JSONs & classes for any extra version-dir references
        for n in names:
            if n.endswith(".json") and "/worldgen/template_pool/" not in n:
                t = z.read(n).decode("utf-8", "replace")
                if any(k in t for k in ("1_21_", "26_3_0")):
                    raise RuntimeError(f"Unexpected version-dir reference in {n}")
            elif n.endswith(".class"):
                b = z.read(n)
                if any(k in b for k in (b"1_21_", b"26_3_0")):
                    raise RuntimeError(f"Unexpected version-dir reference in class {n}")
                if any(k in b for k in (b"ov_old", b"ov_bg_old", b"ov_iron_chain", b"ov_26_2")):
                    has_overlays = True
        for n in names:
            if n.endswith(".nbt") and n not in active:
                dels.add(n)
        if not has_overlays:
            for n in names:
                if n.startswith("ov_"):
                    dels.add(n)
        ars_name = "com/finndog/moogs_structures/world/structures/placements/AdvancedRandomSpread.class"
        ars_raw = z.read(ars_name)
        if not (b"\x05\x00\x00\x00\x00\x00\x00\x00\x10" in ars_raw):
            repl[ars_name] = env.run_op("moogs_ars", ars_raw)
    if not repl and not dels:
        return "ALREADY_PATCHED"
    old_sz = jar.stat().st_size
    write_deterministic_jar(jar, repl, dels, {})
    new_sz = jar.stat().st_size
    return f"PATCHED (removed {len(dels)} dead entries, collapsed {sum(1 for k in repl if k.endswith('.json'))} pools, {old_sz/1048576:.2f}->{new_sz/1048576:.2f} MB)"


CLIENT_REF_TOKENS = (
    b"net/minecraft/client/",
    b"net/neoforged/neoforge/client/",
    b"com/mojang/blaze3d/",
)


def _has_client_refs(cls_bytes: bytes) -> bool:
    return any(tok in cls_bytes for tok in CLIENT_REF_TOKENS)


def check_glitchcore(jar: Path) -> bool:
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        if "sereneseasons/util/OalgoSereneOptHelper.class" not in names:
            return False
        if "sereneseasons/util/OalgoSereneClientHelper.class" not in names:
            return False
        if "sereneseasons/util/OalgoSereneOptHelper$ColorCache.class" in names:
            return False
        if _has_client_refs(z.read("sereneseasons/util/OalgoSereneOptHelper.class")):
            return False
        if b"OalgoSereneClientHelper" not in z.read("sereneseasons/season/SeasonColorHandlers.class"):
            return False
        if b"OalgoSereneClientHelper" not in z.read("sereneseasons/season/SeasonHandlerClient.class"):
            return False
        if any(n.startswith(".cache/") for n in names):
            return False
        return b"hasListeners" in z.read("glitchcore/event/EventManager.class")


def apply_glitchcore(jar: Path, env: AsmEnv) -> str:
    if check_glitchcore(jar):
        return "ALREADY_PATCHED"
    helpers = env.compile_helpers(jar, [
        ("sereneseasons/util/OalgoSereneOptHelper", GLITCHCORE_HELPER_JAVA),
        ("sereneseasons/util/OalgoSereneClientHelper", GLITCHCORE_CLIENT_HELPER_JAVA),
    ])
    repl: dict[str, bytes] = {}
    dels: set[str] = set()
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        already_core = (
            "sereneseasons/util/OalgoSereneOptHelper.class" in names
            and b"hasListeners" in z.read("glitchcore/event/EventManager.class")
        )
        for n in names:
            if n.startswith(".cache/"):
                dels.add(n)
        if "sereneseasons/util/OalgoSereneOptHelper$ColorCache.class" in names:
            dels.add("sereneseasons/util/OalgoSereneOptHelper$ColorCache.class")
        if already_core:
            repl["sereneseasons/season/SeasonColorHandlers.class"] = env.run_op(
                "retarget_static",
                z.read("sereneseasons/season/SeasonColorHandlers.class"),
                "sereneseasons/util/OalgoSereneOptHelper",
                "sereneseasons/util/OalgoSereneClientHelper",
                "resolveSeasonalColor",
            )
            repl["sereneseasons/season/SeasonHandlerClient.class"] = env.run_op(
                "retarget_static",
                z.read("sereneseasons/season/SeasonHandlerClient.class"),
                "sereneseasons/util/OalgoSereneOptHelper",
                "sereneseasons/util/OalgoSereneClientHelper",
                "handleClientSeasonTick",
            )
        else:
            ops = [
                ("gc_event_mgr", "glitchcore/event/EventManager.class"),
                ("gc_mixin_item", "glitchcore/mixin/MixinItemStack.class"),
                ("gc_color_handlers", "sereneseasons/season/SeasonColorHandlers.class"),
                ("gc_color_util", "sereneseasons/util/SeasonColorUtil.class"),
                ("gc_season_client", "sereneseasons/season/SeasonHandlerClient.class"),
                ("gc_mod_fertility", "sereneseasons/init/ModFertility.class"),
                ("gc_crop_handler", "sereneseasons/season/SeasonalCropGrowthHandler.class"),
                ("gc_random_update", "sereneseasons/season/RandomUpdateHandler.class"),
                ("gc_glitchcore_helper", "sereneseasons/util/OalgoGlitchCoreHelper.class"),
            ]
            for op, cls_name in ops:
                repl[cls_name] = env.run_op(op, z.read(cls_name))
    old_sz = jar.stat().st_size
    write_deterministic_jar(jar, repl, dels, helpers)
    new_sz = jar.stat().st_size
    if already_core:
        return f"UPGRADED_SPLIT_HELPER (2 retargets, +{len(helpers)} helper classes, -{len(dels)} stale, {old_sz/1048576:.2f}->{new_sz/1048576:.2f} MB)"
    return f"PATCHED ({len(repl)} classes, +{len(helpers)} helper classes, -{len(dels)} .cache files, {old_sz/1048576:.2f}->{new_sz/1048576:.2f} MB)"


def check_abnormals(jar: Path) -> bool:
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        if "com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper.class" not in names:
            return False
        if "com/teamabnormals/blueprint/core/util/OalgoAbnormalsClientHelper.class" not in names:
            return False
        if _has_client_refs(z.read("com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper.class")):
            return False
        if b"OalgoAbnormalsClientHelper" not in z.read("com/teamabnormals/atmospheric/core/other/AtmosphericClientEvents.class"):
            return False
        for n in names:
            if "/blueprint/modded_biome_slices/" in n and n.endswith(".json"):
                if b"\n" in z.read(n)[:200]:
                    return False
        return True


def apply_abnormals(jar: Path, env: AsmEnv) -> str:
    if check_abnormals(jar):
        return "ALREADY_PATCHED"
    helpers = env.compile_helpers(jar, [
        ("com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper", ABNORMALS_HELPER_JAVA),
        ("com/teamabnormals/blueprint/core/util/OalgoAbnormalsClientHelper", ABNORMALS_CLIENT_HELPER_JAVA),
    ])
    repl: dict[str, bytes] = {}
    minified = 0
    resized = 0
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        already_core = (
            "com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper.class" in names
            and all(b"\n" not in z.read(n)[:200] for n in names if "/blueprint/modded_biome_slices/" in n and n.endswith(".json"))
        )
        if already_core:
            repl["com/teamabnormals/atmospheric/core/other/AtmosphericClientEvents.class"] = env.run_op(
                "retarget_static",
                z.read("com/teamabnormals/atmospheric/core/other/AtmosphericClientEvents.class"),
                "com/teamabnormals/blueprint/core/util/OalgoAbnormalsOptHelper",
                "com/teamabnormals/blueprint/core/util/OalgoAbnormalsClientHelper",
                "onRenderFogFast",
            )
        else:
            repl["com/teamabnormals/autumnity/core/other/AutumnityEvents.class"] = env.run_op(
                "abn_autumnity", z.read("com/teamabnormals/autumnity/core/other/AutumnityEvents.class"))
            repl["com/teamabnormals/atmospheric/core/other/AtmosphericEvents.class"] = env.run_op(
                "abn_atm_events", z.read("com/teamabnormals/atmospheric/core/other/AtmosphericEvents.class"))
            repl["com/teamabnormals/atmospheric/core/other/AtmosphericClientEvents.class"] = env.run_op(
                "abn_atm_client", z.read("com/teamabnormals/atmospheric/core/other/AtmosphericClientEvents.class"))
            repl["com/teamabnormals/upgrade_aquatic/core/mixin/BubbleColumnBlockMixin.class"] = env.run_op(
                "abn_bubble_col", z.read("com/teamabnormals/upgrade_aquatic/core/mixin/BubbleColumnBlockMixin.class"))
            for gcls, fown, fname, fdesc, mask, skipt in ABNORMALS_GOALS:
                fn = gcls + ".class"
                repl[fn] = env.run_op("abn_goal", z.read(fn), gcls, fown, fname, fdesc, str(mask), str(skipt))
            for n in z.namelist():
                if "/blueprint/modded_biome_slices/" in n and n.endswith(".json"):
                    raw = z.read(n)
                    obj = json.loads(raw.decode("utf-8-sig"))
                    mini = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                    if len(mini) < len(raw):
                        repl[n] = mini
                        minified += 1
                elif (n == "logo.png" or (n.startswith("suite_logo_") and n.endswith(".png"))):
                    raw = z.read(n)
                    scaled = downscale_rgba_png(raw, 800)
                    if scaled is not None and len(scaled) < len(raw):
                        repl[n] = scaled
                        resized += 1
    old_sz = jar.stat().st_size
    write_deterministic_jar(jar, repl, set(), helpers)
    new_sz = jar.stat().st_size
    if already_core:
        return f"UPGRADED_SPLIT_HELPER (1 retarget, +{len(helpers)} helper classes, {old_sz/1048576:.2f}->{new_sz/1048576:.2f} MB)"
    return f"PATCHED (4 core + {len(ABNORMALS_GOALS)} goals, {minified} biome-slice JSONs minified, {resized} logos resized, {old_sz/1048576:.2f}->{new_sz/1048576:.2f} MB)"


def check_yungs(jar: Path) -> bool:
    with zipfile.ZipFile(jar) as z:
        return "com/yungnickyoung/OalgoYungsOptHelper.class" in z.namelist()


def apply_yungs(jar: Path, env: AsmEnv) -> str:
    if check_yungs(jar):
        return "ALREADY_PATCHED"
    helpers = env.compile_helper(jar, "com/yungnickyoung/OalgoYungsOptHelper", YUNGS_HELPER_JAVA)
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar) as z:
        repl["com/yungnickyoung/minecraft/betterendisland/mixin/EnderDragonFightMixin.class"] = env.run_op(
            "yung_dragon", z.read("com/yungnickyoung/minecraft/betterendisland/mixin/EnderDragonFightMixin.class"))
        repl["com/yungnickyoung/minecraft/betterfortresses/mixin/FixMobSpawningMixin.class"] = env.run_op(
            "yung_fortress_spawn", z.read("com/yungnickyoung/minecraft/betterfortresses/mixin/FixMobSpawningMixin.class"))
        repl["com/yungnickyoung/minecraft/betterendisland/mixin/TheEndGatewayBlockEntityMixin.class"] = env.run_op(
            "yung_gateway", z.read("com/yungnickyoung/minecraft/betterendisland/mixin/TheEndGatewayBlockEntityMixin.class"))
    old_sz = jar.stat().st_size
    write_deterministic_jar(jar, repl, set(), helpers)
    new_sz = jar.stat().st_size
    return f"PATCHED ({len(repl)} classes, +{len(helpers)} helper classes, {old_sz/1048576:.2f}->{new_sz/1048576:.2f} MB)"


def main() -> int:
    ap = argparse.ArgumentParser(description="Slice 2 structures/seasons/Abnormals/Yungs optimizer (MC 26.4).")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether all 4 target JARs are patched.")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently to all 4 target JARs.")
    ap.add_argument("--mods", type=Path, required=True, help="Directory containing the 4 target suite JARs.")
    args = ap.parse_args()

    mods_dir = args.mods
    for name in TARGET_JARS:
        if not (mods_dir / name).is_file():
            print(f"MISSING_JAR: {mods_dir / name}", file=sys.stderr)
            return 2

    if args.check:
        checks = {
            "Moogs-Suite-26.4.jar": check_moogs(mods_dir / "Moogs-Suite-26.4.jar"),
            "GlitchCore-Suite-26.4.jar": check_glitchcore(mods_dir / "GlitchCore-Suite-26.4.jar"),
            "Abnormals-Suite-26.4.jar": check_abnormals(mods_dir / "Abnormals-Suite-26.4.jar"),
            "Yungs-Suite-26.4.jar": check_yungs(mods_dir / "Yungs-Suite-26.4.jar"),
        }
        all_ok = True
        for name, ok in checks.items():
            print(f"{name}: {'PATCHED' if ok else 'UNPATCHED'}")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_opt_s2_") as td:
            env = AsmEnv(Path(td))
            print("Moogs-Suite-26.4.jar:", apply_moogs(mods_dir / "Moogs-Suite-26.4.jar", env))
            print("GlitchCore-Suite-26.4.jar:", apply_glitchcore(mods_dir / "GlitchCore-Suite-26.4.jar", env))
            print("Abnormals-Suite-26.4.jar:", apply_abnormals(mods_dir / "Abnormals-Suite-26.4.jar", env))
            print("Yungs-Suite-26.4.jar:", apply_yungs(mods_dir / "Yungs-Suite-26.4.jar", env))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
