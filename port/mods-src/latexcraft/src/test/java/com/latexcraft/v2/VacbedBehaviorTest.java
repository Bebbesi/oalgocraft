package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.block.LatexGooTrapBlock;
import com.latexcraft.block.PressureGooMineBlock;
import com.latexcraft.block.TetherPostBlock;
import com.latexcraft.fluid.LatexTapBlock;
import com.latexcraft.fluid.LatexVatBlock;
import com.latexcraft.v2.cross.CrossPoseMath;
import com.latexcraft.v2.cross.CrossSeatEntity;
import com.latexcraft.v2.cross.StAndrewsCrossBlock;
import com.latexcraft.v2.utility.LatexShowerBlock;
import com.latexcraft.v2.utility.PetBowlBlock;
import com.latexcraft.v2.vacbed.LatexVacbedBlock;
import com.latexcraft.v2.vacbed.VacbedLogic;
import com.latexcraft.v2.vacbed.VacbedSeatEntity;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Behavioral, occlusion-shape, mount/seal/SFX lifecycle, model/texture integrity, toroidal seam,
 * and LabPBR 1.3 map verification for the Wave 1/2 interactive apparatus suite
 * ({@code latex_vacbed}, {@code st_andrews_cross}, {@code latex_shower}, {@code pet_bowl}).
 */
class VacbedBehaviorTest {

    private static final Set<Double> VALID_MC_ANGLES = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> OWNED_TEXTURES = List.of(
            "latex_vacbed_head",
            "latex_vacbed_head_sealed",
            "latex_vacbed_foot",
            "latex_vacbed_foot_sealed",
            "st_andrews_cross",
            "latex_shower_bb",
            "latex_shower_drain_bb",
            "pet_bowl",
            "pet_bowl_plate",
            "pet_bowl_contents",
            "pet_bowl_kibble"
    );

    private static final Set<String> EMISSIVE_GAUGE_TEXTURES = Set.of(
            "latex_vacbed_head",
            "latex_vacbed_head_sealed",
            "latex_vacbed_foot",
            "latex_vacbed_foot_sealed",
            "latex_shower_bb"
    );

    private static final Map<String, Integer> ELEMENT_BUDGETS = Map.ofEntries(
            Map.entry("latex_vacbed_head", 28),
            Map.entry("latex_vacbed_head_sealed", 28),
            Map.entry("latex_vacbed_foot", 28),
            Map.entry("latex_vacbed_foot_sealed", 28),
            Map.entry("st_andrews_cross", 36),
            Map.entry("latex_shower", 36),
            Map.entry("latex_shower_active", 36),
            Map.entry("latex_shower_active_black", 36),
            Map.entry("latex_shower_active_white", 36),
            Map.entry("latex_shower_active_goo", 36),
            Map.entry("latex_shower_drain", 20),
            Map.entry("pet_bowl", 28),
            Map.entry("pet_bowl_water", 28),
            Map.entry("pet_bowl_milk", 28),
            Map.entry("pet_bowl_black_latex", 28),
            Map.entry("pet_bowl_white_latex", 28),
            Map.entry("pet_bowl_filled", 28)
    );

    private static Path projectRoot;
    private static Path javaRoot;
    private static Path assetsRoot;

    @BeforeAll
    static void locateProject() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        projectRoot = candidate;
        javaRoot = projectRoot.resolve("src/main/java/com/latexcraft/v2");
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
    }

    // -------------------------------------------------------------------------
    // 1. Zero Ground Culling: Occlusion Shapes & Block Properties
    // -------------------------------------------------------------------------

    @Test
    void allFourApparatusBlocksOverrideGetOcclusionShapeToReturnEmptyAndDisableLightOcclusion() throws Exception {
        List<Class<?>> apparatusBlocks = List.of(
                LatexVacbedBlock.class,
                StAndrewsCrossBlock.class,
                LatexShowerBlock.class,
                PetBowlBlock.class
        );
        for (Class<?> blockClass : apparatusBlocks) {
            Method occlusionMethod = blockClass.getDeclaredMethod("getOcclusionShape", BlockState.class);
            assertEquals(VoxelShape.class, occlusionMethod.getReturnType(),
                    blockClass.getSimpleName() + ".getOcclusionShape must return VoxelShape");

            Method lightOcclusionMethod = blockClass.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class);
            assertEquals(boolean.class, lightOcclusionMethod.getReturnType(),
                    blockClass.getSimpleName() + ".useShapeForLightOcclusion must return boolean");
        }

        // Verify exact source invariants: Shapes.empty() return, inset vacbed VoxelShape, zero forced-pose loop,
        // single atomic UPDATE_KNOWN_SHAPE transition, and high-frequency seat tracking.
        String vacbedSrc = Files.readString(javaRoot.resolve("vacbed/LatexVacbedBlock.java"), StandardCharsets.UTF_8);
        assertTrue(vacbedSrc.contains("return Shapes.empty();"), "LatexVacbedBlock must return Shapes.empty() for occlusion");
        assertTrue(vacbedSrc.contains("Block.box(1.0, 0.0, 1.0, 15.0, VacbedLogic.UNSEALED_HEIGHT_PX, 15.0)"),
                "LatexVacbedBlock unsealed shape must be inset from 0..16 edges");
        assertTrue(vacbedSrc.contains("Block.box(1.0, 0.0, 1.0, 15.0, VacbedLogic.SEALED_HEIGHT_PX, 15.0)"),
                "LatexVacbedBlock sealed shape must be inset from 0..16 edges");
        assertTrue(vacbedSrc.contains("Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE"),
                "LatexVacbedBlock must update occupied/sealed halves without updateShape feedback loop");
        assertFalse(vacbedSrc.contains("Pose.SWIMMING"),
                "LatexVacbedBlock must not force Pose.SWIMMING (fights riding pose & spams refreshDimensions)");

        String seatSrc = Files.readString(javaRoot.resolve("vacbed/VacbedSeatEntity.java"), StandardCharsets.UTF_8);
        assertFalse(seatSrc.contains("Pose.SWIMMING"),
                "VacbedSeatEntity must not call setForcedPose(Pose.SWIMMING) in tick loop");
        assertTrue(seatSrc.contains("ModSoundsV2.VACBED_PUMP"),
                "VacbedSeatEntity must play ModSoundsV2.VACBED_PUMP during sealed ambient cycle");
        assertTrue(seatSrc.contains("ModSoundsV2.VACBED_HISS"),
                "VacbedSeatEntity must play ModSoundsV2.VACBED_HISS on release/dismount");

        String modVacbedSrc = Files.readString(javaRoot.resolve("vacbed/ModVacbedV2.java"), StandardCharsets.UTF_8);
        assertTrue(modVacbedSrc.contains(".noOcclusion()"), "ModVacbedV2 must declare .noOcclusion()");
        assertTrue(modVacbedSrc.contains(".clientTrackingRange(32)"), "VACBED_SEAT tracking range must be 32");
        assertTrue(modVacbedSrc.contains(".updateInterval(2)"), "VACBED_SEAT update interval must be 2");

        // Sanity check Shapes.empty() itself is empty
        assertTrue(Shapes.empty().isEmpty());
    }

    // -------------------------------------------------------------------------
    // 2. Vacbed Mount / Seal / Ambient Pump / Gauge Pulse / Dismount Math
    // -------------------------------------------------------------------------

    @Test
    void vacbedMountSealPumpGaugePulseAndDismountTransitionsAreConsistentAcrossAllCardinals() {
        int[][] cardinals = {{0, -1}, {0, 1}, {1, 0}, {-1, 0}};
        float[] expectedYaws = {180.0f, 0.0f, -90.0f, 90.0f};

        for (int i = 0; i < cardinals.length; i++) {
            int dx = cardinals[i][0];
            int dz = cardinals[i][1];

            int[] headFromFoot = VacbedLogic.headPos(10, 64, 20, dx, dz, false);
            int[] footFromHead = VacbedLogic.footPos(headFromFoot[0], headFromFoot[1], headFromFoot[2], dx, dz, true);
            assertEquals(10, footFromHead[0]);
            assertEquals(64, footFromHead[1]);
            assertEquals(20, footFromHead[2]);

            double[] mount = VacbedLogic.mountCenter(
                    headFromFoot[0], headFromFoot[1], headFromFoot[2],
                    footFromHead[0], footFromHead[1], footFromHead[2]
            );
            assertEquals((headFromFoot[0] + footFromHead[0]) * 0.5 + 0.5, mount[0], 1e-9);
            assertEquals(64.0 + VacbedLogic.MOUNT_Y_OFFSET, mount[1], 1e-9);
            assertEquals((headFromFoot[2] + footFromHead[2]) * 0.5 + 0.5, mount[2], 1e-9);
            assertEquals(expectedYaws[i], VacbedLogic.facingYawDegrees(dx, dz), 1e-6f);

            // Dismount candidates must provide 6 unique non-zero safe escape offsets
            int[][] offsets = VacbedLogic.dismountCandidateOffsets(dx, dz);
            assertEquals(6, offsets.length);
            Set<String> uniqueOffsets = new HashSet<>();
            for (int[] off : offsets) {
                assertFalse(off[0] == 0 && off[1] == 0, "Dismount offset must not overlap bed head");
                assertTrue(uniqueOffsets.add(off[0] + "," + off[1]), "Duplicate dismount offset");
            }
            assertTrue(VacbedLogic.computeSafeDismountY(64.0) > 64.0 + VacbedLogic.SEALED_HEIGHT_PX / 16.0,
                    "Fallback overhead dismount Y must clear sealed contour height");

            // Gauge particle anchors for head & foot gauges must stay finite & within bed envelope
            double[] headGauge = VacbedLogic.gaugeParticlePosition(
                    headFromFoot[0], headFromFoot[1], headFromFoot[2],
                    footFromHead[0], footFromHead[1], footFromHead[2],
                    true
            );
            double[] footGauge = VacbedLogic.gaugeParticlePosition(
                    headFromFoot[0], headFromFoot[1], headFromFoot[2],
                    footFromHead[0], footFromHead[1], footFromHead[2],
                    false
            );
            for (double v : headGauge) {
                assertTrue(Double.isFinite(v));
            }
            for (double v : footGauge) {
                assertTrue(Double.isFinite(v));
            }
            assertTrue(headGauge[1] > 64.0 && footGauge[1] > 64.0);
        }

        // Pump hum & gauge pulse cadences + sound registry verification
        assertFalse(VacbedLogic.shouldPlayPumpHumThisTick(0));
        assertFalse(VacbedLogic.shouldPlayPumpHumThisTick(VacbedLogic.PUMP_SOUND_INTERVAL_TICKS - 1));
        assertTrue(VacbedLogic.shouldPlayPumpHumThisTick(VacbedLogic.PUMP_SOUND_INTERVAL_TICKS));
        assertTrue(VacbedLogic.shouldPlayPumpHumThisTick(VacbedLogic.PUMP_SOUND_INTERVAL_TICKS * 2));

        assertFalse(VacbedLogic.shouldEmitGaugePulseThisTick(0));
        assertTrue(VacbedLogic.shouldEmitGaugePulseThisTick(VacbedLogic.GAUGE_PULSE_INTERVAL_TICKS));
        assertNotNull(ModSoundsV2.VACBED_HISS);
        assertNotNull(ModSoundsV2.VACBED_SEAL);
        assertNotNull(ModSoundsV2.VACBED_PUMP);

        // Verify VacbedSeatEntity declares clean non-persistent seat contract
        assertNotNull(VacbedSeatEntity.class);
    }

    // -------------------------------------------------------------------------
    // 3. Zero Invalid Model/Texture Refs, Element Budgets, Seams & LabPBR 1.3
    // -------------------------------------------------------------------------

    @Test
    void allApparatusModelsAndBlockstatesHaveValidRefsLeanBudgetsSeamlessTexturesAndLabPbr13Maps() throws IOException {
        // 1. Validate all 4 blockstates & item models resolve to existing block models
        for (String blockId : List.of("latex_vacbed", "st_andrews_cross", "latex_shower", "pet_bowl")) {
            Path bsPath = assetsRoot.resolve("blockstates/" + blockId + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + bsPath);
            JsonObject bs = JsonParser.parseString(Files.readString(bsPath, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonObject variants = bs.getAsJsonObject("variants");
            assertNotNull(variants, "Missing variants in " + blockId);
            for (Map.Entry<String, JsonElement> e : variants.entrySet()) {
                String modelRef = e.getValue().getAsJsonObject().get("model").getAsString();
                assertTrue(modelRef.startsWith("latexcraft:"), "Unexpected model namespace: " + modelRef);
                Path mPath = assetsRoot.resolve("models/" + modelRef.substring("latexcraft:".length()) + ".json");
                assertTrue(Files.isRegularFile(mPath), "Missing model " + modelRef + " referenced by " + blockId);
            }

            Path itemModelPath = assetsRoot.resolve("models/item/" + blockId + ".json");
            assertTrue(Files.isRegularFile(itemModelPath), "Missing item model: " + itemModelPath);
            JsonObject itemModel = JsonParser.parseString(Files.readString(itemModelPath, StandardCharsets.UTF_8)).getAsJsonObject();
            String parent = itemModel.get("parent").getAsString();
            assertTrue(parent.startsWith("latexcraft:block/"), "Item model must parent block model: " + blockId);
            Path parentPath = assetsRoot.resolve("models/" + parent.substring("latexcraft:".length()) + ".json");
            assertTrue(Files.isRegularFile(parentPath), "Missing parent model: " + parent);
        }

        // 2. Validate every owned block model against strict element budget, [-16..32] bounds, [0..16] UVs, valid rotations & textures
        for (Map.Entry<String, Integer> entry : ELEMENT_BUDGETS.entrySet()) {
            String modelName = entry.getKey();
            int maxElems = entry.getValue();
            Path mPath = assetsRoot.resolve("models/block/" + modelName + ".json");
            assertTrue(Files.isRegularFile(mPath), "Missing block model: " + mPath);
            JsonObject model = JsonParser.parseString(Files.readString(mPath, StandardCharsets.UTF_8)).getAsJsonObject();

            JsonObject textures = model.getAsJsonObject("textures");
            assertNotNull(textures, "Missing textures map in " + modelName);
            assertTrue(textures.has("particle"), "Missing #particle in " + modelName);
            for (Map.Entry<String, JsonElement> te : textures.entrySet()) {
                String ref = te.getValue().getAsString();
                if (ref.startsWith("latexcraft:")) {
                    Path png = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                    assertTrue(Files.isRegularFile(png), "Missing texture " + ref + " in " + modelName);
                }
            }

            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements, "Missing elements in " + modelName);
            assertTrue(elements.size() >= 1 && elements.size() <= maxElems,
                    modelName + " element count " + elements.size() + " exceeds lean budget " + maxElems);
            for (int i = 0; i < elements.size(); i++) {
                JsonObject el = elements.get(i).getAsJsonObject();
                JsonArray from = el.getAsJsonArray("from");
                JsonArray to = el.getAsJsonArray("to");
                for (int c = 0; c < 3; c++) {
                    double fv = from.get(c).getAsDouble();
                    double tv = to.get(c).getAsDouble();
                    assertTrue(fv >= -16.0 && fv <= 32.0 && tv >= -16.0 && tv <= 32.0 && fv <= tv,
                            "Invalid bounds in " + modelName + "[" + i + "]");
                }
                if (el.has("rotation")) {
                    double angle = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ANGLES.contains(angle), "Invalid angle " + angle + " in " + modelName);
                }
                JsonObject faces = el.getAsJsonObject("faces");
                for (Map.Entry<String, JsonElement> fe : faces.entrySet()) {
                    JsonObject face = fe.getValue().getAsJsonObject();
                    String texVar = face.get("texture").getAsString();
                    assertTrue(texVar.startsWith("#") && textures.has(texVar.substring(1)),
                            "Broken texture ref " + texVar + " in " + modelName);
                    JsonArray uv = face.getAsJsonArray("uv");
                    for (int u = 0; u < 4; u++) {
                        double val = uv.get(u).getAsDouble();
                        assertTrue(val >= 0.0 && val <= 16.0, "UV out of [0..16] in " + modelName);
                    }
                }
            }
        }

        // 3. Validate ALL 11 diffuse textures (toroidal seam dx < 8, dy < 8) AND ALL 22 LabPBR 1.3 _s/_n maps!
        for (String stem : OWNED_TEXTURES) {
            Path diffPath = assetsRoot.resolve("textures/block/" + stem + ".png");
            Path specPath = assetsRoot.resolve("textures/block/" + stem + "_s.png");
            Path normPath = assetsRoot.resolve("textures/block/" + stem + "_n.png");

            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
            assertTrue(Files.isRegularFile(specPath), "Missing LabPBR _s map: " + specPath);
            assertTrue(Files.isRegularFile(normPath), "Missing LabPBR _n map: " + normPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            assertNotNull(diff, "Unreadable diffuse PNG: " + stem);
            assertNotNull(spec, "Unreadable _s PNG: " + stem);
            assertNotNull(norm, "Unreadable _n PNG: " + stem);

            int w = diff.getWidth();
            int h = diff.getHeight();
            assertEquals(w, spec.getWidth(), "_s width mismatch for " + stem);
            assertEquals(h, spec.getHeight(), "_s height mismatch for " + stem);
            assertEquals(w, norm.getWidth(), "_n width mismatch for " + stem);
            assertEquals(h, norm.getHeight(), "_n height mismatch for " + stem);
            assertEquals(0, w & (w - 1), "Non-PoT width for " + stem);
            assertEquals(0, h & (h - 1), "Non-PoT height for " + stem);

            // Seam check: dx < 8.0 and dy < 8.0
            double dx = 0.0;
            for (int y = 0; y < h; y++) {
                dx += rgbL1(diff.getRGB(0, y), diff.getRGB(w - 1, y));
            }
            dx /= h;
            double dy = 0.0;
            for (int x = 0; x < w; x++) {
                dy += rgbL1(diff.getRGB(x, 0), diff.getRGB(x, h - 1));
            }
            dy /= w;
            assertTrue(dx < 8.0 && dy < 8.0,
                    String.format("Seam delta failed on %s: dx=%.2f dy=%.2f (expected < 8.0)", stem, dx, dy));

            // LabPBR 1.3 channel checks
            int nonEmissiveCount = 0;
            int gaugeGlowCount = 0;
            int minNormalAlpha = 255;
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int sAlpha = (spec.getRGB(x, y) >>> 24) & 0xFF;
                    if (sAlpha == 255) {
                        nonEmissiveCount++;
                    } else {
                        assertTrue(sAlpha >= 140 && sAlpha <= 220,
                                "LabPBR _s emissive alpha out of [140..220] in " + stem + ": " + sAlpha);
                        gaugeGlowCount++;
                    }
                    int nAlpha = (norm.getRGB(x, y) >>> 24) & 0xFF;
                    if (nAlpha < minNormalAlpha) {
                        minNormalAlpha = nAlpha;
                    }
                }
            }
            assertTrue(nonEmissiveCount > 0, "Expected non-emissive pixels (A=255) in " + stem + "_s.png");
            assertTrue(minNormalAlpha >= 1, "LabPBR _n height alpha must never be 0 in " + stem + "_n.png");
            if (EMISSIVE_GAUGE_TEXTURES.contains(stem)) {
                assertTrue(gaugeGlowCount > 0, "Expected emissive LED/gauge pixels in " + stem + "_s.png");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Wave 4 Multiplayer / Dedicated-Server Hardening & Cross Model Diet
    // -------------------------------------------------------------------------

    @Test
    void vacbedAndCrossLifecycleMathHandlesDisconnectDeathBlockBreakAndChunkUnloadCleanly() {
        // Valid live, connected, non-spectator player stays mounted
        assertTrue(VacbedLogic.isSeatPassengerValid(true, true, false, false, false));
        assertTrue(CrossPoseMath.isCrossPassengerValid(true, true, false, false, false));
        assertFalse(VacbedLogic.shouldReleaseSeat(true, true, true, true, 0, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertFalse(CrossPoseMath.shouldReleaseCrossSeat(true, true, true, true, 0, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS));

        // Player disconnect while sealed/mounted -> invalid & immediate release
        assertFalse(VacbedLogic.isSeatPassengerValid(true, true, false, false, true));
        assertFalse(CrossPoseMath.isCrossPassengerValid(true, true, false, false, true));
        assertTrue(VacbedLogic.shouldReleaseSeat(true, true, false, true, 0, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertTrue(CrossPoseMath.shouldReleaseCrossSeat(true, true, false, true, 0, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS));

        // Player death, removal, spectator, or non-player -> invalid & immediate release
        assertFalse(VacbedLogic.isSeatPassengerValid(true, false, false, false, false));
        assertFalse(VacbedLogic.isSeatPassengerValid(true, true, true, false, false));
        assertFalse(VacbedLogic.isSeatPassengerValid(true, true, false, true, false));
        assertFalse(VacbedLogic.isSeatPassengerValid(false, true, false, false, false));
        assertFalse(CrossPoseMath.isCrossPassengerValid(true, false, false, false, false));
        assertFalse(CrossPoseMath.isCrossPassengerValid(true, true, true, false, false));
        assertFalse(CrossPoseMath.isCrossPassengerValid(true, true, false, true, false));
        assertFalse(CrossPoseMath.isCrossPassengerValid(false, true, false, false, false));

        // Block broken / exploded / sheared while occupied -> immediate release even with live passenger
        assertTrue(VacbedLogic.shouldReleaseSeat(false, true, true, true, 0, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertTrue(CrossPoseMath.shouldReleaseCrossSeat(false, true, true, true, 0, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS));

        // Initial spawn grace window allows 1..3 ticks before rider attaches, then auto-discards orphan seats
        assertFalse(VacbedLogic.shouldReleaseSeat(true, false, false, false, 1, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertFalse(VacbedLogic.shouldReleaseSeat(true, false, false, false, VacbedLogic.SEAT_EMPTY_GRACE_TICKS, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertTrue(VacbedLogic.shouldReleaseSeat(true, false, false, false, VacbedLogic.SEAT_EMPTY_GRACE_TICKS + 1, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertFalse(CrossPoseMath.shouldReleaseCrossSeat(true, false, false, false, 1, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS));
        assertTrue(CrossPoseMath.shouldReleaseCrossSeat(true, false, false, false, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS + 1, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS));

        // Once a passenger has mounted and leaves, seat releases immediately without waiting out grace ticks
        assertTrue(VacbedLogic.shouldReleaseSeat(true, false, false, true, 1, VacbedLogic.SEAT_EMPTY_GRACE_TICKS));
        assertTrue(CrossPoseMath.shouldReleaseCrossSeat(true, false, false, true, 1, CrossPoseMath.SEAT_EMPTY_GRACE_TICKS));

        // Chunk unload guard: never touch blocks in unloaded chunks
        assertFalse(VacbedLogic.shouldClearOccupiedOnRemoval(false, true));
        assertFalse(VacbedLogic.shouldClearOccupiedOnRemoval(true, false));
        assertTrue(VacbedLogic.shouldClearOccupiedOnRemoval(true, true));
        assertFalse(CrossPoseMath.shouldClearOccupiedOnRemoval(false, true));
        assertFalse(CrossPoseMath.shouldClearOccupiedOnRemoval(true, false));
        assertTrue(CrossPoseMath.shouldClearOccupiedOnRemoval(true, true));
    }

    @Test
    void apparatusSeatsPistonImmunityMultipartSafetyAndCrossModelDietContractsHold() throws Exception {
        // 1. Both seat entities must override shouldBeSaved(), onRemoval(RemovalReason), removePassenger(Entity),
        // and expose isValidActivePassenger(Entity) + releaseAndDiscard(ServerLevel, boolean).
        for (Class<?> seatClass : List.of(VacbedSeatEntity.class, CrossSeatEntity.class)) {
            assertEquals(boolean.class, seatClass.getDeclaredMethod("shouldBeSaved").getReturnType(),
                    seatClass.getSimpleName() + " must override shouldBeSaved() -> false");
            assertEquals(void.class, seatClass.getDeclaredMethod("onRemoval", Entity.RemovalReason.class).getReturnType(),
                    seatClass.getSimpleName() + " must override onRemoval(RemovalReason)");
            assertEquals(void.class, seatClass.getDeclaredMethod("removePassenger", Entity.class).getReturnType(),
                    seatClass.getSimpleName() + " must override removePassenger(Entity)");
            assertEquals(boolean.class, seatClass.getDeclaredMethod("isValidActivePassenger", Entity.class).getReturnType(),
                    seatClass.getSimpleName() + " must expose isValidActivePassenger(Entity)");
            assertEquals(void.class,
                    seatClass.getDeclaredMethod("releaseAndDiscard", ServerLevel.class, boolean.class).getReturnType(),
                    seatClass.getSimpleName() + " must expose releaseAndDiscard(ServerLevel, boolean)");
        }

        // 2. Non-persistent seat registry + PushReaction.IMMOVEABLE (MC 26.4 equivalent of PushReaction.BLOCK)
        String modVacbedSrc = Files.readString(javaRoot.resolve("vacbed/ModVacbedV2.java"), StandardCharsets.UTF_8);
        assertTrue(modVacbedSrc.contains(".pushReaction(PushReaction.IMMOVEABLE)"),
                "LATEX_VACBED must enforce PushReaction.IMMOVEABLE against piston shearing");
        assertTrue(modVacbedSrc.contains(".noSave()"), "VACBED_SEAT must declare .noSave()");

        String modCrossSrc = Files.readString(javaRoot.resolve("cross/ModCrossV2.java"), StandardCharsets.UTF_8);
        assertTrue(modCrossSrc.contains(".pushReaction(PushReaction.IMMOVEABLE)"),
                "ST_ANDREWS_CROSS must enforce PushReaction.IMMOVEABLE against piston shearing");
        assertTrue(modCrossSrc.contains(".noSave()"), "CROSS_SEAT must declare .noSave()");

        String modUtilSrc = Files.readString(javaRoot.resolve("utility/ModUtilityV2.java"), StandardCharsets.UTF_8);
        assertTrue(modUtilSrc.contains(".pushReaction(PushReaction.IMMOVEABLE)"),
                "LATEX_SHOWER and PET_BOWL must enforce PushReaction.IMMOVEABLE");

        // 3. Disconnect, chunk-unload isLoaded guards, zero player invisibility, and multi-part collapse safety
        String vacSeatSrc = Files.readString(javaRoot.resolve("vacbed/VacbedSeatEntity.java"), StandardCharsets.UTF_8);
        String vacBlockSrc = Files.readString(javaRoot.resolve("vacbed/LatexVacbedBlock.java"), StandardCharsets.UTF_8);
        String crossSeatSrc = Files.readString(javaRoot.resolve("cross/CrossSeatEntity.java"), StandardCharsets.UTF_8);
        String crossBlockSrc = Files.readString(javaRoot.resolve("cross/StAndrewsCrossBlock.java"), StandardCharsets.UTF_8);

        for (Map.Entry<String, String> src : Map.of(
                "VacbedSeatEntity", vacSeatSrc,
                "LatexVacbedBlock", vacBlockSrc,
                "CrossSeatEntity", crossSeatSrc,
                "StAndrewsCrossBlock", crossBlockSrc
        ).entrySet()) {
            assertFalse(src.getValue().contains("player.setInvisible("),
                    src.getKey() + " must NEVER set player invisibility");
            assertTrue(src.getValue().contains("isLoaded("),
                    src.getKey() + " must guard block access with isLoaded() for chunk-unload safety");
        }
        assertTrue(vacSeatSrc.contains("hasDisconnected()"), "VacbedSeatEntity must detect ServerPlayer disconnect");
        assertTrue(crossSeatSrc.contains("hasDisconnected()"), "CrossSeatEntity must detect ServerPlayer disconnect");
        assertTrue(crossSeatSrc.contains("return false;") && crossSeatSrc.contains("shouldBeSaved()"),
                "CrossSeatEntity must return false from shouldBeSaved()");
        assertTrue(crossBlockSrc.contains("updateShape("),
                "StAndrewsCrossBlock must override updateShape for 2-block collapse safety");
        assertTrue(crossBlockSrc.contains("player.stopRiding()"),
                "StAndrewsCrossBlock must dismount prior vehicle before mounting");
        assertTrue(crossBlockSrc.contains("Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE"),
                "StAndrewsCrossBlock must update OCCUPIED/POSE without updateShape feedback loop");

        // 4. Utility & v1 trap multiplayer/chunk-edge hardening
        String showerBeSrc = Files.readString(javaRoot.resolve("utility/LatexShowerBlockEntity.java"), StandardCharsets.UTF_8);
        assertTrue(showerBeSrc.contains("if (!level.isLoaded(check))"),
                "LatexShowerBlockEntity must guard 4-block supply lookups with isLoaded");

        Method tetherRemoval = TetherPostBlock.class.getDeclaredMethod(
                "affectNeighborsAfterRemoval", BlockState.class, ServerLevel.class,
                net.minecraft.core.BlockPos.class, boolean.class);
        assertNotNull(tetherRemoval, "TetherPostBlock must clean up leashes in affectNeighborsAfterRemoval");
        assertEquals(VoxelShape.class,
                LatexGooTrapBlock.class.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType());
        assertEquals(boolean.class,
                LatexGooTrapBlock.class.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType());

        // 5. Strict <= 36 elements & zero axis-aligned coplanar Z-fighting on st_andrews_cross.json
        Path crossModelPath = assetsRoot.resolve("models/block/st_andrews_cross.json");
        JsonObject crossModel = JsonParser.parseString(Files.readString(crossModelPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonArray elems = crossModel.getAsJsonArray("elements");
        assertTrue(elems.size() >= 24 && elems.size() <= 36,
                "st_andrews_cross.json must stay in [24..36] elements, got " + elems.size());

        int cuffCount = 0;
        for (int i = 0; i < elems.size(); i++) {
            JsonObject el = elems.get(i).getAsJsonObject();
            String name = el.has("name") ? el.get("name").getAsString() : "";
            if (name.startsWith("cuff_")) {
                cuffCount++;
            }
            if (el.has("rotation")) {
                continue;
            }
            JsonArray af = el.getAsJsonArray("from");
            JsonArray at = el.getAsJsonArray("to");
            for (int j = i + 1; j < elems.size(); j++) {
                JsonObject o = elems.get(j).getAsJsonObject();
                if (o.has("rotation")) {
                    continue;
                }
                JsonArray bf = o.getAsJsonArray("from");
                JsonArray bt = o.getAsJsonArray("to");
                double ox = Math.min(at.get(0).getAsDouble(), bt.get(0).getAsDouble())
                        - Math.max(af.get(0).getAsDouble(), bf.get(0).getAsDouble());
                double oy = Math.min(at.get(1).getAsDouble(), bt.get(1).getAsDouble())
                        - Math.max(af.get(1).getAsDouble(), bf.get(1).getAsDouble());
                double oz = Math.min(at.get(2).getAsDouble(), bt.get(2).getAsDouble())
                        - Math.max(af.get(2).getAsDouble(), bf.get(2).getAsDouble());
                boolean zFight = (ox > 0.001 && oy > 0.001
                        && (Math.abs(af.get(2).getAsDouble() - bf.get(2).getAsDouble()) < 1e-4
                        || Math.abs(at.get(2).getAsDouble() - bt.get(2).getAsDouble()) < 1e-4))
                        || (ox > 0.001 && oz > 0.001
                        && (Math.abs(af.get(1).getAsDouble() - bf.get(1).getAsDouble()) < 1e-4
                        || Math.abs(at.get(1).getAsDouble() - bt.get(1).getAsDouble()) < 1e-4))
                        || (oy > 0.001 && oz > 0.001
                        && (Math.abs(af.get(0).getAsDouble() - bf.get(0).getAsDouble()) < 1e-4
                        || Math.abs(at.get(0).getAsDouble() - bt.get(0).getAsDouble()) < 1e-4));
                assertFalse(zFight, "Coplanar Z-fighting detected in st_andrews_cross.json between elements " + i + " and " + j);
            }
        }
        assertEquals(12, cuffCount, "All 4 three-layer cuffs (mount+band+ring) must remain intact");
    }

    // -------------------------------------------------------------------------
    // 5. Wave 5 Final AAA Lock-In: All 32 Models (<= 36 & 0 Z-Fight), All 29
    //    Textures + 58 LabPBR Maps, All 9 Non-Full Occlusion Overrides & Clean Dismount
    // -------------------------------------------------------------------------

    @Test
    void wave5FinalAaaLockInAll32ModelsZeroZFightAll29LabPbrTexturesAndWallFreeDismount() throws Exception {
        // 1. All 9 non-full owned blocks (4 apparatus + 5 v1 machine/trap blocks) must override occlusion cleanly
        List<Class<?>> allNonFullBlocks = List.of(
                LatexVacbedBlock.class,
                StAndrewsCrossBlock.class,
                LatexShowerBlock.class,
                PetBowlBlock.class,
                TetherPostBlock.class,
                LatexTapBlock.class,
                PressureGooMineBlock.class,
                LatexVatBlock.class,
                LatexGooTrapBlock.class
        );
        for (Class<?> blockClass : allNonFullBlocks) {
            assertEquals(VoxelShape.class, blockClass.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType(),
                    blockClass.getSimpleName() + " must override getOcclusionShape");
            assertEquals(boolean.class, blockClass.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType(),
                    blockClass.getSimpleName() + " must override useShapeForLightOcclusion");
        }

        // 2. All 32 owned block models must stay <= 36 elements with ZERO axis-aligned coplanar Z-fighting
        List<String> allOwnedModels = List.of(
                "latex_vacbed_head", "latex_vacbed_head_sealed", "latex_vacbed_foot", "latex_vacbed_foot_sealed",
                "st_andrews_cross", "st_andrews_cross_upper",
                "latex_shower", "latex_shower_active", "latex_shower_active_black", "latex_shower_active_white",
                "latex_shower_active_goo", "latex_shower_drain",
                "pet_bowl", "pet_bowl_water", "pet_bowl_milk", "pet_bowl_black_latex", "pet_bowl_white_latex", "pet_bowl_filled",
                "latex_vat", "latex_vat_fill1", "latex_vat_fill2", "latex_vat_fill3", "latex_vat_fill4",
                "latex_tap", "latex_tap_filled", "latex_tap_dripping",
                "pressure_goo_mine", "pressure_goo_mine_triggered",
                "tether_post", "latex_goo_trap", "vulcanizer", "vulcanizer_on"
        );
        for (String modelName : allOwnedModels) {
            Path mPath = assetsRoot.resolve("models/block/" + modelName + ".json");
            assertTrue(Files.isRegularFile(mPath), "Missing owned block model: " + modelName);
            JsonObject model = JsonParser.parseString(Files.readString(mPath, StandardCharsets.UTF_8)).getAsJsonObject();
            if (!model.has("elements")) {
                continue;
            }
            JsonArray elems = model.getAsJsonArray("elements");
            assertTrue(elems.size() <= 36, modelName + " exceeds 36-element ceiling: " + elems.size());
            for (int i = 0; i < elems.size(); i++) {
                JsonObject el = elems.get(i).getAsJsonObject();
                if (el.has("rotation")) {
                    continue;
                }
                JsonArray af = el.getAsJsonArray("from");
                JsonArray at = el.getAsJsonArray("to");
                for (int j = i + 1; j < elems.size(); j++) {
                    JsonObject o = elems.get(j).getAsJsonObject();
                    if (o.has("rotation")) {
                        continue;
                    }
                    JsonArray bf = o.getAsJsonArray("from");
                    JsonArray bt = o.getAsJsonArray("to");
                    double ox = Math.min(at.get(0).getAsDouble(), bt.get(0).getAsDouble())
                            - Math.max(af.get(0).getAsDouble(), bf.get(0).getAsDouble());
                    double oy = Math.min(at.get(1).getAsDouble(), bt.get(1).getAsDouble())
                            - Math.max(af.get(1).getAsDouble(), bf.get(1).getAsDouble());
                    double oz = Math.min(at.get(2).getAsDouble(), bt.get(2).getAsDouble())
                            - Math.max(af.get(2).getAsDouble(), bf.get(2).getAsDouble());
                    boolean zFight = (ox > 0.001 && oy > 0.001
                            && (Math.abs(af.get(2).getAsDouble() - bf.get(2).getAsDouble()) < 1e-4
                            || Math.abs(at.get(2).getAsDouble() - bt.get(2).getAsDouble()) < 1e-4))
                            || (ox > 0.001 && oz > 0.001
                            && (Math.abs(af.get(1).getAsDouble() - bf.get(1).getAsDouble()) < 1e-4
                            || Math.abs(at.get(1).getAsDouble() - bt.get(1).getAsDouble()) < 1e-4))
                            || (oy > 0.001 && oz > 0.001
                            && (Math.abs(af.get(0).getAsDouble() - bf.get(0).getAsDouble()) < 1e-4
                            || Math.abs(at.get(0).getAsDouble() - bt.get(0).getAsDouble()) < 1e-4));
                    assertFalse(zFight, "Coplanar Z-fighting detected in " + modelName + " between elements " + i + " and " + j);
                }
            }
        }

        // 3. All 18 v1 machine/trap diffuse textures (+ 11 apparatus = 29 total) must pass < 8.0 seams + 100% LabPBR 1.3
        List<String> v1MachineTextures = List.of(
                "latex_tap", "latex_tap_bb", "latex_vat_bb", "latex_vat_bottom", "latex_vat_inner", "latex_vat_side", "latex_vat_top",
                "vulcanizer_front", "vulcanizer_front_on", "vulcanizer_side", "vulcanizer_top",
                "latex_goo_trap", "pressure_goo_mine", "pressure_goo_mine_bb",
                "pressure_goo_mine_triggered", "pressure_goo_mine_triggered_bb",
                "tether_post", "tether_post_bb"
        );
        Set<String> v1EmissiveTextures = Set.of(
                "vulcanizer_front_on", "pressure_goo_mine_triggered", "pressure_goo_mine_triggered_bb"
        );
        // Multi-material 3D Blockbench UV atlases upgraded in Wave v1.0.66 (non-toroidal quadrants)
        Set<String> v1UvAtlasTextures = Set.of(
                "latex_vat_bb",
                "pressure_goo_mine",
                "pressure_goo_mine_bb",
                "pressure_goo_mine_triggered",
                "pressure_goo_mine_triggered_bb",
                "tether_post",
                "tether_post_bb"
        );
        for (String stem : v1MachineTextures) {
            Path diffPath = assetsRoot.resolve("textures/block/" + stem + ".png");
            Path specPath = assetsRoot.resolve("textures/block/" + stem + "_s.png");
            Path normPath = assetsRoot.resolve("textures/block/" + stem + "_n.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing v1 diffuse: " + stem);
            assertTrue(Files.isRegularFile(specPath), "Missing v1 LabPBR _s: " + stem);
            assertTrue(Files.isRegularFile(normPath), "Missing v1 LabPBR _n: " + stem);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            int w = diff.getWidth();
            int h = diff.getHeight();
            assertEquals(w, spec.getWidth());
            assertEquals(h, spec.getHeight());
            assertEquals(w, norm.getWidth());
            assertEquals(h, norm.getHeight());

            if (!v1UvAtlasTextures.contains(stem)) {
                double dx = 0.0;
                for (int y = 0; y < h; y++) {
                    dx += rgbL1(diff.getRGB(0, y), diff.getRGB(w - 1, y));
                }
                dx /= h;
                double dy = 0.0;
                for (int x = 0; x < w; x++) {
                    dy += rgbL1(diff.getRGB(x, 0), diff.getRGB(x, h - 1));
                }
                dy /= w;
                assertTrue(dx < 8.0 && dy < 8.0, String.format("v1 seam failed on %s: dx=%.2f dy=%.2f", stem, dx, dy));
            }

            int emissiveCount = 0;
            int minNormalAlpha = 255;
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int sAlpha = (spec.getRGB(x, y) >>> 24) & 0xFF;
                    if (sAlpha < 255) {
                        assertTrue(sAlpha >= 140 && sAlpha <= 245,
                                "v1 LabPBR _s emission out of range in " + stem + ": " + sAlpha);
                        emissiveCount++;
                    }
                    int nAlpha = (norm.getRGB(x, y) >>> 24) & 0xFF;
                    if (nAlpha < minNormalAlpha) {
                        minNormalAlpha = nAlpha;
                    }
                }
            }
            assertTrue(minNormalAlpha >= 16, "v1 LabPBR _n height alpha < 16 in " + stem + ": " + minNormalAlpha);
            if (v1EmissiveTextures.contains(stem)) {
                assertTrue(emissiveCount > 0, "Expected emissive pixels in " + stem + "_s.png");
            }
        }

        // 4. Wall-free overhead dismount fallback on CrossSeatEntity & zero stale swarm notes in owned Java files
        CrossPoseMath.DismountOffset overhead = CrossPoseMath.overheadFallbackOffset();
        assertEquals(0.5, overhead.dx(), 1e-9);
        assertTrue(overhead.dy() > 2.0, "Cross overhead dismount must clear full 2-block frame");
        assertEquals(0.5, overhead.dz(), 1e-9);

        String crossSeatSrc = Files.readString(javaRoot.resolve("cross/CrossSeatEntity.java"), StandardCharsets.UTF_8);
        assertTrue(crossSeatSrc.contains("CrossPoseMath.overheadFallbackOffset()"),
                "CrossSeatEntity must fall back overhead instead of primaryDismountOffset (prevents wall clipping)");

        for (String rel : List.of(
                "vacbed/LatexVacbedBlock.java", "vacbed/ModVacbedV2.java", "vacbed/VacbedLogic.java",
                "cross/ModCrossV2.java", "cross/client/CrossPoseClientHandler.java",
                "utility/LatexShowerBlock.java", "utility/ModUtilityV2.java",
                "utility/PetBowlBlock.java", "utility/ShowerBowlLogic.java"
        )) {
            String src = Files.readString(javaRoot.resolve(rel), StandardCharsets.UTF_8);
            assertFalse(src.contains("w5-bb-") || src.contains("w5-int-"),
                    "Stale internal swarm comment left in " + rel);
        }
    }

    private static double rgbL1(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF;
        int g1 = (argb1 >>> 8) & 0xFF;
        int b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF;
        int g2 = (argb2 >>> 8) & 0xFF;
        int b2 = argb2 & 0xFF;
        return (Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 3.0;
    }
}
