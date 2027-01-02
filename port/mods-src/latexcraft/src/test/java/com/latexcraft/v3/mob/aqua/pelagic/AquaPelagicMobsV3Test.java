package com.latexcraft.v3.mob.aqua.pelagic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.mob.aqua.pelagic.client.LuminousMantaRayV3Model;
import com.latexcraft.v3.mob.aqua.pelagic.client.LuminousMantaRayV3RenderState;
import com.latexcraft.v3.mob.aqua.pelagic.client.LuminousMantaRayV3Renderer;
import com.latexcraft.v3.mob.aqua.pelagic.client.ModAquaPelagicMobsV3Client;
import com.latexcraft.v3.mob.aqua.pelagic.client.NeonJellyfishDrifterV3Model;
import com.latexcraft.v3.mob.aqua.pelagic.client.NeonJellyfishDrifterV3RenderState;
import com.latexcraft.v3.mob.aqua.pelagic.client.NeonJellyfishDrifterV3Renderer;
import com.latexcraft.v3.mob.aqua.pelagic.client.PhantomCombJellyV3Model;
import com.latexcraft.v3.mob.aqua.pelagic.client.PhantomCombJellyV3RenderState;
import com.latexcraft.v3.mob.aqua.pelagic.client.PhantomCombJellyV3Renderer;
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
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.animal.fish.WaterAnimal;
import net.minecraft.world.level.Level;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.loading.FMLLoader;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for Wave 2 V3 Bioluminescent Pelagic Aquatic species:
 * {@code v3_luminous_manta_ray}, {@code v3_neon_jellyfish_drifter}, and
 * {@code v3_phantom_comb_jelly}.
 */
class AquaPelagicMobsV3Test {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaPkgRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root containing build.gradle");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        javaPkgRoot = moduleRoot.resolve("src/main/java/com/latexcraft/v3/mob/aqua/pelagic");
    }

    @Test
    void luminousMantaModelBakesAndAnimatesWideFourSegmentWingWaveWithNanDefense() {
        assertEquals(
                PelagicAquaIdsV3.id(PelagicAquaIdsV3.LUMINOUS_MANTA_RAY),
                LuminousMantaRayV3Model.LAYER_LOCATION.model()
        );
        assertEquals("main", LuminousMantaRayV3Model.LAYER_LOCATION.layer());

        LayerDefinition def = LuminousMantaRayV3Model.createBodyLayer();
        ModelPart root = def.bakeRoot();
        LuminousMantaRayV3Model model = new LuminousMantaRayV3Model(root);
        assertEquals(17, model.articulatedParts().size());

        LuminousMantaRayV3RenderState state = new LuminousMantaRayV3RenderState();
        float minWingTipZ = Float.POSITIVE_INFINITY;
        float maxWingTipZ = Float.NEGATIVE_INFINITY;
        float minTailYaw = Float.POSITIVE_INFINITY;
        float maxTailYaw = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.inLiquid = tick < 160;
            state.swimSpeed = tick < 160 ? 1.05F : 0.0F;
            state.verticalPitch = (float) Math.sin(tick * 0.06) * 0.30F;
            state.bankRoll = (float) Math.cos(tick * 0.05) * 0.32F;
            state.provoked = (tick >= 80 && tick < 130);
            state.tailLashProgress = (tick >= 90 && tick < 110) ? ((tick - 90) / 20.0F) : 0.0F;
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "manta tick=" + tick);

            ModelPart wingTip = root.getChild("body")
                    .getChild("wing_right_root")
                    .getChild("wing_right_inner")
                    .getChild("wing_right_outer")
                    .getChild("wing_right_tip");
            ModelPart tailTip = root.getChild("body")
                    .getChild("tail_base")
                    .getChild("tail_mid")
                    .getChild("tail_tip");
            minWingTipZ = Math.min(minWingTipZ, wingTip.zRot);
            maxWingTipZ = Math.max(maxWingTipZ, wingTip.zRot);
            minTailYaw = Math.min(minTailYaw, tailTip.yRot);
            maxTailYaw = Math.max(maxTailYaw, tailTip.yRot);
        }

        assertTrue(maxWingTipZ - minWingTipZ > 0.75F, "Expected sweeping 4-segment manta wing wave");
        assertTrue(maxTailYaw - minTailYaw > 0.90F, "Expected articulated manta ribbon-tail lash");

        // Adversarial NaN / Infinity defense
        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NEGATIVE_INFINITY;
        state.bankRoll = Float.NaN;
        state.tailLashProgress = Float.NaN;
        state.yRot = Float.POSITIVE_INFINITY;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "manta NaN defense");
    }

    @Test
    void neonJellyfishModelBakesAndAnimatesPulsingBellAndSixTrailingTendrils() {
        assertEquals(
                PelagicAquaIdsV3.id(PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER),
                NeonJellyfishDrifterV3Model.LAYER_LOCATION.model()
        );
        assertEquals(6, NeonJellyfishDrifterV3Model.TENDRIL_COUNT);

        LayerDefinition def = NeonJellyfishDrifterV3Model.createBodyLayer();
        ModelPart root = def.bakeRoot();
        NeonJellyfishDrifterV3Model model = new NeonJellyfishDrifterV3Model(root);
        assertEquals(26, model.articulatedParts().size());

        NeonJellyfishDrifterV3RenderState state = new NeonJellyfishDrifterV3RenderState();
        float minBellScaleX = Float.POSITIVE_INFINITY;
        float maxBellScaleX = Float.NEGATIVE_INFINITY;
        float minTendrilTipZ = Float.POSITIVE_INFINITY;
        float maxTendrilTipZ = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.inLiquid = tick < 165;
            state.pulseIntensity = (tick >= 70 && tick < 120) ? 1.25F : 0.75F;
            state.defensiveGlow = (tick >= 70 && tick < 120);
            state.stingProgress = (tick >= 75 && tick < 95) ? ((tick - 75) / 20.0F) : 0.0F;
            state.driftSpeed = 0.65F;
            state.tiltX = 0.12F;
            state.tiltZ = -0.10F;
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "jellyfish tick=" + tick);

            ModelPart bell = root.getChild("body").getChild("bell");
            minBellScaleX = Math.min(minBellScaleX, bell.xScale);
            maxBellScaleX = Math.max(maxBellScaleX, bell.xScale);

            ModelPart tip0 = model.getTendrilTip(0);
            minTendrilTipZ = Math.min(minTendrilTipZ, tip0.zRot);
            maxTendrilTipZ = Math.max(maxTendrilTipZ, tip0.zRot);
        }

        assertTrue(maxBellScaleX - minBellScaleX > 0.18F, "Expected rhythmic pulsing bell contraction");
        assertTrue(maxTendrilTipZ - minTendrilTipZ > 0.85F, "Expected undulating 6 trailing tendrils");

        // Adversarial NaN / Infinity defense
        state.ageInTicks = Float.NaN;
        state.pulseIntensity = Float.POSITIVE_INFINITY;
        state.stingProgress = Float.NaN;
        state.driftSpeed = Float.NEGATIVE_INFINITY;
        state.tiltX = Float.NaN;
        state.tiltZ = Float.POSITIVE_INFINITY;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "jellyfish NaN defense");
    }

    @Test
    void phantomCombJellyModelBakesAndAnimatesEightMetachronalRainbowCiliaRibs() {
        assertEquals(
                PelagicAquaIdsV3.id(PelagicAquaIdsV3.PHANTOM_COMB_JELLY),
                PhantomCombJellyV3Model.LAYER_LOCATION.model()
        );
        assertEquals(8, PhantomCombJellyV3Model.COMB_RIB_COUNT);

        LayerDefinition def = PhantomCombJellyV3Model.createBodyLayer();
        ModelPart root = def.bakeRoot();
        PhantomCombJellyV3Model model = new PhantomCombJellyV3Model(root);
        assertEquals(17, model.articulatedParts().size());

        PhantomCombJellyV3RenderState state = new PhantomCombJellyV3RenderState();
        float minRibScale = Float.POSITIVE_INFINITY;
        float maxRibScale = Float.NEGATIVE_INFINITY;
        boolean observedPhaseOffset = false;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.inLiquid = tick < 165;
            state.startled = (tick >= 60 && tick < 110);
            state.driftSpeed = state.startled ? 1.1F : 0.45F;
            state.tiltX = 0.08F;
            state.tiltZ = -0.06F;
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "comb tick=" + tick);

            ModelPart rib0 = model.getCombRib(0);
            ModelPart rib2 = model.getCombRib(2);
            minRibScale = Math.min(minRibScale, rib0.xScale);
            maxRibScale = Math.max(maxRibScale, rib0.xScale);
            if (Math.abs(rib0.zRot - rib2.zRot) > 0.08F) {
                observedPhaseOffset = true;
            }
        }

        assertTrue(maxRibScale - minRibScale > 0.14F, "Expected animated comb-cilia shimmer wave");
        assertTrue(observedPhaseOffset, "Expected sequential metachronal phase offset across 8 comb ribs");

        // Adversarial NaN / Infinity defense
        state.ageInTicks = Float.NaN;
        state.driftSpeed = Float.POSITIVE_INFINITY;
        state.tiltX = Float.NaN;
        state.tiltZ = Float.NEGATIVE_INFINITY;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "comb NaN defense");
    }

    @Test
    void entityContractsDualFluidWaterAnimalSideSafetyAudioAndZeroGcPass()
            throws ReflectiveOperationException, IOException {
        // 1. All 3 species extend MC 26.4 WaterAnimal and match exact HP/audio specs
        assertTrue(WaterAnimal.class.isAssignableFrom(LuminousMantaRayV3Entity.class));
        assertTrue(WaterAnimal.class.isAssignableFrom(NeonJellyfishDrifterV3Entity.class));
        assertTrue(WaterAnimal.class.isAssignableFrom(PhantomCombJellyV3Entity.class));

        assertEquals(24.0, LuminousMantaRayV3Entity.MAX_HEALTH);
        assertEquals(14.0, NeonJellyfishDrifterV3Entity.MAX_HEALTH);
        assertEquals(10.0, PhantomCombJellyV3Entity.MAX_HEALTH);

        assertTrue(LuminousMantaRayV3Entity.AMBIENT_INTERVAL_TICKS >= 260);
        assertTrue(NeonJellyfishDrifterV3Entity.AMBIENT_INTERVAL_TICKS >= 260);
        assertTrue(PhantomCombJellyV3Entity.AMBIENT_INTERVAL_TICKS >= 260);

        assertTrue(LuminousMantaRayV3Entity.SOUND_VOLUME <= 0.65F);
        assertTrue(NeonJellyfishDrifterV3Entity.SOUND_VOLUME <= 0.65F);
        assertTrue(PhantomCombJellyV3Entity.SOUND_VOLUME <= 0.65F);

        for (Class<?> entityCls : List.of(
                LuminousMantaRayV3Entity.class,
                NeonJellyfishDrifterV3Entity.class,
                PhantomCombJellyV3Entity.class)) {
            Method createAttrs = entityCls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

            Constructor<?> ctor = entityCls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()));
        }

        for (Class<?> rendererCls : List.of(
                LuminousMantaRayV3Renderer.class,
                NeonJellyfishDrifterV3Renderer.class,
                PhantomCombJellyV3Renderer.class)) {
            Constructor<?> ctor = rendererCls.getConstructor(EntityRendererProvider.Context.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()));
        }

        // 2. Registry contracts (verified via reflection & source, plus live DeferredRegister counts under FML)
        Method regMethod = ModAquaPelagicMobsV3.class.getMethod("register", IEventBus.class);
        assertTrue(Modifier.isPublic(regMethod.getModifiers()) && Modifier.isStatic(regMethod.getModifiers()));
        Method attrMethod = ModAquaPelagicMobsV3.class.getMethod("registerAttributes", EntityAttributeCreationEvent.class);
        assertTrue(Modifier.isPublic(attrMethod.getModifiers()) && Modifier.isStatic(attrMethod.getModifiers()));
        Method spawnMethod = ModAquaPelagicMobsV3.class.getMethod("registerSpawnPlacements", RegisterSpawnPlacementsEvent.class);
        assertTrue(Modifier.isPublic(spawnMethod.getModifiers()) && Modifier.isStatic(spawnMethod.getModifiers()));

        Method clientInitMethod = ModAquaPelagicMobsV3Client.class.getMethod("initClient", IEventBus.class);
        assertTrue(Modifier.isPublic(clientInitMethod.getModifiers()) && Modifier.isStatic(clientInitMethod.getModifiers()));

        if (FMLLoader.getCurrentOrNull() != null) {
            assertEquals(3, ModAquaPelagicMobsV3.ENTITY_TYPES.getEntries().size());
            assertEquals(5, ModAquaPelagicMobsV3.ITEMS.getEntries().size());
        }

        String clientRegSrc = readNoBom(javaPkgRoot.resolve("client/ModAquaPelagicMobsV3Client.java"));
        assertTrue(clientRegSrc.contains("AtomicBoolean REGISTERED"),
                "ModAquaPelagicMobsV3Client must guard idempotent initClient via AtomicBoolean");
        assertTrue(clientRegSrc.contains("LuminousMantaRayV3Renderer::new"));
        assertTrue(clientRegSrc.contains("NeonJellyfishDrifterV3Renderer::new"));
        assertTrue(clientRegSrc.contains("PhantomCombJellyV3Renderer::new"));
        assertTrue(clientRegSrc.contains("LuminousMantaRayV3Model.LAYER_LOCATION"));
        assertTrue(clientRegSrc.contains("NeonJellyfishDrifterV3Model.LAYER_LOCATION"));
        assertTrue(clientRegSrc.contains("PhantomCombJellyV3Model.LAYER_LOCATION"));

        // 3. Dual-fluid swimmability rejects null and enforces strict water + liquid latex/goo (no lava/molten)
        assertFalse(PelagicAquaIdsV3.isSwimmableFluid(null));
        Method spawnRuleMethod = PelagicAquaSwimmerBase.class.getMethod(
                "checkPelagicFluidSpawnRules",
                EntityType.class,
                net.minecraft.world.level.ServerLevelAccessor.class,
                net.minecraft.world.entity.EntitySpawnReason.class,
                net.minecraft.core.BlockPos.class,
                net.minecraft.util.RandomSource.class
        );
        assertTrue(Modifier.isPublic(spawnRuleMethod.getModifiers()) && Modifier.isStatic(spawnRuleMethod.getModifiers()));
        if (FMLLoader.getCurrentOrNull() != null) {
            assertFalse(PelagicAquaSwimmerBase.checkPelagicFluidSpawnRules(null, null, null, null, null));
        }

        String idsSrc = readNoBom(javaPkgRoot.resolve("PelagicAquaIdsV3.java"));
        assertTrue(idsSrc.contains("FluidTags.LAVA"), "Must exclude lava");
        assertTrue(idsSrc.contains("ModMoltenFluidV3.isMoltenLatexFluid"), "Must exclude superheated molten latex");
        assertTrue(idsSrc.contains("FluidTags.WATER"), "Must support vanilla water");
        assertTrue(idsSrc.contains("ModFluidsV2.isAnyV2Fluid"), "Must support v2 liquid latex & goo");
        assertTrue(idsSrc.contains("FluidRegistry.isLatexFluid"), "Must support v1/#c:latex fluid");
        assertFalse(idsSrc.contains("|| !fs.isEmpty()"), "Must never tautologically accept foreign fluids");

        // 4. Dual-fluid respiration & LatexSoundThrottle & zero-GC & dedicated-server side safety
        String baseSrc = readNoBom(javaPkgRoot.resolve("PelagicAquaSwimmerBase.java"));
        assertTrue(baseSrc.contains("protected void handleAirSupply("));
        assertTrue(baseSrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"));

        for (String commonFile : List.of(
                "PelagicAquaIdsV3.java",
                "PelagicAquaSwimmerBase.java",
                "LuminousMantaRayV3Entity.java",
                "NeonJellyfishDrifterV3Entity.java",
                "PhantomCombJellyV3Entity.java",
                "ModAquaPelagicMobsV3.java")) {
            String src = readNoBom(javaPkgRoot.resolve(commonFile));
            assertFalse(src.contains("net.minecraft.client."), commonFile + " must have zero client imports");
            assertFalse(src.contains("com.mojang.blaze3d."), commonFile + " must have zero Blaze3D imports");
            assertFalse(src.contains("import com.latexcraft.v3.mob.aqua.pelagic.client."),
                    commonFile + " must not import client subpackage");
            assertFalse(src.contains("new Vec3("), commonFile + " must not allocate Vec3 in hot paths");
            assertFalse(src.contains(".subtract("), commonFile + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    commonFile + " must reuse MutableBlockPos");
        }

        for (String rendererFile : List.of(
                "LuminousMantaRayV3Renderer.java",
                "NeonJellyfishDrifterV3Renderer.java",
                "PhantomCombJellyV3Renderer.java")) {
            String src = readNoBom(javaPkgRoot.resolve("client").resolve(rendererFile));
            assertTrue(src.contains("private static final RenderType EMISSIVE_RENDER_TYPE"),
                    rendererFile + " must cache RenderTypes.eyes(...) instead of allocating per frame");
        }
    }

    @Test
    void allTexturesHaveZeroTransparentRgbLeaksAndBlissSafeEmissives() throws IOException {
        Map<String, int[]> entityTextures = Map.of(
                "entity/v3/v3_luminous_manta_ray.png", new int[]{128, 64, 0},
                "entity/v3/v3_luminous_manta_ray_emissive.png", new int[]{128, 64, 1},
                "entity/v3/v3_neon_jellyfish_drifter.png", new int[]{64, 64, 0},
                "entity/v3/v3_neon_jellyfish_drifter_emissive.png", new int[]{64, 64, 1},
                "entity/v3/v3_phantom_comb_jelly.png", new int[]{64, 64, 0},
                "entity/v3/v3_phantom_comb_jelly_emissive.png", new int[]{64, 64, 1},
                "item/v3_luminous_manta_membrane.png", new int[]{16, 16, 0},
                "item/v3_phantom_comb_resin_droplet.png", new int[]{16, 16, 0}
        );

        for (Map.Entry<String, int[]> entry : entityTextures.entrySet()) {
            Path tex = assetsRoot.resolve("textures/" + entry.getKey());
            assertTrue(Files.isRegularFile(tex), "Missing texture: " + tex);
            BufferedImage img = ImageIO.read(tex.toFile());
            assertNotNull(img, "Unreadable PNG: " + tex);
            int expW = entry.getValue()[0];
            int expH = entry.getValue()[1];
            boolean isEmissive = entry.getValue()[2] == 1;
            assertEquals(expW, img.getWidth(), "Width mismatch for " + entry.getKey());
            assertEquals(expH, img.getHeight(), "Height mismatch for " + entry.getKey());

            int lit = 0;
            int leaks = 0;
            int maxRgb = 0;
            double maxLum = 0.0;
            for (int y = 0; y < expH; y++) {
                for (int x = 0; x < expW; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    if (a == 0) {
                        if ((argb & 0x00FFFFFF) != 0) {
                            leaks++;
                        }
                    } else {
                        lit++;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                        maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                    }
                }
            }
            assertEquals(0, leaks, "Transparent RGB leaks in " + entry.getKey());
            assertTrue(lit >= 40, "Texture too sparse/empty: " + entry.getKey());
            if (isEmissive) {
                assertTrue(maxRgb <= 232, "Emissive exceeds Bliss maxRGB<=232: " + entry.getKey() + " -> " + maxRgb);
                assertTrue(maxLum <= 210.0, "Emissive exceeds Bliss maxLum<=210: " + entry.getKey() + " -> " + maxLum);
            }
        }
    }

    @Test
    void spawnEggsLootTablesRecipesBiomeModifiersAndFragmentPassStrictMc264Checks() throws IOException {
        // 1. Spawn eggs & bespoke drop item definitions + item models
        for (String itemId : List.of(
                PelagicAquaIdsV3.LUMINOUS_MANTA_RAY_SPAWN_EGG,
                PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER_SPAWN_EGG,
                PelagicAquaIdsV3.PHANTOM_COMB_JELLY_SPAWN_EGG,
                PelagicAquaIdsV3.LUMINOUS_MANTA_MEMBRANE,
                PelagicAquaIdsV3.PHANTOM_COMB_RESIN_DROPLET)) {
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            assertTrue(itemDef.has("model"), "Missing model in items/" + itemId + ".json");
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            for (Map.Entry<String, JsonElement> te : itemModel.getAsJsonObject("textures").entrySet()) {
                String ref = te.getValue().getAsString();
                assertTrue(ref.startsWith("latexcraft:"));
                Path png = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                assertTrue(Files.isRegularFile(png), "Broken texture ref " + ref + " in " + itemId);
            }
        }

        // 2. MC 26.4 strict loot tables (singular modifier/condition, random_sequence, valid drops)
        for (String entityId : PelagicAquaIdsV3.ALL_ENTITY_IDS) {
            Path lootPath = dataRoot.resolve("loot_table/entities/" + entityId + ".json");
            String raw = readNoBom(lootPath);
            assertFalse(raw.contains("\"functions\""), "Legacy 'functions' forbidden in " + entityId);
            assertFalse(raw.contains("\"conditions\""), "Legacy 'conditions' forbidden in " + entityId);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + entityId, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, "Expected >= 3 loot pools for " + entityId);
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String dropId = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(dropId.startsWith("latexcraft:"));
                    String stem = dropId.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Unknown loot item " + dropId + " in " + entityId);
                }
            }
        }

        // 3. Survival recipes for bespoke pelagic drops
        for (String recipeName : List.of(
                "v3_luminous_manta_membrane_to_sheet.json",
                "v3_phantom_comb_resin_droplet_to_resin.json")) {
            JsonObject recipe = parseJsonNoBom(dataRoot.resolve("recipe/" + recipeName));
            assertTrue(recipe.has("result"), "Missing result in " + recipeName);
        }

        // 4. NeoForge 26.4 biome modifiers spawning cleanly in #latexcraft:is_aquatic_latex (all 10 v3_aqua_* biomes)
        JsonObject spawnsMod = parseJsonNoBom(dataRoot.resolve("neoforge/biome_modifier/v3_aqua_pelagic_spawns.json"));
        assertEquals("neoforge:add_spawns", spawnsMod.get("type").getAsString());
        assertEquals("#latexcraft:is_aquatic_latex", spawnsMod.get("biomes").getAsString());
        JsonArray spawners = spawnsMod.getAsJsonArray("spawners");
        assertEquals(3, spawners.size());
        Set<String> spawnedTypes = new HashSet<>();
        for (JsonElement el : spawners) {
            JsonObject sp = el.getAsJsonObject();
            String type = sp.get("type").getAsString();
            spawnedTypes.add(type);
            assertTrue(sp.get("weight").getAsInt() > 0, "Weight must be positive for " + type);
            JsonObject count = sp.getAsJsonObject("count");
            assertEquals("minecraft:uniform", count.get("type").getAsString());
            int min = count.get("min_inclusive").getAsInt();
            int max = count.get("max_inclusive").getAsInt();
            assertTrue(min >= 1 && max >= min, "Invalid spawn count bounds for " + type);
        }
        assertEquals(
                Set.of(
                        "latexcraft:v3_luminous_manta_ray",
                        "latexcraft:v3_neon_jellyfish_drifter",
                        "latexcraft:v3_phantom_comb_jelly"),
                spawnedTypes
        );

        JsonObject costMod = parseJsonNoBom(dataRoot.resolve("neoforge/biome_modifier/v3_luminous_manta_spawn_costs.json"));
        assertEquals("neoforge:add_spawn_costs", costMod.get("type").getAsString());
        assertEquals("#latexcraft:is_aquatic_latex", costMod.get("biomes").getAsString());
        JsonObject sc = costMod.getAsJsonObject("spawn_cost");
        assertTrue(sc.get("energy_budget").getAsDouble() > 0.0);
        assertTrue(sc.get("charge").getAsDouble() > 0.0);

        // 5. Fragment lc2_aqua_manta_jelly.json schema, EN/IT parity, Italian 'Lattice', zero en==it
        JsonObject frag = parseJsonNoBom(moduleRoot.resolve("tools/v3_fragments/lc2_aqua_manta_jelly.json"));
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-aqua-manta-jelly", frag.get("worker").getAsString());
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "EN/IT lang key parity failed");
        assertTrue(langEn.size() >= 8);
        boolean sawLattice = false;
        for (String key : langEn.keySet()) {
            String enVal = langEn.get(key).getAsString();
            String itVal = langIt.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank(), "Blank translation for " + key);
            assertNotEquals(enVal, itVal, "Untranslated en==it entry for " + key);
            assertFalse(itVal.toLowerCase(java.util.Locale.ROOT).contains("latex"),
                    "Italian localization must use 'Lattice' instead of 'Latex': " + key + " -> " + itVal);
            if (itVal.contains("Lattice")) {
                sawLattice = true;
            }
        }
        assertTrue(sawLattice, "Expected Italian localization to use 'Lattice'");

        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains("entity_types/"), "Forbidden legacy plural tag folder: " + tagKey);
        }
    }

    private static void assertAllPartsFinite(ModelPart root, String ctx) {
        for (ModelPart p : root.getAllParts()) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z), ctx + ": non-finite pos");
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot),
                    ctx + ": non-finite rot");
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale),
                    ctx + ": non-finite scale");
        }
    }

    private static String readNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readNoBom(path)).getAsJsonObject();
    }
}
