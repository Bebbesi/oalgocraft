package com.latexcraft.v2;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Dedicated 2nd CreativeModeTab ({@code latexcraft:expansion}) for all LatexCraft v2.0 content.
 *
 * <p>Do NOT register directly from v1 {@code ModRegistries}; {@code w5-int-registries} wires
 * {@link #register(IEventBus)} into mod startup once all v2 feature modules land.
 */
public final class ModCreativeTabV2 {
    public static final DeferredRegister<CreativeModeTab> CREATIVE_TABS =
            DeferredRegister.create(Registries.CREATIVE_MODE_TAB, ModIdsV2.MOD_ID);

    /** Curated row order for all v2 items and placeable blocks. */
    public static final List<String> CURATED_V2_ITEM_ORDER = List.of(
            // Row 1: Guidebook, Apparatus & Cylindrical Tanks
            ModIdsV2.LATEX_CODEX,
            ModIdsV2.LATEX_VACBED,
            ModIdsV2.LATEX_TANK_SMALL,
            ModIdsV2.LATEX_TANK_MEDIUM,
            ModIdsV2.LATEX_TANK_LARGE,
            ModIdsV2.LATEX_TANK_GIANT,
            ModIdsV2.ST_ANDREWS_CROSS,
            ModIdsV2.PET_BOWL,
            ModIdsV2.LATEX_SHOWER,
            ModIdsV2.LEVIATHAN_ALTAR,

            // Row 2: Tools, Restraints, Fluids & Progression
            ModIdsV2.RUBBER_ROPE_LAUNCHER,
            ModIdsV2.CHAIN_BOLAS,
            ModIdsV2.CULT_GOO_GLAIVE,
            ModIdsV2.BLACK_LIQUID_LATEX_BUCKET,
            ModIdsV2.WHITE_LIQUID_LATEX_BUCKET,
            ModIdsV2.LIQUID_GOO_BUCKET,
            ModIdsV2.LATEX_TREE_SEEDS,
            ModIdsV2.PROCESSED_LATEX_ORB,
            ModIdsV2.RUBBER_CAGE,
            ModIdsV2.RUBBER_STAKE,

            // Row 3: Containment & Prison Architecture
            ModIdsV2.PADDED_CELL_WALL,
            ModIdsV2.PADDED_CELL_FLOOR,
            ModIdsV2.PADDED_CELL_DOOR,
            ModIdsV2.LATEX_PRISON_BARS,
            ModIdsV2.RUBBER_PRISON_BARS,
            ModIdsV2.STEEL_PRISON_BARS,
            ModIdsV2.REINFORCED_PRISON_WALL,
            ModIdsV2.REINFORCED_PRISON_DOOR,
            ModIdsV2.CONTAINMENT_GLASS,

            // Row 4: Industrial & Portal Blocks
            ModIdsV2.INDUSTRIAL_STEEL_PILLAR,
            ModIdsV2.INDUSTRIAL_CATWALK,
            ModIdsV2.CAUTION_TRIM_BLOCK,
            ModIdsV2.DRAIN_GRATE,
            ModIdsV2.CELL_LIGHT_STRIP,
            ModIdsV2.VULCANIZED_PORTAL_FRAME,
            ModIdsV2.CONTAINMENT_SPIRE_CAP,
            ModIdsV2.OBSIDIAN_LATEX_CRYSTAL,

            // Row 5: Latex Tree, Dimension Terrain & Flora
            ModIdsV2.LATEX_TREE_LOG,
            ModIdsV2.LATEX_TREE_LEAVES,
            ModIdsV2.LATEX_TREE_SAPLING,
            ModIdsV2.LATEX_TREE_FRUIT_BLOCK,
            ModIdsV2.DIM_RUBBER_GRASS,
            ModIdsV2.LATEX_BASIN_MUD,
            ModIdsV2.VULCANIZED_COBBLE,
            ModIdsV2.RUBBER_WASTE_ROCK,
            ModIdsV2.CITADEL_SLATE_BLOCK,
            ModIdsV2.GOO_REED,
            ModIdsV2.LATEX_BULB_PLANT,
            ModIdsV2.RUBBER_FERN,
            ModIdsV2.BLACK_LATEX_MUSHROOM,

            // Row 6: Spawn Eggs
            ModIdsV2.GOO_SLIME_STALKER_SPAWN_EGG,
            ModIdsV2.LATEX_DRONE_SPAWN_EGG,
            ModIdsV2.LATEX_CULTIST_SPAWN_EGG,
            ModIdsV2.LATEX_LEVIATHAN_SPAWN_EGG
    );

    public static final DeferredHolder<CreativeModeTab, CreativeModeTab> EXPANSION_TAB =
            CREATIVE_TABS.register(
                    ModIdsV2.CREATIVE_TAB_EXPANSION,
                    () -> CreativeModeTab.builder()
                            .title(Component.translatable(
                                    "itemGroup." + ModIdsV2.MOD_ID + "." + ModIdsV2.CREATIVE_TAB_EXPANSION))
                            .icon(ModCreativeTabV2::resolveIcon)
                            .displayItems(ModCreativeTabV2::populateDisplayItems)
                            .build()
            );

    private ModCreativeTabV2() {}

    /**
     * Pure-Java ordering resolver for JUnit and display population: emits curated v2 paths first,
     * then appends any remaining v2 paths with zero duplicates.
     */
    public static List<String> resolveOrderedV2ItemPaths(Collection<String> availablePaths) {
        if (availablePaths == null || availablePaths.isEmpty()) {
            return List.of();
        }
        Set<String> available = new LinkedHashSet<>(availablePaths);
        List<String> ordered = new ArrayList<>(available.size());
        Set<String> emitted = new HashSet<>(available.size());

        for (String curated : CURATED_V2_ITEM_ORDER) {
            if (available.contains(curated) && emitted.add(curated)) {
                ordered.add(curated);
            }
        }
        for (String fallback : available) {
            if (fallback != null && emitted.add(fallback)) {
                ordered.add(fallback);
            }
        }
        return List.copyOf(ordered);
    }

    private static void populateDisplayItems(
            CreativeModeTab.ItemDisplayParameters parameters,
            CreativeModeTab.Output output
    ) {
        // Intentionally empty: all 54 v2.0 items/blocks (including The Latex Codex) are unified
        // directly into ModCreativeTab.MAIN_TAB ("LatexCraft") so players see all v1 + v2 content
        // in one tab without hunting for a second Expansion tab. Keeping EXPANSION_TAB registered
        // preserves 100% registry parity while vanilla CreativeModeTab.shouldDisplay() hides it.
    }

    private static ItemStack resolveIcon() {
        Item icon = BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(ModIdsV2.LATEX_VACBED))
                .or(() -> BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(ModIdsV2.PROCESSED_LATEX_ORB)))
                .orElse(Items.SLIME_BALL);
        return new ItemStack(icon);
    }

    /** Attaches the v2 creative tab register to the mod event bus (wired by w5-int-registries). */
    public static void register(IEventBus modEventBus) {
        CREATIVE_TABS.register(modEventBus);
    }

    /** Ensures static tab registration executes during mod init. */
    public static void init() {}
}
