package com.latexcraft.v2.flora;

import com.latexcraft.v2.ModIdsV2;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;

/**
 * Shared soil, liquid-surface, and hanging-canopy support predicates for all Latex Dimension
 * trees, bushes, ferns, crystals, lotuses, and tendrils.
 *
 * <p>Resolves cross-module Latex Dimension terrain blocks by canonical {@link Identifier} so flora
 * survives cleanly on all 8 surreal dimension terrain types as well as vanilla {@code #minecraft:dirt}
 * without hard compile-time coupling to other Wave 1 modules.
 */
public final class LatexFloraSoils {

    /** Canonical paths of all 13 Latex Dimension terrain/strata blocks that support flora and trees. */
    public static final Set<String> DIMENSION_SOIL_PATHS = Set.of(
            "dim_rubber_grass",
            "glossy_obsidian_turf",
            "latex_basin_mud",
            "vulcanized_cobble",
            "rubber_waste_rock",
            "citadel_slate_block",
            "crimson_resin_stone",
            "vulcanized_basalt",
            "metallic_rubber_shale",
            "striated_rubber_strata",
            "mossy_vulcanized_cobble",
            "resin_veined_slate",
            "pearlescent_latex_shale"
    );

    public static final Set<Identifier> DIMENSION_SOIL_IDS = Set.of(
            ModIdsV2.id("dim_rubber_grass"),
            ModIdsV2.id("glossy_obsidian_turf"),
            ModIdsV2.id("latex_basin_mud"),
            ModIdsV2.id("vulcanized_cobble"),
            ModIdsV2.id("rubber_waste_rock"),
            ModIdsV2.id("citadel_slate_block"),
            ModIdsV2.id("crimson_resin_stone"),
            ModIdsV2.id("vulcanized_basalt"),
            ModIdsV2.id("metallic_rubber_shale"),
            ModIdsV2.id("striated_rubber_strata"),
            ModIdsV2.id("mossy_vulcanized_cobble"),
            ModIdsV2.id("resin_veined_slate"),
            ModIdsV2.id("pearlescent_latex_shale")
    );

    private static final Set<Identifier> EXTENDED_TERRAIN_SOIL_IDS = Set.of(
            ModIdsV2.id("goo_infused_basalt"),
            ModIdsV2.id("rose_quartz_veined_slate"),
            ModIdsV2.id("velvet_mossy_obsidian"),
            ModIdsV2.id("glowing_mycelium_turf"),
            ModIdsV2.id("mossy_rubber_slate")
    );

    private static final Identifier GIANT_ROSE_MUSHROOM_CAP_ID = ModIdsV2.id(ModIdsV2.GIANT_ROSE_MUSHROOM_CAP);
    private static final Identifier SPIRAL_LATEX_VINE_ID = ModIdsV2.id(ModIdsV2.SPIRAL_LATEX_VINE);

    private static final Set<Identifier> LATEX_LIQUID_BLOCK_IDS = Set.of(
            ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_BLOCK),
            ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX_BLOCK),
            ModIdsV2.id(ModIdsV2.LIQUID_GOO_BLOCK)
    );

    private static final Set<Identifier> LATEX_FLUID_IDS = Set.of(
            ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX),
            ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_FLOWING),
            ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX),
            ModIdsV2.id(ModIdsV2.WHITE_LIQUID_LATEX_FLOWING),
            ModIdsV2.id(ModIdsV2.LIQUID_GOO),
            ModIdsV2.id(ModIdsV2.LIQUID_GOO_FLOWING)
    );

    private LatexFloraSoils() {}

    /**
     * Returns {@code true} if {@code state} can host Latex Dimension trees, bushes, ferns,
     * blossoms, saplings, or ground cover (vanilla dirt/grass/moss or any of the 13 Latex
     * Dimension terrain soils).
     */
    public static boolean isValidPlantingSoil(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        if (state.is(BlockTags.DIRT)
                || state.is(Blocks.GRASS_BLOCK)
                || state.is(Blocks.MOSS_BLOCK)
                || state.is(Blocks.PALE_MOSS_BLOCK)) {
            return true;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return DIMENSION_SOIL_IDS.contains(blockId) || EXTENDED_TERRAIN_SOIL_IDS.contains(blockId);
    }

    /**
     * Returns {@code true} if {@code state} is a Latex Dimension soil, vanilla dirt/stone, or has a
     * sturdy top face capable of supporting crystals or sculpted rubber boulders.
     */
    public static boolean isValidPropSupport(BlockState state, BlockGetter level, BlockPos belowPos) {
        if (state == null || state.isAir()) {
            return false;
        }
        return isValidPlantingSoil(state) || state.isFaceSturdy(level, belowPos, Direction.UP);
    }

    /**
     * Returns {@code true} if a floating {@link ResinLotusBlock} can rest on top of the block/fluid
     * at {@code belowState} (any liquid latex/goo pool, water, or ice).
     */
    public static boolean isValidLotusSurface(BlockState belowState, FluidState belowFluid) {
        if (belowState == null) {
            return false;
        }
        if (belowState.is(Blocks.ICE) || belowState.is(Blocks.PACKED_ICE) || belowState.is(Blocks.BLUE_ICE)) {
            return true;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(belowState.getBlock());
        if (LATEX_LIQUID_BLOCK_IDS.contains(blockId)) {
            return true;
        }
        if (belowFluid != null && !belowFluid.isEmpty()) {
            if (belowFluid.is(FluidTags.WATER)) {
                return true;
            }
            Identifier fluidId = BuiltInRegistries.FLUID.getKey(belowFluid.getType());
            return LATEX_FLUID_IDS.contains(fluidId);
        }
        return false;
    }

    /**
     * Returns {@code true} if {@code aboveState} at {@code abovePos} can anchor a
     * {@link HangingGooTendrilBlock} hanging downward (leaves, mushroom caps, another tendril, or
     * any sturdy underside).
     */
    public static boolean canSupportHangingTendril(BlockState aboveState, BlockGetter level, BlockPos abovePos) {
        if (aboveState == null || aboveState.isAir()) {
            return false;
        }
        if (aboveState.getBlock() instanceof HangingGooTendrilBlock
                || aboveState.getBlock() instanceof LeavesBlock) {
            return true;
        }
        if (aboveState.is(ModFloraV2.GIANT_LATEX_MUSHROOM_CAP.get())) {
            return true;
        }
        Identifier aboveId = BuiltInRegistries.BLOCK.getKey(aboveState.getBlock());
        if (GIANT_ROSE_MUSHROOM_CAP_ID.equals(aboveId) || SPIRAL_LATEX_VINE_ID.equals(aboveId)) {
            return true;
        }
        return aboveState.isFaceSturdy(level, abovePos, Direction.DOWN);
    }
}
