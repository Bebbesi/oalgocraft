package com.oalgocraft.client.creative;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackLinkedSet;
import org.jetbrains.annotations.Nullable;

/**
 * Client-side registry holding unified Creative Mode tabs (Create
 * {@code create:base}, Immersive Engineering {@code immersiveengineering:main},
 * Applied Energistics 2 {@code ae2:main}, and Industrial Foregoing
 * {@code industrialforegoing:core}) and their left-edge filter sub-tabs
 * (All + base + each non-empty folded add-on/module tab).
 *
 * <p>Populated on every {@code CreativeModeTabs.buildAllTabContents} pass so
 * dynamic datapack/search reloads stay in sync and absent/empty add-ons are
 * skipped gracefully.
 */
public final class CreateUnifiedTabRegistry {
    public static final Identifier MASTER_TAB_ID =
            Identifier.fromNamespaceAndPath("create", "base");

    public static final Identifier ALL_SUBTAB_ID =
            Identifier.fromNamespaceAndPath("oalgocraft_client", "create_all");

    public static final Identifier IMMERSIVE_MASTER_TAB_ID =
            Identifier.fromNamespaceAndPath("immersiveengineering", "main");

    public static final Identifier IMMERSIVE_ALL_SUBTAB_ID =
            Identifier.fromNamespaceAndPath("oalgocraft_client", "immersive_all");

    public static final Identifier AE2_MASTER_TAB_ID =
            Identifier.fromNamespaceAndPath("ae2", "main");

    public static final Identifier AE2_FACADES_TAB_ID =
            Identifier.fromNamespaceAndPath("ae2", "facades");

    public static final Identifier AE2_ALL_SUBTAB_ID =
            Identifier.fromNamespaceAndPath("oalgocraft_client", "ae2_all");

    public static final Identifier INDUSTRIAL_FOREGOING_MASTER_TAB_ID =
            Identifier.fromNamespaceAndPath("industrialforegoing", "core");

    public static final Identifier INDUSTRIAL_FOREGOING_ALL_SUBTAB_ID =
            Identifier.fromNamespaceAndPath("oalgocraft_client", "industrial_foregoing_all");

    /**
     * Explicit Create &amp; Create-addon namespaces consolidated into
     * {@code create:base}. Any namespace starting with {@code "create"} is
     * also matched automatically so future Create add-ons fold in seamlessly.
     */
    private static final Set<String> CREATE_ADDON_NAMESPACES = Set.of(
            "create",
            "bellsandwhistles",
            "copycats",
            "createcasing",
            "create_bb",
            "create_connected",
            "create_power_loader",
            "create_access_denied",
            "createaddition",
            "createdeco",
            "createdieselgenerators",
            "create_dragons_plus",
            "create_enchantment_industry",
            "create_new_age",
            "createoreexcavation",
            "createthreadedtrains",
            "direct_chute",
            "garnished",
            "railways",
            "sliceanddice",
            "createstockbridge",
            "schematicenergistics",
            "smart_bounds",
            "ponder"
    );

    /**
     * Explicit Immersive Engineering &amp; IE-addon namespaces consolidated
     * into {@code immersiveengineering:main}. Intentionally excludes unrelated
     * mods sharing the "immersive" prefix ({@code immersive_aircraft},
     * {@code immersive_armors}, {@code immersive_machinery}, {@code mts}).
     */
    private static final Set<String> IMMERSIVE_ADDON_NAMESPACES = Set.of(
            "immersiveengineering",
            "almostunified_ie",
            "engineered_schematics",
            "iaie",
            "ie_pb_processing",
            "immeng",
            "immersiveconvergence",
            "immersivegeology",
            "immersivepetroleum",
            "immersiveposts",
            "immersivetechnology",
            "jeimultiblocks",
            "more_immersive_wires",
            "mystical_garden_cloches",
            "tmted"
    );

    /**
     * Explicit Applied Energistics 2 &amp; AE2-addon namespaces consolidated
     * into {@code ae2:main} (including {@code ae2:facades}). Any namespace
     * starting with {@code "ae2"} or {@code "applied"} is also matched
     * automatically so future AE2 add-ons fold in seamlessly.
     */
    private static final Set<String> AE2_ADDON_NAMESPACES = Set.of(
            "ae2",
            "ae2wtlib",
            "aeinfinitybooster",
            "appflux",
            "extendedae",
            "expatternprovider",
            "extendedae_plus",
            "glodium",
            "megacells",
            "merequester",
            "ae2netanalyser",
            "advanced_ae",
            "appmek",
            "arseng",
            "ae2_auto_pattern_upload",
            "ae2cs",
            "ae2helpers",
            "ae2lt",
            "ae2omnicells",
            "ae2_toggleable_view_cell",
            "wcwt",
            "appex",
            "appliedtacz",
            "createstockbridge",
            "experiencelib",
            "fulleng",
            "immeng",
            "schematicenergistics",
            "thunderbolt",
            "ae2importexportcard",
            "ae2tb"
    );

    /**
     * Explicit Industrial Foregoing &amp; IF-addon namespaces consolidated into
     * {@code industrialforegoing:core} (folding all sibling Industrial Foregoing
     * module tabs such as {@code ag_hus}, {@code transport},
     * {@code resource_production}, {@code generator}, {@code misc}, and
     * {@code tool}). Any namespace starting with {@code "industrialforegoing"}
     * is also matched automatically so future IF add-ons fold in seamlessly,
     * while standalone sibling mods in {@code Titanium-Suite} (such as
     * {@code functionalstorage}) remain separate.
     */
    private static final Set<String> INDUSTRIAL_FOREGOING_ADDON_NAMESPACES = Set.of(
            "industrialforegoing",
            "industrialforegoingsouls"
    );

    public record SideTab(Identifier id, Component title, ItemStack icon, List<ItemStack> items) {}

    public record FoldedTabInput(Identifier id, CreativeModeTab tab, Collection<ItemStack> displayItems) {}

    @FunctionalInterface
    public interface FamilyUpdater {
        void update(
                CreativeModeTab canonicalTab,
                Collection<ItemStack> baseDisplayItems,
                List<FoldedTabInput> foldedInputs,
                Collection<ItemStack> mergedDisplayItems);
    }

    public static final class TabGroup {
        private final Identifier masterTabId;
        private final Identifier allSubtabId;
        private final String allTitleKey;
        private final String prevTitleKey;
        private final String nextTitleKey;
        private volatile List<SideTab> sideTabs = List.of();
        private volatile int selectedIndex = 0;
        private volatile int scrollOffset = 0;

        TabGroup(
                Identifier masterTabId,
                Identifier allSubtabId,
                String allTitleKey,
                String prevTitleKey,
                String nextTitleKey) {
            this.masterTabId = masterTabId;
            this.allSubtabId = allSubtabId;
            this.allTitleKey = allTitleKey;
            this.prevTitleKey = prevTitleKey;
            this.nextTitleKey = nextTitleKey;
        }

        public Identifier masterTabId() {
            return masterTabId;
        }

        public String prevTitleKey() {
            return prevTitleKey;
        }

        public String nextTitleKey() {
            return nextTitleKey;
        }

        public List<SideTab> getSideTabs() {
            return sideTabs;
        }

        public boolean hasSideTabs() {
            return !sideTabs.isEmpty();
        }

        public int getSelectedIndex() {
            List<SideTab> tabs = sideTabs;
            if (tabs.isEmpty()) {
                return 0;
            }
            return Math.clamp(selectedIndex, 0, tabs.size() - 1);
        }

        public void setSelectedIndex(int index) {
            List<SideTab> tabs = sideTabs;
            if (tabs.isEmpty()) {
                selectedIndex = 0;
                return;
            }
            selectedIndex = Math.clamp(index, 0, tabs.size() - 1);
        }

        public @Nullable SideTab getSelectedTab() {
            List<SideTab> tabs = sideTabs;
            if (tabs.isEmpty()) {
                return null;
            }
            return tabs.get(getSelectedIndex());
        }

        public int getScrollOffset(int visibleSlots) {
            int maxOffset = Math.max(0, sideTabs.size() - Math.max(1, visibleSlots));
            int clamped = Math.clamp(scrollOffset, 0, maxOffset);
            scrollOffset = clamped;
            return clamped;
        }

        public boolean scrollBy(int delta, int visibleSlots) {
            int maxOffset = Math.max(0, sideTabs.size() - Math.max(1, visibleSlots));
            int prev = Math.clamp(scrollOffset, 0, maxOffset);
            int next = Math.clamp(prev + delta, 0, maxOffset);
            scrollOffset = next;
            return next != prev;
        }

        public void ensureSelectedVisible(int visibleSlots) {
            int slots = Math.max(1, visibleSlots);
            int maxOffset = Math.max(0, sideTabs.size() - slots);
            int sel = getSelectedIndex();
            int cur = Math.clamp(scrollOffset, 0, maxOffset);
            if (sel < cur) {
                cur = sel;
            } else if (sel >= cur + slots) {
                cur = sel - slots + 1;
            }
            scrollOffset = Math.clamp(cur, 0, maxOffset);
        }

        void clear() {
            sideTabs = List.of();
            selectedIndex = 0;
            scrollOffset = 0;
        }

        boolean update(
                CreativeModeTab canonicalTab,
                Collection<ItemStack> baseDisplayItems,
                List<FoldedTabInput> foldedInputs,
                Collection<ItemStack> mergedDisplayItems) {
            List<SideTab> nonEmptyFolded = new ArrayList<>();
            for (FoldedTabInput input : foldedInputs) {
                List<ItemStack> filtered = copyNonEmptyDeduplicated(input.displayItems());
                if (filtered.isEmpty()) {
                    continue;
                }
                ItemStack icon = resolveSafeIcon(input.tab(), filtered, canonicalTab);
                Component title = resolveSafeTitle(input.tab(), input.id());
                nonEmptyFolded.add(new SideTab(input.id(), title, icon, filtered));
            }

            if (nonEmptyFolded.isEmpty()) {
                clear();
                return false;
            }

            String primaryNamespace = masterTabId.getNamespace();
            // Order folded tabs deterministically: extra primary-namespace tabs
            // (e.g. create:palettes, ae2:facades) first, followed by add-on tabs
            // sorted alphabetically by localized display title.
            nonEmptyFolded.sort(Comparator
                    .comparing((SideTab st) -> !primaryNamespace.equals(st.id().getNamespace()))
                    .thenComparing(st -> st.title().getString().toLowerCase(Locale.ROOT))
                    .thenComparing(st -> st.id().toString()));

            List<ItemStack> allItems = copyNonEmptyDeduplicated(mergedDisplayItems);
            List<ItemStack> baseItems = copyNonEmptyDeduplicated(baseDisplayItems);
            ItemStack masterIcon = resolveSafeIcon(canonicalTab, allItems, canonicalTab);

            List<SideTab> built = new ArrayList<>(nonEmptyFolded.size() + 2);
            built.add(new SideTab(
                    allSubtabId,
                    Component.translatable(allTitleKey),
                    masterIcon,
                    allItems));
            if (!baseItems.isEmpty()) {
                built.add(new SideTab(
                        masterTabId,
                        resolveSafeTitle(canonicalTab, masterTabId),
                        masterIcon,
                        baseItems));
            }
            built.addAll(nonEmptyFolded);

            // Preserve previously selected sub-tab across dynamic tab rebuilds.
            Identifier prevSelectedId = null;
            List<SideTab> prevTabs = sideTabs;
            int prevIdx = selectedIndex;
            if (prevIdx >= 0 && prevIdx < prevTabs.size()) {
                prevSelectedId = prevTabs.get(prevIdx).id();
            }

            int restoredIndex = 0;
            if (prevSelectedId != null) {
                for (int i = 0; i < built.size(); i++) {
                    if (prevSelectedId.equals(built.get(i).id())) {
                        restoredIndex = i;
                        break;
                    }
                }
            }

            sideTabs = List.copyOf(built);
            selectedIndex = restoredIndex;
            scrollOffset = Math.clamp(scrollOffset, 0, Math.max(0, built.size() - 1));
            return true;
        }
    }

    private static final TabGroup CREATE_GROUP = new TabGroup(
            MASTER_TAB_ID,
            ALL_SUBTAB_ID,
            "oalgocraft_client.create_tab.all",
            "oalgocraft_client.create_tab.prev",
            "oalgocraft_client.create_tab.next");

    private static final TabGroup IMMERSIVE_GROUP = new TabGroup(
            IMMERSIVE_MASTER_TAB_ID,
            IMMERSIVE_ALL_SUBTAB_ID,
            "oalgocraft_client.immersive_tab.all",
            "oalgocraft_client.immersive_tab.prev",
            "oalgocraft_client.immersive_tab.next");

    private static final TabGroup AE2_GROUP = new TabGroup(
            AE2_MASTER_TAB_ID,
            AE2_ALL_SUBTAB_ID,
            "oalgocraft_client.ae2_tab.all",
            "oalgocraft_client.ae2_tab.prev",
            "oalgocraft_client.ae2_tab.next");

    private static final TabGroup INDUSTRIAL_FOREGOING_GROUP = new TabGroup(
            INDUSTRIAL_FOREGOING_MASTER_TAB_ID,
            INDUSTRIAL_FOREGOING_ALL_SUBTAB_ID,
            "oalgocraft_client.industrial_foregoing_tab.all",
            "oalgocraft_client.industrial_foregoing_tab.prev",
            "oalgocraft_client.industrial_foregoing_tab.next");

    private static volatile Map<CreativeModeTab, TabGroup> activeGroups = new IdentityHashMap<>();
    private static volatile Set<CreativeModeTab> hiddenTabs = Collections.newSetFromMap(new IdentityHashMap<>());

    private CreateUnifiedTabRegistry() {}

    public static boolean isCreateAddonTab(Identifier tabId) {
        if (tabId == null || MASTER_TAB_ID.equals(tabId)) {
            return false;
        }
        String ns = tabId.getNamespace().toLowerCase(Locale.ROOT);
        return CREATE_ADDON_NAMESPACES.contains(ns) || ns.startsWith("create");
    }

    public static boolean isImmersiveAddonTab(Identifier tabId) {
        if (tabId == null || IMMERSIVE_MASTER_TAB_ID.equals(tabId)) {
            return false;
        }
        String ns = tabId.getNamespace().toLowerCase(Locale.ROOT);
        return IMMERSIVE_ADDON_NAMESPACES.contains(ns);
    }

    public static boolean isAe2AddonTab(Identifier tabId) {
        if (tabId == null || AE2_MASTER_TAB_ID.equals(tabId)) {
            return false;
        }
        String ns = tabId.getNamespace().toLowerCase(Locale.ROOT);
        return AE2_ADDON_NAMESPACES.contains(ns) || ns.startsWith("ae2") || ns.startsWith("applied");
    }

    public static boolean isIndustrialForegoingAddonTab(Identifier tabId) {
        if (tabId == null || INDUSTRIAL_FOREGOING_MASTER_TAB_ID.equals(tabId)) {
            return false;
        }
        String ns = tabId.getNamespace().toLowerCase(Locale.ROOT);
        return INDUSTRIAL_FOREGOING_ADDON_NAMESPACES.contains(ns) || ns.startsWith("industrialforegoing");
    }

    public static void clear() {
        CREATE_GROUP.clear();
        IMMERSIVE_GROUP.clear();
        AE2_GROUP.clear();
        INDUSTRIAL_FOREGOING_GROUP.clear();
        activeGroups = new IdentityHashMap<>();
        hiddenTabs = Collections.newSetFromMap(new IdentityHashMap<>());
    }

    public static void setHiddenTabs(Collection<CreativeModeTab> tabs) {
        Set<CreativeModeTab> next = Collections.newSetFromMap(new IdentityHashMap<>());
        if (tabs != null) {
            for (CreativeModeTab tab : tabs) {
                if (tab != null) {
                    next.add(tab);
                }
            }
        }
        hiddenTabs = next;
    }

    public static boolean isHiddenTab(@Nullable CreativeModeTab tab) {
        return tab != null && hiddenTabs.contains(tab);
    }

    public static void clearCreate() {
        clearGroup(CREATE_GROUP);
    }

    public static void clearImmersive() {
        clearGroup(IMMERSIVE_GROUP);
    }

    public static void clearAe2() {
        clearGroup(AE2_GROUP);
    }

    public static void clearIndustrialForegoing() {
        clearGroup(INDUSTRIAL_FOREGOING_GROUP);
    }

    public static void update(
            CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        updateGroup(CREATE_GROUP, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems);
    }

    public static void updateImmersive(
            CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        updateGroup(IMMERSIVE_GROUP, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems);
    }

    public static void updateAe2(
            CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        updateGroup(AE2_GROUP, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems);
    }

    public static void updateIndustrialForegoing(
            CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        updateGroup(INDUSTRIAL_FOREGOING_GROUP, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems);
    }

    private static void clearGroup(TabGroup group) {
        group.clear();
        IdentityHashMap<CreativeModeTab, TabGroup> next = new IdentityHashMap<>(activeGroups);
        next.values().removeIf(g -> g == group);
        activeGroups = next;
    }

    private static void updateGroup(
            TabGroup group,
            @Nullable CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        if (canonicalTab == null) {
            clearGroup(group);
            return;
        }
        boolean populated = group.update(canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems);
        IdentityHashMap<CreativeModeTab, TabGroup> next = new IdentityHashMap<>(activeGroups);
        next.values().removeIf(g -> g == group);
        if (populated) {
            next.put(canonicalTab, group);
        }
        activeGroups = next;
    }

    public static @Nullable TabGroup getGroup(@Nullable CreativeModeTab tab) {
        if (tab == null) {
            return null;
        }
        TabGroup group = activeGroups.get(tab);
        return (group != null && group.hasSideTabs()) ? group : null;
    }

    public static boolean isMasterTab(@Nullable CreativeModeTab tab) {
        return getGroup(tab) != null;
    }

    public static List<SideTab> getSideTabs() {
        return CREATE_GROUP.getSideTabs();
    }

    public static List<SideTab> getImmersiveSideTabs() {
        return IMMERSIVE_GROUP.getSideTabs();
    }

    public static List<SideTab> getAe2SideTabs() {
        return AE2_GROUP.getSideTabs();
    }

    public static List<SideTab> getIndustrialForegoingSideTabs() {
        return INDUSTRIAL_FOREGOING_GROUP.getSideTabs();
    }

    private static List<ItemStack> copyNonEmptyDeduplicated(@Nullable Collection<ItemStack> source) {
        if (source == null || source.isEmpty()) {
            return List.of();
        }
        Set<ItemStack> dedup = ItemStackLinkedSet.createTypeAndComponentsSet();
        for (ItemStack stack : source) {
            if (stack != null && !stack.isEmpty()) {
                dedup.add(stack);
            }
        }
        return dedup.isEmpty() ? List.of() : List.copyOf(dedup);
    }

    private static ItemStack resolveSafeIcon(
            CreativeModeTab tab,
            List<ItemStack> fallbackItems,
            CreativeModeTab canonicalTab) {
        try {
            ItemStack icon = tab.getIconItem();
            if (icon != null && !icon.isEmpty()) {
                return icon;
            }
        } catch (Throwable ignored) {
            // Fall through to first item or master tab icon.
        }
        if (!fallbackItems.isEmpty()) {
            return fallbackItems.getFirst();
        }
        try {
            ItemStack fallback = canonicalTab.getIconItem();
            if (fallback != null && !fallback.isEmpty()) {
                return fallback;
            }
        } catch (Throwable ignored) {
            // Fall through to ItemStack.EMPTY.
        }
        return ItemStack.EMPTY;
    }

    private static Component resolveSafeTitle(CreativeModeTab tab, Identifier id) {
        try {
            Component name = tab.getDisplayName();
            if (name != null && !name.getString().isBlank()) {
                return name;
            }
        } catch (Throwable ignored) {
            // Fall through to namespace fallback.
        }
        return Component.literal(id.getNamespace());
    }
}
