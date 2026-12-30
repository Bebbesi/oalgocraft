package com.latexcraft.v2.mob.v8;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v8.pack.AmethystCrystalFoxEntity;
import com.latexcraft.v2.mob.v8.pack.CrimsonCavernSerpentEntity;
import com.latexcraft.v2.mob.v8.pack.ModMobsV8Pack;
import com.latexcraft.v2.mob.v8.pack.ObsidianLanternOwlEntity;
import com.latexcraft.v2.mob.v8.pack.PearlescentJellyLeviathanEntity;
import com.latexcraft.v2.mob.v8.pack.client.AmethystCrystalFoxModel;
import com.latexcraft.v2.mob.v8.pack.client.AmethystCrystalFoxRenderState;
import com.latexcraft.v2.mob.v8.pack.client.CrimsonCavernSerpentModel;
import com.latexcraft.v2.mob.v8.pack.client.CrimsonCavernSerpentRenderState;
import com.latexcraft.v2.mob.v8.pack.client.ObsidianLanternOwlModel;
import com.latexcraft.v2.mob.v8.pack.client.ObsidianLanternOwlRenderState;
import com.latexcraft.v2.mob.v8.pack.client.PearlescentJellyLeviathanModel;
import com.latexcraft.v2.mob.v8.pack.client.PearlescentJellyLeviathanRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Wave {@code v1.0.66} (V8) 4-Creature Pack
 * ({@link ModMobsV8Pack}).
 */
class MobsV8PackTest {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path spawnFragment;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
        spawnFragment = cur.resolve("src/test/resources/_fragments/_v66_mobs_v8_spawns.json");
    }

    @Test
    void registryContractStatsAndUndergroundSerpentCapAreExact() {
        assertEquals(4, ModMobsV8Pack.REGISTERED_ENTITY_IDS.size());
        assertEquals(22.0, AmethystCrystalFoxEntity.MAX_HEALTH, 1.0E-6);
        assertEquals(20.0, ObsidianLanternOwlEntity.MAX_HEALTH, 1.0E-6);
        assertEquals(44.0, CrimsonCavernSerpentEntity.MAX_HEALTH, 1.0E-6);
        assertEquals(38.0, PearlescentJellyLeviathanEntity.MAX_HEALTH, 1.0E-6);
        assertTrue(CrimsonCavernSerpentEntity.MAX_SPAWN_Y < 52, "Crimson Cavern Serpent must spawn strictly Y < 52");
        assertEquals(8, CrimsonCavernSerpentModel.SEGMENT_COUNT);
        assertEquals(6, PearlescentJellyLeviathanModel.TENTACLE_COUNT);
    }

    @Test
    void allFourModelsBakeCleanlyAnimateFinitelyAcross200TicksAndSurviveNaN() {
        // 1. Amethyst Crystal Fox
        ModelPart foxRoot = AmethystCrystalFoxModel.createBodyLayer().bakeRoot();
        AmethystCrystalFoxModel foxModel = new AmethystCrystalFoxModel(foxRoot);
        AmethystCrystalFoxRenderState foxState = new AmethystCrystalFoxRenderState();
        float foxTailMax = 0.0F;
        for (int t = 0; t < 200; t++) {
            foxState.ageInTicks = t + 0.25F;
            foxState.walkAnimationPos = t * 0.45F;
            foxState.walkAnimationSpeed = (t % 50 < 30) ? 0.9F : 0.1F;
            foxState.curious = (t >= 60 && t < 110);
            foxState.pounceProgress = (t >= 70 && t < 86) ? (t - 70) / 16.0F : 0.0F;
            foxState.deathTime = (t >= 180) ? (t - 180) : 0.0F;
            foxModel.setupAnim(foxState);
            assertAllPartsFinite(foxRoot, "fox t=" + t);
            if (t < 180) foxTailMax = Math.max(foxTailMax, Math.abs(foxModel.getTailTip().yRot));
        }
        assertTrue(foxTailMax > 0.30F, "Fox amethyst brush tail must wag dynamically");
        foxState.ageInTicks = Float.NaN; foxState.pounceProgress = Float.POSITIVE_INFINITY;
        foxModel.setupAnim(foxState);
        assertAllPartsFinite(foxRoot, "fox NaN");

        // 2. Obsidian Lantern Owl
        ModelPart owlRoot = ObsidianLanternOwlModel.createBodyLayer().bakeRoot();
        ObsidianLanternOwlModel owlModel = new ObsidianLanternOwlModel(owlRoot);
        ObsidianLanternOwlRenderState owlState = new ObsidianLanternOwlRenderState();
        float wingRangeMin = Float.POSITIVE_INFINITY, wingRangeMax = Float.NEGATIVE_INFINITY;
        for (int t = 0; t < 200; t++) {
            owlState.ageInTicks = t + 0.3F;
            owlState.gliding = (t >= 90 && t < 140);
            owlState.bankRoll = (float) Math.sin(t * 0.08) * 0.35F;
            owlState.deathTime = (t >= 180) ? (t - 180) : 0.0F;
            owlModel.setupAnim(owlState);
            assertAllPartsFinite(owlRoot, "owl t=" + t);
            if (t < 180) {
                wingRangeMin = Math.min(wingRangeMin, owlModel.getWingLeftInner().zRot);
                wingRangeMax = Math.max(wingRangeMax, owlModel.getWingLeftInner().zRot);
            }
        }
        assertTrue((wingRangeMax - wingRangeMin) > 0.90F, "Owl wings must flap widely");
        owlState.ageInTicks = Float.NaN; owlState.bankRoll = Float.NaN;
        owlModel.setupAnim(owlState);
        assertAllPartsFinite(owlRoot, "owl NaN");

        // 3. Crimson Cavern Serpent (8 chained segments!)
        ModelPart serpRoot = CrimsonCavernSerpentModel.createBodyLayer().bakeRoot();
        CrimsonCavernSerpentModel serpModel = new CrimsonCavernSerpentModel(serpRoot);
        CrimsonCavernSerpentRenderState serpState = new CrimsonCavernSerpentRenderState();
        float jawMax = 0.0F, tailSegMax = 0.0F;
        for (int t = 0; t < 200; t++) {
            serpState.ageInTicks = t + 0.2F;
            serpState.walkAnimationPos = t * 0.5F;
            serpState.walkAnimationSpeed = 0.85F;
            serpState.coilCharge = (t >= 50 && t < 64) ? (t - 50) / 14.0F : 0.0F;
            serpState.strikeProgress = (t >= 64 && t < 80) ? (t - 64) / 16.0F : 0.0F;
            serpState.deathTime = (t >= 180) ? (t - 180) : 0.0F;
            serpModel.setupAnim(serpState);
            assertAllPartsFinite(serpRoot, "serpent t=" + t);
            if (t < 180) {
                jawMax = Math.max(jawMax, serpModel.getJaw().xRot);
                tailSegMax = Math.max(tailSegMax, Math.abs(serpModel.getSegment(7).yRot));
            }
        }
        assertTrue(jawMax > 0.80F, "Serpent jaw must open widely on strike");
        assertTrue(tailSegMax > 0.28F, "Serpent 8th tail segment must slither");
        serpState.ageInTicks = Float.NaN; serpState.coilCharge = Float.NaN; serpState.strikeProgress = Float.POSITIVE_INFINITY;
        serpModel.setupAnim(serpState);
        assertAllPartsFinite(serpRoot, "serpent NaN");

        // 4. Pearlescent Jelly Leviathan (dome + 6x2 tentacles)
        ModelPart jellyRoot = PearlescentJellyLeviathanModel.createBodyLayer().bakeRoot();
        PearlescentJellyLeviathanModel jellyModel = new PearlescentJellyLeviathanModel(jellyRoot);
        PearlescentJellyLeviathanRenderState jellyState = new PearlescentJellyLeviathanRenderState();
        float tentMax = 0.0F;
        for (int t = 0; t < 200; t++) {
            jellyState.ageInTicks = t + 0.4F;
            jellyState.inLiquid = (t < 150);
            jellyState.pulseCharge = (t >= 70 && t < 86) ? (t - 70) / 16.0F : 0.0F;
            jellyState.pulseFlash = (t >= 86 && t < 106) ? (t - 86) / 20.0F : 0.0F;
            jellyState.deathTime = (t >= 180) ? (t - 180) : 0.0F;
            jellyModel.setupAnim(jellyState);
            assertAllPartsFinite(jellyRoot, "jelly t=" + t);
            if (t < 180) tentMax = Math.max(tentMax, Math.abs(jellyModel.getTentacleLower(0).xRot));
        }
        assertTrue(tentMax > 0.30F, "Medusa tentacles must trail rhythmically");
        jellyState.ageInTicks = Float.NaN; jellyState.pulseCharge = Float.NaN; jellyState.pulseFlash = Float.NEGATIVE_INFINITY;
        jellyModel.setupAnim(jellyState);
        assertAllPartsFinite(jellyRoot, "jelly NaN");
    }

    @Test
    void commonEntitiesEnforceZeroGcSideSafetyAndClientCachesRenderTypes() throws IOException {
        Path commonDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v8/pack");
        for (String fname : List.of(
                "ModMobsV8Pack.java",
                "AmethystCrystalFoxEntity.java",
                "ObsidianLanternOwlEntity.java",
                "CrimsonCavernSerpentEntity.java",
                "PearlescentJellyLeviathanEntity.java"
        )) {
            Path p = commonDir.resolve(fname);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), fname + " must remain dedicated-server safe");
            assertFalse(src.contains("SoundEvents."), fname + " must use custom ModSoundsV2 SFX only");
            assertFalse(src.contains("new Vec3("), fname + " must have zero Vec3 allocations");
            assertFalse(src.contains(".subtract("), fname + " must use scalar math");
            assertFalse(src.contains(".scale("), fname + " must use scalar math");
            assertFalse(src.contains("distanceTo("), fname + " must use distanceToSqr");
        }

        Path clientDir = commonDir.resolve("client");
        for (String renderer : List.of(
                "AmethystCrystalFoxRenderer.java",
                "ObsidianLanternOwlRenderer.java",
                "CrimsonCavernSerpentRenderer.java",
                "PearlescentJellyLeviathanRenderer.java"
        )) {
            Path p = clientDir.resolve(renderer);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            int rtIdx = src.indexOf("public RenderType renderType()");
            assertTrue(rtIdx > 0, renderer + " missing renderType()");
            assertFalse(src.substring(rtIdx).contains("RenderTypes.eyes("),
                    renderer + " must cache RenderTypes.eyes in constructor");
        }

        for (String model : List.of(
                "AmethystCrystalFoxModel.java",
                "ObsidianLanternOwlModel.java",
                "CrimsonCavernSerpentModel.java",
                "PearlescentJellyLeviathanModel.java"
        )) {
            Path p = clientDir.resolve(model);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            int animIdx = src.indexOf("public void setupAnim(");
            int endIdx = src.indexOf("public ModelPart ", animIdx);
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(src.substring(animIdx, endIdx)).find(),
                    model + " setupAnim must have zero per-frame allocations");
        }
    }

    @Test
    void texturesAreBlissSafeLootTablesUseSingularMc264AndSpawnFragmentCoversTenBiomes() throws IOException {
        Map<String, Integer> expectedDims = Map.of(
                "amethyst_crystal_fox", 64,
                "obsidian_lantern_owl", 64,
                "crimson_cavern_serpent", 128,
                "pearlescent_jelly_leviathan", 128
        );
        Path v8TexDir = assetsRoot.resolve("textures/entity/v8");
        for (Map.Entry<String, Integer> e : expectedDims.entrySet()) {
            String eid = e.getKey();
            int dim = e.getValue();
            for (String suf : List.of(".png", "_emissive.png")) {
                Path p = v8TexDir.resolve(eid + suf);
                assertTrue(Files.isRegularFile(p), "Missing texture: " + p);
                BufferedImage img = ImageIO.read(p.toFile());
                assertEquals(dim, img.getWidth());
                assertEquals(dim, img.getHeight());
                int lit = 0, maxRgb = 0;
                double maxLuma = 0.0;
                for (int y = 0; y < dim; y++) {
                    for (int x = 0; x < dim; x++) {
                        int argb = img.getRGB(x, y);
                        int a = (argb >>> 24) & 0xFF;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        if (a > 0) {
                            lit++;
                            maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                            maxLuma = Math.max(maxLuma, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                        } else if (suf.equals("_emissive.png")) {
                            assertEquals(0, r | g | b, eid + "_emissive transparent RGB leak");
                        }
                    }
                }
                assertTrue(lit >= 100);
                if (suf.equals("_emissive.png")) {
                    assertTrue(maxRgb <= 232, eid + " emissive maxRGB=" + maxRgb);
                    assertTrue(maxLuma <= 210.0, eid + " emissive maxLuma=" + maxLuma);
                }
            }

            // Native MC 26.4 singular entity loot table
            Path ltPath = dataRoot.resolve("loot_table/entities/" + eid + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing loot table: " + eid);
            assertNoBom(ltPath);
            String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("\"conditions\""));
            assertFalse(raw.contains("\"functions\""));
            assertFalse(raw.contains("latex_tree_seeds"));
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", lt.get("type").getAsString());
            assertEquals("latexcraft:entities/" + eid, lt.get("random_sequence").getAsString());
            for (JsonElement poolEl : lt.getAsJsonArray("pools")) {
                for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemId.startsWith("latexcraft:"));
                    String itemStem = itemId.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemStem + ".json")),
                            "Loot references missing item: " + itemId);
                }
            }
        }

        // Spawn fragment verifies all 10 biomes and strict serpent max_y == 51
        assertTrue(Files.isRegularFile(spawnFragment), "Missing spawn fragment");
        assertNoBom(spawnFragment);
        JsonObject sf = JsonParser.parseString(Files.readString(spawnFragment, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals(10, sf.getAsJsonObject("biomes").size());
        assertEquals(51, sf.getAsJsonObject("spawn_placement_predicates")
                .getAsJsonObject("latexcraft:crimson_cavern_serpent").get("max_y").getAsInt());
    }

    private static void assertAllPartsFinite(ModelPart root, String ctx) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z), ctx + " pos");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot), ctx + " rot");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale), ctx + " scale");
        }
    }

    private static void assertNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
    }
}
