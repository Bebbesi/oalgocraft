package com.oalgocraft.neuraltex;

import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import com.oalgocraft.neuraltex.math.EdgeDirectedUpsampler;
import com.oalgocraft.neuraltex.math.MaterialClassifier;
import com.oalgocraft.neuraltex.math.MathematicalSeamlessEngine;
import com.oalgocraft.neuraltex.math.ToroidalNoise4D;
import com.oalgocraft.neuraltex.nn.NeuralTextureReconstructor;
import com.oalgocraft.neuraltex.nn.NtrWeights;
import com.oalgocraft.neuraltex.pipeline.DynamicLodStreamingManager;
import com.oalgocraft.neuraltex.pipeline.HybridTexturePipeline;
import com.oalgocraft.neuraltex.pipeline.TextureMaterialTriple;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.DataInputStream;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Deep verification suite for OalgoCraft NeuralTex 256x PBR:
 * <ul>
 *   <li>Exact 4D Clifford-torus mathematical periodicity ({@code f(0,v)==f(1,v)} and {@code f(u,0)==f(u,1)})</li>
 *   <li>Seamless border wrap-around continuity for ALL 9 mathematical PBR material families</li>
 *   <li>PyTorch RTX 5090 vs Java 25 numerical parity test against {@code ntr_golden.bin}</li>
 *   <li>256x256 Neural Texture Reconstruction seamlessness, LabPBR validity, and alpha cutout preservation</li>
 *   <li>Dynamic distance-based LOD state machine, hysteresis, and LabPBR-safe downscaling</li>
 *   <li>Animated multi-frame strip handling and disk cache round-trip / corruption resilience</li>
 * </ul>
 */
class NeuralTexTestSuite {
    private static NtrWeights weights;
    private static NeuralTextureReconstructor neural;

    @BeforeAll
    static void loadWeights() throws Exception {
        weights = NtrWeights.loadFromClasspath();
        assertTrue(weights.totalParameters() > 30_000, "Expected real trained neural weights");
        assertEquals(18, weights.tensorCount(), "Expected all 18 NeuralTexReconNet parameter tensors");
        neural = new NeuralTextureReconstructor(weights);
    }

    @Test
    void toroidalNoise4DIsMathematicallyPeriodic() {
        float[] wA = new float[4], wB = new float[4];
        float[] bA = new float[3], bB = new float[3];
        for (int i = 0; i < 64; i++) {
            float t = i / 64.0f;
            assertEquals(
                    ToroidalNoise4D.fbmTorus(0.0f, t, 5.0f, 5.0f, 4, 2.0f, 0.5f, 42),
                    ToroidalNoise4D.fbmTorus(1.0f, t, 5.0f, 5.0f, 4, 2.0f, 0.5f, 42),
                    1e-5f, "fBm U-seam mismatch at t=" + t);
            assertEquals(
                    ToroidalNoise4D.fbmTorus(t, 0.0f, 5.0f, 5.0f, 4, 2.0f, 0.5f, 42),
                    ToroidalNoise4D.fbmTorus(t, 1.0f, 5.0f, 5.0f, 4, 2.0f, 0.5f, 42),
                    1e-5f, "fBm V-seam mismatch at t=" + t);
            assertEquals(
                    ToroidalNoise4D.warpedRockTorus(0.0f, t, 4.0f, 99),
                    ToroidalNoise4D.warpedRockTorus(1.0f, t, 4.0f, 99),
                    1e-5f, "Warped rock U-seam mismatch");
            assertEquals(
                    ToroidalNoise4D.warpedRockTorus(t, 0.0f, 4.0f, 99),
                    ToroidalNoise4D.warpedRockTorus(t, 1.0f, 4.0f, 99),
                    1e-5f, "Warped rock V-seam mismatch");

            ToroidalNoise4D.worleyTorus(0.0f, t, 6, 6, 0.85f, 77, wA);
            ToroidalNoise4D.worleyTorus(1.0f, t, 6, 6, 0.85f, 77, wB);
            assertEquals(wA[2], wB[2], 1e-5f, "Worley U-seam mismatch");

            ToroidalNoise4D.brickBondTorus(0.0f, t, 2, 4, 0.05f, 11, bA);
            ToroidalNoise4D.brickBondTorus(1.0f, t, 2, 4, 0.05f, 11, bB);
            assertEquals(bA[0], bB[0], 1e-5f, "Brick U-seam mismatch");
        }
    }

    @Test
    void mathematicalSeamlessEngineProducesSeamlessLabPbrForAllMaterials() {
        int[] src = makeSyntheticSeamless16x16(0xFF7A7D80, 0xFF55585C);
        String[] sampleSprites = {
                "minecraft:block/stone",
                "minecraft:block/cobblestone",
                "minecraft:block/bricks",
                "minecraft:block/oak_planks",
                "minecraft:block/oak_log",
                "minecraft:block/oak_log_top",
                "minecraft:block/dirt",
                "minecraft:block/grass_block_top",
                "minecraft:block/grass_block_side",
                "minecraft:block/sand",
                "minecraft:block/gravel",
                "minecraft:block/blue_ice",
                "minecraft:block/snow",
                "minecraft:block/diamond_block",
                "minecraft:block/glass",
                "minecraft:block/terracotta",
                "minecraft:block/iron_ore",
                "minecraft:block/diamond_ore",
                "minecraft:block/gold_block",
                "minecraft:block/oak_leaves",
                "minecraft:block/white_wool",
                "minecraft:block/glowstone"
        };

        for (String key : sampleSprites) {
            MaterialClassifier.MaterialKind kind = MaterialClassifier.classify(key);
            assertNotEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, kind,
                    "Expected mathematical route for " + key);
            TextureMaterialTriple t = MathematicalSeamlessEngine.generate(key, src, 16, 16, 256, 256, kind);
            assertEquals(256, t.width);
            assertEquals(256, t.height);
            assertEquals(256 * 256, t.albedoArgb.length);

            // Check border wrap-around continuity vs interior neighbor step!
            double seamDiff = meanBorderDiff(t.albedoArgb, 256, 256);
            double interiorDiff = meanInteriorDiff(t.albedoArgb, 256, 256);
            assertTrue(seamDiff <= interiorDiff * 2.2 + 2.5,
                    key + " seam discontinuity too high: seam=" + seamDiff + " interior=" + interiorDiff);

            // Verify LabPBR height >= 2 everywhere (Bliss POM requirement) and non-flat heightmap
            int minH = 255, maxH = 0;
            for (int p : t.normalArgb) {
                int h = (p >>> 24) & 0xFF;
                minH = Math.min(minH, h);
                maxH = Math.max(maxH, h);
            }
            assertTrue(minH >= 2, key + " LabPBR height must be >= 2 for Bliss POM, got " + minH);
            int minRange = (key.contains("glass") || key.contains("terracotta") || key.contains("gold_block")) ? 6 : 20;
            assertTrue(maxH - minH >= minRange, key + " heightmap too flat: range=" + (maxH - minH));

            // Check metal F0 and emissive encoding
            if (key.contains("gold_block")) {
                int f0 = (t.specularArgb[128 * 256 + 128] >>> 8) & 0xFF;
                assertEquals(231, f0, "Gold block must encode LabPBR hardcoded metal F0=231");
            }
            if (key.contains("glowstone")) {
                int em = (t.specularArgb[128 * 256 + 128] >>> 24) & 0xFF;
                assertTrue(em >= 1 && em <= 254, "Glowstone must encode LabPBR emissive in 1..254, got " + em);
            }
        }
    }

    @Test
    void neuralReconstructorMatchesPyTorchRtx5090GoldenParity() throws Exception {
        try (InputStream is = NeuralTexTestSuite.class.getResourceAsStream("/ntr_golden.bin")) {
            assertNotNull(is, "Missing /ntr_golden.bin parity test fixture");
            DataInputStream dis = new DataInputStream(is);
            assertEquals(0x4E545247, dis.readInt(), "Invalid golden magic");
            int inRes = dis.readInt();
            int outRes = dis.readInt();
            assertEquals(16, inRes);
            assertEquals(64, outRes);

            float[] inp = new float[3 * inRes * inRes];
            for (int i = 0; i < inp.length; i++) inp[i] = dis.readFloat();

            float[] expected = new float[9 * outRes * outRes];
            for (int i = 0; i < expected.length; i++) expected[i] = dis.readFloat();

            float[] actual = neural.forwardRaw(inp, inRes, inRes, outRes);
            assertEquals(expected.length, actual.length);

            float maxDiff = 0.0f;
            double sumDiff = 0.0;
            for (int i = 0; i < expected.length; i++) {
                float d = Math.abs(actual[i] - expected[i]);
                if (d > maxDiff) maxDiff = d;
                sumDiff += d;
            }
            double meanDiff = sumDiff / expected.length;
            assertTrue(maxDiff < 1e-4f,
                    String.format("Java vs PyTorch RTX 5090 maxDiff=%.6f meanDiff=%.8f exceeded 1e-4", maxDiff, meanDiff));
        }
    }

    @Test
    void neuralReconstructorProducesSeamless256xPbrAndPreservesAlphaCutout() {
        // Synthetic crafting/grate texture with transparent cutout holes
        int[] src = makeSyntheticSeamless16x16(0xFFB87842, 0xFF422814);
        src[0] = 0x00000000; // corner transparent hole
        src[8 * 16 + 8] = 0x00000000; // center transparent hole

        TextureMaterialTriple t = neural.reconstruct(
                "minecraft:block/crafting_table_top", src, 16, 16, 256, 256,
                MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT);
        assertEquals(256, t.width);
        assertEquals(256, t.height);
        assertEquals(0, (t.albedoArgb[0] >>> 24) & 0xFF, "Transparent pixel must remain crisp cutout alpha=0");
        assertEquals(255, (t.albedoArgb[40 * 256 + 40] >>> 24) & 0xFF, "Opaque pixel must stay alpha=255");

        // Verify seamless wrap-around on a border-continuous periodic source (cos*cos has identical material across edges)
        int[] periodicSrc = new int[256];
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 16; x++) {
                double w = Math.cos((x + 0.5) * Math.PI / 8.0) * Math.cos((y + 0.5) * Math.PI / 8.0);
                periodicSrc[y * 16 + x] = w >= 0 ? 0xFFB87842 : 0xFF422814;
            }
        }
        TextureMaterialTriple tSeam = neural.reconstruct(
                "minecraft:block/crafting_table_top", periodicSrc, 16, 16, 256, 256,
                MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT);
        double seamDiff = meanBorderDiff(tSeam.albedoArgb, 256, 256);
        double interiorDiff = meanInteriorDiff(tSeam.albedoArgb, 256, 256);
        assertTrue(seamDiff <= interiorDiff * 2.5 + 3.0,
                "Neural 256x seam discontinuity too high: seam=" + seamDiff + " interior=" + interiorDiff);
    }

    @Test
    void dynamicDistanceLodStateMachineAndHysteresis() {
        NeuralTexConfig cfg = new NeuralTexConfig();
        cfg.targetResolution = 256;
        cfg.dynamicDistanceLod = true;
        cfg.lodDist256 = 18.0f;
        cfg.lodDist128 = 36.0f;
        cfg.lodDist64 = 68.0f;
        cfg.lodDist32 = 112.0f;
        cfg.lodHysteresis = 4.0f;

        assertEquals(256, DynamicLodStreamingManager.evaluateTargetLod(5.0f, 16, cfg));
        assertEquals(128, DynamicLodStreamingManager.evaluateTargetLod(26.0f, 16, cfg));
        assertEquals(64, DynamicLodStreamingManager.evaluateTargetLod(50.0f, 16, cfg));
        assertEquals(32, DynamicLodStreamingManager.evaluateTargetLod(90.0f, 16, cfg));
        assertEquals(16, DynamicLodStreamingManager.evaluateTargetLod(140.0f, 16, cfg));

        // Hysteresis check: standing at 20m while already at 256 stays 256 (within 18 + 4 = 22m)
        assertEquals(256, DynamicLodStreamingManager.evaluateTargetLod(20.0f, 256, cfg));
        // Walking beyond 22.5m demotes to 128
        assertEquals(128, DynamicLodStreamingManager.evaluateTargetLod(23.0f, 256, cfg));
        // Standing at 20m while at 128 stays 128 (must walk inside 18 - 2 = 16m to promote!)
        assertEquals(128, DynamicLodStreamingManager.evaluateTargetLod(20.0f, 128, cfg));
        assertEquals(256, DynamicLodStreamingManager.evaluateTargetLod(15.0f, 128, cfg));

        // Target resolution cap respected
        cfg.targetResolution = 128;
        assertEquals(128, DynamicLodStreamingManager.evaluateTargetLod(1.0f, 16, cfg));
    }

    @Test
    void hybridPipelineHandlesAnimatedStripsAndDiskCacheResilience(@TempDir Path tempDir) throws Exception {
        HybridTexturePipeline pipe = new HybridTexturePipeline(neural, tempDir);
        // 3-frame 16x48 vertical animated strip
        int[] strip = new int[16 * 48];
        for (int f = 0; f < 3; f++) {
            int[] frame = makeSyntheticSeamless16x16(0xFF4080C0 + f * 0x00101000, 0xFF204080);
            System.arraycopy(frame, 0, strip, f * 256, 256);
        }
        TextureMaterialTriple first = pipe.processSprite(
                "minecraft:block/prismarine", strip, 16, 48, 16, 16, 64, NeuralTexConfig.Mode.HYBRID, true);
        assertEquals(64, first.width);
        assertEquals(192, first.height);
        assertEquals(0, pipe.cacheHitCount());

        // Second call must hit disk cache cleanly with identical pixels
        TextureMaterialTriple second = pipe.processSprite(
                "minecraft:block/prismarine", strip, 16, 48, 16, 16, 64, NeuralTexConfig.Mode.HYBRID, true);
        assertEquals(1, pipe.cacheHitCount());
        assertArrayEquals(first.albedoArgb, second.albedoArgb);
        assertArrayEquals(first.normalArgb, second.normalArgb);
        assertArrayEquals(first.specularArgb, second.specularArgb);

        // Corrupt all cache files and verify graceful fallback recomputation without crashing
        Files.walk(tempDir).filter(Files::isRegularFile).forEach(p -> {
            try { Files.write(p, new byte[]{1, 2, 3, 4, 5}); } catch (Exception ignored) {}
        });
        TextureMaterialTriple recovered = pipe.processSprite(
                "minecraft:block/prismarine", strip, 16, 48, 16, 16, 64, NeuralTexConfig.Mode.HYBRID, true);
        assertArrayEquals(first.albedoArgb, recovered.albedoArgb);
    }

    @Test
    void materialClassifierCoversVanillaAndModdedBlocks() {
        assertEquals(MaterialClassifier.MaterialKind.ROCK_STRATIFIED, MaterialClassifier.classify("create:block/limestone"));
        assertEquals(MaterialClassifier.MaterialKind.ROCK_STRATIFIED, MaterialClassifier.classify("minecraft:block/terracotta"));
        assertEquals(MaterialClassifier.MaterialKind.METAL_ORE, MaterialClassifier.classify("mekanism:block/osmium_ore"));
        assertEquals(MaterialClassifier.MaterialKind.METAL_ORE, MaterialClassifier.classify("minecraft:block/iron_block"));
        assertEquals(MaterialClassifier.MaterialKind.ICE_SNOW_CRYSTAL, MaterialClassifier.classify("minecraft:block/diamond_block"));
        assertEquals(MaterialClassifier.MaterialKind.ICE_SNOW_CRYSTAL, MaterialClassifier.classify("minecraft:block/glass"));
        assertEquals(MaterialClassifier.MaterialKind.COBBLE_MASONRY, MaterialClassifier.classify("minecraft:block/stone_bricks"));
        assertEquals(MaterialClassifier.MaterialKind.WOOD_GRAIN, MaterialClassifier.classify("minecraft:block/spruce_planks"));
        assertEquals(MaterialClassifier.MaterialKind.WOOD_GRAIN, MaterialClassifier.classify("minecraft:block/oak_log_top"));
        assertEquals(MaterialClassifier.MaterialKind.FOLIAGE_FABRIC, MaterialClassifier.classify("minecraft:block/oak_leaves"));
        assertEquals(MaterialClassifier.MaterialKind.FOLIAGE_FABRIC, MaterialClassifier.classify("minecraft:block/cherry_leaves"));
        assertEquals(MaterialClassifier.MaterialKind.FOLIAGE_FABRIC, MaterialClassifier.classify("biomesoplenty:block/maple_leaves"));
        assertEquals(MaterialClassifier.MaterialKind.FOLIAGE_FABRIC, MaterialClassifier.classify("biomesoplenty:block/high_grass_plant"));
        assertEquals(MaterialClassifier.MaterialKind.FOLIAGE_FABRIC, MaterialClassifier.classify("minecraft:block/oak_sapling"));
        assertEquals(MaterialClassifier.MaterialKind.SOIL_ORGANIC, MaterialClassifier.classify("minecraft:block/grass_block_top"));
        assertEquals(MaterialClassifier.MaterialKind.SOIL_ORGANIC, MaterialClassifier.classify("minecraft:block/grass_block_side"));
        assertEquals(MaterialClassifier.MaterialKind.SOIL_ORGANIC, MaterialClassifier.classify("minecraft:block/moss_block"));
        assertEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, MaterialClassifier.classify("minecraft:block/crafting_table_front"));
        assertEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, MaterialClassifier.classify("minecraft:block/bookshelf"));
        assertEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, MaterialClassifier.classify("minecraft:block/furnace_front"));
        assertEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, MaterialClassifier.classify("minecraft:block/oak_door_top"));
        assertEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, MaterialClassifier.classify("create:block/brass_casing"));
        assertEquals(MaterialClassifier.MaterialKind.NEURAL_RECONSTRUCT, MaterialClassifier.classify("minecraft:block/blue_glazed_terracotta"));
    }

    @Test
    void edgeDirectedUpsamplerPreservesSharpFeaturesAndPeriodicity() {
        // High-contrast vertical red/blue book spine pattern (16x16)
        int[] src = new int[16 * 16];
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 16; x++) {
                src[y * 16 + x] = (x % 4 < 2) ? 0xFFD03020 : 0xFF2050D0;
            }
        }
        int n = 256 * 256;
        float[] r = new float[n], g = new float[n], b = new float[n], edge = new float[n];
        int[] a = new int[n];
        EdgeDirectedUpsampler.sampleEdgePreserving(src, 16, 16, 256, 256, 0.0f, 0.085f, 42, r, g, b, a, edge);

        // Spine interiors must retain pure unblurred color (>0.78 red in red spine, <0.18 red in blue spine)
        assertTrue(r[128 * 256 + 16] > 0.78f, "Red spine center blurred: " + r[128 * 256 + 16]);
        assertTrue(r[128 * 256 + 48] < 0.18f, "Blue spine center blurred: " + r[128 * 256 + 48]);

        // Edge mask must peak right on the boundary at x=31..32 (between source col 1 and col 2)
        float boundaryPeak = Math.max(edge[128 * 256 + 31], edge[128 * 256 + 32]);
        assertTrue(boundaryPeak > 0.45f, "Expected strong edge mask on spine seam, got " + boundaryPeak);
        assertTrue(edge[128 * 256 + 16] < 0.05f, "Interior must have near-zero edge mask");

        // Exact periodicity: top row == bottom row for vertical stripes
        for (int x = 0; x < 256; x++) {
            assertEquals(r[x], r[255 * 256 + x], 1e-4f, "V-periodicity mismatch at x=" + x);
        }

        // Verify 3x3 xBR/EPX anti-staircasing smooths a 45-degree diagonal boundary cleanly
        // (eliminating the jagged L-shaped corner at the diagonal staircase!)
        int[] diagSrc = new int[16 * 16];
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 16; x++) {
                diagSrc[y * 16 + x] = (x + y < 15) ? 0xFFF0F0F0 : 0xFF101010;
            }
        }
        EdgeDirectedUpsampler.sampleEdgePreserving(diagSrc, 16, 16, 256, 256, 0.0f, 0.10f, 7, r, g, b, a, edge);
        // At source pixel (7,7) which sits on the staircase (x+y=14, bright), its bottom-right quadrant (x=124,y=124)
        // must be beveled/anti-aliased toward the dark diagonal instead of staying a rigid square 0.94 corner!
        float cornerVal = r[124 * 256 + 124];
        assertTrue(cornerVal < 0.72f, "Expected 45-degree staircase corner to be anti-aliased/beveled, got " + cornerVal);
        // While its interior top-left quadrant (x=114,y=114) remains bright!
        assertTrue(r[114 * 256 + 114] > 0.85f, "Expected diagonal interior to stay sharp bright, got " + r[114 * 256 + 114]);

        // Verify 90-degree T-junction (letter 'T' in TNT) is NEVER chamfered into a triangle!
        int[] tSrc = new int[16 * 16];
        java.util.Arrays.fill(tSrc, 0xFFF2F2F2); // white band
        // Draw crisp 1-pixel 'T': top bar y=5, x=5..9; vertical stem x=7, y=5..10
        for (int x = 5; x <= 9; x++) tSrc[5 * 16 + x] = 0xFF181828;
        for (int y = 5; y <= 10; y++) tSrc[y * 16 + 7] = 0xFF181828;
        EdgeDirectedUpsampler.sampleEdgePreserving(tSrc, 16, 16, 256, 256, 0.0f, 0.105f, 11, r, g, b, a, edge);
        // Pixel (6,6) is white directly under the left serif of 'T'; its top-right subpixel (x=109, y=98) must STAY bright white!
        float underSerif = r[98 * 256 + 109];
        assertTrue(underSerif > 0.78f, "Letter 'T' serif corner got chamfered into a triangle! r=" + underSerif);

        // Verify transparent glass center has ZERO phantom diagonal edgeMask / flat normal!
        int[] glassSrc = new int[16 * 16];
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 16; x++) {
                boolean border = (x == 0 || x == 15 || y == 0 || y == 15);
                boolean glint = (x == 2 && y == 3) || (x == 3 && y == 2) || (x == 13 && y == 12) || (x == 12 && y == 13);
                glassSrc[y * 16 + x] = (border || glint) ? 0xFFE8F4FF : 0x00000000;
            }
        }
        TextureMaterialTriple glass = MathematicalSeamlessEngine.generate(
                "minecraft:block/glass", glassSrc, 16, 16, 256, 256, MaterialClassifier.MaterialKind.ICE_SNOW_CRYSTAL);
        // Center pixel (128,128) is transparent interior -> normal must be flat neutral (128,128)
        int centerN = glass.normalArgb[128 * 256 + 128];
        int cNx = (centerN >>> 16) & 0xFF;
        int cNy = (centerN >>> 8) & 0xFF;
        assertTrue(Math.abs(cNx - 128) <= 2 && Math.abs(cNy - 128) <= 2,
                "Glass transparent center has phantom normal ridge: nx=" + cNx + " ny=" + cNy);
    }

    @Test
    void brickLayoutDetectorRespects2x4MazestoneBricksWithoutSlicing() {
        // Synthetic 16x16 2-wide x 4-row brick pattern (like twilightforest:block/mazestone_brick)
        int[] maze = new int[16 * 16];
        for (int y = 0; y < 16; y++) {
            int row = y / 4;
            int shift = (row % 2 == 1) ? 4 : 0;
            for (int x = 0; x < 16; x++) {
                boolean hSeam = (y % 4) == 3;
                boolean vSeam = ((x + shift) % 8) == 7;
                maze[y * 16 + x] = (hSeam || vSeam) ? 0xFF3E4440 : 0xFF7D857E;
            }
        }
        TextureMaterialTriple t = MathematicalSeamlessEngine.generate(
                "twilightforest:block/mazestone_brick", maze, 16, 16, 256, 256,
                MaterialClassifier.MaterialKind.COBBLE_MASONRY);
        // In row 0 (y=0..2, i.e., outY=24), the brick spans x=0..6 (outX=0..111).
        // The middle of that brick (x=3 -> outX=56, outY=24) must stay raised brick height (> 0.72), NOT a fake 4-col mortar trench!
        int midBrickH = (t.normalArgb[24 * 256 + 56] >>> 24) & 0xFF;
        assertTrue(midBrickH >= 185, "2x4 mazestone brick was sliced in half by a mismatched 4-col mortar grid! h=" + midBrickH);
    }

    @Test
    void dynamicLodManagerRegistrationIsThreadSafeUnderConcurrency() {
        DynamicLodStreamingManager mgr = DynamicLodStreamingManager.get();
        mgr.resetForAtlasReload();
        int[] src = makeSyntheticSeamless16x16(0xFF888888, 0xFF666666);
        List<CompletableFuture<Void>> tasks = new ArrayList<>();
        // Register 64 sprites sharing the same block stem concurrently across threads
        String[] suffixes = {"", "_top", "_bottom", "_side", "_front", "_back", "_end", "_on"};
        for (int i = 0; i < 64; i++) {
            final int idx = i;
            tasks.add(CompletableFuture.runAsync(() -> {
                String name = "block/test_blk_" + (idx / 8) + suffixes[idx % 8];
                Identifier id = Identifier.fromNamespaceAndPath("testmod", name);
                mgr.registerManagedSprite(new DynamicLodStreamingManager.ManagedSprite(
                        id, 16, 16, src, 256, false, 256, null));
            }));
        }
        CompletableFuture.allOf(tasks.toArray(new CompletableFuture[0])).join();
        assertEquals(64, mgr.managedCount(), "Concurrent sprite registration lost entries");
        mgr.resetForAtlasReload();
    }

    private static int[] makeSyntheticSeamless16x16(int c1, int c2) {
        int[] out = new int[256];
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 16; x++) {
                double wave = Math.sin(x * Math.PI / 8.0) * Math.cos(y * Math.PI / 8.0);
                out[y * 16 + x] = wave >= 0 ? c1 : c2;
            }
        }
        return out;
    }

    private static double meanBorderDiff(int[] argb, int w, int h) {
        double sum = 0.0;
        int cnt = 0;
        for (int y = 0; y < h; y++) {
            sum += rgbDist(argb[y * w], argb[y * w + (w - 1)]);
            cnt++;
        }
        for (int x = 0; x < w; x++) {
            sum += rgbDist(argb[x], argb[(h - 1) * w + x]);
            cnt++;
        }
        return sum / cnt;
    }

    private static double meanInteriorDiff(int[] argb, int w, int h) {
        double sum = 0.0;
        int cnt = 0;
        for (int y = 0; y < h - 1; y += 2) {
            for (int x = 0; x < w - 1; x += 2) {
                sum += rgbDist(argb[y * w + x], argb[y * w + x + 1]);
                sum += rgbDist(argb[y * w + x], argb[(y + 1) * w + x]);
                cnt += 2;
            }
        }
        return sum / cnt;
    }

    private static double rgbDist(int p1, int p2) {
        int dr = ((p1 >>> 16) & 0xFF) - ((p2 >>> 16) & 0xFF);
        int dg = ((p1 >>> 8) & 0xFF) - ((p2 >>> 8) & 0xFF);
        int db = (p1 & 0xFF) - (p2 & 0xFF);
        return Math.sqrt(dr * dr + dg * dg + db * db);
    }
}
