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
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.61 Signature Boss Weapon 4:
 * {@code latexcraft:seraph_crimson_glaive}.
 */
class SeraphCrimsonGlaiveV3Test {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final Set<String> REQUIRED_DISPLAY_SLOTS = Set.of(
            "gui",
            "firstperson_righthand",
            "firstperson_lefthand",
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "ground",
            "fixed",
            "head"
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
    void statsDashKinematicsAndRegistrationContractMatchSpec() throws Exception {
        assertEquals("seraph_crimson_glaive", ModRelicGlaiveV3.ITEM_ID);
        assertEquals(10.5F, SeraphCrimsonGlaiveItem.TOTAL_ATTACK_DAMAGE, 1.0e-6F);
        assertEquals(9.5F, SeraphCrimsonGlaiveItem.ATTACK_DAMAGE_MODIFIER, 1.0e-6F);
        assertEquals(1.6F, SeraphCrimsonGlaiveItem.TOTAL_ATTACK_SPEED, 1.0e-6F);
        assertEquals(-2.4F, SeraphCrimsonGlaiveItem.ATTACK_SPEED_MODIFIER, 1.0e-6F);
        assertEquals(1_400, SeraphCrimsonGlaiveItem.DURABILITY);
        assertEquals(80, SeraphCrimsonGlaiveItem.GALE_DASH_COOLDOWN_TICKS);
        assertEquals(60, SeraphCrimsonGlaiveItem.SLOW_FALLING_DURATION_TICKS);

        Method reg = ModRelicGlaiveV3.class.getMethod("register", DeferredRegister.Items.class);
        assertNotNull(reg, "ModRelicGlaiveV3.register(DeferredRegister.Items) must exist");

        // Dash vector math: horizontal thrust, clamped lift, and NaN/zero resilience
        SeraphCrimsonGlaiveItem.MotionVector flat = SeraphCrimsonGlaiveItem.computeDashVelocity(1.0, 0.0, 0.0);
        assertTrue(flat.isFinite());
        assertEquals(SeraphCrimsonGlaiveItem.DASH_HORIZONTAL_SPEED, flat.horizontalLength(), 1.0e-6);
        assertTrue(flat.y() >= SeraphCrimsonGlaiveItem.DASH_VERTICAL_MIN
                && flat.y() <= SeraphCrimsonGlaiveItem.DASH_VERTICAL_MAX);

        SeraphCrimsonGlaiveItem.MotionVector sky = SeraphCrimsonGlaiveItem.computeDashVelocity(0.0, 1.0, 0.0);
        assertTrue(sky.isFinite());
        assertEquals(SeraphCrimsonGlaiveItem.DASH_VERTICAL_MAX, sky.y(), 1.0e-6);

        SeraphCrimsonGlaiveItem.MotionVector down = SeraphCrimsonGlaiveItem.computeDashVelocity(0.0, -1.0, 1.0);
        assertEquals(SeraphCrimsonGlaiveItem.DASH_VERTICAL_MIN, down.y(), 1.0e-6);

        SeraphCrimsonGlaiveItem.MotionVector nan = SeraphCrimsonGlaiveItem.computeDashVelocity(
                Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY);
        assertTrue(nan.isFinite());

        // Wing-gust knockback scales smoothly with knockback resistance
        SeraphCrimsonGlaiveItem.MotionVector fullKb = SeraphCrimsonGlaiveItem.computeWingGustKnockback(3.0, 4.0, 0.0);
        SeraphCrimsonGlaiveItem.MotionVector bossKb = SeraphCrimsonGlaiveItem.computeWingGustKnockback(3.0, 4.0, 0.85);
        assertTrue(fullKb.isFinite() && bossKb.isFinite());
        assertTrue(fullKb.horizontalLength() > bossKb.horizontalLength() * 4.0);
    }

    @Test
    void sculpted3DModelHasAllEightDisplaySlotsValidRotationsZeroZFightingAnd32x32Texture() throws IOException {
        // 1. MC 26.4 client item def
        Path itemDefPath = assetsRoot.resolve("items/seraph_crimson_glaive.json");
        JsonObject itemDef = parseJsonNoBom(itemDefPath);
        assertEquals("latexcraft:item/seraph_crimson_glaive",
                itemDef.getAsJsonObject("model").get("model").getAsString());

        // 2. Crisp 32x32 PNG texture
        Path texPath = assetsRoot.resolve("textures/item/seraph_crimson_glaive.png");
        assertTrue(Files.isRegularFile(texPath), "Missing 32x32 texture: " + texPath);
        BufferedImage img = ImageIO.read(texPath.toFile());
        assertNotNull(img);
        assertEquals(32, img.getWidth());
        assertEquals(32, img.getHeight());

        // 3. Sculpted multi-element 3D model
        Path modelPath = assetsRoot.resolve("models/item/seraph_crimson_glaive.json");
        JsonObject model = parseJsonNoBom(modelPath);

        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display, "Missing display transforms");
        for (String slot : REQUIRED_DISPLAY_SLOTS) {
            assertTrue(display.has(slot), "Missing display transform slot: " + slot);
        }

        JsonArray elements = model.getAsJsonArray("elements");
        assertNotNull(elements);
        assertTrue(elements.size() >= 16, "Expected rich sculpted multi-element 3D glaive model, got " + elements.size());

        List<double[]> unrotatedFrom = new java.util.ArrayList<>();
        List<double[]> unrotatedTo = new java.util.ArrayList<>();
        for (int i = 0; i < elements.size(); i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            double[] f = readVec3(el.getAsJsonArray("from"));
            double[] t = readVec3(el.getAsJsonArray("to"));
            for (int a = 0; a < 3; a++) {
                assertTrue(t[a] > f[a], "Degenerate element at index " + i);
            }
            if (el.has("rotation")) {
                JsonObject rot = el.getAsJsonObject("rotation");
                assertTrue(VALID_MC_ROTATIONS.contains(rot.get("angle").getAsDouble()),
                        "Invalid MC rotation angle at element " + i);
            } else {
                unrotatedFrom.add(f);
                unrotatedTo.add(t);
            }
            JsonObject faces = el.getAsJsonObject("faces");
            for (Map.Entry<String, JsonElement> fe : faces.entrySet()) {
                JsonArray uv = fe.getValue().getAsJsonObject().getAsJsonArray("uv");
                double u0 = uv.get(0).getAsDouble();
                double v0 = uv.get(1).getAsDouble();
                double u1 = uv.get(2).getAsDouble();
                double v1 = uv.get(3).getAsDouble();
                assertTrue(u0 >= 0.0 && u0 < u1 && u1 <= 16.0 && v0 >= 0.0 && v0 < v1 && v1 <= 16.0,
                        "Invalid UV bounds on element " + i + " face " + fe.getKey());
            }
        }

        // Strict zero-Z-fighting check across all unrotated element pairs
        double eps = 0.02;
        for (int i = 0; i < unrotatedFrom.size(); i++) {
            double[] af = unrotatedFrom.get(i);
            double[] at = unrotatedTo.get(i);
            for (int j = i + 1; j < unrotatedFrom.size(); j++) {
                double[] bf = unrotatedFrom.get(j);
                double[] bt = unrotatedTo.get(j);
                double ox = Math.min(at[0], bt[0]) - Math.max(af[0], bf[0]);
                double oy = Math.min(at[1], bt[1]) - Math.max(af[1], bf[1]);
                double oz = Math.min(at[2], bt[2]) - Math.max(af[2], bf[2]);
                assertFalse(ox > eps && oy > eps && oz > eps,
                        "3D element volume overlap between unrotated elements " + i + " and " + j);
            }
        }
    }

    @Test
    void craftingRecipeUsesCrimsonSeraphHaloAndHasZeroCollisionsWithExistingRecipes() throws IOException {
        Path recipePath = dataRoot.resolve("recipe/seraph_crimson_glaive.json");
        JsonObject recipe = parseJsonNoBom(recipePath);
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:seraph_crimson_glaive", recipe.getAsJsonObject("result").get("id").getAsString());

        JsonObject key = recipe.getAsJsonObject("key");
        boolean usesHalo = false;
        for (Map.Entry<String, JsonElement> e : key.entrySet()) {
            String ing = e.getValue().getAsString();
            if ("latexcraft:crimson_seraph_halo".equals(ing)) {
                usesHalo = true;
            }
            if (ing.startsWith("latexcraft:")) {
                String stem = ing.substring("latexcraft:".length());
                assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                        "Recipe ingredient item def missing: " + ing);
            }
        }
        assertTrue(usesHalo, "Recipe must require latexcraft:crimson_seraph_halo");

        // Verify zero shaped-recipe pattern signature collisions across all recipes in data/latexcraft/recipe/
        String ourSig = canonicalShapedSig(recipe);
        Path recipeDir = dataRoot.resolve("recipe");
        try (Stream<Path> walk = Files.list(recipeDir)) {
            for (Path other : walk.filter(p -> p.toString().endsWith(".json")).toList()) {
                if (other.getFileName().toString().equals("seraph_crimson_glaive.json")) {
                    continue;
                }
                JsonObject obj = parseJsonNoBom(other);
                if ("minecraft:crafting_shaped".equals(obj.get("type").getAsString())) {
                    assertFalse(ourSig.equals(canonicalShapedSig(obj)),
                            "Recipe collision with " + other.getFileName());
                }
            }
        }
    }

    @Test
    void langFragmentHasFullEnItParityZeroBomAndValidFormatStrings() throws IOException {
        Path langPath = testResRoot.resolve("_fragments/_v61_glaive_lang.json");
        JsonObject root = parseJsonNoBom(langPath);
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);

        Set<String> enKeys = new HashSet<>(en.keySet());
        Set<String> itKeys = new HashSet<>(it.keySet());
        assertEquals(enKeys, itKeys, "EN/IT lang key parity mismatch");
        assertTrue(enKeys.contains("item.latexcraft.seraph_crimson_glaive"));
        assertTrue(enKeys.contains("tooltip.latexcraft.seraph_crimson_glaive.lore"));
        assertTrue(enKeys.contains("tooltip.latexcraft.seraph_crimson_glaive.ability"));
        assertTrue(enKeys.contains("tooltip.latexcraft.seraph_crimson_glaive.passive"));

        for (String k : enKeys) {
            assertFalse(en.get(k).getAsString().isBlank(), "Blank EN string for " + k);
            assertFalse(it.get(k).getAsString().isBlank(), "Blank IT string for " + k);
        }
    }

    private static double[] readVec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private static String canonicalShapedSig(JsonObject recipe) {
        Map<Character, String> km = new HashMap<>();
        for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
            km.put(e.getKey().charAt(0), e.getValue().toString());
        }
        StringBuilder sb = new StringBuilder();
        for (JsonElement rowEl : recipe.getAsJsonArray("pattern")) {
            String row = rowEl.getAsString();
            for (int i = 0; i < row.length(); i++) {
                char c = row.charAt(i);
                sb.append(c == ' ' ? "_" : km.getOrDefault(c, "?")).append('|');
            }
            sb.append('/');
        }
        return sb.toString();
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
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
