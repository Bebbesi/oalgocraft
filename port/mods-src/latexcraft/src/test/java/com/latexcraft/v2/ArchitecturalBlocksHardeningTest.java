package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.dimension.LatexPortalBlock;
import com.latexcraft.v2.dimension.PortalFrameMath;
import com.latexcraft.v2.prison.LeviathanAltarBlock;
import com.latexcraft.v2.prison.ModPrisonBlocksV2;
import com.latexcraft.v2.prison.PaddedCellFloorBlock;
import com.latexcraft.v2.prison.PaddedCellWallBlock;
import com.latexcraft.v2.prison.VulcanizedPortalFrameBlock;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Wave 4/5 regression & hardening suite for LatexCraft v2.0 architectural blocks, prison doors,
 * bars, grates, Latex Dimension portal, and Leviathan Boss Altar.
 */
class ArchitecturalBlocksHardeningTest {

    private static Path projectRoot;
    private static Path mainJavaRoot;
    private static Path resourcesRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/java/com/latexcraft/v2/prison"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        projectRoot = candidate;
        mainJavaRoot = projectRoot.resolve("src/main/java/com/latexcraft/v2");
        resourcesRoot = projectRoot.resolve("src/main/resources");
    }

    // -------------------------------------------------------------------------
    // 1. Zero-Culling Occlusion & Light-Occlusion Overrides (15 Non-Full Blocks + Portal)
    // -------------------------------------------------------------------------

    @Test
    void allNonFullPrisonAltarAndPortalBlocksDisableFaceAndLightOcclusion() throws IOException {
        List<String> nonFullClasses = List.of(
                "prison/CellLightStripBlock.java",
                "prison/ContainmentGlassBlock.java",
                "prison/DrainGrateBlock.java",
                "prison/IndustrialCatwalkBlock.java",
                "prison/LatexPrisonBarsBlock.java",
                "prison/LeviathanAltarBlock.java",
                "prison/RubberCageBlock.java",
                "prison/RubberStakeBlock.java",
                "prison/VulcanizedPortalFrameBlock.java",
                "dimension/LatexPortalBlock.java"
        );
        for (String rel : nonFullClasses) {
            String src = Files.readString(mainJavaRoot.resolve(rel), StandardCharsets.UTF_8);
            assertTrue(src.contains("VoxelShape getOcclusionShape(BlockState state)"),
                    rel + " must override getOcclusionShape(BlockState)");
            assertTrue(src.contains("return Shapes.empty();"),
                    rel + " getOcclusionShape must return Shapes.empty()");
            assertTrue(src.contains("boolean useShapeForLightOcclusion(BlockState state)"),
                    rel + " must override useShapeForLightOcclusion(BlockState)");
            assertTrue(src.contains("return false;"),
                    rel + " useShapeForLightOcclusion must return false");
        }

        // Verify ModPrisonBlocksV2 helper factories for doors, bars, pillars, and trim all override both methods
        String regSrc = Files.readString(mainJavaRoot.resolve("prison/ModPrisonBlocksV2.java"), StandardCharsets.UTF_8);
        assertEquals(4, countOccurrences(regSrc, "protected VoxelShape getOcclusionShape(BlockState state)"),
                "ModPrisonBlocksV2 must override getOcclusionShape on all 4 non-occluding factory helpers");
        assertEquals(4, countOccurrences(regSrc, "protected boolean useShapeForLightOcclusion(BlockState state)"),
                "ModPrisonBlocksV2 must override useShapeForLightOcclusion on all 4 non-occluding factory helpers");
        // Verify all 15 non-full prison blocks declare .noOcclusion()
        assertEquals(15, countOccurrences(regSrc, ".noOcclusion()"),
                "All 15 non-full-cube blocks in ModPrisonBlocksV2 must declare .noOcclusion()");
    }

    // -------------------------------------------------------------------------
    // 2. Portal Frame Detection Edge Cases (Malformed, Partial, Bounds, Overflow)
    // -------------------------------------------------------------------------

    @Test
    void portalFrameDetectionHandlesMalformedPartialOversizedHeightLimitAndOverflowSafely() {
        // 2a. Valid 2x3 X-axis frame with optional corners omitted
        Set<PortalFrameMath.IntPos> validEdges = buildRectEdges(0, 64, 0, 2, 3, PortalFrameMath.PortalAxis.X);
        Optional<PortalFrameMath.DetectedFrame> valid = PortalFrameMath.detectAnyAxisInBounds(
                1, 65, 0, -64, 320,
                (x, y, z) -> validEdges.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !validEdges.contains(new PortalFrameMath.IntPos(x, y, z))
        );
        assertTrue(valid.isPresent(), "Valid 2x3 frame without corners must be detected");
        assertEquals(2, valid.get().innerWidth());
        assertEquals(3, valid.get().innerHeight());

        // 2b. Partial / malformed frame: remove 1 required top edge block -> MUST reject
        Set<PortalFrameMath.IntPos> brokenTop = new HashSet<>(validEdges);
        brokenTop.remove(new PortalFrameMath.IntPos(1, 67, 0));
        assertTrue(PortalFrameMath.detectAnyAxisInBounds(
                0, 65, 0, -64, 320,
                (x, y, z) -> brokenTop.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !brokenTop.contains(new PortalFrameMath.IntPos(x, y, z))
        ).isEmpty(), "Missing top edge block must be rejected");

        // 2c. Partial frame: remove 1 required side pillar block -> MUST reject
        Set<PortalFrameMath.IntPos> brokenSide = new HashSet<>(validEdges);
        brokenSide.remove(new PortalFrameMath.IntPos(-1, 65, 0));
        assertTrue(PortalFrameMath.detectAnyAxisInBounds(
                0, 65, 0, -64, 320,
                (x, y, z) -> brokenSide.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !brokenSide.contains(new PortalFrameMath.IntPos(x, y, z))
        ).isEmpty(), "Missing side pillar block must be rejected");

        // 2d. Undersized 1x3 and 2x2 frames -> MUST reject
        Set<PortalFrameMath.IntPos> tooNarrow = buildRectEdges(0, 64, 0, 1, 3, PortalFrameMath.PortalAxis.X);
        assertTrue(PortalFrameMath.detectAnyAxis(0, 64, 0,
                (x, y, z) -> tooNarrow.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !tooNarrow.contains(new PortalFrameMath.IntPos(x, y, z))).isEmpty());
        Set<PortalFrameMath.IntPos> tooShort = buildRectEdges(0, 64, 0, 2, 2, PortalFrameMath.PortalAxis.X);
        assertTrue(PortalFrameMath.detectAnyAxis(0, 64, 0,
                (x, y, z) -> tooShort.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !tooShort.contains(new PortalFrameMath.IntPos(x, y, z))).isEmpty());

        // 2e. Max 21x21 frame accepted, 22x3 oversized frame rejected
        Set<PortalFrameMath.IntPos> maxFrame = buildRectEdges(0, 10, 0, 21, 21, PortalFrameMath.PortalAxis.Z);
        assertTrue(PortalFrameMath.detectAnyAxisInBounds(0, 15, 10, -64, 320,
                (x, y, z) -> maxFrame.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !maxFrame.contains(new PortalFrameMath.IntPos(x, y, z))).isPresent());
        Set<PortalFrameMath.IntPos> oversized = buildRectEdges(0, 10, 0, 22, 3, PortalFrameMath.PortalAxis.X);
        assertTrue(PortalFrameMath.detectAnyAxisInBounds(5, 11, 0, -64, 320,
                (x, y, z) -> oversized.contains(new PortalFrameMath.IntPos(x, y, z)),
                (x, y, z) -> !oversized.contains(new PortalFrameMath.IntPos(x, y, z))).isEmpty());

        // 2f. World-height bounds clipping: frame extending past maxY must return empty cleanly
        assertTrue(PortalFrameMath.detectAnyAxisInBounds(
                0, 317, 0, -64, 320,
                (x, y, z) -> false,
                (x, y, z) -> true
        ).isEmpty());

        // 2g. Extreme integer coordinates near MIN_VALUE/MAX_VALUE must not overflow or throw
        assertTrue(PortalFrameMath.detectFrameInBounds(
                Integer.MAX_VALUE - 4, 64, 0, PortalFrameMath.PortalAxis.X, -64, 320,
                (x, y, z) -> true, (x, y, z) -> true).isEmpty());
        assertTrue(PortalFrameMath.detectFrameInBounds(
                Integer.MIN_VALUE + 4, 64, 0, PortalFrameMath.PortalAxis.Z, -64, 320,
                (x, y, z) -> true, (x, y, z) -> true).isEmpty());
    }

    // -------------------------------------------------------------------------
    // 3. O(1) Explosion-Safe & Chunk-Edge-Safe Portal Break Cascade
    // -------------------------------------------------------------------------

    @Test
    void portalBreakCascadeRuleIsO1AndProtectsChunkEdgesAndPerpendicularChanges() throws IOException {
        // Perpendicular neighbor break (Z neighbor on an X-axis portal) -> portal MUST survive
        assertTrue(PortalFrameMath.shouldPortalCellSurviveUpdate(
                PortalFrameMath.PortalAxis.X, false, PortalFrameMath.PortalAxis.Z, false, false));
        // In-plane neighbor is same-axis portal -> survives
        assertTrue(PortalFrameMath.shouldPortalCellSurviveUpdate(
                PortalFrameMath.PortalAxis.X, false, PortalFrameMath.PortalAxis.X, true, false));
        // In-plane vertical neighbor is frame -> survives
        assertTrue(PortalFrameMath.shouldPortalCellSurviveUpdate(
                PortalFrameMath.PortalAxis.Z, true, null, false, true));
        // In-plane neighbor broken to air -> collapses immediately in O(1)
        assertFalse(PortalFrameMath.shouldPortalCellSurviveUpdate(
                PortalFrameMath.PortalAxis.X, false, PortalFrameMath.PortalAxis.X, false, false));
        assertFalse(PortalFrameMath.shouldPortalCellSurviveUpdate(
                PortalFrameMath.PortalAxis.Z, true, null, false, false));

        // Verify LatexPortalBlock.updateShape uses O(1) survival check + isLoaded chunk guard
        String portalSrc = Files.readString(mainJavaRoot.resolve("dimension/LatexPortalBlock.java"), StandardCharsets.UTF_8);
        assertTrue(portalSrc.contains("isLoaded(neighborPos)"),
                "LatexPortalBlock.updateShape must guard unloaded chunk borders");
        assertTrue(portalSrc.contains("PortalFrameMath.shouldPortalCellSurviveUpdate("),
                "LatexPortalBlock.updateShape must use O(1) shouldPortalCellSurviveUpdate");
    }

    // -------------------------------------------------------------------------
    // 4. Void-Proof & Suffocation-Proof Cross-Dimension Landing Plan
    // -------------------------------------------------------------------------

    @Test
    void portalLandingPlansGuaranteeSolidSupportClearHeadroomAndNoVoidDrop() {
        for (PortalFrameMath.PortalAxis axis : PortalFrameMath.PortalAxis.values()) {
            // Pure void world (no solid support anywhere) -> clamps safely into [SAFE_MIN_Y, SAFE_MAX_Y]
            int voidY = PortalFrameMath.calculateSafeLandingY(-60, -64, 320, y -> false, y -> true);
            assertTrue(voidY >= PortalFrameMath.SAFE_MIN_Y && voidY <= PortalFrameMath.SAFE_MAX_Y,
                    "Void arrival Y must stay in safe band, got " + voidY);

            // Solid rock world (no headroom anywhere) -> clamps safely and landing plan carves headroom
            int rockY = PortalFrameMath.calculateSafeLandingY(310, -64, 320, y -> true, y -> false);
            assertTrue(rockY >= PortalFrameMath.SAFE_MIN_Y && rockY <= PortalFrameMath.SAFE_MAX_Y,
                    "Solid-rock arrival Y must stay in safe band, got " + rockY);

            PortalFrameMath.SafeLandingPlan plan = PortalFrameMath.computeLandingPlan(128, voidY, -96, axis);
            Set<PortalFrameMath.IntPos> floorSet = Set.copyOf(plan.platformFloorCells());
            Set<PortalFrameMath.IntPos> clearSet = Set.copyOf(plan.clearAirCells());
            int sx = (int) Math.floor(plan.spawnX());
            int sy = (int) Math.floor(plan.spawnY());
            int sz = (int) Math.floor(plan.spawnZ());

            assertTrue(floorSet.contains(new PortalFrameMath.IntPos(sx, sy - 1, sz)),
                    "Arrival spawn must stand directly on solid cobble floor for axis " + axis);
            assertTrue(clearSet.contains(new PortalFrameMath.IntPos(sx, sy, sz)),
                    "Arrival feet cell must be cleared to air for axis " + axis);
            assertTrue(clearSet.contains(new PortalFrameMath.IntPos(sx, sy + 1, sz)),
                    "Arrival head cell must be cleared to air for axis " + axis);
            assertEquals(6, plan.portalInteriorCells().size(), "Return portal must have 2x3 = 6 interior cells");
            assertEquals(14, plan.frameCells().size(), "Return portal must build full 4x5 = 14 frame cells");
        }
    }

    // -------------------------------------------------------------------------
    // 5. Leviathan Altar Atomic Double-Summon Race & Cooldown Guards
    // -------------------------------------------------------------------------

    @Test
    void leviathanAltarGuardsPreventDoubleSummonRacesAndEnforceCooldown() throws IOException {
        assertEquals(LeviathanAltarBlock.SummonDecision.ALLOW,
                LeviathanAltarBlock.evaluateSummonAttempt(false, false, -1L, 1000L));
        assertEquals(LeviathanAltarBlock.SummonDecision.BLOCKED_IN_FLIGHT,
                LeviathanAltarBlock.evaluateSummonAttempt(true, false, -1L, 1000L));
        assertEquals(LeviathanAltarBlock.SummonDecision.BLOCKED_NEARBY_BOSS,
                LeviathanAltarBlock.evaluateSummonAttempt(false, true, -1L, 1000L));
        assertEquals(LeviathanAltarBlock.SummonDecision.BLOCKED_COOLDOWN,
                LeviathanAltarBlock.evaluateSummonAttempt(false, false, 1000L, 1000L));
        assertEquals(LeviathanAltarBlock.SummonDecision.BLOCKED_COOLDOWN,
                LeviathanAltarBlock.evaluateSummonAttempt(
                        false, false, 1000L, 1000L + LeviathanAltarBlock.SUMMON_COOLDOWN_TICKS - 1L));
        assertEquals(LeviathanAltarBlock.SummonDecision.ALLOW,
                LeviathanAltarBlock.evaluateSummonAttempt(
                        false, false, 1000L, 1000L + LeviathanAltarBlock.SUMMON_COOLDOWN_TICKS));
        // World time reset/rollback safely allows re-summon
        assertEquals(LeviathanAltarBlock.SummonDecision.ALLOW,
                LeviathanAltarBlock.evaluateSummonAttempt(false, false, 5000L, 100L));

        String altarSrc = Files.readString(mainJavaRoot.resolve("prison/LeviathanAltarBlock.java"), StandardCharsets.UTF_8);
        assertTrue(altarSrc.contains("SUMMONS_IN_FLIGHT.add(lockKey)"),
                "LeviathanAltarBlock must guard concurrent awakenings with atomic lock set");
        assertTrue(altarSrc.contains("SUMMONS_IN_FLIGHT.remove(lockKey)"),
                "LeviathanAltarBlock must always release atomic lock in finally block");
        assertTrue(altarSrc.contains("sendOverlayMessage"),
                "LeviathanAltarBlock must provide clear player feedback when summon is blocked");

        String altarBeSrc = Files.readString(mainJavaRoot.resolve("prison/LeviathanAltarBlockEntity.java"), StandardCharsets.UTF_8);
        assertTrue(altarBeSrc.contains("saveAdditional(ValueOutput") && altarBeSrc.contains("loadAdditional(ValueInput"),
                "LeviathanAltarBlockEntity must persist cooldown state across chunk reloads");
    }

    // -------------------------------------------------------------------------
    // 6. Survival Properties Audit (Harvestable Tools, Hardness, Pistons, Doors)
    // -------------------------------------------------------------------------

    @Test
    void survivalHarvestabilityHardnessPistonImmunityAndDoorRedstoneAreSound() throws IOException {
        Set<String> allMineableIds = new HashSet<>();
        for (String tool : List.of("pickaxe", "axe", "shovel")) {
            Path tagPath = resourcesRoot.resolve("data/minecraft/tags/block/mineable/" + tool + ".json");
            if (Files.isRegularFile(tagPath)) {
                JsonObject obj = JsonParser.parseString(Files.readString(tagPath, StandardCharsets.UTF_8)).getAsJsonObject();
                for (JsonElement el : obj.getAsJsonArray("values")) {
                    String val = el.getAsString();
                    if (val.startsWith("latexcraft:")) {
                        allMineableIds.add(val.substring("latexcraft:".length()));
                    }
                }
            }
        }

        String regSrc = Files.readString(mainJavaRoot.resolve("prison/ModPrisonBlocksV2.java"), StandardCharsets.UTF_8);
        // Split each registerBlock(...) block to inspect its exact properties
        Pattern blockPattern = Pattern.compile(
                "registerBlock\\(\\s*ModIdsV2\\.([A-Z0-9_]+),(.*?)\\n\\s*\\);",
                Pattern.DOTALL
        );
        Matcher m = blockPattern.matcher(regSrc);
        int audited = 0;
        while (m.find()) {
            audited++;
            String constName = m.group(1);
            String blockId = constName.toLowerCase();
            String body = m.group(2);

            // Every block must define positive finite .strength(...) (zero insta-break or unbreakable)
            assertTrue(body.contains(".strength("), blockId + " must declare explicit .strength(hardness, resistance)");
            assertFalse(body.contains(".strength(-1"), blockId + " decorative/prison block must not be unbreakable");

            // Any block with requiresCorrectToolForDrops() MUST appear in a mineable/* tag so it drops in Survival!
            if (body.contains(".requiresCorrectToolForDrops()")) {
                assertTrue(allMineableIds.contains(blockId),
                        "Block " + blockId + " requiresCorrectToolForDrops() but is missing from mineable/* tags!");
            }

            // Piston immunity on obsidian-tier portal frame & boss altar (MC 26.4 PushReaction.IMMOVEABLE)
            if (blockId.equals("vulcanized_portal_frame") || blockId.equals("leviathan_altar")) {
                assertTrue(body.contains("PushReaction.IMMOVEABLE"),
                        blockId + " must enforce PushReaction.IMMOVEABLE against piston griefing");
            }
        }
        assertEquals(18, audited, "Must audit all 18 blocks registered in ModPrisonBlocksV2");

        // Verify both prison doors use DoorBlock (full vanilla redstone toggle) and hand-operable BlockSetType
        assertTrue(ModPrisonBlocksV2.PADDED_CELL_BLOCK_SET.canOpenByHand());
        assertFalse(ModPrisonBlocksV2.PADDED_CELL_BLOCK_SET.canOpenByWindCharge());
        assertTrue(ModPrisonBlocksV2.REINFORCED_PRISON_BLOCK_SET.canOpenByHand());
        assertFalse(ModPrisonBlocksV2.REINFORCED_PRISON_BLOCK_SET.canOpenByWindCharge());

        // Verify padded cushion fall math invariants
        assertEquals(3.5, PaddedCellWallBlock.computeCushionedFallDamage(10.0), 1e-6);
        assertEquals(2.5, PaddedCellFloorBlock.computeCushionedFallDamage(10.0), 1e-6);
        assertEquals(0.0, PaddedCellWallBlock.computeCushionedFallDamage(-5.0), 1e-6);
    }

    // -------------------------------------------------------------------------
    // 7. Zero-NPE Guards Across Portal & Altar Static Entry Points
    // -------------------------------------------------------------------------

    @Test
    void portalAndAltarStaticHelpersHandleNullInputsWithoutNpe() {
        assertTrue(PortalFrameMath.detectFrame(0, 64, 0, null, null, null).isEmpty());
        assertTrue(PortalFrameMath.detectAnyAxis(0, 64, 0, null, null).isEmpty());
        assertTrue(PortalFrameMath.detectAnyAxisInBounds(0, 64, 0, 100, 50, (x, y, z) -> true, (x, y, z) -> true).isEmpty());
        assertFalse(PortalFrameMath.isFrameStillIntact(null, null, null));
        assertFalse(PortalFrameMath.shouldPortalCellSurviveUpdate(null, true, null, true, true));
        assertEquals(PortalFrameMath.DEFAULT_FALLBACK_Y,
                PortalFrameMath.calculateSafeLandingY(70, -64, 320, null, null));
        assertNotNull(PortalFrameMath.computeLandingPlan(0, 70, 0, null));

        assertFalse(VulcanizedPortalFrameBlock.isValidIgniter(null));
        assertFalse(VulcanizedPortalFrameBlock.tryIgniteDefault(null, null));
        assertFalse(LatexPortalBlock.tryIgnitePortal(null, null, null, null, null));
        assertFalse(LatexPortalBlock.tryIgniteAt(null, null));
        assertNull(LatexPortalBlock.createSafeTransition(null, null, null, null));

        assertFalse(LeviathanAltarBlock.isValidCatalyst(null));
        assertFalse(LeviathanAltarBlock.hasNearbyLeviathan(null, null));
        assertFalse(LeviathanAltarBlock.awakenLeviathan(null, null, null, null));
    }

    // -------------------------------------------------------------------------
    // 8. Wave 1-5 Lock-In: All 38 Architectural/Bar/Door/v1-Latex Textures & 76 LabPBR 1.3 Maps
    // -------------------------------------------------------------------------

    @Test
    void all38ArchitecturalAndV1LatexTexturesPassZeroSeamAndFullLabPbr13Parity() throws IOException {
        Path texDir = resourcesRoot.resolve("assets/latexcraft/textures/block");
        List<String> all38 = List.of(
                "steel_prison_bars", "rubber_prison_bars", "latex_prison_bars",
                "reinforced_prison_wall", "reinforced_prison_door",
                "padded_cell_wall", "padded_cell_wall_top", "padded_cell_floor",
                "padded_cell_door_steel_bottom", "padded_cell_door_steel_top", "padded_cell_door_glass",
                "industrial_steel_pillar", "industrial_catwalk",
                "caution_trim_block", "caution_trim_block_stripes",
                "drain_grate", "cell_light_strip",
                "containment_glass", "containment_glass_pane", "containment_spire_cap_bb",
                "vulcanized_portal_frame", "leviathan_altar", "rubber_cage", "rubber_stake",
                "black_latex_block", "white_latex_block", "pink_latex_block", "crimson_latex_block",
                "cyan_latex_block", "smoked_latex_block", "solid_goo_block", "padded_latex_block",
                "rubber_block", "rubber_steel_block", "rubber_steel_grate", "hazard_rubber_block",
                "latex_panel", "latex_tiles"
        );
        Set<String> glossyLatex = Set.of(
                "black_latex_block", "white_latex_block", "pink_latex_block", "crimson_latex_block",
                "cyan_latex_block", "smoked_latex_block", "latex_prison_bars", "padded_latex_block"
        );
        Set<String> pureSteel = Set.of(
                "steel_prison_bars", "reinforced_prison_wall", "industrial_steel_pillar",
                "industrial_catwalk", "drain_grate", "containment_glass",
                "reinforced_prison_door", "padded_cell_door_steel_top"
        );

        assertEquals(38, all38.size());
        for (String stem : all38) {
            BufferedImage albedo = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            assertNotNull(albedo, "Missing albedo PNG: " + stem);
            assertNotNull(spec, "Missing LabPBR _s PNG: " + stem);
            assertNotNull(norm, "Missing LabPBR _n PNG: " + stem);

            int w = albedo.getWidth();
            int h = albedo.getHeight();
            assertEquals(w, spec.getWidth(), stem + "_s width mismatch");
            assertEquals(h, spec.getHeight(), stem + "_s height mismatch");
            assertEquals(w, norm.getWidth(), stem + "_n width mismatch");
            assertEquals(h, norm.getHeight(), stem + "_n height mismatch");
            assertTrue((w & (w - 1)) == 0 && (h & (h - 1)) == 0, stem + " must be power-of-two");

            // Toroidal seam check: DX < 8.0 and DY < 8.0
            double dxSum = 0.0;
            for (int y = 0; y < h; y++) {
                dxSum += rgbAbsDelta(albedo.getRGB(0, y), albedo.getRGB(w - 1, y));
            }
            double dySum = 0.0;
            for (int x = 0; x < w; x++) {
                dySum += rgbAbsDelta(albedo.getRGB(x, 0), albedo.getRGB(x, h - 1));
            }
            double dx = dxSum / (h * 3.0);
            double dy = dySum / (w * 3.0);
            assertTrue(dx < 8.0 && dy < 8.0,
                    stem + ".png failed toroidal seam check: DX=" + dx + ", DY=" + dy);

            // LabPBR 1.3 channel checks
            int minPomAlpha = 255;
            int minR = 255, maxR = 0, minG = 255, maxG = 0;
            int minDielG = 255, maxDielG = 0;
            int emCount = 0, minEm = 255, maxEm = 0;
            double emLumSum = 0.0, bgLumSum = 0.0;
            int bgCount = 0;

            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int nArg = norm.getRGB(x, y);
                    int pomA = (nArg >>> 24) & 0xFF;
                    if (pomA < minPomAlpha) {
                        minPomAlpha = pomA;
                    }
                    int sArg = spec.getRGB(x, y);
                    int sA = (sArg >>> 24) & 0xFF;
                    int sR = (sArg >>> 16) & 0xFF;
                    int sG = (sArg >>> 8) & 0xFF;
                    minR = Math.min(minR, sR);
                    maxR = Math.max(maxR, sR);
                    minG = Math.min(minG, sG);
                    maxG = Math.max(maxG, sG);
                    if (sG < 230) {
                        minDielG = Math.min(minDielG, sG);
                        maxDielG = Math.max(maxDielG, sG);
                    }
                    int aArg = albedo.getRGB(x, y);
                    double lum = 0.299 * ((aArg >>> 16) & 0xFF)
                            + 0.587 * ((aArg >>> 8) & 0xFF)
                            + 0.114 * (aArg & 0xFF);
                    if (sA < 255) {
                        emCount++;
                        minEm = Math.min(minEm, sA);
                        maxEm = Math.max(maxEm, sA);
                        emLumSum += lum;
                    } else {
                        bgCount++;
                        bgLumSum += lum;
                    }
                }
            }
            assertTrue(minPomAlpha >= 1, stem + "_n.png POM height alpha must be >= 1");

            if (stem.equals("cell_light_strip")) {
                assertEquals(w * h, emCount, "cell_light_strip_s must be fully emissive");
                assertTrue(minEm >= 210 && maxEm <= 245,
                        "cell_light_strip_s emission must stay in [210, 245], got [" + minEm + "," + maxEm + "]");
            }
            if (stem.equals("vulcanized_portal_frame") || stem.equals("leviathan_altar")) {
                assertTrue(emCount >= 300, stem + "_s must have >= 300 glowing rune pixels, got " + emCount);
                assertTrue(minEm >= 190 && maxEm <= 245,
                        stem + "_s rune emission must stay in [190, 245], got [" + minEm + "," + maxEm + "]");
                double ratio = (emLumSum / emCount) / Math.max(1.0, bgLumSum / Math.max(1, bgCount));
                assertTrue(ratio >= 2.2, stem + " rune/obsidian luminance contrast ratio too low: " + ratio);
            }
            if (glossyLatex.contains(stem)) {
                assertTrue(minR >= 210 && maxR <= 242,
                        stem + "_s glossy smoothness must stay in [210, 242], got [" + minR + "," + maxR + "]");
                assertTrue(minDielG >= 30 && maxDielG <= 45,
                        stem + "_s dielectric F0 must stay in [30, 45], got [" + minDielG + "," + maxDielG + "]");
            }
            if (pureSteel.contains(stem)) {
                assertTrue(minG >= 230 && maxG <= 252,
                        stem + "_s steel metallic F0 must stay in [230, 252], got [" + minG + "," + maxG + "]");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 9. Wave 1-5 Lock-In: All 27 Zero-Gap Prison Bar Models & Architectural Diet Budgets
    // -------------------------------------------------------------------------

    @Test
    void all27PrisonBarModelsAndArchitecturalDietModelsGuaranteeZeroGapZeroOverlap() throws IOException {
        Path modDir = resourcesRoot.resolve("assets/latexcraft/models/block");

        // Verify all 3 prison bar suites (27 models): continuous y=0..16, 4.0px seam pitch, identical rails, 0 overlaps
        for (String mat : List.of("steel_prison_bars", "rubber_prison_bars", "latex_prison_bars")) {
            JsonArray postEnds = readElements(modDir.resolve(mat + "_post_ends.json"));
            assertArrayBounds(postEnds.get(0).getAsJsonObject(), 7.25, 0.0, 7.25, 8.75, 16.0, 8.75);

            JsonArray side = readElements(modDir.resolve(mat + "_side.json"));
            JsonArray sideAlt = readElements(modDir.resolve(mat + "_side_alt.json"));
            // Seam half-bars join cleanly across Z=0/16 (0..0.75 + 15.25..16 = exact 1.5px bar at 4.0px pitch!)
            assertArrayBounds(side.get(0).getAsJsonObject(), 7.25, 0.0, 0.0, 8.75, 16.0, 0.75);
            assertArrayBounds(sideAlt.get(1).getAsJsonObject(), 7.25, 0.0, 15.25, 8.75, 16.0, 16.0);

            Set<String> sideRailYs = collectRailYs(side, 2);
            Set<String> altRailYs = collectRailYs(sideAlt, 2);
            assertEquals(Set.of("1.5..2.75", "7.375..8.625", "13.25..14.5"), sideRailYs);
            assertEquals(sideRailYs, altRailYs, mat + " horizontal rails must align seamlessly across side & side_alt");

            for (String suf : List.of("", "_post", "_post_ends", "_side", "_side_alt",
                    "_cap", "_cap_alt", "_noside", "_noside_alt")) {
                JsonArray els = readElements(modDir.resolve(mat + suf + ".json"));
                assertZeroInteriorOverlap(mat + suf, els);
            }
        }

        // Verify reinforced_prison_wall is a clean 6-quad solid cube_all (not the old 63-elem slitted model)
        JsonObject wallModel = JsonParser.parseString(
                Files.readString(modDir.resolve("reinforced_prison_wall.json"), StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals("minecraft:block/cube_all", wallModel.get("parent").getAsString());

        // Lock in streamlined architectural model element budgets & zero overlap
        Map<String, Integer> maxElemBudgets = Map.of(
                "rubber_cage.json", 32,
                "rubber_stake.json", 24,
                "cell_light_strip.json", 16,
                "containment_spire_cap.json", 16,
                "drain_grate.json", 16,
                "industrial_catwalk.json", 16,
                "industrial_steel_pillar.json", 16,
                "caution_trim_block.json", 8,
                "containment_glass.json", 16
        );
        for (Map.Entry<String, Integer> entry : maxElemBudgets.entrySet()) {
            JsonArray els = readElements(modDir.resolve(entry.getKey()));
            assertTrue(els.size() > 0 && els.size() <= entry.getValue(),
                    entry.getKey() + " element count " + els.size() + " exceeded diet budget " + entry.getValue());
            if (!entry.getKey().equals("containment_glass.json") && !entry.getKey().equals("containment_spire_cap.json")) {
                assertZeroInteriorOverlap(entry.getKey(), els);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 10. Wave 5 Lock-In: GRATE_CLANK Ergonomics & Zero Stale TODO/Wave Tags
    // -------------------------------------------------------------------------

    @Test
    void grateClankAudioErgonomicsAndZeroStaleTodoScrub() throws IOException {
        assertEquals(ModPrisonBlocksV2.GRATE_MIN_VOLUME, ModPrisonBlocksV2.clampGrateVolume(-1.0F), 1e-6F);
        assertEquals(ModPrisonBlocksV2.GRATE_MAX_VOLUME, ModPrisonBlocksV2.clampGrateVolume(5.0F), 1e-6F);
        assertTrue(ModPrisonBlocksV2.GRATE_MAX_VOLUME <= 0.72F, "GRATE_CLANK max volume must stay non-harsh");
        assertTrue(ModPrisonBlocksV2.GRATE_STEP_VOLUME <= 0.25F, "GRATE_CLANK step volume must stay subtle");
        assertTrue(ModPrisonBlocksV2.GRATE_STEP_INTERVAL_TICKS >= 8, "GRATE_CLANK step interval must avoid rapid clatter");
        assertEquals(ModPrisonBlocksV2.GRATE_MIN_PITCH, ModPrisonBlocksV2.clampGratePitch(0.1F), 1e-6F);
        assertEquals(ModPrisonBlocksV2.GRATE_MAX_PITCH, ModPrisonBlocksV2.clampGratePitch(3.0F), 1e-6F);

        List<Path> ownedJava = new ArrayList<>();
        try (var stream = Files.list(mainJavaRoot.resolve("prison"))) {
            stream.filter(p -> p.toString().endsWith(".java")).forEach(ownedJava::add);
        }
        ownedJava.add(mainJavaRoot.resolve("dimension/LatexPortalBlock.java"));
        ownedJava.add(mainJavaRoot.resolve("dimension/PortalFrameMath.java"));

        Pattern stalePattern = Pattern.compile("\\b(TODO|FIXME|HACK|XXX)\\b|w5-[a-z0-9-]+");
        for (Path fp : ownedJava) {
            String src = Files.readString(fp, StandardCharsets.UTF_8);
            Matcher m = stalePattern.matcher(src);
            assertFalse(m.find(), "Found stale marker '" + (m.find() ? m.group() : "") + "' in " + fp.getFileName());
        }
    }

    private static double rgbAbsDelta(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2);
    }

    private static JsonArray readElements(Path modelPath) throws IOException {
        JsonObject obj = JsonParser.parseString(Files.readString(modelPath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertTrue(obj.has("elements") && obj.get("elements").isJsonArray(), "Missing elements in " + modelPath);
        return obj.getAsJsonArray("elements");
    }

    private static void assertArrayBounds(
            JsonObject el, double fx, double fy, double fz, double tx, double ty, double tz
    ) {
        JsonArray f = el.getAsJsonArray("from");
        JsonArray t = el.getAsJsonArray("to");
        assertEquals(fx, f.get(0).getAsDouble(), 1e-4);
        assertEquals(fy, f.get(1).getAsDouble(), 1e-4);
        assertEquals(fz, f.get(2).getAsDouble(), 1e-4);
        assertEquals(tx, t.get(0).getAsDouble(), 1e-4);
        assertEquals(ty, t.get(1).getAsDouble(), 1e-4);
        assertEquals(tz, t.get(2).getAsDouble(), 1e-4);
    }

    private static Set<String> collectRailYs(JsonArray elements, int startIndex) {
        Set<String> ys = new HashSet<>();
        for (int i = startIndex; i < elements.size(); i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            double y0 = el.getAsJsonArray("from").get(1).getAsDouble();
            double y1 = el.getAsJsonArray("to").get(1).getAsDouble();
            ys.add(y0 + ".." + y1);
        }
        return ys;
    }

    private static void assertZeroInteriorOverlap(String label, JsonArray els) {
        double[][] mins = new double[els.size()][3];
        double[][] maxs = new double[els.size()][3];
        for (int i = 0; i < els.size(); i++) {
            JsonObject el = els.get(i).getAsJsonObject();
            JsonArray f = el.getAsJsonArray("from");
            JsonArray t = el.getAsJsonArray("to");
            for (int k = 0; k < 3; k++) {
                mins[i][k] = f.get(k).getAsDouble();
                maxs[i][k] = t.get(k).getAsDouble();
                assertTrue(mins[i][k] >= 0.0 && maxs[i][k] <= 16.0 && mins[i][k] < maxs[i][k],
                        label + "[" + i + "] out of [0,16] bounds");
            }
        }
        for (int i = 0; i < els.size(); i++) {
            for (int j = i + 1; j < els.size(); j++) {
                boolean overlap = true;
                for (int k = 0; k < 3; k++) {
                    if (!(Math.max(mins[i][k], mins[j][k]) < Math.min(maxs[i][k], maxs[j][k]) - 1e-6)) {
                        overlap = false;
                        break;
                    }
                }
                assertFalse(overlap, label + " elements [" + i + "," + j + "] overlap (Z-fighting risk)");
            }
        }
    }

    private static Set<PortalFrameMath.IntPos> buildRectEdges(
            int ox, int oy, int oz, int width, int height, PortalFrameMath.PortalAxis axis
    ) {
        PortalFrameMath.DetectedFrame frame = new PortalFrameMath.DetectedFrame(axis, ox, oy, oz, width, height);
        return new HashSet<>(frame.requiredFrameEdgeCells());
    }

    private static int countOccurrences(String text, String needle) {
        int count = 0;
        int idx = 0;
        while ((idx = text.indexOf(needle, idx)) >= 0) {
            count++;
            idx += needle.length();
        }
        return count;
    }
}
