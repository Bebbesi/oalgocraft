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
import java.util.function.Predicate;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackLinkedSet;
import net.minecraft.world.item.Items;
import org.jetbrains.annotations.Nullable;

/**
 * Client-side registry holding all unified Creative Mode tab families and their
 * scrollable left-edge filter sub-tabs (All + master + each non-empty folded
 * sibling/add-on tab).
 *
 * <p>Populated on every {@code CreativeModeTabs.buildAllTabContents} pass so
 * dynamic datapack/search reloads stay in sync and absent/empty add-ons are
 * skipped gracefully. Folded tabs are hidden via
 * {@link com.oalgocraft.client.mixin.CreativeModeTabMixin} without emptying
 * their backing item lists so JEI and mod integrations stay 100% intact.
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

    private static final String DEFAULT_PREV_KEY = "oalgocraft_client.unified_tab.prev";
    private static final String DEFAULT_NEXT_KEY = "oalgocraft_client.unified_tab.next";

    private static final Set<String> CREATE_ADDON_NAMESPACES = Set.of(
            "create",
            "bellsandwhistles",
            "cccbridge",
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
            "dndesires",
            "extendedwrenches",
            "extra_gauges",
            "garnished",
            "interiors",
            "mechanicals",
            "numismatics",
            "pretty_in_pink",
            "railways",
            "sliceanddice",
            "createstockbridge",
            "schematicenergistics",
            "smart_bounds",
            "trading_floor",
            "ponder"
    );

    private static final Set<String> IMMERSIVE_ENGINEERING_NAMESPACES = Set.of(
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

    private static final Set<String> INDUSTRIAL_FOREGOING_NAMESPACES = Set.of(
            "industrialforegoing",
            "industrialforegoingsouls"
    );

    private static final Set<String> FARMERS_DELIGHT_NAMESPACES = Set.of(
            "farmersdelight",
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

    private static final Set<String> IMMERSIVE_SUITE_NAMESPACES = Set.of(
            "immersive_aircraft",
            "immersive_armors",
            "immersive_machinery",
            "man_of_many_planes",
            "mts"
    );

    private static final Set<String> LETS_DO_NAMESPACES = Set.of(
            "vinery",
            "meadow",
            "beachparty",
            "bloomingnature",
            "farm_and_charm",
            "herbalbrews",
            "wildernature",
            "bakery",
            "brewery",
            "candlelight",
            "camping",
            "nethervinery"
    );

    private static final Set<String> FOR_BLOCKHEADS_NAMESPACES = Set.of(
            "farmingforblockheads",
            "cookingforblockheads"
    );

    private static final Set<String> BOTANY_POTS_NAMESPACES = Set.of(
            "botanypots",
            "botanypotstiers",
            "botanytrees"
    );

    private static final Set<String> MEKANISM_NAMESPACES = Set.of(
            "mekanism",
            "mekanismadditions",
            "mekanismgenerators",
            "mekanismtools",
            "mekanismcurios",
            "mekanism_extras",
            "mekanism_lasers",
            "mekanism_turrets",
            "mekanismaaa",
            "mekanisticrouters",
            "mekaweapons",
            "compactmekanismmachinesplus",
            "moremekanismprocessing"
    );

    private static final Set<String> SOPHISTICATED_NAMESPACES = Set.of(
            "sophisticatedcore",
            "sophisticatedbackpacks",
            "sophisticatedstorage",
            "sophisticatedbackpackscreateintegration"
    );

    private static final Set<String> AETHER_NAMESPACES = Set.of(
            "aether",
            "deep_aether",
            "aether_villages",
            "explore_ruins_aether"
    );

    private static final Set<String> ARS_NOUVEAU_NAMESPACES = Set.of(
            "ars_nouveau",
            "ars_additions",
            "ars_ocultas"
    );

    private static final Set<String> IRONS_SPELLBOOKS_NAMESPACES = Set.of(
            "irons_spellbooks",
            "aces_spell_utils",
            "cataclysm_spellbooks",
            "voicespells"
    );

    private static final Set<String> TINKERS_NAMESPACES = Set.of(
            "tconstruct",
            "ceramics"
    );

    private static final Set<String> RFTOOLS_NAMESPACES = Set.of(
            "rftoolsbase",
            "rftoolsbuilder",
            "rftoolsutility",
            "xnet",
            "xnetgases"
    );

    private static final Set<String> MYSTICAL_NAMESPACES = Set.of(
            "mysticalagriculture",
            "mysticalagradditions"
    );

    private static final Set<String> VALKYRIEN_SKIES_NAMESPACES = Set.of(
            "valkyrienskies",
            "vs_eureka"
    );

    private static final Set<String> COMPUTERCRAFT_NAMESPACES = Set.of(
            "computercraft",
            "advancedperipherals"
    );

    public record SideTab(Identifier id, Component title, ItemStack icon, List<ItemStack> items) {}

    public record FoldedTabInput(Identifier id, CreativeModeTab tab, Collection<ItemStack> displayItems) {}

    /**
     * Declarative specification for one unified Creative Mode tab family.
     */
    public record FamilySpec(
            String displayName,
            Identifier preferredMasterTabId,
            @Nullable Identifier appendLastTabId,
            Predicate<Identifier> familyMatcher,
            TabGroup group) {}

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

        public void clear() {
            sideTabs = List.of();
            selectedIndex = 0;
            scrollOffset = 0;
        }

        boolean update(
                Identifier actualMasterId,
                CreativeModeTab canonicalTab,
                Collection<ItemStack> baseDisplayItems,
                List<FoldedTabInput> foldedInputs,
                Collection<ItemStack> mergedDisplayItems) {
            return update(actualMasterId, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems, false);
        }

        boolean update(
                Identifier actualMasterId,
                CreativeModeTab canonicalTab,
                Collection<ItemStack> baseDisplayItems,
                List<FoldedTabInput> foldedInputs,
                Collection<ItemStack> mergedDisplayItems,
                boolean preDeduplicated) {
            List<SideTab> nonEmptyFolded = new ArrayList<>();
            for (FoldedTabInput input : foldedInputs) {
                List<ItemStack> filtered = copyPreDedupOrFilter(input.displayItems(), preDeduplicated);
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

            String primaryNamespace = actualMasterId.getNamespace();
            // Order folded tabs deterministically: extra primary-namespace tabs
            // (e.g. create:palettes, ae2:facades) first, followed by add-on tabs
            // sorted alphabetically by localized display title.
            nonEmptyFolded.sort(Comparator
                    .comparing((SideTab st) -> !primaryNamespace.equals(st.id().getNamespace()))
                    .thenComparing(st -> st.title().getString().toLowerCase(Locale.ROOT))
                    .thenComparing(st -> st.id().toString()));

            List<ItemStack> allItems = copyPreDedupOrFilter(mergedDisplayItems, preDeduplicated);
            List<ItemStack> baseItems = copyPreDedupOrFilter(baseDisplayItems, preDeduplicated);
            ItemStack masterIcon = resolveSafeIcon(canonicalTab, allItems, canonicalTab);

            List<SideTab> built = new ArrayList<>(nonEmptyFolded.size() + 2);
            built.add(new SideTab(
                    allSubtabId,
                    Component.translatable(allTitleKey),
                    masterIcon,
                    allItems));
            if (!baseItems.isEmpty()) {
                built.add(new SideTab(
                        actualMasterId,
                        resolveSafeTitle(canonicalTab, actualMasterId),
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

    private static final List<FamilySpec> FAMILIES = List.of(
            // Core unified families (Create, IE, AE2, Industrial Foregoing, Farmer's Delight)
            new FamilySpec(
                    "Create",
                    MASTER_TAB_ID,
                    null,
                    id -> matchesNamespacesOrPrefix(id, CREATE_ADDON_NAMESPACES, "create"),
                    CREATE_GROUP),
            new FamilySpec(
                    "Immersive Engineering",
                    IMMERSIVE_MASTER_TAB_ID,
                    null,
                    id -> matchesNamespaces(id, IMMERSIVE_ENGINEERING_NAMESPACES),
                    IMMERSIVE_GROUP),
            new FamilySpec(
                    "AE2",
                    AE2_MASTER_TAB_ID,
                    AE2_FACADES_TAB_ID,
                    id -> matchesNamespacesOrPrefixes(id, AE2_ADDON_NAMESPACES, "ae2", "applied"),
                    AE2_GROUP),
            new FamilySpec(
                    "Industrial Foregoing",
                    INDUSTRIAL_FOREGOING_MASTER_TAB_ID,
                    null,
                    id -> matchesNamespacesOrPrefix(id, INDUSTRIAL_FOREGOING_NAMESPACES, "industrialforegoing"),
                    INDUSTRIAL_FOREGOING_GROUP),
            family(
                    "Farmer's Delight",
                    "farmersdelight",
                    "farmersdelight",
                    "farmers_delight",
                    id -> matchesNamespaces(id, FARMERS_DELIGHT_NAMESPACES)
                            || id.getNamespace().contains("delight")),

            // Explicitly requested families (Macabre, Immersive Suite/Vehicles, Mekanism,
            // Sophisticated, Malum, Macaw's, Dramatic Doors)
            family(
                    "Macabre",
                    "macabre",
                    "macabre_start",
                    "macabre",
                    id -> matchesNamespace(id, "macabre")),
            family(
                    "Immersive Aircraft & Vehicles",
                    "immersive_aircraft",
                    "immersive_aircraft",
                    "immersive_suite",
                    id -> matchesNamespaces(id, IMMERSIVE_SUITE_NAMESPACES)),
            family(
                    "Let's Do",
                    "vinery",
                    "vinery",
                    "lets_do",
                    id -> matchesNamespaces(id, LETS_DO_NAMESPACES)),
            family(
                    "For Blockheads",
                    "farmingforblockheads",
                    "farmingforblockheads",
                    "for_blockheads",
                    id -> matchesNamespaces(id, FOR_BLOCKHEADS_NAMESPACES)),
            family(
                    "TaCZ",
                    "tacz",
                    "other",
                    "tacz",
                    id -> matchesNamespace(id, "tacz")),
            family(
                    "Botany Pots",
                    "botanypots",
                    "tab",
                    "botany_pots",
                    id -> matchesNamespacesOrPrefix(id, BOTANY_POTS_NAMESPACES, "botany")),
            family(
                    "Mekanism",
                    "mekanism",
                    "mekanism",
                    "mekanism",
                    id -> matchesNamespacesOrPrefixes(id, MEKANISM_NAMESPACES, "mekanism", "meka")),
            family(
                    "Sophisticated",
                    "sophisticatedbackpacks",
                    "main",
                    "sophisticated",
                    id -> matchesNamespacesOrPrefix(id, SOPHISTICATED_NAMESPACES, "sophisticated")),
            family(
                    "Malum",
                    "malum",
                    "malum_content",
                    "malum",
                    id -> matchesNamespace(id, "malum")),
            family(
                    "Macaw's",
                    "mcwroofs",
                    "mcwroofs",
                    "macaws",
                    id -> id.getNamespace().startsWith("mcw")),
            family(
                    "Dramatic Doors",
                    "dramaticdoors",
                    "main_tab",
                    "dramatic_doors",
                    id -> matchesNamespace(id, "dramaticdoors")),

            // Additional multi-tab mod families across the pack (intentionally excluding
            // tacz, LetsDo, SuperMartijn642 CreativeItemGroup, and arphex per safety audit)
            family(
                    "The Aether",
                    "aether",
                    "building_blocks",
                    "aether",
                    id -> matchesNamespaces(id, AETHER_NAMESPACES)),
            family(
                    "Alex's Caves",
                    "alexscaves",
                    "magnetic_caves",
                    "alexscaves",
                    id -> matchesNamespace(id, "alexscaves")),
            family(
                    "Ars Nouveau",
                    "ars_nouveau",
                    "general",
                    "ars_nouveau",
                    id -> matchesNamespacesOrPrefix(id, ARS_NOUVEAU_NAMESPACES, "ars_")),
            family(
                    "Iron's Spells 'n Spellbooks",
                    "irons_spellbooks",
                    "spellbook_equipment",
                    "irons_spellbooks",
                    id -> matchesNamespaces(id, IRONS_SPELLBOOKS_NAMESPACES)),
            family(
                    "Tinkers' Construct",
                    "tconstruct",
                    "general",
                    "tconstruct",
                    id -> matchesNamespaces(id, TINKERS_NAMESPACES)),
            family(
                    "The Twilight Forest",
                    "twilightforest",
                    "blocks",
                    "twilightforest",
                    id -> matchesNamespace(id, "twilightforest")),
            family(
                    "Epic Knights",
                    "magistuarmory",
                    "armor",
                    "epic_knights",
                    id -> matchesNamespace(id, "magistuarmory")),
            family(
                    "Easy Mob Farm",
                    "easy_mob_farm",
                    "mob_farms",
                    "easy_mob_farm",
                    id -> matchesNamespace(id, "easy_mob_farm")),
            family(
                    "Goety",
                    "goety",
                    "goety",
                    "goety",
                    id -> matchesNamespace(id, "goety")),
            family(
                    "Occultism",
                    "occultism",
                    "occultism",
                    "occultism",
                    id -> matchesNamespace(id, "occultism")),
            family(
                    "Oritech",
                    "oritech",
                    "machine_group",
                    "oritech",
                    id -> matchesNamespace(id, "oritech")),
            family(
                    "RFTools",
                    "rftoolsbase",
                    "rftoolsbase",
                    "rftools",
                    id -> matchesNamespacesOrPrefix(id, RFTOOLS_NAMESPACES, "rftools")),
            family(
                    "Draconic Evolution",
                    "draconicevolution",
                    "items",
                    "draconicevolution",
                    id -> matchesNamespace(id, "draconicevolution")),
            family(
                    "Extreme Reactors",
                    "bigreactors",
                    "tab.general",
                    "bigreactors",
                    id -> matchesNamespace(id, "bigreactors")),
            family(
                    "Cataclysm",
                    "cataclysm",
                    "cataclysm_item",
                    "cataclysm",
                    id -> matchesNamespace(id, "cataclysm")),
            family(
                    "Mystical Agriculture",
                    "mysticalagriculture",
                    "creative_tab",
                    "mystical",
                    id -> matchesNamespacesOrPrefix(id, MYSTICAL_NAMESPACES, "mysticalagr")),
            family(
                    "Refined Storage",
                    "refinedstorage",
                    "general",
                    "refinedstorage",
                    id -> id.getNamespace().startsWith("refinedstorage")),
            family(
                    "Re-Avaritia",
                    "avaritia",
                    "avaritia_group",
                    "avaritia",
                    id -> matchesNamespace(id, "avaritia")),
            family(
                    "Cluttered",
                    "cluttered",
                    "cluttered_block_tab",
                    "cluttered",
                    id -> matchesNamespace(id, "cluttered")),
            family(
                    "No Tree Punching",
                    "notreepunchingremastered",
                    "notreepunching_misc_tab",
                    "notreepunching",
                    id -> matchesNamespace(id, "notreepunchingremastered")),
            family(
                    "NTGL",
                    "ntgl",
                    "ntgl_items",
                    "ntgl",
                    id -> matchesNamespace(id, "ntgl")),
            family(
                    "Valkyrien Skies",
                    "valkyrienskies",
                    "general",
                    "valkyrienskies",
                    id -> matchesNamespaces(id, VALKYRIEN_SKIES_NAMESPACES)),
            family(
                    "ComputerCraft",
                    "computercraft",
                    "tab",
                    "computercraft",
                    id -> matchesNamespaces(id, COMPUTERCRAFT_NAMESPACES))
    );

    private static volatile Map<CreativeModeTab, TabGroup> activeGroups = new IdentityHashMap<>();
    private static volatile Set<CreativeModeTab> hiddenTabs = Collections.newSetFromMap(new IdentityHashMap<>());

    private CreateUnifiedTabRegistry() {}

    private static FamilySpec family(
            String displayName,
            String masterNamespace,
            String masterPath,
            String slug,
            Predicate<Identifier> matcher) {
        Identifier masterId = Identifier.fromNamespaceAndPath(masterNamespace, masterPath);
        Identifier allId = Identifier.fromNamespaceAndPath("oalgocraft_client", slug + "_all");
        TabGroup group = new TabGroup(
                masterId,
                allId,
                "oalgocraft_client.unified_tab." + slug + ".all",
                DEFAULT_PREV_KEY,
                DEFAULT_NEXT_KEY);
        return new FamilySpec(displayName, masterId, null, matcher, group);
    }

    // Minecraft Identifier namespaces are strictly lowercase per spec, avoiding repeated toLowerCase() churn.
    static boolean matchesNamespace(Identifier tabId, String expected) {
        return tabId != null && expected.equals(tabId.getNamespace());
    }

    static boolean matchesNamespaces(Identifier tabId, Set<String> namespaces) {
        return tabId != null && namespaces.contains(tabId.getNamespace());
    }

    static boolean matchesNamespacesOrPrefix(Identifier tabId, Set<String> namespaces, String prefix) {
        if (tabId == null) {
            return false;
        }
        String ns = tabId.getNamespace();
        return namespaces.contains(ns) || ns.startsWith(prefix);
    }

    static boolean matchesNamespacesOrPrefixes(
            Identifier tabId, Set<String> namespaces, String p1, String p2) {
        if (tabId == null) {
            return false;
        }
        String ns = tabId.getNamespace();
        return namespaces.contains(ns) || ns.startsWith(p1) || ns.startsWith(p2);
    }

    public static List<FamilySpec> getFamilies() {
        return FAMILIES;
    }

    public static void clear() {
        for (FamilySpec spec : FAMILIES) {
            spec.group().clear();
        }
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

    /** Atomically replaces the active master-tab map in one swap (avoids O(families) map copies). */
    public static void replaceActiveGroups(@Nullable Map<CreativeModeTab, TabGroup> nextGroups) {
        if (nextGroups == null || nextGroups.isEmpty()) {
            activeGroups = new IdentityHashMap<>();
            return;
        }
        activeGroups = new IdentityHashMap<>(nextGroups);
    }

    public static void clearGroup(TabGroup group) {
        group.clear();
        IdentityHashMap<CreativeModeTab, TabGroup> next = new IdentityHashMap<>(activeGroups);
        next.values().removeIf(g -> g == group);
        activeGroups = next;
    }

    public static @Nullable TabGroup updateGroupInPlace(
            TabGroup group,
            Identifier actualMasterId,
            @Nullable CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        return updateGroupInPlace(
                group, actualMasterId, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems, false);
    }

    /**
     * Fast path for {@code CreativeModeTabsMixin}, whose snapshot lists and merged
     * {@code ItemStackLinkedSet} are already filtered (non-null, non-empty) and deduplicated.
     */
    public static @Nullable TabGroup updateGroupInPlacePreDedup(
            TabGroup group,
            Identifier actualMasterId,
            @Nullable CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        return updateGroupInPlace(
                group, actualMasterId, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems, true);
    }

    private static @Nullable TabGroup updateGroupInPlace(
            TabGroup group,
            Identifier actualMasterId,
            @Nullable CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems,
            boolean preDeduplicated) {
        if (canonicalTab == null) {
            group.clear();
            return null;
        }
        boolean populated = group.update(
                actualMasterId, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems, preDeduplicated);
        return populated ? group : null;
    }

    public static void updateGroup(
            TabGroup group,
            Identifier actualMasterId,
            @Nullable CreativeModeTab canonicalTab,
            Collection<ItemStack> baseDisplayItems,
            List<FoldedTabInput> foldedInputs,
            Collection<ItemStack> mergedDisplayItems) {
        TabGroup populated = updateGroupInPlace(
                group, actualMasterId, canonicalTab, baseDisplayItems, foldedInputs, mergedDisplayItems);
        IdentityHashMap<CreativeModeTab, TabGroup> next = new IdentityHashMap<>(activeGroups);
        next.values().removeIf(g -> g == group);
        if (populated != null && canonicalTab != null) {
            next.put(canonicalTab, populated);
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

    private static List<ItemStack> copyPreDedupOrFilter(@Nullable Collection<ItemStack> source, boolean preDeduplicated) {
        if (source == null || source.isEmpty()) {
            return List.of();
        }
        if (preDeduplicated) {
            return List.copyOf(source);
        }
        return copyNonEmptyDeduplicated(source);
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
            if (isUsableIcon(icon)) {
                return icon;
            }
        } catch (Throwable ignored) {
            // Fall through to first usable item or master tab icon.
        }
        for (ItemStack candidate : fallbackItems) {
            if (isUsableIcon(candidate)) {
                return candidate;
            }
        }
        try {
            ItemStack fallback = canonicalTab.getIconItem();
            if (isUsableIcon(fallback)) {
                return fallback;
            }
        } catch (Throwable ignored) {
            // Fall through to guaranteed chest icon.
        }
        return new ItemStack(Items.CHEST);
    }

    private static boolean isUsableIcon(@Nullable ItemStack stack) {
        return stack != null && !stack.isEmpty() && !stack.is(Items.AIR) && !stack.is(Items.BARRIER);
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
