package com.latexcraft.v2.mob.v6;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v6.pack.AbyssalSeahorseDrakeEntity;
import com.latexcraft.v2.mob.v6.pack.CrystalMantisStalkerEntity;
import com.latexcraft.v2.mob.v6.pack.ModMobsV6Pack;
import com.latexcraft.v2.mob.v6.pack.ObsidianCaveCentipedeEntity;
import com.latexcraft.v2.mob.v6.pack.VelvetTentacleMimicEntity;
import com.latexcraft.v2.mob.v6.pack.client.AbyssalSeahorseDrakeModel;
import com.latexcraft.v2.mob.v6.pack.client.AbyssalSeahorseDrakeRenderState;
import com.latexcraft.v2.mob.v6.pack.client.AbyssalSeahorseDrakeRenderer;
import com.latexcraft.v2.mob.v6.pack.client.CrystalMantisStalkerModel;
import com.latexcraft.v2.mob.v6.pack.client.CrystalMantisStalkerRenderState;
import com.latexcraft.v2.mob.v6.pack.client.CrystalMantisStalkerRenderer;
import com.latexcraft.v2.mob.v6.pack.client.ObsidianCaveCentipedeModel;
import com.latexcraft.v2.mob.v6.pack.client.ObsidianCaveCentipedeRenderState;
import com.latexcraft.v2.mob.v6.pack.client.ObsidianCaveCentipedeRenderer;
import com.latexcraft.v2.mob.v6.pack.client.VelvetTentacleMimicModel;
import com.latexcraft.v2.mob.v6.pack.client.VelvetTentacleMimicRenderState;
import com.latexcraft.v2.mob.v6.pack.client.VelvetTentacleMimicRenderer;
import com.mojang.blaze3d.vertex.PoseStack;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.64 (V6) verification suite for the 4 new Latex Dimension creatures:
 * {@code abyssal_seahorse_drake}, {@code obsidian_cave_centipede},
 * {@code velvet_tentacle_mimic}, and {@code crystal_mantis_stalker}.
 */
class MobsV6PackTest {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final List<String> ALL_BIOMES = List.of(
            "latexcraft:velvet_rubber_forest",
            "latexcraft:latex_basin",
            "latexcraft:rubber_wastes",
            "latexcraft:crimson_resin_grottos",
            "latexcraft:metallic_canopy_glades",
            "latexcraft:containment_citadel_grounds",
            "latexcraft:bioluminescent_abyss_canyon",
            "latexcraft:obsidian_spire_highlands",
            "latexcraft:amethyst_crystal_savanna",
            "latexcraft:pearlescent_latex_marsh"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentsRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        fragmentsRoot = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void abyssalSeahorseDrakeModelBakesWithCurled4SegmentTailAndSweeps200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "abyssal_seahorse_drake"),
                AbyssalSeahorseDrakeModel.LAYER_LOCATION.model());
        assertEquals("main", AbyssalSeahorseDrakeModel.LAYER_LOCATION.layer());

        ModelPart root = AbyssalSeahorseDrakeModel.createBodyLayer().bakeRoot();
        AbyssalSeahorseDrakeModel model = new AbyssalSeahorseDrakeModel(root);
        AbyssalSeahorseDrakeRenderState state = new AbyssalSeahorseDrakeRenderState();

        ModelPart body = root.getChild("body");
        assertNotNull(body.getChild("dorsal_fin"));
        assertNotNull(body.getChild("wing_right"));
        assertNotNull(body.getChild("wing_left"));
        ModelPart head = body.getChild("neck").getChild("head");
        assertNotNull(head.getChild("horn_right"));
        assertNotNull(head.getChild("horn_left"));
        assertNotNull(head.getChild("cheek_fin_right"));
        assertNotNull(head.getChild("cheek_fin_left"));
        assertNotNull(body.getChild("tail_1").getChild("tail_2").getChild("tail_3").getChild("tail_4"));

        int cubeCount = countCubes(root);
        assertTrue(cubeCount >= 18, "Expected articulated seahorse drake (>=18 cubes), got " + cubeCount);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.inLiquid = (tick % 70) < 55;
            state.swimSpeed = (tick % 40 < 28) ? 1.2F : 0.15F;
            state.verticalPitch = (float) Math.sin(tick * 0.08) * 0.35F;
            state.crestFlare = (tick >= 40 && tick < 65) ? (tick - 40) / 25.0F : 0.0F;
            state.surgeProgress = (tick >= 65 && tick < 79) ? (tick - 65) / 14.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.10) * 30.0F;
            state.xRot = (float) Math.cos(tick * 0.07) * 18.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "abyssal_seahorse_drake tick=" + tick);
        }

        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NEGATIVE_INFINITY;
        state.crestFlare = Float.NaN;
        state.surgeProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.POSITIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "abyssal_seahorse_drake NaN-guard");
    }

    @Test
    void obsidianCaveCentipedeModelBakesWithTenSegmentsAndTwentyLegsAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "obsidian_cave_centipede"),
                ObsidianCaveCentipedeModel.LAYER_LOCATION.model());
        assertEquals("main", ObsidianCaveCentipedeModel.LAYER_LOCATION.layer());

        ModelPart root = ObsidianCaveCentipedeModel.createBodyLayer().bakeRoot();
        ObsidianCaveCentipedeModel model = new ObsidianCaveCentipedeModel(root);
        ObsidianCaveCentipedeRenderState state = new ObsidianCaveCentipedeRenderState();

        ModelPart anchor = root.getChild("body_anchor");
        ModelPart head = anchor.getChild("head");
        assertNotNull(head.getChild("mandible_right"));
        assertNotNull(head.getChild("mandible_left"));
        assertNotNull(head.getChild("antenna_right"));
        assertNotNull(head.getChild("antenna_left"));

        ModelPart cursor = anchor;
        for (int i = 1; i <= 10; i++) {
            ModelPart seg = cursor.getChild("seg_" + i);
            assertNotNull(seg.getChild("leg_r" + i), "Missing right leg on seg_" + i);
            assertNotNull(seg.getChild("leg_l" + i), "Missing left leg on seg_" + i);
            cursor = seg;
        }
        assertNotNull(cursor.getChild("cercus_right"));
        assertNotNull(cursor.getChild("cercus_left"));

        int cubeCount = countCubes(root);
        assertTrue(cubeCount >= 45, "Expected 10-segment centipede + 20 legs (>=45 cubes), got " + cubeCount);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 45 < 34) ? 0.95F : 0.0F;
            state.coilCharge = (tick >= 50 && tick < 62) ? (tick - 50) / 12.0F : 0.0F;
            state.biteProgress = (tick >= 62 && tick < 74) ? (tick - 62) / 12.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.12) * 35.0F;
            state.xRot = (float) Math.cos(tick * 0.09) * 20.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "obsidian_cave_centipede tick=" + tick);
        }

        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.NEGATIVE_INFINITY;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.coilCharge = Float.NaN;
        state.biteProgress = Float.POSITIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "obsidian_cave_centipede NaN-guard");
    }

    @Test
    void velvetTentacleMimicModelBakesWithBloomingPetalsAndFour3SegmentTentaclesAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "velvet_tentacle_mimic"),
                VelvetTentacleMimicModel.LAYER_LOCATION.model());
        assertEquals("main", VelvetTentacleMimicModel.LAYER_LOCATION.layer());

        ModelPart root = VelvetTentacleMimicModel.createBodyLayer().bakeRoot();
        VelvetTentacleMimicModel model = new VelvetTentacleMimicModel(root);
        VelvetTentacleMimicRenderState state = new VelvetTentacleMimicRenderState();

        ModelPart base = root.getChild("root_base");
        for (int i = 0; i < 4; i++) {
            assertNotNull(base.getChild("root_claw_" + i));
        }
        ModelPart stalk = base.getChild("stalk");
        assertNotNull(stalk.getChild("bud_core").getChild("eye_pupil"));
        for (int i = 0; i < 4; i++) {
            assertNotNull(stalk.getChild("petal_" + i));
            assertNotNull(stalk.getChild("tentacle_" + i + "_base")
                    .getChild("tentacle_" + i + "_mid")
                    .getChild("tentacle_" + i + "_tip"));
        }

        int cubeCount = countCubes(root);
        assertTrue(cubeCount >= 24, "Expected blooming velvet mimic (>=24 cubes), got " + cubeCount);

        // Verify distinct dormant bud vs unfurled ambush petal posture
        state.ageInTicks = 10.0F;
        state.unfurlRatio = 0.0F;
        model.setupAnim(state);
        float closedPetalRot = stalk.getChild("petal_0").xRot;

        state.unfurlRatio = 1.0F;
        model.setupAnim(state);
        float openPetalRot = stalk.getChild("petal_0").xRot;
        assertTrue(openPetalRot - closedPetalRot > 0.90F,
                "Expected petals to bloom wide when unfurled: delta=" + (openPetalRot - closedPetalRot));

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.35F;
            state.walkAnimationSpeed = (tick % 50 < 25) ? 0.70F : 0.0F;
            state.unfurlRatio = Math.min(1.0F, Math.max(0.0F, (tick % 80 - 15) / 20.0F));
            state.lashProgress = (tick >= 60 && tick < 74) ? (tick - 60) / 14.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.11) * 45.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "velvet_tentacle_mimic tick=" + tick);
        }

        state.ageInTicks = Float.NaN;
        state.unfurlRatio = Float.POSITIVE_INFINITY;
        state.lashProgress = Float.NEGATIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "velvet_tentacle_mimic NaN-guard");
    }

    @Test
    void crystalMantisStalkerModelBakesWithTwinScythesAndFour2SegmentLegsAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "crystal_mantis_stalker"),
                CrystalMantisStalkerModel.LAYER_LOCATION.model());
        assertEquals("main", CrystalMantisStalkerModel.LAYER_LOCATION.layer());

        ModelPart root = CrystalMantisStalkerModel.createBodyLayer().bakeRoot();
        CrystalMantisStalkerModel model = new CrystalMantisStalkerModel(root);
        CrystalMantisStalkerRenderState state = new CrystalMantisStalkerRenderState();

        ModelPart hub = root.getChild("abdomen_hub");
        assertNotNull(hub.getChild("wing_right"));
        assertNotNull(hub.getChild("wing_left"));
        for (String leg : List.of("leg_r1", "leg_r2", "leg_l1", "leg_l2")) {
            assertNotNull(hub.getChild(leg).getChild(leg + "_shin"), "Missing 2-segment leg: " + leg);
        }
        ModelPart thorax = hub.getChild("thorax");
        ModelPart head = thorax.getChild("head");
        assertNotNull(head.getChild("antenna_right"));
        assertNotNull(head.getChild("antenna_left"));
        assertNotNull(thorax.getChild("arm_right").getChild("scythe_right"));
        assertNotNull(thorax.getChild("arm_left").getChild("scythe_left"));

        int cubeCount = countCubes(root);
        assertTrue(cubeCount >= 22, "Expected articulated crystal mantis (>=22 cubes), got " + cubeCount);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.42F;
            state.walkAnimationSpeed = (tick % 45 < 32) ? 0.90F : 0.0F;
            state.leapCharge = (tick >= 48 && tick < 60) ? (tick - 48) / 12.0F : 0.0F;
            state.slashProgress = (tick >= 60 && tick < 72) ? (tick - 60) / 12.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.13) * 50.0F;
            state.xRot = (float) Math.cos(tick * 0.08) * 24.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "crystal_mantis_stalker tick=" + tick);
        }

        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.NEGATIVE_INFINITY;
        state.leapCharge = Float.NaN;
        state.slashProgress = Float.POSITIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "crystal_mantis_stalker NaN-guard");
    }

    @Test
    void entityContractsDedicatedServerSafetyZeroGcAndCachedRenderTypesHold() throws Exception {
        assertEquals(List.of(
                "abyssal_seahorse_drake",
                "obsidian_cave_centipede",
                "velvet_tentacle_mimic",
                "crystal_mantis_stalker"
        ), ModMobsV6Pack.REGISTERED_ENTITY_IDS);

        assertEquals(38.0, AbyssalSeahorseDrakeEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(46.0, ObsidianCaveCentipedeEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(40.0, VelvetTentacleMimicEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(44.0, CrystalMantisStalkerEntity.MAX_HEALTH, 1.0e-6);
        assertTrue(ObsidianCaveCentipedeEntity.MAX_SPAWN_Y < 52, "Centipede must spawn strictly below Y < 52");
        assertEquals(10, ObsidianCaveCentipedeEntity.SEGMENT_COUNT);

        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v6/abyssal_seahorse_drake.png"),
                AbyssalSeahorseDrakeRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v6/obsidian_cave_centipede.png"),
                ObsidianCaveCentipedeRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v6/velvet_tentacle_mimic.png"),
                VelvetTentacleMimicRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v6/crystal_mantis_stalker.png"),
                CrystalMantisStalkerRenderer.TEXTURE);

        for (Class<?> cls : List.of(
                AbyssalSeahorseDrakeEntity.class,
                ObsidianCaveCentipedeEntity.class,
                VelvetTentacleMimicEntity.class,
                CrystalMantisStalkerEntity.class
        )) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " constructor must be public");
            Method createAttr = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttr.getModifiers()) && Modifier.isStatic(createAttr.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttr.getReturnType());
            assertNotNull(createAttr.invoke(null));
        }

        Path packDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v6/pack");
        for (String commonFile : List.of(
                "ModMobsV6Pack.java",
                "AbyssalSeahorseDrakeEntity.java",
                "ObsidianCaveCentipedeEntity.java",
                "VelvetTentacleMimicEntity.java",
                "CrystalMantisStalkerEntity.java"
        )) {
            String src = Files.readString(packDir.resolve(commonFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."),
                    commonFile + " must be 100% dedicated-server safe (zero client imports)");
            if (commonFile.endsWith("Entity.java")) {
                assertFalse(src.contains("new Vec3("), commonFile + " must not allocate Vec3");
                assertFalse(src.contains(".subtract("), commonFile + " must use scalar math instead of Vec3.subtract");
                assertFalse(src.contains(".scale("), commonFile + " must use scalar math instead of Vec3.scale");
                assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                        commonFile + " spawn rules must reuse SPAWN_CHECK_POS");
                assertTrue(src.contains("SPAWN_CHECK_POS"), commonFile + " missing ThreadLocal SPAWN_CHECK_POS");
            }
        }

        Path clientDir = packDir.resolve("client");
        for (String renFile : List.of(
                "AbyssalSeahorseDrakeRenderer.java",
                "ObsidianCaveCentipedeRenderer.java",
                "VelvetTentacleMimicRenderer.java",
                "CrystalMantisStalkerRenderer.java"
        )) {
            String src = Files.readString(clientDir.resolve(renFile), StandardCharsets.UTF_8);
            int rtIdx = src.indexOf("public RenderType renderType()");
            assertTrue(rtIdx >= 0, renFile + " missing EyesLayer.renderType()");
            String body = src.substring(rtIdx, src.indexOf('}', rtIdx) + 1);
            assertFalse(body.contains("RenderTypes.eyes("),
                    renFile + " must return constructor-cached RenderType instead of calling RenderTypes.eyes per frame");
        }

        for (String modFile : List.of(
                "AbyssalSeahorseDrakeModel.java",
                "ObsidianCaveCentipedeModel.java",
                "VelvetTentacleMimicModel.java",
                "CrystalMantisStalkerModel.java"
        )) {
            String src = Files.readString(clientDir.resolve(modFile), StandardCharsets.UTF_8);
            int idx = src.indexOf("public void setupAnim(");
            assertTrue(idx >= 0, modFile + " missing setupAnim");
            String body = src.substring(idx);
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(body).find(),
                    modFile + ".setupAnim must have zero per-frame heap allocations");
        }
    }

    @Test
    void texturesAreCrispBlissSafeAndLootTablesAreNativeMc264SingularWithoutSeeds() throws IOException {
        Map<String, Integer> expectedDims = Map.of(
                "abyssal_seahorse_drake", 64,
                "obsidian_cave_centipede", 128,
                "velvet_tentacle_mimic", 128,
                "crystal_mantis_stalker", 64
        );

        for (Map.Entry<String, Integer> entry : expectedDims.entrySet()) {
            String mobId = entry.getKey();
            int dim = entry.getValue();

            Path diffPath = assetsRoot.resolve("textures/entity/v6/" + mobId + ".png");
            Path emPath = assetsRoot.resolve("textures/entity/v6/" + mobId + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
            assertTrue(Files.isRegularFile(emPath), "Missing emissive texture: " + emPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage em = ImageIO.read(emPath.toFile());
            assertEquals(dim, diff.getWidth(), mobId + " diffuse width");
            assertEquals(dim, diff.getHeight(), mobId + " diffuse height");
            assertEquals(dim, em.getWidth(), mobId + " emissive width");
            assertEquals(dim, em.getHeight(), mobId + " emissive height");

            int painted = 0;
            int glowing = 0;
            int maxEmRgb = 0;
            for (int y = 0; y < dim; y++) {
                for (int x = 0; x < dim; x++) {
                    if (((diff.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        painted++;
                    }
                    int argb = em.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    if (a > 0) {
                        glowing++;
                        maxEmRgb = Math.max(maxEmRgb, Math.max(r, Math.max(g, b)));
                    } else {
                        assertEquals(0, r | g | b, mobId + " transparent emissive pixel must be pure black");
                    }
                }
            }
            assertTrue(painted >= 1200, mobId + " diffuse under-painted: " + painted);
            assertTrue(glowing >= 120, mobId + " emissive glow too sparse: " + glowing);
            assertTrue(maxEmRgb <= 232, mobId + " emissive violates Bliss maxRGB<=232: " + maxEmRgb);

            Path lootPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing entity loot table: " + lootPath);
            byte[] rawBytes = Files.readAllBytes(lootPath);
            assertFalse(hasUtf8Bom(rawBytes), lootPath + " must not have UTF-8 BOM");
            String jsonStr = new String(rawBytes, StandardCharsets.UTF_8);
            assertFalse(jsonStr.contains("\"conditions\""), mobId + " loot table must use singular 'condition'");
            assertFalse(jsonStr.contains("\"functions\""), mobId + " loot table must use singular 'modifier'");
            assertFalse(jsonStr.contains("latex_tree_seeds"), mobId + " loot table must not drop latex_tree_seeds");

            JsonObject root = JsonParser.parseString(jsonStr).getAsJsonObject();
            assertEquals("minecraft:entity", root.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, root.get("random_sequence").getAsString());
            assertTrue(root.getAsJsonArray("pools").size() >= 3, mobId + " must have >=3 loot pools");
        }
    }

    @Test
    void spawnFragmentCoversAllTenBiomesEnforcesCentipedeDepthAndExcludesWildBosses() throws IOException {
        Path fragPath = fragmentsRoot.resolve("_v64_mobs_v6_spawns.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing spawn fragment: " + fragPath);
        byte[] rawBytes = Files.readAllBytes(fragPath);
        assertFalse(hasUtf8Bom(rawBytes), fragPath + " must not have UTF-8 BOM");

        JsonObject root = JsonParser.parseString(new String(rawBytes, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject biomes = root.getAsJsonObject("biomes");
        assertNotNull(biomes);
        assertEquals(10, biomes.size(), "Expected all 10 Latex Dimension biomes");

        Set<String> seenSpecies = new HashSet<>();
        int centipedeBiomes = 0;

        for (String biomeId : ALL_BIOMES) {
            assertTrue(biomes.has(biomeId), "Missing biome in _v64_mobs_v6_spawns.json: " + biomeId);
            JsonObject bObj = biomes.getAsJsonObject(biomeId);
            JsonObject cats = bObj.getAsJsonObject("spawns_by_category");
            JsonObject costs = bObj.getAsJsonObject("spawn_costs");
            assertNotNull(cats);
            assertNotNull(costs);

            for (Map.Entry<String, JsonElement> catEntry : cats.entrySet()) {
                for (JsonElement elem : catEntry.getValue().getAsJsonArray()) {
                    JsonObject spawner = elem.getAsJsonObject();
                    String type = spawner.get("type").getAsString();
                    seenSpecies.add(type);
                    assertTrue(costs.has(type), "Missing spawn_costs for " + type + " in " + biomeId);
                    assertFalse(type.contains("behemoth") || type.contains("matriarch"),
                            "Bosses must NEVER appear in wild biome spawns: " + type);
                    if ("latexcraft:obsidian_cave_centipede".equals(type)) {
                        centipedeBiomes++;
                        assertTrue(spawner.has("max_y"), "Centipede spawn must declare max_y in " + biomeId);
                        assertTrue(spawner.get("max_y").getAsInt() < 52,
                                "Centipede max_y must be strictly < 52 in " + biomeId);
                    }
                }
            }
        }

        assertEquals(10, centipedeBiomes, "Obsidian Cave Centipede should inhabit deep caverns of all 10 biomes");
        for (String id : ModMobsV6Pack.REGISTERED_ENTITY_IDS) {
            assertTrue(seenSpecies.contains("latexcraft:" + id), "Species missing from biome spawns: " + id);
        }

        var excludedBosses = root.getAsJsonArray("boss_spawns_excluded_from_wild");
        assertNotNull(excludedBosses);
        assertEquals(2, excludedBosses.size(), "Expected Boss 7 and Boss 8 documented in boss_spawns_excluded_from_wild");
        for (JsonElement elem : excludedBosses) {
            assertFalse(elem.getAsJsonObject().get("wild_spawn_allowed").getAsBoolean());
        }
    }

    private static int countCubes(ModelPart root) {
        int[] count = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> count[0]++);
        return count[0];
    }

    private static boolean hasUtf8Bom(byte[] bytes) {
        return bytes.length >= 3
                && (bytes[0] & 0xFF) == 0xEF
                && (bytes[1] & 0xFF) == 0xBB
                && (bytes[2] & 0xFF) == 0xBF;
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x), context + " non-finite x");
            assertTrue(Float.isFinite(part.y), context + " non-finite y");
            assertTrue(Float.isFinite(part.z), context + " non-finite z");
            assertTrue(Float.isFinite(part.xRot), context + " non-finite xRot");
            assertTrue(Float.isFinite(part.yRot), context + " non-finite yRot");
            assertTrue(Float.isFinite(part.zRot), context + " non-finite zRot");
            assertTrue(Float.isFinite(part.xScale), context + " non-finite xScale");
            assertTrue(Float.isFinite(part.yScale), context + " non-finite yScale");
            assertTrue(Float.isFinite(part.zScale), context + " non-finite zScale");
        }
    }
}
