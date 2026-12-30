package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.relic.ModSovereignToolsV6.RegisteredSovereignTools;
import com.latexcraft.v2.relic.SovereignAbyssalToolItem.ToolKind;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.item.ToolMaterial;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.64 verification suite for the 5-piece Sovereign Abyssal Toolset
 * ({@link ModSovereignToolsV6}, {@link SovereignAbyssalToolItem}, {@link SovereignCrystalBowItem},
 * {@link SovereignToolsMath}).
 */
class SovereignToolsV6Test {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path dataMcRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataLcRoot = candidate.resolve("src/main/resources/data/latexcraft");
        dataMcRoot = candidate.resolve("src/main/resources/data/minecraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void netheritePlusToolMathAndCrystalBowPullVelocityFormulasAreExactAndNanSafe() {
        // Netherite+ tier strictly exceeds vanilla Netherite (2031 dur, 9.0F speed, 4.0F bonus, 15 ench)
        assertTrue(SovereignToolsMath.TOOL_DURABILITY > 2031);
        assertTrue(SovereignToolsMath.TOOL_MINING_SPEED > 9.0F);
        assertTrue(SovereignToolsMath.TOOL_ATTACK_DAMAGE_BONUS > 4.0F);
        assertTrue(SovereignToolsMath.TOOL_ENCHANTABILITY > 15);
        assertEquals(7.0F, SovereignToolsMath.computeTotalMeleeDamage(SovereignToolsMath.PICKAXE_DAMAGE_OFFSET), 1.0e-5F);
        assertEquals(11.0F, SovereignToolsMath.computeTotalMeleeDamage(SovereignToolsMath.AXE_DAMAGE_OFFSET), 1.0e-5F);

        // Crystal bow velocity boost, tightened spread, and 3 pulling stage thresholds
        assertEquals(3.54F, SovereignToolsMath.computeBowArrowVelocity(3.0F), 1.0e-4F);
        assertEquals(0.0F, SovereignToolsMath.computeBowArrowVelocity(Float.NaN), 1.0e-5F);
        assertEquals(0.0F, SovereignToolsMath.computeBowArrowVelocity(-2.0F), 1.0e-5F);
        assertEquals(0.75F, SovereignToolsMath.computeBowInaccuracy(1.0F), 1.0e-5F);
        assertEquals(0.0F, SovereignToolsMath.computeBowInaccuracy(Float.NaN), 1.0e-5F);

        assertEquals(0, SovereignToolsMath.resolvePullStage(0.0F));
        assertEquals(0, SovereignToolsMath.resolvePullStage(0.64F));
        assertEquals(1, SovereignToolsMath.resolvePullStage(0.65F));
        assertEquals(1, SovereignToolsMath.resolvePullStage(0.89F));
        assertEquals(2, SovereignToolsMath.resolvePullStage(0.90F));
        assertEquals(2, SovereignToolsMath.resolvePullStage(1.0F));
        assertEquals(0, SovereignToolsMath.resolvePullStage(Float.NaN));
    }

    @Test
    void standaloneDeferredRegisterMaterialAndZeroClientImportsHold() throws IOException {
        ToolMaterial mat = ModSovereignToolsV6.material();
        assertNotNull(mat);
        assertEquals(SovereignToolsMath.TOOL_DURABILITY, mat.durability());
        assertEquals(SovereignToolsMath.TOOL_MINING_SPEED, mat.speed(), 1.0e-5F);
        assertEquals(SovereignToolsMath.TOOL_ATTACK_DAMAGE_BONUS, mat.attackDamageBonus(), 1.0e-5F);
        assertEquals(SovereignToolsMath.TOOL_ENCHANTABILITY, mat.enchantmentValue());

        DeferredRegister.Items testReg = DeferredRegister.createItems(ModSovereignToolsV6.MOD_ID);
        RegisteredSovereignTools reg = ModSovereignToolsV6.register(testReg);
        assertNotNull(reg);
        assertEquals(reg, ModSovereignToolsV6.getRegistered());
        assertEquals(5, reg.asList().size());

        List<String> actualIds = reg.asList().stream()
                .map(DeferredItem::getId)
                .map(id -> {
                    assertEquals("latexcraft", id.getNamespace());
                    return id.getPath();
                })
                .toList();
        assertEquals(ModSovereignToolsV6.REGISTERED_ITEM_IDS, actualIds);
        assertEquals(4, ToolKind.values().length);

        Path relicDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        for (String fn : List.of(
                "SovereignToolsMath.java",
                "SovereignAbyssalToolItem.java",
                "SovereignCrystalBowItem.java",
                "ModSovereignToolsV6.java"
        )) {
            String src = Files.readString(relicDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), "Forbidden client import in " + fn);
        }
    }

    @Test
    void allItemDefsBowPullingStagesModelsAndCrisp32x32TexturesAreValid() throws IOException {
        // 4 tools: simple MC 26.4 model defs + handheld models + 32x32 PNGs
        for (String toolId : List.of(
                SovereignToolsMath.PICKAXE_ID,
                SovereignToolsMath.AXE_ID,
                SovereignToolsMath.SHOVEL_ID,
                SovereignToolsMath.HOE_ID
        )) {
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + toolId + ".json"));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + toolId, modelObj.get("model").getAsString());

            JsonObject modelJson = parseJsonNoBom(assetsRoot.resolve("models/item/" + toolId + ".json"));
            assertEquals("minecraft:item/handheld", modelJson.get("parent").getAsString());
            assertEquals("latexcraft:item/" + toolId, modelJson.getAsJsonObject("textures").get("layer0").getAsString());

            assertCrisp32x32Texture(assetsRoot.resolve("textures/item/" + toolId + ".png"), toolId);
        }

        // Sovereign Crystal Bow: MC 26.4 native condition(using_item) + range_dispatch(use_duration) pulling 0/1/2
        JsonObject bowDef = parseJsonNoBom(assetsRoot.resolve("items/sovereign_crystal_bow.json"));
        JsonObject bowModel = bowDef.getAsJsonObject("model");
        assertEquals("minecraft:condition", bowModel.get("type").getAsString());
        assertEquals("minecraft:using_item", bowModel.get("property").getAsString());
        assertEquals("latexcraft:item/sovereign_crystal_bow",
                bowModel.getAsJsonObject("on_false").get("model").getAsString());

        JsonObject onTrue = bowModel.getAsJsonObject("on_true");
        assertEquals("minecraft:range_dispatch", onTrue.get("type").getAsString());
        assertEquals("minecraft:use_duration", onTrue.get("property").getAsString());
        assertEquals(0.05, onTrue.get("scale").getAsDouble(), 1.0e-6);
        assertEquals("latexcraft:item/sovereign_crystal_bow_pulling_0",
                onTrue.getAsJsonObject("fallback").get("model").getAsString());

        JsonArray entries = onTrue.getAsJsonArray("entries");
        assertEquals(2, entries.size());
        assertEquals(0.65, entries.get(0).getAsJsonObject().get("threshold").getAsDouble(), 1.0e-6);
        assertEquals("latexcraft:item/sovereign_crystal_bow_pulling_1",
                entries.get(0).getAsJsonObject().getAsJsonObject("model").get("model").getAsString());
        assertEquals(0.90, entries.get(1).getAsJsonObject().get("threshold").getAsDouble(), 1.0e-6);
        assertEquals("latexcraft:item/sovereign_crystal_bow_pulling_2",
                entries.get(1).getAsJsonObject().getAsJsonObject("model").get("model").getAsString());

        // Bow base model + 3 pulling stage models + 4 distinct 32x32 textures
        JsonObject baseBowModel = parseJsonNoBom(assetsRoot.resolve("models/item/sovereign_crystal_bow.json"));
        assertTrue(baseBowModel.has("display"), "Base bow model must carry calibrated hand display transforms");
        assertCrisp32x32Texture(assetsRoot.resolve("textures/item/sovereign_crystal_bow.png"), "sovereign_crystal_bow");
        for (int stage = 0; stage <= 2; stage++) {
            String stId = "sovereign_crystal_bow_pulling_" + stage;
            JsonObject stModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + stId + ".json"));
            assertEquals("latexcraft:item/sovereign_crystal_bow", stModel.get("parent").getAsString());
            assertEquals("latexcraft:item/" + stId, stModel.getAsJsonObject("textures").get("layer0").getAsString());
            assertCrisp32x32Texture(assetsRoot.resolve("textures/item/" + stId + ".png"), stId);
        }
    }

    @Test
    void recipesVanillaTagsAndEnItLangFragmentAreValidAndCollisionFree() throws IOException {
        // 5 Age 9+ crafting recipes
        for (String itemId : ModSovereignToolsV6.REGISTERED_ITEM_IDS) {
            Path rPath = dataLcRoot.resolve("recipe/" + itemId + ".json");
            assertTrue(Files.isRegularFile(rPath), "Missing recipe: " + rPath);
            JsonObject r = parseJsonNoBom(rPath);
            assertEquals("minecraft:crafting_shaped", r.get("type").getAsString());
            assertEquals("latexcraft:" + itemId, r.getAsJsonObject("result").get("id").getAsString());
            for (Map.Entry<String, JsonElement> e : r.getAsJsonObject("key").entrySet()) {
                String ing = e.getValue().getAsString();
                assertTrue(ing.startsWith("latexcraft:"), "Unexpected ingredient in " + itemId + ": " + ing);
                String stem = ing.substring("latexcraft:".length());
                assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                        "Recipe " + itemId + " references missing item: " + ing);
            }
        }

        // Vanilla tool & bow tags (replace: false)
        Map<String, String> expectedTags = Map.of(
                "pickaxes.json", "latexcraft:sovereign_abyssal_pickaxe",
                "axes.json", "latexcraft:sovereign_abyssal_axe",
                "shovels.json", "latexcraft:sovereign_abyssal_shovel",
                "hoes.json", "latexcraft:sovereign_abyssal_hoe",
                "bows.json", "latexcraft:sovereign_crystal_bow",
                "enchantable/bow.json", "latexcraft:sovereign_crystal_bow"
        );
        for (Map.Entry<String, String> te : expectedTags.entrySet()) {
            Path tPath = dataMcRoot.resolve("tags/item/" + te.getKey());
            assertTrue(Files.isRegularFile(tPath), "Missing vanilla item tag: " + tPath);
            JsonObject tag = parseJsonNoBom(tPath);
            assertFalse(tag.get("replace").getAsBoolean(), tPath + " must set replace: false");
            boolean found = false;
            for (JsonElement v : tag.getAsJsonArray("values")) {
                if (te.getValue().equals(v.getAsString())) {
                    found = true;
                }
            }
            assertTrue(found, tPath + " missing expected entry " + te.getValue());
        }

        // EN/IT localization fragment (15 keys, 100% parity, natural Italian, zero collisions)
        Path langPath = fragmentsDir.resolve("_v64_tools_v6_lang.json");
        assertTrue(Files.isRegularFile(langPath), "Missing lang fragment: " + langPath);
        JsonObject lang = parseJsonNoBom(langPath);
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT parity required");

        Set<String> expectedKeys = new HashSet<>();
        for (String itemId : ModSovereignToolsV6.REGISTERED_ITEM_IDS) {
            expectedKeys.add("item.latexcraft." + itemId);
            expectedKeys.add("tooltip.latexcraft." + itemId + ".lore");
            expectedKeys.add("tooltip.latexcraft." + itemId + ".trait");
        }
        assertEquals(15, expectedKeys.size());
        assertEquals(expectedKeys, en.keySet());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject existingIt = parseJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        for (String key : expectedKeys) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank());
            assertFalse(itVal.isBlank());
            assertNotEquals(enVal, itVal, "IT translation must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
            assertTrue(existingEn.has(key) && existingIt.has(key), "Expected folded tool key in shared lang: " + key);
        }
    }

    private static void assertCrisp32x32Texture(Path pngPath, String label) throws IOException {
        assertTrue(Files.isRegularFile(pngPath), "Missing 32x32 texture: " + pngPath);
        BufferedImage img = ImageIO.read(pngPath.toFile());
        assertNotNull(img);
        assertEquals(32, img.getWidth(), label + " width must be 32");
        assertEquals(32, img.getHeight(), label + " height must be 32");
        int painted = 0;
        int maxRgb = 0;
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                int argb = img.getRGB(x, y);
                if (((argb >>> 24) & 0xFF) > 0) {
                    painted++;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                }
            }
        }
        assertTrue(painted >= 110, label + " under-painted: " + painted);
        assertTrue(maxRgb <= 235, label + " exceeds Bliss maxRGB<=235: " + maxRgb);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
