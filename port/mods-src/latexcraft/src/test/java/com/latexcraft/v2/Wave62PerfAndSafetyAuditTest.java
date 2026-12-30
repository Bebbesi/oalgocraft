package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.decor.DecorSeatEntity;
import com.latexcraft.v2.dim.client.LatexDimensionAtmosphereV3Fx;
import com.latexcraft.v2.utility.AbyssalStructureCompassItem;
import com.latexcraft.v2.utility.ExplorationToolsMath;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.server.level.ParticleStatus;
import org.junit.jupiter.api.Test;

/**
 * Wave v1.0.63 Zero-GC, Chunk/Border Safety, Seat-Lifecycle, &amp; Memory-Leak Regression Audit
 * across ALL 69 Wave v1.0.61/v1.0.62 Java classes:
 * <ul>
 *   <li>{@code com.latexcraft.v2.mob.v4.*} (6 V4 wildlife species, models, renderers, emissive layers)</li>
 *   <li>{@code com.latexcraft.v2.relic.*} (4 boss weapons, 4 boss relic charms, 5 sculpted pedestals)</li>
 *   <li>{@code com.latexcraft.v2.decor.*} ({@code DecorSeatEntity}, {@code LabFurnitureBlock}, gothic/statues)</li>
 *   <li>{@code com.latexcraft.v2.utility.*} (compass, obelisk, return shard, shower, pet bowl)</li>
 *   <li>{@code com.latexcraft.v2.dim.client.LatexDimensionAtmosphereV3Fx}</li>
 * </ul>
 */
final class Wave62PerfAndSafetyAuditTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path V2_JAVA_ROOT =
            MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2"));

    private static final List<String> V4_WILDLIFE_ENTITIES = List.of(
            "mob/v4/aquatic/CavernCrystalWispEntity.java",
            "mob/v4/aquatic/LuminousKoiSwimmerEntity.java",
            "mob/v4/land/AmethystCrystalBeetleEntity.java",
            "mob/v4/land/RubberSlimePupEntity.java",
            "mob/v4/sky/ChromeHummingbirdEntity.java",
            "mob/v4/sky/VelvetGlowMothEntity.java"
    );

    private static final List<String> V4_WILDLIFE_MODELS = List.of(
            "mob/v4/aquatic/client/CavernCrystalWispModel.java",
            "mob/v4/aquatic/client/LuminousKoiSwimmerModel.java",
            "mob/v4/land/client/AmethystCrystalBeetleModel.java",
            "mob/v4/land/client/RubberSlimePupModel.java",
            "mob/v4/sky/client/ChromeHummingbirdModel.java",
            "mob/v4/sky/client/VelvetGlowMothModel.java"
    );

    private static final List<String> V4_WILDLIFE_RENDERERS_AND_LAYERS = List.of(
            "mob/v4/aquatic/client/CavernCrystalWispRenderer.java",
            "mob/v4/aquatic/client/LuminousKoiSwimmerRenderer.java",
            "mob/v4/land/client/AmethystCrystalBeetleEmissiveLayer.java",
            "mob/v4/land/client/AmethystCrystalBeetleRenderer.java",
            "mob/v4/land/client/RubberSlimePupEmissiveLayer.java",
            "mob/v4/land/client/RubberSlimePupRenderer.java",
            "mob/v4/sky/client/ChromeHummingbirdRenderer.java",
            "mob/v4/sky/client/VelvetGlowMothRenderer.java"
    );

    private static final Pattern FORBIDDEN_MODEL_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final Pattern STATIC_LEAK_CACHE_PATTERN = Pattern.compile(
            "static\\s+(?:final\\s+)?(?:Map|HashMap|ConcurrentHashMap|WeakHashMap|Set|HashSet|List|ArrayList|Deque|Queue)\\s*<[^>]*(?:Entity|Player|Level|Chunk)[^>]*>\\s+[A-Za-z_][A-Za-z0-9_]*\\s*[=;]"
    );

    @Test
    void decorSeatEntityLifecycleZeroAllocPositioningAndDismountSafety() throws IOException {
        // 1. Pure-Java seat discard truth table
        assertFalse(DecorSeatEntity.shouldDiscardSeat(true, true, false, 0));
        assertFalse(DecorSeatEntity.shouldDiscardSeat(true, true, true, 0));
        assertFalse(DecorSeatEntity.shouldDiscardSeat(true, false, false, 0));
        assertFalse(DecorSeatEntity.shouldDiscardSeat(true, false, false, DecorSeatEntity.EMPTY_GRACE_TICKS - 1));
        assertTrue(DecorSeatEntity.shouldDiscardSeat(true, false, false, DecorSeatEntity.EMPTY_GRACE_TICKS));
        assertTrue(DecorSeatEntity.shouldDiscardSeat(true, false, true, 0));
        assertTrue(DecorSeatEntity.shouldDiscardSeat(false, true, true, 0));
        assertTrue(DecorSeatEntity.shouldDiscardSeat(false, false, false, 0));

        // 2. DecorSeatEntity source invariants
        String seatSrc = readV2("decor/DecorSeatEntity.java");
        String savedBody = extractMethodBody(seatSrc, "public boolean shouldBeSaved(");
        assertTrue(savedBody.contains("return false;"), "DecorSeatEntity must never persist across chunk unloads");

        String tickBody = extractMethodBody(seatSrc, "public void tick(");
        assertTrue(tickBody.contains("if (passenger != null)") && tickBody.contains("releaseAndDiscard(serverLevel, true)"),
                "DecorSeatEntity.tick must immediately discard on invalid/disconnected non-null passenger");

        String anchorBody = extractMethodBody(seatSrc, "private boolean isAnchorIntact(");
        assertTrue(anchorBody.contains("level.isOutsideBuildHeight(pos)") && anchorBody.contains("!level.isLoaded(pos)"),
                "DecorSeatEntity.isAnchorIntact must guard build height and chunk load status");

        String positionRiderBody = extractMethodBody(seatSrc, "protected void positionRider(");
        assertFalse(positionRiderBody.contains("computeSeatWorldPos(") || positionRiderBody.contains("new Vec3("),
                "DecorSeatEntity.positionRider runs every tick and must not allocate Vec3");

        String dismountBody = extractMethodBody(seatSrc, "private boolean isSafeDismountSpot(");
        assertTrue(dismountBody.contains("this.dismountProbe.set("),
                "DecorSeatEntity.isSafeDismountSpot must reuse dismountProbe MutableBlockPos");
        assertFalse(dismountBody.contains("BlockPos.containing(")
                        || dismountBody.contains(".above(")
                        || dismountBody.contains(".below("),
                "DecorSeatEntity.isSafeDismountSpot must not allocate per-probe BlockPos objects");
        assertTrue(dismountBody.contains("level.isOutsideBuildHeight(this.dismountProbe)")
                        && dismountBody.contains("level.getWorldBorder().isWithinBounds(this.dismountProbe)")
                        && dismountBody.contains("level.isLoaded(this.dismountProbe)"),
                "DecorSeatEntity.isSafeDismountSpot must guard build height, world border, and loaded chunks");

        String removalBody = extractMethodBody(seatSrc, "public void onRemoval(");
        assertTrue(removalBody.contains("player.resetFallDistance()"),
                "DecorSeatEntity.onRemoval must reset mounted player fallDistance on unexpected removal");

        // 3. Bytecode verification: 0 heap allocations in DecorSeatEntity.tick & positionRider
        byte[] seatBytes = loadClassBytesByName("com.latexcraft.v2.decor.DecorSeatEntity");
        List<String> seatHotAllocs = findAllocationOpcodesInMethods(seatBytes, Set.of("tick", "positionRider"));
        assertTrue(seatHotAllocs.isEmpty(),
                "DecorSeatEntity.tick/positionRider must have 0 allocation opcodes, found: " + seatHotAllocs);

        // 4. LabFurnitureBlock cleanup hooks + cached enum VALUES arrays (0 array clone per animateTick)
        String labSrc = readV2("decor/LabFurnitureBlock.java");
        assertTrue(extractMethodBody(labSrc, "public BlockState playerWillDestroy(").contains("DecorSeatEntity.releaseSeatsAt("),
                "LabFurnitureBlock.playerWillDestroy must release seated DecorSeatEntity");
        assertTrue(extractMethodBody(labSrc, "protected void affectNeighborsAfterRemoval(").contains("DecorSeatEntity.releaseSeatsAt("),
                "LabFurnitureBlock.affectNeighborsAfterRemoval must release seated DecorSeatEntity");

        assertTrue(labSrc.contains("private static final BossHoloPreset[] VALUES = values();"),
                "BossHoloPreset must cache VALUES array to avoid per-tick values() cloning");
        assertTrue(labSrc.contains("private static final BubbleIntensity[] VALUES = values();"),
                "BubbleIntensity must cache VALUES array to avoid per-tick values() cloning");

        byte[] holoEnumBytes = loadClassBytesByName("com.latexcraft.v2.decor.LabFurnitureBlock$BossHoloPreset");
        assertTrue(findAllocationOpcodesInMethods(holoEnumBytes, Set.of("byMode")).isEmpty(),
                "BossHoloPreset.byMode must have 0 allocation opcodes");
        byte[] bubbleEnumBytes = loadClassBytesByName("com.latexcraft.v2.decor.LabFurnitureBlock$BubbleIntensity");
        assertTrue(findAllocationOpcodesInMethods(bubbleEnumBytes, Set.of("byMode")).isEmpty(),
                "BubbleIntensity.byMode must have 0 allocation opcodes");

        String animateTickBody = extractMethodBody(labSrc, "public void animateTick(");
        String specimenBody = extractMethodBody(labSrc, "private static void emitBubblingSpecimenParticles(");
        String holoBody = extractMethodBody(labSrc, "private static void emitHoloProjectorParticles(");
        assertFalse(animateTickBody.contains("new DustParticleOptions")
                        || specimenBody.contains("new DustParticleOptions")
                        || holoBody.contains("new DustParticleOptions"),
                "LabFurnitureBlock.animateTick helpers must reuse pre-allocated static DustParticleOptions");
    }

    @Test
    void explorationToolsCompassObeliskAndShardChunkBorderSafety() throws IOException {
        // 1. ResonanceReturnShardItem: build-height + world-border guard BEFORE targetLevel.getChunk(...)
        String shardSrc = readV2("utility/ResonanceReturnShardItem.java");
        String shardUseBody = extractMethodBody(shardSrc, "public InteractionResult use(");
        int heightGuardIdx = shardUseBody.indexOf("targetLevel.isOutsideBuildHeight(boundPos)");
        int borderGuardIdx = shardUseBody.indexOf("targetLevel.getWorldBorder().isWithinBounds(boundPos)");
        int getChunkIdx = shardUseBody.indexOf("targetLevel.getChunk(");
        assertTrue(heightGuardIdx >= 0 && borderGuardIdx >= 0 && getChunkIdx >= 0,
                "ResonanceReturnShardItem.use must guard build height & world border and verify chunk");
        assertTrue(heightGuardIdx < getChunkIdx && borderGuardIdx < getChunkIdx,
                "ResonanceReturnShardItem.use must validate build height & world border BEFORE force-loading anchor chunk");

        String landingBody = extractMethodBody(shardSrc, "private static BlockPos findSafeLandingSpot(");
        assertTrue(landingBody.contains("LANDING_PROBE.get()"),
                "ResonanceReturnShardItem.findSafeLandingSpot must reuse ThreadLocal LANDING_PROBE");
        assertFalse(landingBody.contains("new BlockPos.MutableBlockPos"),
                "ResonanceReturnShardItem.findSafeLandingSpot must not allocate fresh MutableBlockPos instances");
        assertTrue(landingBody.contains("level.isOutsideBuildHeight(probe)")
                        && landingBody.contains("level.getWorldBorder().isWithinBounds(probe)")
                        && landingBody.contains("level.isLoaded(probe)"),
                "ResonanceReturnShardItem.findSafeLandingSpot must guard build height, world border, and loaded chunks");
        assertTrue(landingBody.contains("level.getMaxY() - 2"),
                "ResonanceReturnShardItem.findSafeLandingSpot fallback Y must clamp safely beneath world ceiling");

        // 2. ObsidianResonanceObeliskBlock: build-height + world-border guard on binding + zero-GC animateTick
        String obeliskSrc = readV2("utility/ObsidianResonanceObeliskBlock.java");
        String bindBody = extractMethodBody(obeliskSrc, "private static InteractionResult bindReturnPoint(");
        assertTrue(bindBody.contains("serverLevel.isOutsideBuildHeight(pos)")
                        && bindBody.contains("serverLevel.getWorldBorder().isWithinBounds(pos)"),
                "ObsidianResonanceObeliskBlock.bindReturnPoint must reject out-of-bounds anchor positions");
        String obeliskAnimateBody = extractMethodBody(obeliskSrc, "public void animateTick(");
        assertFalse(obeliskAnimateBody.contains("new DustParticleOptions") || obeliskAnimateBody.contains("new BlockPos"),
                "ObsidianResonanceObeliskBlock.animateTick must reuse static DustParticleOptions with zero BlockPos alloc");

        // 3. AbyssalStructureCompassItem: non-throwing registry lookup + loaded-chunk guard + cooldown bounds
        assertEquals(200, AbyssalStructureCompassItem.LOCATE_COOLDOWN_TICKS);
        assertEquals(60, AbyssalStructureCompassItem.NOT_FOUND_COOLDOWN_TICKS);
        assertEquals(100, AbyssalStructureCompassItem.SEARCH_RADIUS_CHUNKS);

        String compassSrc = readV2("utility/AbyssalStructureCompassItem.java");
        String compassUseBody = extractMethodBody(compassSrc, "public InteractionResult use(");
        assertFalse(compassUseBody.contains("lookupOrThrow("),
                "AbyssalStructureCompassItem.use must use Optional lookup(Registries.STRUCTURE), never lookupOrThrow");
        assertTrue(compassUseBody.contains("lookup(Registries.STRUCTURE)")
                        && compassUseBody.contains("serverLevel.isLoaded(player.blockPosition())"),
                "AbyssalStructureCompassItem.use must safely lookup structure registry and verify chunk is loaded");

        // 4. ExplorationToolsMath pure-Java stress & non-finite safety
        assertEquals(ExplorationToolsMath.CompassOctant.NORTH,
                ExplorationToolsMath.computeCompassOctant(Double.NaN, Double.POSITIVE_INFINITY));
        assertEquals(ExplorationToolsMath.CompassOctant.NORTH,
                ExplorationToolsMath.computeCompassOctant(0.0, 0.0));
        for (int i = -500; i < 9500; i++) {
            int idx = ExplorationToolsMath.normalizeTargetIndex(i, 6);
            assertTrue(idx >= 0 && idx < 6);
            int next = ExplorationToolsMath.cycleTargetIndex(idx, 6);
            assertEquals((idx + 1) % 6, next);
            ExplorationToolsMath.Vec3Point pt = ExplorationToolsMath.sampleGuidingBeamPoint(
                    0.0, 64.0, 0.0, i * 3.0, -i * 2.0, i & 15, 16, 14.0
            );
            assertTrue(Double.isFinite(pt.x()) && Double.isFinite(pt.y()) && Double.isFinite(pt.z()));
        }
    }

    @Test
    void latexDimensionAtmosphereV3FxBytecodeZeroAllocAndChunkGuards() throws IOException {
        // 1. Source verification of build-height & loaded-chunk guards before every biome/block read
        String fxSrc = readV2("dim/client/LatexDimensionAtmosphereV3Fx.java");

        String tickBody = extractMethodBody(fxSrc, "public static void tick(");
        int scratchSetIdx = tickBody.indexOf("SCRATCH_POS.set(pbx, pby, pbz)");
        int guardIdx = tickBody.indexOf("level.isOutsideBuildHeight(SCRATCH_POS) || !level.isLoaded(SCRATCH_POS)");
        int biomeIdx = tickBody.indexOf("level.getBiome(SCRATCH_POS)");
        assertTrue(scratchSetIdx >= 0 && guardIdx > scratchSetIdx && biomeIdx > guardIdx,
                "LatexDimensionAtmosphereV3Fx.tick must guard build height and chunk load before getBiome");

        for (String emitterSig : List.of(
                "private static int emitAquaticPlanktonAndBubbles(",
                "private static int emitSavannaGoldenPollen(",
                "private static int emitNightRainSplashSparks("
        )) {
            String body = extractMethodBody(fxSrc, emitterSig);
            assertTrue(body.contains("level.isLoaded(SCRATCH_POS)"),
                    "LatexDimensionAtmosphereV3Fx " + emitterSig + " must guard chunk boundaries with level.isLoaded");
            assertTrue(body.contains("level.getMinY()") && body.contains("level.getMaxY()"),
                    "LatexDimensionAtmosphereV3Fx " + emitterSig + " must clamp vertical probes inside build height");
        }

        // 2. Bytecode verification: ZERO heap-allocation opcodes outside <clinit>/<init>
        byte[] fxBytes = loadClassBytesByName("com.latexcraft.v2.dim.client.LatexDimensionAtmosphereV3Fx");
        List<String> runtimeAllocs = findAllocationOpcodesOutsideClinit(fxBytes);
        assertTrue(runtimeAllocs.isEmpty(),
                "LatexDimensionAtmosphereV3Fx must have 0 heap-allocation opcodes outside <clinit>, found: " + runtimeAllocs);

        // 3. Steady-state 100k-tick particle budget ceiling verification
        LatexDimensionAtmosphereV3Fx.reset();
        ParticleStatus[] statuses = ParticleStatus.values();
        for (int tick = 0; tick < 100_000; tick++) {
            ParticleStatus status = statuses[tick % statuses.length];
            int totalCap = LatexDimensionAtmosphereV3Fx.budgetForStatus(status);
            assertTrue(totalCap > 0 && totalCap <= LatexDimensionAtmosphereV3Fx.MAX_PARTICLES_PER_TICK);
            int boss = LatexDimensionAtmosphereV3Fx.bossMoteBudget((tick % 5), status, tick);
            int plankton = LatexDimensionAtmosphereV3Fx.aquaticPlanktonBudget(status, tick);
            int pollen = LatexDimensionAtmosphereV3Fx.savannaPollenBudget(status, tick);
            int rain = LatexDimensionAtmosphereV3Fx.nightRainRippleBudget((tick % 100) / 100.0f, status, tick);
            assertTrue(boss >= 0 && boss <= 4);
            assertTrue(plankton >= 0 && plankton <= 4);
            assertTrue(pollen >= 0 && pollen <= 4);
            assertTrue(rain >= 0 && rain <= 4);
            assertTrue(boss + plankton + pollen + rain <= LatexDimensionAtmosphereV3Fx.MAX_PARTICLES_PER_TICK);
        }
    }

    @Test
    void allSixV4WildlifeSpeciesModelsAndRenderersAreZeroGcAndSideSafe() throws IOException {
        // 1. All 6 V4 wildlife entities: zero hot-path Vec3 / pos.below / pos.above, reusable SPAWN_CHECK_POS, zero client imports
        for (String rel : V4_WILDLIFE_ENTITIES) {
            String src = readV2(rel);
            assertFalse(src.contains("new Vec3("), rel + " must not allocate per-tick Vec3 instances");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    rel + " spawn rules must reuse ThreadLocal MutableBlockPos instead of pos.below()/above()");
            assertTrue(src.contains("SPAWN_CHECK_POS"), rel + " must reuse ThreadLocal SPAWN_CHECK_POS");
            assertFalse(src.contains("net.minecraft.client."), rel + " must remain 100% dedicated-server side-safe");
        }

        // 2. All 6 V4 wildlife models: zero allocations in setupAnim
        for (String rel : V4_WILDLIFE_MODELS) {
            String src = readV2(rel);
            int idx = src.indexOf("void setupAnim(");
            assertTrue(idx >= 0, rel + " missing setupAnim");
            String body = extractMethodBodyFromIndex(src, idx);
            assertFalse(FORBIDDEN_MODEL_ANIM_ALLOC.matcher(body).find(),
                    rel + ".setupAnim must have 0 per-frame allocations");
        }

        // 3. All V4 renderers & emissive layers: cached RenderTypes.eyes(...) (0 calls inside renderType())
        for (String rel : V4_WILDLIFE_RENDERERS_AND_LAYERS) {
            String src = readV2(rel);
            int idx = src.indexOf("public RenderType renderType()");
            if (idx >= 0) {
                String body = extractMethodBodyFromIndex(src, idx);
                assertFalse(body.contains("RenderTypes.eyes("),
                        rel + ".renderType() must return a cached RenderType, never allocate RenderTypes.eyes per frame");
            }
        }
    }

    @Test
    void allRelicWeaponsCharmsPedestalsAndUtilityClassesEnforcePerfAndLeakInvariants() throws IOException {
        // 1. BossRelicCharmItem & BossCharmEventsV4
        String charmSrc = readV2("relic/BossRelicCharmItem.java");
        assertTrue(charmSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> FLUID_PROBE_POS"),
                "BossRelicCharmItem must reuse ThreadLocal FLUID_PROBE_POS");
        String fluidCheckBody = extractMethodBody(charmSrc, "private static boolean isWaterOrLatexFluidAt(");
        assertTrue(fluidCheckBody.contains("level.isOutsideBuildHeight(pos)") && fluidCheckBody.contains("!level.isLoaded(pos)"),
                "BossRelicCharmItem.isWaterOrLatexFluidAt must guard build height and chunk load status");
        String invTickBody = extractMethodBody(charmSrc, "public void inventoryTick(");
        assertTrue(invTickBody.contains("BossRelicCharmMath.shouldTickPassive("),
                "BossRelicCharmItem.inventoryTick must throttle via BossRelicCharmMath.shouldTickPassive");

        String charmEventsSrc = readV2("relic/BossCharmEventsV4.java");
        String entityTickBody = extractMethodBody(charmEventsSrc, "private static void onEntityTick(");
        assertTrue(entityTickBody.contains("if (!CuriosCompat.isCuriosLoaded())"),
                "BossCharmEventsV4.onEntityTick must short-circuit immediately when Curios is absent");
        assertFalse(charmEventsSrc.contains("import top.theillusivec4.curios"),
                "BossCharmEventsV4 must not import optional Curios packages directly");
        byte[] charmEventsBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossCharmEventsV4");
        assertFalse(classConstantPoolContains(charmEventsBytes, "top/theillusivec4/curios"),
                "BossCharmEventsV4.class constant pool must contain zero direct Curios references");

        // 2. Boss weapon swarm-safety & zero per-target Vec3 churn
        String fangSrc = readV2("relic/BroodmotherCrystalFangItem.java");
        String slamBody = extractMethodBody(fangSrc, "private static int executeCrystalShatterSlam(");
        assertFalse(slamBody.contains(".subtract(") || slamBody.contains("new Vec3("),
                "BroodmotherCrystalFangItem.executeCrystalShatterSlam must use scalar dx/dz instead of Vec3.subtract");
        assertTrue(slamBody.contains("entity -> isSlamHostileTarget(wielder, entity)"),
                "BroodmotherCrystalFangItem.executeCrystalShatterSlam should filter via getEntitiesOfClass predicate");
        assertTrue(slamBody.contains("if (hitCount <= 6)"),
                "BroodmotherCrystalFangItem.executeCrystalShatterSlam must cap per-victim particle bursts for swarm TPS safety");

        String whipSrc = readV2("relic/SovereignAbyssalWhipItem.java");
        String lashBody = extractMethodBody(whipSrc, "private void performAbyssalLash(");
        assertFalse(lashBody.contains("getBoundingBox().getCenter()"),
                "SovereignAbyssalWhipItem.performAbyssalLash must compute target center via scalar math, not Vec3 allocation");
        assertTrue(lashBody.contains("if (caught < 6)"),
                "SovereignAbyssalWhipItem.performAbyssalLash must cap per-victim impact particle bursts for swarm TPS safety");

        // 3. Whole-scope memory-leak & dedicated-server side-safety scan across all Wave v1.0.61/v1.0.62 files
        List<Path> auditedFiles = collectAuditedWave62Files();
        assertTrue(auditedFiles.size() >= 69,
                "Audit must cover at least all 69 Wave v1.0.61/v1.0.62 files, found: " + auditedFiles.size());

        for (Path file : auditedFiles) {
            String src = Files.readString(file, StandardCharsets.UTF_8);
            String normalized = file.toString().replace('\\', '/');
            assertFalse(STATIC_LEAK_CACHE_PATTERN.matcher(src).find(),
                    "Potential static Entity/Player/Level/Chunk leak cache in " + normalized);
            boolean isClientPackage = normalized.contains("/client/");
            if (!isClientPackage) {
                assertFalse(src.contains("import net.minecraft.client."),
                        "Dedicated-server side-safety violation (client import outside .client package) in " + normalized);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static List<Path> collectAuditedWave62Files() throws IOException {
        List<Path> files = new ArrayList<>();
        for (Path dir : List.of(
                V2_JAVA_ROOT.resolve(Path.of("mob", "v4")),
                V2_JAVA_ROOT.resolve("relic"),
                V2_JAVA_ROOT.resolve("decor"),
                V2_JAVA_ROOT.resolve("utility")
        )) {
            assertTrue(Files.isDirectory(dir), "Missing audited directory: " + dir);
            try (Stream<Path> walk = Files.walk(dir)) {
                walk.filter(Files::isRegularFile)
                        .filter(p -> p.toString().endsWith(".java"))
                        .forEach(files::add);
            }
        }
        Path atmosphereFx = V2_JAVA_ROOT.resolve(Path.of("dim", "client", "LatexDimensionAtmosphereV3Fx.java"));
        assertTrue(Files.isRegularFile(atmosphereFx), "Missing LatexDimensionAtmosphereV3Fx.java");
        files.add(atmosphereFx);
        return files;
    }

    private static Path findModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null) {
            if (Files.isDirectory(cur.resolve(Path.of("src", "main", "java", "com", "latexcraft")))) {
                return cur;
            }
            Path sub = cur.resolve(Path.of("port", "mods-src", "latexcraft"));
            if (Files.isDirectory(sub.resolve(Path.of("src", "main", "java", "com", "latexcraft")))) {
                return sub;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Cannot locate latexcraft module root from " + Path.of("").toAbsolutePath());
    }

    private static String readV2(String relPath) throws IOException {
        Path file = V2_JAVA_ROOT.resolve(relPath);
        assertTrue(Files.isRegularFile(file), "Missing audited Wave v1.0.61/v1.0.62 file: " + file);
        return Files.readString(file, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String source, String signaturePrefix) {
        int start = source.indexOf(signaturePrefix);
        assertTrue(start >= 0, "Could not locate method signature: " + signaturePrefix);
        return extractMethodBodyFromIndex(source, start);
    }

    private static String extractMethodBodyFromIndex(String source, int start) {
        int braceStart = source.indexOf('{', start);
        assertTrue(braceStart >= 0, "Missing opening brace for method at offset " + start);
        int depth = 0;
        boolean inLineComment = false;
        boolean inBlockComment = false;
        boolean inString = false;
        boolean inChar = false;
        for (int i = braceStart; i < source.length(); i++) {
            char c = source.charAt(i);
            char next = (i + 1 < source.length()) ? source.charAt(i + 1) : '\0';
            if (inLineComment) {
                if (c == '\n') {
                    inLineComment = false;
                }
                continue;
            }
            if (inBlockComment) {
                if (c == '*' && next == '/') {
                    inBlockComment = false;
                    i++;
                }
                continue;
            }
            if (inString) {
                if (c == '\\') {
                    i++;
                } else if (c == '"') {
                    inString = false;
                }
                continue;
            }
            if (inChar) {
                if (c == '\\') {
                    i++;
                } else if (c == '\'') {
                    inChar = false;
                }
                continue;
            }
            if (c == '/' && next == '/') {
                inLineComment = true;
                i++;
                continue;
            }
            if (c == '/' && next == '*') {
                inBlockComment = true;
                i++;
                continue;
            }
            if (c == '"') {
                inString = true;
                continue;
            }
            if (c == '\'') {
                inChar = true;
                continue;
            }
            if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) {
                    return source.substring(braceStart, i + 1);
                }
            }
        }
        throw new IllegalStateException("Unbalanced braces starting at offset " + start);
    }

    private static byte[] loadClassBytesByName(String binaryName) throws IOException {
        String resourcePath = binaryName.replace('.', '/') + ".class";
        try (InputStream in = Wave62PerfAndSafetyAuditTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Unable to read compiled bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    private static List<String> findAllocationOpcodesOutsideClinit(byte[] classBytes) throws IOException {
        return scanClassMethodsForAllocations(classBytes, null);
    }

    private static List<String> findAllocationOpcodesInMethods(byte[] classBytes, Set<String> targetMethodNames)
            throws IOException {
        return scanClassMethodsForAllocations(classBytes, targetMethodNames);
    }

    private static boolean classConstantPoolContains(byte[] classBytes, String needle) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> {
                        if (in.readUTF().contains(needle)) {
                            return true;
                        }
                    }
                    case 3, 4 -> in.skipBytes(4);
                    case 5, 6 -> {
                        in.skipBytes(8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> in.skipBytes(2);
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4);
                    case 15 -> in.skipBytes(3);
                    default -> fail("Unsupported constant pool tag " + tag);
                }
            }
        }
        return false;
    }

    /**
     * Parses JVMS classfile methods and scans selected {@code Code} attributes for heap allocation
     * opcodes ({@code new}, {@code newarray}, {@code anewarray}, {@code multianewarray}).
     */
    private static List<String> scanClassMethodsForAllocations(byte[] classBytes, Set<String> targetMethodNames)
            throws IOException {
        List<String> hits = new ArrayList<>();
        int matchedTargets = 0;
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();
            String[] utf8 = new String[cpCount];
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF();
                    case 3, 4 -> in.skipBytes(4);
                    case 5, 6 -> {
                        in.skipBytes(8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> in.skipBytes(2);
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4);
                    case 15 -> in.skipBytes(3);
                    default -> fail("Unsupported constant pool tag " + tag);
                }
            }
            in.readUnsignedShort(); // access_flags
            in.readUnsignedShort(); // this_class
            in.readUnsignedShort(); // super_class
            int ifCount = in.readUnsignedShort();
            in.skipBytes(ifCount * 2);

            int fieldCount = in.readUnsignedShort();
            for (int f = 0; f < fieldCount; f++) {
                in.skipBytes(6);
                int attrCount = in.readUnsignedShort();
                for (int a = 0; a < attrCount; a++) {
                    in.readUnsignedShort();
                    int len = in.readInt();
                    in.skipBytes(len);
                }
            }

            int methodCount = in.readUnsignedShort();
            for (int m = 0; m < methodCount; m++) {
                in.readUnsignedShort(); // access_flags
                String methodName = utf8[in.readUnsignedShort()];
                String methodDesc = utf8[in.readUnsignedShort()];
                int attrCount = in.readUnsignedShort();
                boolean shouldScan = targetMethodNames == null
                        ? (!"<clinit>".equals(methodName) && !"<init>".equals(methodName))
                        : targetMethodNames.contains(methodName);
                if (targetMethodNames != null && shouldScan) {
                    matchedTargets++;
                }
                for (int a = 0; a < attrCount; a++) {
                    String attrName = utf8[in.readUnsignedShort()];
                    int attrLen = in.readInt();
                    if ("Code".equals(attrName) && shouldScan) {
                        byte[] attrData = in.readNBytes(attrLen);
                        scanCodeForAllocations(methodName + methodDesc, attrData, hits);
                    } else {
                        in.skipBytes(attrLen);
                    }
                }
            }
        }
        if (targetMethodNames != null) {
            assertTrue(matchedTargets >= targetMethodNames.size(),
                    "Expected to find all target methods " + targetMethodNames + ", matched=" + matchedTargets);
        }
        return hits;
    }

    private static void scanCodeForAllocations(String methodSig, byte[] codeAttr, List<String> hits) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(codeAttr))) {
            in.readUnsignedShort(); // max_stack
            in.readUnsignedShort(); // max_locals
            int codeLen = in.readInt();
            byte[] code = in.readNBytes(codeLen);

            int pc = 0;
            while (pc < code.length) {
                int op = code[pc] & 0xFF;
                switch (op) {
                    case 0xBB -> { // new
                        hits.add(methodSig + "@pc=" + pc + ":new");
                        pc += 3;
                    }
                    case 0xBC -> { // newarray
                        hits.add(methodSig + "@pc=" + pc + ":newarray");
                        pc += 2;
                    }
                    case 0xBD -> { // anewarray
                        hits.add(methodSig + "@pc=" + pc + ":anewarray");
                        pc += 3;
                    }
                    case 0xC5 -> { // multianewarray
                        hits.add(methodSig + "@pc=" + pc + ":multianewarray");
                        pc += 4;
                    }
                    case 0xAA -> { // tableswitch
                        int pad = (4 - ((pc + 1) & 3)) & 3;
                        int base = pc + 1 + pad;
                        int low = readIntBE(code, base + 4);
                        int high = readIntBE(code, base + 8);
                        pc = base + 12 + (high - low + 1) * 4;
                    }
                    case 0xAB -> { // lookupswitch
                        int pad = (4 - ((pc + 1) & 3)) & 3;
                        int base = pc + 1 + pad;
                        int npairs = readIntBE(code, base + 4);
                        pc = base + 8 + npairs * 8;
                    }
                    case 0xC4 -> { // wide
                        int wideOp = code[pc + 1] & 0xFF;
                        pc += (wideOp == 0x84) ? 6 : 4;
                    }
                    default -> pc += opcodeLength(op);
                }
            }
        }
    }

    private static int readIntBE(byte[] arr, int off) {
        return ((arr[off] & 0xFF) << 24)
                | ((arr[off + 1] & 0xFF) << 16)
                | ((arr[off + 2] & 0xFF) << 8)
                | (arr[off + 3] & 0xFF);
    }

    private static int opcodeLength(int op) {
        return switch (op) {
            case 0x10, 0x12, 0x15, 0x16, 0x17, 0x18, 0x19,
                 0x36, 0x37, 0x38, 0x39, 0x3A, 0xA9 -> 2;
            case 0x11, 0x13, 0x14, 0x84,
                 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E, 0x9F, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8,
                 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8,
                 0xC0, 0xC1, 0xC6, 0xC7 -> 3;
            case 0xB9, 0xBA, 0xC8, 0xC9 -> 5;
            default -> 1;
        };
    }
}
