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
 * Standalone JUnit 5 verification suite for Track G Boss Weapon 1:
 * {@code latexcraft:sovereign_abyssal_whip} ({@link SovereignAbyssalWhipItem},
 * {@link ModRelicWhipV3}, {@link SovereignAbyssalWhipMath}, sculpted 3D item model, 32x32 texture,
 * MC 26.4 crafting recipe, and EN/IT localization fragment).
 */
class TrackGWeaponWhipTest {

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
    void combatStatsConeSweepGeometryAndPullPhysicsMeetContractWithNaNSafety() {
        assertEquals("sovereign_abyssal_whip", ModRelicWhipV3.SOVEREIGN_ABYSSAL_WHIP_ID);
        assertEquals(9.5F, SovereignAbyssalWhipMath.ATTACK_DAMAGE_TOTAL, 1.0E-4F);
        assertEquals(8.5F, SovereignAbyssalWhipMath.ATTACK_DAMAGE_MODIFIER, 1.0E-4F);
        assertEquals(1.6F, SovereignAbyssalWhipMath.ATTACK_SPEED_TOTAL, 1.0E-4F);
        assertEquals(-2.4F, SovereignAbyssalWhipMath.ATTACK_SPEED_MODIFIER, 1.0E-4F);
        assertEquals(1200, SovereignAbyssalWhipMath.DURABILITY);
        assertEquals(80, SovereignAbyssalWhipMath.LASH_COOLDOWN_TICKS);
        assertEquals(10.0, SovereignAbyssalWhipMath.LASH_CONE_RANGE, 1.0E-6);
        assertEquals(60, SovereignAbyssalWhipMath.LASH_SLOWNESS_TICKS);
        assertEquals(1, SovereignAbyssalWhipMath.LASH_SLOWNESS_AMPLIFIER); // Slowness II

        // Cone sweep checks along +Z forward axis
        assertTrue(SovereignAbyssalWhipMath.isInAbyssalLashCone(0.0, 0.0, 5.0, 0.0, 0.0, 1.0));
        assertTrue(SovereignAbyssalWhipMath.isInAbyssalLashCone(2.0, 0.5, 9.5, 0.0, 0.0, 1.0));
        assertTrue(SovereignAbyssalWhipMath.isInAbyssalLashCone(0.9, 0.0, 0.9, 0.0, 0.0, 1.0)); // point blank
        assertFalse(SovereignAbyssalWhipMath.isInAbyssalLashCone(0.0, 0.0, 10.5, 0.0, 0.0, 1.0)); // out of 10-block range
        assertFalse(SovereignAbyssalWhipMath.isInAbyssalLashCone(0.0, 0.0, -4.0, 0.0, 0.0, 1.0)); // behind wielder
        assertFalse(SovereignAbyssalWhipMath.isInAbyssalLashCone(6.0, 0.0, 1.0, 0.0, 0.0, 1.0));  // outside cone angle
        assertFalse(SovereignAbyssalWhipMath.isInAbyssalLashCone(Double.NaN, 0.0, 4.0, 0.0, 0.0, 1.0));

        // Pull vector draws distant hostiles cleanly toward player with finite bounded lift
        SovereignAbyssalWhipMath.Vec3d farPull =
                SovereignAbyssalWhipMath.computeAbyssalPullVector(-8.0, 0.0, 0.0, 0.0);
        assertTrue(farPull.isFinite());
        assertTrue(farPull.x() < -0.5, "Expected strong inward pull along -X, got " + farPull);
        assertTrue(farPull.y() > 0.15 && farPull.y() <= 0.45);

        SovereignAbyssalWhipMath.Vec3d bossPull =
                SovereignAbyssalWhipMath.computeAbyssalPullVector(-8.0, 0.0, 0.0, 1.0);
        assertTrue(bossPull.isFinite());
        assertTrue(Math.abs(bossPull.x()) < Math.abs(farPull.x()), "KB-resistant boss should pull gently");

        // NaN / Infinity safety on pull & arc sampler
        assertEquals(SovereignAbyssalWhipMath.Vec3d.ZERO,
                SovereignAbyssalWhipMath.computeAbyssalPullVector(Double.NaN, 0.0, Double.POSITIVE_INFINITY, 0.0));
        for (int i = 0; i <= 12; i++) {
            double t = i / 12.0;
            SovereignAbyssalWhipMath.Vec3d pt = SovereignAbyssalWhipMath.sampleTentacleArcPoint(
                    0.0, 1.6, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 10.0, 0.85, t);
            assertTrue(pt.isFinite());
        }
    }

    @Test
    void sculpted3DModelEightDisplaySlotsAnd32x32TextureAreValidWithZeroBrokenRefs() throws IOException {
        // 1. MC 26.4 client item definition
        Path itemDefPath = assetsRoot.resolve("items/sovereign_abyssal_whip.json");
        assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
        assertNoBom(itemDefPath);
        JsonObject itemDef = JsonParser.parseString(Files.readString(itemDefPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonObject modelRef = itemDef.getAsJsonObject("model");
        assertEquals("minecraft:model", modelRef.get("type").getAsString());
        assertEquals("latexcraft:item/sovereign_abyssal_whip", modelRef.get("model").getAsString());

        // 2. Sculpted 3D multi-element model with all 8 calibrated display slots
        Path modelPath = assetsRoot.resolve("models/item/sovereign_abyssal_whip.json");
        assertTrue(Files.isRegularFile(modelPath), "Missing 3D model: " + modelPath);
        assertNoBom(modelPath);
        JsonObject model = JsonParser.parseString(Files.readString(modelPath, StandardCharsets.UTF_8))
                .getAsJsonObject();

        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display, "Missing 'display' object in 3D whip model");
        for (String slot : REQUIRED_8_DISPLAY_SLOTS) {
            assertTrue(display.has(slot), "Missing calibrated display slot: " + slot);
            JsonObject slotObj = display.getAsJsonObject(slot);
            assertEquals(3, slotObj.getAsJsonArray("rotation").size());
            assertEquals(3, slotObj.getAsJsonArray("translation").size());
            assertEquals(3, slotObj.getAsJsonArray("scale").size());
        }

        JsonArray elements = model.getAsJsonArray("elements");
        assertNotNull(elements);
        assertTrue(elements.size() >= 20, "Expected rich sculpted >=20-element 3D whip, found " + elements.size());
        for (int i = 0; i < elements.size(); i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            JsonArray from = el.getAsJsonArray("from");
            JsonArray to = el.getAsJsonArray("to");
            for (int axis = 0; axis < 3; axis++) {
                double f = from.get(axis).getAsDouble();
                double t = to.get(axis).getAsDouble();
                assertTrue(f >= -16.0 && t <= 32.0 && f < t,
                        "Invalid element[" + i + "] bounds on axis " + axis + ": " + f + ".." + t);
            }
            if (el.has("rotation")) {
                JsonObject rot = el.getAsJsonObject("rotation");
                assertTrue(VALID_MC_ANGLES.contains(rot.get("angle").getAsDouble()),
                        "Invalid MC rotation angle in element[" + i + "]");
                String axis = rot.get("axis").getAsString();
                assertTrue(axis.equals("x") || axis.equals("y") || axis.equals("z"));
            }
        }

        // 3. Crisp 32x32 RGBA texture atlas
        Path texPath = assetsRoot.resolve("textures/item/sovereign_abyssal_whip.png");
        assertTrue(Files.isRegularFile(texPath), "Missing 32x32 texture: " + texPath);
        BufferedImage img = ImageIO.read(texPath.toFile());
        assertNotNull(img);
        assertEquals(32, img.getWidth(), "Texture width must be 32");
        assertEquals(32, img.getHeight(), "Texture height must be 32");
        int opaqueCount = 0;
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                if (((img.getRGB(x, y) >>> 24) & 0xFF) == 255) {
                    opaqueCount++;
                }
            }
        }
        assertEquals(32 * 32, opaqueCount, "All 32x32 atlas pixels should be cleanly painted opaque swatches");
    }

    @Test
    void recipeAndBilingualLangFragmentAndServerSafetyMeetStrictInvariants() throws IOException {
        // 1. MC 26.4 crafting recipe uses sovereign_abyssal_crown + valid dimension materials
        Path recipePath = dataRoot.resolve("recipe/sovereign_abyssal_whip.json");
        assertTrue(Files.isRegularFile(recipePath), "Missing recipe: " + recipePath);
        assertNoBom(recipePath);
        JsonObject recipe = JsonParser.parseString(Files.readString(recipePath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:sovereign_abyssal_whip",
                recipe.getAsJsonObject("result").get("id").getAsString());

        JsonObject key = recipe.getAsJsonObject("key");
        boolean usesCrown = false;
        for (Map.Entry<String, JsonElement> e : key.entrySet()) {
            String ing = e.getValue().getAsString();
            assertTrue(ing.startsWith("latexcraft:"), "Expected latexcraft ingredient, got " + ing);
            String itemPath = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemPath + ".json")),
                    "Recipe references missing item: " + ing);
            if ("latexcraft:sovereign_abyssal_crown".equals(ing)) {
                usesCrown = true;
            }
        }
        assertTrue(usesCrown, "Recipe must require latexcraft:sovereign_abyssal_crown");

        // 2. Bilingual EN/IT fragment under src/test/resources/_fragments/_v61_whip_lang.json
        Path langPath = testResRoot.resolve("_fragments/_v61_whip_lang.json");
        assertTrue(Files.isRegularFile(langPath), "Missing lang fragment: " + langPath);
        assertNoBom(langPath);
        JsonObject lang = JsonParser.parseString(Files.readString(langPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang fragment keys must have 100% parity");
        for (String reqKey : List.of(
                "item.latexcraft.sovereign_abyssal_whip",
                "tooltip.latexcraft.sovereign_abyssal_whip.lore",
                "tooltip.latexcraft.sovereign_abyssal_whip.ability",
                "tooltip.latexcraft.sovereign_abyssal_whip.passive")) {
            assertTrue(en.has(reqKey) && !en.get(reqKey).getAsString().isBlank(), "Missing EN key: " + reqKey);
            assertTrue(it.has(reqKey) && !it.get(reqKey).getAsString().isBlank(), "Missing IT key: " + reqKey);
            assertFalse(en.get(reqKey).getAsString().matches(".*(?<!%)%(?!%).*"), "Unescaped % in EN: " + reqKey);
            assertFalse(it.get(reqKey).getAsString().matches(".*(?<!%)%(?!%).*"), "Unescaped % in IT: " + reqKey);
        }

        // 3. Dedicated-server safety & zero vanilla SoundEvents.* placeholders
        for (String javaName : List.of(
                "SovereignAbyssalWhipMath.java",
                "SovereignAbyssalWhipItem.java",
                "ModRelicWhipV3.java")) {
            Path srcPath = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/" + javaName);
            assertNoBom(srcPath);
            String src = Files.readString(srcPath, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), javaName + " must remain dedicated-server safe");
            assertFalse(src.contains("SoundEvents."), javaName + " must use custom ModSoundsV2 audio only");
        }
    }

    private static void assertNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
    }
}
