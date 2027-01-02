package com.latexcraft.v3.ore;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.ore.vanilla.ModVanillaDimOresV3;
import com.latexcraft.v3.ore.vanilla.VanillaDimOreSpec;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for {@link ModVanillaDimOresV3} and Latex Dimension underground
 * ore worldgen:
 * <ul>
 *   <li>Asserts all 26 Vulcanized-Rock &amp; Abyssal-Rubberstone ore blocks (16 vanilla + 10 PR #1364
 *       Age &lt;= 9 tech) are registered with zero duplicate IDs and zero client-only imports.</li>
 *   <li>Asserts <strong>ZERO</strong> vanilla grey stone/deepslate ores ({@code minecraft:*_ore})
 *       and <strong>ZERO</strong> modded grey deepslate ores ({@code create:*_ore},
 *       {@code immersiveengineering:*ore*}, {@code oritech:*_ore}) remain in any
 *       {@code latex_dimension} biome, configured feature, placed feature, or KubeJS biome modifier.</li>
 *   <li>Verifies 100% MC 26.4 blockstate, block/item model, item definition, loot table,
 *       smelting/blasting recipe, LabPBR 1.3 64x64 seamless texture, and V3 fragment coverage.</li>
 * </ul>
 */
class VanillaDimOresAuditTest {

    private static Path modRoot;
    private static Path repoRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path kubeDataRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isDirectory(cursor.resolve("src/main/resources/data/latexcraft"))) {
                modRoot = cursor;
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(modRoot, "Could not locate latexcraft module root");
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");

        Path repoCursor = modRoot;
        for (int i = 0; i < 6 && repoCursor != null; i++) {
            if (Files.isDirectory(repoCursor.resolve("kubejs/data/latexcraft"))) {
                repoRoot = repoCursor;
                kubeDataRoot = repoCursor.resolve("kubejs/data/latexcraft");
                break;
            }
            repoCursor = repoCursor.getParent();
        }
    }

    @Test
    void allTwentySixDimensionOresRegisteredWithZeroDuplicatesAndServerSafety() throws IOException {
        assertEquals(26, VanillaDimOreSpec.ALL_ORES.size(), "Expected 16 vanilla + 10 PR #1364 tech ores = 26");
        assertEquals(16, VanillaDimOreSpec.VANILLA_ORES.size(), "Expected 8 vanilla ores x 2 rock strata = 16");
        assertEquals(10, VanillaDimOreSpec.TECH_ORES.size(), "Expected 5 PR #1364 tech ores x 2 rock strata = 10");
        assertEquals(26, ModVanillaDimOresV3.ORE_BLOCKS.size(), "ModVanillaDimOresV3.ORE_BLOCKS count mismatch");
        assertEquals(26, ModVanillaDimOresV3.ORE_ITEMS.size(), "ModVanillaDimOresV3.ORE_ITEMS count mismatch");

        Set<String> seen = new HashSet<>();
        for (VanillaDimOreSpec.OreDefinition def : VanillaDimOreSpec.ALL_ORES) {
            assertTrue(def.id().matches("^(vulcanized|abyssal)_[a-z]+_ore$"), "Invalid ore ID: " + def.id());
            assertTrue(seen.add(def.id()), "Duplicate ore ID: " + def.id());
            assertTrue(ModVanillaDimOresV3.ORE_BLOCKS.containsKey(def.id()), "Missing DeferredBlock: " + def.id());
            assertTrue(ModVanillaDimOresV3.ORE_ITEMS.containsKey(def.id()), "Missing DeferredItem: " + def.id());
        }

        // Verify zero client-only imports in common package com.latexcraft.v3.ore.vanilla
        Path pkgDir = modRoot.resolve("src/main/java/com/latexcraft/v3/ore/vanilla");
        try (Stream<Path> walk = Files.walk(pkgDir)) {
            List<Path> javaFiles = walk.filter(p -> p.toString().endsWith(".java")).toList();
            assertTrue(javaFiles.size() >= 2, "Expected >=2 Java files in v3.ore.vanilla");
            for (Path jf : javaFiles) {
                String src = Files.readString(jf, StandardCharsets.UTF_8);
                assertFalse(src.contains("net.minecraft.client."), "Client import forbidden in " + jf.getFileName());
                assertFalse(src.contains("com.mojang.blaze3d."), "Blaze3D import forbidden in " + jf.getFileName());
            }
        }
    }

    @Test
    void zeroVanillaOrGreyModdedStoneOresRemainInLatexDimensionWorldgen() throws IOException {
        List<String> violations = new ArrayList<>();

        // 1. Audit ALL mod worldgen features, placed features, and biomes under data/latexcraft/worldgen/
        for (String sub : List.of("worldgen/feature", "worldgen/placed_feature", "worldgen/biome")) {
            Path dir = dataRoot.resolve(sub);
            if (!Files.isDirectory(dir)) {
                continue;
            }
            try (Stream<Path> walk = Files.walk(dir)) {
                for (Path p : walk.filter(f -> Files.isRegularFile(f) && f.toString().endsWith(".json")).sorted().toList()) {
                    String raw = readNoBom(p);
                    checkForbiddenGreyOreStrings(sub + "/" + p.getFileName(), raw, violations);
                }
            }
        }

        // 2. Audit ALL 8 vanilla ore configured features target BOTH vulcanized & abyssal rock strata
        for (String mineral : VanillaDimOreSpec.VANILLA_MINERAL_KEYS) {
            Path featPath = dataRoot.resolve("worldgen/feature/ore_" + mineral + ".json");
            JsonObject feat = parseJsonNoBom(featPath);
            assertDualStrataOreFeature("ore_" + mineral, mineral, feat);

            Path placedPath = dataRoot.resolve("worldgen/placed_feature/ore_" + mineral + ".json");
            JsonObject placed = parseJsonNoBom(placedPath);
            assertEquals("latexcraft:ore_" + mineral, placed.get("feature").getAsString());
        }

        // 3. Audit replaceable rock tags contain only LatexCraft strata (zero vanilla stone/deepslate)
        JsonObject vulcTag = parseJsonNoBom(dataRoot.resolve("tags/block/vulcanized_ore_replaceables.json"));
        JsonObject abyssTag = parseJsonNoBom(dataRoot.resolve("tags/block/abyssal_ore_replaceables.json"));
        JsonObject latexTag = parseJsonNoBom(dataRoot.resolve("tags/block/latex_ore_replaceables.json"));
        assertTrue(vulcTag.getAsJsonArray("values").size() >= 9, "vulcanized_ore_replaceables too small");
        assertTrue(abyssTag.getAsJsonArray("values").size() >= 5, "abyssal_ore_replaceables too small");
        String latexTagStr = latexTag.toString();
        assertTrue(latexTagStr.contains("#latexcraft:vulcanized_ore_replaceables"));
        assertTrue(latexTagStr.contains("#latexcraft:abyssal_ore_replaceables"));
        assertFalse(latexTagStr.contains("minecraft:stone"), "latex_ore_replaceables must not depend on vanilla stone");
        assertFalse(latexTagStr.contains("minecraft:deepslate"), "latex_ore_replaceables must not depend on vanilla deepslate");

        // 4. Audit PR #1364 KubeJS tech ore worldgen features & biome modifiers (if full repo present)
        if (kubeDataRoot != null) {
            try (Stream<Path> walk = Files.walk(kubeDataRoot)) {
                for (Path p : walk.filter(f -> Files.isRegularFile(f) && f.toString().endsWith(".json")).sorted().toList()) {
                    String rel = kubeDataRoot.relativize(p).toString().replace('\\', '/');
                    String raw = readNoBom(p);
                    checkForbiddenGreyOreStrings("kubejs/data/latexcraft/" + rel, raw, violations);
                }
            }
            for (String mineral : VanillaDimOreSpec.TECH_MINERAL_KEYS) {
                Path featPath = kubeDataRoot.resolve("worldgen/feature/tech_ore_" + mineral + ".json");
                JsonObject feat = parseJsonNoBom(featPath);
                assertDualStrataOreFeature("tech_ore_" + mineral, mineral, feat);

                Path placedPath = kubeDataRoot.resolve("worldgen/placed_feature/tech_ore_" + mineral + ".json");
                JsonObject placed = parseJsonNoBom(placedPath);
                assertEquals("latexcraft:tech_ore_" + mineral, placed.get("feature").getAsString());
            }
        }

        assertEquals(List.of(), violations, "Vanilla/grey-deepslate ore leaks found in latex_dimension worldgen");
    }

    @Test
    void allTwentySixOresHaveCompleteAssetsLootTablesAndSmeltingBlastingRecipes() throws IOException {
        for (VanillaDimOreSpec.OreDefinition def : VanillaDimOreSpec.ALL_ORES) {
            String id = def.id();

            // Blockstate (weighted multi-variant + full {x, y} cube orientations), block model, item model, MC 26.4 items/*.json
            JsonObject bs = parseJsonNoBom(assetsRoot.resolve("blockstates/" + id + ".json"));
            JsonArray variants = bs.getAsJsonObject("variants").getAsJsonArray("");
            assertNotNull(variants, id + " blockstate should use weighted multi-rotation array");
            assertTrue(variants.size() >= 4, id + " blockstate should define >=4 rotation/variant entries");

            JsonObject bm = parseJsonNoBom(assetsRoot.resolve("models/block/" + id + ".json"));
            assertEquals("minecraft:block/cube_all", bm.get("parent").getAsString());
            assertEquals("latexcraft:block/" + id, bm.getAsJsonObject("textures").get("all").getAsString());

            JsonObject im = parseJsonNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertEquals("latexcraft:block/" + id, im.get("parent").getAsString());

            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());

            // Mod-jar loot table (strict MC 26.4)
            Path modLootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            String modLootRaw = readNoBom(modLootPath);
            assertFalse(modLootRaw.contains("\"conditions\"") || modLootRaw.contains("\"functions\""),
                    id + " mod loot table contains legacy plural keys");
            JsonObject modLoot = JsonParser.parseString(modLootRaw).getAsJsonObject();
            assertEquals("latexcraft:blocks/" + id, modLoot.get("random_sequence").getAsString());

            if (!def.techOre()) {
                assertTrue(modLootRaw.contains("minecraft:tool/can_silk_touch"), id + " missing Silk Touch branch");
                assertTrue(modLootRaw.contains("\"" + def.rawDropItemId() + "\""), id + " missing drop " + def.rawDropItemId());
                assertTrue(modLootRaw.contains("minecraft:fortune"), id + " missing Fortune modifier");
                assertTrue(modLootRaw.contains("minecraft:explosion_decay"), id + " missing explosion_decay");

                // Mod-jar smelting & blasting recipes
                JsonObject smelt = parseJsonNoBom(dataRoot.resolve("recipe/" + def.mineralKey() + "_from_smelting_" + id + ".json"));
                assertEquals("minecraft:smelting", smelt.get("type").getAsString());
                assertEquals(def.fullId(), smelt.get("ingredient").getAsString());
                assertEquals(def.smeltResultItemId(), smelt.getAsJsonObject("result").get("id").getAsString());
                assertEquals(200, smelt.get("cookingtime").getAsInt());

                JsonObject blast = parseJsonNoBom(dataRoot.resolve("recipe/" + def.mineralKey() + "_from_blasting_" + id + ".json"));
                assertEquals("minecraft:blasting", blast.get("type").getAsString());
                assertEquals(def.fullId(), blast.get("ingredient").getAsString());
                assertEquals(def.smeltResultItemId(), blast.getAsJsonObject("result").get("id").getAsString());
                assertEquals(100, blast.get("cookingtime").getAsInt());
            } else if (kubeDataRoot != null) {
                // KubeJS mod-loaded loot override & smelting/blasting recipes
                Path kubeLootPath = kubeDataRoot.resolve("loot_table/blocks/" + id + ".json");
                String kubeLootRaw = readNoBom(kubeLootPath);
                assertFalse(kubeLootRaw.contains("\"conditions\"") || kubeLootRaw.contains("\"functions\""),
                        id + " kubejs loot table contains legacy plural keys");
                assertTrue(kubeLootRaw.contains("neoforge:mod_loaded"), id + " kubejs loot missing mod_loaded condition");
                assertTrue(kubeLootRaw.contains("\"" + def.requiredCompatModId() + "\""), id + " wrong mod_loaded id");
                assertTrue(kubeLootRaw.contains("\"" + def.rawDropItemId() + "\""), id + " missing raw tech drop");
                assertTrue(kubeLootRaw.contains("minecraft:tool/can_silk_touch"), id + " missing Silk Touch branch");

                JsonObject kSmelt = parseJsonNoBom(kubeDataRoot.resolve("recipe/" + def.mineralKey() + "_ingot_from_smelting_" + id + ".json"));
                assertEquals("minecraft:smelting", kSmelt.get("type").getAsString());
                assertEquals(def.fullId(), kSmelt.get("ingredient").getAsString());
                assertEquals(def.smeltResultItemId(), kSmelt.getAsJsonObject("result").get("id").getAsString());

                JsonObject kBlast = parseJsonNoBom(kubeDataRoot.resolve("recipe/" + def.mineralKey() + "_ingot_from_blasting_" + id + ".json"));
                assertEquals("minecraft:blasting", kBlast.get("type").getAsString());
                assertEquals(def.fullId(), kBlast.get("ingredient").getAsString());
                assertEquals(def.smeltResultItemId(), kBlast.getAsJsonObject("result").get("id").getAsString());
            }
        }
    }

    @Test
    void allSeventyEightOreTexturesPassSeamless3x3AndLabPbr13Invariants() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        List<String> violations = new ArrayList<>();

        for (VanillaDimOreSpec.OreDefinition def : VanillaDimOreSpec.ALL_ORES) {
            String stem = def.id();
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse PNG: " + stem);
            assertNotNull(norm, "Missing _n PNG: " + stem);
            assertNotNull(spec, "Missing _s PNG: " + stem);

            assertEquals(64, diff.getWidth(), stem + " expected 64x64");
            assertEquals(64, diff.getHeight(), stem + " expected 64x64");
            assertEquals(64, norm.getWidth(), stem + "_n expected 64x64");
            assertEquals(64, norm.getHeight(), stem + "_n expected 64x64");
            assertEquals(64, spec.getWidth(), stem + "_s expected 64x64");
            assertEquals(64, spec.getHeight(), stem + "_s expected 64x64");

            double[] seam = measureRgbSeamAndJump(diff);
            if (seam[0] >= 4.0 || seam[1] >= 4.0 || seam[2] > 1.35 || seam[3] > 1.35) {
                violations.add(String.format(Locale.ROOT,
                        "%s diff seam dx=%.2f dy=%.2f jx=%.2fx jy=%.2fx",
                        stem, seam[0], seam[1], seam[2], seam[3]));
            }

            double[] specSeam = measureRgbaSeam(spec);
            if (specSeam[0] >= 4.0 || specSeam[1] >= 4.0) {
                violations.add(String.format(Locale.ROOT,
                        "%s_s seam dx=%.2f dy=%.2f", stem, specSeam[0], specSeam[1]));
            }

            // Normal calmness + AO + POM + Specular LabPBR 1.3 rules
            int nCount = 64 * 64;
            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dArgb = diff.getRGB(x, y);
                    if (((dArgb >>> 24) & 0xFF) != 255) {
                        violations.add(stem + " non-opaque pixel at " + x + "," + y);
                    }
                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    sumR += nR;
                    sumG += nG;
                    sumR2 += (double) nR * nR;
                    sumG2 += (double) nG * nG;
                    if (nR < 90 || nR > 166 || nG < 90 || nG > 166 || nB < 160 || nA < 48) {
                        violations.add(stem + "_n out-of-bounds pixel");
                        break;
                    }
                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    if (sA < 1 || sG == 255 || (sG >= 230 && sR > 210) || (sG < 230 && sR > 245)) {
                        violations.add(stem + "_s LabPBR violation");
                        break;
                    }
                }
            }
            double meanR = sumR / nCount;
            double meanG = sumG / nCount;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / nCount) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / nCount) - meanG * meanG));
            if (stdR < 0.8 || stdR > 16.0 || stdG < 0.8 || stdG > 16.0
                    || Math.abs(meanR - 127.5) > 4.0 || Math.abs(meanG - 127.5) > 4.0) {
                violations.add(String.format(Locale.ROOT,
                        "%s_n stats out of Studio bounds std=(%.2f,%.2f) mean=(%.1f,%.1f)",
                        stem, stdR, stdG, meanR, meanG));
            }
        }

        assertEquals(List.of(), violations, "Ore texture seamless/LabPBR violations");
    }

    @Test
    void v3FragmentHasCompleteLangParityTagsCreativeEntriesAndBootstrap() throws IOException {
        JsonObject frag = parseJsonNoBom(modRoot.resolve("tools/v3_fragments/lc1_dim_van_ores.json"));
        assertEquals("lc1-dim-van-ores", frag.get("worker").getAsString());

        JsonArray boot = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boot.size());
        assertEquals("com.latexcraft.v3.ore.vanilla.ModVanillaDimOresV3",
                boot.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray creativeOres = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("ores");
        assertEquals(26, creativeOres.size(), "All 26 ores must be listed in creative_tab_items.ores");

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "lang_en and lang_it keys must match 1:1");
        assertEquals(26, langEn.size(), "Expected 26 block lang entries");

        JsonObject tags = frag.getAsJsonObject("tags");
        Set<String> pickaxe = jsonStringSet(tags.getAsJsonArray("minecraft:block/mineable/pickaxe"));
        Set<String> cBlockOres = jsonStringSet(tags.getAsJsonArray("c:block/ores"));
        Set<String> cItemOres = jsonStringSet(tags.getAsJsonArray("c:item/ores"));

        for (VanillaDimOreSpec.OreDefinition def : VanillaDimOreSpec.ALL_ORES) {
            String langKey = "block.latexcraft." + def.id();
            assertTrue(langEn.has(langKey) && !langEn.get(langKey).getAsString().isBlank(), "Missing EN lang: " + langKey);
            assertTrue(langIt.has(langKey) && !langIt.get(langKey).getAsString().isBlank(), "Missing IT lang: " + langKey);
            assertTrue(pickaxe.contains(def.fullId()), "Missing mineable/pickaxe tag: " + def.fullId());
            assertTrue(cBlockOres.contains(def.fullId()), "Missing c:block/ores tag: " + def.fullId());
            assertTrue(cItemOres.contains(def.fullId()), "Missing c:item/ores tag: " + def.fullId());

            Set<String> perMineralBlock = jsonStringSet(tags.getAsJsonArray("c:block/ores/" + def.mineralKey()));
            Set<String> perMineralItem = jsonStringSet(tags.getAsJsonArray("c:item/ores/" + def.mineralKey()));
            assertTrue(perMineralBlock.contains(def.fullId()), "Missing c:block/ores/" + def.mineralKey());
            assertTrue(perMineralItem.contains(def.fullId()), "Missing c:item/ores/" + def.mineralKey());

            if (def.toolTier().needsTagKey() != null) {
                Set<String> tierSet = jsonStringSet(tags.getAsJsonArray(def.toolTier().needsTagKey()));
                assertTrue(tierSet.contains(def.fullId()),
                        "Missing " + def.toolTier().needsTagKey() + " for " + def.fullId());
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void assertDualStrataOreFeature(String ctx, String mineral, JsonObject feat) {
        assertEquals("minecraft:ore", feat.get("type").getAsString(), ctx + " must be minecraft:ore");
        JsonArray targets = feat.getAsJsonArray("targets");
        assertNotNull(targets, ctx + " missing targets");
        assertEquals(2, targets.size(), ctx + " must target both vulcanized & abyssal rock strata");

        Set<String> states = new HashSet<>();
        Set<String> tags = new HashSet<>();
        for (JsonElement el : targets) {
            JsonObject t = el.getAsJsonObject();
            states.add(t.get("state").getAsString());
            JsonObject pred = t.getAsJsonObject("target");
            assertEquals("minecraft:tag_match", pred.get("predicate_type").getAsString());
            tags.add(pred.get("tag").getAsString());
        }
        assertEquals(
                Set.of("latexcraft:vulcanized_" + mineral + "_ore", "latexcraft:abyssal_" + mineral + "_ore"),
                states,
                ctx + " must place vulcanized & abyssal ore variants"
        );
        assertEquals(
                Set.of("latexcraft:vulcanized_ore_replaceables", "latexcraft:abyssal_ore_replaceables"),
                tags,
                ctx + " must match vulcanized & abyssal replaceable tags"
        );
    }

    private static void checkForbiddenGreyOreStrings(String relPath, String raw, List<String> violations) {
        List<String> forbiddenPrefixes = List.of(
                "minecraft:coal_ore", "minecraft:deepslate_coal_ore",
                "minecraft:iron_ore", "minecraft:deepslate_iron_ore",
                "minecraft:copper_ore", "minecraft:deepslate_copper_ore",
                "minecraft:gold_ore", "minecraft:deepslate_gold_ore",
                "minecraft:redstone_ore", "minecraft:deepslate_redstone_ore",
                "minecraft:lapis_ore", "minecraft:deepslate_lapis_ore",
                "minecraft:diamond_ore", "minecraft:deepslate_diamond_ore",
                "minecraft:emerald_ore", "minecraft:deepslate_emerald_ore",
                "create:zinc_ore", "create:deepslate_zinc_ore",
                "immersiveengineering:ore_aluminum", "immersiveengineering:deepslate_ore_aluminum",
                "immersiveengineering:ore_nickel", "immersiveengineering:deepslate_ore_nickel",
                "immersiveengineering:ore_silver", "immersiveengineering:deepslate_ore_silver",
                "oritech:platinum_ore", "oritech:deepslate_platinum_ore"
        );
        for (String bad : forbiddenPrefixes) {
            if (raw.contains("\"" + bad + "\"")) {
                violations.add(relPath + " references grey stone/deepslate ore: " + bad);
            }
        }
    }

    private static Set<String> jsonStringSet(JsonArray arr) {
        assertNotNull(arr, "Missing expected JSON array");
        Set<String> out = new HashSet<>();
        for (JsonElement el : arr) {
            if (el.isJsonPrimitive()) {
                out.add(el.getAsString());
            }
        }
        return out;
    }

    private static String readNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readNoBom(path)).getAsJsonObject();
    }

    private static double[] measureRgbSeamAndJump(BufferedImage img) {
        int w = img.getWidth();
        int h = img.getHeight();
        double sx = 0, ax0 = 0, ax1 = 0;
        for (int y = 0; y < h; y++) {
            sx += rgbDiff(img.getRGB(0, y), img.getRGB(w - 1, y));
            ax0 += rgbDiff(img.getRGB(0, y), img.getRGB(1, y));
            ax1 += rgbDiff(img.getRGB(w - 2, y), img.getRGB(w - 1, y));
        }
        double dx = sx / h;
        double jx = dx / (0.5 * ((ax0 + ax1) / h) + 0.5);

        double sy = 0, ay0 = 0, ay1 = 0;
        for (int x = 0; x < w; x++) {
            sy += rgbDiff(img.getRGB(x, 0), img.getRGB(x, h - 1));
            ay0 += rgbDiff(img.getRGB(x, 0), img.getRGB(x, 1));
            ay1 += rgbDiff(img.getRGB(x, h - 2), img.getRGB(x, h - 1));
        }
        double dy = sy / w;
        double jy = dy / (0.5 * ((ay0 + ay1) / w) + 0.5);
        return new double[]{dx, dy, jx, jy};
    }

    private static double[] measureRgbaSeam(BufferedImage img) {
        int w = img.getWidth();
        int h = img.getHeight();
        double sx = 0, sy = 0;
        for (int y = 0; y < h; y++) {
            sx += rgbaDiff(img.getRGB(0, y), img.getRGB(w - 1, y));
        }
        for (int x = 0; x < w; x++) {
            sy += rgbaDiff(img.getRGB(x, 0), img.getRGB(x, h - 1));
        }
        return new double[]{sx / h, sy / w};
    }

    private static double rgbDiff(int c1, int c2) {
        int r1 = (c1 >>> 16) & 0xFF, g1 = (c1 >>> 8) & 0xFF, b1 = c1 & 0xFF;
        int r2 = (c2 >>> 16) & 0xFF, g2 = (c2 >>> 8) & 0xFF, b2 = c2 & 0xFF;
        return (Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 3.0;
    }

    private static double rgbaDiff(int c1, int c2) {
        int a1 = (c1 >>> 24) & 0xFF, r1 = (c1 >>> 16) & 0xFF, g1 = (c1 >>> 8) & 0xFF, b1 = c1 & 0xFF;
        int a2 = (c2 >>> 24) & 0xFF, r2 = (c2 >>> 16) & 0xFF, g2 = (c2 >>> 8) & 0xFF, b2 = c2 & 0xFF;
        return (Math.abs(a1 - a2) + Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 4.0;
    }
}
