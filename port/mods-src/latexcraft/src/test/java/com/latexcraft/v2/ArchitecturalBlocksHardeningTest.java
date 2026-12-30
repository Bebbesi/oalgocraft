package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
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
