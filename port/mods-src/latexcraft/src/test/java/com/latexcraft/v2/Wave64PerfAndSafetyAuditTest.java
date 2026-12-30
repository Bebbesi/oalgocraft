package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.relic.BossRelicCharmV6Math;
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
 * Wave v1.0.65 Zero-GC, Thread-Safety, Chunk/Height/Border Guard, Seat-Anchor, &amp;
 * Dedicated-Server Isolation Regression Audit across ALL 53 Wave v1.0.64 Java classes:
 * <ul>
 *   <li>{@code com.latexcraft.v2.mob.v6.*} (Boss 7 Behemoth, Boss 8 Matriarch, 4 V6 creatures, 6 models, 6 emissive layers, registrars)</li>
 *   <li>{@code com.latexcraft.v2.relic.*V6*} (Boss 5/6 weapons, Boss 5/6 charms, Sovereign tools/bow, Boss 7/8 trophies &amp; pedestals)</li>
 *   <li>{@code com.latexcraft.v2.nature.ModNatureV6}</li>
 *   <li>{@code com.latexcraft.v2.decor.ModInteractiveDecorV6} &amp; {@code InteractiveDecorV6Block} (+ {@code DecorSeatEntity} canopy bed anchor)</li>
 * </ul>
 */
final class Wave64PerfAndSafetyAuditTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path V2_JAVA_ROOT =
            MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2"));

    private static final List<String> V6_BOSS_ENTITIES = List.of(
            "mob/v6/boss/AbyssalTrenchBehemothEntity.java",
            "mob/v6/boss/PrismaticGeodeMatriarchEntity.java"
    );

    private static final List<String> V6_PACK_ENTITIES = List.of(
            "mob/v6/pack/AbyssalSeahorseDrakeEntity.java",
            "mob/v6/pack/ObsidianCaveCentipedeEntity.java",
            "mob/v6/pack/VelvetTentacleMimicEntity.java",
            "mob/v6/pack/CrystalMantisStalkerEntity.java"
    );

    private static final List<String> V6_MODELS = List.of(
            "mob/v6/boss/client/AbyssalTrenchBehemothModel.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchModel.java",
            "mob/v6/pack/client/AbyssalSeahorseDrakeModel.java",
            "mob/v6/pack/client/ObsidianCaveCentipedeModel.java",
            "mob/v6/pack/client/VelvetTentacleMimicModel.java",
            "mob/v6/pack/client/CrystalMantisStalkerModel.java"
    );

    private static final List<String> V6_RENDERERS_AND_LAYERS = List.of(
            "mob/v6/boss/client/AbyssalTrenchBehemothEmissiveLayer.java",
            "mob/v6/boss/client/AbyssalTrenchBehemothRenderer.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchEmissiveLayer.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchRenderer.java",
            "mob/v6/pack/client/AbyssalSeahorseDrakeRenderer.java",
            "mob/v6/pack/client/ObsidianCaveCentipedeRenderer.java",
            "mob/v6/pack/client/VelvetTentacleMimicRenderer.java",
            "mob/v6/pack/client/CrystalMantisStalkerRenderer.java"
    );

    private static final List<String> V6_EMISSIVE_LAYER_BINARY_NAMES = List.of(
            "com.latexcraft.v2.mob.v6.boss.client.AbyssalTrenchBehemothEmissiveLayer",
            "com.latexcraft.v2.mob.v6.boss.client.PrismaticGeodeMatriarchEmissiveLayer",
            "com.latexcraft.v2.mob.v6.pack.client.AbyssalSeahorseDrakeRenderer$SeahorseEmissiveLayer",
            "com.latexcraft.v2.mob.v6.pack.client.ObsidianCaveCentipedeRenderer$CentipedeEmissiveLayer",
            "com.latexcraft.v2.mob.v6.pack.client.VelvetTentacleMimicRenderer$MimicEmissiveLayer",
            "com.latexcraft.v2.mob.v6.pack.client.CrystalMantisStalkerRenderer$MantisEmissiveLayer"
    );

    private static final List<String> V6_VOLATILE_REGISTRARS = List.of(
            "decor/ModInteractiveDecorV6.java",
            "mob/v6/pack/ModMobsV6Pack.java",
            "nature/ModNatureV6.java",
            "relic/ModBossCharmsV6.java",
            "relic/ModBossTrophiesV6.java",
            "relic/ModRelicHammerV6.java",
            "relic/ModRelicScepterV6.java",
            "relic/ModSovereignToolsV6.java"
    );

    private static final List<String> AUDITED_WAVE64_RELS = List.of(
            "decor/InteractiveDecorV6Block.java",
            "decor/ModInteractiveDecorV6.java",
            "mob/v6/ModEntitiesV6.java",
            "mob/v6/boss/AbyssalTrenchBehemothEntity.java",
            "mob/v6/boss/AbyssalTrenchBehemothMath.java",
            "mob/v6/boss/PrismaticGeodeMatriarchEntity.java",
            "mob/v6/boss/PrismaticGeodeMatriarchMath.java",
            "mob/v6/boss/client/AbyssalTrenchBehemothEmissiveLayer.java",
            "mob/v6/boss/client/AbyssalTrenchBehemothModel.java",
            "mob/v6/boss/client/AbyssalTrenchBehemothRenderState.java",
            "mob/v6/boss/client/AbyssalTrenchBehemothRenderer.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchEmissiveLayer.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchModel.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchRenderState.java",
            "mob/v6/boss/client/PrismaticGeodeMatriarchRenderer.java",
            "mob/v6/client/ModEntityRenderersV6.java",
            "mob/v6/pack/AbyssalSeahorseDrakeEntity.java",
            "mob/v6/pack/CrystalMantisStalkerEntity.java",
            "mob/v6/pack/ModMobsV6Pack.java",
            "mob/v6/pack/ObsidianCaveCentipedeEntity.java",
            "mob/v6/pack/VelvetTentacleMimicEntity.java",
            "mob/v6/pack/client/AbyssalSeahorseDrakeModel.java",
            "mob/v6/pack/client/AbyssalSeahorseDrakeRenderState.java",
            "mob/v6/pack/client/AbyssalSeahorseDrakeRenderer.java",
            "mob/v6/pack/client/CrystalMantisStalkerModel.java",
            "mob/v6/pack/client/CrystalMantisStalkerRenderState.java",
            "mob/v6/pack/client/CrystalMantisStalkerRenderer.java",
            "mob/v6/pack/client/ModMobsV6PackClient.java",
            "mob/v6/pack/client/ObsidianCaveCentipedeModel.java",
            "mob/v6/pack/client/ObsidianCaveCentipedeRenderState.java",
            "mob/v6/pack/client/ObsidianCaveCentipedeRenderer.java",
            "mob/v6/pack/client/VelvetTentacleMimicModel.java",
            "mob/v6/pack/client/VelvetTentacleMimicRenderState.java",
            "mob/v6/pack/client/VelvetTentacleMimicRenderer.java",
            "nature/ModNatureV6.java",
            "relic/BossCharmEventsV6.java",
            "relic/BossRelicCharmV6Item.java",
            "relic/BossRelicCharmV6Math.java",
            "relic/BossRelicCharmV6Type.java",
            "relic/ColossusVulcanHammerItem.java",
            "relic/ColossusVulcanHammerMath.java",
            "relic/EmpressObsidianScepterItem.java",
            "relic/EmpressObsidianScepterMath.java",
            "relic/ModBossCharmsV6.java",
            "relic/ModBossTrophiesV6.java",
            "relic/ModRelicHammerV6.java",
            "relic/ModRelicScepterV6.java",
            "relic/ModSovereignToolsV6.java",
            "relic/RelicPedestalV6Block.java",
            "relic/RelicPedestalV6BlockItem.java",
            "relic/SovereignAbyssalToolItem.java",
            "relic/SovereignCrystalBowItem.java",
            "relic/SovereignToolsMath.java"
    );

    private static final Pattern FORBIDDEN_MODEL_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final Pattern STATIC_LEAK_CACHE_PATTERN = Pattern.compile(
            "static\\s+(?:final\\s+)?(?:Map|HashMap|ConcurrentHashMap|WeakHashMap|Set|HashSet|List|ArrayList|Deque|Queue)\\s*<[^>]*(?:Entity|Player|Level|Chunk)[^>]*>\\s+[A-Za-z_][A-Za-z0-9_]*\\s*[=;]"
    );

    @Test
    void bothV6BossesEnforceZeroGcBossBarCleanupChunkBorderSafetyAndParticleGuards() throws IOException {
        for (String rel : V6_BOSS_ENTITIES) {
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

            // 2. Zero hot-path Vec3 churn & cached predicate
            assertFalse(src.contains("new Vec3("), rel + " must avoid Vec3 allocations");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertTrue(src.contains("validTargetPredicate"), rel + " must reuse cached validTargetPredicate");
        }

        // Boss 7: AbyssalTrenchBehemoth liquid probe height+loaded guard & death particle guard
        String behemothSrc = readV2("mob/v6/boss/AbyssalTrenchBehemothEntity.java");
        String behemothLiquid = extractMethodBody(behemothSrc, "public boolean isInAnyLiquid(");
        assertTrue(behemothLiquid.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && behemothLiquid.contains("lvl.isLoaded(this.probePos)"),
                "AbyssalTrenchBehemothEntity.isInAnyLiquid must guard build height and chunk load status");
        assertTrue(extractMethodBody(behemothSrc, "public void die(DamageSource").contains("hasNearbyAlivePlayer("),
                "AbyssalTrenchBehemothEntity.die must guard death burst particles with hasNearbyAlivePlayer");

        // Boss 8: PrismaticGeodeMatriarch spike eruption height, world-border & loaded-chunk guards
        String matriarchSrc = readV2("mob/v6/boss/PrismaticGeodeMatriarchEntity.java");
        String detonateSpike = extractMethodBody(matriarchSrc, "private void detonateCrystalSpikeEruption(");
        assertTrue(detonateSpike.contains("level.isOutsideBuildHeight(this.scratchProbePos)")
                        && detonateSpike.contains("level.getWorldBorder().isWithinBounds(this.scratchProbePos)")
                        && detonateSpike.contains("level.isLoaded(this.scratchProbePos)"),
                "PrismaticGeodeMatriarchEntity.detonateCrystalSpikeEruption must guard height, border & loaded chunk");

        // Zero wild spawn placements for Boss 7 & Boss 8 in ModEntitiesV6
        String entitiesV6 = readV2("mob/v6/ModEntitiesV6.java");
        String placementsBody = extractMethodBody(entitiesV6, "public static void registerSpawnPlacements(");
        assertFalse(placementsBody.contains("ABYSSAL_TRENCH_BEHEMOTH"),
                "Boss 7 must have ZERO wild spawn placements");
        assertFalse(placementsBody.contains("PRISMATIC_GEODE_MATRIARCH"),
                "Boss 8 must have ZERO wild spawn placements");
    }

    @Test
    void allFourV6CreaturesEnforceSpawnChunkHeightBorderSafetyAndZeroGcPatrol() throws IOException {
        for (String rel : V6_PACK_ENTITIES) {
            String src = readV2(rel);
            assertFalse(src.contains("new Vec3("), rel + " must not allocate per-tick Vec3");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    rel + " spawn rules must reuse ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("SPAWN_CHECK_POS"), rel + " missing ThreadLocal SPAWN_CHECK_POS");
        }

        // All 4 V6 pack spawn rules guard null, build height, world border, chunk load & y-1 probe height
        for (String[] pair : List.of(
                new String[]{"mob/v6/pack/AbyssalSeahorseDrakeEntity.java", "public static boolean checkSeahorseSpawnRules("},
                new String[]{"mob/v6/pack/ObsidianCaveCentipedeEntity.java", "public static boolean checkCaveCentipedeSpawnRules("},
                new String[]{"mob/v6/pack/VelvetTentacleMimicEntity.java", "public static boolean checkMimicSpawnRules("},
                new String[]{"mob/v6/pack/CrystalMantisStalkerEntity.java", "public static boolean checkMantisSpawnRules("}
        )) {
            String spawnBody = extractMethodBody(readV2(pair[0]), pair[1]);
            assertTrue(spawnBody.contains("pos == null")
                            && spawnBody.contains("level.isOutsideBuildHeight(pos)")
                            && spawnBody.contains("level.getWorldBorder().isWithinBounds(pos)")
                            && spawnBody.contains("level.isOutsideBuildHeight(checkPos)"),
                    pair[0] + " spawn rule must guard null, height, WorldBorder, and floor offset probe");
        }

        // Seahorse Drake liquid probe, surface probe & WorldBorder-safe glide patrol
        String drakeSrc = readV2("mob/v6/pack/AbyssalSeahorseDrakeEntity.java");
        String drakeLiquid = extractMethodBody(drakeSrc, "public boolean isInAnyLiquid(");
        assertTrue(drakeLiquid.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && drakeLiquid.contains("lvl.isLoaded(this.probePos)"),
                "AbyssalSeahorseDrakeEntity.isInAnyLiquid must guard build height and chunk load status");
        String drakeSurface = extractMethodBody(drakeSrc, "private double sampleSurfaceY(");
        assertTrue(drakeSurface.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && drakeSurface.contains("lvl.isLoaded(this.probePos)"),
                "AbyssalSeahorseDrakeEntity.sampleSurfaceY must guard build height and chunk load status");
        assertTrue(drakeSrc.contains("WorldBorder border =") && drakeSrc.contains("border.getCenterX()"),
                "AbyssalSeahorseDrakeEntity glide patrol must safely clamp waypoints inside WorldBorder");
    }

    @Test
    void allSixV6ModelsAndRenderersAreZeroAllocInBytecodeAndCacheEmissiveRenderTypes() throws IOException {
        assertEquals(6, V6_MODELS.size());
        assertEquals(8, V6_RENDERERS_AND_LAYERS.size());
        assertEquals(6, V6_EMISSIVE_LAYER_BINARY_NAMES.size());

        // 1. Source + JVMS bytecode scan: 0 allocation opcodes in setupAnim for all 6 V6 models
        for (String rel : V6_MODELS) {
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

        // 2. Source + JVMS bytecode scan: 0 RenderTypes.eyes(...) or allocation opcodes in renderType()
        for (String rel : V6_RENDERERS_AND_LAYERS) {
            String src = readV2(rel);
            int idx = src.indexOf("public RenderType renderType()");
            if (idx >= 0) {
                String body = extractMethodBodyFromIndex(src, idx);
                assertFalse(body.contains("RenderTypes.eyes("),
                        rel + ".renderType() must return cached RenderType, not call RenderTypes.eyes per frame");
            }
        }
        for (String layerBinaryName : V6_EMISSIVE_LAYER_BINARY_NAMES) {
            byte[] bytes = loadClassBytesByName(layerBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(bytes, Set.of("renderType"));
            assertTrue(allocs.isEmpty(),
                    layerBinaryName + ".renderType() must have 0 JVMS allocation opcodes, found: " + allocs);
        }
    }

    @Test
    void v6RelicsCharmsToolsNatureAndInteractiveDecorEnforceZeroGcCuriosIsolationAndSeatAnchorIntegrity()
            throws IOException {
        // 1. Thread-safe volatile publication across all 8 Wave v1.0.64 registrars + AtomicBoolean in client renderers
        for (String rel : V6_VOLATILE_REGISTRARS) {
            String src = readV2(rel);
            assertTrue(src.contains("private static volatile "),
                    rel + " must publish cached registered holder bundle via private static volatile");
        }
        assertTrue(readV2("mob/v6/client/ModEntityRenderersV6.java").contains("AtomicBoolean REGISTERED"),
                "ModEntityRenderersV6 must guard idempotent client registration via AtomicBoolean");

        // 2. DecorSeatEntity recognizes InteractiveDecorV6Block.VELVET_CANOPY_BED + cleanup hooks intact
        String seatSrc = readV2("decor/DecorSeatEntity.java");
        String anchorBody = extractMethodBody(seatSrc, "private boolean isAnchorIntact(");
        assertTrue(anchorBody.contains("instanceof LabFurnitureBlock")
                        && anchorBody.contains("instanceof InteractiveDecorV6Block")
                        && anchorBody.contains("VELVET_CANOPY_BED"),
                "DecorSeatEntity.isAnchorIntact must recognize both LabFurnitureBlock seats and VELVET_CANOPY_BED");
        byte[] seatBytes = loadClassBytesByName("com.latexcraft.v2.decor.DecorSeatEntity");
        assertTrue(findAllocationOpcodesInMethods(seatBytes, Set.of("tick", "positionRider", "isAnchorIntact")).isEmpty(),
                "DecorSeatEntity tick/positionRider/isAnchorIntact must have 0 allocation opcodes");

        String decorV6Src = readV2("decor/InteractiveDecorV6Block.java");
        assertTrue(extractMethodBody(decorV6Src, "public BlockState playerWillDestroy(")
                        .contains("DecorSeatEntity.releaseSeatsAt("),
                "InteractiveDecorV6Block.playerWillDestroy must release canopy bed seats");
        assertTrue(extractMethodBody(decorV6Src, "protected void affectNeighborsAfterRemoval(")
                        .contains("DecorSeatEntity.releaseSeatsAt("),
                "InteractiveDecorV6Block.affectNeighborsAfterRemoval must release canopy bed seats");

        // 3. Zero-allocation bytecode scan on animateTick & cached enum byMode() lookups
        for (String blockBinaryName : List.of(
                "com.latexcraft.v2.decor.InteractiveDecorV6Block",
                "com.latexcraft.v2.relic.RelicPedestalV6Block"
        )) {
            byte[] blockBytes = loadClassBytesByName(blockBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(blockBytes, Set.of("animateTick"));
            assertTrue(allocs.isEmpty(),
                    blockBinaryName + ".animateTick must have 0 JVMS allocation opcodes, found: " + allocs);
        }
        for (String enumBinaryName : List.of(
                "com.latexcraft.v2.decor.InteractiveDecorV6Block$PrismLampColor",
                "com.latexcraft.v2.decor.InteractiveDecorV6Block$JukeboxTrack",
                "com.latexcraft.v2.decor.InteractiveDecorV6Block$MonitorScreen"
        )) {
            byte[] enumBytes = loadClassBytesByName(enumBinaryName);
            assertTrue(findAllocationOpcodesInMethods(enumBytes, Set.of("byMode")).isEmpty(),
                    enumBinaryName + ".byMode must have 0 JVMS allocation opcodes");
        }

        // 4. BossCharmEventsV6 & BossRelicCharmV6Item: zero Curios bytecode refs, recursion guard, zero-GC tick
        String charmEventsSrc = readV2("relic/BossCharmEventsV6.java");
        assertTrue(extractMethodBody(charmEventsSrc, "private static void onEntityTick(")
                        .contains("if (!CuriosCompat.isCuriosLoaded())"),
                "BossCharmEventsV6.onEntityTick must short-circuit when Curios is absent");
        String retaliationBody = extractMethodBody(charmEventsSrc, "private static void onLivingDamagePost(");
        assertTrue(retaliationBody.contains("DamageTypeTags.IS_FIRE")
                        && retaliationBody.contains("DamageTypeTags.IS_PROJECTILE"),
                "BossCharmEventsV6 melee retaliation must guard against fire/projectile recursion");
        byte[] charmEventsBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossCharmEventsV6");
        assertFalse(classConstantPoolContains(charmEventsBytes, "top/theillusivec4/curios"),
                "BossCharmEventsV6.class constant pool must contain 0 direct Curios references");

        String charmItemSrc = readV2("relic/BossRelicCharmV6Item.java");
        assertTrue(charmItemSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> LIGHT_PROBE_POS"),
                "BossRelicCharmV6Item must reuse ThreadLocal LIGHT_PROBE_POS");
        String skyLightBody = extractMethodBody(charmItemSrc, "private static int sampleSkyLight(");
        assertTrue(skyLightBody.contains("level.isOutsideBuildHeight(pos)") && skyLightBody.contains("!level.isLoaded(pos)"),
                "BossRelicCharmV6Item.sampleSkyLight must guard build height and chunk load status");
        byte[] charmItemBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossRelicCharmV6Item");
        assertTrue(findAllocationOpcodesInMethods(charmItemBytes, Set.of("inventoryTick", "sampleSkyLight")).isEmpty(),
                "BossRelicCharmV6Item.inventoryTick/sampleSkyLight must have 0 JVMS allocation opcodes");

        int charmTicks = 0;
        for (int t = 0; t < 2_000; t++) {
            if (BossRelicCharmV6Math.shouldTickPassive(t, 42)) {
                charmTicks++;
            }
        }
        assertEquals(100, charmTicks, "20-tick V6 charm throttle must fire exactly 100 times in 2,000 ticks");

        // 5. Boss 5/6 weapons, Sovereign Bow & Boss 7/8 Trophies zero-GC & safety invariants
        for (String weaponRel : List.of(
                "relic/EmpressObsidianScepterItem.java",
                "relic/ColossusVulcanHammerItem.java",
                "relic/SovereignCrystalBowItem.java"
        )) {
            String src = readV2(weaponRel);
            assertFalse(src.contains("new Vec3(") || src.contains(".subtract(") || src.contains(".scale("),
                    weaponRel + " must use scalar math with zero Vec3 churn");
        }
        assertTrue(readV2("relic/EmpressObsidianScepterItem.java").contains("MAX_IMPACT_PARTICLE_TARGETS"),
                "EmpressObsidianScepterItem must cap per-target impact particles for swarm TPS safety");
        assertTrue(readV2("relic/ColossusVulcanHammerItem.java").contains("player.resetFallDistance()"),
                "ColossusVulcanHammerItem falling slam must reset wielder fallDistance");
        String trophyV6Fanfare = extractMethodBody(readV2("relic/ModBossTrophiesV6.java"),
                "private static void spawnFanfareHalo(");
        assertFalse(trophyV6Fanfare.contains("new DustParticleOptions("),
                "BossTrophyV6Item.spawnFanfareHalo must reuse lazy TrophyV6Particles cache");
    }

    @Test
    void all53Wave64ClassesEnforceDedicatedServerSideSafetyZeroStaticLeakCachesAndJava25Compat() throws IOException {
        assertEquals(53, AUDITED_WAVE64_RELS.size(), "Canonical Wave v1.0.64 audit scope must cover all 53 classes");

        // Dynamic walk under mob/v6 so any future V6 additions remain covered
        List<Path> mobV6Files = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(V2_JAVA_ROOT.resolve(Path.of("mob", "v6")))) {
            walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .forEach(mobV6Files::add);
        }
        assertTrue(mobV6Files.size() >= 32, "Expected >=32 Java classes under mob/v6");

        for (String rel : AUDITED_WAVE64_RELS) {
            Path file = V2_JAVA_ROOT.resolve(rel);
            assertTrue(Files.isRegularFile(file), "Missing Wave v1.0.64 audited file: " + rel);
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
        assertTrue(Files.isRegularFile(file), "Missing audited Wave v1.0.64 file: " + file);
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
        try (InputStream in = Wave64PerfAndSafetyAuditTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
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
