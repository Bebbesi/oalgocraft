package com.latexcraft.v2.alchemy;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.63 verification suite locking in all 6 Craftable Dimension Elixirs &amp;
 * Delicacies in {@link ModLatexAlchemyV5}:
 * <ul>
 *   <li>Exact buff durations/amplifiers, fast-eat nutrition/saturation, debuff cleansing list,
 *       and safe effect upgrade math.</li>
 *   <li>Standalone {@link ModLatexAlchemyV5#register(DeferredRegister.Items)} contract and
 *       dedicated-server side safety (zero client imports).</li>
 *   <li>32x32 RGBA pixel-art icons, MC 26.4 {@code items/*.json} &amp; {@code models/item/*.json},
 *       zero-collision {@code v63_*} recipes, and 18-key EN/IT lang fragment parity.</li>
 * </ul>
 */
class LatexAlchemyV5Test {

    private static final List<String> EXPECTED_6_IDS = List.of(
            "elixir_velvet_swiftness",
            "elixir_abyssal_depths",
            "elixir_obsidian_aegis",
            "elixir_seraph_levitation",
            "candied_resin_amber",
            "luminous_lotus_tea"
    );

    private static Path moduleRoot;
    private static Path mainRes;
    private static Path testRes;
    private static Path alchemyJavaDir;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isRegularFile(cur.resolve("build.gradle"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        mainRes = moduleRoot.resolve(Path.of("src", "main", "resources"));
        testRes = moduleRoot.resolve(Path.of("src", "test", "resources"));
        alchemyJavaDir = moduleRoot.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2", "alchemy"));
    }

    @Test
    void all6AlchemySpecsDurationsMathAndCureListsMatchContract() {
        assertEquals(6, LatexAlchemyType.values().length);

        // 1. elixir_velvet_swiftness: Speed II + Jump Boost II 3m
        LatexAlchemyType swift = LatexAlchemyType.ELIXIR_VELVET_SWIFTNESS;
        assertTrue(swift.isDrinkable());
        assertEquals(2, swift.effects().size());
        assertEquals("minecraft:speed", swift.effects().get(0).effectId());
        assertEquals(3600, swift.effects().get(0).durationTicks());
        assertEquals(1, swift.effects().get(0).amplifier());
        assertEquals("minecraft:jump_boost", swift.effects().get(1).effectId());
        assertEquals(3600, swift.effects().get(1).durationTicks());
        assertEquals(1, swift.effects().get(1).amplifier());

        // 2. elixir_abyssal_depths: Water Breathing + Night Vision 4m
        LatexAlchemyType depths = LatexAlchemyType.ELIXIR_ABYSSAL_DEPTHS;
        assertTrue(depths.isDrinkable());
        assertEquals(4800, depths.effects().get(0).durationTicks());
        assertEquals(4800, depths.effects().get(1).durationTicks());

        // 3. elixir_obsidian_aegis: Resistance II + Absorption II 2m
        LatexAlchemyType aegis = LatexAlchemyType.ELIXIR_OBSIDIAN_AEGIS;
        assertTrue(aegis.isDrinkable());
        assertEquals(2400, aegis.effects().get(0).durationTicks());
        assertEquals(1, aegis.effects().get(0).amplifier());
        assertEquals(2400, aegis.effects().get(1).durationTicks());
        assertEquals(1, aegis.effects().get(1).amplifier());

        // 4. elixir_seraph_levitation: Slow Falling + Regeneration II 2m
        LatexAlchemyType seraph = LatexAlchemyType.ELIXIR_SERAPH_LEVITATION;
        assertTrue(seraph.isDrinkable());
        assertEquals(2400, seraph.effects().get(0).durationTicks());
        assertEquals(0, seraph.effects().get(0).amplifier());
        assertEquals(2400, seraph.effects().get(1).durationTicks());
        assertEquals(1, seraph.effects().get(1).amplifier());

        // 5. candied_resin_amber: fast-eat (0.8s), 6 nutrition, 0.8 sat mod, Haste I 60s
        LatexAlchemyType amber = LatexAlchemyType.CANDIED_RESIN_AMBER;
        assertFalse(amber.isDrinkable());
        assertEquals(0.8F, amber.consumeSeconds(), 1e-6F);
        assertEquals(6, amber.nutrition());
        assertEquals(0.8F, amber.saturationModifier(), 1e-6F);
        assertEquals(9.6F, LatexAlchemyMath.computeRawSaturation(amber.nutrition(), amber.saturationModifier()), 1e-5F);
        assertEquals(1200, amber.effects().get(0).durationTicks());
        assertEquals(0, amber.effects().get(0).amplifier());

        // 6. luminous_lotus_tea: drinkable, cures negative goo/slowness/poison + heals 6 HP
        LatexAlchemyType tea = LatexAlchemyType.LUMINOUS_LOTUS_TEA;
        assertTrue(tea.isDrinkable());
        assertTrue(tea.curesNegativeEffects());
        assertEquals(6.0F, tea.healAmount(), 1e-6F);
        assertTrue(LatexAlchemyMath.CURED_LATEX_EFFECT_IDS.contains(ModIdsV2.GOO_COATED_BLACK));
        assertTrue(LatexAlchemyMath.CURED_LATEX_EFFECT_IDS.contains(ModIdsV2.GOO_COATED_WHITE));
        assertTrue(LatexAlchemyMath.CURED_LATEX_EFFECT_IDS.contains(ModIdsV2.RUBBER_BOUND));
        assertTrue(LatexAlchemyMath.CURED_VANILLA_EFFECT_IDS.contains("minecraft:slowness"));
        assertTrue(LatexAlchemyMath.CURED_VANILLA_EFFECT_IDS.contains("minecraft:poison"));

        // Safe effect upgrade & heal clamp math
        assertTrue(LatexAlchemyMath.shouldApplyOrUpgradeEffect(-1, -1, 1, 3600));
        assertFalse(LatexAlchemyMath.shouldApplyOrUpgradeEffect(2, 100, 1, 3600), "Must not downgrade stronger amplifier");
        assertFalse(LatexAlchemyMath.shouldApplyOrUpgradeEffect(1, 5000, 1, 3600), "Must not shorten equal amplifier");
        assertTrue(LatexAlchemyMath.shouldApplyOrUpgradeEffect(1, 1200, 1, 3600));
        assertEquals(6.0F, LatexAlchemyMath.computeEffectiveHeal(10.0F, 20.0F, 6.0F), 1e-6F);
        assertEquals(2.5F, LatexAlchemyMath.computeEffectiveHeal(17.5F, 20.0F, 6.0F), 1e-6F);
        assertEquals(0.0F, LatexAlchemyMath.computeEffectiveHeal(20.0F, 20.0F, 6.0F), 1e-6F);
        assertEquals(0.0F, LatexAlchemyMath.computeEffectiveHeal(Float.NaN, 20.0F, 6.0F), 1e-6F);
    }

    @Test
    void standaloneRegistrationContractAndServerSafetyAreClean() throws IOException {
        assertEquals(EXPECTED_6_IDS, ModLatexAlchemyV5.REGISTERED_ITEM_IDS);
        assertEquals(6, new HashSet<>(ModLatexAlchemyV5.REGISTERED_ITEM_IDS).size());
        Set<String> v1Blocks = new HashSet<>(ModIds.BLOCK_IDS);
        for (String id : EXPECTED_6_IDS) {
            assertTrue(ModIds.isValidPath(id), "Invalid path: " + id);
            assertFalse(v1Blocks.contains(id), "Collision with v1 block: " + id);
        }

        DeferredRegister.Items items = DeferredRegister.createItems(ModIdsV2.MOD_ID);
        ModLatexAlchemyV5.RegisteredLatexAlchemy reg = ModLatexAlchemyV5.register(items);
        assertNotNull(reg);
        assertEquals(reg, ModLatexAlchemyV5.getRegistered());
        List<DeferredItem<LatexAlchemyItem>> list = reg.itemsAsList();
        assertEquals(6, list.size());
        for (int i = 0; i < EXPECTED_6_IDS.size(); i++) {
            assertEquals(ModIdsV2.MOD_ID + ":" + EXPECTED_6_IDS.get(i), list.get(i).getId().toString());
        }

        // Dedicated-server safety: zero client imports across all v2/alchemy classes
        for (String file : List.of(
                "LatexAlchemyType.java",
                "LatexAlchemyMath.java",
                "LatexAlchemyItem.java",
                "ModLatexAlchemyV5.java"
        )) {
            String src = Files.readString(alchemyJavaDir.resolve(file), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), file + " must contain zero client imports");
        }
    }

    @Test
    void all6IconsAssetsRecipesAndEnItLangFragmentMeetMc264Standards() throws IOException {
        Path itemTexDir = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "item"));

        for (String id : EXPECTED_6_IDS) {
            // 1. 32x32 RGBA pixel-art icon with genuine artwork & transparent margin
            Path pngPath = itemTexDir.resolve(id + ".png");
            assertTrue(Files.isRegularFile(pngPath), "Missing icon PNG: " + pngPath);
            BufferedImage img = ImageIO.read(pngPath.toFile());
            assertNotNull(img);
            assertEquals(32, img.getWidth(), id + " icon width must be 32");
            assertEquals(32, img.getHeight(), id + " icon height must be 32");
            int opaquePx = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    if (((img.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        opaquePx++;
                    }
                }
            }
            assertTrue(opaquePx >= 180 && opaquePx <= 850,
                    id + " icon opaque pixel count out of [180..850]: " + opaquePx);

            // 2. MC 26.4 assets/latexcraft/items/<id>.json
            JsonObject itemDef = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "items", id + ".json")));
            JsonObject model = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", model.get("type").getAsString());
            assertEquals("latexcraft:item/" + id, model.get("model").getAsString());

            // 3. models/item/<id>.json
            JsonObject itemModel = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", id + ".json")));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            assertEquals("latexcraft:item/" + id, itemModel.getAsJsonObject("textures").get("layer0").getAsString());

            // 4. MC 26.4 crafting recipe v63_<id>.json
            JsonObject recipe = readJsonNoBom(mainRes.resolve(Path.of("data", "latexcraft", "recipe", "v63_" + id + ".json")));
            String rType = recipe.get("type").getAsString();
            assertTrue("minecraft:crafting_shapeless".equals(rType) || "minecraft:crafting_shaped".equals(rType));
            JsonObject result = recipe.getAsJsonObject("result");
            assertEquals("latexcraft:" + id, result.get("id").getAsString());
            assertTrue(result.get("count").getAsInt() >= 1);
            if ("minecraft:crafting_shapeless".equals(rType)) {
                for (JsonElement ing : recipe.getAsJsonArray("ingredients")) {
                    assertTrue(ing.isJsonPrimitive() && ing.getAsJsonPrimitive().isString(),
                            "MC 26.4 shapeless ingredients must be plain string IDs in v63_" + id);
                }
            }
        }

        // 5. Bilingual EN/IT localization fragment (18 keys, 100% parity, natural Italian, 0 bare %, 0 BOM)
        JsonObject lang = readJsonNoBom(testRes.resolve(Path.of("_fragments", "_v63_alchemy_lang.json")));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key sets must match 100%");
        assertEquals(18, en.size());
        for (String id : EXPECTED_6_IDS) {
            for (String key : List.of(
                    "item.latexcraft." + id,
                    "tooltip.latexcraft." + id + ".lore",
                    "tooltip.latexcraft." + id + ".effect"
            )) {
                assertTrue(en.has(key) && it.has(key), "Missing lang key: " + key);
                String enVal = en.get(key).getAsString();
                String itVal = it.get(key).getAsString();
                assertFalse(enVal.isBlank() || itVal.isBlank());
                assertFalse(enVal.equals(itVal), "Italian translation must be localized: " + key);
                assertFalse(enVal.contains("%") || itVal.contains("%"), "Unexpected bare % in " + key);
            }
        }
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
