package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.client.creative.CreateUnifiedTabRegistry;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.flag.FeatureFlagSet;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackLinkedSet;
import net.neoforged.neoforge.common.CreativeModeTabRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Consolidates multi-tab mod families into a single canonical parent tab with
 * scrollable left-edge filter sub-tabs (Create, Immersive Engineering, AE2,
 * Industrial Foregoing, Farmer's Delight, Macabre, Immersive Suite, Immersive
 * Vehicles, Mekanism, Sophisticated, Malum, Macaw's, Dramatic Doors, and other
 * multi-tab mod families).
 *
 * <p>Folded child tabs keep their backing {@code displayItems} sets intact and
 * are hidden cleanly via {@link CreativeModeTabMixin} returning {@code false}
 * from {@link CreativeModeTab#shouldDisplay()}, keeping JEI plugins and mod
 * integrations 100% compatible across the entire pack.
 */
@Mixin(CreativeModeTabs.class)
public abstract class CreativeModeTabsMixin {
    @Shadow
    private static CreativeModeTab.ItemDisplayParameters CACHED_PARAMETERS;

    @Shadow
    @Final
    private static ResourceKey<CreativeModeTab> OP_BLOCKS;

    @Unique
    private static final Logger OALGOCRAFT$LOGGER = LoggerFactory.getLogger("oalgocraft_client");

    /** The parameters that {@code tryRebuildTabContents} is about to build with on this thread. */
    @Unique
    private static final ThreadLocal<CreativeModeTab.ItemDisplayParameters> OALGOCRAFT$REQUESTED =
            new ThreadLocal<>();

    /** Serializes {@code tryRebuildTabContents} across client render & integrated server threads. */
    @Unique
    private static final Object OALGOCRAFT$REBUILD_LOCK = new Object();

    @Unique
    private static volatile boolean oalgocraft$buildingAllTabs;

    @WrapOperation(
            method = "tryRebuildTabContents",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/item/CreativeModeTabs;buildAllTabContents(Lnet/minecraft/world/item/CreativeModeTab$ItemDisplayParameters;)V"))
    private static void oalgocraft$serializedBuildAllTabContents(
            CreativeModeTab.ItemDisplayParameters parameters,
            Operation<Void> original) {
        synchronized (OALGOCRAFT$REBUILD_LOCK) {
            OALGOCRAFT$REQUESTED.set(parameters);
            try {
                original.call(parameters);
            } finally {
                OALGOCRAFT$REQUESTED.remove();
                oalgocraft$buildingAllTabs = false;
            }
        }
    }

    @Inject(method = "tryRebuildTabContents", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$deduplicateTabRebuild(
            FeatureFlagSet enabledFeatures,
            boolean hasPermissions,
            HolderLookup.Provider holders,
            CallbackInfoReturnable<Boolean> cir) {
        synchronized (OALGOCRAFT$REBUILD_LOCK) {
            CreativeModeTab.ItemDisplayParameters cached = CACHED_PARAMETERS;
            // Allow the very first build (CACHED_PARAMETERS == null) to run unconditionally so
            // all Creative tabs (including ae2:facades) and unified tab families are populated
            // before JEI runs plugin onRuntimeAvailable(). Once tabs have been built at least
            // once (or a first build is already in progress on another thread), skip subsequent
            // off-thread integrated Server thread rebuilds (e.g. ComputerCraft
            // CommonHooks.onServerStarted) so they don't race or churn tabs off-thread.
            Minecraft mc = Minecraft.getInstance();
            if ((cached != null || oalgocraft$buildingAllTabs) && mc != null && !mc.isSameThread()) {
                cir.setReturnValue(false);
                return;
            }
            // When enabledFeatures and RegistryAccess are identical and only hasPermissions flipped
            // (ping-ponged between JEI, InventoryEssentials, KubeJS, IPN, and CreativeModeInventoryScreen),
            // fast-rebuild only OP_BLOCKS (<1ms) instead of rebuilding all 120+ modded tabs (6-10s each).
            if (cached != null
                    && cached.enabledFeatures().equals(enabledFeatures)
                    && cached.holders() == holders) {
                if (cached.hasPermissions() == hasPermissions) {
                    cir.setReturnValue(false);
                    return;
                }
                CreativeModeTab.ItemDisplayParameters updated =
                        new CreativeModeTab.ItemDisplayParameters(enabledFeatures, hasPermissions, holders);
                CACHED_PARAMETERS = updated;
                CreativeModeTab opTab = BuiltInRegistries.CREATIVE_MODE_TAB.getValue(OP_BLOCKS);
                if (opTab != null) {
                    opTab.buildContents(updated);
                }
                OALGOCRAFT$LOGGER.info(
                        "[oalgocraft-client] Fast-updated op_blocks only on hasPermissions flip ({} -> {}), skipped redundant full tab rebuild",
                        cached.hasPermissions(),
                        hasPermissions);
                cir.setReturnValue(true);
                return;
            }
            if (cached == null || cached.needsUpdate(enabledFeatures, hasPermissions, holders)) {
                oalgocraft$buildingAllTabs = true;
            }
        }
    }

    /**
     * Copycats+ and Create Connected call {@code buildAllTabContents} with the cached parameters each time one of their
     * configs is loaded or synced: four times for every world the player enters, about 3 seconds each, on the render
     * thread. The parameters then still belong to the integrated server or to the previous world. Skip those builds: the
     * Creative inventory builds the tabs with the registries of the current level when it opens, with the new config.
     */
    @Inject(method = "buildAllTabContents", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$skipRefreshWithOtherRegistries(
            CreativeModeTab.ItemDisplayParameters parameters,
            CallbackInfo ci) {
        if (parameters == OALGOCRAFT$REQUESTED.get()) {
            OALGOCRAFT$REQUESTED.remove();
            return;
        }
        ClientLevel level = Minecraft.getInstance().level;
        if (level == null || parameters.holders() != level.registryAccess()) {
            OALGOCRAFT$LOGGER.debug("[oalgocraft-client] Skipped a Creative tab refresh with the registries of another world");
            ci.cancel();
        }
    }

    @Inject(method = "buildAllTabContents", at = @At("TAIL"))
    private static void oalgocraft$consolidateAddonTabs(
            CreativeModeTab.ItemDisplayParameters parameters,
            CallbackInfo ci) {
        List<CreativeModeTab> orderedTabs = oalgocraft$collectOrderedTabs();
        int tabCount = orderedTabs.size();
        // Precompute tab IDs once instead of calling CreativeModeTabRegistry.getName(tab) O(families * tabs) times.
        Identifier[] tabIds = new Identifier[tabCount];
        boolean[] isCategory = new boolean[tabCount];
        Map<CreativeModeTab, List<ItemStack>> displaySnapshots = new IdentityHashMap<>();
        Map<CreativeModeTab, List<ItemStack>> searchSnapshots = new IdentityHashMap<>();
        for (int i = 0; i < tabCount; i++) {
            CreativeModeTab tab = orderedTabs.get(i);
            if (tab == null || tab.getType() != CreativeModeTab.Type.CATEGORY) {
                continue;
            }
            isCategory[i] = true;
            tabIds[i] = CreativeModeTabRegistry.getName(tab);
            oalgocraft$snapshotTab(tab, displaySnapshots, searchSnapshots);
        }

        Set<CreativeModeTab> tabsToHide = Collections.newSetFromMap(new IdentityHashMap<>());
        Set<CreativeModeTab> masterTabs = Collections.newSetFromMap(new IdentityHashMap<>());
        Map<CreativeModeTab, CreateUnifiedTabRegistry.TabGroup> nextActiveGroups = new IdentityHashMap<>();
        int consolidatedFamilies = 0;
        for (CreateUnifiedTabRegistry.FamilySpec spec : CreateUnifiedTabRegistry.getFamilies()) {
            CreativeModeTab master = oalgocraft$consolidateFamily(
                    spec, orderedTabs, tabIds, isCategory, displaySnapshots, searchSnapshots,
                    tabsToHide, nextActiveGroups);
            if (master != null) {
                masterTabs.add(master);
                consolidatedFamilies++;
            }
        }
        tabsToHide.removeAll(masterTabs);

        // Atomically commit both maps once per rebuild (avoids ~36 full IdentityHashMap copies).
        CreateUnifiedTabRegistry.replaceActiveGroups(nextActiveGroups);
        CreateUnifiedTabRegistry.setHiddenTabs(tabsToHide);
        OALGOCRAFT$LOGGER.info(
                "[oalgocraft-client] Unified {} Creative tab families (hiding {} folded child tabs)",
                consolidatedFamilies,
                tabsToHide.size());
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
        Collection<ItemStack> rawDisplay = accessor.oalgocraft$getDisplayItems();
        Collection<ItemStack> rawSearch = accessor.oalgocraft$getDisplayItemsSearchTab();
        List<ItemStack> fieldDisplay = oalgocraft$copyNonEmptyDeduplicated(rawDisplay);
        List<ItemStack> fieldSearch = oalgocraft$copyNonEmptyDeduplicated(rawSearch);

        if (tab.getClass() == CreativeModeTab.class) {
            displaySnapshots.put(tab, fieldDisplay);
            searchSnapshots.put(tab, fieldSearch);
            return;
        }

        Collection<ItemStack> virtualDisplay;
        try {
            virtualDisplay = tab.getDisplayItems();
        } catch (Throwable ignored) {
            virtualDisplay = rawDisplay;
        }
        Collection<ItemStack> virtualSearch;
        try {
            virtualSearch = tab.getSearchTabDisplayItems();
        } catch (Throwable ignored) {
            virtualSearch = rawSearch;
        }

        boolean igGroup = tab.getClass().getName().endsWith(".IGItemGroup");
        if (!igGroup && virtualDisplay == rawDisplay && virtualSearch == rawSearch) {
            displaySnapshots.put(tab, fieldDisplay);
            searchSnapshots.put(tab, fieldSearch);
            return;
        }

        Set<ItemStack> combinedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> combinedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();
        oalgocraft$addAllNonEmpty(combinedDisplay, fieldDisplay);
        oalgocraft$addAllNonEmpty(combinedSearch, fieldSearch);

        if (virtualDisplay != rawDisplay) {
            oalgocraft$addAllNonEmpty(combinedDisplay, virtualDisplay);
        }
        if (virtualSearch != rawSearch) {
            oalgocraft$addAllNonEmpty(combinedSearch, virtualSearch);
        }
        // IGItemGroup exposes all 5 subgroups via getSearchTabDisplayItems()
        // while getDisplayItems() only exposes the single selected subgroup.
        if (igGroup) {
            oalgocraft$addAllNonEmpty(combinedDisplay, virtualSearch);
        }

        displaySnapshots.put(tab, combinedDisplay.isEmpty() ? List.of() : List.copyOf(combinedDisplay));
        searchSnapshots.put(tab, combinedSearch.isEmpty() ? List.of() : List.copyOf(combinedSearch));
    }

    @Unique
    private static CreativeModeTab oalgocraft$consolidateFamily(
            CreateUnifiedTabRegistry.FamilySpec spec,
            List<CreativeModeTab> orderedTabs,
            Identifier[] tabIds,
            boolean[] isCategory,
            Map<CreativeModeTab, List<ItemStack>> displaySnapshots,
            Map<CreativeModeTab, List<ItemStack>> searchSnapshots,
            Set<CreativeModeTab> tabsToHide,
            Map<CreativeModeTab, CreateUnifiedTabRegistry.TabGroup> nextActiveGroups) {
        List<CreativeModeTab> matchedTabs = new ArrayList<>();
        List<Identifier> matchedIds = new ArrayList<>();
        CreativeModeTab canonicalTab = null;
        Identifier canonicalId = null;

        for (int i = 0, n = orderedTabs.size(); i < n; i++) {
            if (!isCategory[i]) {
                continue;
            }
            Identifier tabId = tabIds[i];
            if (tabId == null || !spec.familyMatcher().test(tabId)) {
                continue;
            }
            CreativeModeTab tab = orderedTabs.get(i);
            matchedTabs.add(tab);
            matchedIds.add(tabId);
            if (canonicalTab == null && spec.preferredMasterTabId().equals(tabId)) {
                canonicalTab = tab;
                canonicalId = tabId;
            }
        }

        if (matchedTabs.size() <= 1) {
            spec.group().clear();
            return null;
        }

        // Dynamic fallback when the preferred master ID is absent (e.g. MTS dynamic pack tabs):
        // pick the first matched non-empty tab (or first matched tab if all empty).
        if (canonicalTab == null) {
            for (int i = 0; i < matchedTabs.size(); i++) {
                CreativeModeTab candidate = matchedTabs.get(i);
                List<ItemStack> snap = displaySnapshots.get(candidate);
                if (snap != null && !snap.isEmpty()) {
                    canonicalTab = candidate;
                    canonicalId = matchedIds.get(i);
                    break;
                }
            }
            if (canonicalTab == null) {
                canonicalTab = matchedTabs.getFirst();
                canonicalId = matchedIds.getFirst();
            }
        }

        List<ItemStack> baseDisplay = displaySnapshots.getOrDefault(canonicalTab, List.of());
        Set<ItemStack> mergedDisplay = ItemStackLinkedSet.createTypeAndComponentsSet();
        Set<ItemStack> mergedSearch = ItemStackLinkedSet.createTypeAndComponentsSet();
        oalgocraft$addAllNonEmpty(mergedDisplay, baseDisplay);
        oalgocraft$addAllNonEmpty(mergedSearch, searchSnapshots.get(canonicalTab));

        List<CreateUnifiedTabRegistry.FoldedTabInput> foldedInputs = new ArrayList<>(matchedTabs.size() - 1);
        List<List<ItemStack>> deferredDisplay = null;
        List<List<ItemStack>> deferredSearch = null;
        Identifier appendLastTabId = spec.appendLastTabId();
        int mergedTabCount = 0;

        for (int i = 0; i < matchedTabs.size(); i++) {
            CreativeModeTab addonTab = matchedTabs.get(i);
            if (addonTab == canonicalTab) {
                continue;
            }
            Identifier addonId = matchedIds.get(i);
            List<ItemStack> addonDisplay = displaySnapshots.getOrDefault(addonTab, List.of());
            List<ItemStack> addonSearch = searchSnapshots.getOrDefault(addonTab, List.of());
            boolean hadItems = !addonDisplay.isEmpty() || !addonSearch.isEmpty();
            if (appendLastTabId != null && appendLastTabId.equals(addonId)) {
                if (deferredDisplay == null) {
                    deferredDisplay = new ArrayList<>(1);
                    deferredSearch = new ArrayList<>(1);
                }
                deferredDisplay.add(addonDisplay);
                deferredSearch.add(addonSearch);
            } else {
                oalgocraft$addAllNonEmpty(mergedDisplay, addonDisplay);
                oalgocraft$addAllNonEmpty(mergedSearch, addonSearch);
            }
            foldedInputs.add(new CreateUnifiedTabRegistry.FoldedTabInput(addonId, addonTab, addonDisplay));
            tabsToHide.add(addonTab);
            if (hadItems) {
                mergedTabCount++;
            }
        }

        if (deferredDisplay != null) {
            for (List<ItemStack> stacks : deferredDisplay) {
                oalgocraft$addAllNonEmpty(mergedDisplay, stacks);
            }
            for (List<ItemStack> stacks : deferredSearch) {
                oalgocraft$addAllNonEmpty(mergedSearch, stacks);
            }
        }

        CreativeModeTabAccessor canonicalAccessor = (CreativeModeTabAccessor) canonicalTab;
        canonicalAccessor.oalgocraft$setDisplayItems(mergedDisplay);
        canonicalAccessor.oalgocraft$setDisplayItemsSearchTab(mergedSearch);

        CreateUnifiedTabRegistry.TabGroup active = CreateUnifiedTabRegistry.updateGroupInPlacePreDedup(
                spec.group(),
                canonicalId,
                canonicalTab,
                baseDisplay,
                foldedInputs,
                mergedDisplay);
        if (active != null) {
            nextActiveGroups.put(canonicalTab, active);
        }
        int sideTabCount = active != null ? active.getSideTabs().size() : 0;
        OALGOCRAFT$LOGGER.info(
                "[oalgocraft-client] Consolidated {} {} child tabs (of {} matched) into {}: sideTabs={}, displayItems={}, searchItems={}",
                mergedTabCount,
                spec.displayName(),
                foldedInputs.size(),
                canonicalId,
                sideTabCount,
                mergedDisplay.size(),
                mergedSearch.size());
        return canonicalTab;
    }

    @Unique
    private static List<CreativeModeTab> oalgocraft$collectOrderedTabs() {
        List<CreativeModeTab> ordered = new ArrayList<>(BuiltInRegistries.CREATIVE_MODE_TAB.size() + 8);
        Set<CreativeModeTab> seen = Collections.newSetFromMap(new IdentityHashMap<>());
        for (CreativeModeTab tab : CreativeModeTabRegistry.getSortedCreativeModeTabs()) {
            if (tab != null && seen.add(tab)) {
                ordered.add(tab);
            }
        }
        for (CreativeModeTab tab : BuiltInRegistries.CREATIVE_MODE_TAB) {
            if (tab != null && seen.add(tab)) {
                ordered.add(tab);
            }
        }
        return ordered;
    }

    @Unique
    private static List<ItemStack> oalgocraft$copyNonEmptyDeduplicated(Collection<ItemStack> source) {
        if (source == null || source.isEmpty()) {
            return List.of();
        }
        if (source instanceof Set<?>) {
            List<ItemStack> out = new ArrayList<>(source.size());
            for (ItemStack stack : source) {
                if (stack != null && !stack.isEmpty()) {
                    out.add(stack);
                }
            }
            return out.isEmpty() ? List.of() : List.copyOf(out);
        }
        Set<ItemStack> dedup = ItemStackLinkedSet.createTypeAndComponentsSet();
        for (ItemStack stack : source) {
            if (stack != null && !stack.isEmpty()) {
                dedup.add(stack);
            }
        }
        return dedup.isEmpty() ? List.of() : List.copyOf(dedup);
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
