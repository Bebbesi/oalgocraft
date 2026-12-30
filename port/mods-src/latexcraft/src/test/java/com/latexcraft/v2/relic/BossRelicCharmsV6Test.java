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
 * Standalone verification suite for Wave v1.0.64 Boss 5 &amp; Boss 6 Relic Charms
 * ({@link ModBossCharmsV6} and {@link BossCharmEventsV6}).
 */
class BossRelicCharmsV6Test {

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
    void registrationContractPassiveMathAndZeroCuriosBytecodeIsolationPass() throws IOException {
        assertEquals(
                List.of("empress_velvet_veil_charm", "colossus_magma_core_charm"),
                ModBossCharmsV6.CHARM_IDS);
        assertEquals(2, BossRelicCharmV6Type.VALUES.length);
        assertEquals("empress_obsidian_diadem", ModBossCharmsV6.CHARM_TO_TROPHY_ID.get("empress_velvet_veil_charm"));
        assertEquals("colossus_vulcan_heart", ModBossCharmsV6.CHARM_TO_TROPHY_ID.get("colossus_magma_core_charm"));

        DeferredRegister.Items syntheticItems = DeferredRegister.createItems(ModBossCharmsV6.MOD_ID);
        ModBossCharmsV6.RegisteredBossCharmsV6 bundle = ModBossCharmsV6.register(syntheticItems);
        assertNotNull(bundle);
        assertEquals(2, bundle.asList().size());
        assertTrue(BossCharmEventsV6.isRegistered(), "ModBossCharmsV6.register must attach BossCharmEventsV6");
        assertEquals(
                ModBossCharmsV6.CHARM_IDS,
                bundle.asList().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());

        // Throttled 20-tick cadence
        for (int entityId : new int[]{0, 3, 19, 107}) {
            int fires = 0;
            for (long t = 0; t < 20; t++) {
                if (BossRelicCharmV6Math.shouldTickPassive(t, entityId)) {
                    fires++;
                }
            }
            assertEquals(1, fires);
        }

        // Empress nocturnal night-vision rules (night, dark caves, or Latex Dimension)
        assertTrue(BossRelicCharmV6Math.NIGHT_VISION_DURATION_TICKS > 200);
        assertTrue(BossRelicCharmV6Math.NIGHT_VISION_REFRESH_THRESHOLD_TICKS > 200);
        assertTrue(BossRelicCharmV6Math.shouldGrantNocturnalNightVision(18_000L, 15, false));
        assertTrue(BossRelicCharmV6Math.shouldGrantNocturnalNightVision(6_000L, 4, false));
        assertTrue(BossRelicCharmV6Math.shouldGrantNocturnalNightVision(6_000L, 15, true));
        assertFalse(BossRelicCharmV6Math.shouldGrantNocturnalNightVision(6_000L, 15, false));

        // Colossus 80% knockback resistance math
        assertEquals(0.20F, BossRelicCharmV6Math.computeColossusKnockbackStrength(1.0F), 1.0e-6F);
        assertEquals(0.0F, BossRelicCharmV6Math.computeColossusKnockbackStrength(-2.0F), 1.0e-6F);
        assertEquals(0.0F, BossRelicCharmV6Math.computeColossusKnockbackStrength(Float.NaN), 1.0e-6F);

        // Zero direct Curios bytecode / client imports in all V6 charm Java files
        Path relicDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        for (String fn : List.of(
                "ModBossCharmsV6.java",
                "BossCharmEventsV6.java",
                "BossRelicCharmV6Item.java",
                "BossRelicCharmV6Type.java",
                "BossRelicCharmV6Math.java"
        )) {
            String src = Files.readString(relicDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains("top.theillusivec4.curios"), fn + " must NOT reference Curios directly!");
            assertFalse(src.contains("net.minecraft.client."), fn + " must NOT import client classes!");
        }
    }

    @Test
    void curiosTagAssets32x32TexturesZeroCollisionRecipesAndEnItLangPass() throws IOException {
        // 1. Curios charm tag contains all 4 V4 + 2 V6 = 6 charms
        JsonObject charmTag = parseNoBom(curiosTagRoot.resolve("charm.json"));
        assertFalse(charmTag.get("replace").getAsBoolean());
        Set<String> tagVals = new HashSet<>();
        for (JsonElement el : charmTag.getAsJsonArray("values")) {
            tagVals.add(el.getAsString());
        }
        for (String cid : ModBossCharmsV6.CHARM_IDS) {
            assertTrue(tagVals.contains("latexcraft:" + cid), "Curios charm.json missing latexcraft:" + cid);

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
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    if (((img.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        nonTrans++;
                    }
                }
            }
            assertTrue(nonTrans >= 200, "Icon appears sparse: " + cid);

            JsonObject recipe = parseNoBom(dataRoot.resolve("recipe/v64_" + cid + ".json"));
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + cid, recipe.getAsJsonObject("result").get("id").getAsString());
            String expectedTrophy = "latexcraft:" + ModBossCharmsV6.CHARM_TO_TROPHY_ID.get(cid);
            boolean usesTrophy = false;
            for (Map.Entry<String, JsonElement> ke : recipe.getAsJsonObject("key").entrySet()) {
                String ing = ke.getValue().getAsString();
                if (expectedTrophy.equals(ing)) {
                    usesTrophy = true;
                }
                if (ing.startsWith("latexcraft:")) {
                    String p = ing.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + p + ".json")),
                            "Unknown recipe ingredient: " + ing);
                }
            }
            assertTrue(usesTrophy, "Recipe for " + cid + " must use " + expectedTrophy);
        }

        // 2. Zero shaped recipe collisions across ALL LatexCraft recipes (including mirror)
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

        // 3. EN/IT lang fragment parity & escaped percents
        JsonObject lang = parseNoBom(testResRoot.resolve("_fragments/_v64_charms_v6_lang.json"));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT parity required");
        assertEquals(8, en.size());
        for (String k : en.keySet()) {
            String ev = en.get(k).getAsString();
            String iv = it.get(k).getAsString();
            assertFalse(ev.isBlank());
            assertFalse(iv.isBlank());
            assertFalse(BARE_PERCENT.matcher(ev).find(), "Unescaped % in EN key " + k);
            assertFalse(BARE_PERCENT.matcher(iv).find(), "Unescaped % in IT key " + k);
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
