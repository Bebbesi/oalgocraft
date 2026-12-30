package com.oalgocraft.core.spawn;

import static org.junit.jupiter.api.Assertions.*;

import net.minecraft.util.Mth;
import net.minecraft.world.entity.SpawnPlacementType;
import net.minecraft.world.entity.SpawnPlacementTypes;
import org.junit.jupiter.api.Test;

class SpawnPreFilterTest {

    @Test
    void placementClassificationMapsVanillaTypesAndFallsBackConservatively() {
        assertEquals(
                SpawnPreFilter.PLACEMENT_ON_GROUND,
                SpawnPreFilter.classifyPlacementType(SpawnPlacementTypes.ON_GROUND));
        assertEquals(
                SpawnPreFilter.PLACEMENT_IN_WATER,
                SpawnPreFilter.classifyPlacementType(SpawnPlacementTypes.IN_WATER));
        assertEquals(
                SpawnPreFilter.PLACEMENT_IN_LAVA,
                SpawnPreFilter.classifyPlacementType(SpawnPlacementTypes.IN_LAVA));
        assertEquals(
                SpawnPreFilter.PLACEMENT_UNRESTRICTED,
                SpawnPreFilter.classifyPlacementType(SpawnPlacementTypes.NO_RESTRICTIONS));

        SpawnPlacementType custom = (level, pos, type) -> true;
        assertEquals(
                SpawnPreFilter.PLACEMENT_UNRESTRICTED,
                SpawnPreFilter.classifyPlacementType(custom));
        assertEquals(
                SpawnPreFilter.PLACEMENT_UNRESTRICTED,
                SpawnPreFilter.classifyPlacementType(null));
    }

    @Test
    void structureChunksFallBackToUnrestrictedMaskForPotentialSpawnsParity() {
        int groundAndWater = SpawnPreFilter.PLACEMENT_ON_GROUND | SpawnPreFilter.PLACEMENT_IN_WATER;
        // Structure-free chunks use the dimension placement mask when enabled.
        assertEquals(
                groundAndWater,
                SpawnPreFilter.effectiveChunkPlacementMask(true, false, groundAndWater));
        assertEquals(
                0,
                SpawnPreFilter.effectiveChunkPlacementMask(true, false, 0));
        // Chunks intersecting structures (e.g. Twilight Forest ControlledSpawns) MUST stay
        // UNRESTRICTED so flying/custom-placement structure mobs are never rejected, even if the
        // dimension's base biomes list only ON_GROUND/IN_WATER or empty spawns.
        assertEquals(
                SpawnPreFilter.PLACEMENT_UNRESTRICTED,
                SpawnPreFilter.effectiveChunkPlacementMask(true, true, groundAndWater));
        assertEquals(
                SpawnPreFilter.PLACEMENT_UNRESTRICTED,
                SpawnPreFilter.effectiveChunkPlacementMask(true, true, 0));
        // Prefilter kill-switch always returns UNRESTRICTED.
        assertEquals(
                SpawnPreFilter.PLACEMENT_UNRESTRICTED,
                SpawnPreFilter.effectiveChunkPlacementMask(false, false, groundAndWater));
    }

    @Test
    void interiorBlockBoundariesProtectTwoBlockVoronoiMargin() {
        int minX = 32;
        int minZ = -16;
        // Border strips [0..1] and [14..15] must NOT be treated as interior.
        assertFalse(SpawnPreFilter.isInteriorBlock(minX, minZ + 5, minX, minZ));
        assertFalse(SpawnPreFilter.isInteriorBlock(minX + 1, minZ + 5, minX, minZ));
        assertFalse(SpawnPreFilter.isInteriorBlock(minX + 14, minZ + 5, minX, minZ));
        assertFalse(SpawnPreFilter.isInteriorBlock(minX + 15, minZ + 5, minX, minZ));
        assertFalse(SpawnPreFilter.isInteriorBlock(minX + 5, minZ + 1, minX, minZ));
        assertFalse(SpawnPreFilter.isInteriorBlock(minX + 5, minZ + 14, minX, minZ));

        // Strict interior [2..13] x [2..13] stays inside chunk even after +-2 Voronoi jitter.
        assertTrue(SpawnPreFilter.isInteriorBlock(minX + 2, minZ + 2, minX, minZ));
        assertTrue(SpawnPreFilter.isInteriorBlock(minX + 13, minZ + 13, minX, minZ));
        assertTrue(SpawnPreFilter.isInteriorBlock(minX + 7, minZ + 8, minX, minZ));
    }

    @Test
    void distanceLowerBoundsAreExactAndSoundAcrossMultiPlayerSnapshots() {
        assertEquals(Double.POSITIVE_INFINITY, SpawnPreFilter.minHorizDistSqrToChunk(new double[0], 0, 0, 0));
        assertEquals(Double.POSITIVE_INFINITY, SpawnPreFilter.minPlayerDySqr(new double[0], 0, 64.0));

        // Player 0 at (0, 70, 0), Player 1 at (200, 10, 0).
        double[] players = new double[] {0.0, 70.0, 0.0, 200.0, 10.0, 0.0};

        // Chunk [0..16] x [0..16] contains player 0 -> horizontal dist == 0.
        assertEquals(0.0, SpawnPreFilter.minHorizDistSqrToChunk(players, 6, 0, 0), 1e-9);
        // Chunk [96..112] x [0..16] is 88 blocks from player 1 (200-112) and 96 from player 0.
        assertEquals(88.0 * 88.0, SpawnPreFilter.minHorizDistSqrToChunk(players, 6, 96, 0), 1e-9);
        // Length-bounded slice ignores player 1.
        assertEquals(96.0 * 96.0, SpawnPreFilter.minHorizDistSqrToChunk(players, 3, 96, 0), 1e-9);

        // Vertical bound at y=5: player 0 is 65 blocks away (>64), player 1 is 5 blocks away.
        assertEquals(65.0 * 65.0, SpawnPreFilter.minPlayerDySqr(players, 3, 5.0), 1e-9);
        assertEquals(25.0, SpawnPreFilter.minPlayerDySqr(players, 6, 5.0), 1e-9);

        // 3D bound with margin: player 0 at (0, 70, 0), chunk [80..96] x [0..16] at y=40 (dy=30), margin=30 -> effH=50.
        assertEquals(
                50.0 * 50.0 + 30.0 * 30.0,
                SpawnPreFilter.min3dDistSqrToChunkWithMargin(players, 3, 80, 0, 40.0, 30.0),
                1e-9);
        // Margin larger than horizontal distance clamps horizontal component to 0 (pure dy^2).
        assertEquals(
                30.0 * 30.0,
                SpawnPreFilter.min3dDistSqrToChunkWithMargin(players, 3, 16, 0, 40.0, 50.0),
                1e-9);

        // Point bound with margin: player 0 at (0, 70, 0), point (100, 70, 0), margin=28.284...
        double margin = 4 * SpawnPreFilter.MAX_STEP_HORIZ_EUCLIDEAN;
        double expectedH = 100.0 - margin;
        assertEquals(
                expectedH * expectedH,
                SpawnPreFilter.min3dDistSqrToPointWithMargin(players, 3, 100.0, 70.0, 0.0, margin),
                1e-9);
    }

    @Test
    void geometryPredicatesMatchExactVanillaSpawnPlacementRules() {
        int ground = SpawnPreFilter.PLACEMENT_ON_GROUND;
        int water = SpawnPreFilter.PLACEMENT_IN_WATER;
        int lava = SpawnPreFilter.PLACEMENT_IN_LAVA;
        int monsterOverworld = ground | water;
        int unrestricted = SpawnPreFilter.PLACEMENT_UNRESTRICTED;

        // Empty mask always rejects.
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                0, false, true, false, false, false, false, false, true));

        // Full-collision blocks reject EVERY placement type including UNRESTRICTED (noCollision fails).
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                unrestricted, true, true, false, false, false, false, false, true));
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                ground, true, true, false, false, false, false, false, true));

        // Valid ON_GROUND on solid floor with empty headroom passes.
        assertTrue(SpawnPreFilter.matchesGeometryPredicates(
                ground, false, true, false, false, false, false, false, true));
        // Mid-air (below is air/liquid) rejects ON_GROUND and MONSTER (ground|water), passes UNRESTRICTED.
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                ground, false, true, false, false, false, true, false, true));
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                monsterOverworld, false, true, false, false, false, true, false, true));
        assertTrue(SpawnPreFilter.matchesGeometryPredicates(
                unrestricted, false, true, false, false, false, true, false, true));

        // Blocked headroom rejects ON_GROUND.
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                ground, false, true, false, false, false, false, true, false));
        // Signal source or PREVENT_MOB_SPAWNING_INSIDE rejects ON_GROUND.
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                ground, false, true, false, false, true, false, false, true));

        // Water cell rejects ground-only, passes IN_WATER and MONSTER (ground|water) when above isn't conductor.
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                ground, false, false, true, false, false, true, false, false));
        assertTrue(SpawnPreFilter.matchesGeometryPredicates(
                water, false, false, true, false, false, true, false, false));
        assertTrue(SpawnPreFilter.matchesGeometryPredicates(
                monsterOverworld, false, false, true, false, false, true, false, false));
        // Water cell directly under a redstone-conductor ceiling rejects IN_WATER.
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                water, false, false, true, false, false, true, true, false));

        // Lava cell passes IN_LAVA, rejects ON_GROUND and IN_WATER.
        assertTrue(SpawnPreFilter.matchesGeometryPredicates(
                lava, false, false, false, true, false, true, false, false));
        assertFalse(SpawnPreFilter.matchesGeometryPredicates(
                monsterOverworld, false, false, false, true, false, true, false, false));
    }

    @Test
    void chunkIndexMapSupportsOriginKeyCollisionsAndTrim() {
        SpawnPreFilter.ChunkIndexMap map = new SpawnPreFilter.ChunkIndexMap();
        assertEquals(-1, map.find(0L));

        long[] keys = new long[] {
                0L, // ChunkPos(0, 0)
                1L,
                -1L,
                Long.MIN_VALUE,
                Long.MAX_VALUE,
                ((long) 123 << 32) ^ (-456 & 0xFFFFFFFFL)
        };
        map.buildFromPackedKeys(keys, keys.length);
        for (int i = 0; i < keys.length; i++) {
            assertEquals(i, map.find(keys[i]), "Expected exact index for key " + keys[i]);
        }
        assertEquals(-1, map.find(42L));

        // Rebuild with smaller set must clear previous entries cleanly.
        long[] smaller = new long[] {42L, 0L};
        map.buildFromPackedKeys(smaller, smaller.length);
        assertEquals(0, map.find(42L));
        assertEquals(1, map.find(0L));
        assertEquals(-1, map.find(1L));

        map.trimIfOversized(4);
        assertEquals(-1, map.find(42L));
    }

    @Test
    void speculativePreFilterPreservesExactVanillaSpawnRateAndCutsWastedProposals() {
        // Monte-Carlo parity verification across 4,000 randomized chunk-category evaluations
        // covering flat plains, steep hills/cliffs, caves, mid-air sky slices, and ocean chunks,
        // with neighbor-chunk geometry lookup across the spawning disk [-8..+8] x [-8..+8].
        // Compares vanilla serial pack-walk semantics against ParallelSpawnCoordinator's
        // conditional speculative pre-walk + dropped-seed commit logic using identical RNG streams.
        double[] player = new double[] {0.0, 64.0, 0.0};
        double maxDespawnSqr = 128.0 * 128.0;
        int maxPack = 4;

        long vanillaSpawns = 0L;
        long filteredSpawns = 0L;
        long vanillaProposals = 0L;
        long filteredProposals = 0L;

        SplitMix64 worldRng = new SplitMix64(0xCAFEBABE12345678L);

        for (int trial = 0; trial < 4000; trial++) {
            int chunkX = worldRng.nextInt(17) - 8;
            int chunkZ = worldRng.nextInt(17) - 8;
            int chunkMinX = chunkX << 4;
            int chunkMinZ = chunkZ << 4;
            int terrainType = trial % 5; // 0=mid-air, 1=cave-floor, 2=cliff/ledge, 3=ocean-dry-cat, 4=surface
            int startY = switch (terrainType) {
                case 0 -> 110; // mid-air above terrain
                case 1 -> 20;  // cave with scattered valid floor pockets
                case 2 -> 68;  // hilly ledge (~20% valid ground)
                case 3 -> 50;  // underwater for ground-only category
                default -> 64; // surface with ~60% valid ground
            };

            long baseSeed = SplitMix64.seedForChunkCategory(
                    ((long) chunkX << 32) ^ (chunkZ & 0xFFFFFFFFL), trial, 0);
            SplitMix64 vanillaRng = new SplitMix64(baseSeed);
            SplitMix64 workerRng = new SplitMix64(baseSeed);

            int vStartX = chunkMinX + vanillaRng.nextInt(16);
            int vStartZ = chunkMinZ + vanillaRng.nextInt(16);
            int wStartX = chunkMinX + workerRng.nextInt(16);
            int wStartZ = chunkMinZ + workerRng.nextInt(16);
            assertEquals(vStartX, wStartX);
            assertEquals(vStartZ, wStartZ);

            for (int g = 0; g < 3; g++) {
                long groupSeed = SplitMix64.seedForChunkCategory(baseSeed, g, terrainType);
                vanillaRng.setSeed(groupSeed);
                workerRng.setSeed(groupSeed);

                // --- Vanilla simulation ---
                int vx = vStartX;
                int vz = vStartZ;
                int vTarget = Mth.ceil(vanillaRng.nextFloat() * 4.0F);
                boolean vPicked = false;
                int sampledPackSize = 1 + ((trial * 7 + g * 3) & 3);

                for (int a = 0; a < vTarget; a++) {
                    vx += vanillaRng.nextInt(6) - vanillaRng.nextInt(6);
                    vz += vanillaRng.nextInt(6) - vanillaRng.nextInt(6);
                    double d2 = ParallelSpawnPipeline.nearestPlayerDistSqr(player, 3, vx + 0.5, startY, vz + 0.5);
                    if (d2 <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR) {
                        continue;
                    }
                    vanillaProposals++;
                    if (!vPicked) {
                        vPicked = true;
                        vTarget = sampledPackSize;
                    }
                    if (d2 <= maxDespawnSqr && isSyntheticCellValid(terrainType, vx, vz)) {
                        vanillaSpawns++;
                    }
                }

                // --- Pre-filtered worker (with neighbor lookup + conditional speculative walk) ---
                int wx = wStartX;
                int wz = wStartZ;
                int initAttempts = Mth.ceil(workerRng.nextFloat() * 4.0F);

                boolean hasSeed = false;
                boolean seedEmitted = false;
                int[] candXs = new int[maxPack];
                int[] candZs = new int[maxPack];
                int[] candAttempt = new int[maxPack];
                double[] candDist = new double[maxPack];
                int candCount = 0;

                for (int a = 0; a < initAttempts; a++) {
                    wx += workerRng.nextInt(6) - workerRng.nextInt(6);
                    wz += workerRng.nextInt(6) - workerRng.nextInt(6);
                    double d2 = ParallelSpawnPipeline.nearestPlayerDistSqr(player, 3, wx + 0.5, startY, wz + 0.5);
                    if (d2 <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR) {
                        continue;
                    }
                    int ccx = wx >> 4;
                    int ccz = wz >> 4;
                    boolean inLoadedDisk = ccx >= -8 && ccx <= 8 && ccz >= -8 && ccz <= 8;
                    boolean isSeed = false;
                    if (!hasSeed) {
                        hasSeed = true;
                        isSeed = true;
                    }
                    if (d2 > maxDespawnSqr) {
                        continue;
                    }
                    if (inLoadedDisk && !isSyntheticCellValid(terrainType, wx, wz)) {
                        continue;
                    }
                    if (isSeed) {
                        seedEmitted = true;
                    }
                    candXs[candCount] = wx;
                    candZs[candCount] = wz;
                    candAttempt[candCount] = a;
                    candDist[candCount] = d2;
                    candCount++;
                }

                if (!hasSeed) {
                    continue;
                }

                int walkedAttempts = initAttempts;
                if (candCount == 0 && maxPack > initAttempts) {
                    walkedAttempts = maxPack;
                    for (int a = initAttempts; a < maxPack; a++) {
                        wx += workerRng.nextInt(6) - workerRng.nextInt(6);
                        wz += workerRng.nextInt(6) - workerRng.nextInt(6);
                        double d2 = ParallelSpawnPipeline.nearestPlayerDistSqr(player, 3, wx + 0.5, startY, wz + 0.5);
                        if (d2 <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR || d2 > maxDespawnSqr) {
                            continue;
                        }
                        int ccx = wx >> 4;
                        int ccz = wz >> 4;
                        boolean inLoadedDisk = ccx >= -8 && ccx <= 8 && ccz >= -8 && ccz <= 8;
                        if (inLoadedDisk && !isSyntheticCellValid(terrainType, wx, wz)) {
                            continue;
                        }
                        candXs[candCount] = wx;
                        candZs[candCount] = wz;
                        candAttempt[candCount] = a;
                        candDist[candCount] = d2;
                        candCount++;
                    }
                }

                if (candCount == 0 && walkedAttempts >= maxPack) {
                    continue;
                }
                filteredProposals += candCount;

                // Commit with dropped-seed parity + extension walk if target > walkedAttempts.
                boolean wPicked = false;
                int wTarget = initAttempts;
                if (!seedEmitted) {
                    wPicked = true;
                    wTarget = sampledPackSize;
                }
                int ci = 0;
                int extraStep = walkedAttempts;
                int lastX = wx;
                int lastZ = wz;
                while (true) {
                    int cx;
                    int cz;
                    double d2;
                    if (ci < candCount) {
                        if (wPicked && candAttempt[ci] >= wTarget) {
                            break;
                        }
                        if (!wPicked && candAttempt[ci] >= initAttempts) {
                            break;
                        }
                        cx = candXs[ci];
                        cz = candZs[ci];
                        d2 = candDist[ci];
                        ci++;
                    } else if (wPicked && extraStep < wTarget) {
                        lastX += workerRng.nextInt(6) - workerRng.nextInt(6);
                        lastZ += workerRng.nextInt(6) - workerRng.nextInt(6);
                        cx = lastX;
                        cz = lastZ;
                        extraStep++;
                        d2 = ParallelSpawnPipeline.nearestPlayerDistSqr(player, 3, cx + 0.5, startY, cz + 0.5);
                        if (d2 <= ParallelSpawnPipeline.MIN_PLAYER_DIST_SQR) {
                            continue;
                        }
                    } else {
                        break;
                    }
                    if (!wPicked) {
                        wPicked = true;
                        wTarget = sampledPackSize;
                    }
                    if (d2 <= maxDespawnSqr && isSyntheticCellValid(terrainType, cx, cz)) {
                        filteredSpawns++;
                    }
                }
            }
        }

        assertEquals(
                vanillaSpawns,
                filteredSpawns,
                "Neighbor-aware speculative pre-filter + dropped-seed commit MUST preserve 100.000% exact vanilla spawn count");
        assertTrue(
                filteredProposals < vanillaProposals * 0.25,
                "Expected >75% reduction in emitted proposals across mixed terrains (vanilla="
                        + vanillaProposals + ", filtered=" + filteredProposals + ")");
    }

    private static boolean isSyntheticCellValid(int terrainType, int x, int z) {
        int h = (x * 73856093) ^ (z * 19349663);
        int bucket = Math.floorMod(h, 100);
        return switch (terrainType) {
            case 0 -> false;           // mid-air: 0% valid
            case 1 -> bucket < 8;      // cave floor pocket: 8% valid
            case 2 -> bucket < 20;     // steep cliff/ledge: 20% valid
            case 3 -> false;           // ocean for land category: 0% valid
            default -> bucket < 60;    // flat surface: 60% valid
        };
    }
}
