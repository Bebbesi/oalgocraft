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
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Dedicated JUnit 5 verification suite for the Wave 1/2 true multi-block cylindrical liquid tanks
 * ({@code 1x1x2} Small, {@code 2x2x2} Medium, {@code 2x2x3} Large, {@code 3x3x4} Giant).
 *
 * <p>Validates multi-block dimensions, capacities, placement origin offsets, interior &amp; ladder
 * column classification, BER frustum bounding boxes, fall-in liquid bounds, zero dead legacy models
 * or textures, LabPBR 1.3 {@code _s}/{@code _n} maps, and sound/bubble/occlusion wiring.
 */
class CylindricalTankMultiblockTest {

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

            // Validate LabPBR 1.3 specular F0 & emission invariants
            boolean sawMetal = false;
            boolean sawEmissive = false;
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
                    if (sAlpha >= 1 && sAlpha <= 254) {
                        sawEmissive = true;
                    }
                    int nArgb = norm.getRGB(x, y);
                    int nRed = (nArgb >>> 16) & 0xFF;
                    int nGreen = (nArgb >>> 8) & 0xFF;
                    int nBlue = nArgb & 0xFF;
                    int nAlpha = (nArgb >>> 24) & 0xFF;
                    assertTrue(nBlue >= 64, stem + "_n B(AO) unexpectedly dark: " + nBlue);
                    assertTrue(nAlpha >= 16, stem + "_n A(height) unexpectedly zero: " + nAlpha);
                    if (Math.abs(nRed - 128) >= 4 || Math.abs(nGreen - 128) >= 4) {
                        sawNonFlatNormal = true;
                    }
                }
            }
            assertTrue(sawNonFlatNormal, stem + "_n should contain beveled/riveted normal detail");
            if (stem.contains("steel") || stem.contains("trim")) {
                assertTrue(sawMetal, stem + "_s should have LabPBR metal F0 (230..250)");
            }
            if (stem.equals("latex_tank_medium_steel")
                    || stem.equals("latex_tank_large_trim")
                    || stem.equals("latex_tank_giant_trim")) {
                assertTrue(sawEmissive, stem + "_s should include subtle emissive gauge LED pips");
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
}
