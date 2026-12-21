package com.oalgocraft.client.mixin;

import com.oalgocraft.client.creative.CreateUnifiedTabRegistry;
import java.util.ArrayList;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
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
 *       into {@code create:base}, registering per-addon left-edge filter sub-tabs
 *       in {@link CreateUnifiedTabRegistry}.</li>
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
        // cross-family bridge addons (e.g. sliceanddice) populate both groups cleanly.
        Map<CreativeModeTab, List<ItemStack>> displaySnapshots = new IdentityHashMap<>();
        Map<CreativeModeTab, List<ItemStack>> searchSnapshots = new IdentityHashMap<>();
        for (CreativeModeTab tab : orderedTabs) {
            if (tab == null || tab.getType() != CreativeModeTab.Type.CATEGORY) {
                continue;
            }
            CreativeModeTabAccessor accessor = (CreativeModeTabAccessor) tab;
            displaySnapshots.put(tab, oalgocraft$copyNonEmptyList(accessor.oalgocraft$getDisplayItems()));
            searchSnapshots.put(tab, oalgocraft$copyNonEmptyList(accessor.oalgocraft$getDisplayItemsSearchTab()));
        }

        List<CreativeModeTab> tabsToClear = new ArrayList<>();
        oalgocraft$consolidateFarmersDelightTabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);
        oalgocraft$consolidateCreateTabs(orderedTabs, displaySnapshots, searchSnapshots, tabsToClear);

        for (CreativeModeTab addonTab : tabsToClear) {
            CreativeModeTabAccessor addonAccessor = (CreativeModeTabAccessor) addonTab;
            addonAccessor.oalgocraft$setDisplayItems(ItemStackLinkedSet.createTypeAndComponentsSet());
            addonAccessor.oalgocraft$setDisplayItemsSearchTab(ItemStackLinkedSet.createTypeAndComponentsSet());
        }
    }

    @Unique
    private static void oalgocraft$consolidateFarmersDelightTabs(
            List<CreativeModeTab> orderedTabs,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            List<CreativeModeTab> tabsToClear) {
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
            List<CreativeModeTab> tabsToClear) {
        CreativeModeTab canonicalTab = CreativeModeTabRegistry.getTab(CreateUnifiedTabRegistry.MASTER_TAB_ID);
        if (canonicalTab == null) {
            CreateUnifiedTabRegistry.clear();
            return;
        }

        List<CreativeModeTab> addonTabs = new ArrayList<>();
        List<Identifier> addonIds = new ArrayList<>();
        for (CreativeModeTab tab : orderedTabs) {
            if (tab == null || tab == canonicalTab || tab.getType() != CreativeModeTab.Type.CATEGORY) {
                continue;
            }
            Identifier tabId = CreativeModeTabRegistry.getName(tab);
            if (tabId != null && CreateUnifiedTabRegistry.isCreateAddonTab(tabId)) {
                addonTabs.add(tab);
                addonIds.add(tabId);
            }
        }
        if (addonTabs.isEmpty()) {
            CreateUnifiedTabRegistry.clear();
            return;
        }

        List<ItemStack> baseDisplay = displaySnapshots.getOrDefault(canonicalTab, List.of());
        Set<ItemStack> mergedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> mergedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();

        oalgocraft$addAllNonEmpty(mergedDisplay, baseDisplay);
        oalgocraft$addAllNonEmpty(mergedSearch, searchSnapshots.get(canonicalTab));

        List<CreateUnifiedTabRegistry.FoldedTabInput> foldedInputs = new ArrayList<>(addonTabs.size());
        int mergedTabCount = 0;
        for (int i = 0; i < addonTabs.size(); i++) {
            CreativeModeTab addonTab = addonTabs.get(i);
            Identifier addonId = addonIds.get(i);
            List<ItemStack> addonDisplay = displaySnapshots.getOrDefault(addonTab, List.of());
            List<ItemStack> addonSearch = searchSnapshots.getOrDefault(addonTab, List.of());
            boolean hadItems = !addonDisplay.isEmpty() || !addonSearch.isEmpty();
            oalgocraft$addAllNonEmpty(mergedDisplay, addonDisplay);
            oalgocraft$addAllNonEmpty(mergedSearch, addonSearch);
            foldedInputs.add(new CreateUnifiedTabRegistry.FoldedTabInput(addonId, addonTab, addonDisplay));
            tabsToClear.add(addonTab);
            if (hadItems) {
                mergedTabCount++;
            }
        }

        CreativeModeTabAccessor canonicalAccessor = (CreativeModeTabAccessor) canonicalTab;
        canonicalAccessor.oalgocraft$setDisplayItems(mergedDisplay);
        canonicalAccessor.oalgocraft$setDisplayItemsSearchTab(mergedSearch);

        CreateUnifiedTabRegistry.update(canonicalTab, baseDisplay, foldedInputs, mergedDisplay);

        OALGOCRAFT$LOGGER.info(
                "[oalgocraft-client] Consolidated {} Create addon tabs (of {} matched) into {}: sideTabs={}, displayItems={}, searchItems={}",
                mergedTabCount,
                addonTabs.size(),
                CreateUnifiedTabRegistry.MASTER_TAB_ID,
                CreateUnifiedTabRegistry.getSideTabs().size(),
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
