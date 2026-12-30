package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.66 Boss 9 &amp; Boss 10 Pantheon Arsenal
 * ({@link ModRelicPantheonV8} and {@link BossCharmEventsV8} — completing 10/10 Boss Weapons,
 * Charms, Trophies, Pedestals &amp; Catalysts).
 */
class RelicPantheonV8Test {

    private static final Pattern BARE_PERCENT = Pattern.compile("(?<!%)%(?![%sd])");
    private static final Set<Double> VALID_MC_ANGLES = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
    );

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        projectRoot = cursor;
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = projectRoot.resolve("src/main/resources/data/latexcraft");
        testResRoot = projectRoot.resolve("src/test/resources");
    }

    @Test
    void registrationContractCombatAndCharmMathAndZeroCuriosIsolationPass() throws IOException {
        assertEquals(10, ModRelicPantheonV8.ALL_ITEM_IDS.size());
        assertEquals(2, ModRelicPantheonV8.ALL_BLOCK_IDS.size());
        assertEquals("archon_eclipse_halo", ModRelicPantheonV8.BOSS_TO_TROPHY_V8_ID.get("obsidian_eclipse_archon"));
        assertEquals("hydra_velvet_crown", ModRelicPantheonV8.BOSS_TO_TROPHY_V8_ID.get("velvet_abyss_hydra_queen"));
        assertEquals("obsidian_eclipse_archon", ModRelicPantheonV8.CATALYST_TO_BOSS_V8_ID.get("archon_eclipse_seal"));
        assertEquals("velvet_abyss_hydra_queen", ModRelicPantheonV8.CATALYST_TO_BOSS_V8_ID.get("hydra_abyss_chalice"));

        DeferredRegister.Blocks syntheticBlocks = DeferredRegister.createBlocks(ModRelicPantheonV8.MOD_ID);
        DeferredRegister.Items syntheticItems = DeferredRegister.createItems(ModRelicPantheonV8.MOD_ID);
        ModRelicPantheonV8.RegisteredPantheonV8 bundle = ModRelicPantheonV8.register(syntheticBlocks, syntheticItems);
        assertNotNull(bundle);
        assertEquals(10, bundle.allItems().size());
        assertEquals(2, bundle.allPedestalBlocks().size());
        assertTrue(BossCharmEventsV8.isRegistered(), "ModRelicPantheonV8.register must attach BossCharmEventsV8");
        assertEquals(
                ModRelicPantheonV8.ALL_ITEM_IDS,
                bundle.allItems().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());
        assertEquals(
                ModRelicPantheonV8.ALL_BLOCK_IDS,
                bundle.allPedestalBlocks().stream().map(DeferredBlock::getId).map(id -> id.getPath()).toList());

        // Scythe Twilight Rift Slash math
        assertTrue(PantheonV8Math.isTargetInEclipseSlashArc(0, 0, 0, 0, 1, 0, 0, 5.0));
        assertTrue(PantheonV8Math.isTargetInEclipseSlashArc(0, 0, 0, 0, 1, 3.0, 0, 4.0));
        assertFalse(PantheonV8Math.isTargetInEclipseSlashArc(0, 0, 0, 0, 1, 0, 0, -4.0));
        assertFalse(PantheonV8Math.isTargetInEclipseSlashArc(0, 0, 0, 0, 1, 0, 0, 9.0));
        assertTrue(PantheonV8Math.isTargetInEclipseSlashArc(0, 0, 0, 0, 1, 0, 0, -1.0)); // point-blank hit
        assertFalse(PantheonV8Math.isTargetInEclipseSlashArc(Double.NaN, 0, 0, 0, 1, 0, 0, 2.0));
        assertTrue(PantheonV8Math.computeEclipsePullSpeed(0.0) > PantheonV8Math.computeEclipsePullSpeed(1.0));

        // Glaive Tri-Tendril Lash math
        assertEquals(3, PantheonV8Math.GLAIVE_TENDRIL_ANGLES_RAD.length);
        assertTrue(PantheonV8Math.isTargetInTendrilCorridor(0, 0, 0, 0, 0, 1, 10.5, 0.5, 0, 6.0, 0.4));
        assertFalse(PantheonV8Math.isTargetInTendrilCorridor(0, 0, 0, 0, 0, 1, 10.5, 4.0, 0, 6.0, 0.4));
        assertEquals(9.5F, PantheonV8Math.computeHydraLashDamage(1), 1e-6F);
        assertEquals(12.5F, PantheonV8Math.computeHydraLashDamage(2), 1e-6F);
        assertEquals(15.5F, PantheonV8Math.computeHydraLashDamage(3), 1e-6F);
        assertEquals(0.0F, PantheonV8Math.computeHydraLashDamage(0), 1e-6F);

        // Charm math: Slow-Fall glide & Regen cadence
        assertTrue(PantheonV8Math.shouldGrantEclipseSlowFall(false, false, -0.35, 1.8, false));
        assertFalse(PantheonV8Math.shouldGrantEclipseSlowFall(false, true, -0.35, 1.8, false)); // Shift fast-drop!
        assertFalse(PantheonV8Math.shouldGrantEclipseSlowFall(true, false, 0.0, 0.0, false));
        assertFalse(PantheonV8Math.shouldGrantEclipseSlowFall(false, false, -0.35, 1.8, true));
        assertTrue(PantheonV8Math.HYDRA_REGEN_DURATION_TICKS > 100);
        assertTrue(PantheonV8Math.HYDRA_REGEN_REFRESH_THRESHOLD_TICKS >= 50);

        // Zero direct Curios API / client imports / static leak caches in all V8 Pantheon Java files
        Path relicDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        String forbiddenCuriosPkg = "top." + "theillusivec4.curios";
        String forbiddenClientPkg = "net.minecraft." + "client.";
        for (String fn : List.of(
                "ModRelicPantheonV8.java",
                "PantheonV8Math.java",
                "ArchonEclipseScytheItem.java",
                "HydraVelvetGlaiveItem.java",
                "BossRelicCharmV8Type.java",
                "BossRelicCharmV8Item.java",
                "BossCharmEventsV8.java",
                "RelicPedestalV8Block.java",
                "RelicPedestalV8BlockItem.java"
        )) {
            String src = Files.readString(relicDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains(forbiddenCuriosPkg), fn + " must NOT reference Curios directly!");
            assertFalse(src.contains(forbiddenClientPkg), fn + " must NOT import client classes!");
            assertFalse(src.contains("ConcurrentHashMap"), fn + " must NOT retain static entity maps!");
        }
    }

    @Test
    void sculpted3DModelsLabPbrTrioIconsPedestalsAndSingularLootTablesPass() throws IOException {
        // 1. 2 Sculpted 3D Weapons + Studio LabPBR 1.3 opaque 32x32 texture trios
        for (String wid : ModRelicPantheonV8.WEAPON_V8_IDS) {
            JsonObject itemDef = parseNoBom(assetsRoot.resolve("items/" + wid + ".json"));
            assertEquals("latexcraft:item/" + wid, itemDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject model = parseNoBom(assetsRoot.resolve("models/item/" + wid + ".json"));
            validate3DModel(wid, model, 24);
            validateLabPbrTrio(assetsRoot.resolve("textures/item/" + wid + ".png"), 32);
        }

        // 2. 2 Sculpted 3D Pedestals (blockstates, 3D block models, items, LabPBR 1.3 64x64 trios, singular loot tables)
        Map<String, String> pedTex = Map.of(
                "archon_halo_pedestal", "relic_pedestal_archon",
                "hydra_crown_pedestal", "relic_pedestal_hydra"
        );
        for (String pid : ModRelicPantheonV8.PEDESTAL_V8_IDS) {
            JsonObject bs = parseNoBom(assetsRoot.resolve("blockstates/" + pid + ".json"));
            JsonObject variants = bs.getAsJsonObject("variants");
            for (String dir : List.of("facing=north", "facing=east", "facing=south", "facing=west")) {
                assertTrue(variants.has(dir), pid + " missing blockstate variant " + dir);
            }
            JsonObject itemDef = parseNoBom(assetsRoot.resolve("items/" + pid + ".json"));
            assertEquals("latexcraft:block/" + pid, itemDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject blockModel = parseNoBom(assetsRoot.resolve("models/block/" + pid + ".json"));
            validate3DModel(pid, blockModel, 20);
            validateLabPbrTrio(assetsRoot.resolve("textures/block/" + pedTex.get(pid) + ".png"), 64);

            // Native MC 26.4 singular block loot table ("condition" + "random_sequence")
            JsonObject loot = parseNoBom(dataRoot.resolve("loot_table/blocks/" + pid + ".json"));
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + pid, loot.get("random_sequence").getAsString());
            JsonObject pool = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool.has("condition"), pid + " loot pool must use singular 'condition'");
            assertFalse(pool.has("conditions"), pid + " loot pool must NOT use legacy plural 'conditions'");
        }

        // 3. 6 Crisp 32x32 Bliss-safe RGBA icons (2 charms, 2 trophies, 2 catalysts)
        List<String> flatIds = new ArrayList<>();
        flatIds.addAll(ModRelicPantheonV8.CHARM_V8_IDS);
        flatIds.addAll(ModRelicPantheonV8.TROPHY_V8_IDS);
        flatIds.addAll(ModRelicPantheonV8.CATALYST_V8_IDS);
        for (String id : flatIds) {
            JsonObject itemDef = parseNoBom(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject model = parseNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, model.getAsJsonObject("textures").get("layer0").getAsString());

            BufferedImage img = ImageIO.read(assetsRoot.resolve("textures/item/" + id + ".png").toFile());
            assertNotNull(img);
            assertEquals(32, img.getWidth());
            assertEquals(32, img.getHeight());
            int nonTrans = 0;
            int maxRgb = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = img.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        nonTrans++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            assertTrue(nonTrans >= 200, "Icon sparse: " + id + " (" + nonTrans + " px)");
            assertTrue(maxRgb <= 232, "Icon exceeds Bliss-safe maxRGB=232: " + id + " (" + maxRgb + ")");
        }
    }

    @Test
    void recipesZeroCollisionsAndFragments100PercentParityPass() throws IOException {
        // 1. All 10 V8 Pantheon recipes exist & reference valid latexcraft items
        List<String> expectedRecipes = List.of(
                "v66_archon_eclipse_scythe.json",
                "v66_hydra_velvet_glaive.json",
                "v66_archon_eclipse_charm.json",
                "v66_hydra_regeneration_charm.json",
                "v66_archon_eclipse_seal.json",
                "v66_hydra_abyss_chalice.json",
                "v66_archon_halo_pedestal.json",
                "v66_archon_halo_pedestal_disassemble.json",
                "v66_hydra_crown_pedestal.json",
                "v66_hydra_crown_pedestal_disassemble.json"
        );
        for (String rf : expectedRecipes) {
            JsonObject rec = parseNoBom(dataRoot.resolve("recipe/" + rf));
            assertTrue(rec.has("type") && rec.has("result"), "Invalid recipe: " + rf);
            if (rec.has("key")) {
                for (Map.Entry<String, JsonElement> e : rec.getAsJsonObject("key").entrySet()) {
                    assertIngredientExists(e.getValue().getAsString(), rf);
                }
            }
            if (rec.has("ingredients")) {
                for (JsonElement e : rec.getAsJsonArray("ingredients")) {
                    assertIngredientExists(e.getAsString(), rf);
                }
            }
        }

        // 2. Zero crafting_shaped recipe collisions across entire latexcraft recipe folder
        Map<String, String> signatures = new HashMap<>();
        List<String> collisions = new ArrayList<>();
        try (Stream<Path> stream = Files.list(dataRoot.resolve("recipe"))) {
            for (Path p : stream.filter(f -> f.toString().endsWith(".json")).sorted().toList()) {
                JsonObject obj = parseNoBom(p);
                if (!"minecraft:crafting_shaped".equals(obj.get("type").getAsString())) {
                    continue;
                }
                String sig = canonicalShapedSignature(obj);
                String prev = signatures.putIfAbsent(sig, p.getFileName().toString());
                if (prev != null) {
                    collisions.add(prev + " <-> " + p.getFileName());
                }
            }
        }
        assertTrue(collisions.isEmpty(), "Recipe collisions detected: " + collisions);

        // 3. Curios charm tag fragment (shared data/curios/tags/item/charm.json untouched!)
        JsonObject curiosFrag = parseNoBom(testResRoot.resolve("_fragments/_v66_curios_charm_fragment.json"));
        assertEquals("data/curios/tags/item/charm.json", curiosFrag.get("target").getAsString());
        assertFalse(curiosFrag.get("replace").getAsBoolean());
        Set<String> cVals = new HashSet<>();
        for (JsonElement e : curiosFrag.getAsJsonArray("values")) {
            cVals.add(e.getAsString());
        }
        assertEquals(Set.of("latexcraft:archon_eclipse_charm", "latexcraft:hydra_regeneration_charm"), cVals);

        // 4. Bilingual EN/IT lang fragment (strictly in src/test/resources/_fragments/)
        JsonObject langFrag = parseNoBom(testResRoot.resolve("_fragments/_v66_pantheon_lang.json"));
        JsonObject en = langFrag.getAsJsonObject("en_us");
        JsonObject it = langFrag.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang fragment keys must match 1:1");
        assertEquals(40, en.size(), "Expected exact 40 Pantheon V8 lang keys (8+8+10+8+6)");

        JsonObject mainEn = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        for (String key : en.keySet()) {
            assertTrue(mainEn.has(key), "Pantheon V8 lang key must be folded into shared en_us.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN: " + key);
            assertFalse(itVal.isBlank(), "Blank IT: " + key);
            assertFalse(BARE_PERCENT.matcher(enVal).find(), "Unescaped % in EN: " + enVal);
            assertFalse(BARE_PERCENT.matcher(itVal).find(), "Unescaped % in IT: " + itVal);
        }
        for (String id : ModRelicPantheonV8.ALL_ITEM_IDS) {
            assertTrue(en.has("item.latexcraft." + id), "Missing item lang key: " + id);
        }
        for (String bid : ModRelicPantheonV8.ALL_BLOCK_IDS) {
            assertTrue(en.has("block.latexcraft." + bid), "Missing block lang key: " + bid);
        }
    }

    private void assertIngredientExists(String ing, String recipeFile) {
        if (ing.startsWith("latexcraft:")) {
            String p = ing.substring("latexcraft:".length());
            assertTrue(
                    Files.exists(assetsRoot.resolve("items/" + p + ".json")),
                    "Recipe " + recipeFile + " references missing item: " + ing);
        }
    }

    private static void validate3DModel(String id, JsonObject model, int minElements) {
        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display, id + " missing display transforms");
        for (String slot : REQUIRED_DISPLAY_SLOTS) {
            assertTrue(display.has(slot), id + " missing display slot: " + slot);
        }
        JsonArray elems = model.getAsJsonArray("elements");
        assertNotNull(elems, id + " missing elements");
        assertTrue(elems.size() >= minElements, id + " needs >= " + minElements + " 3D elements, got " + elems.size());
        for (JsonElement el : elems) {
            JsonObject box = el.getAsJsonObject();
            JsonArray from = box.getAsJsonArray("from");
            JsonArray to = box.getAsJsonArray("to");
            for (int i = 0; i < 3; i++) {
                double f = from.get(i).getAsDouble();
                double t = to.get(i).getAsDouble();
                assertTrue(f >= -16.0 && t <= 32.0, id + " element out of MC [-16,32] bounds");
                assertTrue(t > f, id + " degenerate/inverted box axis");
            }
            if (box.has("rotation")) {
                double angle = box.getAsJsonObject("rotation").get("angle").getAsDouble();
                assertTrue(VALID_MC_ANGLES.contains(angle), id + " invalid MC angle: " + angle);
            }
        }
    }

    private static void validateLabPbrTrio(Path diffusePath, int expectedSize) throws IOException {
        String name = diffusePath.getFileName().toString();
        String stem = name.substring(0, name.length() - 4);
        Path normPath = diffusePath.resolveSibling(stem + "_n.png");
        Path specPath = diffusePath.resolveSibling(stem + "_s.png");

        BufferedImage diff = ImageIO.read(diffusePath.toFile());
        BufferedImage norm = ImageIO.read(normPath.toFile());
        BufferedImage spec = ImageIO.read(specPath.toFile());
        assertNotNull(diff, "Missing diffuse " + diffusePath);
        assertNotNull(norm, "Missing normal " + normPath);
        assertNotNull(spec, "Missing specular " + specPath);

        assertEquals(expectedSize, diff.getWidth());
        assertEquals(expectedSize, diff.getHeight());
        assertEquals(expectedSize, norm.getWidth());
        assertEquals(expectedSize, spec.getWidth());

        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        int n = expectedSize * expectedSize;
        int emissiveCount = 0;
        for (int y = 0; y < expectedSize; y++) {
            for (int x = 0; x < expectedSize; x++) {
                int d = diff.getRGB(x, y);
                int dA = (d >>> 24) & 0xFF;
                int dR = (d >>> 16) & 0xFF;
                int dG = (d >>> 8) & 0xFF;
                int dB = d & 0xFF;
                assertTrue(Math.max(dR, Math.max(dG, dB)) <= 232, name + " exceeds Bliss maxRGB=232");

                int nv = norm.getRGB(x, y);
                int nA = (nv >>> 24) & 0xFF;
                int nR = (nv >>> 16) & 0xFF;
                int nG = (nv >>> 8) & 0xFF;
                assertTrue(nR >= 90 && nR <= 166, name + " _n R out of [90..166]: " + nR);
                assertTrue(nG >= 90 && nG <= 166, name + " _n G out of [90..166]: " + nG);
                assertTrue(nA >= 1, name + " _n A < 1");
                sumR += nR;
                sumG += nG;
                sumR2 += (double) nR * nR;
                sumG2 += (double) nG * nG;

                int sv = spec.getRGB(x, y);
                int sA = (sv >>> 24) & 0xFF;
                int sR = (sv >>> 16) & 0xFF;
                int sG = (sv >>> 8) & 0xFF;
                assertTrue(sA >= 1, name + " _s A < 1");
                if (dA < 255) {
                    assertEquals(255, sA, name + " transparent emissive leak!");
                }
                if (sG >= 230) {
                    assertTrue(sR <= 210, name + " metallic smoothness > 210: " + sR);
                }
                if (sA < 255) {
                    emissiveCount++;
                }
            }
        }
        double stdR = Math.sqrt(Math.max(0.0, (sumR2 / n) - (sumR / n) * (sumR / n)));
        double stdG = Math.sqrt(Math.max(0.0, (sumG2 / n) - (sumG / n) * (sumG / n)));
        assertTrue(stdR <= 16.0 && stdG <= 16.0, name + " _n std > 16: (" + stdR + "," + stdG + ")");
        assertTrue(emissiveCount >= 24, name + " expected glowing emissive detail pixels, got " + emissiveCount);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(
                raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static String canonicalShapedSignature(JsonObject recipe) {
        JsonArray pat = recipe.getAsJsonArray("pattern");
        JsonObject key = recipe.getAsJsonObject("key");
        StringBuilder sb = new StringBuilder();
        for (int r = 0; r < pat.size(); r++) {
            String row = pat.get(r).getAsString();
            for (int c = 0; c < row.length(); c++) {
                char ch = row.charAt(c);
                sb.append(ch == ' ' ? "_" : key.get(String.valueOf(ch)).toString());
                sb.append('|');
            }
            sb.append('/');
        }
        return sb.toString();
    }
}
