package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import com.latexcraft.v2.relic.RelicPedestalBlock.PedestalVariant;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Track G (v1.0.61) verification suite for the 5 sculpted 3D Boss Trophy Pedestals
 * ({@code obsidian_relic_pedestal}, {@code sovereign_crown_pedestal},
 * {@code broodmother_heart_pedestal}, {@code architect_core_pedestal},
 * {@code seraph_halo_pedestal}).
 */
class RelicPedestalsV3Test {

    private static final Set<String> REQUIRED_DISPLAY_SLOTS = Set.of(
            "gui", "ground", "fixed", "head",
            "firstperson_righthand", "firstperson_lefthand",
            "thirdperson_righthand", "thirdperson_lefthand"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path langFragmentPath;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v61_pedestals_lang.json");
    }

    @Test
    void standaloneRegistrationContractWiresAllFiveBlocksAndItemsCleanly() {
        assertEquals(5, ModRelicPedestalsV3.PEDESTAL_IDS.size());
        assertEquals(4, ModRelicPedestalsV3.PEDESTAL_TO_TROPHY_ID.size());
        assertEquals(10, RelicPedestalBlock.LIGHT_LEVEL);
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(RelicPedestalBlock.class),
                "RelicPedestalBlock must implement SimpleWaterloggedBlock");

        // Verify standalone register(Blocks, Items) succeeds without touching shared registries
        DeferredRegister.Blocks testBlocks = DeferredRegister.createBlocks(ModRelicPedestalsV3.MOD_ID);
        DeferredRegister.Items testItems = DeferredRegister.createItems(ModRelicPedestalsV3.MOD_ID);
        ModRelicPedestalsV3.RegisteredPedestals bundle = ModRelicPedestalsV3.register(testBlocks, testItems);
        assertEquals(5, bundle.allBlocks().size());
        assertEquals(5, bundle.allItems().size());
        assertEquals(5, testBlocks.getEntries().size());
        assertEquals(5, testItems.getEntries().size());

        // Verify variant metadata covers blank + all 4 Track E boss trophies 1:1
        assertEquals(5, PedestalVariant.values().length);
        for (PedestalVariant v : PedestalVariant.values()) {
            assertTrue(ModRelicPedestalsV3.PEDESTAL_IDS.contains(v.blockId()));
            assertNotNull(v.primaryParticle());
            assertNotNull(v.secondaryParticle());
            if (v.hasTrophy()) {
                assertTrue(ModBossTrophiesV3.TROPHY_IDS.contains(v.trophyItemId()),
                        "Unknown trophy mapping on variant " + v + ": " + v.trophyItemId());
            }
        }
    }

    @Test
    void allFive3DModelsBlockstatesItemsAndTexturesExistWithZeroZFighting() throws IOException {
        for (String id : ModRelicPedestalsV3.PEDESTAL_IDS) {
            // 1. Blockstate
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            JsonObject bs = parseJsonNoBom(bsPath);
            JsonObject variants = bs.getAsJsonObject("variants");
            assertNotNull(variants);
            for (String facing : List.of("facing=north", "facing=east", "facing=south", "facing=west")) {
                assertTrue(variants.has(facing), id + " blockstate missing " + facing);
            }

            // 2. 3D Block Model + zero Z-fighting + calibrated display slots + texture existence
            Path modelPath = assetsRoot.resolve("models/block/" + id + ".json");
            JsonObject model = parseJsonNoBom(modelPath);
            JsonObject textures = model.getAsJsonObject("textures");
            assertNotNull(textures);
            for (Map.Entry<String, JsonElement> te : textures.entrySet()) {
                String texRef = te.getValue().getAsString();
                assertTrue(texRef.startsWith("latexcraft:block/"), id + " unexpected texture ref: " + texRef);
                String stem = texRef.substring("latexcraft:block/".length());
                assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/block/" + stem + ".png")),
                        "Missing diffuse texture for " + stem);
                assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/block/" + stem + "_n.png")),
                        "Missing LabPBR _n texture for " + stem);
                assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/block/" + stem + "_s.png")),
                        "Missing LabPBR _s texture for " + stem);
            }

            JsonObject display = model.getAsJsonObject("display");
            assertNotNull(display, id + " missing calibrated display transforms");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), id + " missing display slot: " + slot);
            }

            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements);
            assertTrue(elements.size() >= 14 && elements.size() <= 32,
                    id + " element count outside studio range [14..32]: " + elements.size());
            assertZeroCoplanarZFighting(id, elements);

            // 3. MC 26.4 items/<id>.json + models/item/<id>.json
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertEquals("latexcraft:block/" + id, itemModel.get("parent").getAsString());
        }
    }

    @Test
    void blockLootTablesAndReversibleCraftingRecipesAreValidMc264() throws IOException {
        for (String id : ModRelicPedestalsV3.PEDESTAL_IDS) {
            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            JsonObject loot = parseJsonNoBom(lootPath);
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            JsonObject pool = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertEquals("minecraft:survives_explosion", pool.getAsJsonObject("condition").get("type").getAsString());
            assertEquals("latexcraft:" + id,
                    pool.getAsJsonArray("entries").get(0).getAsJsonObject().get("name").getAsString());
        }

        // Blank pedestal shaped recipe
        JsonObject blankRecipe = parseJsonNoBom(dataRoot.resolve("recipe/v61_obsidian_relic_pedestal.json"));
        assertEquals("minecraft:crafting_shaped", blankRecipe.get("type").getAsString());
        assertEquals("latexcraft:obsidian_relic_pedestal",
                blankRecipe.getAsJsonObject("result").get("id").getAsString());

        // 4 assembly + 4 reversible disassembly recipes
        for (Map.Entry<String, String> entry : ModRelicPedestalsV3.PEDESTAL_TO_TROPHY_ID.entrySet()) {
            String pedId = entry.getKey();
            String trophyId = entry.getValue();

            JsonObject asm = parseJsonNoBom(dataRoot.resolve("recipe/v61_" + pedId + ".json"));
            assertEquals("minecraft:crafting_shapeless", asm.get("type").getAsString());
            assertEquals("latexcraft:" + pedId, asm.getAsJsonObject("result").get("id").getAsString());
            JsonArray asmIngs = asm.getAsJsonArray("ingredients");
            assertEquals(2, asmIngs.size());

            JsonObject disasm = parseJsonNoBom(dataRoot.resolve("recipe/v61_" + pedId + "_disassemble.json"));
            assertEquals("minecraft:crafting_shapeless", disasm.get("type").getAsString());
            assertEquals("latexcraft:" + trophyId, disasm.getAsJsonObject("result").get("id").getAsString());
            JsonArray disIngs = disasm.getAsJsonArray("ingredients");
            assertEquals(1, disIngs.size());
            assertEquals("latexcraft:" + pedId, disIngs.get(0).getAsString());
        }
    }

    @Test
    void enItLangFragmentHas100PercentParityAndServerSideSafety() throws IOException {
        JsonObject lang = parseJsonNoBom(langFragmentPath);
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key parity mismatch");
        assertEquals(15, en.size(), "Expected 5 block names + 10 tooltip keys");

        for (String id : ModRelicPedestalsV3.PEDESTAL_IDS) {
            assertTrue(en.has("block.latexcraft." + id));
            assertTrue(en.has("tooltip.latexcraft." + id + ".lore"));
            assertTrue(en.has("tooltip.latexcraft." + id + ".usage"));
        }

        // Verify zero client imports in common relic package
        for (String file : List.of("ModRelicPedestalsV3.java", "RelicPedestalBlock.java", "RelicPedestalBlockItem.java")) {
            String src = Files.readString(
                    moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/" + file),
                    StandardCharsets.UTF_8
            );
            assertFalse(src.contains("net.minecraft.client."), "Client import leaked in " + file);
        }
    }

    private static void assertZeroCoplanarZFighting(String modelName, JsonArray elements) {
        int n = elements.size();
        double[][] mins = new double[n][3];
        double[][] maxs = new double[n][3];
        boolean[] rotated = new boolean[n];
        for (int i = 0; i < n; i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            JsonArray f = el.getAsJsonArray("from");
            JsonArray t = el.getAsJsonArray("to");
            rotated[i] = el.has("rotation");
            for (int a = 0; a < 3; a++) {
                mins[i][a] = f.get(a).getAsDouble();
                maxs[i][a] = t.get(a).getAsDouble();
                assertTrue(mins[i][a] < maxs[i][a], modelName + "[" + i + "] degenerate box");
            }
        }
        for (int i = 0; i < n; i++) {
            if (rotated[i]) {
                continue;
            }
            for (int j = i + 1; j < n; j++) {
                if (rotated[j]) {
                    continue;
                }
                double ox = Math.min(maxs[i][0], maxs[j][0]) - Math.max(mins[i][0], mins[j][0]);
                double oy = Math.min(maxs[i][1], maxs[j][1]) - Math.max(mins[i][1], mins[j][1]);
                double oz = Math.min(maxs[i][2], maxs[j][2]) - Math.max(mins[i][2], mins[j][2]);
                assertFalse(ox > 0.01 && oy > 0.01 && oz > 0.01,
                        modelName + ": intersecting elements #" + i + " and #" + j);
                double[] ov = {ox, oy, oz};
                for (int ax = 0; ax < 3; ax++) {
                    int o1 = (ax + 1) % 3;
                    int o2 = (ax + 2) % 3;
                    if (ov[o1] > 0.01 && ov[o2] > 0.01) {
                        assertTrue(Math.abs(mins[i][ax] - mins[j][ax]) > 0.05,
                                modelName + ": coplanar min-face Z-fight axis " + ax + " between #" + i + " and #" + j);
                        assertTrue(Math.abs(maxs[i][ax] - maxs[j][ax]) > 0.05,
                                modelName + ": coplanar max-face Z-fight axis " + ax + " between #" + i + " and #" + j);
                    }
                }
            }
        }
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing required JSON: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(
                bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path
        );
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
