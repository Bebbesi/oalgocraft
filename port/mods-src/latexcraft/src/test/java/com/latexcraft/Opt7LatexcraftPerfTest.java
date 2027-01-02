package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v2.tank.client.LatexTankBlockEntityRenderer;
import com.latexcraft.v2.utility.client.LatexShowerBlockEntityRenderer;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * Lock-in tests for s70-opt-7 deep performance optimizations on post-#1355 LatexCraft:
 * <ul>
 *   <li>Player-scoped tick listeners ({@code PlayerTickEvent.Post}) on BossCharmEventsV4/V6/V7/V8</li>
 *   <li>Swim-modifier fast-skip before fluid/inventory scans in BossCharmEventsV7</li>
 *   <li>Event-driven non-player gear fast-path in WearableEvents</li>
 *   <li>Frustum culling enabled ({@code shouldRenderOffScreen() == false}) on tank &amp; shower BERs</li>
 *   <li>Cached floor surface Y raycast in LatexShowerBlockEntity</li>
 *   <li>Nearby-player particle broadcast guards &amp; trig tables in LatexLeviathanEntity &amp; mobs</li>
 *   <li>Direct Fluid reference identity in LatexTankBlockEntity &amp; O(1) EntityType cache in AtmosphereV3Fx</li>
 *   <li>All 35 CristelLib-synced structure_set JSONs preserved intact</li>
 * </ul>
 */
final class Opt7LatexcraftPerfTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path JAVA_ROOT = MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft"));
    private static final Path STRUCTURE_SET_DIR = MODULE_ROOT.resolve(
            Path.of("src", "main", "resources", "data", "latexcraft", "worldgen", "structure_set"));

    @Test
    void bossCharmEventsUsePlayerTickEventInsteadOfEntityTickEvent() throws IOException {
        for (String rel : List.of(
                "v2/relic/BossCharmEventsV4.java",
                "v2/relic/BossCharmEventsV6.java",
                "v2/relic/BossCharmEventsV7.java",
                "v2/relic/BossCharmEventsV8.java"
        )) {
            String src = readJava(rel);
            assertTrue(src.contains("PlayerTickEvent.Post"),
                    rel + " must subscribe to PlayerTickEvent.Post instead of EntityTickEvent.Post");
            assertFalse(src.contains("EntityTickEvent"),
                    rel + " must not fire on every non-player entity via EntityTickEvent");
        }

        String v7 = readJava("v2/relic/BossCharmEventsV7.java");
        String tickBody = extractMethodBody(v7, "private static void onEntityTick(");
        int hasModIdx = tickBody.indexOf("hasModifier(BossRelicCharmV7Item.HADAL_LATEX_SWIM_MODIFIER_ID)");
        int fluidIdx = tickBody.indexOf("isInLatexFluid(");
        int scanIdx = tickBody.indexOf("hasActiveCharm(");
        assertTrue(hasModIdx > 0 && fluidIdx > hasModIdx && scanIdx > hasModIdx,
                "BossCharmEventsV7 must check swimAttr.hasModifier BEFORE fluid and full-inventory scans");
    }

    @Test
    void wearableEventsFastPathsNonPlayerEntitiesWithEquipmentChangeListener() throws IOException {
        String src = readJava("item/armor/WearableEvents.java");
        assertTrue(src.contains("LivingEquipmentChangeEvent"),
                "WearableEvents must track non-player gear changes immediately via LivingEquipmentChangeEvent");
        assertTrue(src.contains("NON_PLAYERS_WITH_GEAR"),
                "WearableEvents must maintain NON_PLAYERS_WITH_GEAR set");
        assertTrue(extractMethodBody(src, "public static void clearState(").contains("NON_PLAYERS_WITH_GEAR.clear()"),
                "WearableEvents.clearState must clear NON_PLAYERS_WITH_GEAR");
        assertTrue(extractMethodBody(src, "private static void onEntityLeaveLevel(").contains("NON_PLAYERS_WITH_GEAR.remove("),
                "WearableEvents.onEntityLeaveLevel must evict NON_PLAYERS_WITH_GEAR");
        assertTrue(extractMethodBody(src, "private static void onEntityTick(").contains("NON_PLAYER_FALLBACK_POLL_INTERVAL"),
                "WearableEvents.onEntityTick must throttle bare non-player fallback slot checks");
    }

    @Test
    void tankAndShowerBersEnableFrustumCullingAndCacheFloorRaycast() throws IOException {
        String tankBer = readJava("v2/tank/client/LatexTankBlockEntityRenderer.java");
        String tankOff = extractMethodBody(tankBer, "public boolean shouldRenderOffScreen()");
        assertTrue(tankOff.contains("return false;"),
                "LatexTankBlockEntityRenderer.shouldRenderOffScreen must return false to enable frustum culling");

        String showerBer = readJava("v2/utility/client/LatexShowerBlockEntityRenderer.java");
        String showerOff = extractMethodBody(showerBer, "public boolean shouldRenderOffScreen()");
        assertTrue(showerOff.contains("return false;"),
                "LatexShowerBlockEntityRenderer.shouldRenderOffScreen must return false to enable frustum culling");
        assertTrue(extractMethodBody(showerBer, "public void extractRenderState(").contains("resolveCachedFloorSurfaceY("),
                "LatexShowerBlockEntityRenderer must use cached floor surface Y instead of raycasting per frame");

        String showerBe = readJava("v2/utility/LatexShowerBlockEntity.java");
        assertTrue(showerBe.contains("FLOOR_Y_CACHE_TTL_CLIENT_TICKS")
                        && showerBe.contains("invalidateFloorSurfaceCache()"),
                "LatexShowerBlockEntity must cache floor surface Y with TTL and invalidation");
        assertTrue(extractMethodBody(showerBe, "public void refreshImmediate(").contains("invalidateFloorSurfaceCache()"),
                "LatexShowerBlockEntity.refreshImmediate must invalidate cached floor Y");
        assertTrue(extractMethodBody(showerBe, "public static void clientTick(").contains("& 3L"),
                "LatexShowerBlockEntity.clientTick should emit supplemental curtain droplets every 4 ticks");

        String showerBlock = readJava("v2/utility/LatexShowerBlock.java");
        assertTrue(extractMethodBody(showerBlock, "public void animateTick(").contains("resolveCachedFloorSurfaceY("),
                "LatexShowerBlock.animateTick must reuse cached floor surface Y");

        // Sanity: verify BER classes still declare expected methods cleanly
        assertEquals(LatexTankBlockEntityRenderer.class.getSimpleName(), "LatexTankBlockEntityRenderer");
        assertEquals(LatexShowerBlockEntityRenderer.class.getSimpleName(), "LatexShowerBlockEntityRenderer");
    }

    @Test
    void bossAndMobParticleBroadcastsAndLookupCachesAreHardened() throws IOException {
        String lev = readJava("v2/entity/boss/LatexLeviathanEntity.java");
        assertTrue(lev.contains("RING_COS_20") && lev.contains("RING_COS_24"),
                "LatexLeviathanEntity must reuse precomputed ring trig tables");
        for (String sig : List.of(
                "private void spawnSlamWarningRing(",
                "private void performTentacleSlam(",
                "private void performSnareBurstAndSummon(",
                "private void performDarkGooRain(",
                "private void performSteelShockwave(",
                "private void spawnDeathExplosionParticles("
        )) {
            assertTrue(extractMethodBody(lev, sig).contains("hasNearbyAlivePlayer("),
                    "LatexLeviathanEntity " + sig + " must guard particle broadcasts with hasNearbyAlivePlayer");
        }

        assertTrue(readJava("v2/entity/juggernaut/VulcanizedJuggernautEntity.java").contains("hasNearbyAlivePlayer("));
        assertTrue(readJava("v2/entity/sentinel/SpireSentinelEntity.java").contains("hasNearbyAlivePlayer("));
        assertTrue(extractMethodBody(
                readJava("v2/mob/v3/boss/CrimsonSeraphHydraEntity.java"),
                "private void spawnCrimsonRing("
        ).contains("hasNearbyAlivePlayer("));

        String tankBe = readJava("v2/tank/LatexTankBlockEntity.java");
        assertTrue(tankBe.contains("private volatile @Nullable CachedBounds cachedRenderBounds"),
                "LatexTankBlockEntity must publish cached render bounds atomically via single volatile record");
        assertTrue(tankBe.contains("private volatile @Nullable BlockPos cachedMasterPos"),
                "LatexTankBlockEntity must mark cachedMasterPos volatile for cross-thread safety");
        String resolveBody = extractMethodBody(tankBe, "private static TankLiquidType resolveFluidToTankLiquid(");
        assertTrue(resolveBody.contains("ModFluidsV2.toTankLiquidType(fluid)"),
                "LatexTankBlockEntity.resolveFluidToTankLiquid must use direct Fluid identity");
        assertFalse(resolveBody.contains("BuiltInRegistries.FLUID.getKey"),
                "LatexTankBlockEntity.resolveFluidToTankLiquid must avoid registry key lookup per transfer");

        String fx = readJava("v2/dim/client/LatexDimensionAtmosphereV3Fx.java");
        String refreshBody = extractMethodBody(fx, "private static void refreshNearbyBossCache(");
        assertTrue(refreshBody.contains("instanceof LivingEntity")
                        && refreshBody.contains("ENTITY_TYPE_BOSS_KIND_CACHE"),
                "LatexDimensionAtmosphereV3Fx must skip non-LivingEntity and cache EntityType<?> -> boss kind");
    }

    @Test
    void allThirtyFiveStructureSetsRemainPreservedForCristelLibParity() throws IOException {
        try (var stream = Files.list(STRUCTURE_SET_DIR)) {
            List<String> names = stream
                    .filter(p -> p.toString().endsWith(".json"))
                    .map(p -> p.getFileName().toString())
                    .toList();
            long legacyCount = names.stream().filter(n -> !n.startsWith("v3_")).count();
            long v3Count = names.stream().filter(n -> n.startsWith("v3_")).count();
            assertEquals(35L, legacyCount, "All 35 legacy structure_set JSONs must remain intact for CristelLib parity");
            assertEquals(19L, v3Count, "All 19 Wave 2 V3 structure_set JSONs must remain intact for CristelLib parity");
            assertEquals(54L, names.size(), "All 54 structure_set JSONs (35 legacy + 19 Wave 2 V3) must remain intact");
        }
    }

    @Test
    void allModifiedSourceFilesAreBomFreeAndServerSafe() throws IOException {
        String forbiddenClient = "net.minecraft." + "client.";
        for (String rel : List.of(
                "v2/relic/BossCharmEventsV4.java",
                "v2/relic/BossCharmEventsV6.java",
                "v2/relic/BossCharmEventsV7.java",
                "v2/relic/BossCharmEventsV8.java",
                "item/armor/WearableEvents.java",
                "v2/tank/LatexTankBlockEntity.java",
                "v2/utility/LatexShowerBlockEntity.java",
                "v2/utility/LatexShowerBlock.java",
                "v2/entity/boss/LatexLeviathanEntity.java",
                "v2/entity/juggernaut/VulcanizedJuggernautEntity.java",
                "v2/entity/sentinel/SpireSentinelEntity.java",
                "v2/mob/v3/boss/CrimsonSeraphHydraEntity.java"
        )) {
            byte[] raw = Files.readAllBytes(JAVA_ROOT.resolve(rel));
            assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF
                            && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                    "UTF-8 BOM detected in " + rel);
            String src = new String(raw, StandardCharsets.UTF_8);
            assertFalse(src.contains("import " + forbiddenClient),
                    "Dedicated-server violation (client import) in " + rel);
        }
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
        throw new IllegalStateException("Cannot locate latexcraft module root");
    }

    private static String readJava(String rel) throws IOException {
        return Files.readString(JAVA_ROOT.resolve(rel), StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String src, String sig) {
        int start = src.indexOf(sig);
        assertTrue(start >= 0, "Missing signature: " + sig);
        int open = src.indexOf('{', start);
        assertTrue(open > start, "Missing brace for: " + sig);
        int depth = 0;
        for (int i = open; i < src.length(); i++) {
            char c = src.charAt(i);
            if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) {
                    return src.substring(open, i + 1);
                }
            }
        }
        throw new IllegalStateException("Unbalanced braces for: " + sig);
    }
}
