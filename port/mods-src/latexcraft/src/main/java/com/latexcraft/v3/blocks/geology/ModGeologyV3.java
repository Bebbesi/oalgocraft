package com.latexcraft.v3.blocks.geology;

import com.latexcraft.ModIds;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Function;
import java.util.function.Supplier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSet;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Wave 1 V3 Geology, Pointed Spire Pinnacles, Stalactites &amp; Gem/Crystal Cluster Registry
 * ({@code v3_geo_*}).
 *
 * <p>Registers <strong>48 distinct geological blocks</strong> and matching {@link BlockItem}s:
 * <ol>
 *   <li><strong>12 Natural Vulcanized &amp; Volcanic Rocks ({@code v3_geo_rock_*})</strong> — all
 *       with 4-variant weighted random rotation blockstates and 3x3 seamless non-repetitive LabPBR
 *       1.3 textures.</li>
 *   <li><strong>12 Spire Pinnacles, Emissive Needles &amp; Stalactites ({@code v3_geo_spire_*})</strong>
 *       — custom sculpted 3D tapered non-box models with zero Z-fighting and full
 *       {@link com.latexcraft.v2.nature.LatexFluidLoggable} support.</li>
 *   <li><strong>24 Gem &amp; Crystal Clusters &amp; Budding Cores ({@code v3_geo_gem_*})</strong> —
 *       6 mineral color families (Vulcanite-Amber, Cinnabar-Crimson, Phosphor-Cyan,
 *       Amethyst-Violet, Silicone-Ice, Prismatic-Iridescent) &times; 4 stages (small bud, medium
 *       cluster, large resonant crystal cluster, active budding core block) with 6-directional
 *       floor/ceiling/wall placement and emissive light levels.</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero {@code net.minecraft.client.*} imports) and unit-test
 * friendly: all {@link DeferredBlock}/{@link DeferredItem} holders initialize inside
 * {@link #register(IEventBus)} so reading metadata constants never triggers {@code FMLLoader}
 * initialization outside FML runtime.
 */
public final class ModGeologyV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final DeferredRegister.Blocks BLOCKS = DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS = DeferredRegister.createItems(MOD_ID);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    // -------------------------------------------------------------------------
    // Canonical Block ID Constants — 1. Natural Vulcanized & Volcanic Rocks (12)
    // -------------------------------------------------------------------------
    public static final String ROCK_ROUGH_VULCANIZED_ID = "v3_geo_rock_rough_vulcanized";
    public static final String ROCK_LAYERED_SHALE_ID = "v3_geo_rock_layered_shale";
    public static final String ROCK_FRACTURED_BASALT_ID = "v3_geo_rock_fractured_basalt";
    public static final String ROCK_MOLTEN_VEINED_ID = "v3_geo_rock_molten_veined";
    public static final String ROCK_EMISSIVE_CRACKED_ID = "v3_geo_rock_emissive_cracked";
    public static final String ROCK_ASH_DUSTED_ID = "v3_geo_rock_ash_dusted";
    public static final String ROCK_GLOSS_POLISHED_ID = "v3_geo_rock_gloss_polished";
    public static final String ROCK_MOSSY_VULCANIZED_ID = "v3_geo_rock_mossy_vulcanized";
    public static final String ROCK_ABYSSAL_STONE_ID = "v3_geo_rock_abyssal_stone";
    public static final String ROCK_BASALT_RUBBER_ID = "v3_geo_rock_basalt_rubber";
    public static final String ROCK_CINDER_SLAB_ID = "v3_geo_rock_cinder_slab";
    public static final String ROCK_OBSIDIAN_COBBLE_ID = "v3_geo_rock_obsidian_cobble";

    // -------------------------------------------------------------------------
    // Canonical Block ID Constants — 2. Spire Pinnacles, Tips & Stalactites (12)
    // -------------------------------------------------------------------------
    public static final String SPIRE_VULCANIZED_BASE_ID = "v3_geo_spire_vulcanized_base";
    public static final String SPIRE_VULCANIZED_SHAFT_ID = "v3_geo_spire_vulcanized_shaft";
    public static final String SPIRE_VULCANIZED_TIP_ID = "v3_geo_spire_vulcanized_tip";
    public static final String SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID = "v3_geo_spire_emissive_obsidian_needle";
    public static final String SPIRE_MOLTEN_VEIN_SPIKE_ID = "v3_geo_spire_molten_vein_spike";
    public static final String SPIRE_CRYSTAL_CROWNED_PINNACLE_ID = "v3_geo_spire_crystal_crowned_pinnacle";
    public static final String SPIRE_RUBBER_STALACTITE_ID = "v3_geo_spire_rubber_stalactite";
    public static final String SPIRE_RUBBER_STALAGMITE_ID = "v3_geo_spire_rubber_stalagmite";
    public static final String SPIRE_TWISTED_BASALT_FANG_ID = "v3_geo_spire_twisted_basalt_fang";
    public static final String SPIRE_THERMAL_CHIMNEY_VENT_ID = "v3_geo_spire_thermal_chimney_vent";
    public static final String SPIRE_EMISSIVE_VEIN_SHAFT_ID = "v3_geo_spire_emissive_vein_shaft";
    public static final String SPIRE_ABYSSAL_GLOW_FANG_ID = "v3_geo_spire_abyssal_glow_fang";

    // -------------------------------------------------------------------------
    // Canonical Block ID Constants — 3. Gem & Crystal Families (6 x 4 = 24)
    // -------------------------------------------------------------------------
    public static final String GEM_VULCANITE_BUD_SMALL_ID = "v3_geo_gem_vulcanite_bud_small";
    public static final String GEM_VULCANITE_CLUSTER_MEDIUM_ID = "v3_geo_gem_vulcanite_cluster_medium";
    public static final String GEM_VULCANITE_CLUSTER_LARGE_ID = "v3_geo_gem_vulcanite_cluster_large";
    public static final String GEM_VULCANITE_BUDDING_CORE_ID = "v3_geo_gem_vulcanite_budding_core";

    public static final String GEM_CINNABAR_BUD_SMALL_ID = "v3_geo_gem_cinnabar_bud_small";
    public static final String GEM_CINNABAR_CLUSTER_MEDIUM_ID = "v3_geo_gem_cinnabar_cluster_medium";
    public static final String GEM_CINNABAR_CLUSTER_LARGE_ID = "v3_geo_gem_cinnabar_cluster_large";
    public static final String GEM_CINNABAR_BUDDING_CORE_ID = "v3_geo_gem_cinnabar_budding_core";

    public static final String GEM_PHOSPHOR_BUD_SMALL_ID = "v3_geo_gem_phosphor_bud_small";
    public static final String GEM_PHOSPHOR_CLUSTER_MEDIUM_ID = "v3_geo_gem_phosphor_cluster_medium";
    public static final String GEM_PHOSPHOR_CLUSTER_LARGE_ID = "v3_geo_gem_phosphor_cluster_large";
    public static final String GEM_PHOSPHOR_BUDDING_CORE_ID = "v3_geo_gem_phosphor_budding_core";

    public static final String GEM_AMETHYST_BUD_SMALL_ID = "v3_geo_gem_amethyst_bud_small";
    public static final String GEM_AMETHYST_CLUSTER_MEDIUM_ID = "v3_geo_gem_amethyst_cluster_medium";
    public static final String GEM_AMETHYST_CLUSTER_LARGE_ID = "v3_geo_gem_amethyst_cluster_large";
    public static final String GEM_AMETHYST_BUDDING_CORE_ID = "v3_geo_gem_amethyst_budding_core";

    public static final String GEM_SILICONE_BUD_SMALL_ID = "v3_geo_gem_silicone_bud_small";
    public static final String GEM_SILICONE_CLUSTER_MEDIUM_ID = "v3_geo_gem_silicone_cluster_medium";
    public static final String GEM_SILICONE_CLUSTER_LARGE_ID = "v3_geo_gem_silicone_cluster_large";
    public static final String GEM_SILICONE_BUDDING_CORE_ID = "v3_geo_gem_silicone_budding_core";

    public static final String GEM_PRISMATIC_BUD_SMALL_ID = "v3_geo_gem_prismatic_bud_small";
    public static final String GEM_PRISMATIC_CLUSTER_MEDIUM_ID = "v3_geo_gem_prismatic_cluster_medium";
    public static final String GEM_PRISMATIC_CLUSTER_LARGE_ID = "v3_geo_gem_prismatic_cluster_large";
    public static final String GEM_PRISMATIC_BUDDING_CORE_ID = "v3_geo_gem_prismatic_budding_core";

    public static final List<String> GEM_FAMILIES = List.of(
            "vulcanite", "cinnabar", "phosphor", "amethyst", "silicone", "prismatic"
    );

    public static final List<String> ROCK_BLOCK_IDS = List.of(
            ROCK_ROUGH_VULCANIZED_ID,
            ROCK_LAYERED_SHALE_ID,
            ROCK_FRACTURED_BASALT_ID,
            ROCK_MOLTEN_VEINED_ID,
            ROCK_EMISSIVE_CRACKED_ID,
            ROCK_ASH_DUSTED_ID,
            ROCK_GLOSS_POLISHED_ID,
            ROCK_MOSSY_VULCANIZED_ID,
            ROCK_ABYSSAL_STONE_ID,
            ROCK_BASALT_RUBBER_ID,
            ROCK_CINDER_SLAB_ID,
            ROCK_OBSIDIAN_COBBLE_ID
    );

    public static final List<String> SPIRE_BLOCK_IDS = List.of(
            SPIRE_VULCANIZED_BASE_ID,
            SPIRE_VULCANIZED_SHAFT_ID,
            SPIRE_VULCANIZED_TIP_ID,
            SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID,
            SPIRE_MOLTEN_VEIN_SPIKE_ID,
            SPIRE_CRYSTAL_CROWNED_PINNACLE_ID,
            SPIRE_RUBBER_STALACTITE_ID,
            SPIRE_RUBBER_STALAGMITE_ID,
            SPIRE_TWISTED_BASALT_FANG_ID,
            SPIRE_THERMAL_CHIMNEY_VENT_ID,
            SPIRE_EMISSIVE_VEIN_SHAFT_ID,
            SPIRE_ABYSSAL_GLOW_FANG_ID
    );

    public static final List<String> GEM_CLUSTER_IDS = List.of(
            GEM_VULCANITE_BUD_SMALL_ID, GEM_VULCANITE_CLUSTER_MEDIUM_ID, GEM_VULCANITE_CLUSTER_LARGE_ID,
            GEM_CINNABAR_BUD_SMALL_ID, GEM_CINNABAR_CLUSTER_MEDIUM_ID, GEM_CINNABAR_CLUSTER_LARGE_ID,
            GEM_PHOSPHOR_BUD_SMALL_ID, GEM_PHOSPHOR_CLUSTER_MEDIUM_ID, GEM_PHOSPHOR_CLUSTER_LARGE_ID,
            GEM_AMETHYST_BUD_SMALL_ID, GEM_AMETHYST_CLUSTER_MEDIUM_ID, GEM_AMETHYST_CLUSTER_LARGE_ID,
            GEM_SILICONE_BUD_SMALL_ID, GEM_SILICONE_CLUSTER_MEDIUM_ID, GEM_SILICONE_CLUSTER_LARGE_ID,
            GEM_PRISMATIC_BUD_SMALL_ID, GEM_PRISMATIC_CLUSTER_MEDIUM_ID, GEM_PRISMATIC_CLUSTER_LARGE_ID
    );

    public static final List<String> BUDDING_CORE_IDS = List.of(
            GEM_VULCANITE_BUDDING_CORE_ID,
            GEM_CINNABAR_BUDDING_CORE_ID,
            GEM_PHOSPHOR_BUDDING_CORE_ID,
            GEM_AMETHYST_BUDDING_CORE_ID,
            GEM_SILICONE_BUDDING_CORE_ID,
            GEM_PRISMATIC_BUDDING_CORE_ID
    );

    public static final List<String> GEM_BLOCK_IDS = List.of(
            GEM_VULCANITE_BUD_SMALL_ID, GEM_VULCANITE_CLUSTER_MEDIUM_ID, GEM_VULCANITE_CLUSTER_LARGE_ID, GEM_VULCANITE_BUDDING_CORE_ID,
            GEM_CINNABAR_BUD_SMALL_ID, GEM_CINNABAR_CLUSTER_MEDIUM_ID, GEM_CINNABAR_CLUSTER_LARGE_ID, GEM_CINNABAR_BUDDING_CORE_ID,
            GEM_PHOSPHOR_BUD_SMALL_ID, GEM_PHOSPHOR_CLUSTER_MEDIUM_ID, GEM_PHOSPHOR_CLUSTER_LARGE_ID, GEM_PHOSPHOR_BUDDING_CORE_ID,
            GEM_AMETHYST_BUD_SMALL_ID, GEM_AMETHYST_CLUSTER_MEDIUM_ID, GEM_AMETHYST_CLUSTER_LARGE_ID, GEM_AMETHYST_BUDDING_CORE_ID,
            GEM_SILICONE_BUD_SMALL_ID, GEM_SILICONE_CLUSTER_MEDIUM_ID, GEM_SILICONE_CLUSTER_LARGE_ID, GEM_SILICONE_BUDDING_CORE_ID,
            GEM_PRISMATIC_BUD_SMALL_ID, GEM_PRISMATIC_CLUSTER_MEDIUM_ID, GEM_PRISMATIC_CLUSTER_LARGE_ID, GEM_PRISMATIC_BUDDING_CORE_ID
    );

    /** Canonical ordered list of all 48 V3 Geology, Spire &amp; Gem blocks. */
    public static final List<String> ALL_BLOCK_IDS = List.of(
            ROCK_ROUGH_VULCANIZED_ID,
            ROCK_LAYERED_SHALE_ID,
            ROCK_FRACTURED_BASALT_ID,
            ROCK_MOLTEN_VEINED_ID,
            ROCK_EMISSIVE_CRACKED_ID,
            ROCK_ASH_DUSTED_ID,
            ROCK_GLOSS_POLISHED_ID,
            ROCK_MOSSY_VULCANIZED_ID,
            ROCK_ABYSSAL_STONE_ID,
            ROCK_BASALT_RUBBER_ID,
            ROCK_CINDER_SLAB_ID,
            ROCK_OBSIDIAN_COBBLE_ID,
            SPIRE_VULCANIZED_BASE_ID,
            SPIRE_VULCANIZED_SHAFT_ID,
            SPIRE_VULCANIZED_TIP_ID,
            SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID,
            SPIRE_MOLTEN_VEIN_SPIKE_ID,
            SPIRE_CRYSTAL_CROWNED_PINNACLE_ID,
            SPIRE_RUBBER_STALACTITE_ID,
            SPIRE_RUBBER_STALAGMITE_ID,
            SPIRE_TWISTED_BASALT_FANG_ID,
            SPIRE_THERMAL_CHIMNEY_VENT_ID,
            SPIRE_EMISSIVE_VEIN_SHAFT_ID,
            SPIRE_ABYSSAL_GLOW_FANG_ID,
            GEM_VULCANITE_BUD_SMALL_ID, GEM_VULCANITE_CLUSTER_MEDIUM_ID, GEM_VULCANITE_CLUSTER_LARGE_ID, GEM_VULCANITE_BUDDING_CORE_ID,
            GEM_CINNABAR_BUD_SMALL_ID, GEM_CINNABAR_CLUSTER_MEDIUM_ID, GEM_CINNABAR_CLUSTER_LARGE_ID, GEM_CINNABAR_BUDDING_CORE_ID,
            GEM_PHOSPHOR_BUD_SMALL_ID, GEM_PHOSPHOR_CLUSTER_MEDIUM_ID, GEM_PHOSPHOR_CLUSTER_LARGE_ID, GEM_PHOSPHOR_BUDDING_CORE_ID,
            GEM_AMETHYST_BUD_SMALL_ID, GEM_AMETHYST_CLUSTER_MEDIUM_ID, GEM_AMETHYST_CLUSTER_LARGE_ID, GEM_AMETHYST_BUDDING_CORE_ID,
            GEM_SILICONE_BUD_SMALL_ID, GEM_SILICONE_CLUSTER_MEDIUM_ID, GEM_SILICONE_CLUSTER_LARGE_ID, GEM_SILICONE_BUDDING_CORE_ID,
            GEM_PRISMATIC_BUD_SMALL_ID, GEM_PRISMATIC_CLUSTER_MEDIUM_ID, GEM_PRISMATIC_CLUSTER_LARGE_ID, GEM_PRISMATIC_BUDDING_CORE_ID
    );

    /** All 18 seamless full-cube / slab rock &amp; budding-core blocks with 4-variant weighted rotations. */
    public static final List<String> SEAMLESS_4VAR_BLOCK_IDS = List.of(
            ROCK_ROUGH_VULCANIZED_ID,
            ROCK_LAYERED_SHALE_ID,
            ROCK_FRACTURED_BASALT_ID,
            ROCK_MOLTEN_VEINED_ID,
            ROCK_EMISSIVE_CRACKED_ID,
            ROCK_ASH_DUSTED_ID,
            ROCK_GLOSS_POLISHED_ID,
            ROCK_MOSSY_VULCANIZED_ID,
            ROCK_ABYSSAL_STONE_ID,
            ROCK_BASALT_RUBBER_ID,
            ROCK_CINDER_SLAB_ID,
            ROCK_OBSIDIAN_COBBLE_ID,
            GEM_VULCANITE_BUDDING_CORE_ID,
            GEM_CINNABAR_BUDDING_CORE_ID,
            GEM_PHOSPHOR_BUDDING_CORE_ID,
            GEM_AMETHYST_BUDDING_CORE_ID,
            GEM_SILICONE_BUDDING_CORE_ID,
            GEM_PRISMATIC_BUDDING_CORE_ID
    );

    /** Canonical ordered list of all 10 V3 Geology worldgen feature / placed_feature IDs. */
    public static final List<String> WORLDGEN_FEATURE_IDS = List.of(
            "v3_geo_volcanic_spire_pinnacles",
            "v3_geo_emissive_needle_outcrops",
            "v3_geo_molten_vein_crags",
            "v3_geo_crystal_crowned_monoliths",
            "v3_geo_thermal_vent_chimneys",
            "v3_geo_cavern_rubber_dripstone",
            "v3_geo_cavern_abyssal_glow_fangs",
            "v3_geo_geode_vulcanite_cinnabar",
            "v3_geo_geode_phosphor_silicone",
            "v3_geo_geode_amethyst_prismatic"
    );

    /** Canonical light emission levels for all 48 blocks. */
    public static final Map<String, Integer> LIGHT_LEVELS = buildLightLevels();

    private static Map<String, Integer> buildLightLevels() {
        Map<String, Integer> m = new LinkedHashMap<>();
        m.put(ROCK_ROUGH_VULCANIZED_ID, 0);
        m.put(ROCK_LAYERED_SHALE_ID, 0);
        m.put(ROCK_FRACTURED_BASALT_ID, 0);
        m.put(ROCK_MOLTEN_VEINED_ID, 9);
        m.put(ROCK_EMISSIVE_CRACKED_ID, 10);
        m.put(ROCK_ASH_DUSTED_ID, 0);
        m.put(ROCK_GLOSS_POLISHED_ID, 0);
        m.put(ROCK_MOSSY_VULCANIZED_ID, 2);
        m.put(ROCK_ABYSSAL_STONE_ID, 3);
        m.put(ROCK_BASALT_RUBBER_ID, 0);
        m.put(ROCK_CINDER_SLAB_ID, 2);
        m.put(ROCK_OBSIDIAN_COBBLE_ID, 0);

        m.put(SPIRE_VULCANIZED_BASE_ID, 0);
        m.put(SPIRE_VULCANIZED_SHAFT_ID, 0);
        m.put(SPIRE_VULCANIZED_TIP_ID, 0);
        m.put(SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID, 13);
        m.put(SPIRE_MOLTEN_VEIN_SPIKE_ID, 11);
        m.put(SPIRE_CRYSTAL_CROWNED_PINNACLE_ID, 12);
        m.put(SPIRE_RUBBER_STALACTITE_ID, 0);
        m.put(SPIRE_RUBBER_STALAGMITE_ID, 0);
        m.put(SPIRE_TWISTED_BASALT_FANG_ID, 7);
        m.put(SPIRE_THERMAL_CHIMNEY_VENT_ID, 10);
        m.put(SPIRE_EMISSIVE_VEIN_SHAFT_ID, 9);
        m.put(SPIRE_ABYSSAL_GLOW_FANG_ID, 11);

        m.put(GEM_VULCANITE_BUD_SMALL_ID, 5);
        m.put(GEM_VULCANITE_CLUSTER_MEDIUM_ID, 8);
        m.put(GEM_VULCANITE_CLUSTER_LARGE_ID, 12);
        m.put(GEM_VULCANITE_BUDDING_CORE_ID, 7);

        m.put(GEM_CINNABAR_BUD_SMALL_ID, 5);
        m.put(GEM_CINNABAR_CLUSTER_MEDIUM_ID, 8);
        m.put(GEM_CINNABAR_CLUSTER_LARGE_ID, 12);
        m.put(GEM_CINNABAR_BUDDING_CORE_ID, 7);

        m.put(GEM_PHOSPHOR_BUD_SMALL_ID, 6);
        m.put(GEM_PHOSPHOR_CLUSTER_MEDIUM_ID, 10);
        m.put(GEM_PHOSPHOR_CLUSTER_LARGE_ID, 14);
        m.put(GEM_PHOSPHOR_BUDDING_CORE_ID, 9);

        m.put(GEM_AMETHYST_BUD_SMALL_ID, 5);
        m.put(GEM_AMETHYST_CLUSTER_MEDIUM_ID, 9);
        m.put(GEM_AMETHYST_CLUSTER_LARGE_ID, 13);
        m.put(GEM_AMETHYST_BUDDING_CORE_ID, 8);

        m.put(GEM_SILICONE_BUD_SMALL_ID, 5);
        m.put(GEM_SILICONE_CLUSTER_MEDIUM_ID, 8);
        m.put(GEM_SILICONE_CLUSTER_LARGE_ID, 12);
        m.put(GEM_SILICONE_BUDDING_CORE_ID, 7);

        m.put(GEM_PRISMATIC_BUD_SMALL_ID, 6);
        m.put(GEM_PRISMATIC_CLUSTER_MEDIUM_ID, 10);
        m.put(GEM_PRISMATIC_CLUSTER_LARGE_ID, 14);
        m.put(GEM_PRISMATIC_BUDDING_CORE_ID, 9);
        return Map.copyOf(m);
    }

    // -------------------------------------------------------------------------
    // DeferredBlock / DeferredItem Holders (initialized inside register(IEventBus))
    // -------------------------------------------------------------------------
    public static DeferredBlock<Block> ROCK_ROUGH_VULCANIZED;
    public static DeferredBlock<Block> ROCK_LAYERED_SHALE;
    public static DeferredBlock<Block> ROCK_FRACTURED_BASALT;
    public static DeferredBlock<EmissiveRockBlock> ROCK_MOLTEN_VEINED;
    public static DeferredBlock<EmissiveRockBlock> ROCK_EMISSIVE_CRACKED;
    public static DeferredBlock<Block> ROCK_ASH_DUSTED;
    public static DeferredBlock<Block> ROCK_GLOSS_POLISHED;
    public static DeferredBlock<EmissiveRockBlock> ROCK_MOSSY_VULCANIZED;
    public static DeferredBlock<EmissiveRockBlock> ROCK_ABYSSAL_STONE;
    public static DeferredBlock<Block> ROCK_BASALT_RUBBER;
    public static DeferredBlock<SlabBlock> ROCK_CINDER_SLAB;
    public static DeferredBlock<Block> ROCK_OBSIDIAN_COBBLE;

    public static DeferredBlock<TaperedSpireBlock> SPIRE_VULCANIZED_BASE;
    public static DeferredBlock<TaperedSpireBlock> SPIRE_VULCANIZED_SHAFT;
    public static DeferredBlock<TaperedSpireBlock> SPIRE_VULCANIZED_TIP;
    public static DeferredBlock<PointedStalactiteBlock> SPIRE_EMISSIVE_OBSIDIAN_NEEDLE;
    public static DeferredBlock<TaperedSpireBlock> SPIRE_MOLTEN_VEIN_SPIKE;
    public static DeferredBlock<TaperedSpireBlock> SPIRE_CRYSTAL_CROWNED_PINNACLE;
    public static DeferredBlock<PointedStalactiteBlock> SPIRE_RUBBER_STALACTITE;
    public static DeferredBlock<PointedStalactiteBlock> SPIRE_RUBBER_STALAGMITE;
    public static DeferredBlock<TaperedSpireBlock> SPIRE_TWISTED_BASALT_FANG;
    public static DeferredBlock<ThermalVentSpireBlock> SPIRE_THERMAL_CHIMNEY_VENT;
    public static DeferredBlock<TaperedSpireBlock> SPIRE_EMISSIVE_VEIN_SHAFT;
    public static DeferredBlock<PointedStalactiteBlock> SPIRE_ABYSSAL_GLOW_FANG;

    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_VULCANITE_BUD_SMALL;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_VULCANITE_CLUSTER_MEDIUM;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_VULCANITE_CLUSTER_LARGE;
    public static DeferredBlock<BuddingGemCoreBlock> GEM_VULCANITE_BUDDING_CORE;

    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_CINNABAR_BUD_SMALL;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_CINNABAR_CLUSTER_MEDIUM;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_CINNABAR_CLUSTER_LARGE;
    public static DeferredBlock<BuddingGemCoreBlock> GEM_CINNABAR_BUDDING_CORE;

    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_PHOSPHOR_BUD_SMALL;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_PHOSPHOR_CLUSTER_MEDIUM;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_PHOSPHOR_CLUSTER_LARGE;
    public static DeferredBlock<BuddingGemCoreBlock> GEM_PHOSPHOR_BUDDING_CORE;

    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_AMETHYST_BUD_SMALL;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_AMETHYST_CLUSTER_MEDIUM;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_AMETHYST_CLUSTER_LARGE;
    public static DeferredBlock<BuddingGemCoreBlock> GEM_AMETHYST_BUDDING_CORE;

    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_SILICONE_BUD_SMALL;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_SILICONE_CLUSTER_MEDIUM;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_SILICONE_CLUSTER_LARGE;
    public static DeferredBlock<BuddingGemCoreBlock> GEM_SILICONE_BUDDING_CORE;

    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_PRISMATIC_BUD_SMALL;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_PRISMATIC_CLUSTER_MEDIUM;
    public static DeferredBlock<DirectionalCrystalClusterBlock> GEM_PRISMATIC_CLUSTER_LARGE;
    public static DeferredBlock<BuddingGemCoreBlock> GEM_PRISMATIC_BUDDING_CORE;

    public static DeferredItem<BlockItem> ROCK_ROUGH_VULCANIZED_ITEM;
    public static DeferredItem<BlockItem> ROCK_LAYERED_SHALE_ITEM;
    public static DeferredItem<BlockItem> ROCK_FRACTURED_BASALT_ITEM;
    public static DeferredItem<BlockItem> ROCK_MOLTEN_VEINED_ITEM;
    public static DeferredItem<BlockItem> ROCK_EMISSIVE_CRACKED_ITEM;
    public static DeferredItem<BlockItem> ROCK_ASH_DUSTED_ITEM;
    public static DeferredItem<BlockItem> ROCK_GLOSS_POLISHED_ITEM;
    public static DeferredItem<BlockItem> ROCK_MOSSY_VULCANIZED_ITEM;
    public static DeferredItem<BlockItem> ROCK_ABYSSAL_STONE_ITEM;
    public static DeferredItem<BlockItem> ROCK_BASALT_RUBBER_ITEM;
    public static DeferredItem<BlockItem> ROCK_CINDER_SLAB_ITEM;
    public static DeferredItem<BlockItem> ROCK_OBSIDIAN_COBBLE_ITEM;

    public static DeferredItem<BlockItem> SPIRE_VULCANIZED_BASE_ITEM;
    public static DeferredItem<BlockItem> SPIRE_VULCANIZED_SHAFT_ITEM;
    public static DeferredItem<BlockItem> SPIRE_VULCANIZED_TIP_ITEM;
    public static DeferredItem<BlockItem> SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ITEM;
    public static DeferredItem<BlockItem> SPIRE_MOLTEN_VEIN_SPIKE_ITEM;
    public static DeferredItem<BlockItem> SPIRE_CRYSTAL_CROWNED_PINNACLE_ITEM;
    public static DeferredItem<BlockItem> SPIRE_RUBBER_STALACTITE_ITEM;
    public static DeferredItem<BlockItem> SPIRE_RUBBER_STALAGMITE_ITEM;
    public static DeferredItem<BlockItem> SPIRE_TWISTED_BASALT_FANG_ITEM;
    public static DeferredItem<BlockItem> SPIRE_THERMAL_CHIMNEY_VENT_ITEM;
    public static DeferredItem<BlockItem> SPIRE_EMISSIVE_VEIN_SHAFT_ITEM;
    public static DeferredItem<BlockItem> SPIRE_ABYSSAL_GLOW_FANG_ITEM;

    public static DeferredItem<BlockItem> GEM_VULCANITE_BUD_SMALL_ITEM;
    public static DeferredItem<BlockItem> GEM_VULCANITE_CLUSTER_MEDIUM_ITEM;
    public static DeferredItem<BlockItem> GEM_VULCANITE_CLUSTER_LARGE_ITEM;
    public static DeferredItem<BlockItem> GEM_VULCANITE_BUDDING_CORE_ITEM;

    public static DeferredItem<BlockItem> GEM_CINNABAR_BUD_SMALL_ITEM;
    public static DeferredItem<BlockItem> GEM_CINNABAR_CLUSTER_MEDIUM_ITEM;
    public static DeferredItem<BlockItem> GEM_CINNABAR_CLUSTER_LARGE_ITEM;
    public static DeferredItem<BlockItem> GEM_CINNABAR_BUDDING_CORE_ITEM;

    public static DeferredItem<BlockItem> GEM_PHOSPHOR_BUD_SMALL_ITEM;
    public static DeferredItem<BlockItem> GEM_PHOSPHOR_CLUSTER_MEDIUM_ITEM;
    public static DeferredItem<BlockItem> GEM_PHOSPHOR_CLUSTER_LARGE_ITEM;
    public static DeferredItem<BlockItem> GEM_PHOSPHOR_BUDDING_CORE_ITEM;

    public static DeferredItem<BlockItem> GEM_AMETHYST_BUD_SMALL_ITEM;
    public static DeferredItem<BlockItem> GEM_AMETHYST_CLUSTER_MEDIUM_ITEM;
    public static DeferredItem<BlockItem> GEM_AMETHYST_CLUSTER_LARGE_ITEM;
    public static DeferredItem<BlockItem> GEM_AMETHYST_BUDDING_CORE_ITEM;

    public static DeferredItem<BlockItem> GEM_SILICONE_BUD_SMALL_ITEM;
    public static DeferredItem<BlockItem> GEM_SILICONE_CLUSTER_MEDIUM_ITEM;
    public static DeferredItem<BlockItem> GEM_SILICONE_CLUSTER_LARGE_ITEM;
    public static DeferredItem<BlockItem> GEM_SILICONE_BUDDING_CORE_ITEM;

    public static DeferredItem<BlockItem> GEM_PRISMATIC_BUD_SMALL_ITEM;
    public static DeferredItem<BlockItem> GEM_PRISMATIC_CLUSTER_MEDIUM_ITEM;
    public static DeferredItem<BlockItem> GEM_PRISMATIC_CLUSTER_LARGE_ITEM;
    public static DeferredItem<BlockItem> GEM_PRISMATIC_BUDDING_CORE_ITEM;

    private ModGeologyV3() {}

    /** Idempotently registers all 48 geology/spire/gem blocks &amp; items on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (!REGISTERED.compareAndSet(false, true)) {
            return;
        }

        VoxelShape shapeSpireBase = Shapes.or(
                Block.box(1.0, 0.0, 1.0, 15.0, 6.0, 15.0),
                Block.box(2.5, 6.0, 2.5, 13.5, 12.0, 13.5),
                Block.box(4.0, 12.0, 4.0, 12.0, 16.0, 12.0)
        );
        VoxelShape shapeSpireShaft = Shapes.or(
                Block.box(3.5, 0.0, 3.5, 12.5, 8.0, 12.5),
                Block.box(4.5, 8.0, 4.5, 11.5, 16.0, 11.5)
        );
        VoxelShape shapeSpireTip = Shapes.or(
                Block.box(4.0, 0.0, 4.0, 12.0, 6.0, 12.0),
                Block.box(5.5, 6.0, 5.5, 10.5, 11.5, 10.5),
                Block.box(6.75, 11.5, 6.75, 9.25, 16.0, 9.25)
        );
        VoxelShape shapeNeedleUp = Shapes.or(
                Block.box(4.5, 0.0, 4.5, 11.5, 5.0, 11.5),
                Block.box(5.75, 5.0, 5.75, 10.25, 10.5, 10.25),
                Block.box(6.75, 10.5, 6.75, 9.25, 16.0, 9.25)
        );
        VoxelShape shapeNeedleDown = Shapes.or(
                Block.box(4.5, 11.0, 4.5, 11.5, 16.0, 11.5),
                Block.box(5.75, 5.5, 5.75, 10.25, 11.0, 10.25),
                Block.box(6.75, 0.0, 6.75, 9.25, 5.5, 9.25)
        );
        VoxelShape shapeSpikeBroad = Shapes.or(
                Block.box(2.5, 0.0, 2.5, 13.5, 5.0, 13.5),
                Block.box(4.5, 5.0, 4.5, 11.5, 11.0, 11.5),
                Block.box(6.0, 11.0, 6.0, 10.0, 16.0, 10.0)
        );
        VoxelShape shapeStalactiteUp = Shapes.or(
                Block.box(3.5, 0.0, 3.5, 12.5, 5.5, 12.5),
                Block.box(5.0, 5.5, 5.0, 11.0, 11.0, 11.0),
                Block.box(6.5, 11.0, 6.5, 9.5, 15.5, 9.5)
        );
        VoxelShape shapeStalactiteDown = Shapes.or(
                Block.box(3.5, 10.5, 3.5, 12.5, 16.0, 12.5),
                Block.box(5.0, 5.0, 5.0, 11.0, 10.5, 11.0),
                Block.box(6.5, 0.5, 6.5, 9.5, 5.0, 9.5)
        );

        // 1. Natural Vulcanized & Volcanic Rocks (12)
        ROCK_ROUGH_VULCANIZED = registerBlock(ROCK_ROUGH_VULCANIZED_ID, Block::new,
                () -> rockProps(MapColor.COLOR_BLACK, 3.2F, 9.0F, 0, BlockSoundSets.DEEPSLATE));
        ROCK_LAYERED_SHALE = registerBlock(ROCK_LAYERED_SHALE_ID, Block::new,
                () -> rockProps(MapColor.DEEPSLATE, 3.0F, 8.5F, 0, BlockSoundSets.DEEPSLATE));
        ROCK_FRACTURED_BASALT = registerBlock(ROCK_FRACTURED_BASALT_ID, Block::new,
                () -> rockProps(MapColor.COLOR_BLACK, 3.6F, 10.5F, 0, BlockSoundSets.BASALT));
        ROCK_MOLTEN_VEINED = registerBlock(ROCK_MOLTEN_VEINED_ID,
                props -> new EmissiveRockBlock(0xFF6B24, 14, props),
                () -> rockProps(MapColor.CRIMSON_NYLIUM, 4.0F, 12.0F, 9, BlockSoundSets.BASALT));
        ROCK_EMISSIVE_CRACKED = registerBlock(ROCK_EMISSIVE_CRACKED_ID,
                props -> new EmissiveRockBlock(0xEA48FF, 14, props),
                () -> rockProps(MapColor.COLOR_PURPLE, 4.2F, 12.5F, 10, BlockSoundSets.BASALT));
        ROCK_ASH_DUSTED = registerBlock(ROCK_ASH_DUSTED_ID, Block::new,
                () -> rockProps(MapColor.COLOR_GRAY, 2.6F, 7.5F, 0, BlockSoundSets.BASALT));
        ROCK_GLOSS_POLISHED = registerBlock(ROCK_GLOSS_POLISHED_ID, Block::new,
                () -> rockProps(MapColor.COLOR_BLACK, 4.4F, 14.0F, 0, BlockSoundSets.DEEPSLATE_TILES));
        ROCK_MOSSY_VULCANIZED = registerBlock(ROCK_MOSSY_VULCANIZED_ID,
                props -> new EmissiveRockBlock(0x52D8A0, 22, props),
                () -> rockProps(MapColor.COLOR_GREEN, 3.0F, 8.5F, 2, BlockSoundSets.DEEPSLATE));
        ROCK_ABYSSAL_STONE = registerBlock(ROCK_ABYSSAL_STONE_ID,
                props -> new EmissiveRockBlock(0x36D8E8, 22, props),
                () -> rockProps(MapColor.COLOR_BLACK, 4.8F, 16.0F, 3, BlockSoundSets.DEEPSLATE));
        ROCK_BASALT_RUBBER = registerBlock(ROCK_BASALT_RUBBER_ID, Block::new,
                () -> rockProps(MapColor.COLOR_BLACK, 3.5F, 10.0F, 0, BlockSoundSets.BASALT));
        ROCK_CINDER_SLAB = registerBlock(ROCK_CINDER_SLAB_ID, SlabBlock::new,
                () -> rockProps(MapColor.COLOR_BLACK, 2.8F, 8.0F, 2, BlockSoundSets.BASALT));
        ROCK_OBSIDIAN_COBBLE = registerBlock(ROCK_OBSIDIAN_COBBLE_ID, Block::new,
                () -> rockProps(MapColor.COLOR_BLACK, 3.8F, 12.0F, 0, BlockSoundSets.DEEPSLATE));

        // 2. Spire Pinnacles, Emissive Needles & Stalactites (12)
        SPIRE_VULCANIZED_BASE = registerBlock(SPIRE_VULCANIZED_BASE_ID,
                props -> new TaperedSpireBlock(shapeSpireBase, 0, 16, props),
                () -> spireProps(MapColor.COLOR_BLACK, 3.4F, 10.0F, 0, BlockSoundSets.BASALT));
        SPIRE_VULCANIZED_SHAFT = registerBlock(SPIRE_VULCANIZED_SHAFT_ID,
                props -> new TaperedSpireBlock(shapeSpireShaft, 0, 16, props),
                () -> spireProps(MapColor.COLOR_BLACK, 3.2F, 9.5F, 0, BlockSoundSets.BASALT));
        SPIRE_VULCANIZED_TIP = registerBlock(SPIRE_VULCANIZED_TIP_ID,
                props -> new TaperedSpireBlock(shapeSpireTip, 0, 16, props),
                () -> spireProps(MapColor.COLOR_BLACK, 2.8F, 8.5F, 0, BlockSoundSets.POINTED_DRIPSTONE));
        SPIRE_EMISSIVE_OBSIDIAN_NEEDLE = registerBlock(SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ID,
                props -> new PointedStalactiteBlock(false, shapeNeedleUp, shapeNeedleDown, 0xFF3E9E, false, 10, props),
                () -> spireProps(MapColor.COLOR_MAGENTA, 3.6F, 12.0F, 13, BlockSoundSets.POINTED_DRIPSTONE));
        SPIRE_MOLTEN_VEIN_SPIKE = registerBlock(SPIRE_MOLTEN_VEIN_SPIKE_ID,
                props -> new TaperedSpireBlock(shapeSpikeBroad, 0xFF6A28, 10, props),
                () -> spireProps(MapColor.COLOR_RED, 3.4F, 11.0F, 11, BlockSoundSets.BASALT));
        SPIRE_CRYSTAL_CROWNED_PINNACLE = registerBlock(SPIRE_CRYSTAL_CROWNED_PINNACLE_ID,
                props -> new TaperedSpireBlock(shapeSpikeBroad, 0xA86BFF, 10, props),
                () -> spireProps(MapColor.COLOR_PURPLE, 3.5F, 11.5F, 12, BlockSoundSets.AMETHYST_CLUSTER));
        SPIRE_RUBBER_STALACTITE = registerBlock(SPIRE_RUBBER_STALACTITE_ID,
                props -> new PointedStalactiteBlock(true, shapeStalactiteUp, shapeStalactiteDown, 0x4E1E5A, true, 12, props),
                () -> spireProps(MapColor.COLOR_BLACK, 2.2F, 6.5F, 0, BlockSoundSets.POINTED_DRIPSTONE));
        SPIRE_RUBBER_STALAGMITE = registerBlock(SPIRE_RUBBER_STALAGMITE_ID,
                props -> new PointedStalactiteBlock(false, shapeStalactiteUp, shapeStalactiteDown, 0, false, 16, props),
                () -> spireProps(MapColor.COLOR_BLACK, 2.4F, 7.0F, 0, BlockSoundSets.POINTED_DRIPSTONE));
        SPIRE_TWISTED_BASALT_FANG = registerBlock(SPIRE_TWISTED_BASALT_FANG_ID,
                props -> new TaperedSpireBlock(shapeSpikeBroad, 0xFF7B38, 14, props),
                () -> spireProps(MapColor.COLOR_BLACK, 3.5F, 10.5F, 7, BlockSoundSets.BASALT));
        SPIRE_THERMAL_CHIMNEY_VENT = registerBlock(SPIRE_THERMAL_CHIMNEY_VENT_ID,
                ThermalVentSpireBlock::new,
                () -> spireProps(MapColor.COLOR_ORANGE, 3.6F, 11.0F, 10, BlockSoundSets.BASALT));
        SPIRE_EMISSIVE_VEIN_SHAFT = registerBlock(SPIRE_EMISSIVE_VEIN_SHAFT_ID,
                props -> new TaperedSpireBlock(shapeSpireShaft, 0xF044A8, 14, props),
                () -> spireProps(MapColor.COLOR_PURPLE, 3.5F, 11.0F, 9, BlockSoundSets.BASALT));
        SPIRE_ABYSSAL_GLOW_FANG = registerBlock(SPIRE_ABYSSAL_GLOW_FANG_ID,
                props -> new PointedStalactiteBlock(false, shapeNeedleUp, shapeNeedleDown, 0x2CECE4, false, 11, props),
                () -> spireProps(MapColor.COLOR_CYAN, 3.4F, 11.5F, 11, BlockSoundSets.POINTED_DRIPSTONE));

        // 3. Gem & Crystal Families (6 x 4 = 24)
        GEM_VULCANITE_BUD_SMALL = registerCluster(GEM_VULCANITE_BUD_SMALL_ID, 6.0, 4.0, 0xFFAE38, 18, MapColor.COLOR_ORANGE, 5);
        GEM_VULCANITE_CLUSTER_MEDIUM = registerCluster(GEM_VULCANITE_CLUSTER_MEDIUM_ID, 10.0, 3.0, 0xFFAE38, 14, MapColor.COLOR_ORANGE, 8);
        GEM_VULCANITE_CLUSTER_LARGE = registerCluster(GEM_VULCANITE_CLUSTER_LARGE_ID, 14.5, 2.0, 0xFFC84A, 10, MapColor.COLOR_ORANGE, 12);
        GEM_VULCANITE_BUDDING_CORE = registerBuddingCore(GEM_VULCANITE_BUDDING_CORE_ID,
                GEM_VULCANITE_BUD_SMALL, GEM_VULCANITE_CLUSTER_MEDIUM, GEM_VULCANITE_CLUSTER_LARGE, 0xFFAE38, MapColor.COLOR_ORANGE, 7);

        GEM_CINNABAR_BUD_SMALL = registerCluster(GEM_CINNABAR_BUD_SMALL_ID, 6.0, 4.0, 0xF2385A, 18, MapColor.COLOR_RED, 5);
        GEM_CINNABAR_CLUSTER_MEDIUM = registerCluster(GEM_CINNABAR_CLUSTER_MEDIUM_ID, 10.0, 3.0, 0xF2385A, 14, MapColor.COLOR_RED, 8);
        GEM_CINNABAR_CLUSTER_LARGE = registerCluster(GEM_CINNABAR_CLUSTER_LARGE_ID, 14.5, 2.0, 0xFF5678, 10, MapColor.COLOR_RED, 12);
        GEM_CINNABAR_BUDDING_CORE = registerBuddingCore(GEM_CINNABAR_BUDDING_CORE_ID,
                GEM_CINNABAR_BUD_SMALL, GEM_CINNABAR_CLUSTER_MEDIUM, GEM_CINNABAR_CLUSTER_LARGE, 0xF2385A, MapColor.COLOR_RED, 7);

        GEM_PHOSPHOR_BUD_SMALL = registerCluster(GEM_PHOSPHOR_BUD_SMALL_ID, 6.0, 4.0, 0x28ECE4, 16, MapColor.COLOR_CYAN, 6);
        GEM_PHOSPHOR_CLUSTER_MEDIUM = registerCluster(GEM_PHOSPHOR_CLUSTER_MEDIUM_ID, 10.0, 3.0, 0x28ECE4, 12, MapColor.COLOR_CYAN, 10);
        GEM_PHOSPHOR_CLUSTER_LARGE = registerCluster(GEM_PHOSPHOR_CLUSTER_LARGE_ID, 14.5, 2.0, 0x62FFF8, 9, MapColor.COLOR_CYAN, 14);
        GEM_PHOSPHOR_BUDDING_CORE = registerBuddingCore(GEM_PHOSPHOR_BUDDING_CORE_ID,
                GEM_PHOSPHOR_BUD_SMALL, GEM_PHOSPHOR_CLUSTER_MEDIUM, GEM_PHOSPHOR_CLUSTER_LARGE, 0x28ECE4, MapColor.COLOR_CYAN, 9);

        GEM_AMETHYST_BUD_SMALL = registerCluster(GEM_AMETHYST_BUD_SMALL_ID, 6.0, 4.0, 0xBC54FF, 18, MapColor.COLOR_PURPLE, 5);
        GEM_AMETHYST_CLUSTER_MEDIUM = registerCluster(GEM_AMETHYST_CLUSTER_MEDIUM_ID, 10.0, 3.0, 0xBC54FF, 14, MapColor.COLOR_PURPLE, 9);
        GEM_AMETHYST_CLUSTER_LARGE = registerCluster(GEM_AMETHYST_CLUSTER_LARGE_ID, 14.5, 2.0, 0xDF8BFF, 10, MapColor.COLOR_PURPLE, 13);
        GEM_AMETHYST_BUDDING_CORE = registerBuddingCore(GEM_AMETHYST_BUDDING_CORE_ID,
                GEM_AMETHYST_BUD_SMALL, GEM_AMETHYST_CLUSTER_MEDIUM, GEM_AMETHYST_CLUSTER_LARGE, 0xBC54FF, MapColor.COLOR_PURPLE, 8);

        GEM_SILICONE_BUD_SMALL = registerCluster(GEM_SILICONE_BUD_SMALL_ID, 6.0, 4.0, 0xA8E4FF, 18, MapColor.ICE, 5);
        GEM_SILICONE_CLUSTER_MEDIUM = registerCluster(GEM_SILICONE_CLUSTER_MEDIUM_ID, 10.0, 3.0, 0xA8E4FF, 14, MapColor.ICE, 8);
        GEM_SILICONE_CLUSTER_LARGE = registerCluster(GEM_SILICONE_CLUSTER_LARGE_ID, 14.5, 2.0, 0xD8F4FF, 10, MapColor.ICE, 12);
        GEM_SILICONE_BUDDING_CORE = registerBuddingCore(GEM_SILICONE_BUDDING_CORE_ID,
                GEM_SILICONE_BUD_SMALL, GEM_SILICONE_CLUSTER_MEDIUM, GEM_SILICONE_CLUSTER_LARGE, 0xA8E4FF, MapColor.ICE, 7);

        GEM_PRISMATIC_BUD_SMALL = registerCluster(GEM_PRISMATIC_BUD_SMALL_ID, 6.0, 4.0, 0xFF88EC, 16, MapColor.COLOR_MAGENTA, 6);
        GEM_PRISMATIC_CLUSTER_MEDIUM = registerCluster(GEM_PRISMATIC_CLUSTER_MEDIUM_ID, 10.0, 3.0, 0x72F4FF, 12, MapColor.COLOR_MAGENTA, 10);
        GEM_PRISMATIC_CLUSTER_LARGE = registerCluster(GEM_PRISMATIC_CLUSTER_LARGE_ID, 14.5, 2.0, 0xFFE484, 9, MapColor.COLOR_MAGENTA, 14);
        GEM_PRISMATIC_BUDDING_CORE = registerBuddingCore(GEM_PRISMATIC_BUDDING_CORE_ID,
                GEM_PRISMATIC_BUD_SMALL, GEM_PRISMATIC_CLUSTER_MEDIUM, GEM_PRISMATIC_CLUSTER_LARGE, 0xFF88EC, MapColor.COLOR_MAGENTA, 9);

        // 4. Matching BlockItems (48)
        ROCK_ROUGH_VULCANIZED_ITEM = registerItem(ROCK_ROUGH_VULCANIZED);
        ROCK_LAYERED_SHALE_ITEM = registerItem(ROCK_LAYERED_SHALE);
        ROCK_FRACTURED_BASALT_ITEM = registerItem(ROCK_FRACTURED_BASALT);
        ROCK_MOLTEN_VEINED_ITEM = registerItem(ROCK_MOLTEN_VEINED);
        ROCK_EMISSIVE_CRACKED_ITEM = registerItem(ROCK_EMISSIVE_CRACKED);
        ROCK_ASH_DUSTED_ITEM = registerItem(ROCK_ASH_DUSTED);
        ROCK_GLOSS_POLISHED_ITEM = registerItem(ROCK_GLOSS_POLISHED);
        ROCK_MOSSY_VULCANIZED_ITEM = registerItem(ROCK_MOSSY_VULCANIZED);
        ROCK_ABYSSAL_STONE_ITEM = registerItem(ROCK_ABYSSAL_STONE);
        ROCK_BASALT_RUBBER_ITEM = registerItem(ROCK_BASALT_RUBBER);
        ROCK_CINDER_SLAB_ITEM = registerItem(ROCK_CINDER_SLAB);
        ROCK_OBSIDIAN_COBBLE_ITEM = registerItem(ROCK_OBSIDIAN_COBBLE);

        SPIRE_VULCANIZED_BASE_ITEM = registerItem(SPIRE_VULCANIZED_BASE);
        SPIRE_VULCANIZED_SHAFT_ITEM = registerItem(SPIRE_VULCANIZED_SHAFT);
        SPIRE_VULCANIZED_TIP_ITEM = registerItem(SPIRE_VULCANIZED_TIP);
        SPIRE_EMISSIVE_OBSIDIAN_NEEDLE_ITEM = registerItem(SPIRE_EMISSIVE_OBSIDIAN_NEEDLE);
        SPIRE_MOLTEN_VEIN_SPIKE_ITEM = registerItem(SPIRE_MOLTEN_VEIN_SPIKE);
        SPIRE_CRYSTAL_CROWNED_PINNACLE_ITEM = registerItem(SPIRE_CRYSTAL_CROWNED_PINNACLE);
        SPIRE_RUBBER_STALACTITE_ITEM = registerItem(SPIRE_RUBBER_STALACTITE);
        SPIRE_RUBBER_STALAGMITE_ITEM = registerItem(SPIRE_RUBBER_STALAGMITE);
        SPIRE_TWISTED_BASALT_FANG_ITEM = registerItem(SPIRE_TWISTED_BASALT_FANG);
        SPIRE_THERMAL_CHIMNEY_VENT_ITEM = registerItem(SPIRE_THERMAL_CHIMNEY_VENT);
        SPIRE_EMISSIVE_VEIN_SHAFT_ITEM = registerItem(SPIRE_EMISSIVE_VEIN_SHAFT);
        SPIRE_ABYSSAL_GLOW_FANG_ITEM = registerItem(SPIRE_ABYSSAL_GLOW_FANG);

        GEM_VULCANITE_BUD_SMALL_ITEM = registerItem(GEM_VULCANITE_BUD_SMALL);
        GEM_VULCANITE_CLUSTER_MEDIUM_ITEM = registerItem(GEM_VULCANITE_CLUSTER_MEDIUM);
        GEM_VULCANITE_CLUSTER_LARGE_ITEM = registerItem(GEM_VULCANITE_CLUSTER_LARGE);
        GEM_VULCANITE_BUDDING_CORE_ITEM = registerItem(GEM_VULCANITE_BUDDING_CORE);

        GEM_CINNABAR_BUD_SMALL_ITEM = registerItem(GEM_CINNABAR_BUD_SMALL);
        GEM_CINNABAR_CLUSTER_MEDIUM_ITEM = registerItem(GEM_CINNABAR_CLUSTER_MEDIUM);
        GEM_CINNABAR_CLUSTER_LARGE_ITEM = registerItem(GEM_CINNABAR_CLUSTER_LARGE);
        GEM_CINNABAR_BUDDING_CORE_ITEM = registerItem(GEM_CINNABAR_BUDDING_CORE);

        GEM_PHOSPHOR_BUD_SMALL_ITEM = registerItem(GEM_PHOSPHOR_BUD_SMALL);
        GEM_PHOSPHOR_CLUSTER_MEDIUM_ITEM = registerItem(GEM_PHOSPHOR_CLUSTER_MEDIUM);
        GEM_PHOSPHOR_CLUSTER_LARGE_ITEM = registerItem(GEM_PHOSPHOR_CLUSTER_LARGE);
        GEM_PHOSPHOR_BUDDING_CORE_ITEM = registerItem(GEM_PHOSPHOR_BUDDING_CORE);

        GEM_AMETHYST_BUD_SMALL_ITEM = registerItem(GEM_AMETHYST_BUD_SMALL);
        GEM_AMETHYST_CLUSTER_MEDIUM_ITEM = registerItem(GEM_AMETHYST_CLUSTER_MEDIUM);
        GEM_AMETHYST_CLUSTER_LARGE_ITEM = registerItem(GEM_AMETHYST_CLUSTER_LARGE);
        GEM_AMETHYST_BUDDING_CORE_ITEM = registerItem(GEM_AMETHYST_BUDDING_CORE);

        GEM_SILICONE_BUD_SMALL_ITEM = registerItem(GEM_SILICONE_BUD_SMALL);
        GEM_SILICONE_CLUSTER_MEDIUM_ITEM = registerItem(GEM_SILICONE_CLUSTER_MEDIUM);
        GEM_SILICONE_CLUSTER_LARGE_ITEM = registerItem(GEM_SILICONE_CLUSTER_LARGE);
        GEM_SILICONE_BUDDING_CORE_ITEM = registerItem(GEM_SILICONE_BUDDING_CORE);

        GEM_PRISMATIC_BUD_SMALL_ITEM = registerItem(GEM_PRISMATIC_BUD_SMALL);
        GEM_PRISMATIC_CLUSTER_MEDIUM_ITEM = registerItem(GEM_PRISMATIC_CLUSTER_MEDIUM);
        GEM_PRISMATIC_CLUSTER_LARGE_ITEM = registerItem(GEM_PRISMATIC_CLUSTER_LARGE);
        GEM_PRISMATIC_BUDDING_CORE_ITEM = registerItem(GEM_PRISMATIC_BUDDING_CORE);

        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    private static <B extends Block> DeferredBlock<B> registerBlock(
            String id,
            Function<BlockBehaviour.Properties, B> factory,
            Supplier<BlockBehaviour.Properties> properties
    ) {
        return BLOCKS.registerBlock(id, factory, properties);
    }

    private static DeferredItem<BlockItem> registerItem(DeferredBlock<? extends Block> block) {
        return ITEMS.registerSimpleBlockItem(block);
    }

    private static DeferredBlock<DirectionalCrystalClusterBlock> registerCluster(
            String id,
            double height,
            double xzInset,
            int shimmerRgb,
            int shimmerRarity,
            MapColor mapColor,
            int lightLevel
    ) {
        return registerBlock(
                id,
                props -> new DirectionalCrystalClusterBlock(height, xzInset, shimmerRgb, shimmerRarity, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .strength(1.8F, 5.5F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> lightLevel)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );
    }

    private static DeferredBlock<BuddingGemCoreBlock> registerBuddingCore(
            String id,
            DeferredBlock<DirectionalCrystalClusterBlock> smallBud,
            DeferredBlock<DirectionalCrystalClusterBlock> mediumCluster,
            DeferredBlock<DirectionalCrystalClusterBlock> largeCluster,
            int resonanceRgb,
            MapColor mapColor,
            int lightLevel
    ) {
        return registerBlock(
                id,
                props -> new BuddingGemCoreBlock(smallBud::get, mediumCluster::get, largeCluster::get, resonanceRgb, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(mapColor)
                        .strength(3.8F, 11.5F)
                        .requiresCorrectToolForDrops()
                        .randomTicks()
                        .lightLevel(state -> lightLevel)
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
        );
    }

    private static BlockBehaviour.Properties rockProps(
            MapColor mapColor,
            float destroyTime,
            float explosionResistance,
            int lightLevel,
            ResourceKey<BlockSoundSet> soundSet
    ) {
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(mapColor)
                .strength(destroyTime, explosionResistance)
                .requiresCorrectToolForDrops()
                .sound(soundSet);
        if (lightLevel > 0) {
            props.lightLevel(state -> lightLevel);
        }
        return props;
    }

    private static BlockBehaviour.Properties spireProps(
            MapColor mapColor,
            float destroyTime,
            float explosionResistance,
            int lightLevel,
            ResourceKey<BlockSoundSet> soundSet
    ) {
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(mapColor)
                .strength(destroyTime, explosionResistance)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .pushReaction(PushReaction.POPPED)
                .sound(soundSet)
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
        if (lightLevel > 0) {
            props.lightLevel(state -> lightLevel);
        }
        return props;
    }
}
