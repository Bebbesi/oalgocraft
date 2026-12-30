package com.latexcraft.v2.mob.v7.depth;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import com.latexcraft.v2.mob.v7.depth.client.AbyssalRibbonLeviathanModel;
import com.latexcraft.v2.mob.v7.depth.client.AbyssalRibbonLeviathanRenderState;
import com.latexcraft.v2.mob.v7.depth.client.BioluminescentCaveAxolotlModel;
import com.latexcraft.v2.mob.v7.depth.client.BioluminescentCaveAxolotlRenderState;
import com.latexcraft.v2.mob.v7.depth.client.CavernObsidianBeetleTitanModel;
import com.latexcraft.v2.mob.v7.depth.client.CavernObsidianBeetleTitanRenderState;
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
import net.minecraft.client.model.geom.ModelPart;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.65 verification suite locking in all 3 V7 Aquatic &amp; Deep-Cavern
 * creatures ({@link ModMobsV7Depth}): registration, stats, cave Y ceiling, model baking &amp;
 * NaN-safe 180-tick animation sweeps, Bliss-safe emissives (maxRGB &lt;= 232, 0 transparent RGB
 * leaks), singular MC 26.4 entity loot tables, and 10-biome spawn ecology fragment.
 */
class MobsV7DepthTest {

    private static final List<String> EXPECTED_3_IDS = List.of(
            "abyssal_ribbon_leviathan",
            "cavern_obsidian_beetle_titan",
            "bioluminescent_cave_axolotl"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        testResRoot = moduleRoot.resolve("src/test/resources");
    }

    @Test
    void registrationStatsDepthCapsAndServerSafetyHold() throws IOException {
        assertEquals(EXPECTED_3_IDS, ModMobsV7Depth.REGISTERED_ENTITY_IDS);
        assertEquals(42.0, AbyssalRibbonLeviathanEntity.MAX_HEALTH, 1e-6);
        assertEquals(7, AbyssalRibbonLeviathanEntity.SEGMENT_COUNT);
        assertEquals(52.0, CavernObsidianBeetleTitanEntity.MAX_HEALTH, 1e-6);
        assertTrue(CavernObsidianBeetleTitanEntity.MAX_SPAWN_Y < 50,
                "Beetle Titan must spawn strictly Y < 50");
        assertEquals(20.0, BioluminescentCaveAxolotlEntity.MAX_HEALTH, 1e-6);

        DeferredRegister.Entities entities = DeferredRegister.createEntities(ModMobsV7Depth.MOD_ID);
        ModMobsV7Depth.RegisteredMobsV7Depth reg = ModMobsV7Depth.register(entities);
        assertNotNull(reg);
        assertEquals(reg, ModMobsV7Depth.getRegistered());
        assertEquals(3, reg.asList().size());

        // Zero client imports across all common V7 depth classes
        Path depthDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v7/depth");
        for (String jf : List.of(
                "AbyssalRibbonLeviathanEntity.java",
                "CavernObsidianBeetleTitanEntity.java",
                "BioluminescentCaveAxolotlEntity.java",
                "ModMobsV7Depth.java"
        )) {
            String src = Files.readString(depthDir.resolve(jf), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), jf + " must have zero client imports");
        }
    }

    @Test
    void all3ModelsBakeAndAnimateCleanlyAcross180TicksAndNanDefense() {
        // 1. 7-segment Abyssal Ribbon Leviathan
        ModelPart ribbonRoot = AbyssalRibbonLeviathanModel.createBodyLayer().bakeRoot();
        AbyssalRibbonLeviathanModel ribbonModel = new AbyssalRibbonLeviathanModel(ribbonRoot);
        AbyssalRibbonLeviathanRenderState rs = new AbyssalRibbonLeviathanRenderState();
        for (int t = 0; t < 180; t += 3) {
            rs.ageInTicks = t;
            rs.inLiquid = (t % 2) == 0;
            rs.swimSpeed = (t % 30) / 15.0F;
            rs.verticalPitch = 0.2F;
            rs.finFlare = (t % 20) / 20.0F;
            rs.surgeProgress = (t % 16) / 16.0F;
            ribbonModel.setupAnim(rs);
        }
        rs.ageInTicks = Float.NaN;
        rs.swimSpeed = Float.POSITIVE_INFINITY;
        ribbonModel.setupAnim(rs);
        assertTrue(Float.isFinite(ribbonRoot.getChild("head").yRot));

        // 2. Cavern Obsidian Beetle Titan
        ModelPart beetleRoot = CavernObsidianBeetleTitanModel.createBodyLayer().bakeRoot();
        CavernObsidianBeetleTitanModel beetleModel = new CavernObsidianBeetleTitanModel(beetleRoot);
        CavernObsidianBeetleTitanRenderState bs = new CavernObsidianBeetleTitanRenderState();
        for (int t = 0; t < 180; t += 3) {
            bs.walkAnimationPos = t * 0.4F;
            bs.walkAnimationSpeed = 0.85F;
            bs.ramCharge = (t % 15) / 15.0F;
            bs.hornGoreProgress = (t % 14) / 14.0F;
            beetleModel.setupAnim(bs);
        }
        bs.ramCharge = Float.NaN;
        bs.walkAnimationPos = Float.NaN;
        beetleModel.setupAnim(bs);
        assertTrue(Float.isFinite(beetleRoot.getChild("body").xRot));

        // 3. Bioluminescent Cave Axolotl
        ModelPart axRoot = BioluminescentCaveAxolotlModel.createBodyLayer().bakeRoot();
        BioluminescentCaveAxolotlModel axModel = new BioluminescentCaveAxolotlModel(axRoot);
        BioluminescentCaveAxolotlRenderState as = new BioluminescentCaveAxolotlRenderState();
        for (int t = 0; t < 180; t += 3) {
            as.ageInTicks = t;
            as.inLiquid = (t % 2) == 0;
            as.swimSpeed = (t % 20) / 10.0F;
            as.happyGlowing = (t % 4) == 0;
            axModel.setupAnim(as);
        }
        as.ageInTicks = Float.NaN;
        as.swimSpeed = Float.NEGATIVE_INFINITY;
        axModel.setupAnim(as);
        assertTrue(Float.isFinite(axRoot.getChild("body").y));
    }

    @Test
    void all3EntityTexturePairsPassBlissSafeEmissiveAndZeroTransparentRgbLeakChecks() throws IOException {
        Map<String, Integer> expectedDims = Map.of(
                "abyssal_ribbon_leviathan", 128,
                "cavern_obsidian_beetle_titan", 128,
                "bioluminescent_cave_axolotl", 64
        );
        Path texDir = assetsRoot.resolve("textures/entity/v7");
        for (var e : expectedDims.entrySet()) {
            String id = e.getKey();
            int sz = e.getValue();
            BufferedImage diff = ImageIO.read(texDir.resolve(id + ".png").toFile());
            BufferedImage emis = ImageIO.read(texDir.resolve(id + "_emissive.png").toFile());
            assertNotNull(diff, "Missing diffuse texture: " + id);
            assertNotNull(emis, "Missing emissive texture: " + id);
            assertEquals(sz, diff.getWidth());
            assertEquals(sz, diff.getHeight());
            assertEquals(sz, emis.getWidth());
            assertEquals(sz, emis.getHeight());

            int litPx = 0;
            int maxRgb = 0;
            for (int y = 0; y < sz; y++) {
                for (int x = 0; x < sz; x++) {
                    int ea = (emis.getRGB(x, y) >>> 24) & 0xFF;
                    int er = (emis.getRGB(x, y) >>> 16) & 0xFF;
                    int eg = (emis.getRGB(x, y) >>> 8) & 0xFF;
                    int eb = emis.getRGB(x, y) & 0xFF;
                    if (ea == 0) {
                        assertEquals(0, er | eg | eb, id + " transparent RGB leak in _emissive at (" + x + "," + y + ")");
                    } else {
                        litPx++;
                        maxRgb = Math.max(maxRgb, Math.max(er, Math.max(eg, eb)));
                    }
                }
            }
            assertTrue(litPx >= 60, id + " emissive has too few glowing pixels: " + litPx);
            assertTrue(maxRgb <= 232, id + " Bliss emissive maxRGB exceeded 232: " + maxRgb);
        }
    }

    @Test
    void all3EntityLootTablesAnd10BiomeSpawnsFragmentMeetMc264Invariants() throws IOException {
        for (String id : EXPECTED_3_IDS) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("\"conditions\"") || raw.contains("\"functions\""),
                    "Legacy plural loot keys forbidden in " + id);
            assertFalse(raw.contains("latex_tree_seeds"), "Forbidden latex_tree_seeds in " + id);
            JsonObject lt = parseJsonNoBom(ltPath);
            assertEquals("minecraft:entity", lt.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, lt.get("random_sequence").getAsString());
            assertTrue(lt.getAsJsonArray("pools").size() >= 1);
        }

        // 10-biome spawns fragment
        JsonObject spawns = parseJsonNoBom(testResRoot.resolve("_fragments/_v65_mobs_depth_spawns.json"));
        JsonObject biomes = spawns.getAsJsonObject("biomes");
        assertEquals(10, biomes.size(), "Expected all 10 latex_dimension biomes");
        for (String b : ModBossTrophiesV3.ALL_DIMENSION_BIOME_IDS) {
            assertTrue(biomes.has("latexcraft:" + b), "Missing biome in spawns fragment: " + b);
        }

        Set<String> seen = new HashSet<>();
        for (var be : biomes.entrySet()) {
            JsonObject bo = be.getValue().getAsJsonObject();
            JsonObject byCat = bo.getAsJsonObject("spawns_by_category");
            JsonObject costs = bo.getAsJsonObject("spawn_costs");
            for (var ce : byCat.entrySet()) {
                for (JsonElement se : ce.getValue().getAsJsonArray()) {
                    JsonObject sp = se.getAsJsonObject();
                    String type = sp.get("type").getAsString();
                    assertFalse(sp.has("minCount") || sp.has("maxCount"), "Legacy minCount/maxCount forbidden");
                    assertTrue(costs.has(type), "Missing spawn_costs for " + type + " in " + be.getKey());
                    if ("latexcraft:cavern_obsidian_beetle_titan".equals(type)) {
                        assertTrue(sp.has("max_y") && sp.get("max_y").getAsInt() <= 49,
                                "cavern_obsidian_beetle_titan must have max_y <= 49 in " + be.getKey());
                    }
                    seen.add(type);
                }
            }
        }
        assertEquals(Set.of(
                "latexcraft:abyssal_ribbon_leviathan",
                "latexcraft:cavern_obsidian_beetle_titan",
                "latexcraft:bioluminescent_cave_axolotl"
        ), seen);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
