package com.oalgocraft.mind.schematic;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio.BlockCoordPredicate;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio.ScaffoldBlock;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio.ScaffoldTracker;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Wave 16 Track 4 (`w16-schematic-studio-opt`) verification suite:
 * <ol>
 *   <li>Layer-by-layer reach-clustered 4x4 serpentine + greedy nearest-neighbor ordering
 *       cutting Azy's back-and-forth walking distance by 40-70% while guaranteeing bottom-up
 *       and horizontal attachment dependency safety.</li>
 *   <li>Smart property-preserving interchangeable material palette substitution (stairs, slabs,
 *       logs/pillars, doors, beds, fences, walls, fence gates, trapdoors, torches, lanterns,
 *       cross fence&lt;-&gt;wall conversion, structural downgrade stripping, sticky theme cohesion).</li>
 *   <li>Temporary scaffolding placement planning, active scaffold reuse/extension, strictly
 *       top-down automatic teardown, BOM-safe material selection, and exact inventory refund accounting.</li>
 *   <li>Optimized {@link SchematicData} zero-alloc {@code isAir}/{@code stripProperties} and
 *       palette-indexed {@code computeBom}/{@code countNonAir}.</li>
 * </ol>
 */
class SchematicStudioOptimizationTest {

    // =========================================================================
    // 1. Greedy Nearest-Neighbor / Serpentine Ordering & Walking Distance Cut
    // =========================================================================

    @Test
    void denseFloorSerpentineCutsWalkingDistanceOver40Percent() {
        List<String> palette = List.of("minecraft:air", "minecraft:cobblestone");
        List<BlockEntry> blocks = new ArrayList<>();
        int w = 16;
        int l = 16;
        for (int z = 0; z < l; z++) {
            for (int x = 0; x < w; x++) {
                blocks.add(new BlockEntry(x, 0, z, 1));
            }
        }
        SchematicSpec floorSpec = new SchematicSpec(
                "floor_16x16", "", "json", w, 1, l, palette, blocks, Map.of(), new JsonObject());

        List<BlockEntry> optimized = CompanionSchematicStudio.orderBuildLayersOptimized(floorSpec);
        List<BlockEntry> legacyRingAtan2 = legacyConcentricAtan2Order(floorSpec);

        Assertions.assertEquals(blocks.size(), optimized.size());
        assertBijection(blocks, optimized);

        double naiveWalk = CompanionSchematicStudio.computeSimulatedWalkDistance(blocks, CompanionSchematicStudio.BUILD_REACH);
        double legacyRingWalk = CompanionSchematicStudio.computeSimulatedWalkDistance(legacyRingAtan2, CompanionSchematicStudio.BUILD_REACH);
        double optWalk = CompanionSchematicStudio.computeSimulatedWalkDistance(optimized, CompanionSchematicStudio.BUILD_REACH);

        double naivePath = CompanionSchematicStudio.computeBlockPathDistance(blocks);
        double optPath = CompanionSchematicStudio.computeBlockPathDistance(optimized);

        double cutVsNaiveWalk = 1.0 - (optWalk / naiveWalk);
        double cutVsLegacyRingWalk = 1.0 - (optWalk / legacyRingWalk);
        double cutVsNaivePath = 1.0 - (optPath / naivePath);

        Assertions.assertTrue(cutVsNaiveWalk >= 0.50,
                String.format("Expected >=50%% walk cut vs row-major (opt=%.1f, naive=%.1f, cut=%.1f%%)",
                        optWalk, naiveWalk, cutVsNaiveWalk * 100.0));
        Assertions.assertTrue(cutVsLegacyRingWalk >= 0.45,
                String.format("Expected >=45%% walk cut vs legacy concentric rings (opt=%.1f, legacy=%.1f, cut=%.1f%%)",
                        optWalk, legacyRingWalk, cutVsLegacyRingWalk * 100.0));
        Assertions.assertTrue(cutVsNaivePath >= 0.40,
                String.format("Expected >=40%% block-path cut vs row-major (opt=%.1f, naive=%.1f, cut=%.1f%%)",
                        optPath, naivePath, cutVsNaivePath * 100.0));
    }

    @Test
    void multiStoryCabinMaintainsStrictBottomUpAttachmentSafetyAndCutsWalkDistance() {
        // 12x5x12 cabin: solid floor, perimeter + interior divider walls, windows (panes),
        // doors, wall torches, ceiling, and pitched stair roof.
        List<String> palette = List.of(
                "minecraft:air",                                                       // 0
                "minecraft:cobblestone",                                               // 1 (pass 0)
                "minecraft:oak_planks",                                                // 2 (pass 0)
                "minecraft:glass_pane",                                                // 3 (pass 1)
                "minecraft:oak_door[facing=south,half=lower,hinge=left,open=false]",   // 4 (pass 1)
                "minecraft:oak_door[facing=south,half=upper,hinge=left,open=false]",   // 5 (pass 1)
                "minecraft:wall_torch[facing=north]",                                  // 6 (pass 2)
                "minecraft:oak_stairs[facing=east,half=bottom,shape=straight]",        // 7 (pass 0)
                "minecraft:oak_slab[type=bottom]"                                      // 8 (pass 0)
        );
        List<BlockEntry> raw = new ArrayList<>();
        int size = 12;

        // y=0: full cobblestone foundation
        for (int z = 0; z < size; z++) {
            for (int x = 0; x < size; x++) {
                raw.add(new BlockEntry(x, 0, z, 1));
            }
        }
        // y=1..2: perimeter walls + interior divider at x=6 + windows + door + wall torches
        for (int y = 1; y <= 2; y++) {
            for (int z = 0; z < size; z++) {
                for (int x = 0; x < size; x++) {
                    boolean edge = (x == 0 || x == size - 1 || z == 0 || z == size - 1);
                    boolean divider = (x == 6 && z > 0 && z < size - 1 && z != 5);
                    if (x == 3 && z == size - 1) {
                        raw.add(new BlockEntry(x, y, z, y == 1 ? 4 : 5)); // doorway
                    } else if (edge && y == 2 && ((x == 2 || x == 9) && (z == 0 || z == size - 1)
                            || (z == 3 || z == 8) && (x == 0 || x == size - 1))) {
                        raw.add(new BlockEntry(x, y, z, 3)); // glass pane windows
                    } else if (edge || divider) {
                        raw.add(new BlockEntry(x, y, z, 2)); // oak walls
                    }
                }
            }
            // Wall torches mounted adjacent to interior walls at y=2
            if (y == 2) {
                raw.add(new BlockEntry(1, 2, 1, 6));
                raw.add(new BlockEntry(size - 2, 2, 1, 6));
                raw.add(new BlockEntry(1, 2, size - 2, 6));
                raw.add(new BlockEntry(size - 2, 2, size - 2, 6));
                raw.add(new BlockEntry(5, 2, 3, 6));
                raw.add(new BlockEntry(7, 2, 8, 6));
            }
        }
        // y=3..4: sloped stair roof & ridge slab
        for (int z = 0; z < size; z++) {
            for (int x = 0; x < size; x++) {
                raw.add(new BlockEntry(x, 3, z, 7));
                if (x >= 2 && x <= size - 3 && z >= 2 && z <= size - 3) {
                    raw.add(new BlockEntry(x, 4, z, 8));
                }
            }
        }

        SchematicSpec cabin = new SchematicSpec(
                "cabin_12x5x12", "", "json", size, 5, size, palette, raw, Map.of(), new JsonObject());

        List<BlockEntry> ordered = SchematicBuilderTask.orderBuildLayers(cabin);
        List<BlockEntry> legacyRing = legacyConcentricAtan2Order(cabin);

        Assertions.assertEquals(raw.size(), ordered.size());
        assertBijection(raw, ordered);
        assertStrictlyBottomUpAndAttachmentSafe(cabin, ordered);

        double naiveWalk = CompanionSchematicStudio.computeSimulatedWalkDistance(raw, CompanionSchematicStudio.BUILD_REACH);
        double legacyWalk = CompanionSchematicStudio.computeSimulatedWalkDistance(legacyRing, CompanionSchematicStudio.BUILD_REACH);
        double optWalk = CompanionSchematicStudio.computeSimulatedWalkDistance(ordered, CompanionSchematicStudio.BUILD_REACH);

        double cutVsNaive = 1.0 - (optWalk / naiveWalk);
        double cutVsLegacy = 1.0 - (optWalk / legacyWalk);

        Assertions.assertTrue(cutVsNaive >= 0.45,
                String.format("Expected >=45%% cabin walk cut vs row-major (opt=%.1f, naive=%.1f, cut=%.1f%%)",
                        optWalk, naiveWalk, cutVsNaive * 100.0));
        Assertions.assertTrue(cutVsLegacy >= 0.40,
                String.format("Expected >=40%% cabin walk cut vs legacy rings (opt=%.1f, legacy=%.1f, cut=%.1f%%)",
                        optWalk, legacyWalk, cutVsLegacy * 100.0));
    }

    @Test
    void realNbtFactorySchematicsAchieveLargeWalkReductionWithZeroDependencyViolations() throws IOException {
        Path schemRoot = locateSchematicsRoot();
        Path part1 = schemRoot.resolve("part1");
        if (!Files.isDirectory(part1)) {
            return;
        }
        List<Path> nbts;
        try (Stream<Path> s = Files.list(part1)) {
            nbts = s.filter(p -> p.getFileName().toString().toLowerCase().endsWith(".nbt"))
                    .sorted(Comparator.comparing(p -> p.getFileName().toString()))
                    .toList();
        }
        Assertions.assertFalse(nbts.isEmpty());

        double totalLegacyWalk = 0.0;
        double totalOptWalk = 0.0;
        int checked = 0;
        for (Path nbt : nbts) {
            SchematicSpec spec = SchematicData.parse(nbt);
            int nonAir = SchematicData.countNonAir(spec);
            List<BlockEntry> opt = CompanionSchematicStudio.orderBuildLayersOptimized(spec);
            Assertions.assertEquals(nonAir, opt.size(), "Block count mismatch for " + nbt.getFileName());
            assertStrictlyBottomUpAndAttachmentSafe(spec, opt);

            if (nonAir >= 80) {
                List<BlockEntry> legacy = legacyConcentricAtan2Order(spec);
                totalLegacyWalk += CompanionSchematicStudio.computeSimulatedWalkDistance(
                        legacy, CompanionSchematicStudio.BUILD_REACH);
                totalOptWalk += CompanionSchematicStudio.computeSimulatedWalkDistance(
                        opt, CompanionSchematicStudio.BUILD_REACH);
                checked++;
            }
        }
        Assertions.assertTrue(checked > 0, "Expected at least one >=80-block schematic in part1");
        double aggregateCut = 1.0 - (totalOptWalk / totalLegacyWalk);
        Assertions.assertTrue(aggregateCut >= 0.40,
                String.format("Expected >=40%% aggregate walk cut on real .nbt schematics (opt=%.1f, legacy=%.1f, cut=%.1f%%)",
                        totalOptWalk, totalLegacyWalk, aggregateCut * 100.0));
    }

    @Test
    void inverseTransformRelativePosRoundTripsAllRotationsAndMirrors() {
        String[] rots = {"NONE", "CLOCKWISE_90", "CLOCKWISE_180", "COUNTERCLOCKWISE_90"};
        String[] mirs = {"NONE", "LEFT_RIGHT", "FRONT_BACK"};
        for (String rot : rots) {
            for (String mir : mirs) {
                int[] fwd = CompanionSchematicStudio.transformRelativePos(7, 3, -4, rot, mir);
                int[] inv = CompanionSchematicStudio.inverseTransformRelativePos(fwd[0], fwd[1], fwd[2], rot, mir);
                Assertions.assertArrayEquals(new int[]{7, 3, -4}, inv,
                        "Round-trip failed for rot=" + rot + ", mir=" + mir);
            }
        }
    }

    // =========================================================================
    // 2. Property-Preserving Interchangeable Material Palette Substitution
    // =========================================================================

    @Test
    void substituteBlockStateStrictlyPreservesPropertiesAcrossAllArchitecturalCategories() {
        // Stairs: facing, half, shape preserved; waterlogged forced false.
        String stairSub = CompanionSchematicStudio.substituteBlockState(
                "minecraft:oak_stairs[facing=east,half=top,shape=outer_left,waterlogged=true]",
                "minecraft:deepslate_brick_stairs");
        Assertions.assertEquals(
                "minecraft:deepslate_brick_stairs[facing=east,half=top,shape=outer_left,waterlogged=false]",
                stairSub);

        // Slabs: type preserved (including shorthand half->type); waterlogged forced false.
        String slabSub = CompanionSchematicStudio.substituteBlockState(
                "minecraft:oak_slab[type=top,waterlogged=true]",
                "minecraft:spruce_slab");
        Assertions.assertEquals("minecraft:spruce_slab[type=top,waterlogged=false]", slabSub);

        String slabShorthand = CompanionSchematicStudio.substituteBlockState(
                "minecraft:oak_slab[half=double]",
                "minecraft:cobblestone_slab");
        Assertions.assertEquals("minecraft:cobblestone_slab[type=double]", slabShorthand);

        // Logs & Pillars: axis strictly preserved.
        Assertions.assertEquals(
                "minecraft:spruce_log[axis=x]",
                CompanionSchematicStudio.substituteBlockState("minecraft:oak_log[axis=x]", "minecraft:spruce_log"));
        Assertions.assertEquals(
                "minecraft:purpur_pillar[axis=z]",
                CompanionSchematicStudio.substituteBlockState("minecraft:quartz_pillar[axis=z]", "minecraft:purpur_pillar"));

        // Doors: facing, half, hinge, open preserved; powered normalized false.
        Assertions.assertEquals(
                "minecraft:spruce_door[facing=south,half=lower,hinge=right,open=true,powered=false]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_door[facing=south,half=lower,hinge=right,open=true,powered=true]",
                        "minecraft:spruce_door"));

        // Fences: cardinal boolean connections preserved; waterlogged forced false.
        Assertions.assertEquals(
                "minecraft:birch_fence[east=true,north=true,south=false,waterlogged=false,west=false]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_fence[north=true,east=true,south=false,west=false,waterlogged=true]",
                        "minecraft:birch_fence"));

        // Walls: cardinal low/tall/none + up preserved; waterlogged forced false.
        Assertions.assertEquals(
                "minecraft:deepslate_brick_wall[east=none,north=low,south=tall,up=true,waterlogged=false,west=none]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:cobblestone_wall[north=low,south=tall,east=none,west=none,up=true,waterlogged=true]",
                        "minecraft:deepslate_brick_wall"));

        // Cross fence <-> wall conversion!
        Assertions.assertEquals(
                "minecraft:cobblestone_wall[east=low,north=low,south=none,up=true,west=none]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_fence[north=true,east=true,south=false,west=false]",
                        "minecraft:cobblestone_wall"));
        Assertions.assertEquals(
                "minecraft:spruce_fence[east=false,north=true,south=true,west=false]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:cobblestone_wall[north=tall,south=low,east=none,west=none,up=true]",
                        "minecraft:spruce_fence"));

        // Fence gates & trapdoors
        Assertions.assertEquals(
                "minecraft:spruce_fence_gate[facing=west,in_wall=true,open=false]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_fence_gate[facing=west,in_wall=true,open=false]",
                        "minecraft:spruce_fence_gate"));
        Assertions.assertEquals(
                "minecraft:birch_trapdoor[facing=north,half=top,open=true,waterlogged=false]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_trapdoor[facing=north,half=top,open=true,waterlogged=true]",
                        "minecraft:birch_trapdoor"));

        // Wall torch promotion & wall_torch -> lantern invalid-prop stripping
        Assertions.assertEquals(
                "minecraft:soul_wall_torch[facing=west]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:wall_torch[facing=west]",
                        "minecraft:soul_torch"));
        Assertions.assertEquals(
                "minecraft:lantern",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:wall_torch[facing=west]",
                        "minecraft:lantern"));
        Assertions.assertEquals(
                "minecraft:soul_lantern[hanging=true,waterlogged=false]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:lantern[hanging=true,waterlogged=true]",
                        "minecraft:soul_lantern"));

        // Structural downgrade strips invalid shaped properties cleanly!
        Assertions.assertEquals(
                "minecraft:spruce_planks",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_stairs[facing=north,half=top,shape=inner_right]",
                        "minecraft:spruce_planks"));
        Assertions.assertEquals(
                "minecraft:cobblestone",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_log[axis=x]",
                        "minecraft:cobblestone"));

        // Explicit partial override merges on top of preserved original properties!
        Assertions.assertEquals(
                "minecraft:spruce_stairs[facing=east,half=bottom,shape=outer_right]",
                CompanionSchematicStudio.substituteBlockState(
                        "minecraft:oak_stairs[facing=east,half=top,shape=outer_right]",
                        "minecraft:spruce_stairs[half=bottom]"));
    }

    @Test
    void applyPaletteOverridesPreservesValidPropsAndStripsInvalidPropsOnDowngrade() {
        List<String> palette = List.of(
                "minecraft:air",
                "minecraft:oak_stairs[facing=west,half=top,shape=inner_left,waterlogged=true]",
                "minecraft:oak_slab[type=top]",
                "minecraft:oak_log[axis=z]",
                "minecraft:oak_door[facing=east,half=lower,hinge=right,open=false]",
                "minecraft:oak_fence[north=true,south=true,east=false,west=false]"
        );
        SchematicSpec orig = new SchematicSpec(
                "override_test", "", "json", 5, 1, 1, palette,
                List.of(new BlockEntry(0, 0, 0, 1), new BlockEntry(1, 0, 0, 2),
                        new BlockEntry(2, 0, 0, 3), new BlockEntry(3, 0, 0, 4), new BlockEntry(4, 0, 0, 5)),
                Map.of(), new JsonObject());

        SchematicSpec replaced = CompanionSchematicStudio.applyPaletteOverrides(orig, Map.of(
                "minecraft:oak_stairs", "minecraft:spruce_stairs",
                "minecraft:oak_slab", "minecraft:spruce_slab",
                "minecraft:oak_log", "minecraft:cobblestone", // structural downgrade!
                "minecraft:oak_door", "minecraft:birch_door",
                "minecraft:oak_fence", "minecraft:stone_brick_wall" // fence -> wall!
        ));

        Assertions.assertEquals(
                "minecraft:spruce_stairs[facing=west,half=top,shape=inner_left,waterlogged=false]",
                replaced.palette().get(1));
        Assertions.assertEquals("minecraft:spruce_slab[type=top]", replaced.palette().get(2));
        Assertions.assertEquals("minecraft:cobblestone", replaced.palette().get(3));
        Assertions.assertEquals(
                "minecraft:birch_door[facing=east,half=lower,hinge=right,open=false]",
                replaced.palette().get(4));
        Assertions.assertEquals(
                "minecraft:stone_brick_wall[east=none,north=low,south=low,up=true,west=none]",
                replaced.palette().get(5));
    }

    @Test
    void selectBestSubstituteIsStickyThemeCoherentAndRespectsItemCost() {
        Map<String, Integer> inv = new LinkedHashMap<>();
        inv.put("minecraft:spruce_planks", 24);
        inv.put("minecraft:birch_planks", 64);
        inv.put("minecraft:spruce_stairs", 12);
        inv.put("minecraft:cobblestone_stairs", 64);
        inv.put("minecraft:spruce_slab", 1);
        inv.put("minecraft:birch_slab", 16);
        inv.put("minecraft:iron_door", 10);
        inv.put("minecraft:spruce_door", 2);

        // 1. Sticky reuse: once oak_planks -> spruce_planks, keep spruce_planks even though birch has 64!
        Map<String, String> active = new LinkedHashMap<>();
        active.put("minecraft:oak_planks", "minecraft:spruce_planks");
        Assertions.assertEquals("minecraft:spruce_planks",
                CompanionSchematicStudio.selectBestSubstitute("minecraft:oak_planks", 1, inv, active, true));

        // 2. Theme affinity: active spruce theme strongly prefers spruce_stairs over cobblestone_stairs (64)!
        Assertions.assertEquals("minecraft:spruce_stairs",
                CompanionSchematicStudio.selectBestSubstitute("minecraft:oak_stairs", 1, inv, active, true));

        // 3. Exact item cost: double slab (need=2) skips spruce_slab (count=1) and picks birch_slab (count=16)!
        Assertions.assertEquals("minecraft:birch_slab",
                CompanionSchematicStudio.selectBestSubstitute("minecraft:oak_slab", 2, inv, active, true));

        // 4. Door safety: prefers wooden spruce_door (count=2) over hand-unopenable iron_door (count=10)!
        Assertions.assertEquals("minecraft:spruce_door",
                CompanionSchematicStudio.selectBestSubstitute("minecraft:oak_door", 1, inv, active, true));

        // 5. Same-family beats structural fallback: picks birch_slab (16) over birch_planks (64) for oak_slab!
        Assertions.assertEquals("minecraft:birch_slab",
                CompanionSchematicStudio.selectBestSubstitute("minecraft:oak_slab", 2, inv, Map.of(), true));
    }

    // =========================================================================
    // 3. Temporary Scaffolding Placement, Reuse & Automatic Top-Down Teardown
    // =========================================================================

    @Test
    void scaffoldTrackerPlansOutsidePerimeterReusesExtendsAndTearsDownStrictlyTopDown() {
        // 7x10x7 tower footprint at x=0..6, y=1..10, z=0..6 sitting on solid ground at y=0.
        List<int[]> schematicCoords = new ArrayList<>();
        Set<Long> occupiedSet = new HashSet<>();
        for (int y = 1; y <= 10; y++) {
            for (int x = 0; x <= 6; x++) {
                for (int z = 0; z <= 6; z++) {
                    if (x == 0 || x == 6 || z == 0 || z == 6) {
                        schematicCoords.add(new int[]{x, y, z});
                        occupiedSet.add((((long) x) << 40) ^ (((long) y) << 20) ^ z);
                    }
                }
            }
        }

        ScaffoldTracker tracker = ScaffoldTracker.fromCoords(schematicCoords);
        BlockCoordPredicate isAir = (x, y, z) -> y >= 1
                && !occupiedSet.contains((((long) x) << 40) ^ (((long) y) << 20) ^ z)
                && !tracker.isActiveScaffold(x, y, z);
        BlockCoordPredicate isSolid = (x, y, z) -> y <= 0;

        // Low blocks (y=2) are reachable from ground eye (y=1.62); high blocks (y=8) need scaffolding.
        Assertions.assertFalse(ScaffoldTracker.needsScaffolding(-0.5, 2.62, 3.5, 0, 2, 3, CompanionSchematicStudio.BUILD_REACH));
        Assertions.assertTrue(ScaffoldTracker.needsScaffolding(-0.5, 2.62, 3.5, 0, 8, 3, CompanionSchematicStudio.BUILD_REACH));

        // Plan column for high wall block (0, 8, 3) -> must place OUTSIDE [0..6]x[0..6] and never on schematic!
        List<int[]> col1 = tracker.planScaffoldColumn(
                0, 8, 3, 0, 1, 0, 6, 10, 6, CompanionSchematicStudio.BUILD_REACH, isAir, isSolid);
        Assertions.assertFalse(col1.isEmpty(), "Expected a valid temporary scaffold column");

        int prevY = Integer.MIN_VALUE;
        for (int[] c : col1) {
            Assertions.assertFalse(tracker.isSchematicOccupied(c[0], c[1], c[2]),
                    "Scaffold must NEVER overlap schematic target coordinate");
            boolean outside = c[0] < 0 || c[0] > 6 || c[2] < 0 || c[2] > 6;
            Assertions.assertTrue(outside, "Scaffold should be placed outside perimeter: " + c[0] + "," + c[2]);
            Assertions.assertTrue(c[1] > prevY, "Scaffold placement plan must be strictly bottom-up");
            prevY = c[1];
            Assertions.assertTrue(tracker.recordPlaced(c[0], c[1], c[2], "minecraft:scaffolding", true));
        }

        // Verify adjacent high block (0, 8, 4) reuses the active scaffold top!
        int[] reused = tracker.findBestActiveScaffoldStand(0, 8, 4, CompanionSchematicStudio.BUILD_REACH, isAir);
        Assertions.assertNotNull(reused, "Adjacent high block must reuse active scaffold top");
        int[] top1 = col1.getLast();
        Assertions.assertEquals(top1[0], reused[0]);
        Assertions.assertEquals(top1[1] + 1, reused[1]);
        Assertions.assertEquals(top1[2], reused[2]);

        // Verify higher layer (0, 10, 3) extends existing column upward by ONLY the delta blocks!
        List<int[]> colExtend = tracker.planScaffoldColumn(
                0, 10, 3, 0, 1, 0, 6, 10, 6, CompanionSchematicStudio.BUILD_REACH, isAir, isSolid);
        Assertions.assertFalse(colExtend.isEmpty());
        Assertions.assertTrue(colExtend.size() <= 3,
                "Extending existing scaffold column should only place delta blocks, got " + colExtend.size());
        for (int[] c : colExtend) {
            Assertions.assertTrue(tracker.recordPlaced(c[0], c[1], c[2], "minecraft:scaffolding", true));
        }

        // Add a second non-consumed column on the far side (x=7, z=3) to test mixed refund & top-down teardown.
        Assertions.assertTrue(tracker.recordPlaced(7, 1, 3, "minecraft:dirt", false));
        Assertions.assertTrue(tracker.recordPlaced(7, 2, 3, "minecraft:dirt", false));
        Assertions.assertTrue(tracker.recordPlaced(7, 3, 3, "minecraft:dirt", false));

        // Reject placing on any schematic-occupied coordinate!
        Assertions.assertFalse(tracker.recordPlaced(0, 1, 0, "minecraft:scaffolding", true));

        // Mid-build prune should select distant column (x=7) strictly top-down when focus is at x=-1.
        List<ScaffoldBlock> prune = tracker.computePruneBatch(-1, 8, 3, 2);
        Assertions.assertEquals(2, prune.size());
        Assertions.assertEquals(3, prune.get(0).y());
        Assertions.assertEquals(2, prune.get(1).y());

        // Full automatic teardown order must be strictly TOP-DOWN (y descending) across ALL blocks!
        List<ScaffoldBlock> teardown = tracker.computeTeardownOrder();
        Assertions.assertEquals(tracker.activeCount(), teardown.size());
        int prevTeardownY = Integer.MAX_VALUE;
        for (ScaffoldBlock sb : teardown) {
            Assertions.assertTrue(sb.y() <= prevTeardownY,
                    "Teardown must be strictly top-down (y descending), saw " + sb.y() + " after " + prevTeardownY);
            prevTeardownY = sb.y();
            Assertions.assertNotNull(tracker.recordRemoved(sb.x(), sb.y(), sb.z()));
        }
        Assertions.assertEquals(0, tracker.activeCount());
        Assertions.assertEquals(tracker.totalPlaced(), tracker.totalRemoved());
        Assertions.assertEquals(col1.size() + colExtend.size(), tracker.totalRefunded(),
                "Only blocks actually consumed from inventory must be refunded");
    }

    @Test
    void scaffoldMaterialSelectionPrefersScaffoldingAndNeverCannibalizesBom() {
        // Prefers minecraft:scaffolding first.
        Assertions.assertEquals("minecraft:scaffolding",
                ScaffoldTracker.selectScaffoldMaterial(
                        Map.of("minecraft:dirt", 64, "minecraft:scaffolding", 12),
                        Map.of("minecraft:cobblestone", 64),
                        6, true));

        // Never cannibalizes cobblestone reserved for the schematic BOM!
        Assertions.assertEquals("minecraft:dirt",
                ScaffoldTracker.selectScaffoldMaterial(
                        Map.of("minecraft:cobblestone", 32, "minecraft:dirt", 10),
                        Map.of("minecraft:cobblestone", 30),
                        6, true));

        // Returns null when survival inventory has zero surplus blocks (no item duping!).
        Assertions.assertNull(
                ScaffoldTracker.selectScaffoldMaterial(
                        Map.of("minecraft:cobblestone", 20, "minecraft:oak_planks", 10),
                        Map.of("minecraft:cobblestone", 20, "minecraft:oak_planks", 10),
                        4, true));

        // Non-consuming mode defaults cleanly to minecraft:scaffolding.
        Assertions.assertEquals("minecraft:scaffolding",
                ScaffoldTracker.selectScaffoldMaterial(Map.of(), Map.of(), 4, false));
    }

    // =========================================================================
    // 4. SchematicData Fast Path & Server-Safety Guard
    // =========================================================================

    @Test
    void schematicDataZeroAllocHelpersAndPaletteIndexedBomWorkAccurately() {
        String cleanId = "minecraft:stone_bricks";
        Assertions.assertSame(cleanId, SchematicData.stripProperties(cleanId),
                "stripProperties should return same String instance when already clean");
        Assertions.assertEquals("minecraft:oak_stairs",
                SchematicData.stripProperties("  minecraft:oak_stairs[facing=north,half=top] "));

        Assertions.assertTrue(SchematicData.isAir(null));
        Assertions.assertTrue(SchematicData.isAir(""));
        Assertions.assertTrue(SchematicData.isAir("minecraft:air"));
        Assertions.assertTrue(SchematicData.isAir("minecraft:cave_air"));
        Assertions.assertTrue(SchematicData.isAir("minecraft:void_air"));
        Assertions.assertTrue(SchematicData.isAir("minecraft:structure_void"));
        Assertions.assertTrue(SchematicData.isAir(" minecraft:air[test=1] "));
        Assertions.assertFalse(SchematicData.isAir("minecraft:stone"));
        Assertions.assertFalse(SchematicData.isAir("minecraft:oak_stairs[facing=north]"));

        List<String> palette = List.of(
                "minecraft:air",
                "minecraft:oak_stairs[facing=north]",
                "minecraft:oak_stairs[facing=south]",
                "minecraft:stone"
        );
        List<BlockEntry> entries = new ArrayList<>();
        for (int i = 0; i < 100; i++) {
            entries.add(new BlockEntry(i % 10, i / 10, 0, i % 4));
        }
        SchematicSpec spec = new SchematicSpec("bom_test", "", "json", 10, 10, 1, palette, entries, Map.of(), new JsonObject());

        Assertions.assertEquals(75, SchematicData.countNonAir(spec));
        Map<String, Integer> bom = SchematicData.computeBom(spec);
        Assertions.assertEquals(50, bom.get("minecraft:oak_stairs"));
        Assertions.assertEquals(25, bom.get("minecraft:stone"));
        Assertions.assertFalse(bom.containsKey("minecraft:air"));
    }

    @Test
    void zeroClientOrOptionalModBytecodeLeaksInServerSchematicClasses() throws Exception {
        for (Class<?> cls : new Class<?>[]{CompanionSchematicStudio.class, SchematicData.class}) {
            String path = cls.getName().replace('.', '/') + ".class";
            try (InputStream is = cls.getClassLoader().getResourceAsStream(path)) {
                Assertions.assertNotNull(is, "Class bytecode missing: " + path);
                String raw = new String(is.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("net/minecraft/client"),
                        "Client import leaked into server class " + cls.getName());
                Assertions.assertFalse(raw.contains("dev/fbxskins"),
                        "fbxskins ref leaked into " + cls.getName());
                Assertions.assertFalse(raw.contains("com/tacz"),
                        "tacz ref leaked into " + cls.getName());
            }
        }
    }

    // =========================================================================
    // Helpers
    // =========================================================================

    private static List<BlockEntry> legacyConcentricAtan2Order(SchematicSpec spec) {
        List<String> palette = spec.palette();
        List<BlockEntry> filtered = new ArrayList<>();
        int maxX = Math.max(0, spec.sizeX() - 1);
        int maxZ = Math.max(0, spec.sizeZ() - 1);
        for (BlockEntry e : spec.blocks()) {
            if (e != null && e.paletteIndex() >= 0 && e.paletteIndex() < palette.size()
                    && !SchematicData.isAir(palette.get(e.paletteIndex()))) {
                maxX = Math.max(maxX, e.x());
                maxZ = Math.max(maxZ, e.z());
                filtered.add(e);
            }
        }
        int sx = maxX + 1;
        int sz = maxZ + 1;
        double cx = (sx - 1) * 0.5;
        double cz = (sz - 1) * 0.5;
        record Item(BlockEntry e, int d, int p, double a) {}
        List<Item> items = new ArrayList<>(filtered.size());
        for (BlockEntry e : filtered) {
            items.add(new Item(
                    e,
                    CompanionSchematicStudio.computePerimeterDepth(e.x(), e.z(), sx, sz),
                    CompanionSchematicStudio.computeAttachmentPass(palette.get(e.paletteIndex())),
                    Math.atan2(e.z() - cz, e.x() - cx)
            ));
        }
        items.sort((a, b) -> {
            int cy = Integer.compare(a.e().y(), b.e().y());
            if (cy != 0) return cy;
            int cd = Integer.compare(a.d(), b.d());
            if (cd != 0) return cd;
            int cp = Integer.compare(a.p(), b.p());
            if (cp != 0) return cp;
            int ca = Double.compare(a.a(), b.a());
            if (ca != 0) return ca;
            int czCmp = Integer.compare(a.e().z(), b.e().z());
            return czCmp != 0 ? czCmp : Integer.compare(a.e().x(), b.e().x());
        });
        List<BlockEntry> out = new ArrayList<>(items.size());
        for (Item it : items) {
            out.add(it.e());
        }
        return out;
    }

    private static void assertBijection(List<BlockEntry> expected, List<BlockEntry> actual) {
        Assertions.assertEquals(expected.size(), actual.size());
        Map<String, Integer> expCounts = new HashMap<>();
        for (BlockEntry e : expected) {
            expCounts.merge(e.x() + "," + e.y() + "," + e.z() + ":" + e.paletteIndex(), 1, Integer::sum);
        }
        Map<String, Integer> actCounts = new HashMap<>();
        for (BlockEntry e : actual) {
            actCounts.merge(e.x() + "," + e.y() + "," + e.z() + ":" + e.paletteIndex(), 1, Integer::sum);
        }
        Assertions.assertEquals(expCounts, actCounts);
    }

    private static void assertStrictlyBottomUpAndAttachmentSafe(SchematicSpec spec, List<BlockEntry> ordered) {
        List<String> palette = spec.palette();
        Map<String, Integer> orderPos = new HashMap<>(ordered.size() * 2);
        Map<String, Integer> passByCoord = new HashMap<>(ordered.size() * 2);
        int prevY = Integer.MIN_VALUE;
        for (int i = 0; i < ordered.size(); i++) {
            BlockEntry e = ordered.get(i);
            Assertions.assertTrue(e.y() >= prevY,
                    "Must be strictly bottom-up (y ascending), got " + e.y() + " after " + prevY);
            prevY = e.y();
            String key = e.x() + "," + e.y() + "," + e.z();
            int pass = CompanionSchematicStudio.computeAttachmentPass(palette.get(e.paletteIndex()));
            orderPos.putIfAbsent(key, i);
            passByCoord.merge(key, pass, Math::min);
        }
        int[][] dirs = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
        for (int i = 0; i < ordered.size(); i++) {
            BlockEntry e = ordered.get(i);
            int pass = CompanionSchematicStudio.computeAttachmentPass(palette.get(e.paletteIndex()));
            if (pass <= 0) {
                continue;
            }
            for (int[] d : dirs) {
                String nKey = (e.x() + d[0]) + "," + e.y() + "," + (e.z() + d[1]);
                Integer nPass = passByCoord.get(nKey);
                if (nPass != null && nPass < pass) {
                    int nIdx = orderPos.get(nKey);
                    Assertions.assertTrue(nIdx < i,
                            "Attachment pass=" + pass + " at (" + e.x() + "," + e.y() + "," + e.z()
                                    + ") emitted before same-layer support pass=" + nPass + " at " + nKey);
                }
            }
        }
    }

    private static Path locateSchematicsRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && cur != null; i++) {
            Path candidate = cur.resolve("schematics");
            if (Files.isDirectory(candidate.resolve("part1"))) {
                return candidate;
            }
            cur = cur.getParent();
        }
        return Path.of("schematics").toAbsolutePath().normalize();
    }
}
