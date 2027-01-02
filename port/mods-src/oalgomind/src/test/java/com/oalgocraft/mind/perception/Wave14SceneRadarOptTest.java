package com.oalgocraft.mind.perception;

import com.oalgocraft.mind.companion.ai.CompanionSceneAnalyzer;
import java.lang.management.ManagementFactory;
import java.util.List;
import java.util.Optional;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.IntTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Unit &amp; allocation regression tests for Wave 14 Track 6 ({@code w14-scene-radar-opt}):
 * <ul>
 *   <li>Tick-cached broadphase &amp; scene pose keys ({@link CompanionSceneAnalyzer}, {@link EntityRadar})</li>
 *   <li>Zero-allocation primitive ray-AABB slab intersection ({@link CompanionSceneAnalyzer}, {@link RaycastInspector})</li>
 *   <li>Compiled NBT path cache &amp; simple-key fast path ({@link RaycastInspector})</li>
 *   <li>Sharper lava, void, creeper, ballistic projectile, and high-altitude falling-block detection ({@link HazardAnalyzer})</li>
 * </ul>
 */
class Wave14SceneRadarOptTest {
    private static final double EPS = 1e-5;

    @AfterEach
    void clearCaches() {
        CompanionSceneAnalyzer.clearTickCaches();
        EntityRadar.clearTickCaches();
        HazardAnalyzer.get().clearTickCaches();
        RaycastInspector.clearCompiledPathCache();
    }

    // -------------------------------------------------------------------------
    // 1. Ray-AABB primitive broadphase parity & edge cases
    // -------------------------------------------------------------------------

    @Test
    void rayAabbIntersectionMatchesMinecraftAabbClipExactly() {
        AABB box = new AABB(2.0, 1.0, 4.0, 4.0, 3.0, 6.0);
        Vec3 origin = new Vec3(0.0, 2.0, 5.0);
        Vec3 dir = new Vec3(1.0, 0.0, 0.0);
        Vec3 end = origin.add(dir.scale(20.0));

        Optional<Vec3> mcHit = box.clip(origin, end);
        assertTrue(mcHit.isPresent());
        double expectedDist = origin.distanceTo(mcHit.get());

        double sceneT = CompanionSceneAnalyzer.intersectRayAabb(
                origin.x, origin.y, origin.z, dir.x, dir.y, dir.z,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 20.0);
        double raycastT = RaycastInspector.intersectRayAabb(
                origin.x, origin.y, origin.z, dir.x, dir.y, dir.z,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 20.0);

        assertEquals(expectedDist, sceneT, EPS);
        assertEquals(expectedDist, raycastT, EPS);

        // Diagonal ray hit parity
        Vec3 dOrigin = new Vec3(0.0, 0.0, 0.0);
        Vec3 dDir = new Vec3(3.0, 2.0, 5.0).normalize();
        Optional<Vec3> mcDiag = box.clip(dOrigin, dOrigin.add(dDir.scale(20.0)));
        assertTrue(mcDiag.isPresent());
        double diagExpected = dOrigin.distanceTo(mcDiag.get());
        assertEquals(diagExpected, CompanionSceneAnalyzer.intersectRayAabb(
                dOrigin.x, dOrigin.y, dOrigin.z, dDir.x, dDir.y, dDir.z,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 20.0), EPS);
        assertEquals(diagExpected, RaycastInspector.intersectRayAabb(
                dOrigin.x, dOrigin.y, dOrigin.z, dDir.x, dDir.y, dDir.z,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 20.0), EPS);

        // Origin inside box returns 0.0
        assertEquals(0.0, CompanionSceneAnalyzer.intersectRayAabb(
                3.0, 2.0, 5.0, 1.0, 0.0, 0.0,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 10.0), EPS);
        assertEquals(0.0, RaycastInspector.intersectRayAabb(
                3.0, 2.0, 5.0, 1.0, 0.0, 0.0,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 10.0), EPS);

        // Max-distance cutoff rejects farther box
        assertEquals(-1.0, CompanionSceneAnalyzer.intersectRayAabb(
                origin.x, origin.y, origin.z, dir.x, dir.y, dir.z,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 1.5), EPS);

        // Ray pointing away returns -1.0
        assertEquals(-1.0, RaycastInspector.intersectRayAabb(
                origin.x, origin.y, origin.z, -1.0, 0.0, 0.0,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 20.0), EPS);

        // Parallel outside slab misses cleanly
        assertEquals(-1.0, CompanionSceneAnalyzer.intersectRayAabb(
                0.0, 10.0, 5.0, 1.0, 0.0, 0.0,
                box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ, 20.0), EPS);
    }

    // -------------------------------------------------------------------------
    // 2. Tick-cache keys, AABB broadphase, & normalized classifier fast path
    // -------------------------------------------------------------------------

    @Test
    void scenePoseKeyAndEntityBroadphaseCacheReuseRules() {
        CompanionSceneAnalyzer.ScenePoseKey k1 = CompanionSceneAnalyzer.ScenePoseKey.of(
                100L, 80, 10.01, 64.0, -5.0, 45.02f, -10.01f);
        CompanionSceneAnalyzer.ScenePoseKey kSame = CompanionSceneAnalyzer.ScenePoseKey.of(
                100L, 80, 10.02, 64.0, -5.0, 45.03f, -10.02f);
        CompanionSceneAnalyzer.ScenePoseKey kNextTick = CompanionSceneAnalyzer.ScenePoseKey.of(
                101L, 80, 10.01, 64.0, -5.0, 45.02f, -10.01f);
        CompanionSceneAnalyzer.ScenePoseKey kTurned = CompanionSceneAnalyzer.ScenePoseKey.of(
                100L, 80, 10.01, 64.0, -5.0, 46.0f, -10.01f);
        CompanionSceneAnalyzer.ScenePoseKey kWiderRange = CompanionSceneAnalyzer.ScenePoseKey.of(
                100L, 96, 10.01, 64.0, -5.0, 45.02f, -10.01f);

        assertEquals(k1, kSame);
        assertNotEquals(k1, kNextTick);
        assertNotEquals(k1, kTurned);
        assertNotEquals(k1, kWiderRange);

        // EntityRadar broadphase reuse semantics
        assertTrue(EntityRadar.canReuseBroadphaseCache(50L, 50L, 1.0, 64.0, 2.0, 1.0, 64.0, 2.0, 48.0, 32.0));
        assertTrue(EntityRadar.canReuseBroadphaseCache(50L, 50L, 1.0, 64.0, 2.0, 1.0, 64.0, 2.0, 48.0, 48.0));
        assertFalse(EntityRadar.canReuseBroadphaseCache(50L, 51L, 1.0, 64.0, 2.0, 1.0, 64.0, 2.0, 48.0, 32.0));
        assertFalse(EntityRadar.canReuseBroadphaseCache(50L, 50L, 1.0, 64.0, 2.0, 1.0, 64.0, 2.0, 32.0, 48.0));
        assertFalse(EntityRadar.canReuseBroadphaseCache(50L, 50L, 1.0, 64.0, 2.0, 1.5, 64.0, 2.0, 48.0, 32.0));

        // Fast AABB-vs-sphere broadphase check
        assertTrue(EntityRadar.aabbIntersectsSphere(0, 0, 0, 2, 2, 2, 1, 1, 1, 1.0));
        assertTrue(EntityRadar.aabbIntersectsSphere(3, 0, 0, 5, 2, 2, 0, 1, 1, 9.0));
        assertFalse(EntityRadar.aabbIntersectsSphere(3.1, 0, 0, 5, 2, 2, 0, 1, 1, 9.0));
    }

    @Test
    void sceneClassifiersPreserveMixedCaseAndTrimmedSemantics() {
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("  MINECRAFT:Glass_Pane  "));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("create:oak_window"));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("MINECRAFT:SPYGLASS"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("  CREATE:Mechanical_Press "));
        assertFalse(CompanionSceneAnalyzer.isMachineBlockId("minecraft:stained_glass"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("  AE2:Crafting_Terminal "));
        assertTrue(CompanionSceneAnalyzer.isFoliageOrFlowerBlockId("  MINECRAFT:Cherry_Leaves "));
    }

    // -------------------------------------------------------------------------
    // 3. Sharper HazardAnalyzer: Lava, Void, Creeper, Projectile, Falling Block
    // -------------------------------------------------------------------------

    @Test
    void hazardAnalyzerSharpLavaDetectionIncludesModdedMoltenFluidsWithoutFalsePositives() {
        assertTrue(HazardAnalyzer.isLavaId("minecraft:lava"));
        assertTrue(HazardAnalyzer.isLavaId("minecraft:flowing_lava"));
        assertTrue(HazardAnalyzer.isLavaId("minecraft:lava_cauldron"));
        assertTrue(HazardAnalyzer.isLavaId("tconstruct:molten_iron"));
        assertTrue(HazardAnalyzer.isLavaId("tconstruct:blazing_blood"));
        assertTrue(HazardAnalyzer.isLavaId("create:blaze_lava"));
        assertTrue(HazardAnalyzer.isLavaId("mekanism:liquid_lava"));

        // Decorative/solid blocks must NOT be misclassified as fluid lava
        assertFalse(HazardAnalyzer.isLavaId("minecraft:magma_block"));
        assertFalse(HazardAnalyzer.isLavaId("decor:lava_lamp"));
        assertFalse(HazardAnalyzer.isLavaId("mod:molten_core_block"));
        assertFalse(HazardAnalyzer.isLavaId("mod:molten_stone_bricks"));
        assertFalse(HazardAnalyzer.isLavaId("mod:molten_ingot"));
        assertFalse(HazardAnalyzer.isLavaId("minecraft:stone"));
    }

    @Test
    void hazardAnalyzerSharpVoidThinFloorAndEdgeDetection() {
        // 1. Open void below minY
        List<String> voidDrop = HazardAnalyzer.evaluateVoidAndDropRisk(
                -58, -64, 16, true, false, 0, 0, false, 0, false);
        assertTrue(voidDrop.contains("VOID_BELOW"));

        // 2. Shallow drop straight into lava (2 air blocks over lava -> LAVA_BELOW!)
        List<String> lavaBelow = HazardAnalyzer.evaluateVoidAndDropRisk(
                30, -64, 2, false, true, 0, 0, false, 0, false);
        assertTrue(lavaBelow.contains("LAVA_BELOW"));

        // 3. 1-block-thin floor bridge over deep chasm -> UNDERFOOT_DROP
        List<String> thinBridge = HazardAnalyzer.evaluateVoidAndDropRisk(
                64, -64, 0, false, false, 1, 14, true, 0, false);
        assertTrue(thinBridge.contains("UNDERFOOT_DROP"));

        // 4. 1-block-thin floor right above world bottom -> VOID_BELOW
        List<String> nearMinYBridge = HazardAnalyzer.evaluateVoidAndDropRisk(
                -62, -64, 0, false, false, 1, 16, true, 0, false);
        assertTrue(nearMinYBridge.contains("VOID_BELOW"));

        // 5. Standing on solid thick ground right next to a void/lava step-off -> VOID_EDGE
        List<String> voidEdge = HazardAnalyzer.evaluateVoidAndDropRisk(
                64, -64, 0, false, false, 0, 0, false, 12, true);
        assertEquals(List.of("VOID_EDGE"), voidEdge);

        // 6. Normal safe solid ground -> empty
        List<String> safeGround = HazardAnalyzer.evaluateVoidAndDropRisk(
                64, -64, 0, false, false, 1, 0, false, 1, false);
        assertTrue(safeGround.isEmpty());
    }

    @Test
    void hazardAnalyzerSharpCreeperFuseAndProximityDetection() {
        // Fusing normal creeper
        HazardAnalyzer.CreeperThreat fusing = HazardAnalyzer.evaluateCreeperHazard(
                3.5, false, false, 1, 0.5f, 0.0);
        assertNotNull(fusing);
        assertEquals("CREEPER_FUSE", fusing.code());
        assertEquals(7.0, fusing.blastRadius(), EPS);
        assertTrue(fusing.insideBlastRadius());
        assertEquals(0.75, fusing.estimatedFuseSec(), 0.02);
        assertTrue(fusing.imminent());

        // Charged/powered creeper has doubled blast radius (12m) & detects non-fusing proximity at 8.5m
        HazardAnalyzer.CreeperThreat poweredProx = HazardAnalyzer.evaluateCreeperHazard(
                8.5, true, false, -1, 0.0f, 0.05);
        assertNotNull(poweredProx);
        assertEquals("CREEPER_PROXIMITY", poweredProx.code());
        assertEquals(12.0, poweredProx.blastRadius(), EPS);
        assertTrue(poweredProx.insideBlastRadius());

        // Non-fusing normal creeper actively closing in at 6.5m -> detected BEFORE hissing!
        HazardAnalyzer.CreeperThreat closing = HazardAnalyzer.evaluateCreeperHazard(
                6.5, false, false, -1, 0.0f, 0.14);
        assertNotNull(closing);
        assertEquals("CREEPER_PROXIMITY", closing.code());
        assertTrue(closing.insideBlastRadius());

        // Distant idle creeper -> no alert
        assertNull(HazardAnalyzer.evaluateCreeperHazard(14.0, false, false, -1, 0.0f, 0.0));
    }

    @Test
    void hazardAnalyzerSharpBallisticAndExplosiveProjectileDetection() {
        // 1. Arcing skeleton arrow shot upward (+vy) from 16 blocks away, dropping onto player at (0, 65, 0)
        // Arrow physics: x(t) ~ 16 - 1.0*t, y(t) ~ 65 + 0.42*t - 0.5*0.05*t^2 -> at t=16, x=0, y=65+6.72-6.4=65.32!
        HazardAnalyzer.ProjectileThreat arcingArrow = HazardAnalyzer.evaluateProjectileHazard(
                16.0, 65.0, 0.0,
                -1.0, 0.42, 0.0,
                0.0, 65.0, 0.0,
                0.05, 0.99, HazardAnalyzer.PROJECTILE_STD_HIT_RADIUS, false);
        assertNotNull(arcingArrow, "Ballistic simulation must catch arcing arrow that linear tangent misses");
        assertEquals("INCOMING_PROJECTILE", arcingArrow.code());
        assertFalse(arcingArrow.explosive());
        assertTrue(arcingArrow.etaTicks() >= 14 && arcingArrow.etaTicks() <= 19, "etaTicks=" + arcingArrow.etaTicks());
        assertTrue(arcingArrow.missDistance() <= HazardAnalyzer.PROJECTILE_STD_HIT_RADIUS);

        // 2. Fast high-velocity round (3.5 blocks/tick) must NOT tunnel past target hitbox
        HazardAnalyzer.ProjectileThreat fastShot = HazardAnalyzer.evaluateProjectileHazard(
                14.0, 65.0, 0.0,
                -3.5, 0.0, 0.0,
                0.0, 65.0, 0.0,
                0.01, 0.99, HazardAnalyzer.PROJECTILE_STD_HIT_RADIUS, false);
        assertNotNull(fastShot, "Segment sweep must prevent high-speed projectile tunneling");
        assertEquals("INCOMING_PROJECTILE", fastShot.code());
        assertTrue(fastShot.etaSec() <= 0.3);

        // 3. Zero-gravity explosive Ghast fireball passing 2.0m away (inside explosive blast radius 2.75m)
        HazardAnalyzer.ProjectileThreat fireball = HazardAnalyzer.evaluateProjectileHazard(
                20.0, 67.0, 0.0,
                -1.0, 0.0, 0.0,
                0.0, 65.0, 0.0,
                0.0, 1.0, HazardAnalyzer.PROJECTILE_EXPLOSIVE_HIT_RADIUS, true);
        assertNotNull(fireball);
        assertEquals("EXPLOSIVE_PROJECTILE", fireball.code());
        assertTrue(fireball.explosive());
        assertEquals(1.0, fireball.etaSec(), 0.05);
        assertEquals(95, HazardAnalyzer.riskWeight(fireball.code()));

        // 4. Stationary/grounded arrow & receding projectile must return null
        assertNull(HazardAnalyzer.evaluateProjectileHazard(
                5.0, 65.0, 0.0, 0.0, 0.0, 0.0,
                0.0, 65.0, 0.0, 0.05, 0.99, 1.45, false));
        assertNull(HazardAnalyzer.evaluateProjectileHazard(
                5.0, 65.0, 0.0, 1.5, 0.1, 0.0,
                0.0, 65.0, 0.0, 0.05, 0.99, 1.45, false));
    }

    @Test
    void hazardAnalyzerSharpHighAltitudeFallingAnvilAndDripstoneDetection() {
        // 1. Anvil falling from 20 blocks overhead (previously missed by 8m distance cap!)
        HazardAnalyzer.FallingBlockThreat anvil = HazardAnalyzer.evaluateFallingBlockImpact(
                10.2, 85.0, -4.1,
                0.0, -0.2, 0.0,
                10.0, 65.0, -4.0,
                "minecraft:anvil");
        assertNotNull(anvil);
        assertEquals("FALLING_ANVIL_IMPACT", anvil.code());
        assertEquals(90, HazardAnalyzer.riskWeight(anvil.code()));
        assertTrue(anvil.fallHeight() >= 19.5);
        assertTrue(anvil.etaSec() > 0.5 && anvil.etaSec() < 2.5);

        // 2. Pointed dripstone stalactite falling from 16 blocks up
        HazardAnalyzer.FallingBlockThreat dripstone = HazardAnalyzer.evaluateFallingBlockImpact(
                10.0, 81.0, -4.0,
                0.0, -0.1, 0.0,
                10.0, 65.0, -4.0,
                "minecraft:pointed_dripstone");
        assertNotNull(dripstone);
        assertEquals("FALLING_DRIPSTONE_IMPACT", dripstone.code());
        assertEquals(85, HazardAnalyzer.riskWeight(dripstone.code()));

        // 3. Gravel falling directly overhead
        HazardAnalyzer.FallingBlockThreat gravel = HazardAnalyzer.evaluateFallingBlockImpact(
                10.0, 70.0, -4.0,
                0.0, -0.1, 0.0,
                10.0, 65.0, -4.0,
                "minecraft:gravel");
        assertNotNull(gravel);
        assertEquals("OVERHEAD_FALLING_BLOCK", gravel.code());

        // 4. Off-column anvil misses player -> null
        assertNull(HazardAnalyzer.evaluateFallingBlockImpact(
                14.0, 80.0, -4.0,
                0.0, -0.2, 0.0,
                10.0, 65.0, -4.0,
                "minecraft:anvil"));

        // 5. Block already below player head -> null
        assertNull(HazardAnalyzer.evaluateFallingBlockImpact(
                10.0, 62.0, -4.0,
                0.0, -0.5, 0.0,
                10.0, 65.0, -4.0,
                "minecraft:anvil"));
    }

    // -------------------------------------------------------------------------
    // 4. RaycastInspector compiled NBT path cache & allocation hygiene
    // -------------------------------------------------------------------------

    @Test
    void raycastCompiledNbtPathCacheHandlesSimpleComplexAndInvalidPaths() {
        CompoundTag root = new CompoundTag();
        root.putInt("SimpleEnergy", 9001);
        ListTag items = new ListTag();
        CompoundTag slot0 = new CompoundTag();
        slot0.putString("id", "minecraft:diamond");
        items.add(slot0);
        root.put("Items", items);

        // Simple single-key fast path
        Tag simple = RaycastInspector.queryNbtPath(root, "SimpleEnergy");
        assertInstanceOf(IntTag.class, simple);
        assertEquals(9001, ((IntTag) simple).value());

        // Repeated complex path hits compiled cache consistently
        for (int i = 0; i < 10; i++) {
            Tag itemId = RaycastInspector.queryNbtPath(root, "Items[0].id");
            assertInstanceOf(StringTag.class, itemId);
            assertEquals("minecraft:diamond", ((StringTag) itemId).value());
            assertNull(RaycastInspector.queryNbtPath(root, "Items..broken"));
        }

        // Cache clear does not break subsequent lookups
        RaycastInspector.clearCompiledPathCache();
        assertSame(root, RaycastInspector.queryNbtPath(root, "$"));
        assertEquals("minecraft:diamond",
                ((StringTag) RaycastInspector.queryNbtPath(root, "$.Items[-1].id")).value());
    }

    @Test
    void hotBroadphaseAndCachedNbtQueriesAreZeroAllocationAfterWarmup() {
        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (!(base instanceof com.sun.management.ThreadMXBean sun) || !sun.isThreadAllocatedMemorySupported()) {
            return;
        }
        if (!sun.isThreadAllocatedMemoryEnabled()) {
            sun.setThreadAllocatedMemoryEnabled(true);
        }

        CompoundTag root = new CompoundTag();
        root.putInt("Energy", 5000);
        ListTag items = new ListTag();
        CompoundTag slot0 = new CompoundTag();
        slot0.putString("id", "minecraft:iron_ingot");
        items.add(slot0);
        root.put("Items", items);

        // Warmup past HotSpot C2 compile threshold & populate compiled NBT path cache
        long sink = 0L;
        for (int i = 0; i < 20_000; i++) {
            double t1 = CompanionSceneAnalyzer.intersectRayAabb(0, 2, 5, 1, 0, 0, 2, 1, 4, 4, 3, 6, 20);
            double t2 = RaycastInspector.intersectRayAabb(0, 2, 5, 1, 0, 0, 2, 1, 4, 4, 3, 6, 20);
            boolean hit = EntityRadar.aabbIntersectsSphere(2, 1, 4, 4, 3, 6, 0, 2, 5, 9.0);
            double eta = EntityRadar.computeProjectileEtaSeconds(10, 0, 0, 1, 0, 0, 1.5);
            HazardAnalyzer.ProjectileThreat miss = HazardAnalyzer.evaluateProjectileHazard(
                    10, 65, 0, 1.0, 0.2, 0.0, 0, 65, 0, 0.05, 0.99, 1.45, false);
            Tag nbt1 = RaycastInspector.queryNbtPath(root, "Energy");
            Tag nbt2 = RaycastInspector.queryNbtPath(root, "Items[0].id");
            sink += (long) (t1 + t2 + eta) + (hit ? 1 : 0) + (miss == null ? 0 : 1)
                    + (nbt1 != null ? 1 : 0) + (nbt2 != null ? 1 : 0);
        }

        // Measure 5 windows and take minimum to filter HotSpot safepoint / JIT thread noise
        long minAllocated = Long.MAX_VALUE;
        for (int w = 0; w < 5; w++) {
            long before = sun.getCurrentThreadAllocatedBytes();
            for (int i = 0; i < 10_000; i++) {
                double t1 = CompanionSceneAnalyzer.intersectRayAabb(0, 2, 5, 1, 0, 0, 2, 1, 4, 4, 3, 6, 20);
                double t2 = RaycastInspector.intersectRayAabb(0, 2, 5, 1, 0, 0, 2, 1, 4, 4, 3, 6, 20);
                boolean hit = EntityRadar.aabbIntersectsSphere(2, 1, 4, 4, 3, 6, 0, 2, 5, 9.0);
                double eta = EntityRadar.computeProjectileEtaSeconds(10, 0, 0, 1, 0, 0, 1.5);
                HazardAnalyzer.ProjectileThreat miss = HazardAnalyzer.evaluateProjectileHazard(
                        10, 65, 0, 1.0, 0.2, 0.0, 0, 65, 0, 0.05, 0.99, 1.45, false);
                Tag nbt1 = RaycastInspector.queryNbtPath(root, "Energy");
                Tag nbt2 = RaycastInspector.queryNbtPath(root, "Items[0].id");
                sink += (long) (t1 + t2 + eta) + (hit ? 1 : 0) + (miss == null ? 0 : 1)
                        + (nbt1 != null ? 1 : 0) + (nbt2 != null ? 1 : 0);
            }
            long delta = sun.getCurrentThreadAllocatedBytes() - before;
            if (delta < minAllocated) {
                minAllocated = delta;
            }
        }
        assertTrue(sink != Long.MIN_VALUE);
        assertEquals(0L, minAllocated,
                "Expected 0 bytes allocated across 10,000 hot broadphase & cached NBT lookups, got " + minAllocated);
    }
}
