package com.latexcraft.v3.fluid;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.fluid.FluidMath;
import com.latexcraft.fluid.LiquidLatexFluidType;
import com.latexcraft.v2.fluid.BlackLiquidLatexFluid;
import com.latexcraft.v2.fluid.LiquidGooFluid;
import com.latexcraft.v2.fluid.V2LiquidBlock;
import com.latexcraft.v2.fluid.WhiteLiquidLatexFluid;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 test suite verifying:
 * <ol>
 *   <li>Reduced slowdown &amp; smooth fluid mobility (~72-82% walk speed, zero cobweb lock) in
 *       v1 Liquid Latex and v2 Black/White Liquid Latex &amp; Liquid Goo.</li>
 *   <li>Molten Black Latex Lava physics, vulcanizing damage &amp; Rubber-Steel / Latex Sovereign
 *       armor mitigation, solidification reactions, high-energy fuel spec, and sound throttling.</li>
 *   <li>Dedicated-server side safety, MC 26.4 assets/tags/fragment parity, LabPBR 1.3 emissive
 *       cracks, and mathematical 3x3 spatial + temporal animation seamlessness.</li>
 * </ol>
 */
class MoltenLatexAndViscosityTest {

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateProjectDirectories() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        projectRoot = candidate;
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = projectRoot.resolve("src/main/resources/data");
    }

    // -------------------------------------------------------------------------
    // 1. Liquid Latex & Liquid Goo Reduced Slowdown / Fluidity Invariants
    // -------------------------------------------------------------------------

    @Test
    void liquidLatexAndLiquidGooMoveSmoothlyWithoutCobwebLock() throws IOException {
        double v1LatexRel = MoltenLatexMath.computeRelativeWalkSpeed(
                LiquidLatexFluidType.SWIM_ACCELERATION, LiquidLatexFluidType.HORIZONTAL_DAMPING);
        double blackLatexRel = MoltenLatexMath.computeRelativeWalkSpeed(
                BlackLiquidLatexFluid.SWIM_ACCELERATION, BlackLiquidLatexFluid.HORIZONTAL_DAMPING);
        double whiteLatexRel = MoltenLatexMath.computeRelativeWalkSpeed(
                WhiteLiquidLatexFluid.SWIM_ACCELERATION, WhiteLiquidLatexFluid.HORIZONTAL_DAMPING);
        double liquidGooRel = MoltenLatexMath.computeRelativeWalkSpeed(
                LiquidGooFluid.SWIM_ACCELERATION, LiquidGooFluid.HORIZONTAL_DAMPING);

        // Requirement 1: liquid latex & liquid goo move smoothly around ~72-84% normal walking speed
        assertTrue(v1LatexRel >= 0.72 && v1LatexRel <= 0.85,
                "v1 liquid_latex relative speed out of smooth [72%-85%] band: " + v1LatexRel);
        assertTrue(blackLatexRel >= 0.72 && blackLatexRel <= 0.85,
                "black_liquid_latex relative speed out of smooth [72%-85%] band: " + blackLatexRel);
        assertTrue(whiteLatexRel >= 0.72 && whiteLatexRel <= 0.85,
                "white_liquid_latex relative speed out of smooth [72%-85%] band: " + whiteLatexRel);
        assertTrue(liquidGooRel >= 0.72 && liquidGooRel <= 0.80,
                "liquid_goo relative speed out of smooth [72%-80%] band: " + liquidGooRel);

        // Liquid Goo stays subtly thicker than Liquid Latex while still responsive
        assertTrue(liquidGooRel < blackLatexRel,
                "liquid_goo should remain slightly denser than black_liquid_latex");

        // Drag constants significantly increased from legacy cobweb-like values (0.42..0.58)
        assertTrue(LiquidLatexFluidType.VISCOSITY_DRAG >= 0.78f);
        assertTrue(BlackLiquidLatexFluid.VISCOSITY_DRAG >= 0.80f);
        assertTrue(WhiteLiquidLatexFluid.VISCOSITY_DRAG >= 0.78f);
        assertTrue(LiquidGooFluid.VISCOSITY_DRAG >= 0.72f);

        // Sprint multiplier boosts movement smoothly in all 4 fluids
        assertTrue(LiquidLatexFluidType.SPRINT_SWIM_MULTIPLIER > 1.10f);
        assertTrue(BlackLiquidLatexFluid.SPRINT_SWIM_MULTIPLIER > 1.10f);
        assertTrue(WhiteLiquidLatexFluid.SPRINT_SWIM_MULTIPLIER > 1.10f);
        assertTrue(LiquidGooFluid.SPRINT_SWIM_MULTIPLIER > 1.10f);

        // V2LiquidBlock must NOT apply cobweb makeStuckInBlock or Slowness II drag traps
        assertFalse(V2LiquidBlock.APPLIES_COBWEB_STUCK_DRAG,
                "V2LiquidBlock must not apply cobweb-style makeStuckInBlock stalling");
        assertEquals(0, V2LiquidBlock.GOO_SLOWNESS_DURATION_TICKS,
                "V2LiquidBlock liquid_goo Slowness II trap must be disabled");

        String v2BlockSource = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v2/fluid/V2LiquidBlock.java"),
                StandardCharsets.UTF_8);
        assertFalse(v2BlockSource.contains("entity.makeStuckInBlock("),
                "V2LiquidBlock must not call entity.makeStuckInBlock");
        assertFalse(v2BlockSource.contains("MobEffects.SLOWNESS"),
                "V2LiquidBlock must not inflict Slowness II in liquid_goo");

        // FluidMath viscous motion remains finite, buoyant, and responsive
        double[] jump = FluidMath.computeViscousMotion(0.1, 0.0, 0.0, 0.08, true, false);
        double[] neutral = FluidMath.computeViscousMotion(0.1, 0.0, 0.0, 0.08, false, false);
        assertTrue(jump[1] > neutral[1] && jump[0] > 0.07);
    }

    // -------------------------------------------------------------------------
    // 2. Molten Black Latex Lava Physics, Armor Mitigation, Reactions & Fuel
    // -------------------------------------------------------------------------

    @Test
    void moltenLatexIdsPhysicsFlowAndFuelInvariants() {
        assertEquals("molten_latex", MoltenLatexIds.MOLTEN_LATEX);
        assertEquals("molten_latex_flowing", MoltenLatexIds.MOLTEN_LATEX_FLOWING);
        assertEquals("molten_latex_block", MoltenLatexIds.MOLTEN_LATEX_BLOCK);
        assertEquals("molten_latex_bucket", MoltenLatexIds.MOLTEN_LATEX_BUCKET);
        for (String id : List.of(
                MoltenLatexIds.MOLTEN_LATEX,
                MoltenLatexIds.MOLTEN_LATEX_FLOWING,
                MoltenLatexIds.MOLTEN_LATEX_BLOCK,
                MoltenLatexIds.MOLTEN_LATEX_BUCKET)) {
            assertTrue(MoltenLatexIds.isValidPath(id), "Invalid ID: " + id);
        }

        // Dramatic slow volcanic flow (slower than liquid latex 18, slightly livelier than lava 30)
        assertTrue(MoltenLatexFluidType.FLOW_TICK_DELAY >= 22 && MoltenLatexFluidType.FLOW_TICK_DELAY <= 30);
        assertEquals(14, MoltenLatexFluidType.LIGHT_EMISSION);

        // Faster/smoother than vanilla lava (~18% walk) and cobwebs (~15%), yet denser than liquid goo
        double moltenRel = MoltenLatexMath.computeRelativeWalkSpeed(
                MoltenLatexFluidType.SWIM_ACCELERATION, MoltenLatexFluidType.HORIZONTAL_DAMPING);
        double gooRel = MoltenLatexMath.computeRelativeWalkSpeed(
                LiquidGooFluid.SWIM_ACCELERATION, LiquidGooFluid.HORIZONTAL_DAMPING);
        assertTrue(moltenRel >= 0.44 && moltenRel <= 0.62,
                "Molten latex relative speed should be ~44-62% walk speed: " + moltenRel);
        assertTrue(moltenRel < gooRel, "Molten latex should feel heavier than liquid goo");

        // Motion solver sanity & NaN resilience
        double[] neutral = MoltenLatexMath.computeMoltenMotion(1.0, 0.0, -1.0, 0.08, false, false);
        double[] jumping = MoltenLatexMath.computeMoltenMotion(0.0, 0.0, 0.0, 0.08, true, false);
        double[] sneaking = MoltenLatexMath.computeMoltenMotion(0.0, 0.0, 0.0, 0.08, false, true);
        assertEquals(MoltenLatexFluidType.HORIZONTAL_DAMPING, neutral[0], 1e-6);
        assertEquals(-MoltenLatexFluidType.HORIZONTAL_DAMPING, neutral[2], 1e-6);
        assertTrue(jumping[1] > neutral[1]);
        assertTrue(sneaking[1] < neutral[1]);
        for (double v : MoltenLatexMath.computeMoltenMotion(Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY, Double.NaN, false, false)) {
            assertTrue(Double.isFinite(v));
        }

        // High-energy bucket fuel: higher than vanilla lava bucket (20,000 ticks / 100 items) and fits 16-bit sync
        assertEquals(24_000, MoltenLatexFluidType.BUCKET_BURN_TIME_TICKS);
        assertTrue(MoltenLatexFluidType.BUCKET_BURN_TIME_TICKS > 20_000);
        assertTrue(MoltenLatexFluidType.BUCKET_BURN_TIME_TICKS <= Short.MAX_VALUE);
        assertEquals(120, MoltenLatexMath.computeFuelSmeltItems(MoltenLatexFluidType.BUCKET_BURN_TIME_TICKS));
        assertTrue(MoltenLatexFluidType.BUCKET_COOK_SPEED_MULTIPLIER >= 1.0f);
    }

    @Test
    void vulcanizingDamageMitigatesWithRubberSteelAndLatexSovereignArmor() {
        float base = MoltenLatexFluidType.BASE_VULCANIZING_DAMAGE;
        float unarmored = MoltenLatexMath.computeVulcanizingDamage(base, 0, 0, false, false);
        float rs2 = MoltenLatexMath.computeVulcanizingDamage(base, 2, 0, false, false);
        float rs4 = MoltenLatexMath.computeVulcanizingDamage(base, 4, 0, false, false);
        float sov2 = MoltenLatexMath.computeVulcanizingDamage(base, 0, 2, false, false);
        float sov4 = MoltenLatexMath.computeVulcanizingDamage(base, 0, 4, false, false);
        float fireRes = MoltenLatexMath.computeVulcanizingDamage(base, 0, 0, true, false);
        float immune = MoltenLatexMath.computeVulcanizingDamage(base, 0, 0, false, true);

        assertEquals(base, unarmored, 1e-5f);
        assertTrue(rs2 < unarmored && rs4 < rs2, "Rubber-Steel armor must reduce molten latex damage monotonically");
        assertTrue(sov2 < rs2 && sov4 < rs4, "Latex Sovereign armor must provide stronger heat protection than Rubber-Steel");
        assertEquals(base * 0.40f, rs4, 1e-4f, "Full 4-piece Rubber-Steel set gives 60% vulcanizing damage reduction");
        assertEquals(base * 0.18f, sov4, 1e-4f, "Full 4-piece Latex Sovereign set gives 82% vulcanizing damage reduction");
        assertEquals(0.0f, fireRes, 1e-6f);
        assertEquals(0.0f, immune, 1e-6f);

        // Ignition shortening & full Sovereign flame prevention
        float ignUnarmored = MoltenLatexMath.computeIgniteSeconds(0, 0, false, false);
        float ignRs4 = MoltenLatexMath.computeIgniteSeconds(4, 0, false, false);
        float ignSov4 = MoltenLatexMath.computeIgniteSeconds(0, 4, false, false);
        assertTrue(ignRs4 > 0.0f && ignRs4 < ignUnarmored);
        assertEquals(0.0f, ignSov4, 1e-6f, "Full Latex Sovereign set prevents molten latex ignition");
    }

    @Test
    void coolingReactionsAndNonSpammyAudioThrottleWorkDeterministically() {
        assertEquals(MoltenLatexMath.ReactionOutcome.VULCANIZED_BASALT,
                MoltenLatexMath.resolveFluidReaction(true, MoltenLatexMath.FluidContactKind.WATER));
        assertEquals(MoltenLatexMath.ReactionOutcome.VULCANIZED_COBBLE,
                MoltenLatexMath.resolveFluidReaction(false, MoltenLatexMath.FluidContactKind.WATER));
        assertEquals(MoltenLatexMath.ReactionOutcome.VULCANIZED_BASALT,
                MoltenLatexMath.resolveFluidReaction(true, MoltenLatexMath.FluidContactKind.LIQUID_LATEX));
        assertEquals(MoltenLatexMath.ReactionOutcome.VULCANIZED_COBBLE,
                MoltenLatexMath.resolveFluidReaction(false, MoltenLatexMath.FluidContactKind.LIQUID_LATEX));
        assertEquals(MoltenLatexMath.ReactionOutcome.CRIMSON_RESIN_STONE,
                MoltenLatexMath.resolveFluidReaction(true, MoltenLatexMath.FluidContactKind.LIQUID_GOO));
        assertEquals(MoltenLatexMath.ReactionOutcome.VULCANIZED_COBBLE,
                MoltenLatexMath.resolveFluidReaction(false, MoltenLatexMath.FluidContactKind.LIQUID_GOO));
        assertEquals(MoltenLatexMath.ReactionOutcome.NONE,
                MoltenLatexMath.resolveFluidReaction(true, MoltenLatexMath.FluidContactKind.OTHER));

        // Ambient sound rate limiting & gentle bounded volume
        assertTrue(MoltenLatexFluidType.AMBIENT_SOUND_MIN_INTERVAL_MS >= 1_500L);
        assertTrue(MoltenLatexFluidType.AMBIENT_SOUND_BASE_VOLUME + MoltenLatexFluidType.AMBIENT_SOUND_VOLUME_SPREAD <= 0.35f);
        assertTrue(MoltenLatexMath.shouldPlayAmbientSound(Long.MIN_VALUE, 1000L, 1800L));
        assertFalse(MoltenLatexMath.shouldPlayAmbientSound(1000L, 2500L, 1800L));
        assertTrue(MoltenLatexMath.shouldPlayAmbientSound(1000L, 2800L, 1800L));

        assertTrue(MoltenLatexMath.shouldTriggerDebounced(null, 10L, 14L));
        assertFalse(MoltenLatexMath.shouldTriggerDebounced(10L, 20L, 14L));
        assertTrue(MoltenLatexMath.shouldTriggerDebounced(10L, 24L, 14L));
    }

    // -------------------------------------------------------------------------
    // 3. Dedicated-Server Safety, Assets, Tags, Fragment & Seamless Texture QA
    // -------------------------------------------------------------------------

    @Test
    void commonV3FluidClassesContainZeroClientImports() throws IOException {
        Path v3FluidDir = projectRoot.resolve("src/main/java/com/latexcraft/v3/fluid");
        try (Stream<Path> files = Files.list(v3FluidDir)) {
            List<Path> javaFiles = files.filter(p -> p.toString().endsWith(".java")).toList();
            assertTrue(javaFiles.size() >= 7, "Expected >=7 common v3 fluid classes");
            for (Path f : javaFiles) {
                String src = Files.readString(f, StandardCharsets.UTF_8);
                assertFalse(src.contains("net.minecraft.client."), "Client import leaked in " + f.getFileName());
                assertFalse(src.contains("com.mojang.blaze3d."), "Blaze3D import leaked in " + f.getFileName());
                assertFalse(src.contains("com.latexcraft.v3.fluid.client."), "Client subpackage ref in " + f.getFileName());
            }
        }
        assertTrue(Files.isRegularFile(v3FluidDir.resolve("client/MoltenLatexFluidClient.java")),
                "MoltenLatexFluidClient must live in .client. subpackage");
    }

    @Test
    void moltenLatexAssetsTagsAndV3FragmentAreCompleteWithBilingualParity() throws IOException {
        // Blockstate, block model, MC 26.4 item def, item model, bucket PNG
        assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/molten_latex_block.json")));
        assertTrue(Files.isRegularFile(assetsRoot.resolve("models/block/molten_latex_block.json")));
        assertTrue(Files.isRegularFile(assetsRoot.resolve("items/molten_latex_bucket.json")));
        assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/molten_latex_bucket.json")));
        assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/item/molten_latex_bucket.png")));

        // Fluid & bucket tags (molten_latex must NOT pollute cold c:latex tag!)
        Path modTag = dataRoot.resolve("latexcraft/tags/fluid/molten_latex.json");
        Path commonTag = dataRoot.resolve("c/tags/fluid/molten_latex.json");
        Path bucketTag = dataRoot.resolve("c/tags/item/buckets/molten_latex.json");
        assertTrue(Files.isRegularFile(modTag));
        assertTrue(Files.isRegularFile(commonTag));
        assertTrue(Files.isRegularFile(bucketTag));

        JsonObject cLatexTag = JsonParser.parseString(
                Files.readString(dataRoot.resolve("c/tags/fluid/latex.json"), StandardCharsets.UTF_8)).getAsJsonObject();
        JsonArray cLatexVals = cLatexTag.getAsJsonArray("values");
        for (int i = 0; i < cLatexVals.size(); i++) {
            assertFalse(cLatexVals.get(i).getAsString().contains("molten_latex"),
                    "molten_latex must not be added to cold #c:latex fluid tag");
        }

        // V3 fragment validation & 100% en_us <-> it_it key parity
        Path fragPath = projectRoot.resolve("tools/v3_fragments/lc1_molten_fluid.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing tools/v3_fragments/lc1_molten_fluid.json");
        byte[] raw = Files.readAllBytes(fragPath);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "Fragment must be UTF-8 without BOM");
        JsonObject frag = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals("lc1-molten-fluid", frag.get("worker").getAsString());
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(Set.copyOf(langEn.keySet()), Set.copyOf(langIt.keySet()),
                "lang_en and lang_it keys in lc1_molten_fluid.json must match 1:1");
        assertTrue(langEn.size() >= 6);
    }

    @Test
    void moltenLatexAnimatedTexturesAre3x3SeamlessLoopingWithLabPbrEmissiveCracks() throws IOException {
        for (String base : List.of("molten_latex_still", "molten_latex_flow")) {
            boolean isFlow = base.endsWith("_flow");
            int expectedW = isFlow ? 64 : 32;
            for (String suffix : List.of("", "_n", "_s")) {
                Path png = assetsRoot.resolve("textures/block/" + base + suffix + ".png");
                Path mcmeta = assetsRoot.resolve("textures/block/" + base + suffix + ".png.mcmeta");
                assertTrue(Files.isRegularFile(png), "Missing texture: " + png);
                assertTrue(Files.isRegularFile(mcmeta), "Missing mcmeta: " + mcmeta);

                JsonObject metaJson = JsonParser.parseString(
                        Files.readString(mcmeta, StandardCharsets.UTF_8)).getAsJsonObject();
                JsonObject anim = metaJson.getAsJsonObject("animation");
                assertNotNull(anim, "Missing animation block in " + mcmeta);
                int expectedFrametime = isFlow ? 2 : 3;
                assertEquals(expectedFrametime, anim.get("frametime").getAsInt(),
                        "Molten latex must use silky 64-frame frametime=" + expectedFrametime + " in " + base + suffix);
                assertFalse(anim.get("interpolate").getAsBoolean(),
                        "Molten latex must set interpolate=false to prevent LabPBR 1.3 alpha 255->254 emission strobe in "
                                + base + suffix);

                BufferedImage img = ImageIO.read(png.toFile());
                assertNotNull(img, "Unreadable PNG: " + png);
                int w = img.getWidth();
                int h = img.getHeight();
                assertEquals(expectedW, w, "Expected " + expectedW + "px width for " + base + suffix);
                assertEquals(0, h % w, "Strip height must be multiple of frame width for " + base + suffix);
                int frames = h / w;
                assertEquals(64, frames, "Expected 64 sub-pixel animation frames for " + base + suffix);

                if (isFlow) {
                    verifyExact2x2HalfUvPeriodicity(img, w, frames, base + suffix);
                }
                if (suffix.isEmpty()) {
                    verifyAlbedoSeamlessAndLoop(img, w, frames, isFlow, base);
                } else if (suffix.equals("_s")) {
                    verifyLabPbrEmissiveCracks(img, base + suffix);
                }
            }
        }
    }

    private static void verifyExact2x2HalfUvPeriodicity(BufferedImage img, int size, int frames, String label) {
        int half = size / 2;
        for (int f = 0; f < frames; f++) {
            int y0 = f * size;
            for (int y = 0; y < half; y++) {
                for (int x = 0; x < half; x++) {
                    int p00 = img.getRGB(x, y0 + y);
                    assertEquals(p00, img.getRGB(x + half, y0 + y),
                            label + " frame " + f + " top-right quadrant mismatch at (" + x + "," + y + ")");
                    assertEquals(p00, img.getRGB(x, y0 + y + half),
                            label + " frame " + f + " bottom-left quadrant mismatch at (" + x + "," + y + ")");
                    assertEquals(p00, img.getRGB(x + half, y0 + y + half),
                            label + " frame " + f + " bottom-right quadrant mismatch at (" + x + "," + y + ")");
                }
            }
        }
    }

    private static void verifyAlbedoSeamlessAndLoop(
            BufferedImage img, int frameSize, int frames, boolean halfUvSubtile, String label) {
        int evalSize = halfUvSubtile ? (frameSize / 2) : frameSize;
        double sumH = 0.0;
        double sumV = 0.0;
        double maxEmpH = 0.0;
        double maxEmpV = 0.0;
        double sumStep = 0.0;

        for (int f = 0; f < frames; f++) {
            int y0 = f * frameSize;
            double[] colDiffs = new double[evalSize - 1];
            double intDx = 0.0;
            for (int x = 0; x < evalSize - 1; x++) {
                double d = 0.0;
                for (int y = 0; y < evalSize; y++) {
                    d += rgbDist(img.getRGB(x, y0 + y), img.getRGB(x + 1, y0 + y));
                }
                colDiffs[x] = d / evalSize;
                intDx += colDiffs[x];
            }
            double[] rowDiffs = new double[evalSize - 1];
            double intDy = 0.0;
            for (int y = 0; y < evalSize - 1; y++) {
                double d = 0.0;
                for (int x = 0; x < evalSize; x++) {
                    d += rgbDist(img.getRGB(x, y0 + y), img.getRGB(x, y0 + y + 1));
                }
                rowDiffs[y] = d / evalSize;
                intDy += rowDiffs[y];
            }
            double seamDx = 0.0;
            for (int y = 0; y < evalSize; y++) {
                seamDx += rgbDist(img.getRGB(evalSize - 1, y0 + y), img.getRGB(0, y0 + y));
            }
            seamDx /= evalSize;

            double seamDy = 0.0;
            for (int x = 0; x < evalSize; x++) {
                seamDy += rgbDist(img.getRGB(x, y0 + evalSize - 1), img.getRGB(x, y0));
            }
            seamDy /= evalSize;

            java.util.Arrays.sort(colDiffs);
            java.util.Arrays.sort(rowDiffs);
            double p90Col = colDiffs[(int) Math.floor(0.90 * (colDiffs.length - 1))];
            double p90Row = rowDiffs[(int) Math.floor(0.90 * (rowDiffs.length - 1))];

            sumH += seamDx / Math.max(intDx / (evalSize - 1), 1.0);
            sumV += seamDy / Math.max(intDy / (evalSize - 1), 1.0);
            maxEmpH = Math.max(maxEmpH, seamDx / Math.max(p90Col, 1.0));
            maxEmpV = Math.max(maxEmpV, seamDy / Math.max(p90Row, 1.0));

            if (f < frames - 1) {
                sumStep += frameDiff(img, frameSize, evalSize, f, f + 1);
            }
        }

        double meanH = sumH / frames;
        double meanV = sumV / frames;
        double avgStep = sumStep / Math.max(frames - 1, 1);
        double wrapDiff = frameDiff(img, frameSize, evalSize, frames - 1, 0);
        double loopRatio = wrapDiff / Math.max(avgStep, 1.0);

        double halfDiff = frameDiff(img, frameSize, evalSize, 0, frames / 2);

        assertTrue(meanH <= 1.20, label + " mean H-seam ratio too high: " + meanH);
        assertTrue(meanV <= 1.20, label + " mean V-seam ratio too high: " + meanV);
        assertTrue(maxEmpH <= 1.35, label + " worst-frame P90 H-seam ratio too high: " + maxEmpH);
        assertTrue(maxEmpV <= 1.35, label + " worst-frame P90 V-seam ratio too high: " + maxEmpV);
        assertTrue(loopRatio >= 0.70 && loopRatio <= 1.35,
                label + " temporal loop ratio out of [0.70..1.35]: " + loopRatio);
        assertTrue(halfDiff >= 10.0, label + " frozen animation (f0-f16 < 10.0): " + halfDiff);
        if (halfUvSubtile) {
            // Verify true 0.5 px/frame downward advection (+2 px over 4 frames, +4 px over 8 frames, dx == 0)
            int expectedDy4 = (4 * evalSize) / frames;
            int[] bestShift4 = findBestScrollShift(img, frameSize, evalSize, 0, 4);
            assertEquals(0, bestShift4[0], label + " flow must scroll vertically (dx==0)");
            assertEquals(expectedDy4, bestShift4[1],
                    label + " flow must genuinely scroll downward (+" + expectedDy4 + "px over 4 frames)");
            int expectedDy8 = (8 * evalSize) / frames;
            int[] bestShift8 = findBestScrollShift(img, frameSize, evalSize, 0, 8);
            assertEquals(0, bestShift8[0], label + " flow must scroll vertically (dx==0 over 8f)");
            assertEquals(expectedDy8, bestShift8[1],
                    label + " flow must genuinely scroll downward (+" + expectedDy8 + "px over 8 frames)");
        }
    }

    private static int[] findBestScrollShift(BufferedImage img, int frameSize, int evalSize, int fA, int fB) {
        int yA = fA * frameSize;
        int yB = fB * frameSize;
        int bestDx = 0;
        int bestDy = 0;
        double bestErr = Double.POSITIVE_INFINITY;
        for (int dy = -evalSize / 2 + 1; dy <= evalSize / 2; dy++) {
            for (int dx = -evalSize / 2 + 1; dx <= evalSize / 2; dx++) {
                double err = 0.0;
                for (int y = 0; y < evalSize; y++) {
                    int sy = Math.floorMod(y - dy, evalSize);
                    for (int x = 0; x < evalSize; x++) {
                        int sx = Math.floorMod(x - dx, evalSize);
                        err += rgbDist(img.getRGB(sx, yA + sy), img.getRGB(x, yB + y));
                    }
                }
                if (err < bestErr) {
                    bestErr = err;
                    bestDx = dx;
                    bestDy = dy;
                }
            }
        }
        return new int[]{bestDx, bestDy};
    }

    private static void verifyLabPbrEmissiveCracks(BufferedImage specImg, String label) {
        int total = specImg.getWidth() * specImg.getHeight();
        int emissiveCount = 0;
        int nonEmissiveCount = 0;
        int strongEmissiveCount = 0;
        for (int y = 0; y < specImg.getHeight(); y++) {
            for (int x = 0; x < specImg.getWidth(); x++) {
                int a = (specImg.getRGB(x, y) >>> 24) & 0xFF;
                if (a == 255) {
                    nonEmissiveCount++;
                } else if (a > 0) {
                    emissiveCount++;
                    if (a >= 180) {
                        strongEmissiveCount++;
                    }
                }
            }
        }
        double nonEmPct = nonEmissiveCount / (double) total;
        double emPct = emissiveCount / (double) total;
        assertTrue(nonEmPct >= 0.72, label + " should keep >=72% non-emissive pitch-black crust, got " + nonEmPct);
        assertTrue(emPct >= 0.16 && emPct <= 0.28, label + " emissive vein coverage out of [16%-28%]: " + emPct);
        assertTrue(strongEmissiveCount > 0, label + " must contain strong glowing emissive cracks (A>=180)");
    }

    private static double frameDiff(BufferedImage img, int frameSize, int evalSize, int f1, int f2) {
        double sum = 0.0;
        int y1 = f1 * frameSize;
        int y2 = f2 * frameSize;
        for (int y = 0; y < evalSize; y++) {
            for (int x = 0; x < evalSize; x++) {
                sum += rgbDist(img.getRGB(x, y1 + y), img.getRGB(x, y2 + y));
            }
        }
        return sum / (evalSize * evalSize);
    }

    private static double rgbDist(int argb1, int argb2) {
        int dr = ((argb1 >> 16) & 0xFF) - ((argb2 >> 16) & 0xFF);
        int dg = ((argb1 >> 8) & 0xFF) - ((argb2 >> 8) & 0xFF);
        int db = (argb1 & 0xFF) - (argb2 & 0xFF);
        return Math.sqrt(dr * dr + dg * dg + db * db);
    }
}
