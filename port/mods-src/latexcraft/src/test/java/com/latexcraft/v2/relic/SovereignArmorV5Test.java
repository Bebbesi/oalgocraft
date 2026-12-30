package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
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
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.63 4-piece {@code Sovereign Abyssal Armor}
 * ({@link ModSovereignArmorV5}).
 */
class SovereignArmorV5Test {

    private static final List<String> EXPECTED_IDS = List.of(
            "sovereign_abyssal_helmet",
            "sovereign_abyssal_chestplate",
            "sovereign_abyssal_leggings",
            "sovereign_abyssal_boots"
    );

    private static final Pattern BARE_PERCENT_PATTERN = Pattern.compile("%(?![%s])");

    private static Path moduleRoot;
    private static Path mainRes;
    private static Path testRes;
    private static Path relicJavaDir;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        mainRes = moduleRoot.resolve(Path.of("src", "main", "resources"));
        testRes = moduleRoot.resolve(Path.of("src", "test", "resources"));
        relicJavaDir = moduleRoot.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2", "relic"));
    }

    @Test
    void canonicalIdsNetheritePlusStatsAndStandaloneRegistrationAreValid() {
        assertEquals(EXPECTED_IDS, ModSovereignArmorV5.REGISTERED_ITEM_IDS);
        assertEquals(EXPECTED_IDS, ModSovereignArmorV5.ALL_ITEM_IDS);
        assertEquals("latexcraft:sovereign_abyssal", ModSovereignArmorV5.SOVEREIGN_ABYSSAL_ASSET.identifier().toString());

        // Exact Netherite+ tier stats
        assertEquals(4, SovereignArmorMath.HELMET_DEFENSE);
        assertEquals(9, SovereignArmorMath.CHESTPLATE_DEFENSE);
        assertEquals(7, SovereignArmorMath.LEGGINGS_DEFENSE);
        assertEquals(4, SovereignArmorMath.BOOTS_DEFENSE);
        assertEquals(24, SovereignArmorMath.TOTAL_DEFENSE);
        assertEquals(3.5F, SovereignArmorMath.TOUGHNESS_PER_PIECE, 1.0e-6F);
        assertEquals(14.0F, SovereignArmorMath.TOTAL_TOUGHNESS, 1.0e-6F);
        assertEquals(0.15F, SovereignArmorMath.KNOCKBACK_RESISTANCE_PER_PIECE, 1.0e-6F);
        assertEquals(0.60F, SovereignArmorMath.TOTAL_KNOCKBACK_RESISTANCE, 1.0e-6F);
        assertTrue(SovereignArmorMath.DURABILITY_MULTIPLIER > 37, "Durability must exceed Netherite (37)");
        assertTrue(SovereignArmorMath.ENCHANTABILITY > 15, "Enchantability must exceed Netherite (15)");

        // Zero collisions with v1 IDs and wired into ModIdsV2
        Set<String> v1Ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        Set<String> v2Standalone = new HashSet<>(ModIdsV2.STANDALONE_ITEM_IDS);
        for (String id : EXPECTED_IDS) {
            assertTrue(ModIds.isValidPath(id), "Invalid ID: " + id);
            assertFalse(v1Ids.contains(id), "Collision with v1 ID: " + id);
            assertTrue(v2Standalone.contains(id), "Expected Sovereign Armor wired into ModIdsV2: " + id);
        }

        // Bootstrap-free DeferredRegister.Items contract
        DeferredRegister.Items items = DeferredRegister.createItems(ModIdsV2.MOD_ID);
        ModSovereignArmorV5.RegisteredSovereignArmor reg = ModSovereignArmorV5.register(items);
        assertNotNull(reg);
        assertEquals(reg, ModSovereignArmorV5.getRegistered());
        List<DeferredItem<SovereignAbyssalArmorItem>> list = reg.asList();
        assertEquals(4, list.size());
        for (int i = 0; i < EXPECTED_IDS.size(); i++) {
            assertEquals("latexcraft:" + EXPECTED_IDS.get(i), list.get(i).getId().toString());
        }
    }

    @Test
    void fullSetPassiveThrottleZeroGcRefreshAndServerSafetyPass() throws IOException {
        assertFalse(SovereignArmorMath.isFullSet(0));
        assertFalse(SovereignArmorMath.isFullSet(3));
        assertTrue(SovereignArmorMath.isFullSet(4));

        // Exactly 1 tick per 20 ticks per entity
        int hits = 0;
        for (long t = 0; t < 200; t++) {
            if (SovereignArmorMath.shouldTickPassive(t, 7)) {
                hits++;
            }
        }
        assertEquals(10, hits);

        // Zero-GC steady-state refresh logic
        assertTrue(SovereignArmorMath.shouldRefreshEffect(-1, -1, 0, 35));
        assertFalse(SovereignArmorMath.shouldRefreshEffect(60, 0, 0, 35));
        assertTrue(SovereignArmorMath.shouldRefreshEffect(35, 0, 0, 35));
        assertFalse(SovereignArmorMath.shouldRefreshEffect(10, 1, 0, 35)); // preserve stronger buff
        assertTrue(SovereignArmorMath.shouldRefreshEffect(100, 0, 1, 35));

        // Dedicated-server safety + implementation invariants
        for (String fname : List.of("SovereignArmorMath.java", "SovereignAbyssalArmorItem.java", "ModSovereignArmorV5.java")) {
            String src = Files.readString(relicJavaDir.resolve(fname), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), fname + " must remain dedicated-server safe");
        }
        String itemSrc = Files.readString(relicJavaDir.resolve("SovereignAbyssalArmorItem.java"), StandardCharsets.UTF_8);
        assertTrue(itemSrc.contains("ArmorType.CHESTPLATE") && itemSrc.contains("EquipmentSlot.CHEST"));
        assertTrue(itemSrc.contains("MobEffects.RESISTANCE"));
        assertTrue(itemSrc.contains("MobEffects.SPEED"));
        assertTrue(itemSrc.contains("ModEffectsV2.GOO_COATED_BLACK"));
        assertTrue(itemSrc.contains("ModEffectsV2.RUBBER_BOUND"));

        String regSrc = Files.readString(relicJavaDir.resolve("ModSovereignArmorV5.java"), StandardCharsets.UTF_8);
        assertTrue(regSrc.contains(".humanoidArmor("));
        assertTrue(regSrc.contains(".rarity(Rarity.EPIC)"));
        assertTrue(regSrc.contains(".fireResistant()"));
    }

    @Test
    void equipmentJsonArmorLayersIconsItemsTagsRecipesAndLangFragmentAreComplete() throws IOException {
        // 1. MC 26.4 equipment/sovereign_abyssal.json
        JsonObject eq = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "equipment", "sovereign_abyssal.json")));
        JsonObject layers = eq.getAsJsonObject("layers");
        assertNotNull(layers);
        for (String layerName : List.of("humanoid", "humanoid_leggings")) {
            JsonArray arr = layers.getAsJsonArray(layerName);
            assertNotNull(arr, "Missing equipment layer: " + layerName);
            assertEquals("latexcraft:sovereign_abyssal", arr.get(0).getAsJsonObject().get("texture").getAsString());
        }

        // 2. Both 64x32 humanoid & humanoid_leggings PNG textures
        Path eqTexRoot = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "entity", "equipment"));
        for (String sub : List.of("humanoid", "humanoid_leggings")) {
            BufferedImage img = ImageIO.read(eqTexRoot.resolve(Path.of(sub, "sovereign_abyssal.png")).toFile());
            assertNotNull(img, "Missing equipment texture: " + sub);
            assertEquals(64, img.getWidth());
            assertEquals(32, img.getHeight());
            int opaquePx = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a > 0) {
                        opaquePx++;
                        assertTrue(((argb >>> 16) & 0xFF) <= 235);
                        assertTrue(((argb >>> 8) & 0xFF) <= 235);
                        assertTrue((argb & 0xFF) <= 235);
                    }
                }
            }
            assertTrue(opaquePx >= 200, sub + " armor texture has too few opaque pixels: " + opaquePx);
        }

        // 3. 4 item defs, 4 item models, 4 32x32 item icons, 4 recipes
        for (String id : EXPECTED_IDS) {
            JsonObject itemDef = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "items", id + ".json")));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + id, modelObj.get("model").getAsString());

            JsonObject itemModel = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", id + ".json")));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            assertEquals("latexcraft:item/" + id, itemModel.getAsJsonObject("textures").get("layer0").getAsString());

            BufferedImage icon = ImageIO.read(mainRes.resolve(
                    Path.of("assets", "latexcraft", "textures", "item", id + ".png")).toFile());
            assertNotNull(icon, "Missing 32x32 item icon: " + id);
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            int opaque = 0;
            int transparent = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = icon.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a == 0) {
                        transparent++;
                    } else {
                        opaque++;
                        assertTrue(((argb >>> 16) & 0xFF) <= 235);
                        assertTrue(((argb >>> 8) & 0xFF) <= 235);
                        assertTrue((argb & 0xFF) <= 235);
                    }
                }
            }
            assertTrue(opaque >= 120 && transparent >= 120, id + " icon silhouette invalid");

            JsonObject rc = readJsonNoBom(mainRes.resolve(Path.of("data", "latexcraft", "recipe", "v63_" + id + ".json")));
            assertEquals("minecraft:crafting_shaped", rc.get("type").getAsString());
            assertEquals("latexcraft:" + id, rc.getAsJsonObject("result").get("id").getAsString());
            for (var ke : rc.getAsJsonObject("key").entrySet()) {
                assertTrue(ke.getValue().isJsonPrimitive() && ke.getValue().getAsJsonPrimitive().isString());
            }
        }

        // 4. Vanilla enchanting armor tags ("replace": false)
        Map<String, String> tags = Map.of(
                "head_armor", "latexcraft:sovereign_abyssal_helmet",
                "chest_armor", "latexcraft:sovereign_abyssal_chestplate",
                "leg_armor", "latexcraft:sovereign_abyssal_leggings",
                "foot_armor", "latexcraft:sovereign_abyssal_boots"
        );
        for (var te : tags.entrySet()) {
            JsonObject tag = readJsonNoBom(mainRes.resolve(Path.of("data", "minecraft", "tags", "item", te.getKey() + ".json")));
            assertFalse(tag.get("replace").getAsBoolean());
            assertEquals(te.getValue(), tag.getAsJsonArray("values").get(0).getAsString());
        }

        // 5. Bilingual EN/IT localization fragment (100% parity, 0 BOM, 0 bare %)
        JsonObject lang = readJsonNoBom(testRes.resolve(Path.of("_fragments", "_v63_armor_lang.json")));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet());
        assertEquals(7, en.size());
        for (String id : EXPECTED_IDS) {
            assertTrue(en.has("item.latexcraft." + id));
        }
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank());
            assertFalse(itVal.isBlank());
            assertFalse(enVal.equals(itVal), "Missing Italian translation for " + key);
            assertFalse(BARE_PERCENT_PATTERN.matcher(enVal).find());
            assertFalse(BARE_PERCENT_PATTERN.matcher(itVal).find());
        }
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
