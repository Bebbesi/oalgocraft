package com.latexcraft.v2.nature;

import com.latexcraft.v2.flora.ResinLotusBlockItem;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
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
 * Standalone v1.0.61 registry module for 8 new Aquatic &amp; Exotic Latex Dimension Flora/Geology
 * blocks and matching {@link BlockItem}s.
 *
 * <p>All 7 submergible/underwater blocks implement {@code SimpleWaterloggedBlock} so lagoon beds
 * and flooded caverns have zero air pockets; {@code floating_lotus_lantern} floats directly on
 * liquid latex/goo/water via {@link ResinLotusBlockItem}.
 *
 * <p>Kept strictly standalone and common-safe (zero client imports): call
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod initialization.
 */
public final class ModAquaticFloraV3 {

    public static final String GLOWING_LATEX_CORAL_FAN_ID = "glowing_latex_coral_fan";
    public static final String BIOLUMINESCENT_SEA_ANEMONE_ID = "bioluminescent_sea_anemone";
    public static final String WEEPING_CRYSTAL_CURTAIN_ID = "weeping_crystal_curtain";
    public static final String FLOATING_LOTUS_LANTERN_ID = "floating_lotus_lantern";
    public static final String ABYSSAL_KELP_FROND_ID = "abyssal_kelp_frond";
    public static final String PEARLESCENT_SHELL_CLUSTER_ID = "pearlescent_shell_cluster";
    public static final String VOLCANIC_OBSIDIAN_VENT_CAP_ID = "volcanic_obsidian_vent_cap";
    public static final String LUMINOUS_AMBER_STALAGMITE_ID = "luminous_amber_stalagmite";

    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            GLOWING_LATEX_CORAL_FAN_ID,
            BIOLUMINESCENT_SEA_ANEMONE_ID,
            WEEPING_CRYSTAL_CURTAIN_ID,
            FLOATING_LOTUS_LANTERN_ID,
            ABYSSAL_KELP_FROND_ID,
            PEARLESCENT_SHELL_CLUSTER_ID,
            VOLCANIC_OBSIDIAN_VENT_CAP_ID,
            LUMINOUS_AMBER_STALAGMITE_ID
    );

    private static final VoxelShape CORAL_FAN_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 13.5, 15.0);
    private static final VoxelShape ANEMONE_SHAPE = Block.box(3.5, 0.0, 3.5, 12.5, 10.2, 12.5);
    private static final VoxelShape WEEPING_CRYSTAL_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 16.0, 15.0);
    private static final VoxelShape KELP_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 16.0, 14.5);
    private static final VoxelShape SHELL_CLUSTER_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 4.5, 14.5);
    private static final VoxelShape VENT_CAP_SHAPE = Block.box(1.5, 0.0, 1.5, 14.5, 11.2, 14.5);
    private static final VoxelShape AMBER_STALAGMITE_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 15.2, 13.5);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static DeferredBlock<AquaticFloraBlock> GLOWING_LATEX_CORAL_FAN;
    public static DeferredBlock<AquaticFloraBlock> BIOLUMINESCENT_SEA_ANEMONE;
    public static DeferredBlock<WeepingCrystalCurtainBlock> WEEPING_CRYSTAL_CURTAIN;
    public static DeferredBlock<FloatingLotusLanternBlock> FLOATING_LOTUS_LANTERN;
    public static DeferredBlock<AquaticFloraBlock> ABYSSAL_KELP_FROND;
    public static DeferredBlock<AquaticFloraBlock> PEARLESCENT_SHELL_CLUSTER;
    public static DeferredBlock<GroundFormationBlock> VOLCANIC_OBSIDIAN_VENT_CAP;
    public static DeferredBlock<GroundFormationBlock> LUMINOUS_AMBER_STALAGMITE;

    public static DeferredItem<BlockItem> GLOWING_LATEX_CORAL_FAN_ITEM;
    public static DeferredItem<BlockItem> BIOLUMINESCENT_SEA_ANEMONE_ITEM;
    public static DeferredItem<BlockItem> WEEPING_CRYSTAL_CURTAIN_ITEM;
    public static DeferredItem<ResinLotusBlockItem> FLOATING_LOTUS_LANTERN_ITEM;
    public static DeferredItem<BlockItem> ABYSSAL_KELP_FROND_ITEM;
    public static DeferredItem<BlockItem> PEARLESCENT_SHELL_CLUSTER_ITEM;
    public static DeferredItem<BlockItem> VOLCANIC_OBSIDIAN_VENT_CAP_ITEM;
    public static DeferredItem<BlockItem> LUMINOUS_AMBER_STALAGMITE_ITEM;

    private ModAquaticFloraV3() {}

    /**
     * Registers all 8 Aquatic &amp; Exotic Dimension Flora/Geology blocks and matching items onto
     * caller-provided {@link DeferredRegister} instances (idempotent).
     */
    public static void register(DeferredRegister.Blocks blocks, DeferredRegister.Items items) {
        if (!REGISTERED.compareAndSet(false, true)) {
            return;
        }

        GLOWING_LATEX_CORAL_FAN = blocks.registerBlock(
                GLOWING_LATEX_CORAL_FAN_ID,
                props -> new AquaticFloraBlock(CORAL_FAN_SHAPE, false, 0xFF68C4, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 11)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.CORAL_BLOCK)
        );

        BIOLUMINESCENT_SEA_ANEMONE = blocks.registerBlock(
                BIOLUMINESCENT_SEA_ANEMONE_ID,
                props -> new AquaticFloraBlock(ANEMONE_SHAPE, false, 0x62ECFF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.25F)
                        .lightLevel(state -> 12)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WET_SPONGE)
        );

        WEEPING_CRYSTAL_CURTAIN = blocks.registerBlock(
                WEEPING_CRYSTAL_CURTAIN_ID,
                props -> new StackedWeepingCurtainBlock(WEEPING_CRYSTAL_SHAPE, 0xC896FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PURPLE)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.5F)
                        .lightLevel(state -> 10)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
        );

        FLOATING_LOTUS_LANTERN = blocks.registerBlock(
                FLOATING_LOTUS_LANTERN_ID,
                FloatingLotusLanternBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_PINK)
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 14)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.LILY_PAD)
        );

        ABYSSAL_KELP_FROND = blocks.registerBlock(
                ABYSSAL_KELP_FROND_ID,
                props -> new StackedAquaticFloraBlock(KELP_SHAPE, 0x5CE6F5, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .noCollision()
                        .noOcclusion()
                        .instabreak()
                        .lightLevel(state -> 6)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WET_GRASS)
        );

        PEARLESCENT_SHELL_CLUSTER = blocks.registerBlock(
                PEARLESCENT_SHELL_CLUSTER_ID,
                props -> new AquaticFloraBlock(SHELL_CLUSTER_SHAPE, false, 0xF5E0FF, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.QUARTZ)
                        .noOcclusion()
                        .strength(0.8F, 2.5F)
                        .lightLevel(state -> 4)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.CALCITE)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        VOLCANIC_OBSIDIAN_VENT_CAP = blocks.registerBlock(
                VOLCANIC_OBSIDIAN_VENT_CAP_ID,
                props -> new GroundFormationBlock(VENT_CAP_SHAPE, 0xF052B4, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_BLACK)
                        .strength(3.0F, 9.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> 9)
                        .sound(BlockSoundSets.BASALT)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        LUMINOUS_AMBER_STALAGMITE = blocks.registerBlock(
                LUMINOUS_AMBER_STALAGMITE_ID,
                props -> new GroundFormationBlock(AMBER_STALAGMITE_SHAPE, 0xFFBC42, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_ORANGE)
                        .strength(2.4F, 7.0F)
                        .requiresCorrectToolForDrops()
                        .noOcclusion()
                        .lightLevel(state -> 11)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        GLOWING_LATEX_CORAL_FAN_ITEM = items.registerSimpleBlockItem(GLOWING_LATEX_CORAL_FAN);
        BIOLUMINESCENT_SEA_ANEMONE_ITEM = items.registerSimpleBlockItem(BIOLUMINESCENT_SEA_ANEMONE);
        WEEPING_CRYSTAL_CURTAIN_ITEM = items.registerSimpleBlockItem(WEEPING_CRYSTAL_CURTAIN);
        FLOATING_LOTUS_LANTERN_ITEM = items.registerItem(
                FLOATING_LOTUS_LANTERN_ID,
                props -> new ResinLotusBlockItem(FLOATING_LOTUS_LANTERN.get(), props),
                props -> props.useBlockDescriptionPrefix()
        );
        ABYSSAL_KELP_FROND_ITEM = items.registerSimpleBlockItem(ABYSSAL_KELP_FROND);
        PEARLESCENT_SHELL_CLUSTER_ITEM = items.registerSimpleBlockItem(PEARLESCENT_SHELL_CLUSTER);
        VOLCANIC_OBSIDIAN_VENT_CAP_ITEM = items.registerSimpleBlockItem(VOLCANIC_OBSIDIAN_VENT_CAP);
        LUMINOUS_AMBER_STALAGMITE_ITEM = items.registerSimpleBlockItem(LUMINOUS_AMBER_STALAGMITE);
    }
}
