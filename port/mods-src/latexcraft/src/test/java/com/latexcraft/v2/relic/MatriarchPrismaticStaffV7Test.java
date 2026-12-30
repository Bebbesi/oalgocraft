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
 * Standalone JUnit 5 verification suite for Wave v1.0.65 Boss 8 Signature Weapon:
 * {@code latexcraft:matriarch_prismatic_staff} ("Matriarch's Prismatic Staff").
 */
class MatriarchPrismaticStaffV7Test {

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
    void combatStats18BlockPiercingBeamAndCrystalSpikeRingPassWithNaNSafety() {
        assertEquals("matriarch_prismatic_staff", ModRelicStaffV7.MATRIARCH_PRISMATIC_STAFF_ID);
        assertEquals(10.5F, MatriarchPrismaticStaffMath.ATTACK_DAMAGE_TOTAL, 1.0E-4F);
        assertEquals(9.5F, MatriarchPrismaticStaffMath.ATTACK_DAMAGE_MODIFIER, 1.0E-4F);
        assertEquals(1.5F, MatriarchPrismaticStaffMath.ATTACK_SPEED_TOTAL, 1.0E-4F);
        assertEquals(-2.5F, MatriarchPrismaticStaffMath.ATTACK_SPEED_MODIFIER, 1.0E-4F);
        assertEquals(1600, MatriarchPrismaticStaffMath.DURABILITY);
        assertEquals(18.0, MatriarchPrismaticStaffMath.BEAM_MAX_RANGE, 1.0E-6);
        assertEquals(90, MatriarchPrismaticStaffMath.STAFF_COOLDOWN_TICKS);

        // 18-block beam corridor intersection checks along +Z forward
        assertTrue(MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                0.0, 1.5, 0.0, 0.0, 0.0, 1.0, 18.0, 0.5, 1.5, 9.0, 0.4));
        assertTrue(MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                0.0, 1.5, 0.0, 0.0, 0.0, 1.0, 18.0, 0.0, 1.5, 17.8, 0.4));
        assertFalse(MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                0.0, 1.5, 0.0, 0.0, 0.0, 1.0, 18.0, 0.0, 1.5, 19.5, 0.4)); // past 18-block beam
        assertFalse(MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                0.0, 1.5, 0.0, 0.0, 0.0, 1.0, 18.0, 0.0, 1.5, -2.0, 0.4)); // behind caster
        assertFalse(MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                0.0, 1.5, 0.0, 0.0, 0.0, 1.0, 18.0, 4.0, 1.5, 8.0, 0.4));  // outside beam corridor
        assertFalse(MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                0.0, 1.5, 0.0, 0.0, 0.0, 1.0, Double.NaN, 0.0, 1.5, 5.0, 0.4));

        // Crystal-Spike Ring eruption radial falloff & knockback scaling
        float centerDmg = MatriarchPrismaticStaffMath.computeSpikeRingDamage(0.5);
        float edgeDmg = MatriarchPrismaticStaffMath.computeSpikeRingDamage(4.2);
        assertTrue(centerDmg > edgeDmg && edgeDmg > 3.5F);
        assertEquals(0.0F, MatriarchPrismaticStaffMath.computeSpikeRingDamage(5.2), 1.0E-4F);
        assertEquals(0.0F, MatriarchPrismaticStaffMath.computeSpikeRingDamage(Double.NaN), 1.0E-4F);

        double liftLight = MatriarchPrismaticStaffMath.computeSpikeVerticalLift(1.5, 0.0);
        double liftHeavy = MatriarchPrismaticStaffMath.computeSpikeVerticalLift(1.5, 0.9);
        assertTrue(liftLight > liftHeavy && liftHeavy >= 0.12);
        assertEquals(0.0, MatriarchPrismaticStaffMath.computeSpikeVerticalLift(Double.POSITIVE_INFINITY, 0.0));

        // TPS-safe trail sample cap
        int samples18 = MatriarchPrismaticStaffMath.computeBeamSampleCount(18.0);
        assertTrue(samples18 >= 10 && samples18 <= 20);
        assertEquals(0, MatriarchPrismaticStaffMath.computeBeamSampleCount(Double.NaN));
    }

    @Test
    void sculpted3DStaffModelEightDisplaySlotsAndLabPbr13TexturesPassStrictBounds() throws IOException {
        Path itemDefPath = assetsRoot.resolve("items/matriarch_prismatic_staff.json");
        assertTrue(Files.isRegularFile(itemDefPath));
        assertNoBom(itemDefPath);
        JsonObject itemDef = JsonParser.parseString(Files.readString(itemDefPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        assertEquals("latexcraft:item/matriarch_prismatic_staff",
                itemDef.getAsJsonObject("model").get("model").getAsString());

        Path modelPath = assetsRoot.resolve("models/item/matriarch_prismatic_staff.json");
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
        assertTrue(elements.size() >= 25, "Expected >=25 sculpted prism staff elements, found " + elements.size());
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

        // Studio LabPBR 1.3 + Bliss anti-bloom maxRGB <= 232 + 0 transparent emissive leaks
        BufferedImage diff = ImageIO.read(assetsRoot.resolve("textures/item/matriarch_prismatic_staff.png").toFile());
        BufferedImage norm = ImageIO.read(assetsRoot.resolve("textures/item/matriarch_prismatic_staff_n.png").toFile());
        BufferedImage spec = ImageIO.read(assetsRoot.resolve("textures/item/matriarch_prismatic_staff_s.png").toFile());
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
        int maxEmissiveRgb = 0;
        int n = 32 * 32;
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                int dArgb = diff.getRGB(x, y);
                int dA = (dArgb >>> 24) & 0xFF;
                int dR = (dArgb >>> 16) & 0xFF;
                int dG = (dArgb >>> 8) & 0xFF;
                int dB = dArgb & 0xFF;

                int nArgb = norm.getRGB(x, y);
                int nA = (nArgb >>> 24) & 0xFF;
                int nR = (nArgb >>> 16) & 0xFF;
                int nG = (nArgb >>> 8) & 0xFF;
                assertTrue(nR >= 90 && nR <= 166 && nG >= 90 && nG <= 166 && nA >= 1);
                sumR += nR;
                sumG += nG;
                sumR2 += (double) nR * nR;
                sumG2 += (double) nG * nG;

                int sArgb = spec.getRGB(x, y);
                int sA = (sArgb >>> 24) & 0xFF;
                int sR = (sArgb >>> 16) & 0xFF;
                int sG = (sArgb >>> 8) & 0xFF;
                assertTrue(sA >= 1);
                if (dA < 255) {
                    assertEquals(255, sA, "Transparent pixel must never leak emissive alpha");
                }
                if (sG >= 230) {
                    metalCount++;
                    assertTrue(sR <= 210, "Harsh mirror-foil metal smoothness sR=" + sR);
                }
                if (sA < 255) {
                    emissiveCount++;
                    maxEmissiveRgb = Math.max(maxEmissiveRgb, Math.max(dR, Math.max(dG, dB)));
                }
            }
        }
        double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - (sumR / n) * (sumR / n)));
        double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - (sumG / n) * (sumG / n)));
        assertTrue(stdR <= 16.0 && stdG <= 16.0);
        assertTrue(metalCount > 50);
        assertTrue(emissiveCount > 150);
        assertTrue(maxEmissiveRgb <= 232, "Bliss anti-bloom cap exceeded: maxEmissiveRgb=" + maxEmissiveRgb);
    }

    @Test
    void recipeLangFragmentAndZeroGcServerSafetyPassAllChecks() throws IOException {
        Path recipePath = dataRoot.resolve("recipe/matriarch_prismatic_staff.json");
        assertTrue(Files.isRegularFile(recipePath));
        assertNoBom(recipePath);
        JsonObject recipe = JsonParser.parseString(Files.readString(recipePath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:matriarch_prismatic_staff",
                recipe.getAsJsonObject("result").get("id").getAsString());

        boolean usesCrown = false;
        for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
            String ing = e.getValue().getAsString();
            assertTrue(ing.startsWith("latexcraft:"));
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    "Recipe references missing item: " + ing);
            if ("latexcraft:matriarch_prismatic_crown".equals(ing)) {
                usesCrown = true;
            }
        }
        assertTrue(usesCrown, "Recipe must require latexcraft:matriarch_prismatic_crown");

        // Conflict-free bilingual EN/IT fragment
        Path langPath = testResRoot.resolve("_fragments/_v65_staff_lang.json");
        assertTrue(Files.isRegularFile(langPath));
        assertNoBom(langPath);
        JsonObject lang = JsonParser.parseString(Files.readString(langPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet());
        for (String k : List.of(
                "item.latexcraft.matriarch_prismatic_staff",
                "tooltip.latexcraft.matriarch_prismatic_staff.lore",
                "tooltip.latexcraft.matriarch_prismatic_staff.ability",
                "tooltip.latexcraft.matriarch_prismatic_staff.passive")) {
            assertTrue(en.has(k) && !en.get(k).getAsString().isBlank());
            assertTrue(it.has(k) && !it.get(k).getAsString().isBlank());
            assertFalse(en.get(k).getAsString().matches(".*(?<!%)%(?!%).*"));
            assertFalse(it.get(k).getAsString().matches(".*(?<!%)%(?!%).*"));
        }

        // Zero-GC & Dedicated-Server Side-Safety source audit
        for (String name : List.of(
                "MatriarchPrismaticStaffMath.java",
                "MatriarchPrismaticStaffItem.java",
                "ModRelicStaffV7.java")) {
            Path p = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/" + name);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), name + " must remain server-safe");
            assertFalse(src.contains("SoundEvents."), name + " must use ModSoundsV2 SFX only");
            assertFalse(src.contains("new Vec3("), name + " must avoid Vec3 allocations");
            assertFalse(src.contains(".subtract("), name + " must use scalar math");
            assertFalse(src.contains(".scale("), name + " must use scalar math");
        }
    }

    private static void assertNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
    }
}
