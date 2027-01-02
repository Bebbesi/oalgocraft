package com.latexcraft;

import com.latexcraft.v2.ModCreativeTabV2;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v3.ModV3CreativeEntries;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Curated creative mode tab displaying all {@link ModRegistries#ITEMS} entries in intuitive
 * category rows with automatic fallback appending for any unlisted items (zero duplicates, 100%
 * item coverage).
 */
public final class ModCreativeTab {
    /**
     * Canonical curated display order across 7 thematic rows (50 items total):
     * <ol>
     *   <li>Machines &amp; Fluids (5)</li>
     *   <li>Core Ingredients (8)</li>
     *   <li>Latex Wearables &amp; Masks (8)</li>
     *   <li>Rubber-Steel Armor &amp; Collar/Leash (7)</li>
     *   <li>Weapons (5)</li>
     *   <li>Glossy Latex Blocks (9)</li>
     *   <li>Industrial &amp; Traps (8)</li>
     * </ol>
     */
    public static final List<String> CURATED_ITEM_ORDER = List.of(
            // Row 1: Machines & Fluids
            ModIds.LATEX_TAP,
            ModIds.LATEX_VAT,
            ModIds.VULCANIZER,
            ModIds.LIQUID_LATEX_BUCKET,
            ModIds.RAW_LATEX_BOTTLE,

            // Row 2: Core Ingredients
            ModIds.LATEX_SHEET,
            ModIds.VULCANIZED_RUBBER,
            ModIds.RUBBER_STEEL_INGOT,
            ModIds.RUBBER_STEEL_NUGGET,
            ModIds.LATEX_GOO_BALL,
            ModIds.FILTER_CARTRIDGE,
            ModIds.STEEL_RING,
            ModIds.LATEX_STRAP,

            // Row 3: Latex Wearables & Masks
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,

            // Row 4: Rubber-Steel Armor & Collar/Leash
            ModIds.RUBBER_STEEL_HELMET,
            ModIds.RUBBER_STEEL_CHESTPLATE,
            ModIds.RUBBER_STEEL_LEGGINGS,
            ModIds.RUBBER_STEEL_BOOTS,
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR,
            ModIds.LATEX_LEASH,

            // Row 5: Weapons
            ModIds.RUBBER_STEEL_BATON,
            ModIds.RUBBER_STEEL_MAUL,
            ModIds.LATEX_WHIP,
            ModIds.RUBBER_STEEL_BLADE,
            ModIds.GOO_SPRAYER,

            // Row 6: Glossy Latex Blocks
            ModIds.BLACK_LATEX_BLOCK,
            ModIds.CRIMSON_LATEX_BLOCK,
            ModIds.PINK_LATEX_BLOCK,
            ModIds.CYAN_LATEX_BLOCK,
            ModIds.WHITE_LATEX_BLOCK,
            ModIds.SMOKED_LATEX_BLOCK,
            ModIds.LATEX_PANEL,
            ModIds.LATEX_TILES,
            ModIds.PADDED_LATEX_BLOCK,

            // Row 7: Industrial & Traps
            ModIds.RUBBER_BLOCK,
            ModIds.RUBBER_STEEL_BLOCK,
            ModIds.RUBBER_STEEL_GRATE,
            ModIds.HAZARD_RUBBER_BLOCK,
            ModIds.LATEX_GOO_TRAP,
            ModIds.PRESSURE_GOO_MINE,
            ModIds.SOLID_GOO_BLOCK,
            ModIds.TETHER_POST
    );

    public static final DeferredHolder<CreativeModeTab, CreativeModeTab> MAIN_TAB =
            ModRegistries.CREATIVE_TABS.register(
                    ModIds.CREATIVE_TAB_MAIN,
                    () -> CreativeModeTab.builder()
                            .title(Component.translatable("itemGroup." + ModIds.MOD_ID + "." + ModIds.CREATIVE_TAB_MAIN))
                            .icon(ModCreativeTab::resolveIcon)
                            .displayItems(ModCreativeTab::populateDisplayItems)
                            .build()
            );

    private ModCreativeTab() {}

    /**
     * Pure-Java ordering resolver used by {@link #populateDisplayItems} and JUnit verification:
     * emits every registered path present in {@link #CURATED_ITEM_ORDER} first (in curated row
     * order) and appends any additional registered paths automatically with zero duplicates.
     */
    public static List<String> resolveOrderedItemPaths(Collection<String> registeredPaths) {
        if (registeredPaths == null || registeredPaths.isEmpty()) {
            return List.of();
        }
        Set<String> available = new LinkedHashSet<>(registeredPaths);
        List<String> ordered = new ArrayList<>(available.size());
        Set<String> emitted = new HashSet<>(available.size());

        for (String curated : CURATED_ITEM_ORDER) {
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

    /**
     * Pure-Java unified ordering resolver used by {@link #populateDisplayItems} and JUnit
     * verification: emits all v1 paths in {@link #CURATED_ITEM_ORDER} (plus any v1 fallback)
     * followed immediately by all v2.0 expansion paths in {@link ModCreativeTabV2}'s curated order,
     * with zero duplicates.
     */
    public static List<String> resolveUnifiedItemPaths(
            Collection<String> v1RegisteredPaths,
            Collection<String> v2AvailablePaths
    ) {
        List<String> v1Ordered = resolveOrderedItemPaths(v1RegisteredPaths);
        List<String> v2Ordered = ModCreativeTabV2.resolveOrderedV2ItemPaths(v2AvailablePaths);
        List<String> unified = new ArrayList<>(v1Ordered.size() + v2Ordered.size());
        Set<String> emitted = new HashSet<>(v1Ordered.size() + v2Ordered.size());
        for (String path : v1Ordered) {
            if (emitted.add(path)) {
                unified.add(path);
            }
        }
        for (String path : v2Ordered) {
            if (emitted.add(path)) {
                unified.add(path);
            }
        }
        return List.copyOf(unified);
    }

    /**
     * Pure-Java unified ordering resolver extending {@link #resolveUnifiedItemPaths(Collection, Collection)}
     * with LatexCraft V3 creative-tab entries in {@link ModV3CreativeEntries}'s curated category order,
     * with zero duplicates.
     */
    public static List<String> resolveUnifiedItemPaths(
            Collection<String> v1RegisteredPaths,
            Collection<String> v2AvailablePaths,
            Collection<String> v3AvailablePaths
    ) {
        List<String> v1v2 = resolveUnifiedItemPaths(v1RegisteredPaths, v2AvailablePaths);
        List<String> v3Ordered = ModV3CreativeEntries.resolveOrderedV3ItemPaths(v3AvailablePaths);
        List<String> unified = new ArrayList<>(v1v2.size() + v3Ordered.size());
        Set<String> emitted = new HashSet<>(v1v2.size() + v3Ordered.size());
        for (String path : v1v2) {
            if (emitted.add(path)) {
                unified.add(path);
            }
        }
        for (String path : v3Ordered) {
            if (emitted.add(path)) {
                unified.add(path);
            }
        }
        return List.copyOf(unified);
    }

    private static void populateDisplayItems(
            CreativeModeTab.ItemDisplayParameters parameters,
            CreativeModeTab.Output output
    ) {
        Map<String, Item> registeredByPath = new LinkedHashMap<>();
        for (DeferredHolder<Item, ? extends Item> entry : ModRegistries.ITEMS.getEntries()) {
            Item item = entry.get();
            if (item != Items.AIR) {
                registeredByPath.put(entry.getId().getPath(), item);
            }
        }

        Set<Item> emittedItems = new HashSet<>(
                registeredByPath.size()
                        + ModIdsV2.ALL_V2_ITEM_IDS.size()
                        + ModV3CreativeEntries.CURATED_V3_ITEM_IDS.size()
        );
        for (String path : resolveOrderedItemPaths(registeredByPath.keySet())) {
            Item item = registeredByPath.get(path);
            if (item != null && emittedItems.add(item)) {
                output.accept(item);
            }
        }
        for (String path : ModCreativeTabV2.resolveOrderedV2ItemPaths(ModIdsV2.ALL_V2_ITEM_IDS)) {
            BuiltInRegistries.ITEM.getOptional(ModIdsV2.id(path)).ifPresent(item -> {
                if (item != Items.AIR && emittedItems.add(item)) {
                    output.accept(item);
                }
            });
        }
        for (String path : ModV3CreativeEntries.CURATED_V3_ITEM_IDS) {
            BuiltInRegistries.ITEM.getOptional(ModIds.id(path)).ifPresent(item -> {
                if (item != Items.AIR && emittedItems.add(item)) {
                    output.accept(item);
                }
            });
        }
    }

    private static ItemStack resolveIcon() {
        Item icon = BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.GAS_MASK))
                .or(() -> BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.LATEX_SHEET)))
                .orElse(Items.SLIME_BALL);
        return new ItemStack(icon);
    }

    /** Ensures static creative tab registration executes during mod init. */
    public static void init() {}
}
