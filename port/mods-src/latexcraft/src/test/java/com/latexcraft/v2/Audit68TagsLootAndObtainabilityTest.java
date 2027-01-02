package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Phase 2 Audit 68 regression suite ({@code fix68/tags-loot-lang-docs}) locking down:
 * <ul>
 *   <li>P0-1: All 68 previously missing {@code .requiresCorrectToolForDrops()} blocks in
 *       {@code mineable/pickaxe.json} + obsidian-tier machines/altars/pedestals in
 *       {@code needs_iron_tool.json}.</li>
 *   <li>P0-2: Vanilla item enchantability tags ({@code swords.json},
 *       {@code enchantable/durability.json}, and all 4 armor slot tags with
 *       {@code sovereign_abyssal_*} preserved at index {@code 0}).</li>
 *   <li>P1-1: Exact 1:1 parity between vanilla building/wood block tags and item tags
 *       ({@code planks}, {@code fences}, {@code fence_gates}, {@code logs}, {@code leaves},
 *       {@code doors}, {@code slabs}, {@code stairs}, {@code walls}).</li>
 *   <li>P1-2: {@code st_andrews_cross.json} {@code half=lower} guard and
 *       {@code latex_tree_fruit_block.json} Silk Touch obtainability branch (native MC 26.4).</li>
 *   <li>P1-3, P1-4, P2-1..3: {@code en_us.json}/{@code it_it.json} parity,
 *       {@code latex_vacbed.occupied}, updated advancement descriptions, reframed early Codex
 *       counts, and Italian localization polish.</li>
 * </ul>
 */
class Audit68TagsLootAndObtainabilityTest {

    private static final List<String> REQUIRED_68_PICKAXE_BLOCKS = List.of(
            "latexcraft:latex_resonance_beacon",
            "latexcraft:amethyst_crystal_anvil",
            "latexcraft:obsidian_portal_waystone",
            "latexcraft:velvet_alchemy_cauldron",
            "latexcraft:sovereign_summon_altar",
            "latexcraft:obsidian_relic_pedestal",
            "latexcraft:sovereign_crown_pedestal",
            "latexcraft:broodmother_heart_pedestal",
            "latexcraft:architect_core_pedestal",
            "latexcraft:seraph_halo_pedestal",
            "latexcraft:empress_diadem_pedestal",
            "latexcraft:colossus_heart_pedestal",
            "latexcraft:behemoth_fang_pedestal",
            "latexcraft:matriarch_crown_pedestal",
            "latexcraft:obsidian_resonance_obelisk",
            "latexcraft:gilded_obsidian_stairs",
            "latexcraft:gilded_obsidian_slab",
            "latexcraft:gilded_obsidian_wall",
            "latexcraft:gilded_obsidian_door",
            "latexcraft:gilded_obsidian_trapdoor",
            "latexcraft:velvet_obsidian_stairs",
            "latexcraft:velvet_obsidian_slab",
            "latexcraft:amethyst_crystal_stairs",
            "latexcraft:amethyst_crystal_slab",
            "latexcraft:amethyst_crystal_wall",
            "latexcraft:chrome_airlock_door",
            "latexcraft:rose_stained_glass_window",
            "latexcraft:violet_stained_glass_window",
            "latexcraft:obsidian_gargoyle_statue",
            "latexcraft:latex_crystal_chandelier",
            "latexcraft:crimson_crystal_brazier",
            "latexcraft:amethyst_crystal_brazier",
            "latexcraft:carved_obsidian_arch_trim",
            "latexcraft:gilded_basalt_candelabra",
            "latexcraft:gilded_obsidian_bricks",
            "latexcraft:gilded_obsidian_pillar",
            "latexcraft:chiseled_sovereign_basalt",
            "latexcraft:rose_crystal_mosaic_tile",
            "latexcraft:cyan_circuit_panel_block",
            "latexcraft:glowing_goo_glass_tank_block",
            "latexcraft:obsidian_balustrade_railing",
            "latexcraft:sculpted_rose_urn",
            "latexcraft:obsidian_brazier_obelisk",
            "latexcraft:velvet_banner_pillar",
            "latexcraft:chrome_eagle_banner",
            "latexcraft:abyssal_tentacle_fountain",
            "latexcraft:crystal_resonance_bell",
            "latexcraft:chrome_jukebox_console",
            "latexcraft:obsidian_fireplace_hearth",
            "latexcraft:crystal_prism_lamp",
            "latexcraft:latex_fountain_basin",
            "latexcraft:chrome_observation_monitor",
            "latexcraft:latex_holo_projector",
            "latexcraft:industrial_pressure_gauge",
            "latexcraft:neon_containment_sign",
            "latexcraft:obsidian_sovereign_throne",
            "latexcraft:chrome_lab_desk",
            "latexcraft:glossy_display_plinth",
            "latexcraft:volcanic_obsidian_vent_cap",
            "latexcraft:luminous_amber_stalagmite",
            "latexcraft:iridescent_obsidian_pillar",
            "latexcraft:cracked_rose_quartz_basalt",
            "latexcraft:luminous_crystal_lantern_post",
            "latexcraft:glowing_resin_geode_bud",
            "latexcraft:obsidian_crystal_step_stone",
            "latexcraft:iridescent_obsidian_pillar_rock",
            "latexcraft:cracked_amethyst_basalt",
            "latexcraft:mossy_rubber_slate"
    );

    private static final List<String> ALL_15_MELEE_WEAPONS = List.of(
            "latexcraft:rubber_steel_blade",
            "latexcraft:rubber_steel_maul",
            "latexcraft:rubber_steel_baton",
            "latexcraft:latex_whip",
            "latexcraft:cult_goo_glaive",
            "latexcraft:sovereign_abyssal_whip",
            "latexcraft:broodmother_crystal_fang",
            "latexcraft:architect_arc_lance",
            "latexcraft:seraph_crimson_glaive",
            "latexcraft:empress_obsidian_scepter",
            "latexcraft:colossus_vulcan_hammer",
            "latexcraft:behemoth_abyssal_trident",
            "latexcraft:matriarch_prismatic_staff",
            "latexcraft:archon_eclipse_scythe",
            "latexcraft:hydra_velvet_glaive"
    );

    private static final List<String> DURABILITY_ITEMS = List.of(
            "latexcraft:sovereign_crystal_bow",
            "latexcraft:latex_gloves",
            "latexcraft:goo_sprayer",
            "latexcraft:rubber_rope_launcher",
            "latexcraft:latex_collar",
            "latexcraft:reinforced_collar"
    );

    private static Path resRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path dataMcRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        resRoot = cursor.resolve("src/main/resources");
        assetsRoot = resRoot.resolve("assets/latexcraft");
        dataLcRoot = resRoot.resolve("data/latexcraft");
        dataMcRoot = resRoot.resolve("data/minecraft");
    }

    @Test
    void all68RequiresCorrectToolBlocksAreInPickaxeTagAndObsidianTierInNeedsIronTool() throws IOException {
        assertEquals(68, REQUIRED_68_PICKAXE_BLOCKS.size());
        JsonObject pickObj = readJsonNoBom(dataMcRoot.resolve("tags/block/mineable/pickaxe.json"));
        assertFalse(pickObj.get("replace").getAsBoolean());
        Set<String> pickSet = toStringSet(pickObj.getAsJsonArray("values"));

        for (String id : REQUIRED_68_PICKAXE_BLOCKS) {
            assertTrue(pickSet.contains(id), "Missing .requiresCorrectToolForDrops() block in mineable/pickaxe.json: " + id);
            String path = id.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataLcRoot.resolve("loot_table/blocks/" + path + ".json")),
                    "Pickaxe tag references non-existent block loot table: " + id);
        }

        // Verify all entries in pickaxe.json are valid latexcraft blocks (zero typos)
        for (String id : pickSet) {
            assertTrue(id.startsWith("latexcraft:"), "Unexpected namespace in pickaxe.json: " + id);
            String path = id.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataLcRoot.resolve("loot_table/blocks/" + path + ".json")),
                    "Unknown block in mineable/pickaxe.json: " + id);
        }

        JsonObject ironObj = readJsonNoBom(dataMcRoot.resolve("tags/block/needs_iron_tool.json"));
        assertFalse(ironObj.get("replace").getAsBoolean());
        Set<String> ironSet = toStringSet(ironObj.getAsJsonArray("values"));
        for (String obsidianTier : List.of(
                "latexcraft:latex_resonance_beacon",
                "latexcraft:amethyst_crystal_anvil",
                "latexcraft:obsidian_portal_waystone",
                "latexcraft:velvet_alchemy_cauldron",
                "latexcraft:sovereign_summon_altar",
                "latexcraft:obsidian_resonance_obelisk",
                "latexcraft:obsidian_relic_pedestal",
                "latexcraft:sovereign_crown_pedestal",
                "latexcraft:archon_halo_pedestal",
                "latexcraft:hydra_crown_pedestal"
        )) {
            assertTrue(ironSet.contains(obsidianTier), "Missing obsidian-tier block in needs_iron_tool.json: " + obsidianTier);
        }
    }

    @Test
    void enchantabilityTagsCoverAll15MeleeWeaponsDurabilityItemsAnd15ArmorsWithSovereignAtIndexZero()
            throws IOException {
        JsonObject swords = readJsonNoBom(dataMcRoot.resolve("tags/item/swords.json"));
        assertFalse(swords.get("replace").getAsBoolean());
        Set<String> swordSet = toStringSet(swords.getAsJsonArray("values"));
        assertTrue(swordSet.containsAll(ALL_15_MELEE_WEAPONS),
                "minecraft:item/swords.json must retain all 15 v1/v2 melee weapons");
        for (String id : swordSet) {
            assertValidItemDef(id);
        }

        JsonObject dur = readJsonNoBom(dataMcRoot.resolve("tags/item/enchantable/durability.json"));
        assertFalse(dur.get("replace").getAsBoolean());
        Set<String> durSet = toStringSet(dur.getAsJsonArray("values"));
        for (String id : DURABILITY_ITEMS) {
            assertTrue(durSet.contains(id), "Missing durability item in enchantable/durability.json: " + id);
            assertValidItemDef(id);
        }

        Map<String, List<String>> expectedArmors = Map.of(
                "head_armor", List.of(
                        "latexcraft:sovereign_abyssal_helmet",
                        "latexcraft:rubber_steel_helmet",
                        "latexcraft:gas_mask",
                        "latexcraft:tactical_gas_mask"
                ),
                "chest_armor", List.of(
                        "latexcraft:sovereign_abyssal_chestplate",
                        "latexcraft:rubber_steel_chestplate",
                        "latexcraft:latex_catsuit_chest",
                        "latexcraft:latex_harness"
                ),
                "leg_armor", List.of(
                        "latexcraft:sovereign_abyssal_leggings",
                        "latexcraft:rubber_steel_leggings",
                        "latexcraft:latex_catsuit_leggings"
                ),
                "foot_armor", List.of(
                        "latexcraft:sovereign_abyssal_boots",
                        "latexcraft:rubber_steel_boots",
                        "latexcraft:latex_boots",
                        "latexcraft:latex_heels"
                )
        );

        for (Map.Entry<String, List<String>> entry : expectedArmors.entrySet()) {
            JsonObject tag = readJsonNoBom(dataMcRoot.resolve("tags/item/" + entry.getKey() + ".json"));
            assertFalse(tag.get("replace").getAsBoolean());
            JsonArray arr = tag.getAsJsonArray("values");
            assertEquals(entry.getValue().get(0), arr.get(0).getAsString(),
                    entry.getKey() + " must keep sovereign_abyssal_* at index 0 for SovereignArmorV5Test");
            Set<String> actual = toStringSet(arr);
            for (String itemId : entry.getValue()) {
                assertTrue(actual.contains(itemId), entry.getKey() + " missing armor/wearable: " + itemId);
                assertValidItemDef(itemId);
            }
        }
    }

    @Test
    void vanillaBuildingAndWoodItemTagsMatchBlockTagsOneToOne() throws IOException {
        for (String tagName : List.of(
                "planks", "fences", "fence_gates", "logs", "leaves", "doors", "slabs", "stairs", "walls"
        )) {
            JsonObject bTag = readJsonNoBom(dataMcRoot.resolve("tags/block/" + tagName + ".json"));
            JsonObject iTag = readJsonNoBom(dataMcRoot.resolve("tags/item/" + tagName + ".json"));
            assertFalse(iTag.get("replace").getAsBoolean(), "item/" + tagName + " must set replace=false");
            Set<String> bVals = toStringSet(bTag.getAsJsonArray("values"));
            Set<String> iVals = toStringSet(iTag.getAsJsonArray("values"));
            assertEquals(bVals, iVals, "item/" + tagName + ".json drifted from block/" + tagName + ".json");
            for (String id : iVals) {
                assertValidItemDef(id);
            }
        }
    }

    @Test
    void stAndrewsCrossHalfLowerAndLatexTreeFruitSilkTouchLootTablesAreValidMc264() throws IOException {
        Path crossPath = dataLcRoot.resolve("loot_table/blocks/st_andrews_cross.json");
        String crossRaw = Files.readString(crossPath, StandardCharsets.UTF_8);
        assertFalse(crossRaw.contains("\"conditions\""), "Legacy plural 'conditions' in st_andrews_cross.json");
        assertFalse(crossRaw.contains("\"functions\""), "Legacy plural 'functions' in st_andrews_cross.json");
        JsonObject cross = readJsonNoBom(crossPath);
        assertEquals("latexcraft:blocks/st_andrews_cross", cross.get("random_sequence").getAsString());
        JsonObject crossEntry = cross.getAsJsonArray("pools").get(0).getAsJsonObject()
                .getAsJsonArray("entries").get(0).getAsJsonObject();
        JsonObject cond = crossEntry.getAsJsonObject("condition");
        assertNotNull(cond, "st_andrews_cross.json entry missing match_block condition");
        assertEquals("minecraft:match_block", cond.get("type").getAsString());
        assertEquals("latexcraft:st_andrews_cross", cond.get("blocks").getAsString());
        assertEquals("lower", cond.getAsJsonObject("state").get("half").getAsString());

        Path fruitPath = dataLcRoot.resolve("loot_table/blocks/latex_tree_fruit_block.json");
        String fruitRaw = Files.readString(fruitPath, StandardCharsets.UTF_8);
        assertFalse(fruitRaw.contains("\"conditions\""), "Legacy plural 'conditions' in latex_tree_fruit_block.json");
        assertFalse(fruitRaw.contains("\"functions\""), "Legacy plural 'functions' in latex_tree_fruit_block.json");
        JsonObject fruit = readJsonNoBom(fruitPath);
        assertEquals("latexcraft:blocks/latex_tree_fruit_block", fruit.get("random_sequence").getAsString());
        JsonObject alt = fruit.getAsJsonArray("pools").get(0).getAsJsonObject()
                .getAsJsonArray("entries").get(0).getAsJsonObject();
        assertEquals("minecraft:alternatives", alt.get("type").getAsString());
        JsonArray children = alt.getAsJsonArray("children");
        assertEquals(2, children.size());

        JsonObject silkChild = children.get(0).getAsJsonObject();
        assertEquals("latexcraft:latex_tree_fruit_block", silkChild.get("name").getAsString());
        assertEquals("minecraft:tool/can_silk_touch", silkChild.get("condition").getAsString());

        JsonObject harvestChild = children.get(1).getAsJsonObject();
        assertEquals("latexcraft:processed_latex_orb", harvestChild.get("name").getAsString());
        assertEquals("2", harvestChild.getAsJsonObject("condition").getAsJsonObject("state").get("age").getAsString());
    }

    @Test
    void langFilesHaveParityVacbedOccupiedUpdatedAdvancementsReframedCodexAndCleanItalian() throws IOException {
        JsonObject en = readJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject it = readJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");

        // P1-3: Updated advancement descriptions
        assertTrue(en.get("advancement.latexcraft.visit_all_latex_biomes.description").getAsString().contains("10"));
        assertTrue(it.get("advancement.latexcraft.visit_all_latex_biomes.description").getAsString().contains("10"));
        assertTrue(en.get("advancement.latexcraft.hang_dimension_painting.description").getAsString().contains("12"));
        assertTrue(it.get("advancement.latexcraft.hang_dimension_painting.description").getAsString().contains("12"));

        // P1-4: Missing latex_vacbed.occupied key
        assertTrue(en.has("block.latexcraft.latex_vacbed.occupied"));
        assertTrue(it.has("block.latexcraft.latex_vacbed.occupied"));
        assertNotEquals(
                en.get("block.latexcraft.latex_vacbed.occupied").getAsString(),
                it.get("block.latexcraft.latex_vacbed.occupied").getAsString()
        );

        // P2-2 & P2-3: Clean Italian terminology
        assertEquals("Falcione serafico scatta", it.get("subtitles.latexcraft.v3_seraph_dash").getAsString());
        assertTrue(it.get("tooltip.latexcraft.catsuit.perk").getAsString().contains("gambali"));
        assertFalse(it.get("tooltip.latexcraft.catsuit.perk").getAsString().toLowerCase().contains("leggings"));

        for (Map.Entry<String, JsonElement> e : it.entrySet()) {
            String val = e.getValue().getAsString();
            assertFalse(val.contains("Dimensione del Latex"),
                    "Unstandardized 'Dimensione del Latex' remains in it_it.json key " + e.getKey());
            assertFalse(val.contains("Glaive serafico"),
                    "Untranslated 'Glaive serafico' remains in it_it.json key " + e.getKey());
        }

        // P2-1: Reframed early Codex absolute counts
        assertFalse(en.get("codex.latexcraft.ch.dimension.sub").getAsString().contains("6 Biomes"));
        assertFalse(en.get("codex.latexcraft.s13.l.title").getAsString().contains("6 Surreal"));
        assertFalse(en.get("codex.latexcraft.s13.r.tip").getAsString().contains("All 6"));
        assertFalse(en.get("codex.latexcraft.s24.l.body").getAsString().contains("all 6 biomes"));
        assertFalse(en.get("codex.latexcraft.s38.l.tip").getAsString().contains("all 10 biomes"));
        assertFalse(en.get("codex.latexcraft.s45.r.tip").getAsString().contains("All 100"));
        assertFalse(en.get("codex.latexcraft.s49.r.tip").getAsString().contains("All 112"));
        assertFalse(en.get("codex.latexcraft.s52.r.title").getAsString().contains("55 Species"));
        assertFalse(en.get("codex.latexcraft.s53.r.tip").getAsString().contains("All 125"));
    }

    private static void assertValidItemDef(String namespacedId) {
        assertTrue(namespacedId.startsWith("latexcraft:"), "Unexpected namespace: " + namespacedId);
        String stem = namespacedId.substring("latexcraft:".length());
        assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                "Tag references missing MC 26.4 item def: " + namespacedId);
    }

    private static Set<String> toStringSet(JsonArray arr) {
        Set<String> out = new HashSet<>();
        for (JsonElement el : arr) {
            assertTrue(out.add(el.getAsString()), "Duplicate tag entry: " + el.getAsString());
        }
        return out;
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
