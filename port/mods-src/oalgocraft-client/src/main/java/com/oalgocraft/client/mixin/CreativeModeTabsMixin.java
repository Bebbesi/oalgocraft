package com.oalgocraft.client.mixin;

import java.util.ArrayList;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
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
 * Consolidates all Farmer's Delight addon Creative Mode tabs (including
 * {@code FarmersDelight-Suite} sub-mods and {@code sliceanddice}) into the
 * single canonical {@code farmersdelight:farmersdelight} tab.
 *
 * <p>Clearing the merged addon tabs causes {@link CreativeModeTab#shouldDisplay()}
 * to return {@code false} for them automatically, hiding duplicate tab clutter
 * while keeping every deduplicated item present in the unified Farmer's Delight
 * tab, Creative Search, and JEI.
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
    private static void oalgocraft$consolidateFarmersDelightTabs(
            CreativeModeTab.ItemDisplayParameters parameters,
            CallbackInfo ci) {
        CreativeModeTab canonicalTab = CreativeModeTabRegistry.getTab(OALGOCRAFT$FARMERS_DELIGHT_TAB);
        if (canonicalTab == null) {
            return;
        }

        List<CreativeModeTab> orderedTabs = oalgocraft$collectOrderedTabs();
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

        CreativeModeTabAccessor canonicalAccessor = (CreativeModeTabAccessor) canonicalTab;
        Set<ItemStack> mergedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> mergedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();

        oalgocraft$addAllNonEmpty(mergedDisplay, canonicalAccessor.oalgocraft$getDisplayItems());
        oalgocraft$addAllNonEmpty(mergedSearch, canonicalAccessor.oalgocraft$getDisplayItemsSearchTab());

        int mergedTabCount = 0;
        for (CreativeModeTab addonTab : addonTabs) {
            CreativeModeTabAccessor addonAccessor = (CreativeModeTabAccessor) addonTab;
            Collection<ItemStack> addonDisplay = addonAccessor.oalgocraft$getDisplayItems();
            Set<ItemStack> addonSearch = addonAccessor.oalgocraft$getDisplayItemsSearchTab();
            boolean hadItems = (addonDisplay != null && !addonDisplay.isEmpty())
                    || (addonSearch != null && !addonSearch.isEmpty());
            oalgocraft$addAllNonEmpty(mergedDisplay, addonDisplay);
            oalgocraft$addAllNonEmpty(mergedSearch, addonSearch);
            addonAccessor.oalgocraft$setDisplayItems(ItemStackLinkedSet.createTypeAndComponentsSet());
            addonAccessor.oalgocraft$setDisplayItemsSearchTab(ItemStackLinkedSet.createTypeAndComponentsSet());
            if (hadItems) {
                mergedTabCount++;
            }
        }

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
