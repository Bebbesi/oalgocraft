package com.latexcraft.v3.ore.minerals;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for all 12 LatexCraft-exclusive V3 ores and minerals
 * ({@code lc1-new-minerals}): registry completeness, dedicated-server safety, LabPBR 1.3 and 3x3
 * seamless texture invariants, MC 26.4 Fortune/Silk-Touch loot tables, recipes, depth-stratified
 * zero-vanilla-stone worldgen, biome modifiers, and V3 fragment compliance.
 */
class NewMineralsV3Test {

    private static Path projectRoot;
    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateProject() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                resourcesRoot = cursor.resolve("src/main/resources");
                assetsRoot = resourcesRoot.resolve("assets/latexcraft");
                dataRoot = resourcesRoot.resolve("data/latexcraft");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root");
        ModNewMineralsV3.init();
    }

    @Test
    void twelveExclusiveMineralsAndExactRegistryCounts() {
        assertEquals(12, ModNewMineralsV3.ALL_MINERALS.size(), "Expected exactly 12 new minerals");
        assertEquals(12, ModNewMineralsV3.VULCANIZED_ORE_IDS.size());
        assertEquals(12, ModNewMineralsV3.ABYSSAL_ORE_IDS.size());
        assertEquals(24, ModNewMineralsV3.ORE_BLOCK_IDS.size());
        assertEquals(12, ModNewMineralsV3.STORAGE_BLOCK_IDS.size());
        assertEquals(5, ModNewMineralsV3.RAW_STORAGE_BLOCK_IDS.size());
        assertEquals(41, ModNewMineralsV3.ALL_BLOCK_IDS.size());
        assertEquals(37, ModNewMineralsV3.STANDALONE_ITEM_IDS.size());
        assertEquals(78, ModNewMineralsV3.ALL_ITEM_IDS.size());
        assertEquals(24, ModNewMineralsV3.WORLDGEN_FEATURE_IDS.size());
        assertEquals(3, ModNewMineralsV3.BIOME_MODIFIER_IDS.size());

        Set<String> blockPaths = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModNewMineralsV3.BLOCKS.getEntries()) {
            assertEquals(ModIds.MOD_ID, h.getId().getNamespace());
            assertTrue(ModIds.isValidPath(h.getId().getPath()), "Invalid block path: " + h.getId());
            assertTrue(blockPaths.add(h.getId().getPath()), "Duplicate V3 mineral block: " + h.getId());
            assertFalse(ModIds.BLOCK_IDS.contains(h.getId().getPath()),
                    "V3 mineral block collided with v1 ModIds: " + h.getId());
        }
        assertEquals(Set.copyOf(ModNewMineralsV3.ALL_BLOCK_IDS), blockPaths);

        Set<String> itemPaths = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModNewMineralsV3.ITEMS.getEntries()) {
            assertEquals(ModIds.MOD_ID, h.getId().getNamespace());
            assertTrue(ModIds.isValidPath(h.getId().getPath()), "Invalid item path: " + h.getId());
            assertTrue(itemPaths.add(h.getId().getPath()), "Duplicate V3 mineral item: " + h.getId());
            assertFalse(ModIds.STANDALONE_ITEM_IDS.contains(h.getId().getPath()),
                    "V3 mineral item collided with v1 ModIds: " + h.getId());
        }
        assertEquals(Set.copyOf(ModNewMineralsV3.ALL_ITEM_IDS), itemPaths);

        for (MineralSpec spec : ModNewMineralsV3.ALL_MINERALS) {
            assertEquals(spec, MineralSpec.byId(spec.id()));
            ModNewMineralsV3.MineralHolders holders = ModNewMineralsV3.holdersOf(spec);
            assertNotNull(holders.vulcanizedOre());
            assertNotNull(holders.abyssalOre());
            assertNotNull(holders.storageBlock());
            assertTrue(spec.oreDropMin() >= 1 && spec.oreDropMax() >= spec.oreDropMin());
            assertTrue(spec.xpMin() >= 0 && spec.xpMax() >= spec.xpMin());
            assertTrue(spec.minY() < spec.maxY() && spec.minY() >= -64 && spec.maxY() <= 320);
            assertTrue(spec.catalystPotency() > 0f && spec.elastomerConductivity() > 0f);
            assertFalse(spec.standaloneItems().isEmpty());
        }
    }

    @Test
    void commonJavaSourcesAreStrictlyDedicatedServerSafe() throws IOException {
        Path pkgDir = projectRoot.resolve("src/main/java/com/latexcraft/v3/ore/minerals");
        assertTrue(Files.isDirectory(pkgDir));
        List<Path> javaFiles;
        try (Stream<Path> walk = Files.walk(pkgDir)) {
            javaFiles = walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .toList();
        }
        assertEquals(4, javaFiles.size(), "Expected 4 Java classes in v3.ore.minerals");
        for (Path jf : javaFiles) {
            String src = Files.readString(jf, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), "Client import in " + jf.getFileName());
            assertFalse(src.contains("com.mojang.blaze3d"), "Blaze3D import in " + jf.getFileName());
            assertFalse(src.contains("Minecraft.getInstance"), "Minecraft.getInstance in " + jf.getFileName());
        }
    }

    @Test
    void allBlockAndItemAssetsModelsAndLabPbrTexturesPassQualityInvariants() throws IOException {
        Path blockTexDir = assetsRoot.resolve("textures/block");
        Path itemTexDir = assetsRoot.resolve("textures/item");

        for (String blockId : ModNewMineralsV3.ALL_BLOCK_IDS) {
            // Blockstate, block model, item model, MC 26.4 client item definition
            JsonObject bs = parseJsonNoBom(assetsRoot.resolve("blockstates/" + blockId + ".json"));
            assertTrue(bs.has("variants"), "Missing variants in blockstate " + blockId);
            JsonObject bm = parseJsonNoBom(assetsRoot.resolve("models/block/" + blockId + ".json"));
            assertEquals("latexcraft:block/" + blockId, bm.getAsJsonObject("textures").get("all").getAsString());
            JsonObject im = parseJsonNoBom(assetsRoot.resolve("models/item/" + blockId + ".json"));
            assertEquals("latexcraft:block/" + blockId, im.get("parent").getAsString());
            JsonObject ci = parseJsonNoBom(assetsRoot.resolve("items/" + blockId + ".json"));
            assertEquals("latexcraft:item/" + blockId, ci.getAsJsonObject("model").get("model").getAsString());

            // 64x64 LabPBR 1.3 triplet (diffuse + _n + _s)
            BufferedImage diff = ImageIO.read(blockTexDir.resolve(blockId + ".png").toFile());
            BufferedImage norm = ImageIO.read(blockTexDir.resolve(blockId + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(blockTexDir.resolve(blockId + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse PNG: " + blockId);
            assertNotNull(norm, "Missing _n PNG: " + blockId);
            assertNotNull(spec, "Missing _s PNG: " + blockId);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            // Wrap seam bounds (strictly below SeamlessTilingAndLabPbrAuditTest thresholds)
            double dx = edgeMeanDiffRgb(diff, true);
            double dy = edgeMeanDiffRgb(diff, false);
            assertTrue(dx < 8.0 && dy < 8.0, blockId + " diffuse wrap seam too high: dx=" + dx + " dy=" + dy);
            double sdx = edgeMeanDiffRgba(spec, true);
            double sdy = edgeMeanDiffRgba(spec, false);
            assertTrue(sdx < 8.0 && sdy < 8.0, blockId + "_s wrap seam too high: sdx=" + sdx + " sdy=" + sdy);

            // LabPBR _n & _s physics checks
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 90 && nR <= 166, blockId + "_n R out of bounds: " + nR);
                    assertTrue(nG >= 90 && nG <= 166, blockId + "_n G out of bounds: " + nG);
                    assertTrue(nB >= 128, blockId + "_n AO < 128: " + nB);
                    assertTrue(nA >= 1, blockId + "_n POM height 0");

                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    assertTrue(sA >= 1, blockId + "_s alpha 0");
                    assertTrue(sG != 255, blockId + "_s invalid G=255");
                    if (sG >= 230) {
                        assertTrue(sR <= 210, blockId + "_s metallic smoothness > 210: " + sR);
                    } else {
                        assertTrue(sR <= 245, blockId + "_s dielectric smoothness > 245: " + sR);
                    }
                }
            }
        }

        // All 37 standalone items: model, client item def, crisp 32x32 PNG with 0 transparent RGB leaks
        for (String itemId : ModNewMineralsV3.STANDALONE_ITEM_IDS) {
            JsonObject im = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("latexcraft:item/" + itemId, im.getAsJsonObject("textures").get("layer0").getAsString());
            JsonObject ci = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            assertEquals("latexcraft:item/" + itemId, ci.getAsJsonObject("model").get("model").getAsString());

            BufferedImage icon = ImageIO.read(itemTexDir.resolve(itemId + ".png").toFile());
            assertNotNull(icon, "Missing item PNG: " + itemId);
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            int opaqueCount = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = icon.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a == 0) {
                        assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in item " + itemId);
                    } else {
                        opaqueCount++;
                    }
                }
            }
            assertTrue(opaqueCount >= 80, "Item sprite too sparse: " + itemId + " (" + opaqueCount + " px)");
        }
    }

    @Test
    void allLootTablesEnforceMc264SchemaWithFortuneAndSilkTouchOnOres() throws IOException {
        Path lootDir = dataRoot.resolve("loot_table/blocks");
        for (String blockId : ModNewMineralsV3.ALL_BLOCK_IDS) {
            Path p = lootDir.resolve(blockId + ".json");
            assertTrue(Files.isRegularFile(p), "Missing loot table for " + blockId);
            String raw = readUtf8NoBom(p);
            assertFalse(raw.contains("\"functions\""), "Legacy plural functions key in " + blockId);
            assertFalse(raw.contains("\"conditions\""), "Legacy plural conditions key in " + blockId);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("latexcraft:blocks/" + blockId, obj.get("random_sequence").getAsString());

            if (ModNewMineralsV3.ORE_BLOCK_IDS.contains(blockId)) {
                assertTrue(raw.contains("minecraft:tool/can_silk_touch"), "Ore missing Silk Touch: " + blockId);
                assertTrue(raw.contains("minecraft:apply_bonus"), "Ore missing Fortune bonus: " + blockId);
                assertTrue(raw.contains("minecraft:ore_drops"), "Ore missing ore_drops formula: " + blockId);
                assertTrue(raw.contains("minecraft:explosion_decay"), "Ore missing explosion_decay: " + blockId);
            }
        }
    }

    @Test
    void recipeNetworkCoversSmeltingBlastingCompactionAndSynergyWithValidRefs() throws IOException {
        Path recipeDir = dataRoot.resolve("recipe");
        List<Path> v3MinRecipes;
        try (Stream<Path> walk = Files.list(recipeDir)) {
            v3MinRecipes = walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().startsWith("v3_min_")
                            && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
        assertTrue(v3MinRecipes.size() >= 130, "Expected >= 130 mineral recipes, found " + v3MinRecipes.size());

        Set<String> knownItems = new HashSet<>(ModNewMineralsV3.ALL_ITEM_IDS);
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.getFileName().toString().endsWith(".json"))
                    .forEach(p -> knownItems.add(p.getFileName().toString().replace(".json", "")));
        }

        int smelting = 0, blasting = 0, shaped = 0, shapeless = 0;
        List<String> brokenRefs = new ArrayList<>();

        for (Path rp : v3MinRecipes) {
            JsonObject obj = parseJsonNoBom(rp);
            String type = obj.get("type").getAsString();
            switch (type) {
                case "minecraft:smelting" -> smelting++;
                case "minecraft:blasting" -> blasting++;
                case "minecraft:crafting_shaped" -> shaped++;
                case "minecraft:crafting_shapeless" -> shapeless++;
                default -> brokenRefs.add(rp.getFileName() + ": unexpected type " + type);
            }
            String resultId = obj.getAsJsonObject("result").get("id").getAsString();
            if (resultId.startsWith("latexcraft:")) {
                String path = resultId.substring("latexcraft:".length());
                if (!knownItems.contains(path)) {
                    brokenRefs.add(rp.getFileName() + " unknown result: " + resultId);
                }
            }
            if (obj.has("ingredient") && obj.get("ingredient").isJsonPrimitive()) {
                checkItemRef(rp.getFileName().toString(), obj.get("ingredient").getAsString(), knownItems, brokenRefs);
            }
            if (obj.has("ingredients")) {
                for (JsonElement el : obj.getAsJsonArray("ingredients")) {
                    if (el.isJsonPrimitive()) {
                        checkItemRef(rp.getFileName().toString(), el.getAsString(), knownItems, brokenRefs);
                    }
                }
            }
            if (obj.has("key")) {
                for (Map.Entry<String, JsonElement> e : obj.getAsJsonObject("key").entrySet()) {
                    if (e.getValue().isJsonPrimitive()) {
                        checkItemRef(rp.getFileName().toString(), e.getValue().getAsString(), knownItems, brokenRefs);
                    }
                }
            }
        }

        assertEquals(List.of(), brokenRefs, "Broken mineral recipe references");
        assertTrue(smelting >= 40 && blasting >= 40, "Expected full smelting+blasting coverage");
        assertEquals(smelting, blasting, "Every mineral smelting recipe must have a matching blasting recipe");
        assertTrue(shaped >= 25 && shapeless >= 20, "Expected compaction, sub-form, and LatexCraft synergy recipes");
    }

    @Test
    void worldgenFeaturesBiomeModifiersAndReplaceablesHaveZeroVanillaStone() throws IOException {
        // 1. Exclusive replaceables tags: 100% Latex Dimension rock, 0 vanilla stone/deepslate/blackstone
        for (String tagName : List.of(
                ModNewMineralsV3.VULCANIZED_ORE_REPLACEABLES_TAG,
                ModNewMineralsV3.ABYSSAL_ORE_REPLACEABLES_TAG
        )) {
            JsonObject tag = parseJsonNoBom(dataRoot.resolve("tags/block/" + tagName + ".json"));
            JsonArray values = tag.getAsJsonArray("values");
            assertTrue(values.size() >= 6, "Replaceables tag too small: " + tagName);
            for (JsonElement el : values) {
                String blockRef = el.getAsString();
                assertTrue(blockRef.startsWith("latexcraft:"),
                        "Non-LatexCraft block in " + tagName + ": " + blockRef);
            }
        }

        // 2. All 24 configured + 24 placed features
        Set<String> allPlacedIds = new HashSet<>();
        int minDepthObserved = Integer.MAX_VALUE;
        int maxDepthObserved = Integer.MIN_VALUE;

        for (String fid : ModNewMineralsV3.WORLDGEN_FEATURE_IDS) {
            JsonObject cfg = parseJsonNoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertEquals("minecraft:ore", cfg.get("type").getAsString());
            JsonArray targets = cfg.getAsJsonArray("targets");
            assertEquals(2, targets.size(), "Each ore feature must target both vulcanized and abyssal rock: " + fid);
            for (JsonElement te : targets) {
                JsonObject tObj = te.getAsJsonObject();
                String state = tObj.get("state").getAsString();
                assertTrue(state.startsWith("latexcraft:"), "Vanilla ore leaked into " + fid + ": " + state);
                assertTrue(ModNewMineralsV3.ORE_BLOCK_IDS.contains(state.substring("latexcraft:".length())),
                        "Unexpected ore state in " + fid + ": " + state);
                String tag = tObj.getAsJsonObject("target").get("tag").getAsString();
                assertTrue(tag.equals("latexcraft:v3_vulcanized_ore_replaceables")
                        || tag.equals("latexcraft:v3_abyssal_ore_replaceables"),
                        "Unexpected replaceable tag in " + fid + ": " + tag);
            }

            JsonObject pf = parseJsonNoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            assertEquals("latexcraft:" + fid, pf.get("feature").getAsString());
            allPlacedIds.add("latexcraft:" + fid);

            for (JsonElement pe : pf.getAsJsonArray("placement")) {
                JsonObject po = pe.getAsJsonObject();
                if ("minecraft:height_range".equals(po.get("type").getAsString())) {
                    JsonObject h = po.getAsJsonObject("height");
                    int lo = h.getAsJsonObject("min_inclusive").get("absolute").getAsInt();
                    int hi = h.getAsJsonObject("max_inclusive").get("absolute").getAsInt();
                    assertTrue(lo >= -64 && hi <= 320 && lo < hi, "Invalid Y range in " + fid);
                    minDepthObserved = Math.min(minDepthObserved, lo);
                    maxDepthObserved = Math.max(maxDepthObserved, hi);
                }
            }
        }
        assertTrue(minDepthObserved <= -56, "Expected deep abyssal/aether stratification <= -56, got " + minDepthObserved);
        assertTrue(maxDepthObserved >= 160, "Expected high spire/shale stratification >= 160, got " + maxDepthObserved);

        // 3. All 3 NeoForge biome modifiers cover 100% of all 24 placed features across #latexcraft:is_latex_dimension
        Set<String> injected = new HashSet<>();
        for (String bm : ModNewMineralsV3.BIOME_MODIFIER_IDS) {
            JsonObject obj = parseJsonNoBom(dataRoot.resolve("neoforge/biome_modifier/" + bm + ".json"));
            assertEquals("neoforge:add_features", obj.get("type").getAsString());
            assertEquals("#latexcraft:is_latex_dimension", obj.get("biomes").getAsString());
            assertEquals("underground_ores", obj.get("step").getAsString());
            for (JsonElement fe : obj.getAsJsonArray("features")) {
                assertTrue(injected.add(fe.getAsString()), "Duplicate feature in biome modifiers: " + fe.getAsString());
            }
        }
        assertEquals(allPlacedIds, injected, "Biome modifiers must inject all 24 placed mineral features exactly once");
    }

    @Test
    void v3FragmentMatchesSchemaWithFullBilingualParityAndSingularTags() throws IOException {
        Path fragPath = projectRoot.resolve("tools/v3_fragments/lc1_new_minerals.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing tools/v3_fragments/lc1_new_minerals.json");
        JsonObject frag = parseJsonNoBom(fragPath);

        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc1-new-minerals", frag.get("worker").getAsString());

        JsonArray boot = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boot.size());
        assertEquals("com.latexcraft.v3.ore.minerals.ModNewMineralsV3",
                boot.get(0).getAsJsonObject().get("class").getAsString());

        // Creative tab completeness: 24 ores + 54 minerals = 78 total items
        JsonObject creative = frag.getAsJsonObject("creative_tab_items");
        Set<String> creativeAll = new HashSet<>();
        creative.getAsJsonArray("ores").forEach(e -> creativeAll.add(e.getAsString()));
        creative.getAsJsonArray("minerals").forEach(e -> creativeAll.add(e.getAsString()));
        assertEquals(Set.copyOf(ModNewMineralsV3.ALL_ITEM_IDS), creativeAll);

        // 100% en_us <-> it_it parity
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(78, en.size());
        assertEquals(en.keySet(), it.keySet(), "en_us and it_it lang key parity mismatch");

        // Singular MC 26.4 tag folders only (no legacy blocks/ or items/)
        JsonObject tags = frag.getAsJsonObject("tags");
        assertTrue(tags.size() >= 60, "Expected rich minecraft/c/latexcraft tag coverage");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains(":blocks/"), "Legacy plural tag folder: " + tagKey);
            assertFalse(tagKey.contains(":items/"), "Legacy plural tag folder: " + tagKey);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void checkItemRef(String recipeFile, String ref, Set<String> knownItems, List<String> broken) {
        if (ref.startsWith("latexcraft:")) {
            String path = ref.substring("latexcraft:".length());
            if (!knownItems.contains(path)) {
                broken.add(recipeFile + " unknown ingredient: " + ref);
            }
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }

    private static double edgeMeanDiffRgb(BufferedImage img, boolean horiz) {
        int w = img.getWidth();
        int h = img.getHeight();
        double sum = 0.0;
        if (horiz) {
            for (int y = 0; y < h; y++) {
                int a = img.getRGB(0, y);
                int b = img.getRGB(w - 1, y);
                sum += (Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF))
                        + Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF))
                        + Math.abs((a & 0xFF) - (b & 0xFF))) / 3.0;
            }
            return sum / h;
        }
        for (int x = 0; x < w; x++) {
            int a = img.getRGB(x, 0);
            int b = img.getRGB(x, h - 1);
            sum += (Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF))
                    + Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF))
                    + Math.abs((a & 0xFF) - (b & 0xFF))) / 3.0;
        }
        return sum / w;
    }

    private static double edgeMeanDiffRgba(BufferedImage img, boolean horiz) {
        int w = img.getWidth();
        int h = img.getHeight();
        double sum = 0.0;
        if (horiz) {
            for (int y = 0; y < h; y++) {
                int a = img.getRGB(0, y);
                int b = img.getRGB(w - 1, y);
                sum += (Math.abs(((a >>> 24) & 0xFF) - ((b >>> 24) & 0xFF))
                        + Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF))
                        + Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF))
                        + Math.abs((a & 0xFF) - (b & 0xFF))) / 4.0;
            }
            return sum / h;
        }
        for (int x = 0; x < w; x++) {
            int a = img.getRGB(x, 0);
            int b = img.getRGB(x, h - 1);
            sum += (Math.abs(((a >>> 24) & 0xFF) - ((b >>> 24) & 0xFF))
                    + Math.abs(((a >>> 16) & 0xFF) - ((b >>> 16) & 0xFF))
                    + Math.abs(((a >>> 8) & 0xFF) - ((b >>> 8) & 0xFF))
                    + Math.abs((a & 0xFF) - (b & 0xFF))) / 4.0;
        }
        return sum / w;
    }
}
