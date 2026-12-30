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
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.65 Boss 7 &amp; Boss 8 Relic Charms
 * ({@link ModBossCharmsV7} and {@link BossCharmEventsV7} — completing 8/8 Boss Charms).
 */
class BossRelicCharmsV7Test {

    private static final Pattern BARE_PERCENT = Pattern.compile("(?<!%)%(?![%sd])");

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
    void registrationContractPassiveMathAndZeroCuriosBytecodeIsolationPass() throws IOException {
        assertEquals(
                List.of("behemoth_hadal_gill_charm", "matriarch_prism_focus_charm"),
                ModBossCharmsV7.CHARM_IDS);
        assertEquals(2, BossRelicCharmV7Type.VALUES.length);
        assertEquals(
                "behemoth_abyssal_fang",
                ModBossCharmsV7.CHARM_TO_TROPHY_ID.get("behemoth_hadal_gill_charm"));
        assertEquals(
                "matriarch_prismatic_crown",
                ModBossCharmsV7.CHARM_TO_TROPHY_ID.get("matriarch_prism_focus_charm"));

        DeferredRegister.Items syntheticItems = DeferredRegister.createItems(ModBossCharmsV7.MOD_ID);
        ModBossCharmsV7.RegisteredBossCharmsV7 bundle = ModBossCharmsV7.register(syntheticItems);
        assertNotNull(bundle);
        assertEquals(2, bundle.asList().size());
        assertTrue(BossCharmEventsV7.isRegistered(), "ModBossCharmsV7.register must attach BossCharmEventsV7");
        assertEquals(
                ModBossCharmsV7.CHARM_IDS,
                bundle.asList().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());

        // Throttled 20-tick cadence & exact alignment with 240-tick (12s) Absorption refresh
        assertEquals(0L, BossRelicCharmV7Math.ABSORPTION_SHIELD_PERIOD_TICKS % BossRelicCharmV7Math.PASSIVE_TICK_INTERVAL);
        for (int entityId : new int[]{0, 5, 19, 107}) {
            int passiveFires = 0;
            int shieldFires = 0;
            for (long t = 0; t < BossRelicCharmV7Math.ABSORPTION_SHIELD_PERIOD_TICKS; t++) {
                boolean p = BossRelicCharmV7Math.shouldTickPassive(t, entityId);
                boolean s = BossRelicCharmV7Math.shouldRefreshAbsorptionShield(t, entityId);
                if (p) {
                    passiveFires++;
                }
                if (s) {
                    assertTrue(p, "Absorption refresh tick must align with passive tick");
                    shieldFires++;
                }
            }
            assertEquals(12, passiveFires);
            assertEquals(1, shieldFires);
        }

        // Matriarch Underground Night Vision rules (Y < 60, dim sky light, or Latex Dimension)
        assertTrue(BossRelicCharmV7Math.NIGHT_VISION_DURATION_TICKS > 200);
        assertTrue(BossRelicCharmV7Math.NIGHT_VISION_REFRESH_THRESHOLD_TICKS > 200);
        assertTrue(BossRelicCharmV7Math.shouldGrantUndergroundNightVision(42.0, 15, false));
        assertTrue(BossRelicCharmV7Math.shouldGrantUndergroundNightVision(80.0, 4, false));
        assertTrue(BossRelicCharmV7Math.shouldGrantUndergroundNightVision(80.0, 15, true));
        assertFalse(BossRelicCharmV7Math.shouldGrantUndergroundNightVision(80.0, 15, false));
        assertFalse(BossRelicCharmV7Math.shouldGrantUndergroundNightVision(Double.NaN, 15, false));

        // Matriarch Periodic Absorption Shield rules (never clobbers stronger Golden Apple / Trophy shields)
        assertTrue(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(0.0F, -1, -1));
        assertTrue(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(2.0F, 280, 0));
        assertTrue(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(4.0F, 120, 0));
        assertFalse(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(4.0F, 300, 0));
        assertFalse(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(12.0F, 400, 2));
        assertFalse(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(1.0F, 100, 1));
        assertTrue(BossRelicCharmV7Math.shouldTopUpAbsorptionShield(Float.NaN, 300, 0));

        // Haste II & Liquid-Latex Swim Boost constants
        assertEquals(1, BossRelicCharmV7Math.HASTE_AMPLIFIER);
        assertEquals(1, BossRelicCharmV7Math.LATEX_SWIM_SPEED_AMPLIFIER);
        assertTrue(BossRelicCharmV7Math.LATEX_SWIM_SPEED_BONUS > 0.0);

        // Zero direct Curios API / client imports / static leak caches in all V7 charm Java files
        Path relicDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        String forbiddenCuriosPkg = "top." + "theillusivec4.curios";
        String forbiddenClientPkg = "net.minecraft." + "client.";
        for (String fn : List.of(
                "ModBossCharmsV7.java",
                "BossCharmEventsV7.java",
                "BossRelicCharmV7Item.java",
                "BossRelicCharmV7Type.java",
                "BossRelicCharmV7Math.java"
        )) {
            String src = Files.readString(relicDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains(forbiddenCuriosPkg), fn + " must NOT reference Curios directly!");
            assertFalse(src.contains(forbiddenClientPkg), fn + " must NOT import client classes!");
            assertFalse(src.contains("ConcurrentHashMap"), fn + " must NOT retain static entity maps!");
        }
    }

    @Test
    void curiosFragmentAssets32x32TexturesZeroCollisionRecipesAndEnItLangPass() throws IOException {
        // 1. Conflict-free Curios charm tag fragment contains both V7 charms (shared charm.json untouched)
        Path curiosFragPath = testResRoot.resolve("_fragments/_v65_curios_charm_fragment.json");
        JsonObject curiosFrag = parseNoBom(curiosFragPath);
        assertEquals("data/curios/tags/item/charm.json", curiosFrag.get("target").getAsString());
        assertFalse(curiosFrag.get("replace").getAsBoolean());
        Set<String> fragVals = new HashSet<>();
        for (JsonElement el : curiosFrag.getAsJsonArray("values")) {
            fragVals.add(el.getAsString());
        }
        assertEquals(2, fragVals.size());

        for (String cid : ModBossCharmsV7.CHARM_IDS) {
            assertTrue(fragVals.contains("latexcraft:" + cid), "Curios fragment missing latexcraft:" + cid);

            JsonObject itemDef = parseNoBom(assetsRoot.resolve("items/" + cid + ".json"));
            assertEquals("latexcraft:item/" + cid, itemDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject model = parseNoBom(assetsRoot.resolve("models/item/" + cid + ".json"));
            assertEquals("latexcraft:item/" + cid, model.getAsJsonObject("textures").get("layer0").getAsString());

            Path texPath = assetsRoot.resolve("textures/item/" + cid + ".png");
            BufferedImage img = ImageIO.read(texPath.toFile());
            assertNotNull(img);
            assertEquals(32, img.getWidth());
            assertEquals(32, img.getHeight());
            int nonTrans = 0;
            int maxRgb = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a > 0) {
                        nonTrans++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            assertTrue(nonTrans >= 220, "Icon appears sparse: " + cid + " (" + nonTrans + " px)");
            assertTrue(maxRgb <= 232, "Icon exceeds Bliss-safe maxRGB=232: " + cid + " (" + maxRgb + ")");

            JsonObject recipe = parseNoBom(dataRoot.resolve("recipe/v65_" + cid + ".json"));
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + cid, recipe.getAsJsonObject("result").get("id").getAsString());

            // Verify source trophy & every ingredient references an existing latexcraft item
            String trophy = "latexcraft:" + ModBossCharmsV7.CHARM_TO_TROPHY_ID.get(cid);
            boolean hasTrophy = false;
            for (Map.Entry<String, JsonElement> entry : recipe.getAsJsonObject("key").entrySet()) {
                String ing = entry.getValue().getAsString();
                if (trophy.equals(ing)) {
                    hasTrophy = true;
                }
                if (ing.startsWith("latexcraft:")) {
                    String path = ing.substring("latexcraft:".length());
                    assertTrue(
                            Files.exists(assetsRoot.resolve("items/" + path + ".json")),
                            "Recipe ingredient missing item def: " + ing);
                }
            }
            assertTrue(hasTrophy, "Recipe for " + cid + " must require trophy " + trophy);
        }

        // 2. Zero crafting_shaped recipe collisions across the entire latexcraft recipe folder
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

        // 3. Bilingual EN/IT lang fragment (strictly in src/test/resources/_fragments/)
        Path langFragPath = testResRoot.resolve("_fragments/_v65_charms_v7_lang.json");
        JsonObject langFrag = parseNoBom(langFragPath);
        JsonObject en = langFrag.getAsJsonObject("en_us");
        JsonObject it = langFrag.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang fragment keys must match 1:1");
        assertEquals(8, en.size());

        JsonObject mainEn = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        for (String key : en.keySet()) {
            assertTrue(mainEn.has(key), "Expected folded charm V7 lang key in shared en_us.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value for " + key);
            assertFalse(itVal.isBlank(), "Blank IT value for " + key);
            assertFalse(BARE_PERCENT.matcher(enVal).find(), "Unescaped % in EN: " + enVal);
            assertFalse(BARE_PERCENT.matcher(itVal).find(), "Unescaped % in IT: " + itVal);
        }
        for (BossRelicCharmV7Type t : BossRelicCharmV7Type.VALUES) {
            assertTrue(en.has("item.latexcraft." + t.itemId()));
            assertTrue(en.has(t.loreKey()));
            assertTrue(en.has(t.passiveKey()));
            assertTrue(en.has(t.slotKey()));
        }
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
