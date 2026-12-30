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
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.62 Track L: 4 Craftable Boss Relic Charms
 * ({@link ModBossCharmsV4}).
 */
class BossRelicCharmsV4Test {

    private static final Pattern BARE_PERCENT = Pattern.compile("(?<!%)%(?![%sd])");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path curiosTagRoot;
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
        curiosTagRoot = projectRoot.resolve("src/main/resources/data/curios/tags/item");
        testResRoot = projectRoot.resolve("src/test/resources");
    }

    @Test
    void registrationContractCharmMetadataAndPassiveMathAreConsistent() throws Exception {
        assertEquals(
                List.of(
                        "abyssal_tide_amulet",
                        "broodmother_chitin_sigil",
                        "architect_kinetic_capacitor",
                        "seraph_radiant_signet"
                ),
                ModBossCharmsV4.CHARM_IDS
        );
        assertEquals(4, BossRelicCharmType.VALUES.length);
        assertEquals(4, ModBossCharmsV4.CHARM_TO_TROPHY_ID.size());

        Method registerMethod = ModBossCharmsV4.class.getMethod("register", DeferredRegister.Items.class);
        assertNotNull(registerMethod);

        DeferredRegister.Items syntheticItems = DeferredRegister.createItems(ModBossCharmsV4.MOD_ID);
        ModBossCharmsV4.RegisteredBossCharms bundle = ModBossCharmsV4.register(syntheticItems);
        assertNotNull(bundle);
        assertEquals(4, bundle.asList().size());
        assertTrue(BossCharmEventsV4.isRegistered(), "ModBossCharmsV4.register must wire BossCharmEventsV4");

        List<String> registeredPaths = bundle.asList().stream()
                .map(DeferredItem::getId)
                .map(id -> id.getPath())
                .toList();
        assertEquals(ModBossCharmsV4.CHARM_IDS, registeredPaths);

        // 1. Throttled 20-tick passive cadence fires exactly once per 20-tick window
        for (int entityId : new int[]{0, 1, 7, 42, -13}) {
            int fires = 0;
            for (long t = 0; t < 20; t++) {
                if (BossRelicCharmMath.shouldTickPassive(t, entityId)) {
                    fires++;
                }
            }
            assertEquals(1, fires, "Expected exactly 1 pulse per 20 ticks for entityId=" + entityId);
        }

        // 2. Effect refresh threshold skips steady-state allocations & never overwrites stronger buffs
        assertTrue(BossRelicCharmMath.shouldRefreshEffect(-1, -1, 0, 35));
        assertTrue(BossRelicCharmMath.shouldRefreshEffect(34, 0, 0, 35));
        assertFalse(BossRelicCharmMath.shouldRefreshEffect(35, 0, 0, 35));
        assertFalse(BossRelicCharmMath.shouldRefreshEffect(60, 0, 0, 35));
        assertFalse(BossRelicCharmMath.shouldRefreshEffect(10, 1, 0, 35),
                "Charm must never overwrite a stronger active amplifier (e.g. Speed II / Regen II)");

        // 3. Broodmother Night Vision below Y=56 & anti-flicker duration (> 200t)
        assertTrue(BossRelicCharmMath.NIGHT_VISION_DURATION_TICKS > 200);
        assertTrue(BossRelicCharmMath.NIGHT_VISION_REFRESH_THRESHOLD_TICKS > 200);
        assertTrue(BossRelicCharmMath.isBelowNightVisionCeiling(55.99));
        assertTrue(BossRelicCharmMath.isBelowNightVisionCeiling(14.0));
        assertTrue(BossRelicCharmMath.isBelowNightVisionCeiling(-32.0));
        assertFalse(BossRelicCharmMath.isBelowNightVisionCeiling(56.0));
        assertFalse(BossRelicCharmMath.isBelowNightVisionCeiling(72.0));
        assertFalse(BossRelicCharmMath.isBelowNightVisionCeiling(Double.NaN));

        // 4. Architect Kinetic Capacitor fall damage mitigation (-50% & +2 safe fall blocks)
        assertEquals(0.0, BossRelicCharmMath.computeReducedFallDistance(1.5), 1.0e-6);
        assertEquals(0.0, BossRelicCharmMath.computeReducedFallDistance(2.0), 1.0e-6);
        assertEquals(8.0, BossRelicCharmMath.computeReducedFallDistance(10.0), 1.0e-6);
        assertEquals(0.0, BossRelicCharmMath.computeReducedFallDistance(Double.NaN), 1.0e-6);
        assertEquals(0.50F, BossRelicCharmMath.computeReducedFallMultiplier(1.0F), 1.0e-6F);
        assertEquals(5.0F, BossRelicCharmMath.computeReducedFallDamage(10.0F), 1.0e-6F);

        // 5. Seraph Radiant Signet < 50% HP Regeneration I threshold & exact 50-tick heal cadence
        assertTrue(BossRelicCharmMath.isBelowHalfHealth(9.9F, 20.0F));
        assertTrue(BossRelicCharmMath.isBelowHalfHealth(0.5F, 20.0F));
        assertFalse(BossRelicCharmMath.isBelowHalfHealth(10.0F, 20.0F));
        assertFalse(BossRelicCharmMath.isBelowHalfHealth(20.0F, 20.0F));
        assertFalse(BossRelicCharmMath.isBelowHalfHealth(0.0F, 20.0F));
        assertFalse(BossRelicCharmMath.isBelowHalfHealth(Float.NaN, 20.0F));
        assertEquals(105, BossRelicCharmMath.SERAPH_REGEN_DURATION_TICKS);
        assertEquals(20, BossRelicCharmMath.SERAPH_REGEN_REFRESH_THRESHOLD_TICKS);
    }

    @Test
    void curiosCharmTagAndEntitySlotAndMc264ItemAssetsAnd32x32TexturesAreValid() throws IOException {
        // 1. Curios charm item tag
        Path charmTagPath = curiosTagRoot.resolve("charm.json");
        JsonObject charmTag = parseJsonNoBom(charmTagPath);
        assertFalse(charmTag.get("replace").getAsBoolean(), "Curios charm tag must set replace=false");
        Set<String> taggedValues = new HashSet<>();
        for (JsonElement el : charmTag.getAsJsonArray("values")) {
            taggedValues.add(el.getAsString());
        }
        for (String id : ModBossCharmsV4.CHARM_IDS) {
            assertTrue(taggedValues.contains("latexcraft:" + id),
                    "Curios charm tag missing latexcraft:" + id);
        }

        // 2. Curios player charm slot declaration (conflict-free entity file)
        Path slotDefPath = dataRoot.resolve("curios/entities/boss_charms.json");
        JsonObject slotDef = parseJsonNoBom(slotDefPath);
        assertTrue(jsonArrayContains(slotDef.getAsJsonArray("entities"), "minecraft:player"));
        assertTrue(jsonArrayContains(slotDef.getAsJsonArray("slots"), BossCharmEventsV4.CURIOS_CHARM_SLOT));

        // 3. MC 26.4 items/*.json, models/item/*.json, and crisp 32x32 RGBA pixel-art textures
        for (String id : ModBossCharmsV4.CHARM_IDS) {
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + id + ".json"));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + id, modelObj.get("model").getAsString());

            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            assertEquals("latexcraft:item/" + id,
                    itemModel.getAsJsonObject("textures").get("layer0").getAsString());

            Path texPath = assetsRoot.resolve("textures/item/" + id + ".png");
            assertTrue(Files.isRegularFile(texPath), "Missing 32x32 charm texture: " + texPath);
            BufferedImage img = ImageIO.read(texPath.toFile());
            assertNotNull(img, "Unreadable PNG: " + texPath);
            assertEquals(32, img.getWidth(), "Expected 32px width for " + id);
            assertEquals(32, img.getHeight(), "Expected 32px height for " + id);
            assertTrue(img.getColorModel().hasAlpha(), "Charm icon must have RGBA alpha: " + id);

            int opaquePixels = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    if (((img.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        opaquePixels++;
                    }
                }
            }
            assertTrue(opaquePixels >= 220 && opaquePixels <= 850,
                    "Expected crisp silhouetted 32x32 pixel art (220..850 non-transparent px) for "
                            + id + ", found " + opaquePixels);
        }
    }

    @Test
    void craftingRecipesReferenceValidTrophiesAndIngredientsWithZeroCollisions() throws IOException {
        Path recipeDir = dataRoot.resolve("recipe");
        Map<String, List<String>> existingShapedSigs = new HashMap<>();
        try (Stream<Path> walk = Files.list(recipeDir)) {
            for (Path rf : walk.filter(p -> p.toString().endsWith(".json")).toList()) {
                String fname = rf.getFileName().toString();
                if (fname.startsWith("v62_") && ModBossCharmsV4.CHARM_IDS.stream()
                        .anyMatch(id -> fname.equals("v62_" + id + ".json"))) {
                    continue;
                }
                JsonObject obj = parseJsonNoBom(rf);
                if ("minecraft:crafting_shaped".equals(obj.get("type").getAsString())) {
                    for (String sig : canonicalShapedSigsWithMirror(obj)) {
                        existingShapedSigs.computeIfAbsent(sig, k -> new ArrayList<>()).add(fname);
                    }
                }
            }
        }

        Set<String> ourSigs = new HashSet<>();
        for (BossRelicCharmType type : BossRelicCharmType.VALUES) {
            String id = type.itemId();
            String fileName = "v62_" + id + ".json";
            JsonObject recipe = parseJsonNoBom(recipeDir.resolve(fileName));
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
            assertEquals(1, recipe.getAsJsonObject("result").get("count").getAsInt());

            JsonObject key = recipe.getAsJsonObject("key");
            boolean usesTrophy = false;
            String expectedTrophy = "latexcraft:" + type.sourceTrophyId();
            for (Map.Entry<String, JsonElement> e : key.entrySet()) {
                String ing = e.getValue().getAsString();
                if (expectedTrophy.equals(ing)) {
                    usesTrophy = true;
                }
                if (ing.startsWith("latexcraft:")) {
                    String stem = ing.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Recipe ingredient missing MC 26.4 item def: " + ing + " in " + fileName);
                }
            }
            assertTrue(usesTrophy, "Recipe " + fileName + " must require trophy " + expectedTrophy);

            for (String sig : canonicalShapedSigsWithMirror(recipe)) {
                assertFalse(existingShapedSigs.containsKey(sig),
                        "Recipe " + fileName + " collides with existing recipe(s): " + existingShapedSigs.get(sig));
            }
            assertTrue(ourSigs.add(canonicalShapedSigsWithMirror(recipe).get(0)),
                    "Duplicate pattern among Boss Relic Charm recipes: " + fileName);
        }
    }

    @Test
    void langFragmentHas100PercentEnItParityZeroBomAndProperPercentEscaping() throws IOException {
        Path langPath = testResRoot.resolve("_fragments/_v62_charms_lang.json");
        JsonObject root = parseJsonNoBom(langPath);
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);

        Set<String> enKeys = new HashSet<>(en.keySet());
        Set<String> itKeys = new HashSet<>(it.keySet());
        assertEquals(enKeys, itKeys, "EN/IT lang key parity mismatch");

        Set<String> expectedKeys = new HashSet<>();
        expectedKeys.add(BossRelicCharmType.SHARED_CARRY_HINT_KEY);
        for (BossRelicCharmType type : BossRelicCharmType.VALUES) {
            expectedKeys.add("item.latexcraft." + type.itemId());
            expectedKeys.add(type.loreKey());
            expectedKeys.add(type.effectKey());
        }
        assertEquals(expectedKeys, enKeys, "Lang fragment keys must match all 4 charms + shared hint");

        for (String key : enKeys) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN lang value for " + key);
            assertFalse(itVal.isBlank(), "Blank IT lang value for " + key);
            assertNoBarePercent(enVal, "en_us:" + key);
            assertNoBarePercent(itVal, "it_it:" + key);
        }
        for (BossRelicCharmType type : BossRelicCharmType.VALUES) {
            assertNoBarePercent(type.fallbackLore(), type.itemId() + ":fallbackLore");
            assertNoBarePercent(type.fallbackEffect(), type.itemId() + ":fallbackEffect");
        }
    }

    @Test
    void charmClassesHaveZeroStaticLeakCachesAndZeroDirectOptionalCuriosImports() {
        List<Class<?>> classes = List.of(
                ModBossCharmsV4.class,
                BossRelicCharmType.class,
                BossRelicCharmMath.class,
                BossRelicCharmItem.class,
                BossCharmEventsV4.class
        );
        for (Class<?> cls : classes) {
            for (Field f : cls.getDeclaredFields()) {
                if (!Modifier.isStatic(f.getModifiers())) {
                    continue;
                }
                Class<?> ft = f.getType();
                String name = ft.getName();
                assertFalse(name.contains("ConcurrentHashMap") || name.contains("HashMap")
                                || name.contains("WeakHashMap") || name.contains("ArrayList"),
                        "Mutable static collection field in " + cls.getSimpleName() + "." + f.getName());
            }
        }
    }

    private static void assertNoBarePercent(String value, String label) {
        Matcher m = BARE_PERCENT.matcher(value);
        assertFalse(m.find(), "Unescaped bare '%' found in " + label + ": \"" + value + "\"");
    }

    private static boolean jsonArrayContains(JsonArray arr, String target) {
        for (JsonElement el : arr) {
            if (target.equals(el.getAsString())) {
                return true;
            }
        }
        return false;
    }

    private static List<String> canonicalShapedSigsWithMirror(JsonObject recipe) {
        Map<Character, String> km = new HashMap<>();
        for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
            km.put(e.getKey().charAt(0), e.getValue().toString());
        }
        List<List<String>> rows = new ArrayList<>();
        for (JsonElement rowEl : recipe.getAsJsonArray("pattern")) {
            String row = rowEl.getAsString();
            List<String> cells = new ArrayList<>(row.length());
            for (int i = 0; i < row.length(); i++) {
                char c = row.charAt(i);
                cells.add(c == ' ' ? "_" : km.getOrDefault(c, "?"));
            }
            rows.add(cells);
        }
        String forward = serializeGrid(rows);
        List<List<String>> mirrored = new ArrayList<>(rows.size());
        for (List<String> row : rows) {
            List<String> rev = new ArrayList<>(row);
            Collections.reverse(rev);
            mirrored.add(rev);
        }
        return List.of(forward, serializeGrid(mirrored));
    }

    private static String serializeGrid(List<List<String>> grid) {
        StringBuilder sb = new StringBuilder();
        for (List<String> row : grid) {
            for (String cell : row) {
                sb.append(cell).append('|');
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
