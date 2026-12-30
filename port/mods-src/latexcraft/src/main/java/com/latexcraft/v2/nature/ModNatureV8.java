package com.latexcraft.v2.nature;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.66 registry for 8 Natural Flora &amp; Rock Blocks and matching
 * {@link BlockItem}s, paired with 8 signature native MC 26.4 inline worldgen features ({@code v66_*}):
 *
 * <h3>Full Seamless Rock &amp; Masonry Blocks (3):</h3>
 * <ol>
 *   <li>{@code latexcraft:velvet_mossy_obsidian} — Glossy volcanic obsidian cloaked in deep plum-velvet moss</li>
 *   <li>{@code latexcraft:rose_quartz_veined_slate} — Stratified dark slate veined with glowing rose quartz (light 5)</li>
 *   <li>{@code latexcraft:amethyst_geode_bricks} — Running-bond dark basalt masonry inlaid with glowing amethyst (light 4)</li>
 * </ol>
 *
 * <h3>Sculpted 3D Waterloggable Flora &amp; Crystal Blocks (5 — ALL {@code SimpleWaterloggedBlock}):</h3>
 * <ol start="4">
 *   <li>{@code latexcraft:glowing_spore_blossom_hanging} — Ceiling-hanging bioluminescent lotus-spore blossom (light 11)</li>
 *   <li>{@code latexcraft:abyssal_sea_fan_tall} — Stackable towering luminous abyssal sea fan (light 10)</li>
 *   <li>{@code latexcraft:crystal_reed_stalk} — Stackable jointed glossy obsidian-crystal marsh reed (light 7)</li>
 *   <li>{@code latexcraft:obsidian_crystal_cluster_tall} — Tall sculpted obsidian &amp; amethyst spire cluster (light 12)</li>
 *   <li>{@code latexcraft:crimson_velvet_cap_fungus} — Twin velvet crimson-scarlet mushroom caps w/ golden gills (light 9)</li>
 * </ol>
 *
 * <p>Strictly standalone and dedicated-server safe (zero client rendering imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap.
 */
public final class ModNatureV8 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // 3 Full seamless rock & brick blocks
    public static final String VELVET_MOSSY_OBSIDIAN_ID = "velvet_mossy_obsidian";
    public static final String ROSE_QUARTZ_VEINED_SLATE_ID = "rose_quartz_veined_slate";
    public static final String AMETHYST_GEODE_BRICKS_ID = "amethyst_geode_bricks";

    // 5 Waterlogged sculpted 3D flora & crystal blocks
    public static final String GLOWING_SPORE_BLOSSOM_HANGING_ID = "glowing_spore_blossom_hanging";
    public static final String ABYSSAL_SEA_FAN_TALL_ID = "abyssal_sea_fan_tall";
    public static final String CRYSTAL_REED_STALK_ID = "crystal_reed_stalk";
    public static final String OBSIDIAN_CRYSTAL_CLUSTER_TALL_ID = "obsidian_crystal_cluster_tall";
    public static final String CRIMSON_VELVET_CAP_FUNGUS_ID = "crimson_velvet_cap_fungus";

    /** Canonical ordered list of all 8 Wave v1.0.66 Nature &amp; Geology block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            VELVET_MOSSY_OBSIDIAN_ID,
            ROSE_QUARTZ_VEINED_SLATE_ID,
            AMETHYST_GEODE_BRICKS_ID,
            GLOWING_SPORE_BLOSSOM_HANGING_ID,
            ABYSSAL_SEA_FAN_TALL_ID,
            CRYSTAL_REED_STALK_ID,
            OBSIDIAN_CRYSTAL_CLUSTER_TALL_ID,
            CRIMSON_VELVET_CAP_FUNGUS_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    public static final List<String> FULL_BLOCK_IDS = List.of(
            VELVET_MOSSY_OBSIDIAN_ID,
            ROSE_QUARTZ_VEINED_SLATE_ID,
            AMETHYST_GEODE_BRICKS_ID
    );

    public static final List<String> WATERLOGGED_NON_FULL_IDS = List.of(
            GLOWING_SPORE_BLOSSOM_HANGING_ID,
            ABYSSAL_SEA_FAN_TALL_ID,
            CRYSTAL_REED_STALK_ID,
            OBSIDIAN_CRYSTAL_CLUSTER_TALL_ID,
            CRIMSON_VELVET_CAP_FUNGUS_ID
    );

    /** Canonical ordered list of all 8 Wave v1.0.66 native inline worldgen feature IDs. */
    public static final List<String> WORLDGEN_FEATURE_IDS = List.of(
            "v66_giant_amethyst_lantern_tree",
            "v66_velvet_willow_archway_grove",
            "v66_obsidian_basalt_ring_caldera",
            "v66_cavern_glowing_spore_canopy",
            "v66_cavern_amethyst_geode_chasm",
            "v66_abyssal_sea_fan_garden",
            "v66_marsh_crystal_reed_banks",
            "v66_highland_eclipse_standing_stones"
    );

    public static final Map<String, Integer> LIGHT_LEVELS = Map.of(
            VELVET_MOSSY_OBSIDIAN_ID, 0,
            ROSE_QUARTZ_VEINED_SLATE_ID, 5,
            AMETHYST_GEODE_BRICKS_ID, 4,
            GLOWING_SPORE_BLOSSOM_HANGING_ID, 11,
            ABYSSAL_SEA_FAN_TALL_ID, 10,
            CRYSTAL_REED_STALK_ID, 7,
            OBSIDIAN_CRYSTAL_CLUSTER_TALL_ID, 12,
            CRIMSON_VELVET_CAP_FUNGUS_ID, 9
    );

    private static final VoxelShape SPORE_BLOSSOM_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 16.0, 13.5);
    private static final VoxelShape SEA_FAN_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.8, 14.0);
    private static final VoxelShape SEA_FAN_CONNECTED_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 16.0, 14.0);
    private static final VoxelShape CRYSTAL_REED_SHAPE = Block.box(3.0, 0.0, 3.0, 13.0, 16.0, 13.0);
    private static final VoxelShape CRYSTAL_CLUSTER_TALL_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.8, 14.0);
    private static final VoxelShape VELVET_FUNGUS_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 13.6, 14.5);

    private static volatile RegisteredNatureV8 registered;

    private ModNatureV8() {}

    /**
     * Registers all 8 Wave v1.0.66 Natural Flora &amp; Rock blocks and matching {@link BlockItem}s
     * into caller-supplied DeferredRegisters.
     */
    public static RegisteredNatureV8 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<Block> velvetMossyObsidian = blocks.registerBlock(
                VELVET_MOSSY_OBSIDIAN_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .strength(4.8F, 18.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );
        DeferredBlock<Block> roseQuartzVeinedSlate = blocks.registerBlock(
                ROSE_QUARTZ_VEINED_SLATE_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .strength(4.4F, 16.0F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> 5)
                        .sound(BlockSoundSets.DEEPSLATE)
        );
        DeferredBlock<Block> amethystGeodeBricks = blocks.registerBlock(
                AMETHYST_GEODE_BRICKS_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .strength(5.0F, 20.0F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> 4)
                        .sound(BlockSoundSets.DEEPSLATE_BRICKS)
        );

        DeferredBlock<WeepingCrystalCurtainBlock> glowingSporeBlossomHanging = blocks.registerBlock(
                GLOWING_SPORE_BLOSSOM_HANGING_ID,
                props -> new WeepingCrystalCurtainBlock(SPORE_BLOSSOM_SHAPE, 0xFF98DC, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.35F)
                        .lightLevel(state -> 11)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.FLOWERING_AZALEA)
        );
        DeferredBlock<AquaticFloraBlock> abyssalSeaFanTall = blocks.registerBlock(
                ABYSSAL_SEA_FAN_TALL_ID,
                props -> new StackedAquaticFloraBlock(SEA_FAN_SHAPE, SEA_FAN_CONNECTED_SHAPE, 0x6AF0FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.4F)
                        .lightLevel(state -> 10)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.CORAL_BLOCK)
        );
        DeferredBlock<AquaticFloraBlock> crystalReedStalk = blocks.registerBlock(
                CRYSTAL_REED_STALK_ID,
                props -> new StackedAquaticFloraBlock(CRYSTAL_REED_SHAPE, 0x98E8FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 7)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WET_GRASS)
        );
        DeferredBlock<GroundFormationBlock> obsidianCrystalClusterTall = blocks.registerBlock(
                OBSIDIAN_CRYSTAL_CLUSTER_TALL_ID,
                props -> new GroundFormationBlock(CRYSTAL_CLUSTER_TALL_SHAPE, 0xD278FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .noOcclusion()
                        .strength(2.6F, 10.0F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> 12)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );
        DeferredBlock<GroundFormationBlock> crimsonVelvetCapFungus = blocks.registerBlock(
                CRIMSON_VELVET_CAP_FUNGUS_ID,
                props -> new GroundFormationBlock(VELVET_FUNGUS_SHAPE, 0xFF6896, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_RED)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 9)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.FUNGUS)
        );

        DeferredItem<BlockItem> velvetMossyObsidianItem = items.registerSimpleBlockItem(velvetMossyObsidian);
        DeferredItem<BlockItem> roseQuartzVeinedSlateItem = items.registerSimpleBlockItem(roseQuartzVeinedSlate);
        DeferredItem<BlockItem> amethystGeodeBricksItem = items.registerSimpleBlockItem(amethystGeodeBricks);
        DeferredItem<BlockItem> glowingSporeBlossomHangingItem = items.registerSimpleBlockItem(glowingSporeBlossomHanging);
        DeferredItem<BlockItem> abyssalSeaFanTallItem = items.registerSimpleBlockItem(abyssalSeaFanTall);
        DeferredItem<BlockItem> crystalReedStalkItem = items.registerSimpleBlockItem(crystalReedStalk);
        DeferredItem<BlockItem> obsidianCrystalClusterTallItem = items.registerSimpleBlockItem(obsidianCrystalClusterTall);
        DeferredItem<BlockItem> crimsonVelvetCapFungusItem = items.registerSimpleBlockItem(crimsonVelvetCapFungus);

        RegisteredNatureV8 result = new RegisteredNatureV8(
                velvetMossyObsidian,
                roseQuartzVeinedSlate,
                amethystGeodeBricks,
                glowingSporeBlossomHanging,
                abyssalSeaFanTall,
                crystalReedStalk,
                obsidianCrystalClusterTall,
                crimsonVelvetCapFungus,
                velvetMossyObsidianItem,
                roseQuartzVeinedSlateItem,
                amethystGeodeBricksItem,
                glowingSporeBlossomHangingItem,
                abyssalSeaFanTallItem,
                crystalReedStalkItem,
                obsidianCrystalClusterTallItem,
                crimsonVelvetCapFungusItem
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered holders, or {@code null} if not yet wired. */
    public static RegisteredNatureV8 getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredNatureV8(
            DeferredBlock<Block> velvetMossyObsidian,
            DeferredBlock<Block> roseQuartzVeinedSlate,
            DeferredBlock<Block> amethystGeodeBricks,
            DeferredBlock<WeepingCrystalCurtainBlock> glowingSporeBlossomHanging,
            DeferredBlock<AquaticFloraBlock> abyssalSeaFanTall,
            DeferredBlock<AquaticFloraBlock> crystalReedStalk,
            DeferredBlock<GroundFormationBlock> obsidianCrystalClusterTall,
            DeferredBlock<GroundFormationBlock> crimsonVelvetCapFungus,
            DeferredItem<BlockItem> velvetMossyObsidianItem,
            DeferredItem<BlockItem> roseQuartzVeinedSlateItem,
            DeferredItem<BlockItem> amethystGeodeBricksItem,
            DeferredItem<BlockItem> glowingSporeBlossomHangingItem,
            DeferredItem<BlockItem> abyssalSeaFanTallItem,
            DeferredItem<BlockItem> crystalReedStalkItem,
            DeferredItem<BlockItem> obsidianCrystalClusterTallItem,
            DeferredItem<BlockItem> crimsonVelvetCapFungusItem
    ) {
        public List<DeferredBlock<? extends Block>> blocks() {
            return List.of(
                    velvetMossyObsidian,
                    roseQuartzVeinedSlate,
                    amethystGeodeBricks,
                    glowingSporeBlossomHanging,
                    abyssalSeaFanTall,
                    crystalReedStalk,
                    obsidianCrystalClusterTall,
                    crimsonVelvetCapFungus
            );
        }

        public List<DeferredItem<BlockItem>> items() {
            return List.of(
                    velvetMossyObsidianItem,
                    roseQuartzVeinedSlateItem,
                    amethystGeodeBricksItem,
                    glowingSporeBlossomHangingItem,
                    abyssalSeaFanTallItem,
                    crystalReedStalkItem,
                    obsidianCrystalClusterTallItem,
                    crimsonVelvetCapFungusItem
            );
        }
    }
}
