package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.relic.SovereignSummonAltarBlock.BossSummonTarget;
import com.latexcraft.v2.relic.SovereignSummonAltarBlock.SummonDecision;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.63 verification suite for the Replayable Boss Summoning Altar
 * ({@code sovereign_summon_altar}) and all 6 craftable Boss Summoning Catalysts.
 */
class BossAltarsV5Test {

    private static final Set<String> REQUIRED_DISPLAY_SLOTS = Set.of(
            "gui", "ground", "fixed", "head",
            "firstperson_righthand", "firstperson_lefthand",
            "thirdperson_righthand", "thirdperson_lefthand"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path langFragmentPath;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        langFragmentPath = moduleRoot.resolve("src/test/resources/_fragments/_v63_altars_lang.json");
    }

    @Test
    void standaloneRegistrationContractWiresAltarAndAllSixCatalysts() {
        assertEquals(6, ModBossAltarsV5.CATALYST_IDS.size());
        assertEquals(6, ModBossAltarsV5.CATALYST_TO_BOSS_ID.size());
        assertEquals(10, BossSummonTarget.values().length);
        assertEquals(13, SovereignSummonAltarBlock.LIGHT_LEVEL);
        assertEquals(1_200L, SovereignSummonAltarBlock.ALTAR_COOLDOWN_TICKS);
        assertEquals(64.0, SovereignSummonAltarBlock.ACTIVE_BOSS_EXCLUSION_RADIUS, 1.0E-6);
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(SovereignSummonAltarBlock.class));

        DeferredRegister.Blocks testBlocks = DeferredRegister.createBlocks(ModBossAltarsV5.MOD_ID);
        DeferredRegister.Items testItems = DeferredRegister.createItems(ModBossAltarsV5.MOD_ID);
        ModBossAltarsV5.RegisteredAltars bundle = ModBossAltarsV5.register(testBlocks, testItems);
        assertEquals(1, testBlocks.getEntries().size());
        assertEquals(7, testItems.getEntries().size());
        assertEquals(6, bundle.allCatalysts().size());
        assertEquals(7, bundle.allItems().size());

        for (BossSummonTarget target : BossSummonTarget.values()) {
            String expectedBoss = ModBossAltarsV5.CATALYST_TO_BOSS_ID.getOrDefault(
                    target.catalystItemId(),
                    ModBossTrophiesV6.CATALYST_TO_BOSS_V6_ID.getOrDefault(
                            target.catalystItemId(),
                            ModRelicPantheonV8.CATALYST_TO_BOSS_V8_ID.get(target.catalystItemId())
                    )
            );
            assertEquals(
                    expectedBoss,
                    target.bossEntityPath(),
                    "Catalyst->Boss mismatch for " + target
            );
            assertEquals("latexcraft:" + target.bossEntityPath(), target.bossEntityId().toString());
            assertNotNull(target.ritualParticle());
        }
    }

    @Test
    void pureJavaAltarSummonGuardsEnforceDimensionCooldownActiveBossAndRaceLock() {
        assertEquals(
                SummonDecision.BLOCKED_WRONG_DIMENSION,
                SovereignSummonAltarBlock.evaluateSummonAttempt(false, false, false, -1L, 100L)
        );
        assertEquals(
                SummonDecision.BLOCKED_IN_FLIGHT,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, true, false, -1L, 100L)
        );
        assertEquals(
                SummonDecision.BLOCKED_ACTIVE_BOSS,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, true, -1L, 5_000L)
        );
        assertEquals(
                SummonDecision.BLOCKED_COOLDOWN,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, false, 1_000L, 2_199L)
        );
        assertEquals(
                SummonDecision.ALLOW,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, false, 1_000L, 2_200L)
        );
        assertEquals(
                SummonDecision.ALLOW,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, false, -1L, 50L)
        );

        assertEquals(60L, SovereignSummonAltarBlock.computeRemainingCooldownSeconds(1_000L, 1_000L));
        assertEquals(1L, SovereignSummonAltarBlock.computeRemainingCooldownSeconds(1_000L, 2_199L));
        assertEquals(0L, SovereignSummonAltarBlock.computeRemainingCooldownSeconds(1_000L, 2_200L));
    }

    @Test
    void altar3DModelLabPbrTexturesCatalystIconsLootAndRecipesAreValidMc264() throws IOException {
        // 1. Altar blockstate, 3D model, 0 Z-fighting, 8 display slots, LabPBR sets
        JsonObject bs = parseJsonNoBom(assetsRoot.resolve("blockstates/sovereign_summon_altar.json"));
        JsonObject variants = bs.getAsJsonObject("variants");
        for (String f : List.of("facing=north", "facing=east", "facing=south", "facing=west")) {
            assertTrue(variants.has(f), "Missing altar blockstate variant " + f);
        }

        JsonObject model = parseJsonNoBom(assetsRoot.resolve("models/block/sovereign_summon_altar.json"));
        JsonObject display = model.getAsJsonObject("display");
        for (String slot : REQUIRED_DISPLAY_SLOTS) {
            assertTrue(display.has(slot), "Altar model missing display slot: " + slot);
        }
        JsonArray elems = model.getAsJsonArray("elements");
        assertTrue(elems.size() >= 18 && elems.size() <= 32, "Unexpected altar element count: " + elems.size());
        assertZeroCoplanarZFighting(elems);

        for (Map.Entry<String, JsonElement> te : model.getAsJsonObject("textures").entrySet()) {
            String ref = te.getValue().getAsString();
            String stem = ref.substring("latexcraft:block/".length());
            Path dPath = assetsRoot.resolve("textures/block/" + stem + ".png");
            Path nPath = assetsRoot.resolve("textures/block/" + stem + "_n.png");
            Path sPath = assetsRoot.resolve("textures/block/" + stem + "_s.png");
            assertTrue(Files.isRegularFile(dPath), "Missing diffuse: " + dPath);
            assertTrue(Files.isRegularFile(nPath), "Missing _n: " + nPath);
            assertTrue(Files.isRegularFile(sPath), "Missing _s: " + sPath);
            BufferedImage di = ImageIO.read(dPath.toFile());
            BufferedImage si = ImageIO.read(sPath.toFile());
            assertEquals(64, di.getWidth());
            assertEquals(64, di.getHeight());
            // Verify ZERO transparent-pixel emissive leaks
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int da = (di.getRGB(x, y) >>> 24) & 0xFF;
                    int sa = (si.getRGB(x, y) >>> 24) & 0xFF;
                    if (da == 0) {
                        assertEquals(255, sa, "Transparent pixel emissive leak in " + stem + "_s.png");
                    }
                }
            }
        }

        // 2. Altar singular MC 26.4 block loot table
        JsonObject loot = parseJsonNoBom(dataRoot.resolve("loot_table/blocks/sovereign_summon_altar.json"));
        assertEquals("minecraft:block", loot.get("type").getAsString());
        assertEquals("latexcraft:blocks/sovereign_summon_altar", loot.get("random_sequence").getAsString());
        assertEquals(
                "minecraft:survives_explosion",
                loot.getAsJsonArray("pools").get(0).getAsJsonObject().getAsJsonObject("condition").get("type").getAsString()
        );

        // 3. All 6 32x32 catalyst icons + MC 26.4 item definitions & models
        for (String cid : ModBossAltarsV5.CATALYST_IDS) {
            Path png = assetsRoot.resolve("textures/item/" + cid + ".png");
            assertTrue(Files.isRegularFile(png), "Missing catalyst icon: " + png);
            BufferedImage icon = ImageIO.read(png.toFile());
            assertEquals(32, icon.getWidth(), cid + " width");
            assertEquals(32, icon.getHeight(), cid + " height");
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + cid + ".json"));
            assertEquals("latexcraft:item/" + cid, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + cid + ".json"));
            assertEquals("latexcraft:item/" + cid, itemModel.getAsJsonObject("textures").get("layer0").getAsString());
        }

        // 4. All 7 shaped MC 26.4 crafting recipes
        for (String id : List.of(
                "sovereign_summon_altar",
                "abyssal_sovereign_idol",
                "broodmother_egg_catalyst",
                "architect_override_key",
                "seraph_crimson_chalice",
                "empress_obsidian_seal",
                "colossus_vulcan_core"
        )) {
            JsonObject rec = parseJsonNoBom(dataRoot.resolve("recipe/v63_" + id + ".json"));
            assertEquals("minecraft:crafting_shaped", rec.get("type").getAsString());
            assertEquals("latexcraft:" + id, rec.getAsJsonObject("result").get("id").getAsString());
        }
    }

    @Test
    void enItLangFragmentHas100PercentParityAndServerSideSafety() throws IOException {
        JsonObject lang = parseJsonNoBom(langFragmentPath);
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang parity mismatch");
        assertEquals(31, en.size(), "Expected 31 EN/IT altar/catalyst/message keys");

        assertTrue(en.has("block.latexcraft.sovereign_summon_altar"));
        JsonObject sharedEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject sharedIt = parseJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        for (BossSummonTarget t : BossSummonTarget.values()) {
            assertTrue(sharedEn.has("item.latexcraft." + t.catalystItemId()) && sharedIt.has("item.latexcraft." + t.catalystItemId()));
            assertTrue(sharedEn.has("tooltip.latexcraft." + t.catalystItemId() + ".lore") && sharedIt.has("tooltip.latexcraft." + t.catalystItemId() + ".lore"));
            assertTrue(sharedEn.has("tooltip.latexcraft." + t.catalystItemId() + ".usage") && sharedIt.has("tooltip.latexcraft." + t.catalystItemId() + ".usage"));
            assertTrue(sharedEn.has(t.summonMessageKey()) && sharedIt.has(t.summonMessageKey()));
        }

        // Verify zero client imports & BuiltInRegistries.ENTITY_TYPE.getOptional(...) wiring
        String altarSrc = Files.readString(
                moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/SovereignSummonAltarBlock.java"),
                StandardCharsets.UTF_8
        );
        assertTrue(altarSrc.contains("BuiltInRegistries.ENTITY_TYPE.getOptional("),
                "Altar must resolve bosses via BuiltInRegistries.ENTITY_TYPE.getOptional");
        for (String f : List.of("ModBossAltarsV5.java", "SovereignSummonAltarBlock.java", "BossCatalystItem.java")) {
            String src = Files.readString(
                    moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/" + f),
                    StandardCharsets.UTF_8
            );
            assertFalse(src.contains("net.minecraft.client."), "Client class leaked into " + f);
        }
    }

    private static void assertZeroCoplanarZFighting(JsonArray elements) {
        int n = elements.size();
        double[][] mins = new double[n][3];
        double[][] maxs = new double[n][3];
        for (int i = 0; i < n; i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            JsonArray f = el.getAsJsonArray("from");
            JsonArray t = el.getAsJsonArray("to");
            for (int a = 0; a < 3; a++) {
                mins[i][a] = f.get(a).getAsDouble();
                maxs[i][a] = t.get(a).getAsDouble();
                assertTrue(mins[i][a] < maxs[i][a]);
            }
        }
        for (int i = 0; i < n; i++) {
            for (int j = i + 1; j < n; j++) {
                double ox = Math.min(maxs[i][0], maxs[j][0]) - Math.max(mins[i][0], mins[j][0]);
                double oy = Math.min(maxs[i][1], maxs[j][1]) - Math.max(mins[i][1], mins[j][1]);
                double oz = Math.min(maxs[i][2], maxs[j][2]) - Math.max(mins[i][2], mins[j][2]);
                assertFalse(ox > 0.01 && oy > 0.01 && oz > 0.01, "Intersecting altar elements #" + i + " and #" + j);
                double[] ov = {ox, oy, oz};
                for (int ax = 0; ax < 3; ax++) {
                    if (ov[(ax + 1) % 3] > 0.01 && ov[(ax + 2) % 3] > 0.01) {
                        assertTrue(Math.abs(mins[i][ax] - mins[j][ax]) > 0.05);
                        assertTrue(Math.abs(maxs[i][ax] - maxs[j][ax]) > 0.05);
                    }
                }
            }
        }
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(
                bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path
        );
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
