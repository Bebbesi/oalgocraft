package com.latexcraft.v2.nature;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.flora.LatexCanopyLeavesBlock;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.65 (V7) registry for 4 Exotic Flora &amp; Tree Blocks and matching
 * {@link BlockItem}s, paired with 8 signature native MC 26.4 inline worldgen features
 * ({@code v65_*}):
 *
 * <ol>
 *   <li>{@code latexcraft:amethyst_bark_log} — Iridescent amethyst-veined crystal timber log ({@code axis=x|y|z}, light 4)</li>
 *   <li>{@code latexcraft:amethyst_crystal_leaves} — Faceted glowing amethyst crystal canopy foliage (light 6)</li>
 *   <li>{@code latexcraft:glowing_banyan_roots} — Climbable waterloggable glowing hanging banyan roots (light 10)</li>
 *   <li>{@code latexcraft:hydrothermal_vent_chimney} — Waterloggable abyssal hydrothermal vent chimney (light 12)</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client rendering imports): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} or
 * {@link #registerStandalone(IEventBus)} during mod bootstrap without editing shared registry files.
 */
public final class ModTreesV7 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String AMETHYST_BARK_LOG_ID = "amethyst_bark_log";
    public static final String AMETHYST_CRYSTAL_LEAVES_ID = "amethyst_crystal_leaves";
    public static final String GLOWING_BANYAN_ROOTS_ID = "glowing_banyan_roots";
    public static final String HYDROTHERMAL_VENT_CHIMNEY_ID = "hydrothermal_vent_chimney";

    /** Canonical ordered list of all 4 Wave v1.0.65 Exotic Flora &amp; Tree block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            AMETHYST_BARK_LOG_ID,
            AMETHYST_CRYSTAL_LEAVES_ID,
            GLOWING_BANYAN_ROOTS_ID,
            HYDROTHERMAL_VENT_CHIMNEY_ID
    );

    public static final List<String> FULL_BLOCK_IDS = List.of(
            AMETHYST_BARK_LOG_ID
    );

    public static final List<String> WATERLOGGED_NON_FULL_IDS = List.of(
            GLOWING_BANYAN_ROOTS_ID,
            HYDROTHERMAL_VENT_CHIMNEY_ID
    );

    /** Canonical ordered list of all 8 Wave v1.0.65 signature MC 26.4 worldgen feature IDs. */
    public static final List<String> WORLDGEN_FEATURE_IDS = List.of(
            "v65_imperial_obsidian_banyan_tree",
            "v65_crystalline_prism_sequoia",
            "v65_crimson_bonsai_arch_grove",
            "v65_floating_amethyst_monolith",
            "v65_cavern_bioluminescent_bridge",
            "v65_cavern_liquid_goo_waterfall",
            "v65_cavern_giant_crystal_cluster_arch",
            "v65_abyssal_hydrothermal_chimney_reef"
    );

    public static final Map<String, Integer> LIGHT_LEVELS = Map.of(
            AMETHYST_BARK_LOG_ID, 4,
            AMETHYST_CRYSTAL_LEAVES_ID, 6,
            GLOWING_BANYAN_ROOTS_ID, 10,
            HYDROTHERMAL_VENT_CHIMNEY_ID, 12
    );

    private static volatile RegisteredTreesV7 registered;

    private ModTreesV7() {}

    /**
     * Registers all 4 Wave v1.0.65 Exotic Flora &amp; Tree blocks and matching {@link BlockItem}s
     * into caller-supplied DeferredRegisters.
     */
    public static RegisteredTreesV7 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<RotatedPillarBlock> amethystBarkLog = blocks.registerBlock(
                AMETHYST_BARK_LOG_ID,
                RotatedPillarBlock::new,
                props -> props
                        .mapColor(MapColor.COLOR_PURPLE)
                        .strength(3.2F, 8.0F)
                        .lightLevel(state -> 4)
                        .sound(BlockSoundSets.WOOD)
        );

        DeferredBlock<LatexCanopyLeavesBlock> amethystCrystalLeaves = blocks.registerBlock(
                AMETHYST_CRYSTAL_LEAVES_ID,
                props -> new LatexCanopyLeavesBlock(0xD278FF, 0.62F, 14, props),
                props -> props
                        .mapColor(MapColor.COLOR_MAGENTA)
                        .strength(0.35F)
                        .randomTicks()
                        .lightLevel(state -> 6)
                        .sound(BlockSoundSets.AMETHYST_CLUSTER)
                        .noOcclusion()
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
                        .pushReaction(PushReaction.POPPED)
        );

        DeferredBlock<GlowingBanyanRootsBlock> glowingBanyanRoots = blocks.registerBlock(
                GLOWING_BANYAN_ROOTS_ID,
                GlowingBanyanRootsBlock::new,
                props -> props
                        .mapColor(MapColor.COLOR_PINK)
                        .noCollision()
                        .noOcclusion()
                        .strength(0.45F)
                        .lightLevel(state -> 10)
                        .pushReaction(PushReaction.POPPED)
                        .sound(BlockSoundSets.WEEPING_VINES)
        );

        DeferredBlock<HydrothermalVentChimneyBlock> hydrothermalVentChimney = blocks.registerBlock(
                HYDROTHERMAL_VENT_CHIMNEY_ID,
                HydrothermalVentChimneyBlock::new,
                props -> props
                        .mapColor(MapColor.COLOR_BLACK)
                        .noOcclusion()
                        .strength(3.6F, 14.0F)
                        .requiresCorrectToolForDrops()
                        .lightLevel(state -> 12)
                        .sound(BlockSoundSets.BASALT)
                        .isRedstoneConductor((s, l, p) -> false)
                        .isSuffocating((s, l, p) -> false)
                        .isViewBlocking((s, l, p, a) -> false)
        );

        DeferredItem<BlockItem> amethystBarkLogItem = items.registerSimpleBlockItem(amethystBarkLog);
        DeferredItem<BlockItem> amethystCrystalLeavesItem = items.registerSimpleBlockItem(amethystCrystalLeaves);
        DeferredItem<BlockItem> glowingBanyanRootsItem = items.registerSimpleBlockItem(glowingBanyanRoots);
        DeferredItem<BlockItem> hydrothermalVentChimneyItem = items.registerSimpleBlockItem(hydrothermalVentChimney);

        RegisteredTreesV7 result = new RegisteredTreesV7(
                amethystBarkLog,
                amethystCrystalLeaves,
                glowingBanyanRoots,
                hydrothermalVentChimney,
                amethystBarkLogItem,
                amethystCrystalLeavesItem,
                glowingBanyanRootsItem,
                hydrothermalVentChimneyItem
        );
        registered = result;
        return result;
    }

    /** Convenience one-call standalone registration onto {@code modEventBus}. */
    public static RegisteredTreesV7 registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredTreesV7 result = register(blocks, items);
        blocks.register(modEventBus);
        items.register(modEventBus);
        return result;
    }

    /** Returns the most recently registered holders, or {@code null} if not yet wired. */
    public static RegisteredTreesV7 getRegistered() {
        return registered;
    }

    public record RegisteredTreesV7(
            DeferredBlock<RotatedPillarBlock> amethystBarkLog,
            DeferredBlock<LatexCanopyLeavesBlock> amethystCrystalLeaves,
            DeferredBlock<GlowingBanyanRootsBlock> glowingBanyanRoots,
            DeferredBlock<HydrothermalVentChimneyBlock> hydrothermalVentChimney,
            DeferredItem<BlockItem> amethystBarkLogItem,
            DeferredItem<BlockItem> amethystCrystalLeavesItem,
            DeferredItem<BlockItem> glowingBanyanRootsItem,
            DeferredItem<BlockItem> hydrothermalVentChimneyItem
    ) {
        public List<DeferredBlock<? extends Block>> blocks() {
            return List.of(
                    amethystBarkLog,
                    amethystCrystalLeaves,
                    glowingBanyanRoots,
                    hydrothermalVentChimney
            );
        }

        public List<DeferredItem<BlockItem>> items() {
            return List.of(
                    amethystBarkLogItem,
                    amethystCrystalLeavesItem,
                    glowingBanyanRootsItem,
                    hydrothermalVentChimneyItem
            );
        }
    }
}
