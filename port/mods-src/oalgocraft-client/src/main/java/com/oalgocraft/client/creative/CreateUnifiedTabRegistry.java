package com.oalgocraft.client.creative;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackLinkedSet;
import org.jetbrains.annotations.Nullable;

/**
 * Client-side registry holding the unified Create Creative Mode tab
 * ({@code create:base}) and its left-edge filter sub-tabs (All Create +
 * base Create + each non-empty folded Create add-on tab).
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

    /**
     * Explicit Create & Create-addon namespaces consolidated into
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

    public record SideTab(Identifier id, Component title, ItemStack icon, List<ItemStack> items) {}

    private static volatile @Nullable CreativeModeTab masterTab;
    private static volatile List<SideTab> sideTabs = List.of();
    private static volatile int selectedIndex = 0;
    private static volatile int scrollOffset = 0;

    private CreateUnifiedTabRegistry() {}

    public static boolean isCreateAddonTab(Identifier tabId) {
        if (tabId == null || MASTER_TAB_ID.equals(tabId)) {
            return false;
        }
        String ns = tabId.getNamespace().toLowerCase(Locale.ROOT);
        return CREATE_ADDON_NAMESPACES.contains(ns) || ns.startsWith("create");
    }

    public static void clear() {
        masterTab = null;
        sideTabs = List.of();
        selectedIndex = 0;
        scrollOffset = 0;
    }

    /**
     * Registers the consolidated Create tab and builds its ordered left-edge
     * sub-tabs. If no folded add-on tabs contributed any items, clears the
     * side-tab list so the sidebar stays hidden.
     */
    public static void update(
            CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        if (canonicalTab == null) {
            clear();
            return;
        }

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
            return;
        }

        // Order folded tabs deterministically: extra create:* tabs (e.g. create:palettes)
        // first, followed by add-on tabs sorted alphabetically by localized display title.
        nonEmptyFolded.sort(Comparator
                .comparing((SideTab st) -> !"create".equals(st.id().getNamespace()))
                .thenComparing(st -> st.title().getString().toLowerCase(Locale.ROOT))
                .thenComparing(st -> st.id().toString()));

        List<ItemStack> allItems = copyNonEmptyDeduplicated(mergedDisplayItems);
        List<ItemStack> baseItems = copyNonEmptyDeduplicated(baseDisplayItems);
        ItemStack masterIcon = resolveSafeIcon(canonicalTab, allItems, canonicalTab);

        List<SideTab> built = new ArrayList<>(nonEmptyFolded.size() + 2);
        built.add(new SideTab(
                ALL_SUBTAB_ID,
                Component.translatable("oalgocraft_client.create_tab.all"),
                masterIcon,
                allItems));
        if (!baseItems.isEmpty()) {
            built.add(new SideTab(
                    MASTER_TAB_ID,
                    resolveSafeTitle(canonicalTab, MASTER_TAB_ID),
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

        masterTab = canonicalTab;
        sideTabs = List.copyOf(built);
        selectedIndex = restoredIndex;
        scrollOffset = Math.clamp(scrollOffset, 0, Math.max(0, built.size() - 1));
    }

    public static boolean isMasterTab(@Nullable CreativeModeTab tab) {
        return tab != null && tab == masterTab && !sideTabs.isEmpty();
    }

    public static List<SideTab> getSideTabs() {
        return sideTabs;
    }

    public static int getSelectedIndex() {
        List<SideTab> tabs = sideTabs;
        if (tabs.isEmpty()) {
            return 0;
        }
        return Math.clamp(selectedIndex, 0, tabs.size() - 1);
    }

    public static void setSelectedIndex(int index) {
        List<SideTab> tabs = sideTabs;
        if (tabs.isEmpty()) {
            selectedIndex = 0;
            return;
        }
        selectedIndex = Math.clamp(index, 0, tabs.size() - 1);
    }

    public static @Nullable SideTab getSelectedTab() {
        List<SideTab> tabs = sideTabs;
        if (tabs.isEmpty()) {
            return null;
        }
        return tabs.get(getSelectedIndex());
    }

    public static int getScrollOffset(int visibleSlots) {
        int maxOffset = Math.max(0, sideTabs.size() - Math.max(1, visibleSlots));
        int clamped = Math.clamp(scrollOffset, 0, maxOffset);
        scrollOffset = clamped;
        return clamped;
    }

    public static boolean scrollBy(int delta, int visibleSlots) {
        int maxOffset = Math.max(0, sideTabs.size() - Math.max(1, visibleSlots));
        int prev = Math.clamp(scrollOffset, 0, maxOffset);
        int next = Math.clamp(prev + delta, 0, maxOffset);
        scrollOffset = next;
        return next != prev;
    }

    public static void ensureSelectedVisible(int visibleSlots) {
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

    public record FoldedTabInput(Identifier id, CreativeModeTab tab, Collection<ItemStack> displayItems) {}
}
