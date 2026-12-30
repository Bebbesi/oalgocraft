package com.latexcraft.v2.mob.v7.canopy;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v7.canopy.client.CrimsonTendrilWeaverModel;
import com.latexcraft.v2.mob.v7.canopy.client.CrimsonTendrilWeaverRenderState;
import com.latexcraft.v2.mob.v7.canopy.client.PrismaticCrystalWraithModel;
import com.latexcraft.v2.mob.v7.canopy.client.PrismaticCrystalWraithRenderState;
import com.latexcraft.v2.mob.v7.canopy.client.VelvetMantaGliderModel;
import com.latexcraft.v2.mob.v7.canopy.client.VelvetMantaGliderRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.65 (V7) verification suite for {@link ModMobsV7Canopy}:
 * <ul>
 *   <li>All 3 entities ({@code crimson_tendril_weaver} 44 HP, {@code velvet_manta_glider} 28 HP,
 *       {@code prismatic_crystal_wraith} 46 HP), pure-Java altitude clamps, and server-side safety.</li>
 *   <li>All 3 articulated {@code EntityModel}s: {@code bakeRoot()}, 200-tick sweeps, NaN/Inf input
 *       defense, and zero per-frame allocations.</li>
 *   <li>All 6 {@code 128x128} entity textures ({@code textures/entity/v7/}): Bliss-safe emissives
 *       ({@code maxRGB <= 232}, zero transparent RGB leaks).</li>
 *   <li>All 3 native MC 26.4 singular entity loot tables + {@code _v65_mobs_canopy_spawns.json}.</li>
 * </ul>
 */
final class MobsCanopyV7Test {

    private static final List<String> ALL_3_IDS = ModMobsV7Canopy.REGISTERED_ENTITY_IDS;

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static Path modRoot;
    private static Path javaRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentsRoot;

    @BeforeAll
    static void locateModule() {
        Path p = Path.of("").toAbsolutePath();
        while (p != null && !Files.isDirectory(p.resolve("src/main/resources/assets/latexcraft"))) {
            p = p.getParent();
        }
        assertNotNull(p, "Could not locate latexcraft module root");
        modRoot = p;
        javaRoot = p.resolve("src/main/java/com/latexcraft/v2/mob/v7/canopy");
        assetsRoot = p.resolve("src/main/resources/assets/latexcraft");
        dataRoot = p.resolve("src/main/resources/data/latexcraft");
        fragmentsRoot = p.resolve("src/test/resources/_fragments");
    }

    @Test
    void registryContractStatsAltitudeClampsAndZeroGcServerSafetyAreValid() throws IOException {
        assertEquals(3, ALL_3_IDS.size());
        assertEquals(44.0, CrimsonTendrilWeaverEntity.MAX_HEALTH);
        assertEquals(28.0, VelvetMantaGliderEntity.MAX_HEALTH);
        assertEquals(46.0, PrismaticCrystalWraithEntity.MAX_HEALTH);

        // Pure-Java altitude safety clamps
        assertEquals(71.0, VelvetMantaGliderEntity.clampSkyAltitude(65.0, 64.0, 0.0, 256.0));
        assertEquals(81.0, VelvetMantaGliderEntity.clampSkyAltitude(140.0, 64.0, 0.0, 256.0));
        assertEquals(65.8, PrismaticCrystalWraithEntity.clampHoverAltitude(60.0, 64.0, 0.0, 256.0), 1e-6);
        assertEquals(69.2, PrismaticCrystalWraithEntity.clampHoverAltitude(90.0, 64.0, 0.0, 256.0), 1e-6);

        // Common classes: ZERO client imports, ZERO hot-path Vec3/BlockPos churn
        for (String rel : List.of(
                "ModMobsV7Canopy.java",
                "CrimsonTendrilWeaverEntity.java",
                "VelvetMantaGliderEntity.java",
                "PrismaticCrystalWraithEntity.java"
        )) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            assertFalse(src.contains("import net.minecraft.client."), rel + " must stay strictly server-safe");
            assertFalse(src.contains("new Vec3("), rel + " must avoid Vec3 allocations");
            assertFalse(src.contains(".subtract("), rel + " must avoid Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must avoid Vec3.scale");
            assertFalse(src.contains("new BlockPos("), rel + " must use MutableBlockPos");
            assertFalse(src.contains(".stream("), rel + " must avoid stream allocations");
        }

        // Client renderers: constructor-cached RenderTypes.eyes
        for (String rel : List.of(
                "client/CrimsonTendrilWeaverRenderer.java",
                "client/VelvetMantaGliderRenderer.java",
                "client/PrismaticCrystalWraithRenderer.java"
        )) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            assertTrue(src.contains("RenderTypes.eyes(EMISSIVE_TEXTURE)"), rel + " must cache RenderTypes.eyes");
            assertTrue(src.contains("private final RenderType cachedRenderType;"), rel + " must cache RenderType field");
        }

        // Client models: ZERO allocations inside setupAnim
        for (String rel : List.of(
                "client/CrimsonTendrilWeaverModel.java",
                "client/VelvetMantaGliderModel.java",
                "client/PrismaticCrystalWraithModel.java"
        )) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            int idx = src.indexOf("public void setupAnim(");
            assertTrue(idx > 0, rel + " missing setupAnim");
            String animBody = src.substring(idx);
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(animBody).find(), rel + " setupAnim contains allocation");
        }
    }

    @Test
    void allThreeModelsBakeCleanlyAndSurvive200TickAndNanInfSweeps() {
        ModelPart weaverRoot = CrimsonTendrilWeaverModel.createBodyLayer().bakeRoot();
        CrimsonTendrilWeaverModel weaverModel = new CrimsonTendrilWeaverModel(weaverRoot);
        CrimsonTendrilWeaverRenderState weaverState = new CrimsonTendrilWeaverRenderState();
        for (int t = 0; t <= 200; t++) {
            weaverState.ageInTicks = t;
            weaverState.walkAnimationPos = t * 0.45F;
            weaverState.walkAnimationSpeed = 0.85F;
            weaverState.aggroFlare = (t % 40) / 40.0F;
            weaverState.lashProgress = (t % 16) / 16.0F;
            weaverState.yRot = (t % 90) - 45.0F;
            weaverState.xRot = (t % 40) - 20.0F;
            weaverModel.setupAnim(weaverState);
            assertFinitePartTree(weaverRoot);
        }
        weaverState.ageInTicks = Float.NaN;
        weaverState.aggroFlare = Float.POSITIVE_INFINITY;
        weaverState.lashProgress = Float.NEGATIVE_INFINITY;
        weaverState.yRot = Float.NaN;
        weaverModel.setupAnim(weaverState);
        assertFinitePartTree(weaverRoot);

        ModelPart mantaRoot = VelvetMantaGliderModel.createBodyLayer().bakeRoot();
        VelvetMantaGliderModel mantaModel = new VelvetMantaGliderModel(mantaRoot);
        VelvetMantaGliderRenderState mantaState = new VelvetMantaGliderRenderState();
        for (int t = 0; t <= 200; t++) {
            mantaState.ageInTicks = t;
            mantaState.bankRoll = (t % 2 == 0) ? 0.35F : -0.35F;
            mantaState.panicGliding = (t > 120);
            mantaModel.setupAnim(mantaState);
            assertFinitePartTree(mantaRoot);
        }
        mantaState.ageInTicks = Float.NaN;
        mantaState.bankRoll = Float.POSITIVE_INFINITY;
        mantaModel.setupAnim(mantaState);
        assertFinitePartTree(mantaRoot);

        ModelPart wraithRoot = PrismaticCrystalWraithModel.createBodyLayer().bakeRoot();
        PrismaticCrystalWraithModel wraithModel = new PrismaticCrystalWraithModel(wraithRoot);
        PrismaticCrystalWraithRenderState wraithState = new PrismaticCrystalWraithRenderState();
        for (int t = 0; t <= 200; t++) {
            wraithState.ageInTicks = t;
            wraithState.pulseCharge = (t % 20) / 20.0F;
            wraithState.yRot = (t % 90) - 45.0F;
            wraithState.xRot = (t % 40) - 20.0F;
            wraithModel.setupAnim(wraithState);
            assertFinitePartTree(wraithRoot);
        }
        wraithState.ageInTicks = Float.NaN;
        wraithState.pulseCharge = Float.POSITIVE_INFINITY;
        wraithState.yRot = Float.NaN;
        wraithModel.setupAnim(wraithState);
        assertFinitePartTree(wraithRoot);
    }

    @Test
    void allSixEntityTexturesPassBlissSafeEmissiveAndZeroTransparentRgbLeakChecks() throws IOException {
        Path texDir = assetsRoot.resolve("textures/entity/v7");
        for (String id : ALL_3_IDS) {
            BufferedImage diff = ImageIO.read(texDir.resolve(id + ".png").toFile());
            BufferedImage emis = ImageIO.read(texDir.resolve(id + "_emissive.png").toFile());
            assertNotNull(diff, "Missing diffuse texture for " + id);
            assertNotNull(emis, "Missing emissive texture for " + id);
            assertEquals(128, diff.getWidth());
            assertEquals(128, diff.getHeight());
            assertEquals(128, emis.getWidth());
            assertEquals(128, emis.getHeight());

            int litPixels = 0;
            int maxRgb = 0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int eArgb = emis.getRGB(x, y);
                    int a = (eArgb >>> 24) & 0xFF;
                    int r = (eArgb >>> 16) & 0xFF;
                    int g = (eArgb >>> 8) & 0xFF;
                    int b = eArgb & 0xFF;
                    if (a == 0) {
                        assertEquals(0, r | g | b, id + "_emissive transparent RGB leak at " + x + "," + y);
                    } else {
                        litPixels++;
                        int mx = Math.max(r, Math.max(g, b));
                        if (mx > maxRgb) {
                            maxRgb = mx;
                        }
                    }
                }
            }
            assertTrue(litPixels >= 120, id + "_emissive too sparse: " + litPixels);
            assertTrue(maxRgb <= 232, id + "_emissive exceeds Bliss cap 232: " + maxRgb);
        }
    }

    @Test
    void entityLootTablesAndBiomeSpawnFragmentAreValidMc264Schema() throws IOException {
        for (String id : ALL_3_IDS) {
            String raw = readUtf8NoBom(dataRoot.resolve("loot_table/entities/" + id + ".json"));
            assertFalse(raw.contains("\"conditions\"") || raw.contains("\"functions\""),
                    id + " entity loot table must use singular MC 26.4 condition/modifier");
            assertFalse(raw.contains("latex_tree_seeds"), id + " must never drop latex_tree_seeds");
            JsonObject loot = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", loot.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, loot.get("random_sequence").getAsString());
            assertTrue(loot.getAsJsonArray("pools").size() >= 2);
        }

        JsonObject sp = JsonParser.parseString(
                readUtf8NoBom(fragmentsRoot.resolve("_v65_mobs_canopy_spawns.json"))).getAsJsonObject();
        JsonObject biomes = sp.getAsJsonObject("biomes");
        assertTrue(biomes.size() >= 6, "Expected canopy/tentacle V7 spawns across >= 6 biomes");
        Set<String> seenSpecies = new LinkedHashSet<>();
        for (String biomeId : biomes.keySet()) {
            assertTrue(biomeId.startsWith("latexcraft:"));
            String slug = biomeId.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + slug + ".json")),
                    "Unknown biome in _v65_mobs_canopy_spawns.json: " + biomeId);
            JsonObject bObj = biomes.getAsJsonObject(biomeId);
            JsonObject byCat = bObj.getAsJsonObject("spawns_by_category");
            JsonObject costs = bObj.getAsJsonObject("spawn_costs");
            for (String cat : byCat.keySet()) {
                for (JsonElement el : byCat.getAsJsonArray(cat)) {
                    String type = el.getAsJsonObject().get("type").getAsString();
                    seenSpecies.add(type);
                    assertTrue(costs.has(type), biomeId + " missing spawn_costs entry for " + type);
                }
            }
        }
        for (String id : ALL_3_IDS) {
            assertTrue(seenSpecies.contains("latexcraft:" + id), "Species missing from spawn fragment: " + id);
        }
    }

    private static void assertFinitePartTree(ModelPart part) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z));
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot));
        for (ModelPart child : part.getAllParts()) {
            assertTrue(Float.isFinite(child.x) && Float.isFinite(child.y) && Float.isFinite(child.z));
            assertTrue(Float.isFinite(child.xRot) && Float.isFinite(child.yRot) && Float.isFinite(child.zRot));
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB
                        && (bytes[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }
}
