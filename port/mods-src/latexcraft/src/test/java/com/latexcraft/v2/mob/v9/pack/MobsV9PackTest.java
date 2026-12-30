package com.latexcraft.v2.mob.v9.pack;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v9.pack.client.AbyssalMagmaSalamanderModel;
import com.latexcraft.v2.mob.v9.pack.client.AbyssalMagmaSalamanderRenderState;
import com.latexcraft.v2.mob.v9.pack.client.GeodeCrystalCrabModel;
import com.latexcraft.v2.mob.v9.pack.client.GeodeCrystalCrabRenderState;
import com.latexcraft.v2.mob.v9.pack.client.ObsidianGargoyleStalkerModel;
import com.latexcraft.v2.mob.v9.pack.client.ObsidianGargoyleStalkerRenderState;
import com.latexcraft.v2.mob.v9.pack.client.VelvetSporeDrifterModel;
import com.latexcraft.v2.mob.v9.pack.client.VelvetSporeDrifterRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.67 (V9) 4 Deep-Cavern &amp; Citadel Creatures
 * ({@link ModMobsV9Pack} — reaching 61 Living Species!).
 */
class MobsV9PackTest {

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
    void registryContractAttributesAndDedicatedServerIsolationPass() throws IOException {
        assertEquals(
                List.of(
                        "geode_crystal_crab",
                        "abyssal_magma_salamander",
                        "velvet_spore_drifter",
                        "obsidian_gargoyle_stalker"
                ),
                ModMobsV9Pack.REGISTERED_ENTITY_IDS);

        assertEquals(32.0, GeodeCrystalCrabEntity.MAX_HEALTH);
        assertEquals(36.0, AbyssalMagmaSalamanderEntity.MAX_HEALTH);
        assertEquals(24.0, VelvetSporeDrifterEntity.MAX_HEALTH);
        assertEquals(48.0, ObsidianGargoyleStalkerEntity.MAX_HEALTH);

        DeferredRegister.Entities syntheticEntities = DeferredRegister.createEntities(ModMobsV9Pack.MOD_ID);
        ModMobsV9Pack.RegisteredMobsV9Pack reg = ModMobsV9Pack.register(syntheticEntities);
        assertNotNull(reg);
        assertEquals(4, reg.asList().size());

        // Common files: ZERO client imports, ZERO vanilla SoundEvents, ZERO static entity maps
        Path commonDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/mob/v9/pack");
        String forbiddenClient = "net.minecraft." + "client.";
        for (String fn : List.of(
                "ModMobsV9Pack.java",
                "GeodeCrystalCrabEntity.java",
                "AbyssalMagmaSalamanderEntity.java",
                "VelvetSporeDrifterEntity.java",
                "ObsidianGargoyleStalkerEntity.java"
        )) {
            String src = Files.readString(commonDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains(forbiddenClient), fn + " must NOT reference client classes!");
            assertFalse(src.contains("SoundEvents."), fn + " must use ModSoundsV2, not SoundEvents!");
            assertFalse(src.contains("ConcurrentHashMap"), fn + " must NOT keep static entity maps!");
            assertFalse(src.contains("new Vec3("), fn + " must avoid Vec3 hot-path allocations!");
        }
    }

    @Test
    void articulatedModelsBakeCleanlyAndAnimateWithNaNSafety() {
        ModelPart crabRoot = GeodeCrystalCrabModel.createBodyLayer().bakeRoot();
        GeodeCrystalCrabModel crabModel = new GeodeCrystalCrabModel(crabRoot);
        GeodeCrystalCrabRenderState crabState = new GeodeCrystalCrabRenderState();
        crabState.ageInTicks = 45.0F;
        crabState.walkAnimationPos = 3.2F;
        crabState.walkAnimationSpeed = 0.7F;
        crabState.pincerSnapping = true;
        crabModel.setupAnim(crabState);
        crabState.ageInTicks = Float.NaN;
        crabState.walkAnimationPos = Float.NaN;
        crabModel.setupAnim(crabState);

        ModelPart salRoot = AbyssalMagmaSalamanderModel.createBodyLayer().bakeRoot();
        AbyssalMagmaSalamanderModel salModel = new AbyssalMagmaSalamanderModel(salRoot);
        AbyssalMagmaSalamanderRenderState salState = new AbyssalMagmaSalamanderRenderState();
        salState.ageInTicks = 30.0F;
        salState.glowSurging = true;
        salModel.setupAnim(salState);
        salState.ageInTicks = Float.NaN;
        salModel.setupAnim(salState);

        ModelPart drifterRoot = VelvetSporeDrifterModel.createBodyLayer().bakeRoot();
        VelvetSporeDrifterModel drifterModel = new VelvetSporeDrifterModel(drifterRoot);
        VelvetSporeDrifterRenderState drifterState = new VelvetSporeDrifterRenderState();
        drifterState.ageInTicks = 50.0F;
        drifterState.bloomGlowing = true;
        drifterModel.setupAnim(drifterState);
        drifterState.ageInTicks = Float.NaN;
        drifterModel.setupAnim(drifterState);

        ModelPart gargRoot = ObsidianGargoyleStalkerModel.createBodyLayer().bakeRoot();
        ObsidianGargoyleStalkerModel gargModel = new ObsidianGargoyleStalkerModel(gargRoot);
        ObsidianGargoyleStalkerRenderState gargState = new ObsidianGargoyleStalkerRenderState();
        gargState.ageInTicks = 60.0F;
        gargState.swooping = true;
        gargModel.setupAnim(gargState);
        gargState.ageInTicks = Float.NaN;
        gargModel.setupAnim(gargState);
    }

    @Test
    void blissSafeTexturesZeroTransparentRgbLeaksAndSingularLootTablesPass() throws IOException {
        Map<String, Integer> expectedSizes = Map.of(
                "geode_crystal_crab", 64,
                "abyssal_magma_salamander", 64,
                "velvet_spore_drifter", 64,
                "obsidian_gargoyle_stalker", 128
        );
        for (Map.Entry<String, Integer> e : expectedSizes.entrySet()) {
            String id = e.getKey();
            int size = e.getValue();
            verifyEntityTexture(assetsRoot.resolve("textures/entity/v9/" + id + ".png"), size, 250);
            verifyEntityTexture(assetsRoot.resolve("textures/entity/v9/" + id + "_emissive.png"), size, 32);

            // Native MC 26.4 singular entity loot table (zero latex_tree_seeds, zero plural conditions/functions)
            Path lootPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            String raw = Files.readString(lootPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), id + " loot must NOT drop latex_tree_seeds!");
            assertFalse(raw.contains("\"conditions\""), id + " loot must use singular 'condition'");
            assertFalse(raw.contains("\"functions\""), id + " loot must use singular 'modifier'");
            JsonObject loot = parseNoBom(lootPath);
            assertEquals("minecraft:entity", loot.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, loot.get("random_sequence").getAsString());
            JsonArray pools = loot.getAsJsonArray("pools");
            assertTrue(pools.size() >= 2, id + " loot needs >= 2 pools");
            for (JsonElement pEl : pools) {
                JsonObject pool = pEl.getAsJsonObject();
                assertTrue(pool.has("condition"), id + " loot pool missing singular 'condition'");
                for (JsonElement entEl : pool.getAsJsonArray("entries")) {
                    String itemId = entEl.getAsJsonObject().get("name").getAsString();
                    if (itemId.startsWith("latexcraft:")) {
                        String path = itemId.substring("latexcraft:".length());
                        assertTrue(
                                Files.exists(assetsRoot.resolve("items/" + path + ".json")),
                                id + " loot references unknown item: " + itemId);
                    }
                }
            }
        }
    }

    @Test
    void cavernAndCitadelSpawnsFragmentTargetsBothNewCavernBiomesAndHighlands() throws IOException {
        JsonObject spawns = parseNoBom(testResRoot.resolve("_fragments/_v67_mobs_v9_spawns.json"));
        JsonObject preds = spawns.getAsJsonObject("spawn_placement_predicates");
        for (String id : ModMobsV9Pack.REGISTERED_ENTITY_IDS) {
            assertTrue(preds.has("latexcraft:" + id), "Missing spawn predicate for " + id);
        }
        JsonObject biomes = spawns.getAsJsonObject("biomes");
        assertTrue(biomes.has("latexcraft:bioluminescent_geode_caverns"),
                "Spawns fragment must target new bioluminescent_geode_caverns biome!");
        assertTrue(biomes.has("latexcraft:obsidian_magma_abyss"),
                "Spawns fragment must target new obsidian_magma_abyss biome!");
        assertTrue(biomes.has("latexcraft:obsidian_spire_highlands"),
                "Spawns fragment must target obsidian_spire_highlands!");
        assertTrue(biomes.has("latexcraft:containment_citadel_grounds"),
                "Spawns fragment must target containment_citadel_grounds!");
    }

    private static void verifyEntityTexture(Path path, int expectedSize, int minLitPixels) throws IOException {
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Missing texture: " + path);
        assertEquals(expectedSize, img.getWidth(), "Width mismatch: " + path);
        assertEquals(expectedSize, img.getHeight(), "Height mismatch: " + path);
        int lit = 0;
        int maxRgb = 0;
        for (int y = 0; y < expectedSize; y++) {
            for (int x = 0; x < expectedSize; x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (a == 0) {
                    assertEquals(0, r | g | b, "Transparent RGB leak in " + path + " at (" + x + "," + y + ")");
                } else {
                    lit++;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                }
            }
        }
        assertTrue(lit >= minLitPixels, "Sparse texture " + path + ": " + lit + " lit px");
        assertTrue(maxRgb <= 232, "Bliss maxRGB > 232 in " + path + ": " + maxRgb);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(
                raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
