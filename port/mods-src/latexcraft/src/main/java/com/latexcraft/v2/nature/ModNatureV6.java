package com.latexcraft.v2.nature;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.64 registry for 12 Natural Flora &amp; Geology Blocks and matching
 * {@link BlockItem}s, paired with 6 native MC 26.4 worldgen features ({@code v64_*}):
 *
 * <h3>Full Seamless Geology &amp; Turf Blocks (4):</h3>
 * <ol>
 *   <li>{@code latexcraft:iridescent_obsidian_pillar_rock} — Columnar hexagonal iridescent volcanic rock ({@code axis=x|y|z})</li>
 *   <li>{@code latexcraft:cracked_amethyst_basalt} — Fractured volcanic basalt veined with glowing royal amethyst (light 6)</li>
 *   <li>{@code latexcraft:mossy_rubber_slate} — Stratified glossy rubber-slate draped in deep velvet moss</li>
 *   <li>{@code latexcraft:glowing_mycelium_turf} — Bioluminescent violet-cyan fungal mycelium soil (light 7)</li>
 * </ol>
 *
 * <h3>Sculpted 3D Waterloggable Flora &amp; Reef Blocks (8 — ALL {@code SimpleWaterloggedBlock}):</h3>
 * <ol start="5">
 *   <li>{@code latexcraft:pearlescent_river_pebbles} — Wet mother-of-pearl &amp; obsidian riverbed pebbles (light 2)</li>
 *   <li>{@code latexcraft:weeping_rose_willow_vines} — Ceiling-draping luminous rose willow tendrils (light 9)</li>
 *   <li>{@code latexcraft:velvet_orchid_cluster} — Velvet crimson-violet royal orchid bouquet (light 5)</li>
 *   <li>{@code latexcraft:giant_crystal_anemone} — Radiant cyan-amethyst crystalline sea anemone (light 12)</li>
 *   <li>{@code latexcraft:bioluminescent_tall_fern} — Tiered glowing emerald-cyan woodland fern (light 8)</li>
 *   <li>{@code latexcraft:crimson_resin_sapling_cluster} — Clustered crimson-bark resin saplings w/ amber pearls (light 6)</li>
 *   <li>{@code latexcraft:abyssal_tube_worm_colony} — Underwater hydrothermal worm tubes w/ glowing plumes (light 11)</li>
 *   <li>{@code latexcraft:luminous_jelly_cap_mushroom} — Twin glowing violet-cyan gelatinous bell mushrooms (light 11)</li>
 * </ol>
 *
 * <p>Strictly standalone and dedicated-server safe (zero client rendering imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap without
 * editing shared registry files.
 */
public final class ModNatureV6 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // 4 Full seamless geology & turf blocks
    public static final String IRIDESCENT_OBSIDIAN_PILLAR_ROCK_ID = "iridescent_obsidian_pillar_rock";
    public static final String CRACKED_AMETHYST_BASALT_ID = "cracked_amethyst_basalt";
    public static final String MOSSY_RUBBER_SLATE_ID = "mossy_rubber_slate";
    public static final String GLOWING_MYCELIUM_TURF_ID = "glowing_mycelium_turf";

    // 8 Waterlogged sculpted 3D flora, vine & reef blocks
    public static final String PEARLESCENT_RIVER_PEBBLES_ID = "pearlescent_river_pebbles";
    public static final String WEEPING_ROSE_WILLOW_VINES_ID = "weeping_rose_willow_vines";
    public static final String VELVET_ORCHID_CLUSTER_ID = "velvet_orchid_cluster";
    public static final String GIANT_CRYSTAL_ANEMONE_ID = "giant_crystal_anemone";
    public static final String BIOLUMINESCENT_TALL_FERN_ID = "bioluminescent_tall_fern";
    public static final String CRIMSON_RESIN_SAPLING_CLUSTER_ID = "crimson_resin_sapling_cluster";
    public static final String ABYSSAL_TUBE_WORM_COLONY_ID = "abyssal_tube_worm_colony";
    public static final String LUMINOUS_JELLY_CAP_MUSHROOM_ID = "luminous_jelly_cap_mushroom";

    /** Canonical ordered list of all 12 Wave v1.0.64 Nature &amp; Geology block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            IRIDESCENT_OBSIDIAN_PILLAR_ROCK_ID,
            CRACKED_AMETHYST_BASALT_ID,
            MOSSY_RUBBER_SLATE_ID,
            GLOWING_MYCELIUM_TURF_ID,
            PEARLESCENT_RIVER_PEBBLES_ID,
            WEEPING_ROSE_WILLOW_VINES_ID,
            VELVET_ORCHID_CLUSTER_ID,
            GIANT_CRYSTAL_ANEMONE_ID,
            BIOLUMINESCENT_TALL_FERN_ID,
            CRIMSON_RESIN_SAPLING_CLUSTER_ID,
            ABYSSAL_TUBE_WORM_COLONY_ID,
            LUMINOUS_JELLY_CAP_MUSHROOM_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    public static final List<String> FULL_BLOCK_IDS = List.of(
            IRIDESCENT_OBSIDIAN_PILLAR_ROCK_ID,
            CRACKED_AMETHYST_BASALT_ID,
            MOSSY_RUBBER_SLATE_ID,
            GLOWING_MYCELIUM_TURF_ID
    );

    public static final List<String> WATERLOGGED_NON_FULL_IDS = List.of(
            PEARLESCENT_RIVER_PEBBLES_ID,
            WEEPING_ROSE_WILLOW_VINES_ID,
            VELVET_ORCHID_CLUSTER_ID,
            GIANT_CRYSTAL_ANEMONE_ID,
            BIOLUMINESCENT_TALL_FERN_ID,
            CRIMSON_RESIN_SAPLING_CLUSTER_ID,
            ABYSSAL_TUBE_WORM_COLONY_ID,
            LUMINOUS_JELLY_CAP_MUSHROOM_ID
    );

    /** Canonical ordered list of all 6 Wave v1.0.64 placed worldgen feature IDs. */
    public static final List<String> WORLDGEN_FEATURE_IDS = List.of(
            "v64_bioluminescent_mushroom_grove",
            "v64_amethyst_crystal_arch",
            "v64_weeping_rose_vine_curtain",
            "v64_underwater_tube_worm_reef",
            "v64_mossy_obsidian_boulder_outcrop",
            "v64_velvet_orchid_meadow"
    );

    public static final Map<String, Integer> LIGHT_LEVELS = Map.ofEntries(
            Map.entry(IRIDESCENT_OBSIDIAN_PILLAR_ROCK_ID, 0),
            Map.entry(CRACKED_AMETHYST_BASALT_ID, 6),
            Map.entry(MOSSY_RUBBER_SLATE_ID, 0),
            Map.entry(GLOWING_MYCELIUM_TURF_ID, 7),
            Map.entry(PEARLESCENT_RIVER_PEBBLES_ID, 2),
            Map.entry(WEEPING_ROSE_WILLOW_VINES_ID, 9),
            Map.entry(VELVET_ORCHID_CLUSTER_ID, 5),
            Map.entry(GIANT_CRYSTAL_ANEMONE_ID, 12),
            Map.entry(BIOLUMINESCENT_TALL_FERN_ID, 8),
            Map.entry(CRIMSON_RESIN_SAPLING_CLUSTER_ID, 6),
            Map.entry(ABYSSAL_TUBE_WORM_COLONY_ID, 11),
            Map.entry(LUMINOUS_JELLY_CAP_MUSHROOM_ID, 11)
    );

    private static final VoxelShape PEBBLES_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 3.0, 14.5);
    private static final VoxelShape ROSE_WILLOW_VINES_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 16.0, 13.5);
    private static final VoxelShape ORCHID_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 13.0, 13.5);
    private static final VoxelShape ANEMONE_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 13.5, 14.0);
    private static final VoxelShape FERN_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.5, 14.0);
    private static final VoxelShape SAPLING_CLUSTER_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 14.5, 14.0);
    private static final VoxelShape TUBE_WORM_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.0, 14.0);
    private static final VoxelShape JELLY_MUSHROOM_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 14.0, 13.5);

    private static volatile RegisteredNatureV6 registered;

    private ModNatureV6() {}

    /**
     * Registers all 12 Wave v1.0.64 Natural Flora &amp; Geology blocks and matching
     * {@link BlockItem}s into caller-supplied DeferredRegisters (idempotent).
     */
    public static RegisteredNatureV6 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<RotatedPillarBlock> iridescentObsidianPillarRock = blocks.registerBlock(
                IRIDESCENT_OBSIDIAN_PILLAR_ROCK_ID,
                RotatedPillarBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(4.8F, 18.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );
        DeferredBlock<Block> crackedAmethystBasalt = blocks.registerBlock(
                CRACKED_AMETHYST_BASALT_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .strength(4.6F, 16.0F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> 6)
                        .sound(BlockSoundSets.BASALT)
        );
        DeferredBlock<Block> mossyRubberSlate = blocks.registerBlock(
                MOSSY_RUBBER_SLATE_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_GREEN)
                        .strength(3.8F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.DEEPSLATE)
        );
        DeferredBlock<Block> glowingMyceliumTurf = blocks.registerBlock(
                GLOWING_MYCELIUM_TURF_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .strength(1.4F, 4.5F)
                        .lightLevel(state -> 7)
                        .sound(BlockSoundSets.GRASS)
        );

        DeferredBlock<AquaticFloraBlock> pearlescentRiverPebbles = blocks.registerBlock(
                PEARLESCENT_RIVER_PEBBLES_ID,
                props -> new AquaticFloraBlock(PEBBLES_SHAPE, false, 0xEED8FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.QUARTZ)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.8F, 2.5F)
                        .lightLevel(state -> 2)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.CALCITE)
        );
        DeferredBlock<WeepingCrystalCurtainBlock> weepingRoseWillowVines = blocks.registerBlock(
                WEEPING_ROSE_WILLOW_VINES_ID,
                props -> new StackedWeepingCurtainBlock(ROSE_WILLOW_VINES_SHAPE, 0xE882C8, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.3F)
                        .lightLevel(state -> 9)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WEEPING_VINES)
        );
        DeferredBlock<GroundFormationBlock> velvetOrchidCluster = blocks.registerBlock(
                VELVET_ORCHID_CLUSTER_ID,
                props -> new GroundFormationBlock(ORCHID_SHAPE, 0xE878FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_MAGENTA)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 5)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.FLOWERING_AZALEA)
        );
        DeferredBlock<AquaticFloraBlock> giantCrystalAnemone = blocks.registerBlock(
                GIANT_CRYSTAL_ANEMONE_ID,
                props -> new AquaticFloraBlock(ANEMONE_SHAPE, false, 0x72F0FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.6F, 2.0F)
                        .lightLevel(state -> 12)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
        );
        DeferredBlock<GroundFormationBlock> bioluminescentTallFern = blocks.registerBlock(
                BIOLUMINESCENT_TALL_FERN_ID,
                props -> new GroundFormationBlock(FERN_SHAPE, 0x5CF2E4, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 8)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WET_GRASS)
        );
        DeferredBlock<GroundFormationBlock> crimsonResinSaplingCluster = blocks.registerBlock(
                CRIMSON_RESIN_SAPLING_CLUSTER_ID,
                props -> new GroundFormationBlock(SAPLING_CLUSTER_SHAPE, 0xFF6488, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_RED)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 6)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AZALEA)
        );
        DeferredBlock<AquaticFloraBlock> abyssalTubeWormColony = blocks.registerBlock(
                ABYSSAL_TUBE_WORM_COLONY_ID,
                props -> new AquaticFloraBlock(TUBE_WORM_SHAPE, false, 0xFF6E98, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_RED)
                        .noOcclusion()
                        .strength(1.2F, 4.0F)
                        .lightLevel(state -> 11)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.CORAL_BLOCK)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );
        DeferredBlock<GroundFormationBlock> luminousJellyCapMushroom = blocks.registerBlock(
                LUMINOUS_JELLY_CAP_MUSHROOM_ID,
                props -> new GroundFormationBlock(JELLY_MUSHROOM_SHAPE, 0x88E4FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_LIGHT_BLUE)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 11)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.FUNGUS)
        );

        DeferredItem<BlockItem> iridescentObsidianPillarRockItem = items.registerSimpleBlockItem(iridescentObsidianPillarRock);
        DeferredItem<BlockItem> crackedAmethystBasaltItem = items.registerSimpleBlockItem(crackedAmethystBasalt);
        DeferredItem<BlockItem> mossyRubberSlateItem = items.registerSimpleBlockItem(mossyRubberSlate);
        DeferredItem<BlockItem> glowingMyceliumTurfItem = items.registerSimpleBlockItem(glowingMyceliumTurf);
        DeferredItem<BlockItem> pearlescentRiverPebblesItem = items.registerSimpleBlockItem(pearlescentRiverPebbles);
        DeferredItem<BlockItem> weepingRoseWillowVinesItem = items.registerSimpleBlockItem(weepingRoseWillowVines);
        DeferredItem<BlockItem> velvetOrchidClusterItem = items.registerSimpleBlockItem(velvetOrchidCluster);
        DeferredItem<BlockItem> giantCrystalAnemoneItem = items.registerSimpleBlockItem(giantCrystalAnemone);
        DeferredItem<BlockItem> bioluminescentTallFernItem = items.registerSimpleBlockItem(bioluminescentTallFern);
        DeferredItem<BlockItem> crimsonResinSaplingClusterItem = items.registerSimpleBlockItem(crimsonResinSaplingCluster);
        DeferredItem<BlockItem> abyssalTubeWormColonyItem = items.registerSimpleBlockItem(abyssalTubeWormColony);
        DeferredItem<BlockItem> luminousJellyCapMushroomItem = items.registerSimpleBlockItem(luminousJellyCapMushroom);

        RegisteredNatureV6 result = new RegisteredNatureV6(
                iridescentObsidianPillarRock,
                crackedAmethystBasalt,
                mossyRubberSlate,
                glowingMyceliumTurf,
                pearlescentRiverPebbles,
                weepingRoseWillowVines,
                velvetOrchidCluster,
                giantCrystalAnemone,
                bioluminescentTallFern,
                crimsonResinSaplingCluster,
                abyssalTubeWormColony,
                luminousJellyCapMushroom,
                iridescentObsidianPillarRockItem,
                crackedAmethystBasaltItem,
                mossyRubberSlateItem,
                glowingMyceliumTurfItem,
                pearlescentRiverPebblesItem,
                weepingRoseWillowVinesItem,
                velvetOrchidClusterItem,
                giantCrystalAnemoneItem,
                bioluminescentTallFernItem,
                crimsonResinSaplingClusterItem,
                abyssalTubeWormColonyItem,
                luminousJellyCapMushroomItem
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered holders, or {@code null} if not yet wired. */
    public static RegisteredNatureV6 getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredNatureV6(
            DeferredBlock<RotatedPillarBlock> iridescentObsidianPillarRock,
            DeferredBlock<Block> crackedAmethystBasalt,
            DeferredBlock<Block> mossyRubberSlate,
            DeferredBlock<Block> glowingMyceliumTurf,
            DeferredBlock<AquaticFloraBlock> pearlescentRiverPebbles,
            DeferredBlock<WeepingCrystalCurtainBlock> weepingRoseWillowVines,
            DeferredBlock<GroundFormationBlock> velvetOrchidCluster,
            DeferredBlock<AquaticFloraBlock> giantCrystalAnemone,
            DeferredBlock<GroundFormationBlock> bioluminescentTallFern,
            DeferredBlock<GroundFormationBlock> crimsonResinSaplingCluster,
            DeferredBlock<AquaticFloraBlock> abyssalTubeWormColony,
            DeferredBlock<GroundFormationBlock> luminousJellyCapMushroom,
            DeferredItem<BlockItem> iridescentObsidianPillarRockItem,
            DeferredItem<BlockItem> crackedAmethystBasaltItem,
            DeferredItem<BlockItem> mossyRubberSlateItem,
            DeferredItem<BlockItem> glowingMyceliumTurfItem,
            DeferredItem<BlockItem> pearlescentRiverPebblesItem,
            DeferredItem<BlockItem> weepingRoseWillowVinesItem,
            DeferredItem<BlockItem> velvetOrchidClusterItem,
            DeferredItem<BlockItem> giantCrystalAnemoneItem,
            DeferredItem<BlockItem> bioluminescentTallFernItem,
            DeferredItem<BlockItem> crimsonResinSaplingClusterItem,
            DeferredItem<BlockItem> abyssalTubeWormColonyItem,
            DeferredItem<BlockItem> luminousJellyCapMushroomItem
    ) {
        public List<DeferredBlock<? extends Block>> blocks() {
            return List.of(
                    iridescentObsidianPillarRock,
                    crackedAmethystBasalt,
                    mossyRubberSlate,
                    glowingMyceliumTurf,
                    pearlescentRiverPebbles,
                    weepingRoseWillowVines,
                    velvetOrchidCluster,
                    giantCrystalAnemone,
                    bioluminescentTallFern,
                    crimsonResinSaplingCluster,
                    abyssalTubeWormColony,
                    luminousJellyCapMushroom
            );
        }

        public List<DeferredItem<BlockItem>> items() {
            return List.of(
                    iridescentObsidianPillarRockItem,
                    crackedAmethystBasaltItem,
                    mossyRubberSlateItem,
                    glowingMyceliumTurfItem,
                    pearlescentRiverPebblesItem,
                    weepingRoseWillowVinesItem,
                    velvetOrchidClusterItem,
                    giantCrystalAnemoneItem,
                    bioluminescentTallFernItem,
                    crimsonResinSaplingClusterItem,
                    abyssalTubeWormColonyItem,
                    luminousJellyCapMushroomItem
            );
        }
    }
}
