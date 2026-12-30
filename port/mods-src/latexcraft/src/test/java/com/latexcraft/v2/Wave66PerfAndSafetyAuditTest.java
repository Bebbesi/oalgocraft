package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.relic.PantheonV8Math;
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
import org.junit.jupiter.api.Test;

/**
 * Wave v1.0.67 Zero-GC, Thread-Safety, Chunk/Height/Border Guard, Boss-Bar Lifecycle,
 * Mount-Physics &amp; Dedicated-Server Isolation Regression Audit across ALL 57 Wave v1.0.66
 * (V8 — "The Grand Sovereign Apotheosis") Java classes:
 * <ul>
 *   <li>{@code com.latexcraft.v2.mob.v8.*} (Boss 9 Archon, Boss 10 Hydra Queen, 2 Rideable Mounts, 4 V8 creatures, 8 models, 8 emissive layers, registrars)</li>
 *   <li>{@code com.latexcraft.v2.relic.*V8*} (Boss 9/10 weapons, charms &amp; events, trophies, pedestals, catalysts, 2 music discs)</li>
 *   <li>{@code com.latexcraft.v2.decor.*V8*} ({@code ModDecorV8}, {@code DecorV8Block})</li>
 *   <li>{@code com.latexcraft.v2.nature.ModNatureV8}</li>
 * </ul>
 */
final class Wave66PerfAndSafetyAuditTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path V2_JAVA_ROOT =
            MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2"));

    private static final List<String> V8_BOSS_ENTITIES = List.of(
            "mob/v8/boss/ObsidianEclipseArchonEntity.java",
            "mob/v8/boss/VelvetAbyssHydraQueenEntity.java"
    );

    private static final List<String> V8_NATURAL_SPAWN_ENTITIES = List.of(
            "mob/v8/mount/ObsidianVelvetSteedEntity.java",
            "mob/v8/mount/AbyssalMantaMountEntity.java",
            "mob/v8/pack/AmethystCrystalFoxEntity.java",
            "mob/v8/pack/CrimsonCavernSerpentEntity.java",
            "mob/v8/pack/ObsidianLanternOwlEntity.java",
            "mob/v8/pack/PearlescentJellyLeviathanEntity.java"
    );

    private static final List<String> V8_MODELS = List.of(
            "mob/v8/boss/client/ObsidianEclipseArchonModel.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenModel.java",
            "mob/v8/mount/client/ObsidianVelvetSteedModel.java",
            "mob/v8/mount/client/AbyssalMantaMountModel.java",
            "mob/v8/pack/client/AmethystCrystalFoxModel.java",
            "mob/v8/pack/client/CrimsonCavernSerpentModel.java",
            "mob/v8/pack/client/ObsidianLanternOwlModel.java",
            "mob/v8/pack/client/PearlescentJellyLeviathanModel.java"
    );

    private static final List<String> V8_RENDERERS_AND_LAYERS = List.of(
            "mob/v8/boss/client/ObsidianEclipseArchonEmissiveLayer.java",
            "mob/v8/boss/client/ObsidianEclipseArchonRenderer.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenEmissiveLayer.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenRenderer.java",
            "mob/v8/mount/client/ObsidianVelvetSteedRenderer.java",
            "mob/v8/mount/client/AbyssalMantaMountRenderer.java",
            "mob/v8/pack/client/AmethystCrystalFoxRenderer.java",
            "mob/v8/pack/client/CrimsonCavernSerpentRenderer.java",
            "mob/v8/pack/client/ObsidianLanternOwlRenderer.java",
            "mob/v8/pack/client/PearlescentJellyLeviathanRenderer.java"
    );

    private static final List<String> V8_EMISSIVE_LAYER_BINARY_NAMES = List.of(
            "com.latexcraft.v2.mob.v8.boss.client.ObsidianEclipseArchonEmissiveLayer",
            "com.latexcraft.v2.mob.v8.boss.client.VelvetAbyssHydraQueenEmissiveLayer",
            "com.latexcraft.v2.mob.v8.mount.client.ObsidianVelvetSteedRenderer$SteedEmissiveLayer",
            "com.latexcraft.v2.mob.v8.mount.client.AbyssalMantaMountRenderer$MantaMountEmissiveLayer",
            "com.latexcraft.v2.mob.v8.pack.client.AmethystCrystalFoxRenderer$FoxEmissiveLayer",
            "com.latexcraft.v2.mob.v8.pack.client.CrimsonCavernSerpentRenderer$SerpentEmissiveLayer",
            "com.latexcraft.v2.mob.v8.pack.client.ObsidianLanternOwlRenderer$OwlEmissiveLayer",
            "com.latexcraft.v2.mob.v8.pack.client.PearlescentJellyLeviathanRenderer$MedusaEmissiveLayer"
    );

    private static final List<String> V8_VOLATILE_REGISTRARS = List.of(
            "decor/ModDecorV8.java",
            "mob/v8/mount/ModMountsV8.java",
            "mob/v8/pack/ModMobsV8Pack.java",
            "nature/ModNatureV8.java",
            "relic/ModMusicDiscsV8.java",
            "relic/ModRelicPantheonV8.java"
    );

    private static final List<String> AUDITED_WAVE66_RELS = List.of(
            "decor/DecorV8Block.java",
            "decor/ModDecorV8.java",
            "mob/v8/ModEntitiesV8.java",
            "mob/v8/boss/ObsidianEclipseArchonEntity.java",
            "mob/v8/boss/ObsidianEclipseArchonMath.java",
            "mob/v8/boss/VelvetAbyssHydraQueenEntity.java",
            "mob/v8/boss/VelvetAbyssHydraQueenMath.java",
            "mob/v8/boss/client/ObsidianEclipseArchonEmissiveLayer.java",
            "mob/v8/boss/client/ObsidianEclipseArchonModel.java",
            "mob/v8/boss/client/ObsidianEclipseArchonRenderState.java",
            "mob/v8/boss/client/ObsidianEclipseArchonRenderer.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenEmissiveLayer.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenModel.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenRenderState.java",
            "mob/v8/boss/client/VelvetAbyssHydraQueenRenderer.java",
            "mob/v8/client/ModEntityRenderersV8.java",
            "mob/v8/mount/AbyssalMantaMountEntity.java",
            "mob/v8/mount/ModMountsV8.java",
            "mob/v8/mount/MountPhysicsV8Math.java",
            "mob/v8/mount/MountSummonItem.java",
            "mob/v8/mount/ObsidianVelvetSteedEntity.java",
            "mob/v8/mount/client/AbyssalMantaMountModel.java",
            "mob/v8/mount/client/AbyssalMantaMountRenderState.java",
            "mob/v8/mount/client/AbyssalMantaMountRenderer.java",
            "mob/v8/mount/client/ModMountsV8Client.java",
            "mob/v8/mount/client/ObsidianVelvetSteedModel.java",
            "mob/v8/mount/client/ObsidianVelvetSteedRenderState.java",
            "mob/v8/mount/client/ObsidianVelvetSteedRenderer.java",
            "mob/v8/pack/AmethystCrystalFoxEntity.java",
            "mob/v8/pack/CrimsonCavernSerpentEntity.java",
            "mob/v8/pack/ModMobsV8Pack.java",
            "mob/v8/pack/ObsidianLanternOwlEntity.java",
            "mob/v8/pack/PearlescentJellyLeviathanEntity.java",
            "mob/v8/pack/client/AmethystCrystalFoxModel.java",
            "mob/v8/pack/client/AmethystCrystalFoxRenderState.java",
            "mob/v8/pack/client/AmethystCrystalFoxRenderer.java",
            "mob/v8/pack/client/CrimsonCavernSerpentModel.java",
            "mob/v8/pack/client/CrimsonCavernSerpentRenderState.java",
            "mob/v8/pack/client/CrimsonCavernSerpentRenderer.java",
            "mob/v8/pack/client/ModMobsV8PackClient.java",
            "mob/v8/pack/client/ObsidianLanternOwlModel.java",
            "mob/v8/pack/client/ObsidianLanternOwlRenderState.java",
            "mob/v8/pack/client/ObsidianLanternOwlRenderer.java",
            "mob/v8/pack/client/PearlescentJellyLeviathanModel.java",
            "mob/v8/pack/client/PearlescentJellyLeviathanRenderState.java",
            "mob/v8/pack/client/PearlescentJellyLeviathanRenderer.java",
            "nature/ModNatureV8.java",
            "relic/ArchonEclipseScytheItem.java",
            "relic/BossCharmEventsV8.java",
            "relic/BossRelicCharmV8Item.java",
            "relic/BossRelicCharmV8Type.java",
            "relic/HydraVelvetGlaiveItem.java",
            "relic/ModMusicDiscsV8.java",
            "relic/ModRelicPantheonV8.java",
            "relic/PantheonV8Math.java",
            "relic/RelicPedestalV8Block.java",
            "relic/RelicPedestalV8BlockItem.java"
    );

    private static final Pattern FORBIDDEN_MODEL_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final Pattern STATIC_LEAK_CACHE_PATTERN = Pattern.compile(
            "static\\s+(?:final\\s+)?(?:Map|HashMap|ConcurrentHashMap|WeakHashMap|Set|HashSet|List|ArrayList|Deque|Queue)\\s*<[^>]*(?:Entity|Player|Level|Chunk)[^>]*>\\s+[A-Za-z_][A-Za-z0-9_]*\\s*[=;]"
    );

    @Test
    void bothV8BossesEnforceZeroGcBossBarCleanupChunkBorderSafetyAndZeroWildSpawns() throws IOException {
        assertEquals(2, V8_BOSS_ENTITIES.size());

        for (String rel : V8_BOSS_ENTITIES) {
            String src = readV2(rel);

            // 1. Ghost-free boss-bar lifecycle & disconnect eviction
            assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"), rel + " missing startSeenByPlayer");
            assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"), rel + " missing stopSeenByPlayer");
            assertTrue(src.contains("public void remove(Entity.RemovalReason"), rel + " missing remove(RemovalReason)");
            assertTrue(src.contains("public void die(DamageSource"), rel + " missing die(DamageSource)");

            String clearBarBody = extractMethodBody(src, "private void clearBossBar(");
            assertTrue(clearBarBody.contains("removeAllPlayers()"), rel + " clearBossBar must call removeAllPlayers()");
            assertTrue(clearBarBody.contains("setVisible(false)"), rel + " clearBossBar must hide boss bar");
            assertTrue(clearBarBody.contains("stalePlayersScratch.clear()"),
                    rel + " clearBossBar must clear stalePlayersScratch");

            assertTrue(extractMethodBody(src, "public void die(DamageSource").contains("clearBossBar()"),
                    rel + " die() must clearBossBar()");
            assertTrue(extractMethodBody(src, "public void remove(Entity.RemovalReason").contains("clearBossBar()"),
                    rel + " remove() must clearBossBar()");

            String pruneBody = extractMethodBody(src, "private void pruneStaleBossBarPlayers(");
            assertFalse(pruneBody.contains("new ArrayList"),
                    rel + " pruneStaleBossBarPlayers must reuse stalePlayersScratch");
            assertTrue(pruneBody.contains("player.hasDisconnected()"),
                    rel + " pruneStaleBossBarPlayers must evict disconnected players");
            assertTrue(pruneBody.contains("stalePlayersScratch.clear()"),
                    rel + " pruneStaleBossBarPlayers must clear scratch list after removal");

            // 2. Zero hot-path Vec3 churn, cached predicate & death particle guard
            assertFalse(src.contains("new Vec3("), rel + " must avoid Vec3 allocations");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertTrue(src.contains("validTargetPredicate"), rel + " must reuse cached validTargetPredicate");
            assertTrue(extractMethodBody(src, "public void die(DamageSource").contains("hasNearbyAlivePlayer("),
                    rel + ".die must guard death burst particles with hasNearbyAlivePlayer");
        }

        // Boss 9: ObsidianEclipseArchon meteor strike chunk, world-bounds, world-border & loaded guards
        String archonMeteor = extractMethodBody(
                readV2("mob/v8/boss/ObsidianEclipseArchonEntity.java"),
                "private void dropTwilightMeteorStrike("
        );
        assertTrue(archonMeteor.contains("serverLevel.hasChunk(")
                        && archonMeteor.contains("serverLevel.isInWorldBounds(this.scratchMeteorPos)")
                        && archonMeteor.contains("serverLevel.getWorldBorder().isWithinBounds(this.scratchMeteorPos)")
                        && archonMeteor.contains("serverLevel.isLoaded(this.scratchMeteorPos)"),
                "ObsidianEclipseArchonEntity.dropTwilightMeteorStrike must guard chunk, bounds, border, and loaded status");

        // Boss 10: VelvetAbyssHydraQueen liquid probe shallow-dimension, height & loaded guards
        String hydraLiquid = extractMethodBody(
                readV2("mob/v8/boss/VelvetAbyssHydraQueenEntity.java"),
                "public boolean isInAnyLiquid("
        );
        assertTrue(hydraLiquid.contains("minY <= maxY")
                        && hydraLiquid.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && hydraLiquid.contains("!lvl.isLoaded(this.probePos)"),
                "VelvetAbyssHydraQueenEntity.isInAnyLiquid must guard build height and chunk load status");

        // Zero wild spawn placements for Boss 9 & Boss 10 in ModEntitiesV8
        String placementsBody = extractMethodBody(
                readV2("mob/v8/ModEntitiesV8.java"),
                "public static void registerSpawnPlacements("
        );
        assertFalse(placementsBody.contains("OBSIDIAN_ECLIPSE_ARCHON"),
                "Boss 9 must have ZERO wild spawn placements");
        assertFalse(placementsBody.contains("VELVET_ABYSS_HYDRA_QUEEN"),
                "Boss 10 must have ZERO wild spawn placements");
    }

    @Test
    void bothV8MountsAndFourV8CreaturesEnforceSpawnBorderGuardsZeroGcPhysicsAndSafePatrol() throws IOException {
        assertEquals(6, V8_NATURAL_SPAWN_ENTITIES.size());

        // 1. Zero hot-path Vec3 & BlockPos churn across all 6 naturally spawning V8 entities
        for (String rel : V8_NATURAL_SPAWN_ENTITIES) {
            String src = readV2(rel);
            assertFalse(src.contains("new Vec3("), rel + " must not allocate per-tick Vec3");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    rel + " spawn rules must reuse ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("SPAWN_CHECK_POS"), rel + " missing ThreadLocal SPAWN_CHECK_POS");
        }

        // 2. All 6 spawn rules guard null, build height, WorldBorder, hasChunk & offset probe build height
        for (String[] pair : List.of(
                new String[]{"mob/v8/mount/ObsidianVelvetSteedEntity.java", "public static boolean checkSteedSpawnRules(", "checkPos"},
                new String[]{"mob/v8/mount/AbyssalMantaMountEntity.java", "public static boolean checkMantaMountSpawnRules(", "checkPos"},
                new String[]{"mob/v8/pack/AmethystCrystalFoxEntity.java", "public static boolean checkFoxSpawnRules(", "below"},
                new String[]{"mob/v8/pack/CrimsonCavernSerpentEntity.java", "public static boolean checkCavernSerpentSpawnRules(", "below"},
                new String[]{"mob/v8/pack/ObsidianLanternOwlEntity.java", "public static boolean checkOwlSpawnRules(", "above"},
                new String[]{"mob/v8/pack/PearlescentJellyLeviathanEntity.java", "public static boolean checkMedusaSpawnRules(", "below"}
        )) {
            String spawnBody = extractMethodBody(readV2(pair[0]), pair[1]);
            assertTrue(spawnBody.contains("pos == null")
                            && spawnBody.contains("level.isOutsideBuildHeight(pos)")
                            && spawnBody.contains("level.getWorldBorder().isWithinBounds(pos)")
                            && spawnBody.contains("level.hasChunk(")
                            && spawnBody.contains("level.isOutsideBuildHeight(" + pair[2] + ")"),
                    pair[0] + " spawn rule must guard null, height, WorldBorder, chunk load, and offset probe height");
        }

        // 3. Flying / swimming V8 patrol entities survive shrunken WorldBorder & shallow dimensions
        for (String patrolRel : List.of(
                "mob/v8/mount/AbyssalMantaMountEntity.java",
                "mob/v8/pack/ObsidianLanternOwlEntity.java",
                "mob/v8/pack/PearlescentJellyLeviathanEntity.java"
        )) {
            String src = readV2(patrolRel);
            String clampX = extractMethodBody(src, "private static double clampToBorderX(");
            String clampZ = extractMethodBody(src, "private static double clampToBorderZ(");
            assertTrue(clampX.contains("minX <= maxX") && clampX.contains("border.getCenterX()"),
                    patrolRel + ".clampToBorderX must survive shrunken WorldBorder");
            assertTrue(clampZ.contains("minZ <= maxZ") && clampZ.contains("border.getCenterZ()"),
                    patrolRel + ".clampToBorderZ must survive shrunken WorldBorder");
        }

        // Manta surface probe + Owl ground probe + Medusa liquid probe all guard height & loaded chunks
        String mantaSurface = extractMethodBody(
                readV2("mob/v8/mount/AbyssalMantaMountEntity.java"),
                "private double probeSurfaceY("
        );
        assertTrue(mantaSurface.contains("minY + 1 > maxY")
                        && mantaSurface.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && mantaSurface.contains("!lvl.isLoaded(this.probePos)"),
                "AbyssalMantaMountEntity.probeSurfaceY must guard shallow dimensions, height, and loaded chunks");

        String owlGround = extractMethodBody(
                readV2("mob/v8/pack/ObsidianLanternOwlEntity.java"),
                "private double sampleGroundY("
        );
        assertTrue(owlGround.contains("minY > maxY")
                        && owlGround.contains("lvl.isOutsideBuildHeight(this.groundProbePos)")
                        && owlGround.contains("!lvl.isLoaded(this.groundProbePos)"),
                "ObsidianLanternOwlEntity.sampleGroundY must guard shallow dimensions, height, and loaded chunks");

        String medusaLiquid = extractMethodBody(
                readV2("mob/v8/pack/PearlescentJellyLeviathanEntity.java"),
                "public boolean isInAnyLiquid("
        );
        assertTrue(medusaLiquid.contains("minY <= maxY")
                        && medusaLiquid.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && medusaLiquid.contains("!lvl.isLoaded(this.probePos)"),
                "PearlescentJellyLeviathanEntity.isInAnyLiquid must guard shallow dimensions, height, and loaded chunks");

        // 4. Mount dismount & MountSummonItem world-border + loaded-chunk safety
        for (String mountRel : List.of(
                "mob/v8/mount/ObsidianVelvetSteedEntity.java",
                "mob/v8/mount/AbyssalMantaMountEntity.java"
        )) {
            String dismount = extractMethodBody(readV2(mountRel), "public Vec3 getDismountLocationForPassenger(");
            assertTrue(dismount.contains("lvl.isOutsideBuildHeight(this.dismountPos)")
                            && dismount.contains("!lvl.getWorldBorder().isWithinBounds(this.dismountPos)")
                            && dismount.contains("!lvl.isLoaded(this.dismountPos)"),
                    mountRel + " dismount must guard height, WorldBorder, and loaded chunk");
        }
        String summonSrc = readV2("mob/v8/mount/MountSummonItem.java");
        String summonUse = extractMethodBody(summonSrc, "public InteractionResult use(");
        assertTrue(summonUse.contains("minBorderX <= maxBorderX") && summonUse.contains("border.getCenterX()"),
                "MountSummonItem.use must survive shrunken WorldBorder");
        String summonY = extractMethodBody(summonSrc, "private double resolveSafeSummonY(");
        assertTrue(summonY.contains("!level.isLoaded(probe)") && summonY.contains("level.isLoaded(probe)"),
                "MountSummonItem.resolveSafeSummonY must guard chunk load status on both feet and head probes");

        // 5. JVMS bytecode scan proving 0 allocation opcodes in MountPhysicsV8Math ridden LUT resolvers
        byte[] physicsBytes = loadClassBytesByName("com.latexcraft.v2.mob.v8.mount.MountPhysicsV8Math");
        List<String> physicsAllocs = findAllocationOpcodesInMethods(
                physicsBytes,
                Set.of(
                        "resolveSteedRiddenInput",
                        "resolveMantaAquaticInput",
                        "resolveMantaGlideInput",
                        "resolveMantaGroundInput"
                )
        );
        assertTrue(physicsAllocs.isEmpty(),
                "MountPhysicsV8Math ridden input resolvers must have 0 JVMS allocation opcodes, found: " + physicsAllocs);
    }

    @Test
    void allEightV8ModelsAndEmissiveRenderersAreZeroAllocInBytecodeAndCacheRenderTypes() throws IOException {
        assertEquals(8, V8_MODELS.size());
        assertEquals(10, V8_RENDERERS_AND_LAYERS.size());
        assertEquals(8, V8_EMISSIVE_LAYER_BINARY_NAMES.size());

        // 1. Source + JVMS bytecode scan: 0 allocation opcodes in setupAnim for all 8 V8 models
        for (String rel : V8_MODELS) {
            String src = readV2(rel);
            int idx = src.indexOf("void setupAnim(");
            assertTrue(idx >= 0, rel + " missing setupAnim");
            String body = extractMethodBodyFromIndex(src, idx);
            assertFalse(FORBIDDEN_MODEL_ANIM_ALLOC.matcher(body).find(),
                    rel + ".setupAnim must have 0 source-level allocations");

            String binaryName = "com.latexcraft.v2." + rel.substring(0, rel.length() - 5).replace('/', '.');
            byte[] bytes = loadClassBytesByName(binaryName);
            List<String> allocs = findAllocationOpcodesInMethods(bytes, Set.of("setupAnim"));
            assertTrue(allocs.isEmpty(),
                    binaryName + ".setupAnim must have 0 JVMS allocation opcodes, found: " + allocs);
        }

        // 2. Source + JVMS bytecode scan: constructor-cached RenderTypes.eyes & 0 allocs in renderType()
        for (String rel : V8_RENDERERS_AND_LAYERS) {
            String src = readV2(rel);
            int idx = src.indexOf("public RenderType renderType()");
            if (idx >= 0) {
                String body = extractMethodBodyFromIndex(src, idx);
                assertFalse(body.contains("RenderTypes.eyes("),
                        rel + ".renderType() must return cached RenderType, not call RenderTypes.eyes per frame");
            }
        }
        for (String layerBinaryName : V8_EMISSIVE_LAYER_BINARY_NAMES) {
            byte[] bytes = loadClassBytesByName(layerBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(bytes, Set.of("renderType"));
            assertTrue(allocs.isEmpty(),
                    layerBinaryName + ".renderType() must have 0 JVMS allocation opcodes, found: " + allocs);
        }
    }

    @Test
    void v8RelicsCharmsWeaponsDecorPedestalsAndRegistrarsEnforceZeroGcCuriosIsolationAndGuards() throws IOException {
        // 1. Thread-safe volatile publication across all 6 V8 registrars + AtomicBoolean guards
        assertEquals(6, V8_VOLATILE_REGISTRARS.size());
        for (String rel : V8_VOLATILE_REGISTRARS) {
            String src = readV2(rel);
            assertTrue(src.contains("private static volatile "),
                    rel + " must publish cached registered holder bundle via private static volatile");
        }
        assertTrue(readV2("mob/v8/client/ModEntityRenderersV8.java").contains("AtomicBoolean REGISTERED"),
                "ModEntityRenderersV8 must guard idempotent client registration via AtomicBoolean");
        assertTrue(readV2("relic/BossCharmEventsV8.java").contains("AtomicBoolean REGISTERED"),
                "BossCharmEventsV8 must guard idempotent event registration via AtomicBoolean");

        // 2. DecorV8Block & RelicPedestalV8Block zero-alloc animateTick + ottoman seat lifecycle
        for (String blockBinaryName : List.of(
                "com.latexcraft.v2.decor.DecorV8Block",
                "com.latexcraft.v2.relic.RelicPedestalV8Block"
        )) {
            byte[] blockBytes = loadClassBytesByName(blockBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(blockBytes, Set.of("animateTick"));
            assertTrue(allocs.isEmpty(),
                    blockBinaryName + ".animateTick must have 0 JVMS allocation opcodes, found: " + allocs);
        }
        for (String enumBinaryName : List.of(
                "com.latexcraft.v2.decor.DecorV8Block$PipeOrganChord",
                "com.latexcraft.v2.decor.DecorV8Block$GlobeAlignment",
                "com.latexcraft.v2.decor.DecorV8Block$SpecimenPreset",
                "com.latexcraft.v2.decor.DecorV8Block$ConsoleChannel"
        )) {
            byte[] enumBytes = loadClassBytesByName(enumBinaryName);
            assertTrue(findAllocationOpcodesInMethods(enumBytes, Set.of("byMode")).isEmpty(),
                    enumBinaryName + ".byMode must have 0 JVMS allocation opcodes");
        }

        String decorV8Src = readV2("decor/DecorV8Block.java");
        assertTrue(extractMethodBody(decorV8Src, "public BlockState playerWillDestroy(")
                        .contains("DecorSeatEntity.releaseSeatsAt("),
                "DecorV8Block.playerWillDestroy must release ottoman seats");
        assertTrue(extractMethodBody(decorV8Src, "protected void affectNeighborsAfterRemoval(")
                        .contains("DecorSeatEntity.releaseSeatsAt("),
                "DecorV8Block.affectNeighborsAfterRemoval must release ottoman seats");
        String seatAnchor = extractMethodBody(readV2("decor/DecorSeatEntity.java"), "private boolean isAnchorIntact(");
        assertTrue(seatAnchor.contains("instanceof DecorV8Block") && seatAnchor.contains("isSittable()"),
                "DecorSeatEntity.isAnchorIntact must recognize sittable DecorV8Block (velvet_cushion_ottoman)");

        String pedestalUnmount = extractMethodBody(
                readV2("relic/RelicPedestalV8Block.java"),
                "protected InteractionResult useWithoutItem("
        );
        assertTrue(pedestalUnmount.contains("level.isOutsideBuildHeight(pos)")
                        && pedestalUnmount.contains("!level.getWorldBorder().isWithinBounds(pos)")
                        && pedestalUnmount.contains("!level.isLoaded(pos)"),
                "RelicPedestalV8Block.useWithoutItem must guard build height, WorldBorder, and loaded chunk");

        // 3. Boss 9/10 Signature Weapons: ThreadLocal probes, height/border/loaded guards & particle guards
        String scytheSrc = readV2("relic/ArchonEclipseScytheItem.java");
        assertTrue(scytheSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> PROBE_POS"),
                "ArchonEclipseScytheItem must reuse ThreadLocal PROBE_POS");
        String scytheStep = extractMethodBody(scytheSrc, "private static double findSafeShadowStepDistance(");
        assertTrue(scytheStep.contains("getWorldBorder().isWithinBounds(")
                        && scytheStep.contains("level.isOutsideBuildHeight(cursor)")
                        && scytheStep.contains("!level.isLoaded(cursor)"),
                "ArchonEclipseScytheItem.findSafeShadowStepDistance must guard border, height, and loaded chunk");
        assertTrue(scytheSrc.contains("hasNearbyAlivePlayer("),
                "ArchonEclipseScytheItem must guard slash crescent particles with hasNearbyAlivePlayer");

        String glaiveSrc = readV2("relic/HydraVelvetGlaiveItem.java");
        assertTrue(glaiveSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> RAY_PROBE_POS"),
                "HydraVelvetGlaiveItem must reuse ThreadLocal RAY_PROBE_POS");
        String glaiveRay = extractMethodBody(glaiveSrc, "private static double traceSolidTendrilLength(");
        assertTrue(glaiveRay.contains("level.isOutsideBuildHeight(cursor)") && glaiveRay.contains("!level.isLoaded(cursor)"),
                "HydraVelvetGlaiveItem.traceSolidTendrilLength must guard build height and loaded chunk");
        assertTrue(glaiveSrc.contains("hasNearbyAlivePlayer("),
                "HydraVelvetGlaiveItem must guard tri-tendril whip particles with hasNearbyAlivePlayer");

        // 4. BossCharmEventsV8 & BossRelicCharmV8Item: 0 Curios bytecode refs, zero-alloc hot methods & throttles
        byte[] charmEventsBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossCharmEventsV8");
        assertFalse(classConstantPoolContains(charmEventsBytes, "top/theillusivec4/curios"),
                "BossCharmEventsV8.class constant pool must contain 0 direct Curios references");
        assertTrue(findAllocationOpcodesInMethods(charmEventsBytes, Set.of("hasActiveCharm", "onEntityTick")).isEmpty(),
                "BossCharmEventsV8.hasActiveCharm/onEntityTick must have 0 JVMS allocation opcodes");

        byte[] charmItemBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossRelicCharmV8Item");
        assertFalse(classConstantPoolContains(charmItemBytes, "top/theillusivec4/curios"),
                "BossRelicCharmV8Item.class constant pool must contain 0 direct Curios references");
        assertTrue(findAllocationOpcodesInMethods(charmItemBytes, Set.of("inventoryTick")).isEmpty(),
                "BossRelicCharmV8Item.inventoryTick must have 0 JVMS allocation opcodes");

        int passiveTicks = 0;
        int glidePolls = 0;
        for (int t = 0; t < 2_000; t++) {
            if (PantheonV8Math.shouldTickPassive(t, 42)) {
                passiveTicks++;
            }
            if (PantheonV8Math.shouldPollGlide(t, 42)) {
                glidePolls++;
            }
        }
        assertEquals(100, passiveTicks, "20-tick V8 charm throttle must fire exactly 100 times in 2,000 ticks");
        assertEquals(500, glidePolls, "4-tick Archon glide poll must fire exactly 500 times in 2,000 ticks");

        // 5. Boss 9/10 trophy fanfare reuses lazy TrophyV8Particles cache
        String trophyV8Fanfare = extractMethodBody(
                readV2("relic/ModRelicPantheonV8.java"),
                "private static void spawnFanfareHalo("
        );
        assertFalse(trophyV8Fanfare.contains("new DustParticleOptions("),
                "BossTrophyV8Item.spawnFanfareHalo must reuse lazy TrophyV8Particles cache");
        assertTrue(trophyV8Fanfare.contains("hasNearbyAlivePlayer("),
                "BossTrophyV8Item.spawnFanfareHalo must guard particles with hasNearbyAlivePlayer");
    }

    @Test
    void all57Wave66ClassesEnforceDedicatedServerSideSafetyZeroStaticLeakCachesAndJava25Compat() throws IOException {
        assertEquals(57, AUDITED_WAVE66_RELS.size(), "Canonical Wave v1.0.66 audit scope must cover all 57 classes");

        // Dynamic walk under mob/v8 so any future V8 additions remain covered
        List<Path> mobV8Files = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(V2_JAVA_ROOT.resolve(Path.of("mob", "v8")))) {
            walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .forEach(mobV8Files::add);
        }
        assertTrue(mobV8Files.size() >= 44, "Expected >=44 Java classes under mob/v8, found " + mobV8Files.size());

        for (String rel : AUDITED_WAVE66_RELS) {
            Path file = V2_JAVA_ROOT.resolve(rel);
            assertTrue(Files.isRegularFile(file), "Missing Wave v1.0.66 audited file: " + rel);
            String src = Files.readString(file, StandardCharsets.UTF_8);

            // 1. Zero static mutable Entity/Player/Level/Chunk field caches
            assertFalse(STATIC_LEAK_CACHE_PATTERN.matcher(src).find(),
                    "Potential static Entity/Player/Level/Chunk leak cache in " + rel);

            // 2. Compiled classfile major <= 69 (Java 25 LTS) & strict .client isolation
            String binaryName = "com.latexcraft.v2." + rel.substring(0, rel.length() - 5).replace('/', '.');
            byte[] classBytes = loadClassBytesByName(binaryName);
            int major = readClassMajorVersion(classBytes);
            assertTrue(major > 0 && major <= 69,
                    binaryName + " compiled major version " + major + " exceeds Java 25 LTS (69)");

            boolean isClientPackage = rel.contains("/client/");
            if (!isClientPackage) {
                assertFalse(src.contains("import net.minecraft.client."),
                        "Dedicated-server violation (client import outside .client) in " + rel);
                assertFalse(classConstantPoolContains(classBytes, "net/minecraft/client/"),
                        "Dedicated-server bytecode violation (net/minecraft/client/ in constant pool) in " + binaryName);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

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
        assertTrue(Files.isRegularFile(file), "Missing audited Wave v1.0.66 file: " + file);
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
        try (InputStream in = Wave66PerfAndSafetyAuditTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Unable to read compiled bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    private static int readClassMajorVersion(byte[] classBytes) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            return in.readUnsignedShort(); // major
        }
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

    private static List<String> findAllocationOpcodesInMethods(byte[] classBytes, Set<String> targetMethodNames)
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
                boolean shouldScan = targetMethodNames.contains(methodName);
                if (shouldScan) {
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
        assertTrue(matchedTargets >= targetMethodNames.size(),
                "Expected to find all target methods " + targetMethodNames + ", matched=" + matchedTargets);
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
