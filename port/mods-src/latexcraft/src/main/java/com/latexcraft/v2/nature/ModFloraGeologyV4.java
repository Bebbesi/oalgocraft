package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.ResinLotusBlockItem;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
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
 * Standalone v1.0.62 Track L registry module for 8 handcrafted Latex Dimension Flora &amp; Geology
 * blocks and matching {@link BlockItem}s.
 *
 * <p>All 6 non-full blocks implement {@code SimpleWaterloggedBlock} so underwater and shoreline
 * placements have zero air pockets. Kept strictly common-safe (zero client imports): call
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod initialization.
 */
public final class ModFloraGeologyV4 {

    public static final String IRIDESCENT_OBSIDIAN_PILLAR_ID = "iridescent_obsidian_pillar";
    public static final String CRACKED_ROSE_QUARTZ_BASALT_ID = "cracked_rose_quartz_basalt";
    public static final String LUMINOUS_CRYSTAL_LANTERN_POST_ID = "luminous_crystal_lantern_post";
    public static final String VELVET_MOSS_CARPET_ID = "velvet_moss_carpet";
    public static final String CRIMSON_HANGING_LANTERN_VINE_ID = "crimson_hanging_lantern_vine";
    public static final String BIOLUMINESCENT_LILY_PAD_ID = "bioluminescent_lily_pad";
    public static final String GLOWING_RESIN_GEODE_BUD_ID = "glowing_resin_geode_bud";
    public static final String OBSIDIAN_CRYSTAL_STEP_STONE_ID = "obsidian_crystal_step_stone";

    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            IRIDESCENT_OBSIDIAN_PILLAR_ID,
            CRACKED_ROSE_QUARTZ_BASALT_ID,
            LUMINOUS_CRYSTAL_LANTERN_POST_ID,
            VELVET_MOSS_CARPET_ID,
            CRIMSON_HANGING_LANTERN_VINE_ID,
            BIOLUMINESCENT_LILY_PAD_ID,
            GLOWING_RESIN_GEODE_BUD_ID,
            OBSIDIAN_CRYSTAL_STEP_STONE_ID
    );

    public static final List<String> SOLID_FULL_BLOCK_IDS = List.of(
            IRIDESCENT_OBSIDIAN_PILLAR_ID,
            CRACKED_ROSE_QUARTZ_BASALT_ID
    );

    public static final List<String> WATERLOGGABLE_NON_FULL_IDS = List.of(
            LUMINOUS_CRYSTAL_LANTERN_POST_ID,
            VELVET_MOSS_CARPET_ID,
            CRIMSON_HANGING_LANTERN_VINE_ID,
            BIOLUMINESCENT_LILY_PAD_ID,
            GLOWING_RESIN_GEODE_BUD_ID,
            OBSIDIAN_CRYSTAL_STEP_STONE_ID
    );

    private static final VoxelShape LANTERN_POST_SHAPE = Block.box(4.0, 0.0, 4.0, 12.0, 16.0, 12.0);
    private static final VoxelShape MOSS_CARPET_SHAPE = Block.box(0.0, 0.0, 0.0, 16.0, 1.8, 16.0);
    private static final VoxelShape LANTERN_VINE_SHAPE = Block.box(4.0, 0.0, 4.0, 12.0, 16.0, 12.0);
    private static final VoxelShape GEODE_BUD_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 12.8, 13.5);
    private static final VoxelShape STEP_STONE_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 2.4, 14.5);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static DeferredBlock<RotatedPillarBlock> IRIDESCENT_OBSIDIAN_PILLAR;
    public static DeferredBlock<Block> CRACKED_ROSE_QUARTZ_BASALT;
    public static DeferredBlock<GroundFormationBlock> LUMINOUS_CRYSTAL_LANTERN_POST;
    public static DeferredBlock<GroundFormationBlock> VELVET_MOSS_CARPET;
    public static DeferredBlock<WeepingCrystalCurtainBlock> CRIMSON_HANGING_LANTERN_VINE;
    public static DeferredBlock<BioluminescentLilyPadBlock> BIOLUMINESCENT_LILY_PAD;
    public static DeferredBlock<GroundFormationBlock> GLOWING_RESIN_GEODE_BUD;
    public static DeferredBlock<GroundFormationBlock> OBSIDIAN_CRYSTAL_STEP_STONE;

    public static DeferredItem<BlockItem> IRIDESCENT_OBSIDIAN_PILLAR_ITEM;
    public static DeferredItem<BlockItem> CRACKED_ROSE_QUARTZ_BASALT_ITEM;
    public static DeferredItem<BlockItem> LUMINOUS_CRYSTAL_LANTERN_POST_ITEM;
    public static DeferredItem<BlockItem> VELVET_MOSS_CARPET_ITEM;
    public static DeferredItem<BlockItem> CRIMSON_HANGING_LANTERN_VINE_ITEM;
    public static DeferredItem<ResinLotusBlockItem> BIOLUMINESCENT_LILY_PAD_ITEM;
    public static DeferredItem<BlockItem> GLOWING_RESIN_GEODE_BUD_ITEM;
    public static DeferredItem<BlockItem> OBSIDIAN_CRYSTAL_STEP_STONE_ITEM;

    private ModFloraGeologyV4() {}

    /**
     * Idempotently registers all 8 Flora &amp; Geology v4 blocks and matching items onto
     * caller-provided {@link DeferredRegister} instances.
     */
    public static void register(DeferredRegister.Blocks blocks, DeferredRegister.Items items) {
        if (!REGISTERED.compareAndSet(false, true)) {
            return;
        }

        IRIDESCENT_OBSIDIAN_PILLAR = blocks.registerBlock(
                IRIDESCENT_OBSIDIAN_PILLAR_ID,
                RotatedPillarBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(4.5F, 12.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.BASALT)
        );

        CRACKED_ROSE_QUARTZ_BASALT = blocks.registerBlock(
                CRACKED_ROSE_QUARTZ_BASALT_ID,
                Block::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .strength(3.4F, 9.5F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> 6)
                        .sound(BlockSoundSets.BASALT)
        );

        LUMINOUS_CRYSTAL_LANTERN_POST = blocks.registerBlock(
                LUMINOUS_CRYSTAL_LANTERN_POST_ID,
                props -> new GroundFormationBlock(LANTERN_POST_SHAPE, 0x72F0FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.METAL)
                        .strength(3.0F, 8.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> 15)
                        .sound(BlockSoundSets.LANTERN)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        VELVET_MOSS_CARPET = blocks.registerBlock(
                VELVET_MOSS_CARPET_ID,
                props -> new GroundFormationBlock(MOSS_CARPET_SHAPE, 0xDF68D8, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 3)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.MOSS_CARPET)
        );

        CRIMSON_HANGING_LANTERN_VINE = blocks.registerBlock(
                CRIMSON_HANGING_LANTERN_VINE_ID,
                props -> new WeepingCrystalCurtainBlock(LANTERN_VINE_SHAPE, 0xFF6B8A, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.CRIMSON_NYLIUM)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.35F)
                        .lightLevel(state -> 11)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WEEPING_VINES)
        );

        BIOLUMINESCENT_LILY_PAD = blocks.registerBlock(
                BIOLUMINESCENT_LILY_PAD_ID,
                BioluminescentLilyPadBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 8)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.LILY_PAD)
        );

        GLOWING_RESIN_GEODE_BUD = blocks.registerBlock(
                GLOWING_RESIN_GEODE_BUD_ID,
                props -> new GroundFormationBlock(GEODE_BUD_SHAPE, 0xFFAE52, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_ORANGE)
                        .strength(2.2F, 6.5F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> 10)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        OBSIDIAN_CRYSTAL_STEP_STONE = blocks.registerBlock(
                OBSIDIAN_CRYSTAL_STEP_STONE_ID,
                props -> new GroundFormationBlock(STEP_STONE_SHAPE, 0xB892FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(2.6F, 8.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> 4)
                        .sound(BlockSoundSets.DEEPSLATE_TILES)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        IRIDESCENT_OBSIDIAN_PILLAR_ITEM = items.registerSimpleBlockItem(IRIDESCENT_OBSIDIAN_PILLAR);
        CRACKED_ROSE_QUARTZ_BASALT_ITEM = items.registerSimpleBlockItem(CRACKED_ROSE_QUARTZ_BASALT);
        LUMINOUS_CRYSTAL_LANTERN_POST_ITEM = items.registerSimpleBlockItem(LUMINOUS_CRYSTAL_LANTERN_POST);
        VELVET_MOSS_CARPET_ITEM = items.registerSimpleBlockItem(VELVET_MOSS_CARPET);
        CRIMSON_HANGING_LANTERN_VINE_ITEM = items.registerSimpleBlockItem(CRIMSON_HANGING_LANTERN_VINE);
        BIOLUMINESCENT_LILY_PAD_ITEM = items.registerItem(
                BIOLUMINESCENT_LILY_PAD_ID,
                props -> new ResinLotusBlockItem(BIOLUMINESCENT_LILY_PAD.get(), props),
                props -> props.useBlockDescriptionPrefix()
        );
        GLOWING_RESIN_GEODE_BUD_ITEM = items.registerSimpleBlockItem(GLOWING_RESIN_GEODE_BUD);
        OBSIDIAN_CRYSTAL_STEP_STONE_ITEM = items.registerSimpleBlockItem(OBSIDIAN_CRYSTAL_STEP_STONE);
    }
}
