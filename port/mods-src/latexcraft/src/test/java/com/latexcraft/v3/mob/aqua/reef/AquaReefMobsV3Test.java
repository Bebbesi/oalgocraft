package com.latexcraft.v3.mob.aqua.reef;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v3.ore.minerals.ModNewMineralsV3;
import com.latexcraft.v3.mob.aqua.reef.client.CrystalReefSeahorseEmissiveLayer;
import com.latexcraft.v3.mob.aqua.reef.client.CrystalReefSeahorseModel;
import com.latexcraft.v3.mob.aqua.reef.client.CrystalReefSeahorseRenderState;
import com.latexcraft.v3.mob.aqua.reef.client.CrystalReefSeahorseRenderer;
import com.latexcraft.v3.mob.aqua.reef.client.GlowingSeaDragonEmissiveLayer;
import com.latexcraft.v3.mob.aqua.reef.client.GlowingSeaDragonModel;
import com.latexcraft.v3.mob.aqua.reef.client.GlowingSeaDragonRenderState;
import com.latexcraft.v3.mob.aqua.reef.client.GlowingSeaDragonRenderer;
import com.latexcraft.v3.mob.aqua.reef.client.PhosphorNautilusEmissiveLayer;
import com.latexcraft.v3.mob.aqua.reef.client.PhosphorNautilusModel;
import com.latexcraft.v3.mob.aqua.reef.client.PhosphorNautilusRenderState;
import com.latexcraft.v3.mob.aqua.reef.client.PhosphorNautilusRenderer;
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
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for the 3 V3 Bioluminescent Reef Aquatic Creatures
 * ({@code lc2-aqua-reef-life}):
 * <ul>
 *   <li>{@code latexcraft:v3_crystal_reef_seahorse} (peaceful, 12 HP)</li>
 *   <li>{@code latexcraft:v3_phosphor_nautilus} (neutral, 20 HP)</li>
 *   <li>{@code latexcraft:v3_glowing_sea_dragon} (neutral, 28 HP)</li>
 * </ul>
 */
class AquaReefMobsV3Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );
    private static final Pattern PLAYSOUND_VOL_PATTERN =
            Pattern.compile("playSound\\s*\\([^;]*?,\\s*(\\d+\\.\\d+)[fF]");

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
                assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
                dataRoot = projectRoot.resolve("src/main/resources/data/latexcraft");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root containing build.gradle");
        ModAquaReefMobsV3.init();
    }

    @Test
    void registryCompletenessAttributesAndPureJavaFluidMathHold() throws Exception {
        assertEquals(List.of(
                "v3_crystal_reef_seahorse",
                "v3_phosphor_nautilus",
                "v3_glowing_sea_dragon"
        ), ModAquaReefMobsV3.REGISTERED_ENTITY_IDS);

        assertEquals(3, ModAquaReefMobsV3.ENTITY_TYPES.getEntries().size());
        assertEquals(6, ModAquaReefMobsV3.ITEMS.getEntries().size());

        Set<String> entityPaths = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModAquaReefMobsV3.ENTITY_TYPES.getEntries()) {
            assertEquals(ModIds.MOD_ID, h.getId().getNamespace());
            assertTrue(ModIds.isValidPath(h.getId().getPath()));
            assertTrue(entityPaths.add(h.getId().getPath()));
            assertFalse(ModIdsV2.ALL_V2_CANONICAL_IDS.contains(h.getId().getPath()));
        }
        assertEquals(Set.copyOf(ModAquaReefMobsV3.REGISTERED_ENTITY_IDS), entityPaths);

        Set<String> itemPaths = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModAquaReefMobsV3.ITEMS.getEntries()) {
            assertEquals(ModIds.MOD_ID, h.getId().getNamespace());
            assertTrue(ModIds.isValidPath(h.getId().getPath()));
            assertTrue(itemPaths.add(h.getId().getPath()));
            assertFalse(ModIds.ALL_CANONICAL_IDS.contains(h.getId().getPath()));
            assertFalse(ModIdsV2.ALL_V2_CANONICAL_IDS.contains(h.getId().getPath()));
        }
        assertEquals(Set.copyOf(ModAquaReefMobsV3.ALL_ITEM_IDS), itemPaths);

        // Verify exact HP, armor, neutral damage & standard public constructors
        AttributeSupplier seahorseAttrs = CrystalReefSeahorseEntity.createAttributes().build();
        assertEquals(12.0, seahorseAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0e-6);

        AttributeSupplier nautilusAttrs = PhosphorNautilusEntity.createAttributes().build();
        assertEquals(20.0, nautilusAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0e-6);
        assertEquals(8.0, nautilusAttrs.getBaseValue(Attributes.ARMOR), 1.0e-6);
        assertEquals(4.5, nautilusAttrs.getBaseValue(Attributes.ATTACK_DAMAGE), 1.0e-6);

        AttributeSupplier dragonAttrs = GlowingSeaDragonEntity.createAttributes().build();
        assertEquals(28.0, dragonAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0e-6);
        assertEquals(6.0, dragonAttrs.getBaseValue(Attributes.ATTACK_DAMAGE), 1.0e-6);

        for (Class<?> cls : List.of(
                CrystalReefSeahorseEntity.class,
                PhosphorNautilusEntity.class,
                GlowingSeaDragonEntity.class
        )) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " constructor must be public");
            Method createAttrs = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        }

        // Pure-Java steering, schooling, pitch & null-safety invariants
        assertFalse(AquaReefFluidHelper.isSwimmableFluid((net.minecraft.world.level.material.FluidState) null));
        assertFalse(AquaReefFluidHelper.isSwimmableFluid((net.minecraft.world.level.material.Fluid) null));
        assertEquals(0.0, AquaReefFluidHelper.computeSchoolingPullWeight(1.5, 2.2, 9.5), 1.0e-6);
        assertEquals(1.0, AquaReefFluidHelper.computeSchoolingPullWeight(12.0, 2.2, 9.5), 1.0e-6);
        assertTrue(AquaReefFluidHelper.computeSchoolingPullWeight(5.85, 2.2, 9.5) > 0.45);
        assertEquals(0.0F, AquaReefFluidHelper.computeVerticalPitch(Double.NaN, 0.45F), 1.0e-6F);
        assertEquals(0.45F, AquaReefFluidHelper.computeVerticalPitch(-10.0, 0.45F), 1.0e-6F);
        assertEquals(0.5F, AquaReefFluidHelper.quantizeUnit(0.52F, 4), 1.0e-6F);
        assertEquals(12.0F, AquaReefFluidHelper.stepYawTowards(0.0F, 90.0F, 12.0F), 1.0e-6F);
    }

    @Test
    void crystalReefSeahorseModelBakesCleanlyAndAnimates200TicksWithNanResilience() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "v3_crystal_reef_seahorse"),
                CrystalReefSeahorseModel.LAYER_LOCATION.model());
        assertEquals("main", CrystalReefSeahorseModel.LAYER_LOCATION.layer());
        assertEquals("textures/entity/v3/v3_crystal_reef_seahorse.png", CrystalReefSeahorseRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_crystal_reef_seahorse_emissive.png",
                CrystalReefSeahorseEmissiveLayer.EMISSIVE_TEXTURE.getPath());

        ModelPart root = CrystalReefSeahorseModel.createBodyLayer().bakeRoot();
        CrystalReefSeahorseModel model = new CrystalReefSeahorseModel(root);
        ModelPart body = root.getChild("body");
        assertNotNull(body.getChild("dorsal_crest"));
        assertNotNull(body.getChild("leaf_frond_dorsal"));
        assertNotNull(body.getChild("leaf_frond_belly"));
        assertNotNull(body.getChild("pectoral_fin_right"));
        assertNotNull(body.getChild("pectoral_fin_left"));
        ModelPart head = body.getChild("neck").getChild("head");
        assertNotNull(head.getChild("cheek_frond_right"));
        assertNotNull(head.getChild("cheek_frond_left"));
        assertNotNull(body.getChild("tail_1").getChild("tail_2").getChild("tail_3").getChild("tail_4"));

        int cubes = countCubes(root);
        assertTrue(cubes >= 20, "Expected sculpted crystalline seahorse (>=20 cubes), got " + cubes);

        CrystalReefSeahorseRenderState st = new CrystalReefSeahorseRenderState();
        float minFinZ = Float.POSITIVE_INFINITY;
        float maxFinZ = Float.NEGATIVE_INFINITY;
        for (int tick = 0; tick <= 200; tick++) {
            st.ageInTicks = tick + 0.25F;
            st.inLiquid = (tick % 60) < 48;
            st.swimSpeed = 0.35F + (tick % 8) * 0.1F;
            st.verticalPitch = (float) Math.sin(tick * 0.1) * 0.3F;
            st.crestGlow = (tick >= 50 && tick <= 80) ? 1.0F : 0.25F;
            st.yRot = (float) Math.sin(tick * 0.08) * 30.0F;
            st.xRot = (float) Math.cos(tick * 0.07) * 18.0F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite(root, "seahorse tick=" + tick);
            if (tick < 180) {
                minFinZ = Math.min(minFinZ, model.getPectoralFinRight().zRot);
                maxFinZ = Math.max(maxFinZ, model.getPectoralFinRight().zRot);
                assertEquals(-model.getPectoralFinRight().zRot, model.getPectoralFinLeft().zRot, 1.0e-4F);
            }
        }
        assertTrue(maxFinZ - minFinZ > 0.5F, "Expected fluttering pectoral fin motion > 0.5 rad");

        st.ageInTicks = Float.NaN;
        st.swimSpeed = Float.POSITIVE_INFINITY;
        st.verticalPitch = Float.NEGATIVE_INFINITY;
        st.crestGlow = Float.NaN;
        st.yRot = Float.NaN;
        st.xRot = Float.POSITIVE_INFINITY;
        st.deathTime = Float.NaN;
        model.setupAnim(st);
        assertAllPartsFinite(root, "seahorse NaN");
    }

    @Test
    void phosphorNautilusModelBakesWithEightTwoSegmentTentaclesAndAnimates200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "v3_phosphor_nautilus"),
                PhosphorNautilusModel.LAYER_LOCATION.model());
        assertEquals("textures/entity/v3/v3_phosphor_nautilus.png", PhosphorNautilusRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_phosphor_nautilus_emissive.png",
                PhosphorNautilusEmissiveLayer.EMISSIVE_TEXTURE.getPath());

        ModelPart root = PhosphorNautilusModel.createBodyLayer().bakeRoot();
        PhosphorNautilusModel model = new PhosphorNautilusModel(root);
        ModelPart headHood = root.getChild("body").getChild("head_hood");
        assertNotNull(headHood.getChild("siphon"));
        for (int i = 0; i < PhosphorNautilusModel.TENTACLE_COUNT; i++) {
            assertNotNull(headHood.getChild("tentacle_" + i).getChild("tip_" + i));
        }

        int cubes = countCubes(root);
        assertTrue(cubes >= 26, "Expected armored spiral-shell nautilus (>=26 cubes), got " + cubes);

        PhosphorNautilusRenderState st = new PhosphorNautilusRenderState();
        boolean sawInterTentaclePhaseDiff = false;
        for (int tick = 0; tick <= 200; tick++) {
            st.ageInTicks = tick + 0.5F;
            st.inLiquid = true;
            st.provoked = (tick >= 60 && tick <= 120);
            st.jetPulse = (tick % 32 < 10) ? (float) Math.sin((tick % 32) / 10.0 * Math.PI) : 0.0F;
            st.verticalPitch = (float) Math.sin(tick * 0.09) * 0.25F;
            st.strikeProgress = (tick >= 80 && tick <= 92) ? ((tick - 80) / 12.0F) : 0.0F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite(root, "nautilus tick=" + tick);
            if (tick < 180 && Math.abs(model.getTentacleTip(0).xRot - model.getTentacleTip(2).xRot) > 0.18F) {
                sawInterTentaclePhaseDiff = true;
            }
        }
        assertTrue(sawInterTentaclePhaseDiff, "Expected phase-staggered tentacle curl wave");

        st.ageInTicks = Float.NaN;
        st.jetPulse = Float.POSITIVE_INFINITY;
        st.verticalPitch = Float.NEGATIVE_INFINITY;
        st.strikeProgress = Float.NaN;
        st.deathTime = Float.NaN;
        model.setupAnim(st);
        assertAllPartsFinite(root, "nautilus NaN");
    }

    @Test
    void glowingSeaDragonModelBakesWithFiveSegmentRibbonTailAndSweepingLeafyWingsAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "v3_glowing_sea_dragon"),
                GlowingSeaDragonModel.LAYER_LOCATION.model());
        assertEquals("textures/entity/v3/v3_glowing_sea_dragon.png", GlowingSeaDragonRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/v3_glowing_sea_dragon_emissive.png",
                GlowingSeaDragonEmissiveLayer.EMISSIVE_TEXTURE.getPath());

        ModelPart root = GlowingSeaDragonModel.createBodyLayer().bakeRoot();
        GlowingSeaDragonModel model = new GlowingSeaDragonModel(root);
        ModelPart body = root.getChild("body");
        assertNotNull(body.getChild("dorsal_sail_front"));
        assertNotNull(body.getChild("dorsal_sail_rear"));
        assertNotNull(body.getChild("wing_fin_right").getChild("wing_fin_right_tip"));
        assertNotNull(body.getChild("wing_fin_left").getChild("wing_fin_left_tip"));
        assertNotNull(body.getChild("pelvic_fin_right"));
        assertNotNull(body.getChild("pelvic_fin_left"));
        ModelPart neck = body.getChild("neck");
        assertNotNull(neck.getChild("collar_frond_right"));
        assertNotNull(neck.getChild("collar_frond_left"));
        ModelPart head = neck.getChild("head");
        assertNotNull(head.getChild("horn_right"));
        assertNotNull(head.getChild("horn_left"));
        assertNotNull(head.getChild("head_crest"));
        assertNotNull(body.getChild("tail_1").getChild("tail_2").getChild("tail_3").getChild("tail_4").getChild("tail_5"));

        int cubes = countCubes(root);
        assertTrue(cubes >= 28, "Expected ornate miniature sea dragon (>=28 cubes), got " + cubes);

        GlowingSeaDragonRenderState st = new GlowingSeaDragonRenderState();
        boolean sawTailWaveLag = false;
        for (int tick = 0; tick <= 200; tick++) {
            st.ageInTicks = tick + 0.35F;
            st.inLiquid = true;
            st.swimSpeed = 0.40F + (tick % 10) * 0.1F;
            st.verticalPitch = (float) Math.sin(tick * 0.08) * 0.35F;
            st.finFlare = (tick >= 70 && tick <= 110) ? 1.0F : 0.20F;
            st.lashProgress = (tick >= 90 && tick <= 104) ? ((tick - 90) / 14.0F) : 0.0F;
            st.yRot = (float) Math.sin(tick * 0.09) * 36.0F;
            st.xRot = (float) Math.cos(tick * 0.07) * 20.0F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite(root, "sea_dragon tick=" + tick);
            if (tick < 180) {
                assertEquals(-model.getWingFinRight().zRot, model.getWingFinLeft().zRot, 1.0e-4F);
                assertEquals(-model.getWingFinRightTip().zRot, model.getWingFinLeftTip().zRot, 1.0e-4F);
                if (Math.abs(model.getTail1().yRot - model.getTail5().yRot) > 0.22F) {
                    sawTailWaveLag = true;
                }
            }
        }
        assertTrue(sawTailWaveLag, "Expected travelling sinusoidal wave across 5-segment sea-dragon ribbon tail");

        st.ageInTicks = Float.NaN;
        st.swimSpeed = Float.POSITIVE_INFINITY;
        st.verticalPitch = Float.NEGATIVE_INFINITY;
        st.finFlare = Float.NaN;
        st.lashProgress = Float.POSITIVE_INFINITY;
        st.deathTime = Float.NaN;
        model.setupAnim(st);
        assertAllPartsFinite(root, "sea_dragon NaN");
    }

    @Test
    void dedicatedServerSafetyAudioThrottleAndZeroGcContractsHold() throws IOException {
        Path pkgDir = projectRoot.resolve("src/main/java/com/latexcraft/v3/mob/aqua/reef");
        for (String commonFile : List.of(
                "AquaReefFluidHelper.java",
                "ModAquaReefMobsV3.java",
                "CrystalReefSeahorseEntity.java",
                "PhosphorNautilusEntity.java",
                "GlowingSeaDragonEntity.java"
        )) {
            String src = Files.readString(pkgDir.resolve(commonFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), commonFile + " leaked client import");
            assertFalse(src.contains("com.mojang.blaze3d."), commonFile + " leaked blaze3d import");
            assertFalse(src.contains(".mob.aqua.reef.client."), commonFile + " referenced client subpackage");
            assertFalse(src.contains("SoundEvents."), commonFile + " used vanilla SoundEvents placeholder");
        }

        // Verify LatexSoundThrottle, ambientInterval >= 260, vol <= 0.65F, and neutral/peaceful AI contracts
        for (String entityFile : List.of(
                "CrystalReefSeahorseEntity.java",
                "PhosphorNautilusEntity.java",
                "GlowingSeaDragonEntity.java"
        )) {
            String src = Files.readString(pkgDir.resolve(entityFile), StandardCharsets.UTF_8);
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    entityFile + " missing LatexSoundThrottle ambient spatial slot");
            assertFalse(src.contains("NearestAttackableTargetGoal"),
                    entityFile + " must be peaceful/neutral (no unprovoked NearestAttackableTargetGoal)");
            assertFalse(src.contains("new Vec3("), entityFile + " must not allocate Vec3");

            Matcher itvM = Pattern.compile("AMBIENT_SOUND_INTERVAL_TICKS\\s*=\\s*(\\d+)").matcher(src);
            assertTrue(itvM.find(), entityFile + " missing AMBIENT_SOUND_INTERVAL_TICKS");
            assertTrue(Integer.parseInt(itvM.group(1)) >= 260,
                    entityFile + " ambient interval must be >= 260");

            Matcher volM = Pattern.compile("SOUND_VOLUME\\s*=\\s*(\\d+\\.\\d+)[fF]").matcher(src);
            assertTrue(volM.find(), entityFile + " missing SOUND_VOLUME");
            assertTrue(Float.parseFloat(volM.group(1)) <= 0.65F,
                    entityFile + " getSoundVolume must be <= 0.65F");

            Matcher psM = PLAYSOUND_VOL_PATTERN.matcher(src);
            while (psM.find()) {
                assertTrue(Float.parseFloat(psM.group(1)) <= 0.65F,
                        entityFile + " playSound volume > 0.65F: " + psM.group(1));
            }
        }

        // Verify zero per-frame allocations in setupAnim and cached RenderType in emissive layers
        Path clientDir = pkgDir.resolve("client");
        for (String modelFile : List.of(
                "CrystalReefSeahorseModel.java",
                "PhosphorNautilusModel.java",
                "GlowingSeaDragonModel.java"
        )) {
            String src = Files.readString(clientDir.resolve(modelFile), StandardCharsets.UTF_8);
            int idx = src.indexOf("public void setupAnim(");
            assertTrue(idx >= 0, modelFile + " missing setupAnim");
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(src.substring(idx)).find(),
                    modelFile + ".setupAnim must have zero per-frame heap allocations");
        }
        for (String layerFile : List.of(
                "CrystalReefSeahorseEmissiveLayer.java",
                "PhosphorNautilusEmissiveLayer.java",
                "GlowingSeaDragonEmissiveLayer.java"
        )) {
            String src = Files.readString(clientDir.resolve(layerFile), StandardCharsets.UTF_8);
            int rtIdx = src.indexOf("public RenderType renderType()");
            assertTrue(rtIdx >= 0, layerFile + " missing renderType()");
            String body = src.substring(rtIdx, src.indexOf('}', rtIdx) + 1);
            assertFalse(body.contains("RenderTypes.eyes("),
                    layerFile + " must cache RenderType statically");
        }
    }

    @Test
    void texturesEmissivesIconsModelsLootTablesSpawnsRecipesAndFragmentPassStrictChecks() throws IOException {
        Map<String, Integer> entityDims = Map.of(
                "v3_crystal_reef_seahorse", 64,
                "v3_phosphor_nautilus", 64,
                "v3_glowing_sea_dragon", 128
        );

        // 1. Entity diffuse + Bliss-safe emissives (zero transparent RGB leaks)
        for (Map.Entry<String, Integer> entry : entityDims.entrySet()) {
            String id = entry.getKey();
            int dim = entry.getValue();
            BufferedImage diff = ImageIO.read(assetsRoot.resolve("textures/entity/v3/" + id + ".png").toFile());
            BufferedImage em = ImageIO.read(assetsRoot.resolve("textures/entity/v3/" + id + "_emissive.png").toFile());
            assertNotNull(diff, "Missing diffuse PNG for " + id);
            assertNotNull(em, "Missing emissive PNG for " + id);
            assertEquals(dim, diff.getWidth());
            assertEquals(dim, diff.getHeight());
            assertEquals(dim, em.getWidth());
            assertEquals(dim, em.getHeight());

            int painted = 0;
            int glowing = 0;
            for (int y = 0; y < dim; y++) {
                for (int x = 0; x < dim; x++) {
                    int dArgb = diff.getRGB(x, y);
                    if (((dArgb >>> 24) & 0xFF) == 0) {
                        assertEquals(0, dArgb & 0x00FFFFFF, id + " diffuse transparent RGB leak");
                    } else {
                        painted++;
                    }
                    int eArgb = em.getRGB(x, y);
                    int ea = (eArgb >>> 24) & 0xFF;
                    int er = (eArgb >>> 16) & 0xFF;
                    int eg = (eArgb >>> 8) & 0xFF;
                    int eb = eArgb & 0xFF;
                    if (ea == 0) {
                        assertEquals(0, er | eg | eb, id + " emissive transparent RGB leak");
                    } else {
                        glowing++;
                        assertTrue(Math.max(er, Math.max(eg, eb)) <= 232, id + " emissive maxRGB > 232");
                        double lum = 0.2126 * er + 0.7152 * eg + 0.0722 * eb;
                        assertTrue(lum <= 210.0, id + " emissive maxLum > 210.0");
                    }
                }
            }
            assertTrue(painted >= 800, id + " diffuse under-painted: " + painted);
            assertTrue(glowing >= 120, id + " emissive too sparse: " + glowing);
        }

        // 2. All 6 client item definitions, item models & 32x32 drop icons
        for (String itemId : ModAquaReefMobsV3.ALL_ITEM_IDS) {
            JsonObject ci = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            assertEquals("latexcraft:item/" + itemId, ci.getAsJsonObject("model").get("model").getAsString());
            JsonObject im = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("minecraft:item/generated", im.get("parent").getAsString());
        }
        for (String dropId : ModAquaReefMobsV3.DROP_ITEM_IDS) {
            BufferedImage icon = ImageIO.read(assetsRoot.resolve("textures/item/" + dropId + ".png").toFile());
            assertNotNull(icon, "Missing drop item PNG: " + dropId);
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            int opaque = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = icon.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) == 0) {
                        assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in " + dropId);
                    } else {
                        opaque++;
                    }
                }
            }
            assertTrue(opaque >= 120, "Drop icon too sparse: " + dropId + " (" + opaque + " px)");
        }

        // 3. MC 26.4 strict loot tables (singular modifier/condition, random_sequence, valid drops)
        Set<String> validItems = new HashSet<>(ModNewMineralsV3.ALL_ITEM_IDS);
        validItems.addAll(ModAquaReefMobsV3.ALL_ITEM_IDS);
        validItems.addAll(ModIds.ALL_CANONICAL_IDS);
        validItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        Map<String, String> expectedPrimaryDrops = Map.of(
                "v3_crystal_reef_seahorse", "latexcraft:v3_crystal_reef_seahorse_silicone_shard",
                "v3_phosphor_nautilus", "latexcraft:v3_phosphor_nautilus_shell",
                "v3_glowing_sea_dragon", "latexcraft:v3_glowing_sea_dragon_amber_droplet"
        );
        for (Map.Entry<String, String> e : expectedPrimaryDrops.entrySet()) {
            String mobId = e.getKey();
            Path ltPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    mobId + " must use MC 26.4 singular modifier/condition");
            assertFalse(raw.contains("latex_tree_seeds"), mobId + " must not drop boss seeds");
            assertTrue(raw.contains(e.getValue()), mobId + " missing primary drop " + e.getValue());

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, mobId + " expected >=3 loot pools");
            for (JsonElement pEl : pools) {
                for (JsonElement entryEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemRef = entryEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemRef.startsWith("latexcraft:"));
                    assertTrue(validItems.contains(itemRef.substring("latexcraft:".length())),
                            "Unknown drop item in " + mobId + ": " + itemRef);
                }
            }
        }

        // 3b. Refining synergy recipes for all 3 reef drops
        for (String recipeName : List.of(
                "v3_crystal_reef_seahorse_silicone_shard_to_refined",
                "v3_phosphor_nautilus_shell_to_crystal",
                "v3_glowing_sea_dragon_amber_droplet_to_gem"
        )) {
            JsonObject rec = parseJsonNoBom(dataRoot.resolve("recipe/" + recipeName + ".json"));
            assertEquals("minecraft:crafting_shapeless", rec.get("type").getAsString());
            String resId = rec.getAsJsonObject("result").get("id").getAsString();
            assertTrue(resId.startsWith("latexcraft:")
                    && validItems.contains(resId.substring("latexcraft:".length())),
                    "Unknown recipe output: " + resId);
            for (JsonElement ing : rec.getAsJsonArray("ingredients")) {
                String ingId = ing.getAsString();
                assertTrue(ingId.startsWith("latexcraft:")
                        && validItems.contains(ingId.substring("latexcraft:".length())),
                        "Unknown recipe ingredient: " + ingId);
            }
        }

        // 4. NeoForge 26.4 biome modifier targeting v3_aqua_* reef/atoll/lagoon biomes
        JsonObject bm = parseJsonNoBom(dataRoot.resolve("neoforge/biome_modifier/v3_aqua_reef_spawns.json"));
        assertEquals("neoforge:add_spawns", bm.get("type").getAsString());
        Set<String> diskBiomes = new HashSet<>();
        try (var stream = Files.list(dataRoot.resolve("worldgen/biome"))) {
            stream.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        diskBiomes.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
        }
        JsonArray biomes = bm.getAsJsonArray("biomes");
        assertTrue(biomes.size() >= 3, "Expected >=3 reef/atoll/lagoon biomes");
        for (JsonElement bEl : biomes) {
            String biomeId = bEl.getAsString();
            assertTrue(biomeId.startsWith("latexcraft:v3_aqua_"), "Unexpected non-aqua biome: " + biomeId);
            assertTrue(diskBiomes.contains(biomeId), "Unknown biome in v3_aqua_reef_spawns.json: " + biomeId);
        }
        Set<String> spawnedTypes = new HashSet<>();
        for (JsonElement sEl : bm.getAsJsonArray("spawners")) {
            JsonObject sp = sEl.getAsJsonObject();
            assertFalse(sp.has("minCount") || sp.has("maxCount"),
                    "MC 26.4 SpawnerData must use 'count' IntProvider instead of legacy minCount/maxCount");
            String type = sp.get("type").getAsString();
            spawnedTypes.add(type);
            assertTrue(sp.get("weight").getAsInt() > 0);
            JsonObject count = sp.getAsJsonObject("count");
            assertEquals("minecraft:uniform", count.get("type").getAsString());
            int lo = count.get("min_inclusive").getAsInt();
            int hi = count.get("max_inclusive").getAsInt();
            assertTrue(lo >= 1 && hi >= lo);
        }
        assertEquals(Set.of(
                "latexcraft:v3_crystal_reef_seahorse",
                "latexcraft:v3_phosphor_nautilus",
                "latexcraft:v3_glowing_sea_dragon"
        ), spawnedTypes);

        // 5. V3 Fragment schema compliance, EN/IT parity, Italian 'Lattice', singular tags
        JsonObject frag = parseJsonNoBom(projectRoot.resolve("tools/v3_fragments/lc2_aqua_reef_life.json"));
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-aqua-reef-life", frag.get("worker").getAsString());
        assertEquals("com.latexcraft.v3.mob.aqua.reef.ModAquaReefMobsV3",
                frag.getAsJsonArray("bootstrap_modules").get(0).getAsJsonObject().get("class").getAsString());
        assertEquals("com.latexcraft.v3.mob.aqua.reef.client.ModAquaReefMobsV3Client",
                frag.getAsJsonArray("client_modules").get(0).getAsJsonObject().get("class").getAsString());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(9, en.size());
        assertEquals(en.keySet(), it.keySet());
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertNotEquals(enVal, itVal, "Untranslated lang key (en==it): " + key);
            assertFalse(itVal.toLowerCase().contains("latex"), "Italian lang must use 'Lattice', not 'Latex': " + itVal);
        }
        for (String tagKey : frag.getAsJsonObject("tags").keySet()) {
            assertFalse(tagKey.contains(":entity_types/") || tagKey.contains(":items/"),
                    "Legacy plural tag folder in fragment: " + tagKey);
        }
    }

    private static int countCubes(ModelPart root) {
        int[] count = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> count[0]++);
        return count[0];
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    context + " non-finite pos");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    context + " non-finite rot");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    context + " non-finite scale");
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
