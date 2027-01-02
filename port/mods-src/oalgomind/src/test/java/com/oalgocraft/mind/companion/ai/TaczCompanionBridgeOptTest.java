package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.CacheStats;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.FireOutcome;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.FireStatus;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.GunAnimationCue;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.GunStaticSpec;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.OperatorInvocationResult;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge.ShooterDataSnapshot;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Supplier;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 optimization &amp; zero-regression test suite for Wave 15 Track 4
 * ({@link TaczCompanionBridge}):
 * <ul>
 *   <li>Verifies ZERO compile-time {@code com.tacz.*}, {@code dev.fbxskins.*}, or client bytecode refs.</li>
 *   <li>Verifies ZERO {@link java.lang.reflect.Field} fields retained on {@link TaczCompanionBridge}
 *       or any inner handle container (100% {@link java.lang.invoke.VarHandle} &amp;
 *       {@link java.lang.invoke.MethodHandle}).</li>
 *   <li>Verifies once-per-class {@link ClassValue} caching across synthetic TaCZ stub classes
 *       ({@code ShooterDataHolder}, {@code IGunOperator}, {@code CommonGunIndex}, {@code GunData},
 *       {@code BulletData}, {@code ExplosionData}, {@code ReloadState}, {@code ReloadState$StateType}).</li>
 *   <li>Verifies reload-safe {@code CommonGunIndex} spec caching (cache hits + instant invalidation
 *       when a new index instance replaces the old one).</li>
 *   <li>Verifies smooth ADS / recoil / reload animation state machine synced cleanly with
 *       {@code combat_rifle_ads}, {@code combat_rifle_recoil}, {@code combat_pistol_ads},
 *       {@code combat_pistol_recoil}, and {@code combat_gun_reload}.</li>
 * </ul>
 */
public class TaczCompanionBridgeOptTest {

    // -------------------------------------------------------------------------
    // Pure-Java Synthetic TaCZ Stubs (ZERO com.tacz.* / dev.fbxskins.* imports)
    // -------------------------------------------------------------------------

    public enum StubReloadStateType {
        NOT_RELOADING(false, false),
        EMPTY_RELOAD_FEEDING(true, false),
        EMPTY_RELOAD_FINISHING(true, true),
        TACTICAL_RELOAD_FEEDING(true, false);

        private final boolean reloading;
        private final boolean finishing;

        StubReloadStateType(boolean reloading, boolean finishing) {
            this.reloading = reloading;
            this.finishing = finishing;
        }

        public boolean isReloading() {
            return reloading;
        }

        public boolean isReloadFinishing() {
            return finishing;
        }
    }

    public static final class StubReloadState {
        private final StubReloadStateType stateType;
        private final long countDown;

        public StubReloadState(StubReloadStateType stateType, long countDown) {
            this.stateType = stateType;
            this.countDown = countDown;
        }

        public StubReloadStateType getStateType() {
            return stateType;
        }

        public long getCountDown() {
            return countDown;
        }
    }

    public enum StubShootResult {
        SUCCESS,
        COOL_DOWN,
        NO_AMMO,
        NOT_DRAW,
        NEED_BOLT,
        IS_RELOADING,
        IS_DRAWING,
        IS_BOLTING,
        IS_SPRINTING,
        OVERHEATED
    }

    public static class StubShooterDataHolder {
        public long baseTimestamp;
        public long shootTimestamp;
        public long drawTimestamp;
        public long boltTimestamp;
        public boolean isBolting;
        public float aimingProgress;
        public long aimingTimestamp;
        public boolean isAiming;
        public long reloadTimestamp;
        public StubReloadStateType reloadStateType = StubReloadStateType.NOT_RELOADING;
        public Supplier<?> currentGunItem;
        public Object currentGunId;
        public float sprintTimeS;
        public long sprintTimestamp;
        public boolean isCrawling;
    }

    public static final class StubShooterDataHolderSubclass extends StubShooterDataHolder {
    }

    public static final class StubPartialShooterDataHolder {
        public long baseTimestamp;
        public boolean isAiming;
        public float aimingProgress;
    }

    public static final class StubGunOperator {
        final StubShooterDataHolder data = new StubShooterDataHolder();
        final AtomicInteger initialCalls = new AtomicInteger();
        final AtomicInteger aimCalls = new AtomicInteger();
        final AtomicInteger reloadCalls = new AtomicInteger();
        final AtomicInteger boltCalls = new AtomicInteger();
        final AtomicInteger shootCalls = new AtomicInteger();
        volatile boolean lastAim;
        volatile float lastPitch;
        volatile float lastYaw;
        volatile long synDrawCoolDown = 0L;
        volatile StubShootResult nextResult = StubShootResult.SUCCESS;

        public void initialData() {
            initialCalls.incrementAndGet();
        }

        public void aim(boolean aiming) {
            aimCalls.incrementAndGet();
            lastAim = aiming;
            data.isAiming = aiming;
        }

        public void reload() {
            reloadCalls.incrementAndGet();
            data.reloadStateType = StubReloadStateType.EMPTY_RELOAD_FEEDING;
        }

        public void bolt() {
            boltCalls.incrementAndGet();
            data.isBolting = true;
        }

        public StubShootResult shoot(Supplier<Float> pitch, Supplier<Float> yaw) {
            shootCalls.incrementAndGet();
            lastPitch = pitch.get();
            lastYaw = yaw.get();
            return nextResult;
        }

        public long getSynDrawCoolDown() {
            return synDrawCoolDown;
        }

        public StubShooterDataHolder getDataHolder() {
            return data;
        }
    }

    public static final class StubExplosionData {
        private final boolean explode;
        private final float radius;

        public StubExplosionData(boolean explode, float radius) {
            this.explode = explode;
            this.radius = radius;
        }

        public boolean isExplode() {
            return explode;
        }

        public float getRadius() {
            return radius;
        }
    }

    public static final class StubBulletData {
        private final float speed;
        private final float gravity;
        private final int pierce;
        private final StubExplosionData explosionData;

        public StubBulletData(float speed, float gravity, int pierce, StubExplosionData explosionData) {
            this.speed = speed;
            this.gravity = gravity;
            this.pierce = pierce;
            this.explosionData = explosionData;
        }

        public float getSpeed() {
            return speed;
        }

        public float getGravity() {
            return gravity;
        }

        public int getPierce() {
            return pierce;
        }

        public StubExplosionData getExplosionData() {
            return explosionData;
        }
    }

    public static final class StubGunData {
        private final int ammoAmount;
        private final int rpm;
        private final float drawTime;
        private final float aimTime;
        private final boolean forceAimExitOnReload;
        private final StubBulletData bulletData;
        final AtomicInteger bulletDataCalls = new AtomicInteger();

        public StubGunData(
                int ammoAmount,
                int rpm,
                float drawTime,
                float aimTime,
                boolean forceAimExitOnReload,
                StubBulletData bulletData
        ) {
            this.ammoAmount = ammoAmount;
            this.rpm = rpm;
            this.drawTime = drawTime;
            this.aimTime = aimTime;
            this.forceAimExitOnReload = forceAimExitOnReload;
            this.bulletData = bulletData;
        }

        public int getAmmoAmount() {
            return ammoAmount;
        }

        public int getRoundsPerMinute() {
            return rpm;
        }

        public float getDrawTime() {
            return drawTime;
        }

        public float getAimTime() {
            return aimTime;
        }

        public boolean isForceAimExitOnReload() {
            return forceAimExitOnReload;
        }

        public StubBulletData getBulletData() {
            bulletDataCalls.incrementAndGet();
            return bulletData;
        }
    }

    public static final class StubCommonGunIndex {
        private final String type;
        private final StubGunData gunData;
        final AtomicInteger gunDataCalls = new AtomicInteger();

        public StubCommonGunIndex(String type, StubGunData gunData) {
            this.type = type;
            this.gunData = gunData;
        }

        public String getType() {
            return type;
        }

        public StubGunData getGunData() {
            gunDataCalls.incrementAndGet();
            return gunData;
        }
    }

    @BeforeEach
    void setUp() {
        TaczCompanionBridge.clearGunSpecCacheForTest();
    }

    @AfterEach
    void tearDown() {
        TaczCompanionBridge.clearGunSpecCacheForTest();
    }

    // -------------------------------------------------------------------------
    // 1. Zero Compile-Time TaCZ / FBX / Client Refs & Zero Retained Field Objects
    // -------------------------------------------------------------------------

    @Test
    void zeroCompileTimeTaczOrFbxRefsAndZeroReflectiveFieldFields() throws Exception {
        Class<?>[] bridgeClasses = TaczCompanionBridge.class.getDeclaredClasses();
        Class<?>[] all = new Class<?>[bridgeClasses.length + 1];
        all[0] = TaczCompanionBridge.class;
        System.arraycopy(bridgeClasses, 0, all, 1, bridgeClasses.length);

        for (Class<?> cls : all) {
            String raw = readClassBytesAsLatin1(cls);
            Assertions.assertFalse(raw.contains("com/tacz"),
                    "Compile-time com/tacz bytecode ref leaked into " + cls.getName());
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "Compile-time dev/fbxskins bytecode ref leaked into " + cls.getName());
            Assertions.assertFalse(raw.contains("net/minecraft/client"),
                    "Client bytecode ref leaked into server bridge class " + cls.getName());

            for (Field f : cls.getDeclaredFields()) {
                Assertions.assertNotEquals(Field.class, f.getType(),
                        "Retained java.lang.reflect.Field found in " + cls.getName() + "." + f.getName()
                                + " — must use VarHandle instead");
                Assertions.assertNotEquals(java.lang.reflect.Method.class, f.getType(),
                        "Retained java.lang.reflect.Method found in " + cls.getName() + "." + f.getName()
                                + " — must use MethodHandle instead");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. ClassValue + VarHandle Once-Per-Class Caching on ShooterDataHolder
    // -------------------------------------------------------------------------

    @Test
    void shooterDataVarHandlesCachedOncePerClassWithFullReadWriteFidelity() {
        StubShooterDataHolder full = new StubShooterDataHolder();
        StubShooterDataHolderSubclass sub = new StubShooterDataHolderSubclass();
        StubPartialShooterDataHolder partial = new StubPartialShooterDataHolder();
        Supplier<String> gunSup = () -> "ak47_stack";

        // Warm once for each class and capture baseline compute counts.
        TaczCompanionBridge.writeShooterDataForTest(
                full, 1000L, 1100L, 1200L, 1300L, true, 0.75F, 1400L, true, 1500L,
                StubReloadStateType.EMPTY_RELOAD_FEEDING, gunSup, "tacz:ak47", 0.25F, 1600L, true);
        TaczCompanionBridge.writeShooterDataForTest(
                sub, 2000L, 2100L, 2200L, 2300L, false, 0.50F, 2400L, true, 2500L,
                StubReloadStateType.NOT_RELOADING, gunSup, "tacz:glock_17", 0.0F, 2600L, false);
        TaczCompanionBridge.writeShooterDataForTest(
                partial, 3000L, 0L, 0L, 0L, false, 0.90F, 0L, true, 0L,
                null, null, null, 0.0F, 0L, false);

        CacheStats afterWarm = TaczCompanionBridge.cacheStatsForTest();

        // Read/write 5,000 hot iterations across all 3 distinct classes -> ZERO new ClassValue computations!
        for (int i = 0; i < 5_000; i++) {
            TaczCompanionBridge.writeShooterDataForTest(
                    full, 1000L + i, 1100L + i, 1200L + i, -1L, (i & 1) == 0,
                    (i % 100) / 100.0F, 1400L + i, true, 1500L + i,
                    StubReloadStateType.TACTICAL_RELOAD_FEEDING, gunSup, "tacz:ak47", 0.0F, 1600L + i, false);
            ShooterDataSnapshot snap = TaczCompanionBridge.readShooterDataForTest(full);
            Assertions.assertEquals(1000L + i, snap.baseTimestamp());
            Assertions.assertEquals(1100L + i, snap.shootTimestamp());
            Assertions.assertEquals(1200L + i, snap.drawTimestamp());
            Assertions.assertEquals(-1L, snap.boltTimestamp());
            Assertions.assertEquals((i & 1) == 0, snap.isBolting());
            Assertions.assertEquals((i % 100) / 100.0F, snap.aimingProgress(), 1e-6F);
            Assertions.assertEquals(1400L + i, snap.aimingTimestamp());
            Assertions.assertTrue(snap.isAiming());
            Assertions.assertEquals(1500L + i, snap.reloadTimestamp());
            Assertions.assertSame(StubReloadStateType.TACTICAL_RELOAD_FEEDING, snap.reloadStateType());
            Assertions.assertSame(gunSup, snap.currentGunItem());
            Assertions.assertEquals("tacz:ak47", snap.currentGunId());
            Assertions.assertEquals(0.0F, snap.sprintTimeS(), 1e-6F);
            Assertions.assertEquals(1600L + i, snap.sprintTimestamp());
            Assertions.assertFalse(snap.isCrawling());

            ShooterDataSnapshot subSnap = TaczCompanionBridge.readShooterDataForTest(sub);
            Assertions.assertEquals(2000L, subSnap.baseTimestamp());
            Assertions.assertEquals("tacz:glock_17", subSnap.currentGunId());

            ShooterDataSnapshot partialSnap = TaczCompanionBridge.readShooterDataForTest(partial);
            Assertions.assertEquals(3000L, partialSnap.baseTimestamp());
            Assertions.assertEquals(0.90F, partialSnap.aimingProgress(), 1e-6F);
            Assertions.assertTrue(partialSnap.isAiming());
        }

        CacheStats afterHotLoop = TaczCompanionBridge.cacheStatsForTest();
        Assertions.assertEquals(afterWarm.shooterDataComputes(), afterHotLoop.shooterDataComputes(),
                "ShooterDataHandles ClassValue must resolve ONCE per class with 0 re-computations on hot loop");
    }

    // -------------------------------------------------------------------------
    // 3. ClassValue + Exact MethodHandle Caching on Operator, ReloadState & GunIndex
    // -------------------------------------------------------------------------

    @Test
    void operatorReloadAndGunIndexMethodHandlesCachedOnceAndSpecCacheReloadSafe() throws Throwable {
        StubGunOperator op = new StubGunOperator();
        op.synDrawCoolDown = 250L;
        op.nextResult = StubShootResult.SUCCESS;

        Supplier<Float> pitchSup = () -> -12.5F;
        Supplier<Float> yawSup = () -> 45.0F;

        OperatorInvocationResult first =
                TaczCompanionBridge.invokeOperatorForTest(op, pitchSup, yawSup, true, true, true, true);
        Assertions.assertSame(StubShootResult.SUCCESS, first.shootResult());
        Assertions.assertEquals("SUCCESS", first.shootResultName());
        Assertions.assertEquals(250L, first.drawCoolDown());
        Assertions.assertSame(op.data, first.dataHolder());
        Assertions.assertEquals(1, op.initialCalls.get());
        Assertions.assertEquals(1, op.aimCalls.get());
        Assertions.assertEquals(1, op.reloadCalls.get());
        Assertions.assertEquals(1, op.boltCalls.get());
        Assertions.assertEquals(1, op.shootCalls.get());
        Assertions.assertEquals(-12.5F, op.lastPitch, 1e-6F);
        Assertions.assertEquals(45.0F, op.lastYaw, 1e-6F);

        CacheStats afterOpWarm = TaczCompanionBridge.cacheStatsForTest();
        for (int i = 0; i < 2_000; i++) {
            OperatorInvocationResult r =
                    TaczCompanionBridge.invokeOperatorForTest(op, pitchSup, yawSup, true, false, false, false);
            Assertions.assertSame(StubShootResult.SUCCESS, r.shootResult());
        }
        Assertions.assertEquals(afterOpWarm.operatorComputes(),
                TaczCompanionBridge.cacheStatsForTest().operatorComputes(),
                "OperatorHandles ClassValue must compute ONCE per operator class");

        // ReloadState & ReloadState$StateType MethodHandle caching
        StubReloadState feeding = new StubReloadState(StubReloadStateType.EMPTY_RELOAD_FEEDING, 400L);
        StubReloadState done = new StubReloadState(StubReloadStateType.NOT_RELOADING, -1L);
        Object rtFeeding = TaczCompanionBridge.extractReloadStateTypeForTest(feeding);
        Assertions.assertSame(StubReloadStateType.EMPTY_RELOAD_FEEDING, rtFeeding);
        Assertions.assertTrue(TaczCompanionBridge.isReloadingStateTypeForTest(rtFeeding));
        Object rtDone = TaczCompanionBridge.extractReloadStateTypeForTest(done);
        Assertions.assertSame(StubReloadStateType.NOT_RELOADING, rtDone);
        Assertions.assertFalse(TaczCompanionBridge.isReloadingStateTypeForTest(rtDone));
        Assertions.assertSame(StubReloadStateType.NOT_RELOADING,
                TaczCompanionBridge.notReloadingConstantForTest(rtFeeding));

        CacheStats afterReloadWarm = TaczCompanionBridge.cacheStatsForTest();
        for (int i = 0; i < 2_000; i++) {
            Assertions.assertTrue(TaczCompanionBridge.isReloadingStateTypeForTest(
                    TaczCompanionBridge.extractReloadStateTypeForTest(feeding)));
        }
        CacheStats afterReloadHot = TaczCompanionBridge.cacheStatsForTest();
        Assertions.assertEquals(afterReloadWarm.reloadStateComputes(), afterReloadHot.reloadStateComputes());
        Assertions.assertEquals(afterReloadWarm.reloadStateTypeComputes(), afterReloadHot.reloadStateTypeComputes());

        // CommonGunIndex -> GunData -> BulletData -> ExplosionData extraction + reload-safe cache
        StubBulletData bulletV1 = new StubBulletData(320.0F, 0.03F, 2, new StubExplosionData(false, 0.0F));
        StubGunData gunDataV1 = new StubGunData(30, 600, 0.45F, 0.22F, true, bulletV1);
        StubCommonGunIndex idxV1 = new StubCommonGunIndex("rifle", gunDataV1);

        GunStaticSpec spec1 = TaczCompanionBridge.extractGunSpecForTest("tacz:ak47", idxV1);
        Assertions.assertEquals("rifle", spec1.gunType());
        Assertions.assertEquals(30, spec1.maxAmmo());
        Assertions.assertEquals(600, spec1.defaultRpm());
        Assertions.assertEquals(0.45F, spec1.drawTimeSec(), 1e-6F);
        Assertions.assertEquals(0.22F, spec1.aimTimeSec(), 1e-6F);
        Assertions.assertTrue(spec1.forceAimExitOnReload());
        Assertions.assertEquals(16.0, spec1.bulletSpeedBlocksPerTick(), 1e-6);
        Assertions.assertEquals(0.03, spec1.bulletGravityPerTickSq(), 1e-6);
        Assertions.assertEquals(2, spec1.bulletPierce());
        Assertions.assertFalse(spec1.explosive());
        Assertions.assertEquals(1, idxV1.gunDataCalls.get());
        Assertions.assertEquals(1, gunDataV1.bulletDataCalls.get());

        CacheStats beforeSpecLoop = TaczCompanionBridge.cacheStatsForTest();
        for (int i = 0; i < 1_000; i++) {
            GunStaticSpec cached = TaczCompanionBridge.extractGunSpecForTest("tacz:ak47", idxV1);
            Assertions.assertSame(spec1, cached, "Repeated inspect must return cached GunStaticSpec instance");
        }
        CacheStats afterSpecLoop = TaczCompanionBridge.cacheStatsForTest();
        Assertions.assertEquals(1, idxV1.gunDataCalls.get(),
                "Cached GunStaticSpec must skip all downstream GunData/BulletData MethodHandle calls");
        Assertions.assertEquals(1, gunDataV1.bulletDataCalls.get());
        Assertions.assertEquals(beforeSpecLoop.gunSpecCacheHits() + 1_000L, afterSpecLoop.gunSpecCacheHits());
        Assertions.assertEquals(beforeSpecLoop.gunIndexComputes(), afterSpecLoop.gunIndexComputes());
        Assertions.assertEquals(beforeSpecLoop.gunDataComputes(), afterSpecLoop.gunDataComputes());
        Assertions.assertEquals(beforeSpecLoop.bulletDataComputes(), afterSpecLoop.bulletDataComputes());
        Assertions.assertEquals(beforeSpecLoop.explosionDataComputes(), afterSpecLoop.explosionDataComputes());

        // Simulate /reload replacing CommonGunIndex with a new instance (e.g. RPG explosive profile)
        StubBulletData bulletV2 = new StubBulletData(100.0F, 0.05F, 1, new StubExplosionData(true, 6.0F));
        StubGunData gunDataV2 = new StubGunData(1, 30, 1.10F, 0.35F, true, bulletV2);
        StubCommonGunIndex idxV2 = new StubCommonGunIndex("rpg", gunDataV2);

        GunStaticSpec spec2 = TaczCompanionBridge.extractGunSpecForTest("tacz:ak47", idxV2);
        Assertions.assertEquals("rpg", spec2.gunType());
        Assertions.assertTrue(spec2.explosive());
        Assertions.assertEquals(6.0F, spec2.explosionRadius(), 1e-6F);
        Assertions.assertEquals(5.0, spec2.bulletSpeedBlocksPerTick(), 1e-6);
    }

    // -------------------------------------------------------------------------
    // 4. Smooth ADS / Recoil / Reload Animation Synchronization State Machine
    // -------------------------------------------------------------------------

    @Test
    void smoothRifleFullAutoAndCooldownNeverStompsRecoilAndReturnsCleanlyToAds() {
        UUID companionId = UUID.randomUUID();
        try {
            // 1. Drawing rifle smoothly ramps ADS progress and plays combat_rifle_ads
            GunAnimationCue draw1 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.DRAWING, "rifle", 600, 0.20F, false, 1000L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, draw1.animationId());
            Assertions.assertEquals(TaczCompanionBridge.ADS_BLEND_SEC, draw1.blendSec(), 1e-6F);
            Assertions.assertTrue(draw1.loop());
            Assertions.assertFalse(draw1.heldForRecoil());
            Assertions.assertTrue(draw1.adsProgress() >= 0.25F && draw1.adsProgress() < 1.0F);

            GunAnimationCue draw2 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.DRAWING, "rifle", 600, 0.20F, false, 1100L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, draw2.animationId());
            Assertions.assertTrue(draw2.adsProgress() > draw1.adsProgress(),
                    "ADS progress should ramp smoothly upward across draw ticks");

            // 2. Shot 1 fires -> crisp combat_rifle_recoil (0.08s blend, non-looping)
            GunAnimationCue shot1 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "rifle", 600, 0.20F, false, 1200L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, shot1.animationId());
            Assertions.assertEquals(TaczCompanionBridge.RECOIL_BLEND_SEC, shot1.blendSec(), 1e-6F);
            Assertions.assertFalse(shot1.loop());
            Assertions.assertEquals(1.0F, shot1.adsProgress(), 1e-6F);

            // 3. Very next tick (50ms later) is COOLDOWN -> MUST NOT stomp recoil back to ADS!
            GunAnimationCue cd1 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.COOLDOWN, "rifle", 600, 0.20F, false, 1250L);
            Assertions.assertEquals("", cd1.animationId(),
                    "COOLDOWN 50ms after FIRED must hold active combat_rifle_recoil instead of stomping it");
            Assertions.assertTrue(cd1.heldForRecoil());

            // 4. Ultra-rapid Shot 2 (100ms after Shot 1 < 160ms min cadence) -> holds recoil mid-kick
            GunAnimationCue shot2 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "rifle", 600, 0.20F, false, 1300L);
            Assertions.assertEquals("", shot2.animationId(),
                    "Consecutive high-RPM round within 160ms cadence must let recoil clip reach peak kick");
            Assertions.assertTrue(shot2.heldForRecoil());

            // 5. Paced Shot 3 (200ms after Shot 1 >= 160ms) -> re-triggers combat_rifle_recoil rhythmically!
            GunAnimationCue shot3 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "rifle", 600, 0.20F, false, 1400L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, shot3.animationId());
            Assertions.assertFalse(shot3.heldForRecoil());

            // 6. After recoil recovery window elapses (1400 + 200 = 1600ms), COOLDOWN smoothly returns to ADS
            GunAnimationCue cdHold = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.COOLDOWN, "rifle", 600, 0.20F, false, 1550L);
            Assertions.assertEquals("", cdHold.animationId());
            Assertions.assertTrue(cdHold.heldForRecoil());

            GunAnimationCue cdAds = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.COOLDOWN, "rifle", 600, 0.20F, false, 1650L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, cdAds.animationId());
            Assertions.assertFalse(cdAds.heldForRecoil());
            Assertions.assertTrue(cdAds.loop());

            // 7. Reload starts -> clears recoil window, lowers ADS to 0, triggers combat_gun_reload (0.20s blend)
            GunAnimationCue reloadStart = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.RELOAD_STARTED, "rifle", 600, 0.20F, false, 1700L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_GUN_RELOAD, reloadStart.animationId());
            Assertions.assertEquals(TaczCompanionBridge.RELOAD_BLEND_SEC, reloadStart.blendSec(), 1e-6F);
            Assertions.assertEquals(0.0F, reloadStart.adsProgress(), 1e-6F);

            GunAnimationCue reloading = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.RELOADING, "rifle", 600, 0.20F, false, 1800L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_GUN_RELOAD, reloading.animationId());
            Assertions.assertTrue(reloading.loop());

            // 8. Explicit immediateShot RPC ALWAYS returns recoil clip even right after a prior shot
            GunAnimationCue rpcShot = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "rifle", 600, 0.20F, true, 1850L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, rpcShot.animationId());
            GunAnimationCue rpcShot2 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "rifle", 600, 0.20F, true, 1880L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, rpcShot2.animationId());
        } finally {
            TaczCompanionBridge.clearState(companionId);
        }
    }

    @Test
    void smoothPistolBoltAndWeaponSwitchResetRecoilCleanly() {
        UUID companionId = UUID.randomUUID();
        try {
            // Pistol semi-auto (240 RPM -> 250ms shot interval, 175ms recoil hold)
            GunAnimationCue pShot = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "tacz:glock_17", 240, 0.18F, false, 0L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_PISTOL_RECOIL, pShot.animationId());

            // At t=100ms, still holding pistol recoil (verifies nowMs=0L first-shot timestamp works too!)
            GunAnimationCue pCdHold = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.COOLDOWN, "tacz:glock_17", 240, 0.18F, false, 100L);
            Assertions.assertEquals("", pCdHold.animationId());
            Assertions.assertTrue(pCdHold.heldForRecoil());

            // At t=200ms (>= 175ms), smoothly blends back into combat_pistol_ads
            GunAnimationCue pCdAds = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.COOLDOWN, "tacz:glock_17", 240, 0.18F, false, 200L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_PISTOL_ADS, pCdAds.animationId());
            Assertions.assertFalse(pCdAds.heldForRecoil());

            // Fire pistol at t=250ms, then IMMEDIATELY switch to rifle at t=300ms -> recoil hold resets immediately!
            GunAnimationCue pShot2 = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "pistol", 240, 0.18F, false, 250L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_PISTOL_RECOIL, pShot2.animationId());

            GunAnimationCue rifleSwitch = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.COOLDOWN, "rifle", 600, 0.24F, false, 300L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, rifleSwitch.animationId(),
                    "Switching pistol -> rifle must immediately clear stale pistol recoil hold");
            Assertions.assertFalse(rifleSwitch.heldForRecoil());

            // Bolt-action sniper (50 RPM -> 280ms recoil hold before bolting ADS stance)
            GunAnimationCue sniperShot = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.FIRED, "sniper", 50, 0.30F, false, 1000L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, sniperShot.animationId());

            GunAnimationCue boltEarly = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.BOLTING, "sniper", 50, 0.30F, false, 1100L);
            Assertions.assertEquals("", boltEarly.animationId());
            Assertions.assertTrue(boltEarly.heldForRecoil());

            GunAnimationCue boltAds = TaczCompanionBridge.resolveSmoothAnimation(
                    companionId, FireStatus.BOLTING, "sniper", 50, 0.30F, false, 1300L);
            Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, boltAds.animationId());
            Assertions.assertFalse(boltAds.heldForRecoil());
        } finally {
            TaczCompanionBridge.clearState(companionId);
        }
    }

    // -------------------------------------------------------------------------
    // 5. Zero-Alloc Classifiers, ADS Ramp & Graceful No-TaCZ Degrade Parity
    // -------------------------------------------------------------------------

    @Test
    void zeroAllocClassifiersAdsRampAndNoTaczSafetyParity() {
        // isTaczGunId parity (trim, mixed-case, non-gun exclusions)
        Assertions.assertTrue(TaczCompanionBridge.isTaczGunId("tacz:modern_kinetic_gun"));
        Assertions.assertTrue(TaczCompanionBridge.isTaczGunId("  TACZ:Modern_Kinetic_Gun  "));
        Assertions.assertTrue(TaczCompanionBridge.isTaczGunId("tacz:custom_gun"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:ammo"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:ammo_box"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:gun_smith_table"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:ammo_storage_diamond"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("minecraft:bow"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId(""));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId(null));

        // isPistolCategory parity + M9 pistol vs M95/M98B sniper distinction
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("pistol"));
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("  PISTOL "));
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("tacz:glock_17"));
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("tacz:deagle"));
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("tacz:m9"));
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("tacz:m9a3"));
        Assertions.assertTrue(TaczCompanionBridge.isPistolCategory("tacz:b93r"));
        Assertions.assertFalse(TaczCompanionBridge.isPistolCategory("rifle"));
        Assertions.assertFalse(TaczCompanionBridge.isPistolCategory("sniper"));
        Assertions.assertFalse(TaczCompanionBridge.isPistolCategory("smg"));
        Assertions.assertFalse(TaczCompanionBridge.isPistolCategory("tacz:ak47"));
        Assertions.assertFalse(TaczCompanionBridge.isPistolCategory("tacz:m95"));
        Assertions.assertFalse(TaczCompanionBridge.isPistolCategory("tacz:m98b"));

        Assertions.assertEquals(TaczCompanionBridge.ANIM_PISTOL_ADS, TaczCompanionBridge.adsAnimationFor("pistol"));
        Assertions.assertEquals(TaczCompanionBridge.ANIM_PISTOL_RECOIL, TaczCompanionBridge.recoilAnimationFor("tacz:m9a3"));
        Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_ADS, TaczCompanionBridge.adsAnimationFor("tacz:m95"));
        Assertions.assertEquals(TaczCompanionBridge.ANIM_RIFLE_RECOIL, TaczCompanionBridge.recoilAnimationFor("rifle"));
        Assertions.assertEquals(TaczCompanionBridge.ANIM_GUN_RELOAD, TaczCompanionBridge.reloadAnimation());

        // Smooth ADS progress ramp bounds & NaN safety
        float p = 0.0F;
        for (int i = 0; i < 6; i++) {
            float next = TaczCompanionBridge.stepAdsProgress(p, true, 0.05F, 0.20F);
            Assertions.assertTrue(next >= p && next <= 1.0F);
            p = next;
        }
        Assertions.assertEquals(1.0F, p, 1e-6F);
        float lowered = TaczCompanionBridge.stepAdsProgress(1.0F, false, 0.05F, 0.20F);
        Assertions.assertTrue(lowered < 1.0F && lowered >= 0.0F);
        Assertions.assertEquals(0.25F, TaczCompanionBridge.stepAdsProgress(Float.NaN, true, 0.05F, 0.20F), 1e-6F);

        // Recommended blends match CompanionAnimationController
        Assertions.assertEquals(0.08F, TaczCompanionBridge.recommendedBlendSecFor(FireStatus.FIRED), 1e-6F);
        Assertions.assertEquals(0.18F, TaczCompanionBridge.recommendedBlendSecFor(FireStatus.DRAWING), 1e-6F);
        Assertions.assertEquals(0.18F, TaczCompanionBridge.recommendedBlendSecFor(FireStatus.COOLDOWN), 1e-6F);
        Assertions.assertEquals(0.20F, TaczCompanionBridge.recommendedBlendSecFor(FireStatus.RELOAD_STARTED), 1e-6F);
        Assertions.assertEquals(0.20F, TaczCompanionBridge.recommendedBlendSecFor(FireStatus.RELOADING), 1e-6F);
        Assertions.assertEquals(0.0F, TaczCompanionBridge.recommendedBlendSecFor(FireStatus.OUT_OF_AMMO), 1e-6F);

        // Scoring parity across whitespace/mixed case
        Assertions.assertEquals(
                TaczCompanionBridge.scoreTaczGunCandidate(true, true, false, 30, 60, "rifle"),
                TaczCompanionBridge.scoreTaczGunCandidate(true, true, false, 30, 60, "  RIFLE "),
                1e-9);
        Assertions.assertTrue(
                TaczCompanionBridge.scoreTaczGunCandidate(true, true, false, 30, 60, "rifle")
                        > TaczCompanionBridge.scoreTaczGunCandidate(true, true, false, 30, 60, "pistol"));

        // Graceful no-TaCZ safety
        Assertions.assertFalse(TaczCompanionBridge.isTaczLoaded());
        FireOutcome nullOutcome = TaczCompanionBridge.aimReloadAndFire(null, null, 0.0F, 0.0F, true);
        Assertions.assertEquals(FireStatus.FAILED, nullOutcome.status());
        Assertions.assertFalse(TaczCompanionBridge.triggerReload(null, null));
        Assertions.assertDoesNotThrow(() -> TaczCompanionBridge.tickActiveGunState(null, null));
        Assertions.assertDoesNotThrow(() -> TaczCompanionBridge.stopAiming(null, null));
    }

    private static String readClassBytesAsLatin1(Class<?> cls) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream is = cls.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(is, "Could not locate class resource " + resource);
            return new String(is.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
    }
}
