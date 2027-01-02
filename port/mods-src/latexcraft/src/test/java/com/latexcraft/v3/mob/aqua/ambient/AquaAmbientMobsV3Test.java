package com.latexcraft.v3.mob.aqua.ambient;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.mob.aqua.ambient.client.AbyssalStarJellyEmissiveLayer;
import com.latexcraft.v3.mob.aqua.ambient.client.AbyssalStarJellyModel;
import com.latexcraft.v3.mob.aqua.ambient.client.AbyssalStarJellyRenderState;
import com.latexcraft.v3.mob.aqua.ambient.client.AbyssalStarJellyRenderer;
import com.latexcraft.v3.mob.aqua.ambient.client.CaveAquiferNewtEmissiveLayer;
import com.latexcraft.v3.mob.aqua.ambient.client.CaveAquiferNewtModel;
import com.latexcraft.v3.mob.aqua.ambient.client.CaveAquiferNewtRenderState;
import com.latexcraft.v3.mob.aqua.ambient.client.CaveAquiferNewtRenderer;
import com.latexcraft.v3.mob.aqua.ambient.client.OpalescentKoiShoalEmissiveLayer;
import com.latexcraft.v3.mob.aqua.ambient.client.OpalescentKoiShoalModel;
import com.latexcraft.v3.mob.aqua.ambient.client.OpalescentKoiShoalRenderState;
import com.latexcraft.v3.mob.aqua.ambient.client.OpalescentKoiShoalRenderer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for the 3 V3 Bioluminescent Ambient Aquatic &amp; Cave-Aquifer
 * species ({@code v3_opalescent_koi_shoal}, {@code v3_abyssal_star_jelly},
 * {@code v3_cave_aquifer_newt}): models, animations, NaN resilience, attributes, sound throttle,
 * dedicated-server safety, 64x64 diffuse &amp; Bliss-safe emissives, MC 26.4 loot tables, NeoForge
 * biome modifiers, spawn eggs, and V3 fragment schema compliance.
 */
class AquaAmbientMobsV3Test {

    private static final List<String> EXPECTED_ENTITY_IDS = List.of(
            OpalescentKoiShoalEntity.ENTITY_ID,
            AbyssalStarJellyEntity.ENTITY_ID,
            CaveAquiferNewtEntity.ENTITY_ID
    );

    private static final List<String> EXPECTED_SPAWN_EGG_IDS = List.of(
            OpalescentKoiShoalEntity.ENTITY_ID + "_spawn_egg",
            AbyssalStarJellyEntity.ENTITY_ID + "_spawn_egg",
            CaveAquiferNewtEntity.ENTITY_ID + "_spawn_egg"
    );

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
                dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft project root");
    }

    // -------------------------------------------------------------------------
    // 1. Model Baking, Articulation & 200-Tick Animation Sweeps + NaN Resilience
    // -------------------------------------------------------------------------

    @Test
    void opalescentKoiModelBakesAndAnimatesTravellingWaveFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "v3_opalescent_koi_shoal"),
                OpalescentKoiShoalModel.LAYER_LOCATION.model()
        );
        LayerDefinition def = OpalescentKoiShoalModel.createBodyLayer();
        assertNotNull(def);
        ModelPart root = def.bakeRoot();
        OpalescentKoiShoalModel model = new OpalescentKoiShoalModel(root);
        assertEquals(13, model.articulatedParts().size(), "Expected 13 articulated koi bones");

        ModelPart body = root.getChild("body");
        ModelPart midTail = body.getChild("mid_tail");
        ModelPart peduncle = midTail.getChild("tail_peduncle");
        ModelPart caudal = peduncle.getChild("caudal_fin");
        ModelPart pecL = body.getChild("pectoral_left");
        ModelPart pecR = body.getChild("pectoral_right");

        boolean sawTailWaveLag = false;
        float minCaudal = Float.POSITIVE_INFINITY;
        float maxCaudal = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick <= 200; tick++) {
            OpalescentKoiShoalRenderState st = new OpalescentKoiShoalRenderState();
            st.ageInTicks = tick;
            st.inLiquid = (tick % 45) < 35;
            st.shoalSurging = (tick % 30) < 10;
            st.swimSpeed = 0.45F + (tick % 8) * 0.12F;
            st.verticalPitch = (float) Math.sin(tick * 0.1) * 0.25F;
            st.bankRoll = (float) Math.cos(tick * 0.08) * 0.30F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("OpalescentKoiShoalModel(tick=" + tick + ")", model.allParts());

            if (tick < 180 && st.inLiquid) {
                minCaudal = Math.min(minCaudal, caudal.yRot);
                maxCaudal = Math.max(maxCaudal, caudal.yRot);
                if (Math.abs(midTail.yRot - caudal.yRot) > 0.12F) {
                    sawTailWaveLag = true;
                }
                assertEquals(-pecL.zRot, pecR.zRot, 1.0E-4F, "Mirror symmetry on koi pectoral fins");
            }
        }
        assertTrue(maxCaudal - minCaudal > 0.40F, "Expected sweeping koi caudal fin undulation");
        assertTrue(sawTailWaveLag, "Expected travelling S-wave phase lag down koi tail");

        OpalescentKoiShoalRenderState nanState = new OpalescentKoiShoalRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.swimSpeed = Float.POSITIVE_INFINITY;
        nanState.verticalPitch = Float.NEGATIVE_INFINITY;
        nanState.bankRoll = Float.NaN;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("OpalescentKoiShoalModel(NaN)", model.allParts());
    }

    @Test
    void abyssalStarJellyModelBakes5StarArmsAndAnimatesPulsesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "v3_abyssal_star_jelly"),
                AbyssalStarJellyModel.LAYER_LOCATION.model()
        );
        LayerDefinition def = AbyssalStarJellyModel.createBodyLayer();
        assertNotNull(def);
        ModelPart root = def.bakeRoot();
        AbyssalStarJellyModel model = new AbyssalStarJellyModel(root);
        assertEquals(24, model.articulatedParts().size(), "Expected 24 articulated 5-star medusa parts");

        float[] minArm = new float[AbyssalStarJellyModel.STAR_ARMS];
        float[] maxArm = new float[AbyssalStarJellyModel.STAR_ARMS];
        for (int i = 0; i < AbyssalStarJellyModel.STAR_ARMS; i++) {
            minArm[i] = Float.POSITIVE_INFINITY;
            maxArm[i] = Float.NEGATIVE_INFINITY;
        }
        boolean sawInterTentaclePhase = false;

        for (int tick = 0; tick <= 200; tick++) {
            AbyssalStarJellyRenderState st = new AbyssalStarJellyRenderState();
            st.ageInTicks = tick;
            st.inLiquid = (tick % 50) < 38;
            st.pulseStrength = 0.75F + (tick % 3) * 0.2F;
            st.driftSpeed = 0.35F;
            st.tiltX = (float) Math.sin(tick * 0.06) * 0.20F;
            st.tiltZ = (float) Math.cos(tick * 0.06) * 0.20F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("AbyssalStarJellyModel(tick=" + tick + ")", model.allParts());

            if (tick < 180) {
                for (int i = 0; i < AbyssalStarJellyModel.STAR_ARMS; i++) {
                    float az = model.getStarArm(i).zRot;
                    minArm[i] = Math.min(minArm[i], az);
                    maxArm[i] = Math.max(maxArm[i], az);
                }
                if (Math.abs(model.getTentacleTip(0).zRot - model.getTentacleTip(2).zRot) > 0.18F) {
                    sawInterTentaclePhase = true;
                }
            }
        }
        for (int i = 0; i < AbyssalStarJellyModel.STAR_ARMS; i++) {
            assertTrue(maxArm[i] - minArm[i] > 0.18F, "Expected star arm " + i + " to flex rhythmically");
        }
        assertTrue(sawInterTentaclePhase, "Expected phase-offset undulation across the 5 star-tip tentacles");

        AbyssalStarJellyRenderState nanState = new AbyssalStarJellyRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.pulseStrength = Float.POSITIVE_INFINITY;
        nanState.driftSpeed = Float.NaN;
        nanState.tiltX = Float.NaN;
        nanState.tiltZ = Float.NEGATIVE_INFINITY;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("AbyssalStarJellyModel(NaN)", model.allParts());
    }

    @Test
    void caveAquiferNewtModelBakesAmphibiousRigAndTransitionsBetweenSwimAndCrawl() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "v3_cave_aquifer_newt"),
                CaveAquiferNewtModel.LAYER_LOCATION.model()
        );
        LayerDefinition def = CaveAquiferNewtModel.createBodyLayer();
        assertNotNull(def);
        ModelPart root = def.bakeRoot();
        CaveAquiferNewtModel model = new CaveAquiferNewtModel(root);
        assertEquals(15, model.articulatedParts().size(), "Expected 15 articulated aquifer newt parts");

        ModelPart body = root.getChild("body");
        ModelPart legFR = body.getChild("leg_fr");
        ModelPart tailBase = body.getChild("tail_base");
        ModelPart tailTip = tailBase.getChild("tail_mid").getChild("tail_tip");

        // Compare submerged swim leg tuck vs damp-shore crawl pose
        CaveAquiferNewtRenderState swimState = new CaveAquiferNewtRenderState();
        swimState.ageInTicks = 10.0F;
        swimState.inLiquid = true;
        swimState.swimSpeed = 0.6F;
        model.setupAnim(swimState);
        float swimLegX = legFR.xRot;

        CaveAquiferNewtRenderState crawlState = new CaveAquiferNewtRenderState();
        crawlState.ageInTicks = 10.0F;
        crawlState.inLiquid = false;
        crawlState.swimSpeed = 0.6F;
        model.setupAnim(crawlState);
        float crawlLegX = legFR.xRot;
        assertTrue(swimLegX > crawlLegX + 0.45F,
                "Aquifer newt must tuck legs smoothly back when swimming vs crawling on cavern ledges");

        boolean sawTailWave = false;
        for (int tick = 0; tick <= 200; tick++) {
            CaveAquiferNewtRenderState st = new CaveAquiferNewtRenderState();
            st.ageInTicks = tick;
            st.inLiquid = (tick % 40) < 28;
            st.aquiferGlowing = (tick % 25) < 10;
            st.swimSpeed = 0.40F + (tick % 6) * 0.15F;
            st.verticalPitch = (float) Math.sin(tick * 0.09) * 0.25F;
            st.yRot = (float) Math.sin(tick * 0.07) * 30.0F;
            st.xRot = (float) Math.cos(tick * 0.07) * 18.0F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("CaveAquiferNewtModel(tick=" + tick + ")", model.allParts());
            if (tick < 180 && Math.abs(tailBase.yRot - tailTip.yRot) > 0.15F) {
                sawTailWave = true;
            }
        }
        assertTrue(sawTailWave, "Expected 3-segment travelling wave down aquifer newt ribbon tail");

        CaveAquiferNewtRenderState nanState = new CaveAquiferNewtRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.swimSpeed = Float.POSITIVE_INFINITY;
        nanState.verticalPitch = Float.NaN;
        nanState.yRot = Float.NaN;
        nanState.xRot = Float.NEGATIVE_INFINITY;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("CaveAquiferNewtModel(NaN)", model.allParts());
    }

    // -------------------------------------------------------------------------
    // 2. Registry, Attributes, Sound Throttle, Side-Safety & Pure Fluid Math
    // -------------------------------------------------------------------------

    @Test
    void entitiesExposeExactAttributesRegistriesSoundThrottleAndSideSafety() throws Exception {
        // Verify registry source declares all 3 entities, spawn eggs, attributes, spawn placements & UNDERGROUND_WATER_CREATURE
        String regSrc = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v3/mob/aqua/ambient/ModAquaAmbientMobsV3.java"),
                StandardCharsets.UTF_8
        );
        assertTrue(regSrc.contains("MobCategory.UNDERGROUND_WATER_CREATURE"),
                "Cave Aquifer Newt must register under MobCategory.UNDERGROUND_WATER_CREATURE");
        assertTrue(regSrc.contains("registerAttributes"), "Missing EntityAttributeCreationEvent handler");
        assertTrue(regSrc.contains("registerSpawnPlacements"), "Missing RegisterSpawnPlacementsEvent handler");
        assertTrue(regSrc.contains("V3_OPALESCENT_KOI_SHOAL_SPAWN_EGG"));
        assertTrue(regSrc.contains("V3_ABYSSAL_STAR_JELLY_SPAWN_EGG"));
        assertTrue(regSrc.contains("V3_CAVE_AQUIFER_NEWT_SPAWN_EGG"));

        // When running inside NeoForge ModDev FML JUnit harness, also verify live DeferredRegister entries
        if (net.neoforged.fml.loading.FMLLoader.getCurrentOrNull() != null) {
            Set<String> regEntities = new HashSet<>();
            for (DeferredHolder<?, ?> h : ModAquaAmbientMobsV3.ENTITY_TYPES.getEntries()) {
                regEntities.add(h.getId().getPath());
            }
            assertEquals(Set.copyOf(EXPECTED_ENTITY_IDS), regEntities);

            Set<String> regItems = new HashSet<>();
            for (DeferredHolder<?, ?> h : ModAquaAmbientMobsV3.ITEMS.getEntries()) {
                regItems.add(h.getId().getPath());
            }
            assertEquals(Set.copyOf(EXPECTED_SPAWN_EGG_IDS), regItems);
        }

        // Standard (EntityType, Level) constructors
        Constructor<OpalescentKoiShoalEntity> koiCtor =
                OpalescentKoiShoalEntity.class.getConstructor(EntityType.class, Level.class);
        Constructor<AbyssalStarJellyEntity> jellyCtor =
                AbyssalStarJellyEntity.class.getConstructor(EntityType.class, Level.class);
        Constructor<CaveAquiferNewtEntity> newtCtor =
                CaveAquiferNewtEntity.class.getConstructor(EntityType.class, Level.class);
        assertNotNull(koiCtor);
        assertNotNull(jellyCtor);
        assertNotNull(newtCtor);

        // Exact HP contract: Koi 8 HP, Star Jelly 10 HP, Aquifer Newt 16 HP
        AttributeSupplier koiAttrs = OpalescentKoiShoalEntity.createAttributes().build();
        assertEquals(8.0, koiAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);

        AttributeSupplier jellyAttrs = AbyssalStarJellyEntity.createAttributes().build();
        assertEquals(10.0, jellyAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);

        AttributeSupplier newtAttrs = CaveAquiferNewtEntity.createAttributes().build();
        assertEquals(16.0, newtAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);

        // Sound throttle contract: ambientInterval >= 280, volume <= 0.55F
        assertTrue(OpalescentKoiShoalEntity.AMBIENT_SOUND_INTERVAL >= 280);
        assertTrue(OpalescentKoiShoalEntity.SOUND_VOLUME <= 0.55F);
        assertTrue(AbyssalStarJellyEntity.AMBIENT_SOUND_INTERVAL >= 280);
        assertTrue(AbyssalStarJellyEntity.SOUND_VOLUME <= 0.55F);
        assertTrue(CaveAquiferNewtEntity.AMBIENT_SOUND_INTERVAL >= 280);
        assertTrue(CaveAquiferNewtEntity.SOUND_VOLUME <= 0.55F);

        // Common source audit: side-safety, LatexSoundThrottle, guarded synched data, zero vanilla SoundEvents
        List<String> commonFiles = List.of(
                "OpalescentKoiShoalEntity.java",
                "AbyssalStarJellyEntity.java",
                "CaveAquiferNewtEntity.java"
        );
        for (String name : commonFiles) {
            Path src = projectRoot.resolve("src/main/java/com/latexcraft/v3/mob/aqua/ambient/" + name);
            List<String> lines = Files.readAllLines(src, StandardCharsets.UTF_8);
            String code = String.join("\n", lines);
            assertFalse(code.contains("net.minecraft.client."), "Client leak in common entity: " + name);
            assertFalse(code.contains("SoundEvents."), "Vanilla SoundEvents placeholder in: " + name);
            assertTrue(code.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    "Missing LatexSoundThrottle gate in: " + name);
            assertTrue(code.contains("public boolean removeWhenFarAway("),
                    "Missing despawn hygiene override in: " + name);
            assertTrue(code.contains("!this.isPersistenceRequired()"),
                    "Must respect isPersistenceRequired() in: " + name);
            assertTrue(code.contains("canEmitServerBurst()"),
                    "Missing particle burst rate-limiter in: " + name);
            for (int i = 0; i < lines.size(); i++) {
                if (lines.get(i).contains("entityData.set(")) {
                    String prev1 = i >= 1 ? lines.get(i - 1) : "";
                    String prev2 = i >= 2 ? lines.get(i - 2) : "";
                    assertTrue(prev1.contains("entityData.get(") || prev2.contains("entityData.get("),
                            "Unguarded entityData.set() in " + name + ":" + (i + 1));
                }
            }
        }

        // Renderer texture contracts
        assertEquals("textures/entity/v3/v3_opalescent_koi_shoal.png", OpalescentKoiShoalRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_opalescent_koi_shoal_emissive.png",
                OpalescentKoiShoalEmissiveLayer.EMISSIVE_TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_abyssal_star_jelly.png", AbyssalStarJellyRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_abyssal_star_jelly_emissive.png",
                AbyssalStarJellyEmissiveLayer.EMISSIVE_TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_cave_aquifer_newt.png", CaveAquiferNewtRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_cave_aquifer_newt_emissive.png",
                CaveAquiferNewtEmissiveLayer.EMISSIVE_TEXTURE.getPath());

        // Pure-Java separation helper math
        assertEquals(0.0, AquaAmbientFluidHelper.computeSeparationWeight(Double.NaN, 2.0), 1.0E-6);
        assertEquals(1.0, AquaAmbientFluidHelper.computeSeparationWeight(0.0, 2.0), 1.0E-6);
        assertEquals(0.5, AquaAmbientFluidHelper.computeSeparationWeight(1.0, 2.0), 1.0E-6);
        assertEquals(0.0, AquaAmbientFluidHelper.computeSeparationWeight(5.0, 2.0), 1.0E-6);
    }

    // -------------------------------------------------------------------------
    // 3. Textures (Zero Transparent RGB Leaks + Bliss Emissive Caps) & Spawn Eggs
    // -------------------------------------------------------------------------

    @Test
    void allTexturesHaveZeroAlphaRgbLeaksAndBlissSafeEmissiveCalibration() throws IOException {
        for (String id : EXPECTED_ENTITY_IDS) {
            Path diffPath = assetsRoot.resolve("textures/entity/v3/" + id + ".png");
            Path emisPath = assetsRoot.resolve("textures/entity/v3/" + id + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse PNG: " + diffPath);
            assertTrue(Files.isRegularFile(emisPath), "Missing emissive PNG: " + emisPath);

            BufferedImage diffImg = ImageIO.read(diffPath.toFile());
            assertNotNull(diffImg);
            assertEquals(64, diffImg.getWidth());
            assertEquals(64, diffImg.getHeight());
            assertZeroTransparentRgbLeaks(diffPath.getFileName().toString(), diffImg);

            BufferedImage emisImg = ImageIO.read(emisPath.toFile());
            assertNotNull(emisImg);
            assertEquals(64, emisImg.getWidth());
            assertEquals(64, emisImg.getHeight());
            assertZeroTransparentRgbLeaks(emisPath.getFileName().toString(), emisImg);

            int lit = 0;
            int maxRgb = 0;
            double maxLum = 0.0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = emisImg.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a == 0) {
                        continue;
                    }
                    lit++;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                }
            }
            assertTrue(lit >= 32, id + " emissive expected >= 32 lit pixels, got " + lit);
            assertTrue(maxRgb <= 232, id + " emissive maxRGB exceeds Bliss cap 232: " + maxRgb);
            assertTrue(maxLum <= 210.0, id + " emissive maxLum exceeds Bliss cap 210.0: " + maxLum);
        }

        // Spawn egg item defs & models
        for (String eggId : EXPECTED_SPAWN_EGG_IDS) {
            JsonObject itemDef = readJsonNoBom(assetsRoot.resolve("items/" + eggId + ".json"));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("latexcraft:item/" + eggId, modelObj.get("model").getAsString());
            assertEquals(2, modelObj.getAsJsonArray("tints").size());

            JsonObject modelJson = readJsonNoBom(assetsRoot.resolve("models/item/" + eggId + ".json"));
            JsonObject tex = modelJson.getAsJsonObject("textures");
            for (Map.Entry<String, JsonElement> e : tex.entrySet()) {
                String ref = e.getValue().getAsString();
                assertTrue(ref.startsWith("latexcraft:"));
                Path png = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                assertTrue(Files.isRegularFile(png), "Missing spawn egg layer PNG: " + png);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. MC 26.4 Strict Loot Tables, NeoForge Biome Modifiers & Fragment Parity
    // -------------------------------------------------------------------------

    @Test
    void lootTablesBiomeModifiersAndFragmentAreStrictMc264AndParityClean() throws IOException {
        Set<String> existingItems = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                existingItems.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }
        existingItems.add("minecraft:glow_ink_sac");

        for (String id : EXPECTED_ENTITY_IDS) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    "Legacy plural loot keys forbidden in MC 26.4: " + id);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seed leak in ambient mob loot: " + id);

            JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", root.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, root.get("random_sequence").getAsString());
            JsonArray pools = root.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, "Expected >= 3 pools in " + id);
            boolean hasLooting = false;
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    JsonObject entry = eEl.getAsJsonObject();
                    String item = entry.get("name").getAsString();
                    assertTrue(existingItems.contains(item), "Unknown item in loot table " + id + ": " + item);
                    if (entry.toString().contains("minecraft:looting")) {
                        hasLooting = true;
                    }
                }
            }
            assertTrue(hasLooting, "Expected Looting enchantment scaling in " + id);
        }

        // Validate all 3 NeoForge 26.4 neoforge:add_spawns biome modifiers
        List<String> modifiers = List.of(
                "v3_aqua_ambient_spawns.json",
                "v3_abyssal_star_jelly_spawns.json",
                "v3_cave_aquifer_newt_spawns.json"
        );
        Set<String> spawnedEntities = new HashSet<>();
        for (String fn : modifiers) {
            Path modPath = dataRoot.resolve("neoforge/biome_modifier/" + fn);
            String raw = readUtf8NoBom(modPath);
            assertFalse(raw.contains("\"minCount\"") || raw.contains("\"maxCount\""),
                    "Legacy 1.21 minCount/maxCount invalid in MC 26.4 SpawnerData: " + fn);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("neoforge:add_spawns", obj.get("type").getAsString());

            JsonElement biomesEl = obj.get("biomes");
            if (biomesEl.isJsonPrimitive()) {
                String ref = biomesEl.getAsString();
                assertTrue(ref.startsWith("#latexcraft:"), "Expected latexcraft biome tag in " + fn);
                Path tagPath = dataRoot.resolve("tags/worldgen/biome/" + ref.substring("#latexcraft:".length()) + ".json");
                assertTrue(Files.isRegularFile(tagPath), "Missing biome tag referenced by " + fn + ": " + tagPath);
            } else {
                for (JsonElement bEl : biomesEl.getAsJsonArray()) {
                    String bId = bEl.getAsString();
                    assertTrue(bId.startsWith("latexcraft:"));
                    Path bPath = dataRoot.resolve("worldgen/biome/" + bId.substring("latexcraft:".length()) + ".json");
                    assertTrue(Files.isRegularFile(bPath), "Missing biome referenced by " + fn + ": " + bPath);
                }
            }

            JsonArray spawners = obj.getAsJsonArray("spawners");
            assertFalse(spawners.isEmpty());
            for (JsonElement sEl : spawners) {
                JsonObject sp = sEl.getAsJsonObject();
                String ent = sp.get("type").getAsString();
                spawnedEntities.add(ent);
                assertTrue(sp.get("weight").getAsInt() > 0);
                JsonObject count = sp.getAsJsonObject("count");
                assertEquals("minecraft:uniform", count.get("type").getAsString());
                int lo = count.get("min_inclusive").getAsInt();
                int hi = count.get("max_inclusive").getAsInt();
                assertTrue(lo >= 1 && lo <= hi, "Invalid spawn count range in " + fn);
            }
        }
        for (String id : EXPECTED_ENTITY_IDS) {
            assertTrue(spawnedEntities.contains("latexcraft:" + id),
                    "Entity missing from NeoForge biome modifiers: " + id);
        }

        // Verify flooded cavern tag includes both required cave aquifer biomes
        JsonObject floodedTag = readJsonNoBom(dataRoot.resolve("tags/worldgen/biome/is_flooded_cavern_latex.json"));
        Set<String> floodedBiomes = new HashSet<>();
        for (JsonElement el : floodedTag.getAsJsonArray("values")) {
            floodedBiomes.add(el.getAsString());
        }
        assertTrue(floodedBiomes.contains("latexcraft:v3_cave_flooded_biolum_grotto"));
        assertTrue(floodedBiomes.contains("latexcraft:v3_cave_liquid_white_aquifers"));

        // Verify V3 fragment compliance & EN/IT 'Lattice' parity
        JsonObject frag = readJsonNoBom(projectRoot.resolve("tools/v3_fragments/lc2_aqua_ambient.json"));
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-aqua-ambient", frag.get("worker").getAsString());
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "Fragment EN/IT key parity required");
        assertEquals(6, langEn.size(), "Expected 3 entity + 3 spawn egg lang entries");
        for (Map.Entry<String, JsonElement> e : langIt.entrySet()) {
            String v = e.getValue().getAsString();
            assertFalse(v.contains("Latex"), "Italian translation must use 'Lattice', not 'Latex': " + e.getKey());
        }
        assertTrue(langIt.toString().contains("Lattice"), "Expected Italian 'Lattice' terminology in fragment");
    }

    private static void assertZeroTransparentRgbLeaks(String label, BufferedImage img) {
        int leaks = 0;
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                int argb = img.getRGB(x, y);
                if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                    leaks++;
                }
            }
        }
        assertEquals(0, leaks, "Transparent RGB leaks detected in " + label);
    }

    private static void assertAllPartsFinite(String label, List<ModelPart> parts) {
        for (int i = 0; i < parts.size(); i++) {
            ModelPart p = parts.get(i);
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z),
                    label + " non-finite pos on part #" + i);
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot),
                    label + " non-finite rot on part #" + i);
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale),
                    label + " non-finite scale on part #" + i);
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(
                raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path
        );
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
