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
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Wave v1.0.64 Boss 6 Signature Weapon:
 * {@code latexcraft:colossus_vulcan_hammer} ("Vulcanized Siege Greatmaul").
 */
class ColossusVulcanHammerV6Test {

    private static final Set<Double> VALID_MC_ANGLES = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final List<String> REQUIRED_8_DISPLAY_SLOTS = List.of(
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "firstperson_righthand",
            "firstperson_lefthand",
            "gui",
            "ground",
            "fixed",
            "head"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
        testResRoot = cur.resolve("src/test/resources");
    }

    @Test
    void combatStatsSeismicMoltenSlamFalloffAndKnockbackPassWithNaNSafety() {
        assertEquals("colossus_vulcan_hammer", ModRelicHammerV6.COLOSSUS_VULCAN_HAMMER_ID);
        assertEquals(13.0F, ColossusVulcanHammerMath.ATTACK_DAMAGE_TOTAL, 1.0E-4F);
        assertEquals(12.0F, ColossusVulcanHammerMath.ATTACK_DAMAGE_MODIFIER, 1.0E-4F);
        assertEquals(1.1F, ColossusVulcanHammerMath.ATTACK_SPEED_TOTAL, 1.0E-4F);
        assertEquals(-2.9F, ColossusVulcanHammerMath.ATTACK_SPEED_MODIFIER, 1.0E-4F);
        assertEquals(1600, ColossusVulcanHammerMath.DURABILITY);
        assertEquals(100, ColossusVulcanHammerMath.SLAM_COOLDOWN_TICKS);
        assertEquals(6.5, ColossusVulcanHammerMath.SLAM_RADIUS, 1.0E-6);

        // Fall bonus scales linearly above 1.5 blocks and caps cleanly at 6.0F
        assertEquals(0.0F, ColossusVulcanHammerMath.computeFallBonusDamage(1.0), 1.0E-4F);
        assertTrue(ColossusVulcanHammerMath.computeFallBonusDamage(3.5) > 2.5F);
        assertEquals(6.0F, ColossusVulcanHammerMath.computeFallBonusDamage(20.0), 1.0E-4F);
        assertEquals(0.0F, ColossusVulcanHammerMath.computeFallBonusDamage(Double.NaN), 1.0E-4F);

        // Seismic Molten Slam shockwave radial falloff & range boundary
        float centerDmg = ColossusVulcanHammerMath.computeSeismicSlamDamage(0.0, 0.5);
        float edgeDmg = ColossusVulcanHammerMath.computeSeismicSlamDamage(0.0, 5.5);
        float fallSlamDmg = ColossusVulcanHammerMath.computeSeismicSlamDamage(6.0, 0.5);
        assertTrue(centerDmg > edgeDmg && edgeDmg > 4.0F);
        assertTrue(fallSlamDmg > centerDmg && fallSlamDmg <= ColossusVulcanHammerMath.SLAM_MAX_DAMAGE);
        assertEquals(0.0F, ColossusVulcanHammerMath.computeSeismicSlamDamage(4.0, 7.0), 1.0E-4F);
        assertEquals(0.0F, ColossusVulcanHammerMath.computeSeismicSlamDamage(0.0, Double.NaN), 1.0E-4F);

        // Knockback & vertical lift scale cleanly with distance & KB resistance
        double kbLight = ColossusVulcanHammerMath.computeSlamHorizontalKnockback(2.0, 0.0);
        double kbBoss = ColossusVulcanHammerMath.computeSlamHorizontalKnockback(2.0, 0.9);
        assertTrue(kbLight > kbBoss && kbBoss > 0.1);
        double lift = ColossusVulcanHammerMath.computeSlamVerticalLift(2.0, 4.0, 0.0);
        assertTrue(lift >= 0.35 && lift <= 0.85);
        assertEquals(0.0, ColossusVulcanHammerMath.computeSlamHorizontalKnockback(Double.NaN, 0.0));
        assertEquals(0.0, ColossusVulcanHammerMath.computeSlamVerticalLift(Double.POSITIVE_INFINITY, 2.0, 0.0));
    }

    @Test
    void sculpted3DModelEightDisplaySlotsAndLabPbr13TexturesMeetStrictBounds() throws IOException {
        // 1. MC 26.4 client item def
        Path itemDefPath = assetsRoot.resolve("items/colossus_vulcan_hammer.json");
        assertTrue(Files.isRegularFile(itemDefPath));
        assertNoBom(itemDefPath);
        JsonObject itemDef = JsonParser.parseString(Files.readString(itemDefPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        assertEquals("latexcraft:item/colossus_vulcan_hammer",
                itemDef.getAsJsonObject("model").get("model").getAsString());

        // 2. Sculpted 3D warhammer model with 8 display slots & valid MC angles
        Path modelPath = assetsRoot.resolve("models/item/colossus_vulcan_hammer.json");
        assertTrue(Files.isRegularFile(modelPath));
        assertNoBom(modelPath);
        JsonObject model = JsonParser.parseString(Files.readString(modelPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display);
        for (String slot : REQUIRED_8_DISPLAY_SLOTS) {
            assertTrue(display.has(slot), "Missing calibrated display slot: " + slot);
        }
        JsonArray elements = model.getAsJsonArray("elements");
        assertTrue(elements.size() >= 25, "Expected >=25 sculpted warhammer elements, found " + elements.size());
        for (int i = 0; i < elements.size(); i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            JsonArray from = el.getAsJsonArray("from");
            JsonArray to = el.getAsJsonArray("to");
            for (int axis = 0; axis < 3; axis++) {
                double f = from.get(axis).getAsDouble();
                double t = to.get(axis).getAsDouble();
                assertTrue(f >= -16.0 && t <= 32.0 && f < t, "Bad element[" + i + "] bounds");
            }
            if (el.has("rotation")) {
                JsonObject rot = el.getAsJsonObject("rotation");
                assertTrue(VALID_MC_ANGLES.contains(rot.get("angle").getAsDouble()));
                String axis = rot.get("axis").getAsString();
                assertTrue(axis.equals("x") || axis.equals("y") || axis.equals("z"));
            }
        }

        // 3. Diffuse + Studio LabPBR 1.3 (_n calm normal + _s satin metal & glowing molten core, 0 transparent leaks)
        Path diffPath = assetsRoot.resolve("textures/item/colossus_vulcan_hammer.png");
        Path normPath = assetsRoot.resolve("textures/item/colossus_vulcan_hammer_n.png");
        Path specPath = assetsRoot.resolve("textures/item/colossus_vulcan_hammer_s.png");
        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage norm = ImageIO.read(normPath.toFile());
        BufferedImage spec = ImageIO.read(specPath.toFile());
        assertNotNull(diff);
        assertNotNull(norm);
        assertNotNull(spec);
        assertEquals(32, diff.getWidth());
        assertEquals(32, diff.getHeight());
        assertEquals(32, norm.getWidth());
        assertEquals(32, norm.getHeight());
        assertEquals(32, spec.getWidth());
        assertEquals(32, spec.getHeight());

        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        int emissiveCount = 0;
        int metalCount = 0;
        int n = 32 * 32;
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;
                int nArgb = norm.getRGB(x, y);
                int nA = (nArgb >>> 24) & 0xFF;
                int nR = (nArgb >>> 16) & 0xFF;
                int nG = (nArgb >>> 8) & 0xFF;
                assertTrue(nR >= 90 && nR <= 166 && nG >= 90 && nG <= 166 && nA >= 1,
                        "LabPBR _n out of calm bounds at (" + x + "," + y + ")");
                sumR += nR;
                sumG += nG;
                sumR2 += (double) nR * nR;
                sumG2 += (double) nG * nG;

                int sArgb = spec.getRGB(x, y);
                int sA = (sArgb >>> 24) & 0xFF;
                int sR = (sArgb >>> 16) & 0xFF;
                int sG = (sArgb >>> 8) & 0xFF;
                assertTrue(sA >= 1, "LabPBR _s alpha must be >=1");
                if (dA < 255) {
                    assertEquals(255, sA, "Transparent pixel must never leak emissive alpha");
                }
                if (sG >= 230) {
                    metalCount++;
                    assertTrue(sR <= 210, "Harsh mirror-foil metal smoothness sR=" + sR);
                }
                if (sA < 255) {
                    emissiveCount++;
                }
            }
        }
        double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - (sumR / n) * (sumR / n)));
        double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - (sumG / n) * (sumG / n)));
        assertTrue(stdR <= 16.0 && stdG <= 16.0, "Normal map foil noise too high: " + stdR + "," + stdG);
        assertTrue(metalCount > 50, "Expected metallic chrome/bronze swatches");
        assertTrue(emissiveCount > 40, "Expected glowing molten-core emissive swatches");
    }

    @Test
    void recipeLangFragmentAndZeroGcServerSafetyPassAllChecks() throws IOException {
        // 1. MC 26.4 crafting recipe uses colossus_vulcan_heart + valid items
        Path recipePath = dataRoot.resolve("recipe/colossus_vulcan_hammer.json");
        assertTrue(Files.isRegularFile(recipePath));
        assertNoBom(recipePath);
        JsonObject recipe = JsonParser.parseString(Files.readString(recipePath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:colossus_vulcan_hammer",
                recipe.getAsJsonObject("result").get("id").getAsString());

        boolean usesHeart = false;
        for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
            String ing = e.getValue().getAsString();
            assertTrue(ing.startsWith("latexcraft:"));
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    "Recipe references missing item: " + ing);
            if ("latexcraft:colossus_vulcan_heart".equals(ing)) {
                usesHeart = true;
            }
        }
        assertTrue(usesHeart, "Recipe must require latexcraft:colossus_vulcan_heart");

        // 2. Bilingual EN/IT lang fragment under src/test/resources/_fragments/_v64_hammer_lang.json
        Path langPath = testResRoot.resolve("_fragments/_v64_hammer_lang.json");
        assertTrue(Files.isRegularFile(langPath));
        assertNoBom(langPath);
        JsonObject lang = JsonParser.parseString(Files.readString(langPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet());
        for (String k : List.of(
                "item.latexcraft.colossus_vulcan_hammer",
                "tooltip.latexcraft.colossus_vulcan_hammer.lore",
                "tooltip.latexcraft.colossus_vulcan_hammer.ability",
                "tooltip.latexcraft.colossus_vulcan_hammer.passive")) {
            assertTrue(en.has(k) && !en.get(k).getAsString().isBlank());
            assertTrue(it.has(k) && !it.get(k).getAsString().isBlank());
            assertFalse(en.get(k).getAsString().matches(".*(?<!%)%(?!%).*"));
            assertFalse(it.get(k).getAsString().matches(".*(?<!%)%(?!%).*"));
        }

        // 3. Zero-GC & Dedicated-Server Side-Safety source audit
        for (String name : List.of(
                "ColossusVulcanHammerMath.java",
                "ColossusVulcanHammerItem.java",
                "ModRelicHammerV6.java")) {
            Path p = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/" + name);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), name + " must remain server-safe");
            assertFalse(src.contains("SoundEvents."), name + " must use ModSoundsV2 SFX only");
            assertFalse(src.contains("new Vec3("), name + " must avoid Vec3 allocations");
            assertFalse(src.contains(".subtract("), name + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), name + " must use scalar math instead of Vec3.scale");
        }
    }

    private static void assertNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
    }
}
