package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v2.tank.LatexTankBlock;
import com.latexcraft.v2.weapon.rope.RopeStakeMath;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.BitSet;
import java.util.List;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;

/**
 * Phase 5 Java 25 Zero-GC &amp; 20-TPS performance lock-in tests covering audited LatexCraft
 * BERs, entity renderers, skybox renderer, HUD/layer FX, block collision shapes, block entities,
 * fluids, wearables, and mob effects.
 */
final class Phase5PerfInvariantsTest {

    private static final Path PROJECT_ROOT = findProjectRoot();
    private static final Path JAVA_ROOT = PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft"));

    private static final List<Pattern> FORBIDDEN_RENDER_HOT_PATTERNS = List.of(
            Pattern.compile("\\bString\\.format\\s*\\("),
            Pattern.compile("\\.stream\\s*\\(|\\bStream\\.of\\s*\\("),
            Pattern.compile("\\bIdentifier\\.(?:fromNamespaceAndPath|parse|withDefaultNamespace)\\s*\\("),
            Pattern.compile("\\bnew\\s+Matrix4f\\b")
    );

    @Test
    void tankMultiCollisionMaskCoversAll32StatesBijectivelyAndEliminatesRuntimeShapesOr() throws IOException {
        BitSet seen = new BitSet(32);
        for (int floor = 0; floor <= 1; floor++) {
            for (int n = 0; n <= 1; n++) {
                for (int s = 0; s <= 1; s++) {
                    for (int w = 0; w <= 1; w++) {
                        for (int e = 0; e <= 1; e++) {
                            int mask = LatexTankBlock.computeMultiCollisionMask(
                                    floor == 1, n == 1, s == 1, w == 1, e == 1
                            );
                            assertTrue(mask >= 0 && mask < 32, "mask out of [0..31]: " + mask);
                            assertFalse(seen.get(mask), "duplicate bitmask: " + mask);
                            seen.set(mask);
                        }
                    }
                }
            }
        }
        assertEquals(32, seen.cardinality(), "All 32 multi-block collision masks must be reachable");

        String tankBlockSrc = readJava("v2/tank/LatexTankBlock.java");
        String collisionBody = extractMethodBody(tankBlockSrc, "protected VoxelShape getCollisionShape(");
        assertFalse(collisionBody.contains("Shapes.or("),
                "LatexTankBlock.getCollisionShape must look up pre-baked shapes instead of calling Shapes.or per tick");
        assertFalse(collisionBody.contains("pos.north()") || collisionBody.contains("pos.south()")
                        || collisionBody.contains("pos.west()") || collisionBody.contains("pos.east()"),
                "LatexTankBlock.getCollisionShape must reuse MutableBlockPos instead of allocating neighbor BlockPos");
        assertTrue(collisionBody.contains("MULTI_COLLISION_SHAPES[mask]"),
                "LatexTankBlock.getCollisionShape must index pre-baked MULTI_COLLISION_SHAPES");

        String animateBody = extractMethodBody(tankBlockSrc, "public void animateTick(");
        String splashBody = extractMethodBody(tankBlockSrc, "private static void spawnSplashParticles(");
        assertFalse(animateBody.contains("new DustParticleOptions("),
                "LatexTankBlock.animateTick must reuse cached TankParticles");
        assertFalse(splashBody.contains("new DustParticleOptions("),
                "LatexTankBlock.spawnSplashParticles must reuse cached TankParticles");
    }

    @Test
    void ropeStakeMathZeroAllocOverloadsMatchAllocatingOverloadsExactly() {
        double[] outAttach = new double[3];
        for (int total : new int[]{4, 5, 6}) {
            for (int idx = 0; idx < total + 2; idx++) {
                for (double[] dims : new double[][]{{0.6, 1.8}, {1.4, 2.9}, {Double.NaN, Double.NaN}}) {
                    double[] expected = RopeStakeMath.computeTargetAttachOffset(idx, total, dims[0], dims[1]);
                    RopeStakeMath.computeTargetAttachOffsetInto(idx, total, dims[0], dims[1], outAttach);
                    assertArrayEquals(expected, outAttach, 0.0);
                }
            }
        }

        double[][] pullCases = {
                {0.0, 64.0, 0.0, 0.5, 64.0, 0.5, 1.35},          // inside slack radius -> false / zero
                {0.0, 64.0, 0.0, 1.35, 64.0, 0.0, 1.35},         // exact boundary -> false / zero
                {0.0, 64.0, 0.0, 4.0, 66.0, -3.0, 1.35},         // stretched -> true / inward pull
                {100.0, 70.0, -50.0, 100.0, 60.0, -58.0, 1.35},  // high tension clamp
                {Double.NaN, 64.0, 0.0, 2.0, 64.0, 2.0, 1.35}    // NaN guard -> false / zero
        };
        double[] outPull = new double[3];
        for (double[] c : pullCases) {
            double[] expected = RopeStakeMath.computePinPullVector(c[0], c[1], c[2], c[3], c[4], c[5], c[6]);
            boolean applied = RopeStakeMath.computePinPullVectorInto(
                    c[0], c[1], c[2], c[3], c[4], c[5], c[6], outPull
            );
            assertArrayEquals(expected, outPull, 0.0);
            boolean expectedApplied = expected[0] != 0.0 || expected[1] != 0.0 || expected[2] != 0.0;
            assertEquals(expectedApplied, applied);
        }

        // Tight 100k zero-alloc micro-loop sanity check (verifies steady-state finite throughput)
        double sink = 0.0;
        for (int i = 0; i < 100_000; i++) {
            RopeStakeMath.computeTargetAttachOffsetInto(i % 5, 5, 0.6, 1.8, outAttach);
            RopeStakeMath.computePinPullVectorInto(0.0, 64.0, 0.0, 3.0, 64.0, 4.0, 1.35, outPull);
            sink += outAttach[0] + outPull[2];
        }
        assertTrue(Double.isFinite(sink));
    }

    @Test
    void renderersAndBlockEntitiesCacheBoundsAndEliminatePerFrameAllocations() throws IOException {
        String tankBeSrc = readJava("v2/tank/LatexTankBlockEntity.java");
        assertTrue(tankBeSrc.contains("cachedMasterPos"),
                "LatexTankBlockEntity must cache resolved multiblock masterPos");
        assertTrue(tankBeSrc.contains("getCachedRenderBounds"),
                "LatexTankBlockEntity must cache BER render bounding box");
        String findNearbyBody = extractMethodBody(tankBeSrc, "public static @Nullable LatexTankBlockEntity findNearbyFilledTank(");
        assertFalse(findNearbyBody.contains("Direction.values()"),
                "LatexTankBlockEntity.findNearbyFilledTank must reuse cached DIRECTIONS array");
        assertTrue(findNearbyBody.contains("level.isLoaded(cursor)"),
                "LatexTankBlockEntity.findNearbyFilledTank must guard chunk boundaries");

        String tankBerSrc = readJava("v2/tank/client/LatexTankBlockEntityRenderer.java");
        String tankRbb = extractMethodBody(tankBerSrc, "public AABB getRenderBoundingBox(");
        assertTrue(tankRbb.contains("getCachedRenderBounds(") && tankRbb.contains("cacheRenderBounds("),
                "LatexTankBlockEntityRenderer.getRenderBoundingBox must reuse cached AABB");

        String showerBerSrc = readJava("v2/utility/client/LatexShowerBlockEntityRenderer.java");
        String showerRbb = extractMethodBody(showerBerSrc, "public AABB getRenderBoundingBox(");
        assertTrue(showerRbb.contains("getCachedRenderBounds()") && showerRbb.contains("setCachedRenderBounds("),
                "LatexShowerBlockEntityRenderer.getRenderBoundingBox must reuse cached AABB");

        String showerBlockSrc = readJava("v2/utility/LatexShowerBlock.java");
        String curtainBody = extractMethodBody(showerBlockSrc, "public static void spawnCurtainParticles(");
        assertFalse(curtainBody.contains("rotateNozzlePxToBlockLocal(") || curtainBody.contains("toLowerCase("),
                "LatexShowerBlock.spawnCurtainParticles must use precomputed NOZZLE_LOCAL_X/Z tables");

        String altarBeSrc = readJava("v2/prison/LeviathanAltarBlockEntity.java");
        String altarTick = extractMethodBody(altarBeSrc, "public static void serverTick(");
        assertTrue(altarTick.contains("cachedTriggerBox"),
                "LeviathanAltarBlockEntity.serverTick must cache triggerBox AABB");
        assertFalse(altarTick.contains("getEntitiesOfClass("),
                "LeviathanAltarBlockEntity.serverTick must scan serverLevel.players() directly");

        String skySrc = readJava("v2/client/sky/LatexDimensionSkyRenderer.java");
        for (String methodSig : List.of(
                "public boolean renderSky(",
                "private void renderSkyDisc(",
                "private void renderSunAndCorona(",
                "private void renderStars(",
                "private void drawPositionColorFan("
        )) {
            String body = extractMethodBody(skySrc, methodSig);
            assertFalse(body.contains("pushDebugGroup(() ->"),
                    "LatexDimensionSkyRenderer " + methodSig + " must not allocate per-frame debug-group lambdas");
            assertFalse(body.contains("getModelViewMatrixCopy()"),
                    "LatexDimensionSkyRenderer " + methodSig + " must reuse scratchMat instead of getModelViewMatrixCopy()");
        }
        String starsBody = extractMethodBody(skySrc, "private GpuBuffer buildStarsBuffer(");
        int loopIdx = starsBody.indexOf("for (int i = 0; i < STAR_COUNT");
        assertTrue(loopIdx > 0);
        assertFalse(starsBody.substring(loopIdx).contains("new Vector3f("),
                "LatexDimensionSkyRenderer.buildStarsBuffer must hoist Vector3f scratch objects outside the 1600-star loop");

        String coatingLayerSrc = readJava("v2/client/fx/GooCoatingRenderLayer.java");
        assertTrue(extractMethodBody(coatingLayerSrc, "private static void extractCoatingState(")
                        .contains("getActiveEffectsMap().isEmpty()"),
                "GooCoatingRenderLayer must fast-skip entities with empty active effects map");

        String clientFxSrc = readJava("v2/client/fx/LatexV2ClientFx.java");
        assertTrue(extractMethodBody(clientFxSrc, "public static void onClientTick(")
                        .contains("getActiveEffectsMap().isEmpty()"),
                "LatexV2ClientFx.onClientTick must fast-skip entities with empty active effects map");

        String hudSrc = readJava("v2/client/fx/RubberscreenHudOverlay.java");
        String hudRender = extractMethodBody(hudSrc, "public void render(");
        assertTrue(hudRender.contains("getActiveEffectsMap().isEmpty()"),
                "RubberscreenHudOverlay.render must fast-skip when player has no active effects");
        assertTrue(hudRender.contains("cachedFx"),
                "RubberscreenHudOverlay.render must cache intra-tick CoatingFxState across render frames");
        assertFalse(hudRender.contains("hasBlackGooCoating(") || hudRender.contains("hasWhiteGooCoating("),
                "RubberscreenHudOverlay.render must avoid redundant hasEffect + getEffect double lookups");

        String cultistRendererSrc = readJava("v2/entity/cultist/client/LatexCultistRenderer.java");
        assertTrue(cultistRendererSrc.contains("emissiveRenderType"),
                "LatexCultistRenderer must cache EyesLayer RenderType instead of calling RenderTypes.eyes per frame");

        String stakeEntitySrc = readJava("v2/weapon/rope/RubberStakeEntity.java");
        String stakeTick = extractMethodBody(stakeEntitySrc, "public void tick(");
        assertTrue(stakeTick.contains("computePinPullVectorInto("),
                "RubberStakeEntity.tick must use zero-alloc computePinPullVectorInto");
        assertTrue(stakeTick.contains("MAX_TETHER_BREAK_DISTANCE_SQ"),
                "RubberStakeEntity.tick must compare squared distance to avoid per-tick sqrt");

        String stakeRendererSrc = readJava("v2/weapon/rope/client/RubberStakeRenderer.java");
        assertTrue(extractMethodBody(stakeRendererSrc, "public void extractRenderState(")
                        .contains("computeTargetAttachOffsetInto("),
                "RubberStakeRenderer.extractRenderState must use zero-alloc computeTargetAttachOffsetInto");
    }

    @Test
    void tickEffectsWearablesFluidsAndMachinesEliminateHotPathAllocations() throws IOException {
        String wearableEventsSrc = readJava("item/armor/WearableEvents.java");
        assertTrue(extractMethodBody(wearableEventsSrc, "private static void tickGasMask(")
                        .contains("getEquippedGasMaskStack("),
                "WearableEvents.tickGasMask must use zero-alloc getEquippedGasMaskStack");

        String heelsSrc = readJava("item/armor/LatexHeelsItem.java");
        assertTrue(heelsSrc.contains("HARD_BLOCK_CACHE"),
                "LatexHeelsItem.isHardBlockForHeelClick must cache Block -> hard boolean in O(1)");

        String boundSrc = readJava("v2/effect/RubberBoundEffect.java");
        assertFalse(extractMethodBody(boundSrc, "public boolean applyEffectTick(").contains("computeIfAbsent("),
                "RubberBoundEffect.applyEffectTick must avoid per-tick capturing-lambda computeIfAbsent");

        String cagedSrc = readJava("v2/effect/RubberCagedEffect.java");
        assertFalse(extractMethodBody(cagedSrc, "public boolean applyEffectTick(").contains("computeCagedVelocity("),
                "RubberCagedEffect.applyEffectTick must avoid per-tick Vec3d allocation");

        for (String fluidRel : List.of(
                "v2/fluid/LiquidGooFluid.java",
                "v2/fluid/BlackLiquidLatexFluid.java",
                "v2/fluid/WhiteLiquidLatexFluid.java",
                "fluid/LiquidLatexFluid.java"
        )) {
            String animateBody = extractMethodBody(readJava(fluidRel), "protected void animateTick(");
            assertFalse(animateBody.contains("pos.above()"),
                    fluidRel + " animateTick must reuse MutableBlockPos instead of allocating pos.above()");
        }
        String gooAnimate = extractMethodBody(readJava("v2/fluid/LiquidGooFluid.java"), "protected void animateTick(");
        assertTrue(gooAnimate.indexOf("random.nextInt(7)") < gooAnimate.indexOf("level.getBlockState("),
                "LiquidGooFluid.animateTick must roll random chance BEFORE querying level.getBlockState");

        String vulcBlockAnimate = extractMethodBody(readJava("machine/VulcanizerBlock.java"), "public void animateTick(");
        assertFalse(vulcBlockAnimate.contains("pos.above()"),
                "VulcanizerBlock.animateTick must reuse MutableBlockPos instead of allocating pos.above()");

        String vulcBeSrc = readJava("machine/VulcanizerBlockEntity.java");
        assertFalse(extractMethodBody(vulcBeSrc, "createSidedHandlerArray(").contains("Direction.values()"),
                "VulcanizerBlockEntity must use cached DIRECTION_COUNT instead of Direction.values()");

        String tapBeSrc = readJava("fluid/LatexTapBlockEntity.java");
        assertTrue(tapBeSrc.contains("scratchPos"),
                "LatexTapBlockEntity must reuse scratchPos instead of allocating BlockPos per cadence");

        String weaverSrc = readJava("v2/entity/weaver/RubberWeaverEntity.java");
        assertTrue(weaverSrc.contains("cachedGooBallItem"),
                "RubberWeaverEntity.performRangedAttack must cache cachedGooBallItem");
    }

    @Test
    void auditedRenderHotPathsContainZeroForbiddenAllocationAntiPatterns() throws IOException {
        List<String[]> rendererMethods = List.of(
                new String[]{"v2/tank/client/LatexTankBlockEntityRenderer.java", "public void submit("},
                new String[]{"v2/tank/client/LatexTankBlockEntityRenderer.java", "public void extractRenderState("},
                new String[]{"v2/utility/client/LatexShowerBlockEntityRenderer.java", "public void submit("},
                new String[]{"v2/utility/client/LatexShowerBlockEntityRenderer.java", "public void extractRenderState("},
                new String[]{"v2/client/sky/LatexDimensionSkyRenderer.java", "public boolean renderSky("},
                new String[]{"v2/client/fx/GooCoatingRenderLayer.java", "public void submit("},
                new String[]{"client/render/LatexGooProjectileRenderer.java", "public void submit("},
                new String[]{"v2/weapon/bolas/client/ChainBolasRenderer.java", "public void submit("},
                new String[]{"v2/weapon/bolas/client/RubberCageRenderer.java", "public void submit("},
                new String[]{"v2/weapon/rope/client/RubberRopeProjectileRenderer.java", "public void submit("},
                new String[]{"v2/weapon/rope/client/RubberStakeRenderer.java", "public void submit("},
                new String[]{"v2/entity/cultist/client/LatexCultistRenderer.java", "public void extractRenderState("}
        );

        for (String[] entry : rendererMethods) {
            String rel = entry[0];
            String sig = entry[1];
            String body = extractMethodBody(readJava(rel), sig);
            for (Pattern forbidden : FORBIDDEN_RENDER_HOT_PATTERNS) {
                assertFalse(forbidden.matcher(body).find(),
                        rel + " (" + sig + ") matched forbidden hot-path pattern: " + forbidden.pattern());
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve(Path.of("src", "main", "java")))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft module root");
    }

    private static String readJava(String relPath) throws IOException {
        Path file = JAVA_ROOT.resolve(relPath);
        assertTrue(Files.isRegularFile(file), "Missing source file: " + file);
        return Files.readString(file, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String src, String signaturePrefix) {
        int start = src.indexOf(signaturePrefix);
        assertTrue(start >= 0, "Could not find method signature '" + signaturePrefix + "'");
        int openBrace = src.indexOf('{', start);
        assertTrue(openBrace > start, "Could not find opening brace for '" + signaturePrefix + "'");
        int depth = 0;
        for (int i = openBrace; i < src.length(); i++) {
            char c = src.charAt(i);
            if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) {
                    return src.substring(openBrace, i + 1);
                }
            }
        }
        throw new IllegalStateException("Unbalanced braces for '" + signaturePrefix + "'");
    }
}
