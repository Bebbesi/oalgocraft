package com.latexcraft.v2.tank;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.LatexV2Contracts.TankLiquidType;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.BitSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Dedicated JUnit 5 AAA lock-in suite for the v1.0.56 true multi-block cylindrical liquid tanks
 * ({@code 1x1x2} Small, {@code 2x2x2} Medium, {@code 2x2x3} Large, {@code 3x3x4} Giant) and all
 * 9 animated fluid/portal spritesheets.
 *
 * <p>Permanently locks in multi-block dimensions, capacities ({@code 16k/64k/128k/512k mB}),
 * placement origin offsets, interior &amp; ladder classification, BER frustum bounds, fall-in
 * bounds, smooth monotonic comparator scaling ({@code 0..15}), bucket &amp; bottle ({@code 250 mB})
 * I/O, {@code PushReaction.IMMOVEABLE}, null-safe {@code Capabilities.Fluid.BLOCK} delegation,
 * {@code <= 36} tank display elements, zero dead legacy files, LabPBR 1.3 {@code _s}/{@code _n}
 * maps, and exact frame-locked {@code .mcmeta} parity + toroidal seam bounds across all 27
 * animated fluid/portal texture metadata files.
 */
class CylindricalTankMultiblockTest {

    private record AnimatedFluidSpec(
            String stem,
            int frameWidth,
            int frameCount,
            int expectedFrametime,
            boolean expectedInterpolate,
            boolean emissive
    ) {}

    private static final List<AnimatedFluidSpec> ANIMATED_FLUID_SPECS = List.of(
            new AnimatedFluidSpec("black_liquid_latex_still", 32, 32, 4, true, false),
            new AnimatedFluidSpec("black_liquid_latex_flow", 64, 32, 3, true, false),
            new AnimatedFluidSpec("white_liquid_latex_still", 32, 32, 4, true, false),
            new AnimatedFluidSpec("white_liquid_latex_flow", 64, 32, 3, true, false),
            new AnimatedFluidSpec("liquid_goo_still", 32, 64, 2, false, false),
            new AnimatedFluidSpec("liquid_goo_flow", 64, 64, 2, false, false),
            new AnimatedFluidSpec("liquid_latex_still", 32, 32, 4, true, false),
            new AnimatedFluidSpec("liquid_latex_flow", 64, 32, 3, true, false),
            new AnimatedFluidSpec("latex_portal", 32, 32, 2, false, true)
    );

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> DEAD_LEGACY_MODELS = List.of(
            "latex_tank_small_bottom.json",
            "latex_tank_small_middle.json",
            "latex_tank_small_top.json",
            "latex_tank_small_fill_black_latex.json",
            "latex_tank_small_fill_white_latex.json",
            "latex_tank_small_fill_goo.json",
            "latex_tank_medium_bottom.json",
            "latex_tank_medium_middle.json",
            "latex_tank_medium_top.json",
            "latex_tank_medium_fill_black_latex.json",
            "latex_tank_medium_fill_white_latex.json",
            "latex_tank_medium_fill_goo.json",
            "latex_tank_large_bottom.json",
            "latex_tank_large_middle.json",
            "latex_tank_large_top.json",
            "latex_tank_large_fill_black.json",
            "latex_tank_large_fill_white.json",
            "latex_tank_giant_bottom.json",
            "latex_tank_giant_middle.json",
            "latex_tank_giant_top.json",
            "latex_tank_giant_fill_black.json",
            "latex_tank_giant_fill_white.json"
    );

    private static final List<String> DEAD_LEGACY_TEXTURES = List.of(
            "latex_tank_giant_bottom_trim.png",
            "latex_tank_giant_middle_trim.png",
            "latex_tank_giant_top_trim.png",
            "latex_tank_large_bottom_trim.png",
            "latex_tank_large_middle_trim.png",
            "latex_tank_large_top_trim.png",
            "latex_tank_glass.png",
            "tank_fill_black_v2.png",
            "tank_fill_white_v2.png"
    );

    private static final List<String> ACTIVE_TANK_TEXTURE_STEMS = List.of(
            "latex_tank_small_steel",
            "latex_tank_medium_steel",
            "latex_tank_large_trim",
            "latex_tank_giant_trim",
            "tank_glass_v2",
            "tank_caution_trim_v2"
    );

    private static Path projectRoot;
    private static Path assetsRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        projectRoot = candidate;
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
    }

    @Test
    void allFourTiersHaveExactMultiblockDimensionsBlockCountsAndCapacities() {
        // Small: 1x1x2 (2 blocks, 16,000 mB)
        assertEquals(1, LatexTankTier.SMALL.widthBlocks());
        assertEquals(2, LatexTankTier.SMALL.heightBlocks());
        assertEquals(2, LatexTankTier.SMALL.totalBlocks());
        assertEquals(16_000, LatexTankTier.SMALL.multiblockCapacityMb());
        assertFalse(LatexTankTier.SMALL.hasAccessLadder());
        assertFalse(LatexTankTier.SMALL.hasCatwalkCollar());

        // Medium: 2x2x2 (8 blocks, 64,000 mB)
        assertEquals(2, LatexTankTier.MEDIUM.widthBlocks());
        assertEquals(2, LatexTankTier.MEDIUM.heightBlocks());
        assertEquals(8, LatexTankTier.MEDIUM.totalBlocks());
        assertEquals(64_000, LatexTankTier.MEDIUM.multiblockCapacityMb());
        assertTrue(LatexTankTier.MEDIUM.hasAccessLadder());
        assertFalse(LatexTankTier.MEDIUM.hasCatwalkCollar());

        // Large: 2x2x3 (12 blocks, 128,000 mB)
        assertEquals(2, LatexTankTier.LARGE.widthBlocks());
        assertEquals(3, LatexTankTier.LARGE.heightBlocks());
        assertEquals(12, LatexTankTier.LARGE.totalBlocks());
        assertEquals(128_000, LatexTankTier.LARGE.multiblockCapacityMb());
        assertTrue(LatexTankTier.LARGE.hasAccessLadder());
        assertTrue(LatexTankTier.LARGE.hasCatwalkCollar());

        // Giant: 3x3x4 (36 blocks, 512,000 mB)
        assertEquals(3, LatexTankTier.GIANT.widthBlocks());
        assertEquals(4, LatexTankTier.GIANT.heightBlocks());
        assertEquals(36, LatexTankTier.GIANT.totalBlocks());
        assertEquals(512_000, LatexTankTier.GIANT.multiblockCapacityMb());
        assertTrue(LatexTankTier.GIANT.hasAccessLadder());
        assertTrue(LatexTankTier.GIANT.hasCatwalkCollar());
    }

    @Test
    void placementOriginOffsetsAlwaysContainClickedBlockAcrossAllFourDirections() {
        int[][] cardinalSteps = {{0, -1}, {0, 1}, {1, 0}, {-1, 0}};
        for (LatexTankTier tier : LatexTankTier.values()) {
            int w = tier.widthBlocks();
            for (int[] step : cardinalSteps) {
                int[] offset = tier.computeOriginOffset(step[0], step[1]);
                assertEquals(2, offset.length);
                int clickedLocalX = -offset[0];
                int clickedLocalZ = -offset[1];
                assertTrue(clickedLocalX >= 0 && clickedLocalX < w,
                        tier + " clickedLocalX out of bounds: " + clickedLocalX);
                assertTrue(clickedLocalZ >= 0 && clickedLocalZ < w,
                        tier + " clickedLocalZ out of bounds: " + clickedLocalZ);
            }

            // Interior column classification
            int interiorCount = 0;
            for (int lx = 0; lx < w; lx++) {
                for (int lz = 0; lz < w; lz++) {
                    if (tier.isInteriorColumn(lx, lz)) {
                        interiorCount++;
                    }
                }
            }
            assertEquals(tier == LatexTankTier.GIANT ? 1 : 0, interiorCount,
                    "Only 3x3 Giant tank should have a strictly interior center column");

            // Front ladder column classification
            for (int[] step : cardinalSteps) {
                int ladderCols = 0;
                for (int lx = 0; lx < w; lx++) {
                    for (int lz = 0; lz < w; lz++) {
                        if (tier.isFrontLadderColumn(lx, lz, step[0], step[1])) {
                            ladderCols++;
                        }
                    }
                }
                assertEquals(tier.hasAccessLadder() ? 1 : 0, ladderCols,
                        tier + " ladder column count mismatch");
            }
        }
    }

    @Test
    void renderBoundingBoxesStrictlyEncloseFullMultiblockVolumeAndMargins() {
        int ox = 100;
        int oy = 64;
        int oz = -40;
        for (LatexTankTier tier : LatexTankTier.values()) {
            double[] b = tier.computeRenderBounds(ox, oy, oz);
            assertEquals(6, b.length);
            assertTrue(b[0] < ox, tier + " minX must include negative frustum margin");
            assertTrue(b[1] <= oy, tier + " minY must cover floor");
            assertTrue(b[2] < oz, tier + " minZ must include negative frustum margin");
            assertTrue(b[3] >= ox + tier.widthBlocks() + 0.5, tier + " maxX must cover full width + ladder/catwalk");
            assertTrue(b[4] >= oy + tier.heightBlocks() + 0.5, tier + " maxY must cover full height + handrails");
            assertTrue(b[5] >= oz + tier.widthBlocks() + 0.5, tier + " maxZ must cover full depth + ladder/catwalk");
        }
        // Giant 3x3x4 bounding box spans > 4.5 blocks wide and > 5.0 blocks tall
        double[] giant = LatexTankTier.GIANT.computeRenderBounds(0, 0, 0);
        assertTrue((giant[3] - giant[0]) >= 4.5);
        assertTrue((giant[4] - giant[1]) >= 5.0);
        assertTrue((giant[5] - giant[2]) >= 4.5);
    }

    @Test
    void multiblockLiquidColumnRadiusHeightImmersionBucketIoAndComparator() {
        for (LatexTankTier tier : LatexTankTier.values()) {
            int cap = tier.multiblockCapacityMb();
            assertEquals(tier.widthBlocks() * 0.42f, tier.multiblockInnerRadiusBlocks(), 1e-5f);
            assertEquals(tier.widthBlocks() * 0.5f, tier.multiblockCenterXZ(), 1e-5f);

            assertEquals(0.0, tier.multiblockLiquidSurfaceY(0), 1e-9);
            double halfY = tier.multiblockLiquidSurfaceY(cap / 2);
            double fullY = tier.multiblockLiquidSurfaceY(cap);
            assertTrue(halfY > tier.multiblockMinLiquidY() && halfY < fullY);
            assertEquals(tier.multiblockMaxLiquidY(), fullY, 1e-5);
            assertTrue(fullY > tier.heightBlocks() - 0.25 && fullY < tier.heightBlocks());

            double center = tier.multiblockCenterXZ();
            assertFalse(tier.isInsideMultiblockLiquid(center, 0.5, center, 0));
            assertTrue(tier.isInsideMultiblockLiquid(center, 0.5, center, cap));
            assertTrue(tier.isInsideMultiblockLiquid(center, fullY - 0.1, center, cap));
            assertFalse(tier.isInsideMultiblockLiquid(center, fullY + 0.5, center, cap));
            assertFalse(tier.isInsideMultiblockLiquid(center + tier.widthBlocks(), 0.5, center, cap));

            // Bucket I/O & comparator scaling
            assertTrue(tier.canAcceptBucketMultiblock(TankLiquidType.EMPTY, 0, TankLiquidType.BLACK_LATEX));
            assertTrue(tier.canAcceptBucketMultiblock(TankLiquidType.BLACK_LATEX, cap - 1000, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBucketMultiblock(TankLiquidType.BLACK_LATEX, 1000, TankLiquidType.WHITE_LATEX));
            assertFalse(tier.canAcceptBucketMultiblock(TankLiquidType.BLACK_LATEX, cap, TankLiquidType.BLACK_LATEX));

            assertFalse(tier.canFillEmptyBucketMultiblock(TankLiquidType.EMPTY, 0));
            assertFalse(tier.canFillEmptyBucketMultiblock(TankLiquidType.GOO, 999));
            assertTrue(tier.canFillEmptyBucketMultiblock(TankLiquidType.GOO, 1000));

            assertEquals(0, tier.computeMultiblockComparatorSignal(0));
            assertEquals(15, tier.computeMultiblockComparatorSignal(cap));
            assertTrue(tier.ambientHumVolume() > 0.0F && tier.ambientHumVolume() <= 0.5F);
            assertTrue(tier.ambientHumPitch() >= 0.85F && tier.ambientHumPitch() <= 1.15F);
            assertTrue(tier.bubbleBurstCount() >= 1);
        }
    }

    @Test
    void zeroDeadLegacyModelsOrTexturesRemainAndActiveModelsResolveCleanly() throws IOException {
        Path blockModels = assetsRoot.resolve("models/block");
        Path blockTextures = assetsRoot.resolve("textures/block");

        for (String deadModel : DEAD_LEGACY_MODELS) {
            assertFalse(Files.exists(blockModels.resolve(deadModel)),
                    "Dead legacy tank model must be deleted: " + deadModel);
        }
        for (String deadTex : DEAD_LEGACY_TEXTURES) {
            assertFalse(Files.exists(blockTextures.resolve(deadTex)),
                    "Dead legacy tank texture must be deleted: " + deadTex);
        }

        // Verify all 4 active tank blockstates, part models, and item-display models resolve with 0 dead refs
        for (String tier : List.of("small", "medium", "large", "giant")) {
            Path bsPath = assetsRoot.resolve("blockstates/latex_tank_" + tier + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + bsPath);
            JsonObject bs = JsonParser.parseString(Files.readString(bsPath, StandardCharsets.UTF_8)).getAsJsonObject();
            assertTrue(bs.has("multipart"), "Expected universal multipart blockstate for " + tier);

            for (String suffix : List.of("", "_part")) {
                Path mPath = blockModels.resolve("latex_tank_" + tier + suffix + ".json");
                assertTrue(Files.isRegularFile(mPath), "Missing active tank model: " + mPath);
                JsonObject m = JsonParser.parseString(Files.readString(mPath, StandardCharsets.UTF_8)).getAsJsonObject();
                assertTrue(m.has("textures"), "Missing textures object in " + mPath);
                for (Map.Entry<String, JsonElement> e : m.getAsJsonObject("textures").entrySet()) {
                    String texRef = e.getValue().getAsString();
                    if (texRef.startsWith("latexcraft:")) {
                        String rel = texRef.substring("latexcraft:".length());
                        assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/" + rel + ".png")),
                                "Broken texture ref '" + texRef + "' in " + mPath.getFileName());
                    }
                }
                if (m.has("elements") && m.get("elements").isJsonArray()) {
                    JsonArray els = m.getAsJsonArray("elements");
                    assertTrue(els.size() <= 36, "Tank display model exceeds 36 elems (" + els.size() + "): " + mPath);
                    for (JsonElement el : els) {
                        JsonObject obj = el.getAsJsonObject();
                        if (obj.has("rotation")) {
                            double angle = obj.getAsJsonObject("rotation").get("angle").getAsDouble();
                            assertTrue(VALID_MC_ROTATIONS.contains(angle), "Invalid MC rotation: " + angle);
                        }
                    }
                }
            }
        }
    }

    @Test
    void everyActiveTankTextureHasValid64x64LabPbr13SpecularAndNormalMaps() throws IOException {
        Path blockTextures = assetsRoot.resolve("textures/block");
        for (String stem : ACTIVE_TANK_TEXTURE_STEMS) {
            Path colorPath = blockTextures.resolve(stem + ".png");
            Path specPath = blockTextures.resolve(stem + "_s.png");
            Path normPath = blockTextures.resolve(stem + "_n.png");

            assertTrue(Files.isRegularFile(colorPath), "Missing color texture: " + colorPath);
            assertTrue(Files.isRegularFile(specPath), "Missing LabPBR _s map: " + specPath);
            assertTrue(Files.isRegularFile(normPath), "Missing LabPBR _n map: " + normPath);

            BufferedImage color = ImageIO.read(colorPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            assertNotNull(color);
            assertNotNull(spec);
            assertNotNull(norm);

            assertEquals(64, color.getWidth(), stem + " must be 64x64 PoT");
            assertEquals(64, color.getHeight(), stem + " must be 64x64 PoT");
            assertEquals(64, spec.getWidth(), stem + "_s must match 64x64");
            assertEquals(64, spec.getHeight(), stem + "_s must match 64x64");
            assertEquals(64, norm.getWidth(), stem + "_n must match 64x64");
            assertEquals(64, norm.getHeight(), stem + "_n must match 64x64");

            // Validate LabPBR 1.3 specular F0 & normal invariants (compatible with studio smooth LabPBR recalibration)
            boolean sawMetal = false;
            boolean sawNonFlatNormal = false;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int sArgb = spec.getRGB(x, y);
                    int sAlpha = (sArgb >>> 24) & 0xFF;
                    int sGreen = (sArgb >>> 8) & 0xFF;
                    assertTrue(sAlpha > 0, stem + "_s must not use alpha=0 (LabPBR uses 255 for non-emissive)");
                    if (sGreen >= 230 && sGreen <= 254) {
                        sawMetal = true;
                    }
                    int nArgb = norm.getRGB(x, y);
                    int nRed = (nArgb >>> 16) & 0xFF;
                    int nGreen = (nArgb >>> 8) & 0xFF;
                    int nBlue = nArgb & 0xFF;
                    int nAlpha = (nArgb >>> 24) & 0xFF;
                    assertTrue(nBlue >= 64, stem + "_n B(AO) unexpectedly dark: " + nBlue);
                    assertTrue(nAlpha >= 16, stem + "_n A(height) unexpectedly zero: " + nAlpha);
                    if (Math.abs(nRed - 128) >= 2 || Math.abs(nGreen - 128) >= 2) {
                        sawNonFlatNormal = true;
                    }
                }
            }
            assertTrue(sawNonFlatNormal, stem + "_n should contain beveled/riveted normal detail");
            if (stem.contains("steel") || stem.contains("trim")) {
                assertTrue(sawMetal, stem + "_s should have LabPBR metal F0 (230..250)");
            }
        }
    }

    @Test
    void tankJavaClassesWireDiveSplashHumBubblesZeroOcclusionAndOffScreenBer() throws IOException {
        Path tankJava = projectRoot.resolve("src/main/java/com/latexcraft/v2/tank");
        String blockSrc = Files.readString(tankJava.resolve("LatexTankBlock.java"), StandardCharsets.UTF_8);
        String berSrc = Files.readString(tankJava.resolve("client/LatexTankBlockEntityRenderer.java"), StandardCharsets.UTF_8);

        assertTrue(blockSrc.contains("TANK_DIVE_SPLASH"), "LatexTankBlock must wire ModSoundsV2.TANK_DIVE_SPLASH");
        assertTrue(blockSrc.contains("TANK_HUM"), "LatexTankBlock must wire ModSoundsV2.TANK_HUM");
        assertTrue(blockSrc.contains("animateTick"), "LatexTankBlock must emit rising bubbles in animateTick");
        assertTrue(blockSrc.contains("ParticleTypes.BUBBLE_POP"), "LatexTankBlock must emit surface bubble pops");
        assertTrue(blockSrc.contains("getOcclusionShape"), "LatexTankBlock must override getOcclusionShape -> Shapes.empty()");
        assertTrue(berSrc.contains("shouldRenderOffScreen"), "BER must override shouldRenderOffScreen");
        assertTrue(berSrc.contains("getRenderBoundingBox"), "BER must override getRenderBoundingBox");
        assertTrue(berSrc.contains("renderMaxX") && berSrc.contains("renderMaxY"),
                "BER must use zero-alloc scalar render bounds for 3x3x4 Giant Tank");
    }

    @Test
    void slaveToMasterCapabilityDelegationMathCoversBottomSidesAndTopAcrossAllFourTiers() {
        int masterX = -48;
        int masterY = 70;
        int masterZ = 128;

        for (LatexTankTier tier : LatexTankTier.values()) {
            int w = tier.widthBlocks();
            int h = tier.heightBlocks();
            int checkedParts = 0;

            for (int ly = 0; ly < h; ly++) {
                for (int lx = 0; lx < w; lx++) {
                    for (int lz = 0; lz < w; lz++) {
                        int partX = masterX + lx;
                        int partY = masterY + ly;
                        int partZ = masterZ + lz;
                        int offX = masterX - partX;
                        int offY = masterY - partY;
                        int offZ = masterZ - partZ;

                        assertTrue(tier.isValidLocalCoord(lx, ly, lz),
                                tier + " local coord valid (" + lx + "," + ly + "," + lz + ")");
                        assertTrue(tier.isValidMasterOffset(offX, offY, offZ, lx, ly, lz),
                                tier + " slave offset valid for bottom/side/top");

                        int[] resolved = LatexTankTier.resolveMasterCoord(partX, partY, partZ, offX, offY, offZ);
                        assertEquals(masterX, resolved[0]);
                        assertEquals(masterY, resolved[1]);
                        assertEquals(masterZ, resolved[2]);
                        checkedParts++;
                    }
                }
            }
            assertEquals(tier.totalBlocks(), checkedParts,
                    tier + " must delegate capability cleanly across every single part");

            // Reject out-of-range or mismatched offsets
            assertFalse(tier.isValidMasterOffset(-w, 0, 0, w, 0, 0));
            assertFalse(tier.isValidMasterOffset(0, -h, 0, 0, h, 0));
            assertFalse(tier.isValidMasterOffset(-1, 0, 0, 0, 0, 0));
        }
    }

    @Test
    void nbtRoundtripSanitizationPreservesValidStateAndRejectsCorruptOffsetsOrVolumes() {
        for (LatexTankTier tier : LatexTankTier.values()) {
            int cap = tier.multiblockCapacityMb();
            int lx = tier.widthBlocks() - 1;
            int ly = tier.heightBlocks() - 1;
            int lz = tier.widthBlocks() - 1;

            // Valid assembled top-corner slave roundtrip
            LatexTankTier.SanitizedTankState valid = tier.sanitizeNbtState(
                    "white_latex", cap / 2, true, -lx, -ly, -lz, lx, ly, lz
            );
            assertEquals(TankLiquidType.WHITE_LATEX, valid.liquidType());
            assertEquals(cap / 2, valid.fillAmountMb());
            assertTrue(valid.assembled());
            assertEquals(-lx, valid.masterOffsetX());
            assertEquals(-ly, valid.masterOffsetY());
            assertEquals(-lz, valid.masterOffsetZ());
            assertEquals(lx, valid.localX());
            assertEquals(ly, valid.localY());
            assertEquals(lz, valid.localZ());

            // Oversized volume clamps strictly to tier multiblock capacity
            LatexTankTier.SanitizedTankState over = tier.sanitizeNbtState(
                    "goo", Integer.MAX_VALUE, true, 0, 0, 0, 0, 0, 0
            );
            assertEquals(TankLiquidType.GOO, over.liquidType());
            assertEquals(cap, over.fillAmountMb());
            assertTrue(over.assembled());

            // Negative / zero amount or unknown liquid resets cleanly to EMPTY
            LatexTankTier.SanitizedTankState neg = tier.sanitizeNbtState(
                    "black_latex", -500, true, 0, 0, 0, 0, 0, 0
            );
            assertEquals(TankLiquidType.EMPTY, neg.liquidType());
            assertEquals(0, neg.fillAmountMb());

            LatexTankTier.SanitizedTankState badLiquid = tier.sanitizeNbtState(
                    "not_a_real_liquid", 5000, true, 0, 0, 0, 0, 0, 0
            );
            assertEquals(TankLiquidType.EMPTY, badLiquid.liquidType());
            assertEquals(0, badLiquid.fillAmountMb());

            // Corrupt out-of-range master offset safely degrades to un-assembled (0,0,0)
            LatexTankTier.SanitizedTankState corruptOffset = tier.sanitizeNbtState(
                    "black_latex", 1000, true, -999, 42, 17, 999, 0, 0
            );
            assertFalse(corruptOffset.assembled());
            assertEquals(0, corruptOffset.masterOffsetX());
            assertEquals(0, corruptOffset.masterOffsetY());
            assertEquals(0, corruptOffset.masterOffsetZ());
        }
    }

    @Test
    void tankHardeningEnforcesImmoveablePushReactionCapabilityNullSafetySyncAndZeroAllocBer() throws IOException {
        Path tankJava = projectRoot.resolve("src/main/java/com/latexcraft/v2/tank");
        String modSrc = Files.readString(tankJava.resolve("ModTanksV2.java"), StandardCharsets.UTF_8);
        String blockSrc = Files.readString(tankJava.resolve("LatexTankBlock.java"), StandardCharsets.UTF_8);
        String beSrc = Files.readString(tankJava.resolve("LatexTankBlockEntity.java"), StandardCharsets.UTF_8);
        String berSrc = Files.readString(tankJava.resolve("client/LatexTankBlockEntityRenderer.java"), StandardCharsets.UTF_8);

        // 1. Piston immunity (MC 26.4 PushReaction.IMMOVEABLE == legacy PushReaction.BLOCK)
        assertTrue(modSrc.contains("PushReaction.IMMOVEABLE"),
                "ModTanksV2 must enforce PushReaction.IMMOVEABLE so pistons cannot shear multiblocks");
        assertTrue(blockSrc.contains("useShapeForLightOcclusion"),
                "LatexTankBlock must disable shape light occlusion");

        // 2. Capability null-safety, chunk-edge guard & invalidation
        assertTrue(modSrc.contains("!tank.isRemoved()"),
                "Capabilities.Fluid.BLOCK provider must null-guard removed tanks");
        assertTrue(beSrc.contains("resolveValidController"),
                "LatexTankBlockEntity must expose resolveValidController for null-safe capability delegation");
        assertTrue(beSrc.contains("level.isLoaded(masterPos)"),
                "Slave-to-master lookup must guard level.isLoaded(masterPos) across chunk boundaries");
        assertTrue(beSrc.contains("invalidateCapabilities"),
                "Tank lifecycle must invalidate NeoForge capability caches on formation, load, and removal");
        assertTrue(beSrc.contains("handleUpdateTag") && beSrc.contains("sanitizeNbtState"),
                "Tank BE must sanitize NBT on chunk load and multiplayer handleUpdateTag sync");

        // 3. Zero per-frame heap/trig allocations in BER
        assertTrue(berSrc.contains("STANCHION_COS") && berSrc.contains("GAUGE_DIR_X"),
                "BER must pre-cache stanchion and sight-gauge trig tables");
        assertTrue(berSrc.contains("scratchLightPos"),
                "BER must reuse MutableBlockPos for light sampling instead of allocating BlockPos per frame");
    }

    @Test
    void comparatorRedstoneOutputScalesSmoothlyAndMonotonicallyAcrossAllFourTiers() throws IOException {
        for (LatexTankTier tier : LatexTankTier.values()) {
            int cap = tier.multiblockCapacityMb();
            assertEquals(0, tier.computeMultiblockComparatorSignal(Integer.MIN_VALUE));
            assertEquals(0, tier.computeMultiblockComparatorSignal(-1));
            assertEquals(0, tier.computeMultiblockComparatorSignal(0));
            assertEquals(1, tier.computeMultiblockComparatorSignal(1),
                    tier + " 1 mB must emit comparator signal 1");
            assertEquals(8, tier.computeMultiblockComparatorSignal(cap / 2),
                    tier + " exact 50% fill must emit comparator signal 8");
            assertEquals(14, tier.computeMultiblockComparatorSignal(cap - 1),
                    tier + " (cap - 1) mB must emit 14 and never prematurely hit 15");
            assertEquals(15, tier.computeMultiblockComparatorSignal(cap),
                    tier + " 100% fill must emit comparator signal 15");
            assertEquals(15, tier.computeMultiblockComparatorSignal(Integer.MAX_VALUE));

            // Walk every bottle-sized step (250 mB) and verify monotonic non-decreasing 0..15 coverage
            BitSet observedSignals = new BitSet(16);
            int prev = 0;
            observedSignals.set(0);
            for (int mb = 0; mb <= cap; mb += LatexTankTier.BOTTLE_VOLUME_MB) {
                int sig = tier.computeMultiblockComparatorSignal(mb);
                assertTrue(sig >= 0 && sig <= 15, tier + " signal out of [0..15]: " + sig);
                assertTrue(sig >= prev, tier + " comparator regressed from " + prev + " to " + sig + " at " + mb + " mB");
                observedSignals.set(sig);
                prev = sig;
            }
            for (int level = 0; level <= 15; level++) {
                assertTrue(observedSignals.get(level),
                        tier + " comparator signal " + level + " must be reachable");
            }
        }

        // Verify BE notifies comparators on every vertical catwalk layer (dy = 0..h-1), not only dy=0
        Path bePath = projectRoot.resolve("src/main/java/com/latexcraft/v2/tank/LatexTankBlockEntity.java");
        String beSrc = Files.readString(bePath, StandardCharsets.UTF_8);
        assertTrue(beSrc.contains("for (int dy = 0; dy < h; dy++)")
                        && beSrc.contains("updateNeighbourForOutputSignal(notifyCursor, expected)"),
                "LatexTankBlockEntity must update comparator neighbors across all vertical multiblock layers");
    }

    @Test
    void bottleAndBucketIoMathAndInteractionWiringAreLockedIn() throws IOException {
        assertEquals(250, LatexTankTier.BOTTLE_VOLUME_MB);
        for (LatexTankTier tier : LatexTankTier.values()) {
            int cap = tier.multiblockCapacityMb();

            // Bottle pour (250 mB)
            assertTrue(tier.canAcceptBottleMultiblock(TankLiquidType.EMPTY, 0, TankLiquidType.BLACK_LATEX));
            assertTrue(tier.canAcceptBottleMultiblock(TankLiquidType.BLACK_LATEX, cap - 250, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBottleMultiblock(TankLiquidType.BLACK_LATEX, cap - 249, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBottleMultiblock(TankLiquidType.BLACK_LATEX, cap, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBottleMultiblock(TankLiquidType.WHITE_LATEX, 250, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBottleMultiblock(TankLiquidType.GOO, 250, TankLiquidType.BLACK_LATEX));
            assertFalse(tier.canAcceptBottleMultiblock(TankLiquidType.EMPTY, 0, TankLiquidType.EMPTY));

            // Bottle scoop (250 mB of BLACK_LATEX -> raw_latex_bottle)
            assertFalse(tier.canFillEmptyBottleMultiblock(TankLiquidType.EMPTY, 0));
            assertFalse(tier.canFillEmptyBottleMultiblock(TankLiquidType.BLACK_LATEX, 249));
            assertTrue(tier.canFillEmptyBottleMultiblock(TankLiquidType.BLACK_LATEX, 250));
            assertTrue(tier.canFillEmptyBottleMultiblock(TankLiquidType.BLACK_LATEX, cap));
            assertFalse(tier.canFillEmptyBottleMultiblock(TankLiquidType.WHITE_LATEX, 1000));
            assertFalse(tier.canFillEmptyBottleMultiblock(TankLiquidType.GOO, 1000));
        }

        // Verify LatexTankBlock wires both bucket & bottle fill/drain + splash SFX + particles + FluidUtil
        Path blockPath = projectRoot.resolve("src/main/java/com/latexcraft/v2/tank/LatexTankBlock.java");
        String blockSrc = Files.readString(blockPath, StandardCharsets.UTF_8);
        assertTrue(blockSrc.contains("RAW_LATEX_BOTTLE"), "LatexTankBlock must support raw_latex_bottle I/O");
        assertTrue(blockSrc.contains("Items.GLASS_BOTTLE"), "LatexTankBlock must support Items.GLASS_BOTTLE scoop");
        assertTrue(blockSrc.contains("ItemUtils.createFilledResult"), "LatexTankBlock must use slot-preserving ItemUtils.createFilledResult");
        assertTrue(blockSrc.contains("SoundEvents.BOTTLE_FILL") && blockSrc.contains("SoundEvents.BOTTLE_EMPTY"),
                "LatexTankBlock must play bottle fill/empty audio layered with tank splash SFX");
        assertTrue(blockSrc.contains("FluidUtil.interactWithFluidHandler"),
                "LatexTankBlock must support NeoForge Transfer API fluid containers");
        assertTrue(blockSrc.contains("spawnSplashParticles"), "LatexTankBlock must emit splash particles on I/O");
    }

    @Test
    void allNineAnimatedFluidAndPortalSpritesheetsHaveFrameLockedMcmetaLabPbrAndToroidalSeams() throws IOException {
        Path blockTextures = assetsRoot.resolve("textures/block");
        int totalMcmetaVerified = 0;

        for (AnimatedFluidSpec spec : ANIMATED_FLUID_SPECS) {
            int expectedH = spec.frameWidth() * spec.frameCount();

            Path colPath = blockTextures.resolve(spec.stem() + ".png");
            Path spcPath = blockTextures.resolve(spec.stem() + "_s.png");
            Path nrmPath = blockTextures.resolve(spec.stem() + "_n.png");
            Path colMetaPath = blockTextures.resolve(spec.stem() + ".png.mcmeta");
            Path spcMetaPath = blockTextures.resolve(spec.stem() + "_s.png.mcmeta");
            Path nrmMetaPath = blockTextures.resolve(spec.stem() + "_n.png.mcmeta");

            assertTrue(Files.isRegularFile(colPath), "Missing diffuse spritesheet: " + colPath);
            assertTrue(Files.isRegularFile(spcPath), "Missing LabPBR _s spritesheet: " + spcPath);
            assertTrue(Files.isRegularFile(nrmPath), "Missing LabPBR _n spritesheet: " + nrmPath);
            assertTrue(Files.isRegularFile(colMetaPath), "Missing diffuse .mcmeta: " + colMetaPath);
            assertTrue(Files.isRegularFile(spcMetaPath), "Missing LabPBR _s .mcmeta: " + spcMetaPath);
            assertTrue(Files.isRegularFile(nrmMetaPath), "Missing LabPBR _n .mcmeta: " + nrmMetaPath);

            // Exact byte-for-byte frame-locked .mcmeta parity across diffuse, _s, and _n
            String colMetaRaw = Files.readString(colMetaPath, StandardCharsets.UTF_8);
            String spcMetaRaw = Files.readString(spcMetaPath, StandardCharsets.UTF_8);
            String nrmMetaRaw = Files.readString(nrmMetaPath, StandardCharsets.UTF_8);
            assertEquals(colMetaRaw, spcMetaRaw, spec.stem() + "_s .mcmeta must match diffuse frame-for-frame");
            assertEquals(colMetaRaw, nrmMetaRaw, spec.stem() + "_n .mcmeta must match diffuse frame-for-frame");

            JsonObject metaJson = JsonParser.parseString(colMetaRaw).getAsJsonObject();
            assertTrue(metaJson.has("animation"), spec.stem() + " .mcmeta missing animation block");
            JsonObject anim = metaJson.getAsJsonObject("animation");
            assertEquals(spec.expectedFrametime(), anim.get("frametime").getAsInt(),
                    spec.stem() + " unexpected frametime");
            assertEquals(spec.expectedInterpolate(), anim.get("interpolate").getAsBoolean(),
                    spec.stem() + " unexpected interpolate setting (must be false when mixing LabPBR 255 & emissive)");
            totalMcmetaVerified += 3;

            // Exact image dimensions across diffuse, _s, and _n
            BufferedImage col = ImageIO.read(colPath.toFile());
            BufferedImage spc = ImageIO.read(spcPath.toFile());
            BufferedImage nrm = ImageIO.read(nrmPath.toFile());
            assertNotNull(col);
            assertNotNull(spc);
            assertNotNull(nrm);
            assertEquals(spec.frameWidth(), col.getWidth(), spec.stem() + " width mismatch");
            assertEquals(expectedH, col.getHeight(), spec.stem() + " height mismatch");
            assertEquals(col.getWidth(), spc.getWidth(), spec.stem() + "_s width mismatch");
            assertEquals(col.getHeight(), spc.getHeight(), spec.stem() + "_s height mismatch");
            assertEquals(col.getWidth(), nrm.getWidth(), spec.stem() + "_n width mismatch");
            assertEquals(col.getHeight(), nrm.getHeight(), spec.stem() + "_n height mismatch");

            // Toroidal spatial seams (< 8.0 on every frame) & wrap-around temporal seam (< 8.0)
            // For *_flow strips, also enforce exact 2x2 half-UV [0:W/2, 0:H/2] periodicity across
            // diffuse, _n, and _s (matching MC LiquidBlockRenderer's [0..0.5] quadrant sampling).
            int fw = spec.frameWidth();
            boolean isFlow = spec.stem().endsWith("_flow");
            int evalSize = isFlow ? (fw / 2) : fw;
            if (isFlow) {
                for (BufferedImage layer : List.of(col, nrm, spc)) {
                    for (int f = 0; f < spec.frameCount(); f++) {
                        int yOff = f * fw;
                        for (int y = 0; y < evalSize; y++) {
                            for (int x = 0; x < evalSize; x++) {
                                int p00 = layer.getRGB(x, yOff + y);
                                assertEquals(p00, layer.getRGB(x + evalSize, yOff + y),
                                        spec.stem() + " non-2x2 quadrant mismatch (TR) frame " + f);
                                assertEquals(p00, layer.getRGB(x, yOff + y + evalSize),
                                        spec.stem() + " non-2x2 quadrant mismatch (BL) frame " + f);
                                assertEquals(p00, layer.getRGB(x + evalSize, yOff + y + evalSize),
                                        spec.stem() + " non-2x2 quadrant mismatch (BR) frame " + f);
                            }
                        }
                    }
                }
            }

            double maxSpatialSeam = 0.0;
            for (int f = 0; f < spec.frameCount(); f++) {
                int yOff = f * fw;
                double hDiff = 0.0;
                double vDiff = 0.0;
                for (int i = 0; i < evalSize; i++) {
                    hDiff += rgbMeanAbsDiff(col.getRGB(0, yOff + i), col.getRGB(evalSize - 1, yOff + i));
                    vDiff += rgbMeanAbsDiff(col.getRGB(i, yOff), col.getRGB(i, yOff + evalSize - 1));
                }
                maxSpatialSeam = Math.max(maxSpatialSeam, Math.max(hDiff / evalSize, vDiff / evalSize));
            }
            assertTrue(maxSpatialSeam < 8.0,
                    spec.stem() + " spatial toroidal seam >= 8.0 (" + maxSpatialSeam + ")");

            double temporalDiff = 0.0;
            int lastFrameY = (spec.frameCount() - 1) * fw;
            for (int y = 0; y < evalSize; y++) {
                for (int x = 0; x < evalSize; x++) {
                    temporalDiff += rgbMeanAbsDiff(col.getRGB(x, y), col.getRGB(x, lastFrameY + y));
                }
            }
            double temporalSeam = temporalDiff / (evalSize * evalSize);
            assertTrue(temporalSeam < 8.0,
                    spec.stem() + " temporal loop seam >= 8.0 (" + temporalSeam + ")");

            // Anti-freeze live animation proof (f0 vs f_half Euclidean RGB >= 8.0) + true downward flow (+4px over 4f)
            double halfL2 = 0.0;
            int halfFrameY = (spec.frameCount() / 2) * fw;
            for (int y = 0; y < evalSize; y++) {
                for (int x = 0; x < evalSize; x++) {
                    int a0 = col.getRGB(x, y);
                    int ah = col.getRGB(x, halfFrameY + y);
                    int dr = ((a0 >>> 16) & 0xFF) - ((ah >>> 16) & 0xFF);
                    int dg = ((a0 >>> 8) & 0xFF) - ((ah >>> 8) & 0xFF);
                    int db = (a0 & 0xFF) - (ah & 0xFF);
                    halfL2 += Math.sqrt(dr * dr + dg * dg + db * db);
                }
            }
            halfL2 /= (evalSize * evalSize);
            assertTrue(halfL2 >= 8.0,
                    spec.stem() + " frozen animation (f0-fhalf L2 < 8.0): " + halfL2);
            if (isFlow) {
                int bestDx = 0;
                int bestDy = 0;
                double bestErr = Double.POSITIVE_INFINITY;
                int f4Y = 4 * fw;
                for (int dy = -evalSize / 2 + 1; dy <= evalSize / 2; dy++) {
                    for (int dx = -evalSize / 2 + 1; dx <= evalSize / 2; dx++) {
                        double err = 0.0;
                        for (int y = 0; y < evalSize; y++) {
                            int sy = Math.floorMod(y - dy, evalSize);
                            for (int x = 0; x < evalSize; x++) {
                                int sx = Math.floorMod(x - dx, evalSize);
                                err += rgbMeanAbsDiff(col.getRGB(sx, sy), col.getRGB(x, f4Y + y));
                            }
                        }
                        if (err < bestErr) {
                            bestErr = err;
                            bestDx = dx;
                            bestDy = dy;
                        }
                    }
                }
                int expectedDy = (4 * evalSize) / spec.frameCount();
                assertEquals(0, bestDx, spec.stem() + " flow must scroll vertically (dx==0)");
                assertEquals(expectedDy, bestDy,
                        spec.stem() + " flow must genuinely scroll downward (+" + expectedDy + "px over 4f)");
            }

            // LabPBR 1.3 _s & _n channel invariants across all frames
            boolean sawEmissive = false;
            boolean sawNonEmissive = false;
            boolean sawNonFlatNormal = false;
            for (int y = 0; y < expectedH; y++) {
                for (int x = 0; x < fw; x++) {
                    int sArgb = spc.getRGB(x, y);
                    int sAlpha = (sArgb >>> 24) & 0xFF;
                    int sRed = (sArgb >>> 16) & 0xFF;
                    int sGreen = (sArgb >>> 8) & 0xFF;
                    assertTrue(sAlpha > 0, spec.stem() + "_s must never use alpha=0");
                    assertTrue(sRed >= 180, spec.stem() + "_s smoothness too matte for glossy fluid/portal: " + sRed);
                    assertTrue(sGreen <= 64, spec.stem() + "_s F0 should stay dielectric: " + sGreen);
                    if (sAlpha <= 254) {
                        sawEmissive = true;
                    } else {
                        sawNonEmissive = true;
                    }

                    int nArgb = nrm.getRGB(x, y);
                    int nRed = (nArgb >>> 16) & 0xFF;
                    int nGreen = (nArgb >>> 8) & 0xFF;
                    int nBlue = nArgb & 0xFF;
                    int nAlpha = (nArgb >>> 24) & 0xFF;
                    assertTrue(nBlue >= 64, spec.stem() + "_n B(AO) too dark: " + nBlue);
                    assertTrue(nAlpha >= 16, spec.stem() + "_n A(POM) too low: " + nAlpha);
                    if (Math.abs(nRed - 128) >= 3 || Math.abs(nGreen - 128) >= 3) {
                        sawNonFlatNormal = true;
                    }
                }
            }
            if (sawEmissive && sawNonEmissive) {
                assertFalse(anim.get("interpolate").getAsBoolean(),
                        spec.stem() + " mixes LabPBR 255 & emissive pixels and must disable interpolate to avoid 255->254 strobe");
            }
            assertTrue(sawNonFlatNormal, spec.stem() + "_n must carry fluid/portal wave normal detail");
            if (spec.emissive()) {
                assertTrue(sawEmissive, spec.stem() + "_s must remain emissive");
            }
        }
        assertEquals(27, totalMcmetaVerified, "Expected all 27 frame-locked fluid/portal .mcmeta files");

        // Also lock in toroidal seam < 8.0 on rebuilt tank_caution_trim_v2.png
        BufferedImage caution = ImageIO.read(blockTextures.resolve("tank_caution_trim_v2.png").toFile());
        assertNotNull(caution);
        double cautionH = 0.0;
        double cautionV = 0.0;
        for (int i = 0; i < 64; i++) {
            cautionH += rgbMeanAbsDiff(caution.getRGB(0, i), caution.getRGB(63, i));
            cautionV += rgbMeanAbsDiff(caution.getRGB(i, 0), caution.getRGB(i, 63));
        }
        assertTrue(Math.max(cautionH / 64.0, cautionV / 64.0) < 8.0,
                "tank_caution_trim_v2.png must remain seamlessly toroidal (< 8.0)");
    }

    @Test
    void v58TankRendererUsesSolidLiquidTexturesOrderedSingleGlassShellNonDegenerateDiscsAndCleanGunmetalSteel()
            throws IOException {
        Path entityTextures = assetsRoot.resolve("textures/entity");
        List<String> requiredEntityTextures = List.of(
                "tank_liquid_black.png",
                "tank_liquid_white.png",
                "tank_liquid_goo.png",
                "tank_steel_gunmetal.png"
        );

        for (String filename : requiredEntityTextures) {
            Path texPath = entityTextures.resolve(filename);
            assertTrue(Files.isRegularFile(texPath), "Missing v1.0.58 entity texture: " + texPath);
            BufferedImage img = ImageIO.read(texPath.toFile());
            assertNotNull(img);
            assertEquals(64, img.getWidth(), filename + " must be 64x64");
            assertEquals(64, img.getHeight(), filename + " must be 64x64");

            double hSeam = 0.0;
            double vSeam = 0.0;
            for (int i = 0; i < 64; i++) {
                hSeam += rgbMeanAbsDiff(img.getRGB(0, i), img.getRGB(63, i));
                vSeam += rgbMeanAbsDiff(img.getRGB(i, 0), img.getRGB(i, 63));
            }
            assertTrue(Math.max(hSeam / 64.0, vSeam / 64.0) < 8.0,
                    filename + " must be seamlessly toroidal (< 8.0)");

            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    assertEquals(255, a, filename + " must be fully opaque for RenderTypes.entitySolid");
                    if (filename.equals("tank_steel_gunmetal.png")) {
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        assertTrue(r <= g + 4 && r <= b + 4,
                                "tank_steel_gunmetal.png must have zero pink/magenta stripes at (" + x + "," + y + ")");
                    }
                }
            }
        }

        // Verify BER Bliss Vulkan solid-liquid + order(1) single-shell glass + non-degenerate disc wiring
        Path berPath = projectRoot.resolve("src/main/java/com/latexcraft/v2/tank/client/LatexTankBlockEntityRenderer.java");
        String berSrc = Files.readString(berPath, StandardCharsets.UTF_8);

        assertFalse(berSrc.contains("ProceduralLatexTextures"),
                "BER must NOT bind rope texture ProceduralLatexTextures.CORD_BASE for tank liquid");
        assertFalse(berSrc.contains("CORD_BASE"),
                "BER must NOT reference CORD_BASE");
        assertFalse(berSrc.contains("latex_tank_large_trim") || berSrc.contains("latex_tank_giant_trim"),
                "BER must NOT bind pink-striped latex_tank_{large,giant}_trim textures");

        assertTrue(berSrc.contains("textures/entity/tank_liquid_black.png"));
        assertTrue(berSrc.contains("textures/entity/tank_liquid_white.png"));
        assertTrue(berSrc.contains("textures/entity/tank_liquid_goo.png"));
        assertTrue(berSrc.contains("textures/entity/tank_steel_gunmetal.png"));
        assertTrue(berSrc.contains("RenderTypes.entitySolid(liquidTex)"),
                "Tank liquid must render on RenderTypes.entitySolid(liquidTex) so depth is written before glass");
        assertTrue(berSrc.contains("collector.order(1).submitCustomGeometry")
                        && berSrc.contains("RenderTypes.entityTranslucent(TEX_GLASS)"),
                "Outer containment glass must render at collector.order(1) using RenderTypes.entityTranslucent(TEX_GLASS)");
        assertTrue(berSrc.contains("GLASS_OUTER_ALPHA = 52"),
                "Containment glass must use subtle ~52/255 alpha");

        // Verify emitGlassShell renders ONLY a single outer cylinder shell (zero redundant inner glass shell!)
        int glassStart = berSrc.indexOf("private static void emitGlassShell(");
        int glassEnd = berSrc.indexOf("private static void emitCylinderBand(", glassStart);
        assertTrue(glassStart > 0 && glassEnd > glassStart);
        String glassBody = berSrc.substring(glassStart, glassEnd);
        int firstBand = glassBody.indexOf("emitCylinderBand(");
        assertTrue(firstBand > 0, "emitGlassShell must emit outer glass cylinder");
        assertEquals(-1, glassBody.indexOf("emitCylinderBand(", firstBand + 1),
                "emitGlassShell must emit ONLY a single outer glass shell (no redundant inner glass)");

        // Verify non-degenerate kite quads (i += 2) and bottom liquid disc
        assertTrue(berSrc.contains("for (int i = 0; i < SEGMENTS; i += 2)"),
                "Top meniscus and filled discs must use non-degenerate kite quads (zero duplicate center vertices)");
        assertTrue(berSrc.contains("emitFilledDisk(pose, mat, consumer, cx, cz, radius, minY, -1.0f"),
                "Liquid column must emit a non-degenerate bottom disc");
    }

    private static double rgbMeanAbsDiff(int argbA, int argbB) {
        int dr = Math.abs(((argbA >>> 16) & 0xFF) - ((argbB >>> 16) & 0xFF));
        int dg = Math.abs(((argbA >>> 8) & 0xFF) - ((argbB >>> 8) & 0xFF));
        int db = Math.abs((argbA & 0xFF) - (argbB & 0xFF));
        return (dr + dg + db) / 3.0;
    }
}
