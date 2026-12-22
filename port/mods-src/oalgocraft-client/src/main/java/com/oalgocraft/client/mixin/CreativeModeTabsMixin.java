package com.oalgocraft.client.mixin;

import com.oalgocraft.client.creative.CreateUnifiedTabRegistry;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackLinkedSet;
import net.neoforged.neoforge.common.CreativeModeTabRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Consolidates addon Creative Mode tabs into their canonical family tabs:
 * <ul>
 *   <li>Farmer's Delight addons (including {@code FarmersDelight-Suite} sub-mods
 *       and {@code sliceanddice}) into {@code farmersdelight:farmersdelight}.</li>
 *   <li>Create &amp; Create addons (including {@code Create-Suite} sub-mods,
 *       {@code sliceanddice}, {@code createstockbridge},
 *       {@code schematicenergistics}, {@code smart_bounds}, and {@code ponder})
 *       into {@code create:base}, with left-edge filter sub-tabs.</li>
 *   <li>Immersive Engineering &amp; IE addons (including
 *       {@code ImmersiveEngineering-Suite} sub-mods such as Immersive Geology,
 *       Petroleum, Technology, Posts, Convergence, More Immersive Wires,
 *       Engineered Schematics, etc.) into {@code immersiveengineering:main},
 *       with left-edge filter sub-tabs.</li>
 *   <li>Applied Energistics 2 &amp; ALL AE2 addons (including
 *       {@code ae2:facades} and every {@code AE2-Suite} / bridge addon) into
 *       {@code ae2:main}, with left-edge filter sub-tabs.</li>
 *   <li>Industrial Foregoing &amp; any IF addons (folding all module tabs such
 *       as {@code ag_hus}, {@code transport}, {@code resource_production},
 *       {@code generator}, {@code misc}, and {@code tool}) into
 *       {@code industrialforegoing:core}, with left-edge filter sub-tabs.</li>
 * </ul>
 *
 * <p>Clearing the merged addon tabs causes {@link CreativeModeTab#shouldDisplay()}
 * to return {@code false} for them automatically, hiding duplicate tab clutter
 * while keeping every deduplicated item present in the unified master tab,
 * Creative Search, and JEI.
 */
@Mixin(CreativeModeTabs.class)
public abstract class CreativeModeTabsMixin {
    @Unique
    private static final Logger OALGOCRAFT$LOGGER = LoggerFactory.getLogger("oalgocraft_client");

    @Unique
    private static final Identifier OALGOCRAFT$FARMERS_DELIGHT_TAB =
            Identifier.fromNamespaceAndPath("farmersdelight", "farmersdelight");

    @Unique
    private static final Set<String> OALGOCRAFT$DELIGHT_ADDON_NAMESPACES = Set.of(
            "delightlib",
            "aquaculturedelight",
            "barbequesdelight",
            "brewinandchewin",
            "casualness_delight",
            "chefsdelight",
            "corn_delight",
            "cratedelight",
            "cuisinedelight",
            "culturaldelights",
            "delightful",
            "dungeonsdelight",
            "endersdelight",
            "ends_delight",
            "expandeddelight",
            "farmersrespite",
            "fruitsdelight",
            "minersdelight",
            "moredelight",
            "mynethersdelight",
            "oceansdelight",
            "rusticdelight",
            "sliceanddice",
            "storagedelight",
            "ubesdelight",
            "veggiesdelight"
    );

    @Inject(method = "buildAllTabContents", at = @At("TAIL"))
    private static void oalgocraft$consolidateAddonTabs(
            CreativeModeTab.ItemDisplayParameters parameters,
            CallbackInfo ci) {
        List<CreativeModeTab> orderedTabs = oalgocraft$collectOrderedTabs();
        // Snapshot original tab contents before any group clears folded tabs so
        // cross-family bridge addons (e.g. sliceanddice, createstockbridge,
        // schematicenergistics, immeng) populate every family cleanly.
        Map<CreativeModeTab, List<ItemStack>> displaySnapshots = new IdentityHashMap<>();
        Map<CreativeModeTab, List<ItemStack>> searchSnapshots = new IdentityHashMap<>();
        for (CreativeModeTab tab : orderedTabs) {
            if (tab == null || tab.getType() != CreativeModeTab.Type.CATEGORY) {
                continue;
            }
            oalgocraft$snapshotTab(tab, displaySnapshots, searchSnapshots);
        }

        Set<CreativeModeTab> tabsToClear = Collections.newSetFromMap(new IdentityHashMap<>());
        oalgocraft$consolidateFarmersDelightTabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);
        oalgocraft$consolidateCreateTabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);
        oalgocraft$consolidateImmersiveTabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);
        oalgocraft$consolidateAe2Tabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);
        oalgocraft$consolidateIndustrialForegoingTabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);

        CreateUnifiedTabRegistry.setHiddenTabs(tabsToClear);
        for (CreativeModeTab addonTab : tabsToClear) {
            Identifier tabId = CreativeModeTabRegistry.getName(addonTab);
            // Keep ae2:facades display items intact because AE2's JEIPlugin reads
            // FacadeCreativeTab.getDisplayItems() to hide facades in JEI; CreativeModeTabMixin
            // hides the tab cleanly via shouldDisplay() -> false.
            if (CreateUnifiedTabRegistry.AE2_FACADES_TAB_ID.equals(tabId)) {
                continue;
            }
            CreativeModeTabAccessor addonAccessor = (CreativeModeTabAccessor) addonTab;
            addonAccessor.oalgocraft$setDisplayItems(ItemStackLinkedSet.createTypeAndComponentsSet());
            addonAccessor.oalgocraft$setDisplayItemsSearchTab(ItemStackLinkedSet.createTypeAndComponentsSet());
        }
    }

    /**
     * Captures display and search stacks for a CATEGORY tab. Custom subclasses
     * that dynamically override {@link CreativeModeTab#getDisplayItems()} /
     * {@link CreativeModeTab#getSearchTabDisplayItems()} (such as Immersive
     * Geology's {@code IGItemGroup}, whose {@code getDisplayItems()} only
     * returns one subgroup while {@code getSearchTabDisplayItems()} returns all
     * 5 subgroups) have their virtual item lists merged so zero items are lost.
     */
    @Unique
    private static void oalgocraft$snapshotTab(
            CreativeModeTab tab,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots) {
        CreativeModeTabAccessor accessor = (CreativeModeTabAccessor) tab;
        List<ItemStack> fieldDisplay = oalgocraft$copyNonEmptyList(accessor.oalgocraft$getDisplayItems());
        List<ItemStack> fieldSearch = oalgocraft$copyNonEmptyList(accessor.oalgocraft$getDisplayItemsSearchTab());

        if (tab.getClass() == CreativeModeTab.class) {
            displaySnapshots.put(tab, fieldDisplay);
            searchSnapshots.put(tab, fieldSearch);
            return;
        }

        Set<ItemStack> combinedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> combinedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();
        oalgocraft$addAllNonEmpty(combinedDisplay, fieldDisplay);
        oalgocraft$addAllNonEmpty(combinedSearch, fieldSearch);

        try {
            oalgocraft$addAllNonEmpty(combinedDisplay, tab.getDisplayItems());
        } catch (Throwable ignored) {
            // Keep field snapshot if custom getter fails early.
        }
        try {
            Collection<ItemStack> virtualSearch = tab.getSearchTabDisplayItems();
            oalgocraft$addAllNonEmpty(combinedSearch, virtualSearch);
            // IGItemGroup exposes all 5 subgroups via getSearchTabDisplayItems()
            // while getDisplayItems() only exposes the single selected subgroup.
            if (tab.getClass().getName().endsWith(".IGItemGroup")) {
                oalgocraft$addAllNonEmpty(combinedDisplay, virtualSearch);
            }
        } catch (Throwable ignored) {
            // Keep field snapshot if custom getter fails early.
        }

        displaySnapshots.put(tab, combinedDisplay.isEmpty() ? List.of() : List.copyOf(combinedDisplay));
        searchSnapshots.put(tab, combinedSearch.isEmpty() ? List.of() : List.copyOf(combinedSearch));
    }

    @Unique
    private static void oalgocraft$consolidateFarmersDelightTabs(
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToClear) {
        CreativeModeTab canonicalTab = CreativeModeTabRegistry.getTab(OALGOCRAFT$FARMERS_DELIGHT_TAB);
        if (canonicalTab == null) {
            return;
        }

        List<CreativeModeTab> addonTabs = new ArrayList<>();
        for (CreativeModeTab tab : orderedTabs) {
            if (tab == null || tab == canonicalTab || tab.getType() != CreativeModeTab.Type.CATEGORY) {
                continue;
            }
            Identifier tabId = CreativeModeTabRegistry.getName(tab);
            if (tabId != null && oalgocraft$isFarmersDelightAddonTab(tabId)) {
                addonTabs.add(tab);
            }
        }
        if (addonTabs.isEmpty()) {
            return;
        }

        Set<ItemStack> mergedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> mergedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();

        oalgocraft$addAllNonEmpty(mergedDisplay, displaySnapshots.get(canonicalTab));
        oalgocraft$addAllNonEmpty(mergedSearch, searchSnapshots.get(canonicalTab));

        int mergedTabCount = 0;
        for (CreativeModeTab addonTab : addonTabs) {
            List<ItemStack> addonDisplay = displaySnapshots.get(addonTab);
            List<ItemStack> addonSearch = searchSnapshots.get(addonTab);
            boolean hadItems = (addonDisplay != null && !addonDisplay.isEmpty())
                    || (addonSearch != null && !addonSearch.isEmpty());
            oalgocraft$addAllNonEmpty(mergedDisplay, addonDisplay);
            oalgocraft$addAllNonEmpty(mergedSearch, addonSearch);
            tabsToClear.add(addonTab);
            if (hadItems) {
                mergedTabCount++;
            }
        }

        CreativeModeTabAccessor canonicalAccessor = (CreativeModeTabAccessor) canonicalTab;
        canonicalAccessor.oalgocraft$setDisplayItems(mergedDisplay);
        canonicalAccessor.oalgocraft$setDisplayItemsSearchTab(mergedSearch);

        OALGOCRAFT$LOGGER.info(
                "[oalgocraft-client] Consolidated {} Farmer's Delight addon tabs (of {} matched) into {}: displayItems={}, searchItems={}",
                mergedTabCount,
                addonTabs.size(),
                OALGOCRAFT$FARMERS_DELIGHT_TAB,
                mergedDisplay.size(),
                mergedSearch.size());
    }

    @Unique
    private static void oalgocraft$consolidateCreateTabs(
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToClear) {
        oalgocraft$consolidateSidebarFamily(
                "Create",
                CreateUnifiedTabRegistry.MASTER_TAB_ID,
                null,
                CreateUnifiedTabRegistry::isCreateAddonTab,
                CreateUnifiedTabRegistry::clearCreate,
                CreateUnifiedTabRegistry::update,
                orderedTabs,
                displaySnapshots,
                searchSnapshots,
                tabsToClear);
    }

    @Unique
    private static void oalgocraft$consolidateImmersiveTabs(
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToClear) {
        oalgocraft$consolidateSidebarFamily(
                "Immersive Engineering",
                CreateUnifiedTabRegistry.IMMERSIVE_MASTER_TAB_ID,
                null,
                CreateUnifiedTabRegistry::isImmersiveAddonTab,
                CreateUnifiedTabRegistry::clearImmersive,
                CreateUnifiedTabRegistry::updateImmersive,
                orderedTabs,
                displaySnapshots,
                searchSnapshots,
                tabsToClear);
    }

    @Unique
    private static void oalgocraft$consolidateAe2Tabs(
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToClear) {
        oalgocraft$consolidateSidebarFamily(
                "AE2",
                CreateUnifiedTabRegistry.AE2_MASTER_TAB_ID,
                CreateUnifiedTabRegistry.AE2_FACADES_TAB_ID,
                CreateUnifiedTabRegistry::isAe2AddonTab,
                CreateUnifiedTabRegistry::clearAe2,
                CreateUnifiedTabRegistry::updateAe2,
                orderedTabs,
                displaySnapshots,
                searchSnapshots,
                tabsToClear);
    }

    @Unique
    private static void oalgocraft$consolidateIndustrialForegoingTabs(
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToClear) {
        oalgocraft$consolidateSidebarFamily(
                "Industrial Foregoing",
                CreateUnifiedTabRegistry.INDUSTRIAL_FOREGOING_MASTER_TAB_ID,
                null,
                CreateUnifiedTabRegistry::isIndustrialForegoingAddonTab,
                CreateUnifiedTabRegistry::clearIndustrialForegoing,
                CreateUnifiedTabRegistry::updateIndustrialForegoing,
                orderedTabs,
                displaySnapshots,
                searchSnapshots,
                tabsToClear);
    }

    @Unique
    private static void oalgocraft$consolidateSidebarFamily(
            String familyName,
            Identifier masterTabId,
            Identifier appendLastTabId,
            Predicate<Identifier> addonMatcher,
            Runnable clearAction,
            CreateUnifiedTabRegistry.FamilyUpdater updateAction,
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToClear) {
        CreativeModeTab canonicalTab = CreativeModeTabRegistry.getTab(masterTabId);
        if (canonicalTab == null) {
            clearAction.run();
            return;
        }

        List<CreativeModeTab> addonTabs = new ArrayList<>();
        List<Identifier> addonIds = new ArrayList<>();
        for (CreativeModeTab tab : orderedTabs) {
            if (tab == null || tab == canonicalTab || tab.getType() != CreativeModeTab.Type.CATEGORY) {
                continue;
            }
            Identifier tabId = CreativeModeTabRegistry.getName(tab);
            if (tabId != null && addonMatcher.test(tabId)) {
                addonTabs.add(tab);
                addonIds.add(tabId);
            }
        }
        if (addonTabs.isEmpty()) {
            clearAction.run();
            return;
        }

        List<ItemStack> baseDisplay = displaySnapshots.getOrDefault(canonicalTab, List.of());
        Set<ItemStack> mergedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> mergedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();

        oalgocraft$addAllNonEmpty(mergedDisplay, baseDisplay);
        oalgocraft$addAllNonEmpty(mergedSearch, searchSnapshots.get(canonicalTab));

        List<CreateUnifiedTabRegistry.FoldedTabInput> foldedInputs = new ArrayList<>(addonTabs.size());
        List<List<ItemStack>> deferredDisplay = new ArrayList<>();
        List<List<ItemStack>> deferredSearch = new ArrayList<>();
        int mergedTabCount = 0;
        for (int i = 0; i < addonTabs.size(); i++) {
            CreativeModeTab addonTab = addonTabs.get(i);
            Identifier addonId = addonIds.get(i);
            List<ItemStack> addonDisplay = displaySnapshots.getOrDefault(addonTab, List.of());
            List<ItemStack> addonSearch = searchSnapshots.getOrDefault(addonTab, List.of());
            boolean hadItems = !addonDisplay.isEmpty() || !addonSearch.isEmpty();
            if (appendLastTabId != null && appendLastTabId.equals(addonId)) {
                deferredDisplay.add(addonDisplay);
                deferredSearch.add(addonSearch);
            } else {
                oalgocraft$addAllNonEmpty(mergedDisplay, addonDisplay);
                oalgocraft$addAllNonEmpty(mergedSearch, addonSearch);
            }
            foldedInputs.add(new CreateUnifiedTabRegistry.FoldedTabInput(addonId, addonTab, addonDisplay));
            tabsToClear.add(addonTab);
            if (hadItems) {
                mergedTabCount++;
            }
        }
        for (List<ItemStack> stacks : deferredDisplay) {
            oalgocraft$addAllNonEmpty(mergedDisplay, stacks);
        }
        for (List<ItemStack> stacks : deferredSearch) {
            oalgocraft$addAllNonEmpty(mergedSearch, stacks);
        }

        CreativeModeTabAccessor canonicalAccessor = (CreativeModeTabAccessor) canonicalTab;
        canonicalAccessor.oalgocraft$setDisplayItems(mergedDisplay);
        canonicalAccessor.oalgocraft$setDisplayItemsSearchTab(mergedSearch);

        updateAction.update(canonicalTab, baseDisplay, foldedInputs, mergedDisplay);

        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(canonicalTab);
        int sideTabCount = group != null ? group.getSideTabs().size() : 0;
        OALGOCRAFT$LOGGER.info(
                "[oalgocraft-client] Consolidated {} {} addon tabs (of {} matched) into {}: sideTabs={}, displayItems={}, searchItems={}",
                mergedTabCount,
                familyName,
                addonTabs.size(),
                masterTabId,
                sideTabCount,
                mergedDisplay.size(),
                mergedSearch.size());
    }

    @Unique
    private static List<CreativeModeTab> oalgocraft$collectOrderedTabs() {
        List<CreativeModeTab> ordered = new ArrayList<>();
        IdentityHashMap<CreativeModeTab, Boolean> seen = new IdentityHashMap<>();
        for (CreativeModeTab tab : CreativeModeTabRegistry.getSortedCreativeModeTabs()) {
            if (tab != null && seen.put(tab, Boolean.TRUE) == null) {
                ordered.add(tab);
            }
        }
        for (CreativeModeTab tab : BuiltInRegistries.CREATIVE_MODE_TAB) {
            if (tab != null && seen.put(tab, Boolean.TRUE) == null) {
                ordered.add(tab);
            }
        }
        return ordered;
    }

    @Unique
    private static boolean oalgocraft$isFarmersDelightAddonTab(Identifier tabId) {
        if (OALGOCRAFT$FARMERS_DELIGHT_TAB.equals(tabId)) {
            return false;
        }
        String namespace = tabId.getNamespace().toLowerCase(Locale.ROOT);
        if ("farmersdelight".equals(namespace)) {
            return true;
        }
        return OALGOCRAFT$DELIGHT_ADDON_NAMESPACES.contains(namespace) || namespace.contains("delight");
    }

    @Unique
    private static List<ItemStack> oalgocraft$copyNonEmptyList(Collection<ItemStack> source) {
        if (source == null || source.isEmpty()) {
            return List.of();
        }
        List<ItemStack> out = new ArrayList<>(source.size());
        for (ItemStack stack : source) {
            if (stack != null && !stack.isEmpty()) {
                out.add(stack);
            }
        }
        return out.isEmpty() ? List.of() : List.copyOf(out);
    }

    @Unique
    private static void oalgocraft$addAllNonEmpty(Set<ItemStack> target, Collection<ItemStack> source) {
        if (source == null || source.isEmpty()) {
            return;
        }
        for (ItemStack stack : source) {
            if (stack != null && !stack.isEmpty()) {
                target.add(stack);
            }
        }
    }
}
