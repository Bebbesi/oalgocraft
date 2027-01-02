package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.book.LatexCodexData;
import com.latexcraft.book.client.LatexCodexScreen;
import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.client.fx.NightGooRainFx;
import com.latexcraft.v2.client.sky.LatexDimensionSkyRenderer;
import com.latexcraft.v2.cross.CrossPose;
import com.latexcraft.v2.cross.CrossPoseMath;
import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import com.latexcraft.v2.dim.client.LatexCelestialFxV9;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.core.Direction;
import net.minecraft.server.packs.resources.ResourceManagerReloadListener;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Audit-68 client rendering, atmospheric FX, 3D boss weapon model, procedural armor texture UV,
 * and Codex TOC verification suite covering all findings from Phase 2 branch
 * {@code fix68/client-render-fx-models} (P1-1..P1-3, P2-2..P2-4).
 */
final class Audit68ClientRenderAndFxTest {

    private static final List<String> SEVEN_3D_BOSS_WEAPONS = List.of(
            "archon_eclipse_scythe",
            "colossus_vulcan_hammer",
            "matriarch_prismatic_staff",
            "sovereign_abyssal_whip",
            "architect_arc_lance",
            "behemoth_abyssal_trident",
            "empress_obsidian_scepter"
    );

    private static final Pattern ADD_BOX_PATTERN = Pattern.compile(
            "\\.addBox\\(\\s*[-+0-9.fF\\s+*/a-zA-Z]+,\\s*[-+0-9.fF\\s+*/a-zA-Z]+,\\s*[-+0-9.fF\\s+*/a-zA-Z]+,\\s*"
                    + "([0-9.]+)[fF]?\\s*,\\s*([0-9.]+)[fF]?\\s*,\\s*([0-9.]+)[fF]?"
    );

    private static Path moduleRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
                moduleRoot = cur;
                return;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft module root");
    }

    @Test
    @SuppressWarnings("unchecked")
    void stAndrewsCrossPoseMirrorsOntoLatexArmorLayerStandaloneHumanoidModels() throws Exception {
        // 1. Verify LatexArmorLayer bakes all standalone wearables via CrossAwareHumanoidModel
        String armorSrc = readMainJava("client/render/LatexArmorLayer.java");
        assertTrue(armorSrc.contains("static final class CrossAwareHumanoidModel extends HumanoidModel<AvatarRenderState>"),
                "LatexArmorLayer must define CrossAwareHumanoidModel subclass");
        assertTrue(armorSrc.contains("return new CrossAwareHumanoidModel(root);"),
                "LatexArmorLayer.bakeHumanoid must return CrossAwareHumanoidModel");
        assertFalse(armorSrc.contains("return new HumanoidModel<>(root);"),
                "LatexArmorLayer must not return plain HumanoidModel<> bypassing cross pose");
        assertTrue(armorSrc.contains("CrossPoseClientHandler.applyHumanoidCrossPose(this, state);"),
                "CrossAwareHumanoidModel.setupAnim must mirror CrossPoseClientHandler.applyHumanoidCrossPose");

        String mixinSrc = readMainJava("client/fbx/mixin/CrossPosePlayerModelMixin.java");
        assertTrue(mixinSrc.contains("CrossPoseClientHandler.applyHumanoidCrossPose(self, state)"),
                "CrossPosePlayerModelMixin must share the canonical applyHumanoidCrossPose helper");

        // 2. Instantiate CrossAwareHumanoidModel headlessly and verify all 4 CrossPose presets
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild("head", CubeListBuilder.create(), PartPose.ZERO);
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        root.addOrReplaceChild("body", CubeListBuilder.create(), PartPose.ZERO);
        root.addOrReplaceChild("right_arm", CubeListBuilder.create(), PartPose.offset(-5.0f, 2.0f, 0.0f));
        root.addOrReplaceChild("left_arm", CubeListBuilder.create(), PartPose.offset(5.0f, 2.0f, 0.0f));
        root.addOrReplaceChild("right_leg", CubeListBuilder.create(), PartPose.offset(-1.9f, 12.0f, 0.0f));
        root.addOrReplaceChild("left_leg", CubeListBuilder.create(), PartPose.offset(1.9f, 12.0f, 0.0f));
        ModelPart bakedRoot = LayerDefinition.create(mesh, 64, 32).bakeRoot();

        Class<?> cls = Class.forName("com.latexcraft.client.render.LatexArmorLayer$CrossAwareHumanoidModel");
        Constructor<?> ctor = cls.getDeclaredConstructor(ModelPart.class);
        ctor.setAccessible(true);
        HumanoidModel<AvatarRenderState> model = (HumanoidModel<AvatarRenderState>) ctor.newInstance(bakedRoot);

        // Unposed state returns false cleanly without disturbing model
        AvatarRenderState plainState = new AvatarRenderState();
        assertFalse(CrossPoseClientHandler.applyHumanoidCrossPose(model, plainState));

        // All 4 CrossPose presets mirror exact limb rotations & vertical drop onto the armor model
        for (CrossPose pose : CrossPose.values()) {
            AvatarRenderState state = new AvatarRenderState();
            state.isPassenger = true;
            state.xRot = 12.0F;
            state.yRot = -18.0F;
            CrossPoseMath.PoseTransform transform = CrossPoseMath.computePoseTransform(pose, Direction.SOUTH);
            CrossPoseMath.LimbPose limbPose = CrossPoseMath.computeLimbPose(pose);
            state.setRenderData(
                    CrossPoseClientHandler.RENDER_DATA_KEY,
                    new CrossPoseClientHandler.CrossPoseRenderData(pose, Direction.SOUTH, transform, limbPose)
            );

            model.setupAnim(state);

            float expectedLookPitch = CrossPoseMath.clampLookPitchRad(state.xRot);
            float expectedLookYaw = CrossPoseMath.clampLookYawRad(state.yRot);
            assertEquals(limbPose.headXRot() + expectedLookPitch, model.head.xRot, 1.0e-5f, pose + " headXRot");
            assertEquals(limbPose.headYRot() + expectedLookYaw, model.head.yRot, 1.0e-5f, pose + " headYRot");
            assertEquals(limbPose.headZRot(), model.head.zRot, 1.0e-5f, pose + " headZRot");

            assertEquals(limbPose.bodyXRot(), model.body.xRot, 1.0e-5f, pose + " bodyXRot");
            assertEquals(limbPose.bodyYRot(), model.body.yRot, 1.0e-5f, pose + " bodyYRot");
            assertEquals(limbPose.bodyZRot(), model.body.zRot, 1.0e-5f, pose + " bodyZRot");

            assertEquals(limbPose.leftArmXRot(), model.leftArm.xRot, 1.0e-5f, pose + " leftArmXRot");
            assertEquals(limbPose.leftArmYRot(), model.leftArm.yRot, 1.0e-5f, pose + " leftArmYRot");
            assertEquals(limbPose.leftArmZRot(), model.leftArm.zRot, 1.0e-5f, pose + " leftArmZRot");

            assertEquals(limbPose.rightArmXRot(), model.rightArm.xRot, 1.0e-5f, pose + " rightArmXRot");
            assertEquals(limbPose.rightArmYRot(), model.rightArm.yRot, 1.0e-5f, pose + " rightArmYRot");
            assertEquals(limbPose.rightArmZRot(), model.rightArm.zRot, 1.0e-5f, pose + " rightArmZRot");

            assertEquals(limbPose.leftLegXRot(), model.leftLeg.xRot, 1.0e-5f, pose + " leftLegXRot");
            assertEquals(limbPose.leftLegYRot(), model.leftLeg.yRot, 1.0e-5f, pose + " leftLegYRot");
            assertEquals(limbPose.leftLegZRot(), model.leftLeg.zRot, 1.0e-5f, pose + " leftLegZRot");

            assertEquals(limbPose.rightLegXRot(), model.rightLeg.xRot, 1.0e-5f, pose + " rightLegXRot");
            assertEquals(limbPose.rightLegYRot(), model.rightLeg.yRot, 1.0e-5f, pose + " rightLegYRot");
            assertEquals(limbPose.rightLegZRot(), model.rightLeg.zRot, 1.0e-5f, pose + " rightLegZRot");

            assertEquals(limbPose.verticalModelDropPx(), model.head.y, 1.0e-5f, pose + " head dropY");
            assertEquals(2.0f + limbPose.verticalModelDropPx(), model.rightArm.y, 1.0e-5f, pose + " rightArm dropY");
            assertEquals(12.0f + limbPose.verticalModelDropPx(), model.leftLeg.y, 1.0e-5f, pose + " leftLeg dropY");
            assertEquals(0.0f, model.hat.xRot, 1.0e-5f, pose + " hat synced at PartPose.ZERO");
        }
    }

    @Test
    void nightGooRainIsSkyAndElevationGatedAndCelestialFxV9EliminatesDuplicateLayer2AndDeadProbes()
            throws IOException {
        // 1. NightGooRainFx surface & open-sky gating math
        assertEquals(48.0, NightGooRainFx.MIN_SURFACE_CAMERA_Y, 1.0e-9);
        assertEquals(12, NightGooRainFx.MIN_SKY_LIGHT_LEVEL);

        // Deep caverns (Y < 48) are strictly rejected even if open overhead
        assertFalse(NightGooRainFx.isCameraEligibleForNightRain(24.0, true, 15));
        assertFalse(NightGooRainFx.isCameraEligibleForNightRain(47.99, true, 15));
        assertFalse(NightGooRainFx.isCameraEligibleForNightRain(Double.NaN, true, 15));

        // Enclosed tall buildings / citadels (canSeeSky=false, skyLight < 12) are strictly rejected
        assertFalse(NightGooRainFx.isCameraEligibleForNightRain(64.0, false, 0));
        assertFalse(NightGooRainFx.isCameraEligibleForNightRain(72.0, false, 11));

        // Open-sky surface and bright tree-edge surface pass cleanly
        assertTrue(NightGooRainFx.isCameraEligibleForNightRain(48.0, true, 0));
        assertTrue(NightGooRainFx.isCameraEligibleForNightRain(64.0, true, 15));
        assertTrue(NightGooRainFx.isCameraEligibleForNightRain(64.0, false, 12));

        // Orb spawn gate requires surface Y, loaded chunk, sky exposure, and air
        assertTrue(NightGooRainFx.isOrbSpawnEligible(64.0, true, true, 15, true));
        assertTrue(NightGooRainFx.isOrbSpawnEligible(64.0, true, false, 12, true));
        assertFalse(NightGooRainFx.isOrbSpawnEligible(32.0, true, true, 15, true));
        assertFalse(NightGooRainFx.isOrbSpawnEligible(64.0, false, true, 15, true));
        assertFalse(NightGooRainFx.isOrbSpawnEligible(64.0, true, false, 4, true));
        assertFalse(NightGooRainFx.isOrbSpawnEligible(64.0, true, true, 15, false));

        // Source-level guards in NightGooRainFx.java
        String nightRainSrc = readMainJava("v2/client/fx/NightGooRainFx.java");
        assertTrue(nightRainSrc.contains("MIN_SURFACE_CAMERA_Y"),
                "NightGooRainFx must enforce MIN_SURFACE_CAMERA_Y");
        assertTrue(nightRainSrc.contains("level.isLoaded(SCRATCH_POS)"),
                "NightGooRainFx must guard chunk loading via level.isLoaded(SCRATCH_POS)");
        assertTrue(nightRainSrc.contains("level.canSeeSky(SCRATCH_POS)"),
                "NightGooRainFx must check level.canSeeSky(SCRATCH_POS)");
        assertTrue(nightRainSrc.contains("LightLayer.SKY"),
                "NightGooRainFx must check LightLayer.SKY");

        // 2. LatexCelestialFxV9 consolidates duplicate Layer 2 and resolves ModSoundsV2 directly
        assertEquals(0, LatexCelestialFxV9.activeDropletCount());
        assertEquals(0, LatexCelestialFxV9.activeSplashRingCount());
        // Direct holder resolution returns null safely in headless unit test without touching registries
        LatexCelestialFxV9.resolveShootingStarChime();

        String celestialSrc = readMainJava("v2/dim/client/LatexCelestialFxV9.java");
        assertFalse(celestialSrc.contains("maybeSpawnNocturnalDroplet"),
                "LatexCelestialFxV9 must remove duplicate nocturnal droplet spawner");
        assertFalse(celestialSrc.contains("stepNocturnalDroplets"),
                "LatexCelestialFxV9 must remove duplicate nocturnal droplet stepper");
        assertFalse(celestialSrc.contains("stepSplashRings"),
                "LatexCelestialFxV9 must remove duplicate nocturnal splash ring stepper");
        assertFalse(celestialSrc.contains("BuiltInRegistries.SOUND_EVENT.getValue"),
                "LatexCelestialFxV9 must resolve ModSoundsV2 holders directly instead of probing BuiltInRegistries");
        assertFalse(celestialSrc.contains("V9_GOO_RAIN_SPLASH_ID"),
                "LatexCelestialFxV9 must remove unused v9_goo_rain_splash string probe");
        assertTrue(celestialSrc.contains("ModSoundsV2.V9_SHOOTING_STAR_CHIME.isBound()"),
                "LatexCelestialFxV9 must resolve ModSoundsV2.V9_SHOOTING_STAR_CHIME directly");
        assertTrue(celestialSrc.contains("ModSoundsV2.DIM_CRYSTAL_CHIME.isBound()"),
                "LatexCelestialFxV9 must retain ModSoundsV2.DIM_CRYSTAL_CHIME fallback");
        assertTrue(celestialSrc.contains("maybeSpawnShootingStar("),
                "LatexCelestialFxV9 must retain Layer 1 shooting stars");
        assertTrue(celestialSrc.contains("tickDeepCavernBiomeParticles("),
                "LatexCelestialFxV9 must retain Layer 3 deep-cavern spore/ember motes");
    }

    @Test
    void skyboxRendererWiresClientReloadListenerAndClosesGpuBuffersCleanly() throws IOException {
        LatexDimensionSkyRenderer renderer = LatexDimensionSkyRenderer.getInstance();
        assertNotNull(renderer);
        assertTrue(renderer instanceof ResourceManagerReloadListener,
                "LatexDimensionSkyRenderer must implement ResourceManagerReloadListener");
        assertEquals("latexcraft:latex_dimension_skybox", LatexDimensionSkyRenderer.RELOAD_LISTENER_ID.toString());

        // Headless reload/close safety
        renderer.onResourceManagerReload(null);
        assertFalse(renderer.areBuffersInitialized(),
                "onResourceManagerReload must leave buffersInitialized=false so ensureBuffers() rebuilds SUN_SPRITE UVs");

        String skySrc = readMainJava("v2/client/sky/LatexDimensionSkyRenderer.java");
        assertTrue(skySrc.contains("AddClientReloadListenersEvent"),
                "LatexDimensionSkyRenderer.register must hook AddClientReloadListenersEvent");
        assertTrue(skySrc.contains("modEventBus.addListener(LatexDimensionSkyRenderer::onAddClientReloadListeners);"),
                "LatexDimensionSkyRenderer.register must register onAddClientReloadListeners");
        assertTrue(skySrc.contains("event.addListener(RELOAD_LISTENER_ID, INSTANCE);"),
                "onAddClientReloadListeners must register INSTANCE under RELOAD_LISTENER_ID");
        assertTrue(skySrc.contains("celestialsAtlas = null;"),
                "close() must release stale celestialsAtlas reference so F3+T re-fetches stitched UVs");
    }

    @Test
    void seven3dBossWeaponsMatchRightHandFirstPersonRotationWithoutDoubleNegation() throws IOException {
        Path modelsDir = moduleRoot.resolve("src/main/resources/assets/latexcraft/models/item");
        for (String weaponId : SEVEN_3D_BOSS_WEAPONS) {
            Path modelPath = modelsDir.resolve(weaponId + ".json");
            assertTrue(Files.isRegularFile(modelPath), "Missing 3D boss weapon model: " + modelPath);
            byte[] raw = Files.readAllBytes(modelPath);
            assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                    "UTF-8 BOM detected in " + weaponId + ".json");

            JsonObject root = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonObject display = root.getAsJsonObject("display");
            assertNotNull(display, weaponId + " missing display object");
            JsonArray rightRot = display.getAsJsonObject("firstperson_righthand").getAsJsonArray("rotation");
            JsonArray leftRot = display.getAsJsonObject("firstperson_lefthand").getAsJsonArray("rotation");
            assertNotNull(rightRot, weaponId + " missing firstperson_righthand.rotation");
            assertNotNull(leftRot, weaponId + " missing firstperson_lefthand.rotation");
            assertEquals(3, rightRot.size());
            assertEquals(3, leftRot.size());
            for (int i = 0; i < 3; i++) {
                assertEquals(
                        rightRot.get(i).getAsDouble(),
                        leftRot.get(i).getAsDouble(),
                        1.0e-6,
                        weaponId + " firstperson_lefthand.rotation[" + i
                                + "] must equal firstperson_righthand.rotation[" + i
                                + "] so MC 26.4 ItemTransform.apply does not double-negate"
                );
            }
        }
    }

    @Test
    void proceduralVisorAndHardwareSteelAre32x32AndEveryArmorHardwareOrVisorCubeFitsUvBounds()
            throws IOException {
        assertEquals(32, ProceduralLatexTextures.HARDWARE_STEEL_SIZE,
                "HARDWARE_STEEL must be generated at 32x32");
        assertEquals(32, ProceduralLatexTextures.VISOR_TINT_SIZE,
                "VISOR_TINT must be generated at 32x32");

        String texSrc = readMainJava("client/render/ProceduralLatexTextures.java");
        assertTrue(texSrc.contains("int size = HARDWARE_STEEL_SIZE;"),
                "buildSteelImage must allocate HARDWARE_STEEL_SIZE (32x32)");
        assertTrue(texSrc.contains("int size = VISOR_TINT_SIZE;"),
                "buildVisorImage must allocate VISOR_TINT_SIZE (32x32)");

        String armorSrc = readMainJava("client/render/LatexArmorLayer.java");
        assertFalse(armorSrc.contains("bakeHumanoid(mesh, 16, 16)"),
                "No LatexArmorLayer model may remain baked at 16x16");

        // Verify all 4 explicitly flagged builders (+ legs hardware) bake at 32x32 and fit UV <= 32
        List<String> hardwareAndVisorBuilders = List.of(
                "buildGasMaskHardwareModel(",
                "buildGasMaskVisorModel(",
                "buildTacticalGasMaskHardwareModel(",
                "buildTacticalGasMaskVisorModel(",
                "buildHarnessHardwareModel(",
                "buildGlovesHardwareModel(",
                "buildHeelsHardwareModel(",
                "buildCollarHardwareModel(",
                "buildReinforcedCollarHardwareModel(",
                "buildRubberSteelHelmetHardwareModel(",
                "buildRubberSteelHelmetVisorModel(",
                "buildRubberSteelChestHardwareModel(",
                "buildRubberSteelLegsHardwareModel(",
                "buildRubberSteelBootsHardwareModel("
        );

        for (String sig : hardwareAndVisorBuilders) {
            String body = extractMethodBody(armorSrc, "private static HumanoidModel<AvatarRenderState> " + sig);
            boolean isVisor = sig.contains("Visor");
            String expectedSizeToken = isVisor
                    ? "ProceduralLatexTextures.VISOR_TINT_SIZE"
                    : "ProceduralLatexTextures.HARDWARE_STEEL_SIZE";
            assertTrue(body.contains("bakeHumanoid(mesh, " + expectedSizeToken + ", " + expectedSizeToken + ")"),
                    sig + " must bake at " + expectedSizeToken + " (32x32)");

            Matcher m = ADD_BOX_PATTERN.matcher(body);
            int boxes = 0;
            while (m.find()) {
                boxes++;
                double dx = Double.parseDouble(m.group(1));
                double dy = Double.parseDouble(m.group(2));
                double dz = Double.parseDouble(m.group(3));
                double uvW = 2.0 * (dx + dz);
                double uvH = dz + dy;
                assertTrue(uvW <= 32.0,
                        sig + " cube (" + dx + "x" + dy + "x" + dz + ") UV width " + uvW + " exceeds 32");
                assertTrue(uvH <= 32.0,
                        sig + " cube (" + dx + "x" + dy + "x" + dz + ") UV height " + uvH + " exceeds 32");
            }
            assertTrue(boxes > 0 || sig.contains("Gloves"), sig + " expected numeric addBox geometry");
        }
    }

    @Test
    void codexTocRowsHaveNinePixelPitchZeroDescenderOverlapAndStayWithinPageBounds() throws IOException {
        int chapters = LatexCodexData.chapters().size();
        assertEquals(26, chapters);
        assertEquals(3, LatexCodexData.tocPageCount());

        assertTrue(LatexCodexScreen.TOC_TAB_BAR_Y >= 32,
                "TOC_TAB_BAR_Y must sit cleanly below header rule at y=31");
        assertTrue(LatexCodexScreen.TOC_ROW_START_Y >= LatexCodexScreen.TOC_TAB_BAR_Y + LatexCodexScreen.TOC_TAB_BAR_H,
                "TOC_ROW_START_Y must sit cleanly below TOC tab bar");
        assertTrue(LatexCodexScreen.TOC_ROW_STEP >= 9,
                "TOC_ROW_STEP must be >= 9 (font.lineHeight) to avoid 1px row overlap, got "
                        + LatexCodexScreen.TOC_ROW_STEP);
        assertTrue(LatexCodexScreen.TOC_ROW_CARD_H <= LatexCodexScreen.TOC_ROW_STEP,
                "TOC_ROW_CARD_H must fit inside TOC_ROW_STEP");
        assertTrue(LatexCodexScreen.RIGHT_PAGE_TITLE_MAX_W <= 141,
                "Right-page title width must preserve >= 4px clearance before Close X at x=336");

        int totalRowsAcrossPages = 0;
        for (int p = 0; p < LatexCodexData.tocPageCount(); p++) {
            int rows = LatexCodexData.chaptersForTocPage(p).size();
            assertTrue(rows >= 1 && rows <= LatexCodexData.TOC_MAX_ROWS_PER_PAGE,
                    "Unexpected row count on TOC page " + p + ": " + rows);
            int tocBottom = LatexCodexScreen.TOC_ROW_START_Y + rows * LatexCodexScreen.TOC_ROW_STEP;
            assertTrue(tocBottom <= LatexCodexScreen.TOC_TIP_Y,
                    "TOC page " + p + " bottom (" + tocBottom + ") collides with TOC_TIP_Y (" + LatexCodexScreen.TOC_TIP_Y + ")");
            totalRowsAcrossPages += rows;
        }
        assertEquals(chapters, totalRowsAcrossPages, "Paginated TOC must cover all 26 chapters");

        int tipBottom = LatexCodexScreen.TOC_TIP_Y + LatexCodexScreen.TOC_TIP_H;
        assertTrue(tipBottom <= 207,
                "Compact TOC tip bar bottom (" + tipBottom + ") overflows footer rule at y=207");

        String screenSrc = readMainJava("book/client/LatexCodexScreen.java");
        assertTrue(screenSrc.contains("plainSubstrByWidth("),
                "Compact TOC tip bar must clamp single-line text width cleanly without overflowing vertically");
        assertTrue(screenSrc.contains("LatexUiKit.drawEllipsizedText("),
                "Codex titles & TOC rows must clamp cleanly via LatexUiKit.drawEllipsizedText");
    }

    private static String readMainJava(String relPath) throws IOException {
        Path p = moduleRoot.resolve("src/main/java/com/latexcraft").resolve(relPath);
        assertTrue(Files.isRegularFile(p), "Missing Java source: " + p);
        byte[] raw = Files.readAllBytes(p);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + relPath);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String src, String sig) {
        int start = src.indexOf(sig);
        assertTrue(start >= 0, "Could not locate method: " + sig);
        int open = src.indexOf('{', start);
        assertTrue(open > start, "Missing '{' for " + sig);
        int depth = 0;
        for (int i = open; i < src.length(); i++) {
            char c = src.charAt(i);
            if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) {
                    return src.substring(open, i + 1);
                }
            }
        }
        throw new IllegalStateException("Unbalanced braces for " + sig);
    }
}
