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
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Track G Signature Boss Weapon 2:
 * {@code latexcraft:broodmother_crystal_fang}.
 */
class BroodmotherCrystalFangTest {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
        testResRoot = cursor.resolve("src/test/resources");
    }

    @Test
    void weaponStatsCombatMathAndRegistrationContractMatchSpec() throws ReflectiveOperationException {
        assertEquals("broodmother_crystal_fang", ModRelicFangV3.ITEM_ID);
        assertEquals(11.0, BroodmotherCrystalFangItem.TOTAL_ATTACK_DAMAGE, 0.0001);
        assertEquals(10.0F, BroodmotherCrystalFangItem.ATTACK_DAMAGE_MODIFIER, 0.0001F);
        assertEquals(1.4, BroodmotherCrystalFangItem.TOTAL_ATTACK_SPEED, 0.0001);
        assertEquals(-2.6F, BroodmotherCrystalFangItem.ATTACK_SPEED_MODIFIER, 0.0001F);
        assertEquals(1400, BroodmotherCrystalFangItem.DURABILITY);
        assertEquals(100, BroodmotherCrystalFangItem.COOLDOWN_TICKS);
        assertEquals(5.5, BroodmotherCrystalFangItem.SLAM_RADIUS, 0.0001);
        assertEquals(80, BroodmotherCrystalFangItem.REGEN_DURATION_TICKS);
        assertEquals(0, BroodmotherCrystalFangItem.REGEN_AMPLIFIER);

        Method reg = ModRelicFangV3.class.getMethod("register", DeferredRegister.Items.class);
        assertTrue(Modifier.isPublic(reg.getModifiers()) && Modifier.isStatic(reg.getModifiers()));
        assertEquals(DeferredItem.class, reg.getReturnType());

        // Crystal Shatter Slam pure falloff math
        assertEquals(
                BroodmotherCrystalFangItem.SLAM_BASE_MAGIC_DAMAGE,
                BroodmotherCrystalFangItem.computeSlamMagicDamage(0.0),
                0.001F
        );
        float midDmg = BroodmotherCrystalFangItem.computeSlamMagicDamage(2.75);
        float rimDmg = BroodmotherCrystalFangItem.computeSlamMagicDamage(5.5);
        assertTrue(midDmg > rimDmg && rimDmg > 4.0F, "Expected monotonic positive falloff inside 5.5m");
        assertEquals(0.0F, BroodmotherCrystalFangItem.computeSlamMagicDamage(5.51), 0.0001F);
        assertEquals(0.0F, BroodmotherCrystalFangItem.computeSlamMagicDamage(-0.5), 0.0001F);
        assertEquals(0.0F, BroodmotherCrystalFangItem.computeSlamMagicDamage(Double.NaN), 0.0001F);

        assertEquals(1.0F, BroodmotherCrystalFangItem.computeSlamKnockbackScale(0.0), 0.001F);
        assertEquals(0.60F, BroodmotherCrystalFangItem.computeSlamKnockbackScale(5.5), 0.001F);
        assertEquals(0.0F, BroodmotherCrystalFangItem.computeSlamKnockbackScale(6.0), 0.001F);
    }

    @Test
    void sculpted3dModelHas8DisplaySlotsZeroZFightingAndCrisp32x32Texture() throws IOException {
        Path texPath = assetsRoot.resolve("textures/item/broodmother_crystal_fang.png");
        assertTrue(Files.isRegularFile(texPath), "Missing 32x32 texture");
        BufferedImage img = ImageIO.read(texPath.toFile());
        assertNotNull(img);
        assertEquals(32, img.getWidth());
        assertEquals(32, img.getHeight());

        Path itemDefPath = assetsRoot.resolve("items/broodmother_crystal_fang.json");
        JsonObject itemDef = parseNoBom(itemDefPath);
        assertEquals("latexcraft:item/broodmother_crystal_fang",
                itemDef.getAsJsonObject("model").get("model").getAsString());

        Path modelPath = assetsRoot.resolve("models/item/broodmother_crystal_fang.json");
        JsonObject model = parseNoBom(modelPath);

        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display);
        for (String slot : List.of(
                "gui", "firstperson_righthand", "firstperson_lefthand",
                "thirdperson_righthand", "thirdperson_lefthand", "ground", "fixed", "head"
        )) {
            assertTrue(display.has(slot), "Missing display slot: " + slot);
        }

        JsonArray elements = model.getAsJsonArray("elements");
        assertTrue(elements.size() >= 18, "Expected sculpted multi-element 3D weapon (>=18 elems)");

        List<double[]> boxes = new ArrayList<>();
        for (JsonElement el : elements) {
            JsonObject obj = el.getAsJsonObject();
            JsonArray f = obj.getAsJsonArray("from");
            JsonArray t = obj.getAsJsonArray("to");
            double[] b = {
                    f.get(0).getAsDouble(), f.get(1).getAsDouble(), f.get(2).getAsDouble(),
                    t.get(0).getAsDouble(), t.get(1).getAsDouble(), t.get(2).getAsDouble()
            };
            assertTrue(b[3] > b[0] && b[4] > b[1] && b[5] > b[2], "Degenerate element");
            boxes.add(b);
        }

        // Verify zero volume overlap and zero same-side coplanar Z-fighting
        for (int i = 0; i < boxes.size(); i++) {
            double[] a = boxes.get(i);
            for (int j = i + 1; j < boxes.size(); j++) {
                double[] b = boxes.get(j);
                double ox = Math.min(a[3], b[3]) - Math.max(a[0], b[0]);
                double oy = Math.min(a[4], b[4]) - Math.max(a[1], b[1]);
                double oz = Math.min(a[5], b[5]) - Math.max(a[2], b[2]);
                assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4,
                        "3D overlap between elements " + i + " and " + j);
                double[] ov = {ox, oy, oz};
                for (int axis = 0; axis < 3; axis++) {
                    int o1 = (axis + 1) % 3;
                    int o2 = (axis + 2) % 3;
                    if (ov[o1] > 1e-3 && ov[o2] > 1e-3) {
                        assertFalse(Math.abs(a[axis] - b[axis]) < 0.05,
                                "Coplanar min-face Z-fight axis=" + axis + " elems " + i + "/" + j);
                        assertFalse(Math.abs(a[axis + 3] - b[axis + 3]) < 0.05,
                                "Coplanar max-face Z-fight axis=" + axis + " elems " + i + "/" + j);
                    }
                }
            }
        }
    }

    @Test
    void recipeUsesBroodmotherCrystalHeartWithZeroCollisionsAndLangHasFullEnItParity() throws IOException {
        Path recipePath = dataRoot.resolve("recipe/broodmother_crystal_fang.json");
        JsonObject recipe = parseNoBom(recipePath);
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:broodmother_crystal_fang",
                recipe.getAsJsonObject("result").get("id").getAsString());

        JsonObject keyObj = recipe.getAsJsonObject("key");
        boolean usesHeart = false;
        for (Map.Entry<String, JsonElement> entry : keyObj.entrySet()) {
            String ing = entry.getValue().getAsString();
            if ("latexcraft:broodmother_crystal_heart".equals(ing)) {
                usesHeart = true;
            }
            if (ing.startsWith("latexcraft:")) {
                String id = ing.substring("latexcraft:".length());
                assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")),
                        "Unknown latexcraft ingredient: " + ing);
            }
        }
        assertTrue(usesHeart, "Recipe must use latexcraft:broodmother_crystal_heart");

        // Zero shaped recipe pattern collision across ALL existing latexcraft recipes (incl. mirror)
        Map<String, String> bySig = new HashMap<>();
        try (Stream<Path> walk = Files.list(dataRoot.resolve("recipe"))) {
            for (Path rp : walk.filter(p -> p.toString().endsWith(".json")).sorted().toList()) {
                JsonObject obj = parseNoBom(rp);
                if (!"minecraft:crafting_shaped".equals(obj.get("type").getAsString())) {
                    continue;
                }
                String sig = canonicalShapedSignature(obj);
                String prev = bySig.putIfAbsent(sig, rp.getFileName().toString());
                assertTrue(prev == null, "Shaped recipe collision: " + prev + " vs " + rp.getFileName());
            }
        }

        // Bilingual EN/IT fragment parity + escaped percent check
        Path langPath = testResRoot.resolve("_fragments/_v61_fang_lang.json");
        JsonObject lang = parseNoBom(langPath);
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");
        assertTrue(en.size() >= 4, "Expected item name + lore + ability + stats keys");
        assertTrue(en.has("item.latexcraft.broodmother_crystal_fang"));
        for (String k : en.keySet()) {
            String ev = en.get(k).getAsString();
            String iv = it.get(k).getAsString();
            assertFalse(ev.isBlank(), "Blank EN value: " + k);
            assertFalse(iv.isBlank(), "Blank IT value: " + k);
            assertFalse(ev.matches(".*(?<!%)%(?!%).*"), "Unescaped single % in EN: " + k);
            assertFalse(iv.matches(".*(?<!%)%(?!%).*"), "Unescaped single % in IT: " + k);
        }
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static String canonicalShapedSignature(JsonObject obj) {
        JsonArray pat = obj.getAsJsonArray("pattern");
        JsonObject key = obj.getAsJsonObject("key");
        int maxW = 0;
        for (JsonElement r : pat) {
            maxW = Math.max(maxW, r.getAsString().length());
        }
        List<List<String>> grid = new ArrayList<>();
        for (JsonElement r : pat) {
            String s = r.getAsString();
            List<String> row = new ArrayList<>();
            for (int c = 0; c < maxW; c++) {
                char ch = c < s.length() ? s.charAt(c) : ' ';
                row.add(ch == ' ' ? "" : key.get(String.valueOf(ch)).toString());
            }
            grid.add(row);
        }
        StringBuilder fwd = new StringBuilder();
        StringBuilder rev = new StringBuilder();
        for (List<String> row : grid) {
            if (!fwd.isEmpty()) {
                fwd.append('/');
                rev.append('/');
            }
            for (int i = 0; i < row.size(); i++) {
                if (i > 0) {
                    fwd.append(',');
                    rev.append(',');
                }
                fwd.append(row.get(i));
                rev.append(row.get(row.size() - 1 - i));
            }
        }
        return fwd.toString().compareTo(rev.toString()) <= 0 ? fwd.toString() : rev.toString();
    }
}
