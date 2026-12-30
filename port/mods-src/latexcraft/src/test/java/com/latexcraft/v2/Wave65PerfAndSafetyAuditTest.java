package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.relic.BossRelicCharmV7Math;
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
 * Wave v1.0.66 Zero-GC, Thread-Safety, Chunk/Height/Border Guard, Sync-Packet Hygiene, &amp;
 * Dedicated-Server Isolation Regression Audit across ALL 53 Wave v1.0.65 (V7) Java classes:
 * <ul>
 *   <li>{@code com.latexcraft.v2.mob.v7.*} (3 Depth creatures, 3 Canopy creatures, 6 models, 6 emissive renderers, 6 render states, registrars)</li>
 *   <li>{@code com.latexcraft.v2.relic.*V7*} (Boss 7 Abyssal Trident, Boss 8 Prismatic Staff, Boss 7/8 Charms &amp; events, 4 Music Discs)</li>
 *   <li>{@code com.latexcraft.v2.decor.*V7*} &amp; V7 functional machines / arch blocks</li>
 *   <li>{@code com.latexcraft.v2.nature.*} ({@code ModTreesV7}, {@code GlowingBanyanRootsBlock}, {@code HydrothermalVentChimneyBlock})</li>
 * </ul>
 */
final class Wave65PerfAndSafetyAuditTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path V2_JAVA_ROOT =
            MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2"));

    private static final List<String> V7_ENTITIES = List.of(
            "mob/v7/canopy/CrimsonTendrilWeaverEntity.java",
            "mob/v7/canopy/PrismaticCrystalWraithEntity.java",
            "mob/v7/canopy/VelvetMantaGliderEntity.java",
            "mob/v7/depth/AbyssalRibbonLeviathanEntity.java",
            "mob/v7/depth/BioluminescentCaveAxolotlEntity.java",
            "mob/v7/depth/CavernObsidianBeetleTitanEntity.java"
    );

    private static final List<String> V7_MODELS = List.of(
            "mob/v7/canopy/client/CrimsonTendrilWeaverModel.java",
            "mob/v7/canopy/client/PrismaticCrystalWraithModel.java",
            "mob/v7/canopy/client/VelvetMantaGliderModel.java",
            "mob/v7/depth/client/AbyssalRibbonLeviathanModel.java",
            "mob/v7/depth/client/BioluminescentCaveAxolotlModel.java",
            "mob/v7/depth/client/CavernObsidianBeetleTitanModel.java"
    );

    private static final List<String> V7_RENDERERS = List.of(
            "mob/v7/canopy/client/CrimsonTendrilWeaverRenderer.java",
            "mob/v7/canopy/client/PrismaticCrystalWraithRenderer.java",
            "mob/v7/canopy/client/VelvetMantaGliderRenderer.java",
            "mob/v7/depth/client/AbyssalRibbonLeviathanRenderer.java",
            "mob/v7/depth/client/BioluminescentCaveAxolotlRenderer.java",
            "mob/v7/depth/client/CavernObsidianBeetleTitanRenderer.java"
    );

    private static final List<String> V7_EMISSIVE_LAYER_BINARY_NAMES = List.of(
            "com.latexcraft.v2.mob.v7.canopy.client.CrimsonTendrilWeaverRenderer$WeaverEmissiveLayer",
            "com.latexcraft.v2.mob.v7.canopy.client.PrismaticCrystalWraithRenderer$WraithEmissiveLayer",
            "com.latexcraft.v2.mob.v7.canopy.client.VelvetMantaGliderRenderer$MantaEmissiveLayer",
            "com.latexcraft.v2.mob.v7.depth.client.AbyssalRibbonLeviathanRenderer$RibbonEmissiveLayer",
            "com.latexcraft.v2.mob.v7.depth.client.BioluminescentCaveAxolotlRenderer$AxolotlEmissiveLayer",
            "com.latexcraft.v2.mob.v7.depth.client.CavernObsidianBeetleTitanRenderer$BeetleEmissiveLayer"
    );

    private static final List<String> V7_ANIMATED_BLOCK_BINARY_NAMES = List.of(
            "com.latexcraft.v2.decor.LatexResonanceBeaconBlock",
            "com.latexcraft.v2.decor.AmethystCrystalAnvilBlock",
            "com.latexcraft.v2.decor.ObsidianPortalWaystoneBlock",
            "com.latexcraft.v2.decor.VelvetAlchemyCauldronBlock",
            "com.latexcraft.v2.decor.BioluminescentHangingLanternBlock",
            "com.latexcraft.v2.nature.HydrothermalVentChimneyBlock",
            "com.latexcraft.v2.nature.GlowingBanyanRootsBlock"
    );

    private static final List<String> V7_VOLATILE_REGISTRARS = List.of(
            "decor/ModArchFamilyV7.java",
            "decor/ModMachinesV7.java",
            "mob/v7/canopy/ModMobsV7Canopy.java",
            "mob/v7/depth/ModMobsV7Depth.java",
            "nature/ModTreesV7.java",
            "relic/ModBossCharmsV7.java",
            "relic/ModMusicDiscsV7.java",
            "relic/ModRelicStaffV7.java",
            "relic/ModRelicTridentV7.java"
    );

    private static final List<String> AUDITED_WAVE65_RELS = List.of(
            "decor/AmethystCrystalAnvilBlock.java",
            "decor/BioluminescentHangingLanternBlock.java",
            "decor/FunctionalMachineV7Math.java",
            "decor/LatexResonanceBeaconBlock.java",
            "decor/ModArchFamilyV7.java",
            "decor/ModMachinesV7.java",
            "decor/ObsidianPortalWaystoneBlock.java",
            "decor/VelvetAlchemyCauldronBlock.java",
            "mob/v7/ModEntitiesV7.java",
            "mob/v7/canopy/CrimsonTendrilWeaverEntity.java",
            "mob/v7/canopy/ModMobsV7Canopy.java",
            "mob/v7/canopy/PrismaticCrystalWraithEntity.java",
            "mob/v7/canopy/VelvetMantaGliderEntity.java",
            "mob/v7/canopy/client/CrimsonTendrilWeaverModel.java",
            "mob/v7/canopy/client/CrimsonTendrilWeaverRenderState.java",
            "mob/v7/canopy/client/CrimsonTendrilWeaverRenderer.java",
            "mob/v7/canopy/client/ModMobsV7CanopyClient.java",
            "mob/v7/canopy/client/PrismaticCrystalWraithModel.java",
            "mob/v7/canopy/client/PrismaticCrystalWraithRenderState.java",
            "mob/v7/canopy/client/PrismaticCrystalWraithRenderer.java",
            "mob/v7/canopy/client/VelvetMantaGliderModel.java",
            "mob/v7/canopy/client/VelvetMantaGliderRenderState.java",
            "mob/v7/canopy/client/VelvetMantaGliderRenderer.java",
            "mob/v7/client/ModEntityRenderersV7.java",
            "mob/v7/depth/AbyssalRibbonLeviathanEntity.java",
            "mob/v7/depth/BioluminescentCaveAxolotlEntity.java",
            "mob/v7/depth/CavernObsidianBeetleTitanEntity.java",
            "mob/v7/depth/ModMobsV7Depth.java",
            "mob/v7/depth/client/AbyssalRibbonLeviathanModel.java",
            "mob/v7/depth/client/AbyssalRibbonLeviathanRenderState.java",
            "mob/v7/depth/client/AbyssalRibbonLeviathanRenderer.java",
            "mob/v7/depth/client/BioluminescentCaveAxolotlModel.java",
            "mob/v7/depth/client/BioluminescentCaveAxolotlRenderState.java",
            "mob/v7/depth/client/BioluminescentCaveAxolotlRenderer.java",
            "mob/v7/depth/client/CavernObsidianBeetleTitanModel.java",
            "mob/v7/depth/client/CavernObsidianBeetleTitanRenderState.java",
            "mob/v7/depth/client/CavernObsidianBeetleTitanRenderer.java",
            "mob/v7/depth/client/ModMobsV7DepthClient.java",
            "nature/GlowingBanyanRootsBlock.java",
            "nature/HydrothermalVentChimneyBlock.java",
            "nature/ModTreesV7.java",
            "relic/BehemothAbyssalTridentItem.java",
            "relic/BehemothAbyssalTridentMath.java",
            "relic/BossCharmEventsV7.java",
            "relic/BossRelicCharmV7Item.java",
            "relic/BossRelicCharmV7Math.java",
            "relic/BossRelicCharmV7Type.java",
            "relic/MatriarchPrismaticStaffItem.java",
            "relic/MatriarchPrismaticStaffMath.java",
            "relic/ModBossCharmsV7.java",
            "relic/ModMusicDiscsV7.java",
            "relic/ModRelicStaffV7.java",
            "relic/ModRelicTridentV7.java"
    );

    private static final Pattern FORBIDDEN_MODEL_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final Pattern STATIC_LEAK_CACHE_PATTERN = Pattern.compile(
            "static\\s+(?:final\\s+)?(?:Map|HashMap|ConcurrentHashMap|WeakHashMap|Set|HashSet|List|ArrayList|Deque|Queue)\\s*<[^>]*(?:Entity|Player|Level|Chunk)[^>]*>\\s+[A-Za-z_][A-Za-z0-9_]*\\s*[=;]"
    );

    @Test
    void allSixV7CreaturesEnforceSpawnChunkHeightBorderSafetyZeroGcPatrolAndPacketHygiene() throws IOException {
        assertEquals(6, V7_ENTITIES.size());

        // 1. Global zero-GC invariants across all 6 V7 creatures
        for (String rel : V7_ENTITIES) {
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
                new String[]{"mob/v7/canopy/CrimsonTendrilWeaverEntity.java", "public static boolean checkCrimsonWeaverSpawnRules("},
                new String[]{"mob/v7/canopy/PrismaticCrystalWraithEntity.java", "public static boolean checkCrystalWraithSpawnRules("},
                new String[]{"mob/v7/canopy/VelvetMantaGliderEntity.java", "public static boolean checkMantaGliderSpawnRules("},
                new String[]{"mob/v7/depth/AbyssalRibbonLeviathanEntity.java", "public static boolean checkRibbonSpawnRules("},
                new String[]{"mob/v7/depth/BioluminescentCaveAxolotlEntity.java", "public static boolean checkCaveAxolotlSpawnRules("},
                new String[]{"mob/v7/depth/CavernObsidianBeetleTitanEntity.java", "public static boolean checkBeetleTitanSpawnRules("}
        )) {
            String spawnBody = extractMethodBody(readV2(pair[0]), pair[1]);
            assertTrue(spawnBody.contains("pos == null")
                            && spawnBody.contains("level.isOutsideBuildHeight(pos)")
                            && spawnBody.contains("level.getWorldBorder().isWithinBounds(pos)")
                            && spawnBody.contains("level.hasChunk(")
                            && spawnBody.contains("level.isOutsideBuildHeight(checkPos)"),
                    pair[0] + " spawn rule must guard null, height, WorldBorder, chunk load, and offset probe height");
        }

        // 3. Flying Canopy creatures: shrunken-border-safe WorldBorder clamps + height/loaded ground probes
        for (String flyingRel : List.of(
                "mob/v7/canopy/PrismaticCrystalWraithEntity.java",
                "mob/v7/canopy/VelvetMantaGliderEntity.java"
        )) {
            String src = readV2(flyingRel);
            String probeBody = extractMethodBody(src, "private double probeGroundY(");
            assertTrue(probeBody.contains("minY + 1 > maxY")
                            && probeBody.contains("lvl.isOutsideBuildHeight(this.groundProbePos)")
                            && probeBody.contains("!lvl.isLoaded(this.groundProbePos)"),
                    flyingRel + ".probeGroundY must guard shallow build height and chunk load status");
            String clampX = extractMethodBody(src, "private static double clampToBorderX(");
            String clampZ = extractMethodBody(src, "private static double clampToBorderZ(");
            assertTrue(clampX.contains("minX <= maxX") && clampX.contains("border.getCenterX()"),
                    flyingRel + ".clampToBorderX must survive shrunken WorldBorder");
            assertTrue(clampZ.contains("minZ <= maxZ") && clampZ.contains("border.getCenterZ()"),
                    flyingRel + ".clampToBorderZ must survive shrunken WorldBorder");
        }

        // 4. Depth Aquatic creatures: height/loaded liquid & surface probes + zero per-tick SynchedEntityData spam
        String ribbonSrc = readV2("mob/v7/depth/AbyssalRibbonLeviathanEntity.java");
        String ribbonLiquid = extractMethodBody(ribbonSrc, "public boolean isInAnyLiquid(");
        assertTrue(ribbonLiquid.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && ribbonLiquid.contains("!lvl.isLoaded(this.probePos)"),
                "AbyssalRibbonLeviathanEntity.isInAnyLiquid must guard build height and loaded chunk");
        String ribbonSurface = extractMethodBody(ribbonSrc, "private double sampleSurfaceY(");
        assertTrue(ribbonSurface.contains("minY <= maxY")
                        && ribbonSurface.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && ribbonSurface.contains("!lvl.isLoaded(this.probePos)"),
                "AbyssalRibbonLeviathanEntity.sampleSurfaceY must guard shallow dimensions, height, and loaded chunk");
        assertTrue(extractMethodBody(ribbonSrc, "private void pickWaypoint(").contains("minY <= maxY"),
                "AbyssalRibbonLeviathanEntity.pickWaypoint must guard minY <= maxY before Math.clamp");

        String axolotlSrc = readV2("mob/v7/depth/BioluminescentCaveAxolotlEntity.java");
        String axolotlLiquid = extractMethodBody(axolotlSrc, "public boolean isInAnyLiquid(");
        assertTrue(axolotlLiquid.contains("lvl.isOutsideBuildHeight(this.probePos)")
                        && axolotlLiquid.contains("!lvl.isLoaded(this.probePos)"),
                "BioluminescentCaveAxolotlEntity.isInAnyLiquid must guard build height and loaded chunk");
        String axolotlAiStep = extractMethodBody(axolotlSrc, "public void aiStep(");
        assertFalse(axolotlAiStep.contains("DATA_HAPPY_TICKS, happy - 1"),
                "BioluminescentCaveAxolotlEntity.aiStep must NOT decrement DATA_HAPPY_TICKS via SynchedEntityData every tick");
        assertTrue(axolotlAiStep.contains("this.happyTicks--")
                        && axolotlAiStep.contains("this.happyTicks == 0"),
                "BioluminescentCaveAxolotlEntity.aiStep must track happyTicks server-side and sync only on transition");
        assertTrue(extractMethodBody(axolotlSrc, "private void pickWaypoint(").contains("minY <= maxY"),
                "BioluminescentCaveAxolotlEntity.pickWaypoint must guard minY <= maxY before Math.clamp");

        // 5. Server burst particle guards on all combat V7 creatures
        assertTrue(readV2("mob/v7/canopy/CrimsonTendrilWeaverEntity.java").contains("hasNearbyAlivePlayer("),
                "CrimsonTendrilWeaverEntity must guard server burst particles with hasNearbyAlivePlayer");
        assertTrue(readV2("mob/v7/canopy/PrismaticCrystalWraithEntity.java").contains("hasNearbyAlivePlayer("),
                "PrismaticCrystalWraithEntity must guard server burst particles with hasNearbyAlivePlayer");
        assertTrue(ribbonSrc.contains("hasNearbyAlivePlayer("),
                "AbyssalRibbonLeviathanEntity must guard server burst particles with hasNearbyAlivePlayer");
        assertTrue(readV2("mob/v7/depth/CavernObsidianBeetleTitanEntity.java").contains("hasNearbyAlivePlayer("),
                "CavernObsidianBeetleTitanEntity must guard server burst particles with hasNearbyAlivePlayer");
    }

    @Test
    void allSixV7ModelsAndEmissiveRenderersAreZeroAllocInBytecodeAndCacheRenderTypes() throws IOException {
        assertEquals(6, V7_MODELS.size());
        assertEquals(6, V7_RENDERERS.size());
        assertEquals(6, V7_EMISSIVE_LAYER_BINARY_NAMES.size());

        // 1. Source + JVMS bytecode scan: 0 allocation opcodes in setupAnim for all 6 V7 models
        for (String rel : V7_MODELS) {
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
        for (String rel : V7_RENDERERS) {
            String src = readV2(rel);
            assertTrue(src.contains("RenderTypes.eyes(EMISSIVE_TEXTURE)"),
                    rel + " must pre-build RenderTypes.eyes(EMISSIVE_TEXTURE) in constructor");
            int idx = src.indexOf("public RenderType renderType()");
            assertTrue(idx >= 0, rel + " missing emissive layer renderType()");
            String body = extractMethodBodyFromIndex(src, idx);
            assertFalse(body.contains("RenderTypes.eyes("),
                    rel + ".renderType() must return cached RenderType, not call RenderTypes.eyes per frame");
        }
        for (String layerBinaryName : V7_EMISSIVE_LAYER_BINARY_NAMES) {
            byte[] bytes = loadClassBytesByName(layerBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(bytes, Set.of("renderType"));
            assertTrue(allocs.isEmpty(),
                    layerBinaryName + ".renderType() must have 0 JVMS allocation opcodes, found: " + allocs);
        }
    }

    @Test
    void allSevenV7AnimatedBlocksAreZeroAllocInAnimateTickAndGuardBuildHeightAndLoadedChunks() throws IOException {
        assertEquals(7, V7_ANIMATED_BLOCK_BINARY_NAMES.size());

        // 1. JVMS bytecode scan proving 0 allocation opcodes in animateTick across all 7 V7 animated blocks
        for (String blockBinaryName : V7_ANIMATED_BLOCK_BINARY_NAMES) {
            byte[] blockBytes = loadClassBytesByName(blockBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(blockBytes, Set.of("animateTick"));
            assertTrue(allocs.isEmpty(),
                    blockBinaryName + ".animateTick must have 0 JVMS allocation opcodes, found: " + allocs);
        }

        // 2. HydrothermalVentChimneyBlock zero-GC ThreadLocal probe + height/loaded guard in animateTick & canSurvive
        String ventSrc = readV2("nature/HydrothermalVentChimneyBlock.java");
        assertTrue(ventSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_PROBE_POS"),
                "HydrothermalVentChimneyBlock must reuse ThreadLocal ANIMATE_PROBE_POS");
        String ventAnim = extractMethodBody(ventSrc, "public void animateTick(");
        assertFalse(ventAnim.contains("pos.above("),
                "HydrothermalVentChimneyBlock.animateTick must not allocate pos.above()");
        assertTrue(ventAnim.contains("level.isOutsideBuildHeight(aboveProbe)")
                        && ventAnim.contains("level.isLoaded(aboveProbe)"),
                "HydrothermalVentChimneyBlock.animateTick must guard build height and chunk load status");
        assertTrue(extractMethodBody(ventSrc, "protected boolean canSurvive(")
                        .contains("level.isOutsideBuildHeight(belowPos)"),
                "HydrothermalVentChimneyBlock.canSurvive must guard build height");

        // 3. GlowingBanyanRootsBlock & BioluminescentHangingLanternBlock build-height guards
        assertTrue(extractMethodBody(readV2("nature/GlowingBanyanRootsBlock.java"), "protected boolean canSurvive(")
                        .contains("level.isOutsideBuildHeight(abovePos)"),
                "GlowingBanyanRootsBlock.canSurvive must guard build height");
        String lanternPlace = extractMethodBody(readV2("decor/BioluminescentHangingLanternBlock.java"),
                "public @Nullable BlockState getStateForPlacement(");
        assertTrue(lanternPlace.contains("level.isOutsideBuildHeight(above)")
                        && lanternPlace.contains("level.isOutsideBuildHeight(below)"),
                "BioluminescentHangingLanternBlock.getStateForPlacement must guard build height");

        // 4. Functional Machine V7 safety invariants: waystone height/border guard & beacon nearby-player beam guard
        String waystoneInteract = extractMethodBody(readV2("decor/ObsidianPortalWaystoneBlock.java"),
                "private static InteractionResult interactWaystone(");
        assertTrue(waystoneInteract.contains("serverLevel.isOutsideBuildHeight(pos)")
                        && waystoneInteract.contains("serverLevel.getWorldBorder().isWithinBounds(pos)"),
                "ObsidianPortalWaystoneBlock must guard build height and WorldBorder");
        String beaconPulse = extractMethodBody(readV2("decor/LatexResonanceBeaconBlock.java"),
                "private static void pulseSanctuaryAura(");
        assertTrue(beaconPulse.contains("if (anyNearby)"),
                "LatexResonanceBeaconBlock.pulseSanctuaryAura must only send beam particles when a player is nearby");
    }

    @Test
    void v7RelicsCharmsDiscsAndRegistrarsEnforceZeroGcCuriosIsolationChunkGuardsAndThreadSafety() throws IOException {
        // 1. Thread-safe volatile publication across all 9 Wave v1.0.65 registrars + AtomicBoolean guards
        assertEquals(9, V7_VOLATILE_REGISTRARS.size());
        for (String rel : V7_VOLATILE_REGISTRARS) {
            String src = readV2(rel);
            assertTrue(src.contains("private static volatile "),
                    rel + " must publish cached registered holder bundle via private static volatile");
        }
        assertTrue(readV2("mob/v7/client/ModEntityRenderersV7.java").contains("AtomicBoolean REGISTERED"),
                "ModEntityRenderersV7 must guard idempotent client registration via AtomicBoolean");
        assertTrue(readV2("relic/BossCharmEventsV7.java").contains("AtomicBoolean REGISTERED"),
                "BossCharmEventsV7 must guard idempotent event registration via AtomicBoolean");

        // 2. Boss 7 Abyssal Trident: height/loaded guard on fluid probe, swarm particle cap, zero Vec3 churn
        String tridentSrc = readV2("relic/BehemothAbyssalTridentItem.java");
        assertFalse(tridentSrc.contains("new Vec3(") || tridentSrc.contains(".subtract(") || tridentSrc.contains(".scale("),
                "BehemothAbyssalTridentItem must use scalar math with zero Vec3 churn");
        assertTrue(tridentSrc.contains("MAX_IMPACT_PARTICLE_TARGETS"),
                "BehemothAbyssalTridentItem must cap per-target impact particles for swarm TPS safety");
        String tridentFluid = extractMethodBody(tridentSrc, "private static boolean isInLatexFluid(");
        assertTrue(tridentFluid.contains("level.isOutsideBuildHeight(pos)") && tridentFluid.contains("!level.isLoaded(pos)"),
                "BehemothAbyssalTridentItem.isInLatexFluid must guard build height and chunk load status");

        // 3. Boss 8 Prismatic Staff: ThreadLocal ray probe + height & loaded-chunk clip guards
        String staffSrc = readV2("relic/MatriarchPrismaticStaffItem.java");
        assertTrue(staffSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> RAY_PROBE_POS"),
                "MatriarchPrismaticStaffItem must reuse ThreadLocal RAY_PROBE_POS");
        String staffRay = extractMethodBody(staffSrc, "private static double traceSolidBeamLength(");
        assertTrue(staffRay.contains("level.isOutsideBuildHeight(by)") && staffRay.contains("!level.isLoaded(probe)"),
                "MatriarchPrismaticStaffItem.traceSolidBeamLength must guard build height and loaded chunks");

        // 4. BossCharmEventsV7 & BossRelicCharmV7Item: 0 Curios bytecode refs, zero-alloc hot methods, height/loaded probes
        byte[] charmEventsBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossCharmEventsV7");
        assertFalse(classConstantPoolContains(charmEventsBytes, "top/theillusivec4/curios"),
                "BossCharmEventsV7.class constant pool must contain 0 direct Curios references");
        assertTrue(findAllocationOpcodesInMethods(charmEventsBytes, Set.of("hasActiveCharm", "onEntityTick")).isEmpty(),
                "BossCharmEventsV7.hasActiveCharm/onEntityTick must have 0 JVMS allocation opcodes");

        String charmItemSrc = readV2("relic/BossRelicCharmV7Item.java");
        assertTrue(charmItemSrc.contains("ThreadLocal<BlockPos.MutableBlockPos> PROBE_POS"),
                "BossRelicCharmV7Item must reuse ThreadLocal PROBE_POS");
        for (String helperSig : List.of(
                "private static boolean isWaterAt(",
                "private static boolean isLatexFluidAt(",
                "private static int sampleSkyLight("
        )) {
            String body = extractMethodBody(charmItemSrc, helperSig);
            assertTrue(body.contains("level.isOutsideBuildHeight(") && body.contains("!level.isLoaded("),
                    "BossRelicCharmV7Item " + helperSig + " must guard build height and loaded chunks");
        }
        byte[] charmItemBytes = loadClassBytesByName("com.latexcraft.v2.relic.BossRelicCharmV7Item");
        assertFalse(classConstantPoolContains(charmItemBytes, "top/theillusivec4/curios"),
                "BossRelicCharmV7Item.class constant pool must contain 0 direct Curios references");
        assertTrue(findAllocationOpcodesInMethods(
                        charmItemBytes,
                        Set.of("inventoryTick", "isInWater", "isInLatexFluid", "sampleSkyLight", "syncLatexSwimAttribute"))
                        .isEmpty(),
                "BossRelicCharmV7Item hot helpers must have 0 JVMS allocation opcodes");

        int charmTicks = 0;
        for (int t = 0; t < 2_000; t++) {
            if (BossRelicCharmV7Math.shouldTickPassive(t, 42)) {
                charmTicks++;
            }
        }
        assertEquals(100, charmTicks, "20-tick V7 charm throttle must fire exactly 100 times in 2,000 ticks");
    }

    @Test
    void all53Wave65ClassesEnforceDedicatedServerSideSafetyZeroStaticLeakCachesAndJava25Compat() throws IOException {
        assertEquals(53, AUDITED_WAVE65_RELS.size(), "Canonical Wave v1.0.65 audit scope must cover all 53 classes");

        // Dynamic walk under mob/v7 so any future V7 additions remain covered
        List<Path> mobV7Files = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(V2_JAVA_ROOT.resolve(Path.of("mob", "v7")))) {
            walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .forEach(mobV7Files::add);
        }
        assertTrue(mobV7Files.size() >= 30, "Expected >=30 Java classes under mob/v7, found " + mobV7Files.size());

        for (String rel : AUDITED_WAVE65_RELS) {
            Path file = V2_JAVA_ROOT.resolve(rel);
            assertTrue(Files.isRegularFile(file), "Missing Wave v1.0.65 audited file: " + rel);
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
        assertTrue(Files.isRegularFile(file), "Missing audited Wave v1.0.65 file: " + file);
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
        try (InputStream in = Wave65PerfAndSafetyAuditTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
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
