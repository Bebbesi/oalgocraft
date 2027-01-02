package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.invoke.VarHandle;
import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.util.FakePlayer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure server-safe, 100% {@link MethodHandle}/{@link VarHandle}/{@link ClassValue}-backed bridge
 * allowing {@link OalgoCompanionEntity} to detect, inspect, aim, reload, bolt-cycle, and fire real
 * TaCZ firearms ({@code tacz:modern_kinetic_gun} / {@code com.tacz.guns.api.item.IGun}) using the
 * companion's {@link FakePlayer} without ANY compile-time TaCZ or FBXCraft dependency.
 *
 * <p>All reflected TaCZ method and field handles are resolved ONCE per class via {@link ClassValue}
 * and static initialization, adapted to exact primitive/erased {@link MethodType}s for zero-boxing
 * {@code invokeExact} calls and direct {@link VarHandle} field access. When TaCZ is absent
 * (including standalone JUnit runs or servers without TaCZ installed), every method degrades
 * gracefully without ever throwing {@link NoClassDefFoundError} or {@link LinkageError}.</p>
 */
public final class TaczCompanionBridge {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    private static final MethodHandles.Lookup PUBLIC_LOOKUP = MethodHandles.publicLookup();

    public static final String ANIM_RIFLE_ADS = "combat_rifle_ads";
    public static final String ANIM_RIFLE_RECOIL = "combat_rifle_recoil";
    public static final String ANIM_PISTOL_ADS = "combat_pistol_ads";
    public static final String ANIM_PISTOL_RECOIL = "combat_pistol_recoil";
    public static final String ANIM_GUN_RELOAD = "combat_gun_reload";

    /** Smooth blend durations aligned with {@link CompanionAnimationController} clip metadata. */
    public static final float ADS_BLEND_SEC = 0.18F;
    public static final float RECOIL_BLEND_SEC = 0.08F;
    public static final float RELOAD_BLEND_SEC = 0.20F;
    public static final float DEFAULT_PISTOL_AIM_TIME_SEC = 0.18F;
    public static final float DEFAULT_RIFLE_AIM_TIME_SEC = 0.24F;
    /** Maximum recoil hold window (ms) before COOLDOWN/BOLTING transitions smoothly back to ADS. */
    public static final long PISTOL_RECOIL_HOLD_MS = 240L;
    public static final long RIFLE_RECOIL_HOLD_MS = 280L;
    /** Minimum cadence (ms) between automatic recoil re-triggers so recoil clears its 80ms blend-in. */
    public static final long PISTOL_MIN_RECOIL_RETRIGGER_MS = 140L;
    public static final long RIFLE_MIN_RECOIL_RETRIGGER_MS = 160L;
    private static final float LOOPING_ADS_TTL_SEC = 2.5F;

    public static final double DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK = 12.0;
    public static final double DEFAULT_BULLET_GRAVITY_PER_TICK_SQ = 0.025;
    /** Forward muzzle offset placing FakePlayer bullet spawn outside the companion's 0.6x1.8x0.6 AABB. */
    public static final double MUZZLE_FORWARD_OFFSET = 0.68;
    public static final double MUZZLE_MAX_OFFSET = 1.10;
    private static final double MUZZLE_WALL_BACKOFF = 0.12;
    private static final long BASE_TIMESTAMP_WARMUP_MS = 5_000L;
    private static final int MAX_GUN_SPEC_CACHE_ENTRIES = 512;

    private static final String[] NON_GUN_TACZ_PATHS = {
            "ammo", "ammo_box", "attachment", "gun_smith_table", "ammo_workbench",
            "workbench_a", "workbench_b", "workbench_c", "target", "statue",
            "target_minecart", "ammo_storage", "ammo_storage_gold", "ammo_storage_diamond"
    };

    private static final String[] PISTOL_KEYWORDS = {
            "pistol", "handgun", "revolver", "glock", "deagle", "desert_eagle",
            "m1911", "beretta", "b93r", "p320", "cz75", "usp", "makarov", "tt33"
    };

    // Exact adapted MethodTypes (zero runtime boxing / adaptation on invokeExact).
    private static final MethodType MT_OBJ_STACK = MethodType.methodType(Object.class, ItemStack.class);
    private static final MethodType MT_OBJ_OBJ_STACK = MethodType.methodType(Object.class, Object.class, ItemStack.class);
    private static final MethodType MT_INT_OBJ_STACK = MethodType.methodType(int.class, Object.class, ItemStack.class);
    private static final MethodType MT_BOOL_OBJ_STACK = MethodType.methodType(boolean.class, Object.class, ItemStack.class);
    private static final MethodType MT_BOOL_OBJ_STACK_STACK =
            MethodType.methodType(boolean.class, Object.class, ItemStack.class, ItemStack.class);
    private static final MethodType MT_BOOL_OBJ_LIVING_STACK_BOOL =
            MethodType.methodType(boolean.class, Object.class, LivingEntity.class, ItemStack.class, boolean.class);
    private static final MethodType MT_BOOL_OBJ_LIVING_STACK =
            MethodType.methodType(boolean.class, Object.class, LivingEntity.class, ItemStack.class);
    private static final MethodType MT_OBJ_OBJ_OBJ_STACK_LIVING =
            MethodType.methodType(Object.class, Object.class, Object.class, ItemStack.class, LivingEntity.class);
    private static final MethodType MT_BOOL_OBJ_OBJ_STACK_LIVING =
            MethodType.methodType(boolean.class, Object.class, Object.class, ItemStack.class, LivingEntity.class);
    private static final MethodType MT_VOID_OBJ_OBJ_STACK_LIVING =
            MethodType.methodType(void.class, Object.class, Object.class, ItemStack.class, LivingEntity.class);
    private static final MethodType MT_OBJ_LIVING = MethodType.methodType(Object.class, LivingEntity.class);
    private static final MethodType MT_VOID_OBJ = MethodType.methodType(void.class, Object.class);
    private static final MethodType MT_VOID_OBJ_SUP = MethodType.methodType(void.class, Object.class, Supplier.class);
    private static final MethodType MT_VOID_OBJ_BOOL = MethodType.methodType(void.class, Object.class, boolean.class);
    private static final MethodType MT_OBJ_OBJ_SUP_SUP =
            MethodType.methodType(Object.class, Object.class, Supplier.class, Supplier.class);
    private static final MethodType MT_LONG_OBJ = MethodType.methodType(long.class, Object.class);
    private static final MethodType MT_OBJ_OBJ = MethodType.methodType(Object.class, Object.class);
    private static final MethodType MT_BOOL_OBJ = MethodType.methodType(boolean.class, Object.class);
    private static final MethodType MT_INT_OBJ = MethodType.methodType(int.class, Object.class);
    private static final MethodType MT_FLOAT_OBJ = MethodType.methodType(float.class, Object.class);
    private static final MethodType MT_DOUBLE_OBJ = MethodType.methodType(double.class, Object.class);
    private static final MethodType MT_OBJ_IDENT = MethodType.methodType(Object.class, Identifier.class);
    private static final MethodType MT_LONG_NOARG = MethodType.methodType(long.class);

    // Instrumentation counters verifying once-per-class ClassValue resolution in unit tests.
    private static final AtomicLong SHOOTER_DATA_COMPUTES = new AtomicLong();
    private static final AtomicLong OPERATOR_COMPUTES = new AtomicLong();
    private static final AtomicLong GUN_INDEX_COMPUTES = new AtomicLong();
    private static final AtomicLong GUN_DATA_COMPUTES = new AtomicLong();
    private static final AtomicLong BULLET_DATA_COMPUTES = new AtomicLong();
    private static final AtomicLong EXPLOSION_DATA_COMPUTES = new AtomicLong();
    private static final AtomicLong RELOAD_STATE_COMPUTES = new AtomicLong();
    private static final AtomicLong RELOAD_STATE_TYPE_COMPUTES = new AtomicLong();
    private static final AtomicLong GUN_SPEC_CACHE_HITS = new AtomicLong();
    private static final AtomicLong GUN_SPEC_CACHE_MISSES = new AtomicLong();

    // Loaded once before any ClassValue computes so findVirtual/findVarHandle ALWAYS receive exact TaCZ types
    // (avoiding Class.getMethod/getField scanning unrelated fields/methods on classes referencing optional deps).
    private static final TaczClassRefs TACZ_CLASSES = new TaczClassRefs();

    // Per-class ClassValue caches for reflected TaCZ MethodHandles & VarHandles (computed ONCE per Class<?>).
    private static final ClassValue<ShooterDataHandles> SHOOTER_DATA_CACHE = new ClassValue<>() {
        @Override
        protected ShooterDataHandles computeValue(Class<?> type) {
            SHOOTER_DATA_COMPUTES.incrementAndGet();
            return new ShooterDataHandles(type, TACZ_CLASSES.reloadStateTypeClass);
        }
    };

    private static final ClassValue<OperatorHandles> OPERATOR_CACHE = new ClassValue<>() {
        @Override
        protected OperatorHandles computeValue(Class<?> type) {
            OPERATOR_COMPUTES.incrementAndGet();
            return new OperatorHandles(type, TACZ_CLASSES.shootResultClass, TACZ_CLASSES.shooterDataHolderClass);
        }
    };

    private static final ClassValue<GunIndexHandles> GUN_INDEX_CACHE = new ClassValue<>() {
        @Override
        protected GunIndexHandles computeValue(Class<?> type) {
            GUN_INDEX_COMPUTES.incrementAndGet();
            return new GunIndexHandles(type, TACZ_CLASSES.gunDataClass);
        }
    };

    private static final ClassValue<GunDataHandles> GUN_DATA_CACHE = new ClassValue<>() {
        @Override
        protected GunDataHandles computeValue(Class<?> type) {
            GUN_DATA_COMPUTES.incrementAndGet();
            return new GunDataHandles(type, TACZ_CLASSES.bulletDataClass);
        }
    };

    private static final ClassValue<BulletDataHandles> BULLET_DATA_CACHE = new ClassValue<>() {
        @Override
        protected BulletDataHandles computeValue(Class<?> type) {
            BULLET_DATA_COMPUTES.incrementAndGet();
            return new BulletDataHandles(type, TACZ_CLASSES.explosionDataClass);
        }
    };

    private static final ClassValue<ExplosionDataHandles> EXPLOSION_DATA_CACHE = new ClassValue<>() {
        @Override
        protected ExplosionDataHandles computeValue(Class<?> type) {
            EXPLOSION_DATA_COMPUTES.incrementAndGet();
            return new ExplosionDataHandles(type);
        }
    };

    private static final ClassValue<ReloadStateHandles> RELOAD_STATE_CACHE = new ClassValue<>() {
        @Override
        protected ReloadStateHandles computeValue(Class<?> type) {
            RELOAD_STATE_COMPUTES.incrementAndGet();
            return new ReloadStateHandles(type, TACZ_CLASSES.reloadStateTypeClass);
        }
    };

    private static final ClassValue<ReloadStateTypeHandles> RELOAD_STATE_TYPE_CACHE = new ClassValue<>() {
        @Override
        protected ReloadStateTypeHandles computeValue(Class<?> type) {
            RELOAD_STATE_TYPE_COMPUTES.incrementAndGet();
            return new ReloadStateTypeHandles(type);
        }
    };

    private static final ConcurrentHashMap<UUID, CompanionGunState> STATES = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, CachedGunSpec> GUN_SPEC_CACHE = new ConcurrentHashMap<>();
    private static volatile TaczApiHandles cachedHandles;

    private TaczCompanionBridge() {
    }

    /**
     * Normalized outcome status for a server-side TaCZ firearm step.
     */
    public enum FireStatus {
        FIRED,
        RELOAD_STARTED,
        RELOADING,
        DRAWING,
        BOLTING,
        COOLDOWN,
        OUT_OF_AMMO,
        OVERHEATED,
        NOT_LOADED,
        NOT_A_GUN,
        FAILED
    }

    /**
     * Resolved smooth ADS / recoil / reload animation cue synced to FBXCraft's upper-body clips
     * ({@code combat_rifle_ads}, {@code combat_rifle_recoil}, {@code combat_pistol_ads},
     * {@code combat_pistol_recoil}, {@code combat_gun_reload}).
     */
    public record GunAnimationCue(
            String animationId,
            float blendSec,
            boolean loop,
            float adsProgress,
            boolean heldForRecoil
    ) {
        public GunAnimationCue {
            animationId = animationId == null ? "" : animationId;
            blendSec = Float.isFinite(blendSec) && blendSec >= 0.0F ? blendSec : 0.0F;
            adsProgress = clampUnit(adsProgress);
        }
    }

    /**
     * Immutable server-side inspection snapshot for a TaCZ gun stack in the companion's inventory.
     */
    public record TaczGunInfo(
            boolean valid,
            String gunId,
            String gunType,
            int ammoInMag,
            int maxAmmo,
            boolean bulletInBarrel,
            int inventoryAmmo,
            boolean hasCompatibleAmmo,
            boolean reloading,
            boolean bolting,
            boolean overheatLocked,
            double bulletSpeedBlocksPerTick,
            double bulletGravityPerTickSq,
            int rpm,
            float drawTimeSec,
            int bulletPierce,
            boolean explosive,
            float explosionRadius
    ) {
        /** Backwards-compatible 15-arg constructor defaulting pierce/explosive metadata. */
        public TaczGunInfo(
                boolean valid,
                String gunId,
                String gunType,
                int ammoInMag,
                int maxAmmo,
                boolean bulletInBarrel,
                int inventoryAmmo,
                boolean hasCompatibleAmmo,
                boolean reloading,
                boolean bolting,
                boolean overheatLocked,
                double bulletSpeedBlocksPerTick,
                double bulletGravityPerTickSq,
                int rpm,
                float drawTimeSec
        ) {
            this(valid, gunId, gunType, ammoInMag, maxAmmo, bulletInBarrel, inventoryAmmo,
                    hasCompatibleAmmo, reloading, bolting, overheatLocked,
                    bulletSpeedBlocksPerTick, bulletGravityPerTickSq, rpm, drawTimeSec,
                    0, false, 0.0F);
        }

        public static TaczGunInfo invalid() {
            return new TaczGunInfo(
                    false, "", "", 0, 0, false, 0, false, false, false, false,
                    DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK, DEFAULT_BULLET_GRAVITY_PER_TICK_SQ,
                    300, 0.5F, 0, false, 0.0F
            );
        }

        public boolean hasLoadedRound() {
            return ammoInMag > 0 || bulletInBarrel;
        }

        public boolean canFireOrReload() {
            return valid && !overheatLocked && (hasLoadedRound() || hasCompatibleAmmo || inventoryAmmo > 0);
        }

        public boolean isPistol() {
            return isPistolCategory(gunType != null && !gunType.isBlank() ? gunType : gunId);
        }

        public boolean isExplosiveOrRpg() {
            return explosive || "rpg".equalsIgnoreCase(gunType);
        }

        public double safeExplosionClearance() {
            if (!isExplosiveOrRpg()) {
                return 0.0;
            }
            float r = Float.isFinite(explosionRadius) && explosionRadius > 0.0F ? explosionRadius : 4.5F;
            return Math.max(5.0, r + 1.5);
        }

        public String adsAnimation() {
            return adsAnimationFor(gunType != null && !gunType.isBlank() ? gunType : gunId);
        }

        public String recoilAnimation() {
            return recoilAnimationFor(gunType != null && !gunType.isBlank() ? gunType : gunId);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("valid", valid);
            o.addProperty("gunId", gunId);
            o.addProperty("gunType", gunType);
            o.addProperty("ammoInMag", ammoInMag);
            o.addProperty("maxAmmo", maxAmmo);
            o.addProperty("bulletInBarrel", bulletInBarrel);
            o.addProperty("inventoryAmmo", inventoryAmmo);
            o.addProperty("hasCompatibleAmmo", hasCompatibleAmmo);
            o.addProperty("reloading", reloading);
            o.addProperty("bolting", bolting);
            o.addProperty("overheatLocked", overheatLocked);
            o.addProperty("bulletSpeedBlocksPerTick", bulletSpeedBlocksPerTick);
            o.addProperty("bulletGravityPerTickSq", bulletGravityPerTickSq);
            o.addProperty("rpm", rpm);
            o.addProperty("drawTimeSec", drawTimeSec);
            o.addProperty("bulletPierce", bulletPierce);
            o.addProperty("explosive", isExplosiveOrRpg());
            o.addProperty("explosionRadius", explosionRadius);
            return o;
        }
    }

    /**
     * Structured result of attempting to aim, reload, bolt, or fire a TaCZ firearm.
     */
    public record FireOutcome(
            FireStatus status,
            String rawResult,
            String gunId,
            String gunType,
            String animationId,
            int ammoRemaining,
            String message
    ) {
        public FireOutcome {
            status = status == null ? FireStatus.FAILED : status;
            rawResult = rawResult == null ? "" : rawResult;
            gunId = gunId == null ? "" : gunId;
            gunType = gunType == null ? "" : gunType;
            animationId = animationId == null ? "" : animationId;
            message = message == null ? "" : message;
        }

        public boolean fired() {
            return status == FireStatus.FIRED;
        }

        public boolean busyWaiting() {
            return status == FireStatus.RELOAD_STARTED
                    || status == FireStatus.RELOADING
                    || status == FireStatus.DRAWING
                    || status == FireStatus.BOLTING
                    || status == FireStatus.COOLDOWN;
        }

        public boolean outOfAmmoOrUnavailable() {
            return status == FireStatus.OUT_OF_AMMO
                    || status == FireStatus.OVERHEATED
                    || status == FireStatus.NOT_LOADED
                    || status == FireStatus.NOT_A_GUN
                    || status == FireStatus.FAILED;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("status", status.name());
            o.addProperty("fired", fired());
            o.addProperty("rawResult", rawResult);
            o.addProperty("gunId", gunId);
            o.addProperty("gunType", gunType);
            o.addProperty("animationId", animationId);
            o.addProperty("ammoRemaining", ammoRemaining);
            o.addProperty("message", message);
            return o;
        }
    }

    /**
     * Per-companion mutable gun runtime &amp; smooth animation pacing state (synchronized per companion).
     */
    private static final class CompanionGunState {
        volatile String lastDrawnGunId = "";
        volatile String lastGunTypeOrId = "";
        volatile boolean lastGunPistol = false;
        volatile boolean hasLastCategory = false;
        volatile boolean reloadingActive = false;
        volatile boolean boltingActive = false;
        volatile boolean adsActive = false;
        volatile float adsProgress = 0.0F;
        volatile float lastAimTimeSec = DEFAULT_RIFLE_AIM_TIME_SEC;
        volatile long lastStepMs = Long.MIN_VALUE;
        volatile long lastFireMs = Long.MIN_VALUE;
        volatile long lastRecoilTriggerMs = Long.MIN_VALUE;
        volatile long recoilHoldUntilMs = Long.MIN_VALUE;
        volatile long reloadStartedMs = Long.MIN_VALUE;
        volatile String lastEmittedAnimId = "";

        // Reusable zero-alloc per-tick aim suppliers and muzzle scratch buffer (used under synchronized(state)).
        float aimPitch = 0.0F;
        float aimYaw = 0.0F;
        final Supplier<Float> pitchSupplier = () -> this.aimPitch;
        final Supplier<Float> yawSupplier = () -> this.aimYaw;
        final double[] muzzleScratch = new double[6];
        WeakReference<FakePlayer> cachedFpRef = null;
        Supplier<ItemStack> cachedGunSupplier = null;

        Supplier<ItemStack> gunSupplierFor(FakePlayer fp) {
            if (cachedFpRef != null && cachedFpRef.get() == fp && cachedGunSupplier != null) {
                return cachedGunSupplier;
            }
            cachedFpRef = new WeakReference<>(fp);
            cachedGunSupplier = fp::getMainHandItem;
            return cachedGunSupplier;
        }

        void resetRecoilWindow() {
            this.recoilHoldUntilMs = Long.MIN_VALUE;
            this.lastRecoilTriggerMs = Long.MIN_VALUE;
        }
    }

    /**
     * Immutable cached gun-pack static parameters bound to a specific {@code CommonGunIndex} instance
     * via {@link WeakReference} identity so datapack {@code /reload} refreshes automatically.
     */
    record GunStaticSpec(
            String gunType,
            int maxAmmo,
            int defaultRpm,
            float drawTimeSec,
            float aimTimeSec,
            boolean forceAimExitOnReload,
            double bulletSpeedBlocksPerTick,
            double bulletGravityPerTickSq,
            int bulletPierce,
            boolean explosive,
            float explosionRadius
    ) {
        static final GunStaticSpec DEFAULT = new GunStaticSpec(
                "", -1, 300, 0.5F, DEFAULT_RIFLE_AIM_TIME_SEC, false,
                DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK, DEFAULT_BULLET_GRAVITY_PER_TICK_SQ,
                0, false, 0.0F
        );
    }

    private record CachedGunSpec(WeakReference<Object> indexRef, GunStaticSpec spec) {
    }

    // -------------------------------------------------------------------------
    // Pure-Java Static Classifiers & Smooth Animation State Machine (Zero Alloc)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} iff TaCZ runtime API classes ({@code IGun} &amp; {@code IGunOperator})
     * are present on the classpath and resolved cleanly. Never throws when TaCZ is absent.
     */
    public static boolean isTaczLoaded() {
        return handles().available;
    }

    /**
     * Zero-allocation pure-Java item ID detector recognizing TaCZ firearms such as
     * {@code tacz:modern_kinetic_gun} while rejecting TaCZ ammo, ammo boxes, attachments,
     * and workbenches.
     */
    public static boolean isTaczGunId(String itemId) {
        if (itemId == null) {
            return false;
        }
        int len = itemId.length();
        int start = 0;
        while (start < len && itemId.charAt(start) <= ' ') {
            start++;
        }
        int end = len;
        while (end > start && itemId.charAt(end - 1) <= ' ') {
            end--;
        }
        int trimmedLen = end - start;
        if (trimmedLen <= 5 || !itemId.regionMatches(true, start, "tacz:", 0, 5)) {
            return false;
        }
        return isTaczGunPath(itemId, start + 5, end - (start + 5));
    }

    private static boolean isTaczGunId(Identifier key) {
        if (key == null || !"tacz".equals(key.getNamespace())) {
            return false;
        }
        String path = key.getPath();
        return isTaczGunPath(path, 0, path.length());
    }

    private static boolean isTaczGunPath(String s, int pathStart, int pathLen) {
        if (pathLen <= 0) {
            return false;
        }
        if (equalsIgnoreCaseRange(s, pathStart, pathLen, "modern_kinetic_gun")) {
            return true;
        }
        for (int i = 0; i < NON_GUN_TACZ_PATHS.length; i++) {
            if (equalsIgnoreCaseRange(s, pathStart, pathLen, NON_GUN_TACZ_PATHS[i])) {
                return false;
            }
        }
        return endsWithIgnoreCaseRange(s, pathStart, pathLen, "_gun")
                || containsIgnoreCaseRange(s, pathStart, pathLen, "kinetic_gun");
    }

    /**
     * Zero-allocation pure-Java classifier deciding whether a TaCZ gun type (e.g. {@code "pistol"},
     * {@code "rifle"}, {@code "smg"}, {@code "shotgun"}, {@code "sniper"}, {@code "mg"}) or gun ID
     * should use pistol ADS/recoil animations instead of rifle animations.
     */
    public static boolean isPistolCategory(String gunTypeOrId) {
        if (gunTypeOrId == null) {
            return false;
        }
        int len = gunTypeOrId.length();
        int start = 0;
        while (start < len && gunTypeOrId.charAt(start) <= ' ') {
            start++;
        }
        int end = len;
        while (end > start && gunTypeOrId.charAt(end - 1) <= ' ') {
            end--;
        }
        int trimmedLen = end - start;
        if (trimmedLen <= 0) {
            return false;
        }
        // Fast O(1) exact checks for canonical TaCZ CommonGunIndex.getType() values.
        if (equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "pistol")) {
            return true;
        }
        if (equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "rifle")
                || equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "smg")
                || equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "shotgun")
                || equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "sniper")
                || equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "mg")
                || equalsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, "rpg")) {
            return false;
        }
        for (int i = 0; i < PISTOL_KEYWORDS.length; i++) {
            if (containsIgnoreCaseRange(gunTypeOrId, start, trimmedLen, PISTOL_KEYWORDS[i])) {
                return true;
            }
        }
        // Match Beretta M9 / M9A3 without misclassifying Barrett M95 / M98B sniper rifles.
        return containsPistolM9Token(gunTypeOrId, start, end);
    }

    public static String adsAnimationFor(String gunTypeOrId) {
        return isPistolCategory(gunTypeOrId) ? ANIM_PISTOL_ADS : ANIM_RIFLE_ADS;
    }

    public static String recoilAnimationFor(String gunTypeOrId) {
        return isPistolCategory(gunTypeOrId) ? ANIM_PISTOL_RECOIL : ANIM_RIFLE_RECOIL;
    }

    public static String reloadAnimation() {
        return ANIM_GUN_RELOAD;
    }

    /**
     * Returns the recommended smooth FBX crossfade duration (seconds) for a TaCZ firearm state.
     */
    public static float recommendedBlendSecFor(FireStatus status) {
        if (status == null) {
            return 0.0F;
        }
        return switch (status) {
            case FIRED -> RECOIL_BLEND_SEC;
            case RELOAD_STARTED, RELOADING -> RELOAD_BLEND_SEC;
            case DRAWING, BOLTING, COOLDOWN, OVERHEATED -> ADS_BLEND_SEC;
            case OUT_OF_AMMO, NOT_LOADED, NOT_A_GUN, FAILED -> 0.0F;
        };
    }

    /**
     * Advances normalized ADS progress {@code [0.0, 1.0]} smoothly using the weapon's aim-down-sights
     * duration without teleport-snapping or producing {@code NaN}.
     */
    public static float stepAdsProgress(float current, boolean aiming, float dtSec, float aimTimeSec) {
        float base = clampUnit(current);
        float dt = (Float.isFinite(dtSec) && dtSec > 0.0F) ? Math.min(1.0F, dtSec) : 0.05F;
        float aimT = (Float.isFinite(aimTimeSec) && aimTimeSec >= 0.04F) ? aimTimeSec : DEFAULT_RIFLE_AIM_TIME_SEC;
        float delta = dt / aimT;
        return aiming ? Math.min(1.0F, base + delta) : Math.max(0.0F, base - delta * 1.25F);
    }

    /**
     * Computes the recoil visual hold window (ms) during which {@code COOLDOWN}/{@code BOLTING} ticks
     * must NOT stomp an active {@code combat_rifle_recoil} / {@code combat_pistol_recoil} clip back to ADS.
     */
    public static long computeRecoilHoldMs(boolean pistol, int rpm) {
        long maxHold = pistol ? PISTOL_RECOIL_HOLD_MS : RIFLE_RECOIL_HOLD_MS;
        long minHold = pistol ? PISTOL_MIN_RECOIL_RETRIGGER_MS : RIFLE_MIN_RECOIL_RETRIGGER_MS;
        int safeRpm = Math.max(30, rpm);
        long shotIntervalMs = Math.round(60_000.0 / safeRpm);
        // High-RPM full-auto guns hold recoil cleanly through consecutive inter-shot cooldown ticks;
        // slower semi-auto/bolt guns let 70% of the shot interval play recoil (capped at clip kick)
        // before blending cleanly back into ADS.
        if (shotIntervalMs <= minHold) {
            return Math.min(maxHold, Math.max(minHold + 40L, shotIntervalMs * 2L));
        }
        long scaled = Math.round(shotIntervalMs * 0.70);
        return Math.max(minHold, Math.min(maxHold, scaled));
    }

    /**
     * Pure-Java smooth ADS / recoil / reload animation transition resolver keyed by companion UUID.
     * Prevents single-tick {@code COOLDOWN} / {@code BOLTING} stomping of recoil clips, paces
     * ultra-high-RPM automatic recoil re-triggers past the 80 ms blend-in window, cleanly resets
     * timers on pistol&lt;-&gt;rifle weapon swaps, and smoothly lowers ADS during reload.
     */
    public static GunAnimationCue resolveSmoothAnimation(
            UUID companionId,
            FireStatus status,
            String gunTypeOrId,
            int rpm,
            float aimTimeSec,
            boolean immediateShot,
            long nowMs
    ) {
        if (companionId == null) {
            return statelessAnimationCue(status, gunTypeOrId);
        }
        CompanionGunState state = STATES.computeIfAbsent(companionId, k -> new CompanionGunState());
        synchronized (state) {
            return resolveSmoothAnimationState(state, status, gunTypeOrId, rpm, aimTimeSec, immediateShot, nowMs);
        }
    }

    private static GunAnimationCue statelessAnimationCue(FireStatus status, String gunTypeOrId) {
        if (status == null) {
            return new GunAnimationCue("", 0.0F, false, 0.0F, false);
        }
        return switch (status) {
            case FIRED -> new GunAnimationCue(recoilAnimationFor(gunTypeOrId), RECOIL_BLEND_SEC, false, 1.0F, false);
            case RELOAD_STARTED -> new GunAnimationCue(ANIM_GUN_RELOAD, RELOAD_BLEND_SEC, false, 0.0F, false);
            case RELOADING -> new GunAnimationCue(ANIM_GUN_RELOAD, RELOAD_BLEND_SEC, true, 0.0F, false);
            case DRAWING, BOLTING, COOLDOWN, OVERHEATED ->
                    new GunAnimationCue(adsAnimationFor(gunTypeOrId), ADS_BLEND_SEC, true, 1.0F, false);
            case OUT_OF_AMMO, NOT_LOADED, NOT_A_GUN, FAILED ->
                    new GunAnimationCue("", 0.0F, false, 0.0F, false);
        };
    }

    private static GunAnimationCue resolveSmoothAnimationState(
            CompanionGunState state,
            FireStatus status,
            String gunTypeOrId,
            int rpm,
            float aimTimeSec,
            boolean immediateShot,
            long nowMs
    ) {
        boolean pistol = isPistolCategory(gunTypeOrId);
        String adsAnim = pistol ? ANIM_PISTOL_ADS : ANIM_RIFLE_ADS;
        String recoilAnim = pistol ? ANIM_PISTOL_RECOIL : ANIM_RIFLE_RECOIL;
        float resolvedAimTime = (Float.isFinite(aimTimeSec) && aimTimeSec >= 0.04F)
                ? aimTimeSec
                : (pistol ? DEFAULT_PISTOL_AIM_TIME_SEC : DEFAULT_RIFLE_AIM_TIME_SEC);
        float dtSec = (state.lastStepMs != Long.MIN_VALUE && nowMs > state.lastStepMs)
                ? Math.min(0.5F, (nowMs - state.lastStepMs) / 1000.0F)
                : 0.05F;
        state.lastStepMs = nowMs;
        state.lastAimTimeSec = resolvedAimTime;
        state.lastGunTypeOrId = gunTypeOrId == null ? "" : gunTypeOrId;

        // Switching between pistol and rifle immediately drops stale recoil hold so the new stance engages.
        if (state.hasLastCategory && state.lastGunPistol != pistol) {
            state.resetRecoilWindow();
            state.adsProgress = 0.0F;
            state.lastEmittedAnimId = "";
        }
        state.lastGunPistol = pistol;
        state.hasLastCategory = true;

        if (status == null) {
            return new GunAnimationCue("", 0.0F, false, state.adsProgress, false);
        }

        return switch (status) {
            case FIRED -> {
                state.adsActive = true;
                state.adsProgress = 1.0F;
                state.lastFireMs = nowMs;
                long holdMs = computeRecoilHoldMs(pistol, rpm);
                state.recoilHoldUntilMs = nowMs + holdMs;
                long minRetrigger = pistol ? PISTOL_MIN_RECOIL_RETRIGGER_MS : RIFLE_MIN_RECOIL_RETRIGGER_MS;
                boolean shouldTrigger = immediateShot
                        || state.lastRecoilTriggerMs == Long.MIN_VALUE
                        || (nowMs - state.lastRecoilTriggerMs) >= minRetrigger
                        || !recoilAnim.equals(state.lastEmittedAnimId);
                if (shouldTrigger) {
                    state.lastRecoilTriggerMs = nowMs;
                    state.lastEmittedAnimId = recoilAnim;
                    yield new GunAnimationCue(recoilAnim, RECOIL_BLEND_SEC, false, 1.0F, false);
                }
                // Still inside initial recoil kick blend-in on high-RPM full-auto: let recoil peak cleanly.
                yield new GunAnimationCue("", RECOIL_BLEND_SEC, false, 1.0F, true);
            }
            case COOLDOWN, BOLTING, OVERHEATED -> {
                state.adsActive = true;
                state.adsProgress = stepAdsProgress(state.adsProgress, true, dtSec, resolvedAimTime);
                if (state.recoilHoldUntilMs != Long.MIN_VALUE && nowMs < state.recoilHoldUntilMs) {
                    yield new GunAnimationCue("", ADS_BLEND_SEC, true, state.adsProgress, true);
                }
                state.lastEmittedAnimId = adsAnim;
                yield new GunAnimationCue(adsAnim, ADS_BLEND_SEC, true, state.adsProgress, false);
            }
            case DRAWING -> {
                state.adsActive = true;
                state.resetRecoilWindow();
                state.adsProgress = Math.max(0.25F, stepAdsProgress(state.adsProgress, true, dtSec, resolvedAimTime));
                state.lastEmittedAnimId = adsAnim;
                yield new GunAnimationCue(adsAnim, ADS_BLEND_SEC, true, state.adsProgress, false);
            }
            case RELOAD_STARTED -> {
                state.resetRecoilWindow();
                state.reloadStartedMs = nowMs;
                state.adsProgress = 0.0F;
                state.lastEmittedAnimId = ANIM_GUN_RELOAD;
                yield new GunAnimationCue(ANIM_GUN_RELOAD, RELOAD_BLEND_SEC, false, 0.0F, false);
            }
            case RELOADING -> {
                state.resetRecoilWindow();
                state.adsProgress = stepAdsProgress(state.adsProgress, false, dtSec, resolvedAimTime);
                state.lastEmittedAnimId = ANIM_GUN_RELOAD;
                yield new GunAnimationCue(ANIM_GUN_RELOAD, RELOAD_BLEND_SEC, true, state.adsProgress, false);
            }
            case OUT_OF_AMMO, NOT_LOADED, NOT_A_GUN, FAILED -> {
                state.adsActive = false;
                state.resetRecoilWindow();
                state.adsProgress = stepAdsProgress(state.adsProgress, false, dtSec, resolvedAimTime);
                state.lastEmittedAnimId = "";
                yield new GunAnimationCue("", 0.0F, false, state.adsProgress, false);
            }
        };
    }

    /**
     * Zero-allocation pure-Java priority score for selecting the best TaCZ firearm in inventory.
     */
    public static double scoreTaczGunCandidate(
            boolean hasLoadedRound,
            boolean hasCompatibleAmmo,
            boolean overheatLocked,
            int ammoInMag,
            int inventoryAmmo,
            String gunType
    ) {
        if (overheatLocked || (!hasLoadedRound && !hasCompatibleAmmo && inventoryAmmo <= 0)) {
            return 0.0;
        }
        double score = hasLoadedRound ? 120.0 : 60.0;
        score += Math.min(40.0, Math.max(0, ammoInMag) * 1.2);
        score += Math.min(25.0, Math.max(0, inventoryAmmo) * 0.25);
        score += gunTypePriorityBonus(gunType);
        return score;
    }

    private static double gunTypePriorityBonus(String gunType) {
        if (gunType == null) {
            return 12.0;
        }
        int len = gunType.length();
        int start = 0;
        while (start < len && gunType.charAt(start) <= ' ') {
            start++;
        }
        int end = len;
        while (end > start && gunType.charAt(end - 1) <= ' ') {
            end--;
        }
        int trimmedLen = end - start;
        if (trimmedLen <= 0) {
            return 12.0;
        }
        if (equalsIgnoreCaseRange(gunType, start, trimmedLen, "rifle")
                || equalsIgnoreCaseRange(gunType, start, trimmedLen, "mg")) {
            return 22.0;
        }
        if (equalsIgnoreCaseRange(gunType, start, trimmedLen, "smg")) {
            return 18.0;
        }
        if (equalsIgnoreCaseRange(gunType, start, trimmedLen, "sniper")) {
            return 16.0;
        }
        if (equalsIgnoreCaseRange(gunType, start, trimmedLen, "shotgun")) {
            return 14.0;
        }
        if (equalsIgnoreCaseRange(gunType, start, trimmedLen, "pistol")) {
            return 10.0;
        }
        if (equalsIgnoreCaseRange(gunType, start, trimmedLen, "rpg")) {
            return 6.0;
        }
        return 12.0;
    }

    // -------------------------------------------------------------------------
    // Runtime Detection, Inspection & Inventory Scanning (100% Reflection-Safe)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} if {@code stack} is a TaCZ firearm (checked via per-class
     * {@link ClassValue}-cached {@code IGun} classification when TaCZ is loaded, falling back to
     * zero-alloc registry ID check when TaCZ is absent).
     */
    public static boolean isTaczGun(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Item item = stack.getItem();
        TaczApiHandles h = handles();
        if (h.available) {
            return h.itemRoleCache.get(item.getClass()).isGun;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        return key != null && isTaczGunId(key);
    }

    /**
     * Pairs a detected main-inventory slot with its already-inspected {@link TaczGunInfo} so
     * callers never repeat redundant 37-slot ammo scans in the same tick.
     */
    public record TaczGunSlot(int slot, TaczGunInfo info) {
        public static TaczGunSlot none() {
            return new TaczGunSlot(-1, TaczGunInfo.invalid());
        }

        public boolean found() {
            return slot >= 0 && info != null && info.valid();
        }
    }

    /**
     * Scans all 36 main slots of {@code companion}'s inventory and returns both the slot index
     * and already-inspected {@link TaczGunInfo} of the highest-priority usable TaCZ firearm.
     */
    public static TaczGunSlot findBestTaczGun(OalgoCompanionEntity companion) {
        if (companion == null) {
            return TaczGunSlot.none();
        }
        TaczApiHandles h = handles();
        if (!h.available) {
            return TaczGunSlot.none();
        }
        CompanionInventory inv = companion.getInventory();
        int bestSlot = -1;
        TaczGunInfo bestInfo = TaczGunInfo.invalid();
        double bestScore = 0.0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty()) {
                continue;
            }
            // Fast O(1) ClassValue skip for all non-TaCZ items (swords, blocks, food, tools).
            ItemRoleHandles role = h.itemRoleCache.get(stack.getItem().getClass());
            if (!role.isGun) {
                continue;
            }
            TaczGunInfo info = inspectGun(companion, stack);
            if (!info.valid()) {
                continue;
            }
            double score = scoreTaczGunCandidate(
                    info.hasLoadedRound(),
                    info.hasCompatibleAmmo(),
                    info.overheatLocked(),
                    info.ammoInMag(),
                    info.inventoryAmmo(),
                    info.gunType()
            );
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
                bestInfo = info;
            }
        }
        return bestSlot >= 0 ? new TaczGunSlot(bestSlot, bestInfo) : TaczGunSlot.none();
    }

    /**
     * Scans all 36 main slots of {@code companion}'s inventory and returns the slot index of the
     * highest-priority usable TaCZ firearm (loaded or with compatible ammo), or {@code -1} if none
     * is available or TaCZ is not installed.
     */
    public static int findBestTaczGunSlot(OalgoCompanionEntity companion) {
        return findBestTaczGun(companion).slot();
    }

    /**
     * Counts compatible TaCZ ammo rounds (loose {@code IAmmo} stacks + {@code IAmmoBox} contents
     * + dummy ammo) available in {@code inv} for {@code gunStack}. Safe when TaCZ is absent.
     */
    public static int countCompatibleAmmo(CompanionInventory inv, ItemStack gunStack) {
        if (inv == null || gunStack == null || gunStack.isEmpty()) {
            return 0;
        }
        TaczApiHandles h = handles();
        if (!h.available) {
            return 0;
        }
        int total = 0;
        try {
            Object iGun = resolveIGun(h, gunStack);
            if (iGun == null) {
                return 0;
            }
            if (h.iGunUseDummyAmmo != null && (boolean) h.iGunUseDummyAmmo.invokeExact(iGun, gunStack)) {
                int dummy = h.iGunGetDummyAmmoAmount != null
                        ? (int) h.iGunGetDummyAmmoAmount.invokeExact(iGun, gunStack) : 0;
                total += Math.max(0, dummy);
            }
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                total += countAmmoInStack(h, gunStack, inv.getItem(i));
            }
            total += countAmmoInStack(h, gunStack, inv.getOffHand());
        } catch (Throwable ignored) {
        }
        return total;
    }

    private static int countAmmoInStack(TaczApiHandles h, ItemStack gunStack, ItemStack candidate) {
        if (candidate == null || candidate.isEmpty()) {
            return 0;
        }
        Item item = candidate.getItem();
        // Fast O(1) ClassValue classification skips 95%+ non-ammo inventory slots with 0 MethodHandle calls.
        ItemRoleHandles role = h.itemRoleCache.get(item.getClass());
        if (!role.isAmmo && !role.isAmmoBox) {
            return 0;
        }
        try {
            if (role.isAmmo && h.iAmmoIsAmmoOfGun != null) {
                Object ammoObj = item;
                if ((boolean) h.iAmmoIsAmmoOfGun.invokeExact(ammoObj, gunStack, candidate)) {
                    return candidate.getCount();
                }
            }
            if (role.isAmmoBox) {
                Object box = item;
                if (h.iAmmoBoxIsCreative != null && (boolean) h.iAmmoBoxIsCreative.invokeExact(box, candidate)) {
                    if (h.iAmmoBoxIsAllTypeCreative != null
                            && (boolean) h.iAmmoBoxIsAllTypeCreative.invokeExact(box, candidate)) {
                        return 999;
                    }
                    if (h.iAmmoBoxIsAmmoBoxOfGun != null
                            && (boolean) h.iAmmoBoxIsAmmoBoxOfGun.invokeExact(box, gunStack, candidate)) {
                        return 999;
                    }
                }
                if (h.iAmmoBoxIsAmmoBoxOfGun != null
                        && (boolean) h.iAmmoBoxIsAmmoBoxOfGun.invokeExact(box, gunStack, candidate)) {
                    int count = h.iAmmoBoxGetAmmoCount != null
                            ? (int) h.iAmmoBoxGetAmmoCount.invokeExact(box, candidate) : 0;
                    return Math.max(0, count);
                }
            }
        } catch (Throwable ignored) {
        }
        return 0;
    }

    /**
     * Inspects a TaCZ firearm {@link ItemStack} using pure server-safe cached {@link MethodHandle}s
     * ({@code IGun} + {@code TimelessAPI.getCommonGunIndex}). Never touches client classes.
     */
    public static TaczGunInfo inspectGun(OalgoCompanionEntity companion, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty()) {
            return TaczGunInfo.invalid();
        }
        TaczApiHandles h = handles();
        if (!h.available) {
            return TaczGunInfo.invalid();
        }
        try {
            Object iGun = resolveIGun(h, gunStack);
            if (iGun == null) {
                return TaczGunInfo.invalid();
            }
            Object gunIdObj = h.iGunGetGunId != null ? h.iGunGetGunId.invokeExact(iGun, gunStack) : null;
            String gunId = gunIdObj != null ? gunIdObj.toString() : "";
            int ammoInMag = h.iGunGetCurrentAmmoCount != null
                    ? (int) h.iGunGetCurrentAmmoCount.invokeExact(iGun, gunStack) : 0;
            boolean barrel = h.iGunHasBulletInBarrel != null
                    && (boolean) h.iGunHasBulletInBarrel.invokeExact(iGun, gunStack);
            boolean useDummy = h.iGunUseDummyAmmo != null
                    && (boolean) h.iGunUseDummyAmmo.invokeExact(iGun, gunStack);
            int maxAmmo = -1;
            if (useDummy && h.iGunGetDummyAmmoAmount != null) {
                int dummyAmt = (int) h.iGunGetDummyAmmoAmount.invokeExact(iGun, gunStack);
                if (ammoInMag <= 0 && dummyAmt > 0) {
                    ammoInMag = dummyAmt;
                }
                if (h.iGunGetMaxDummyAmmoAmount != null) {
                    maxAmmo = (int) h.iGunGetMaxDummyAmmoAmount.invokeExact(iGun, gunStack);
                }
            }
            boolean overheatLocked = h.iGunHasHeatData != null && h.iGunIsOverheatLocked != null
                    && (boolean) h.iGunHasHeatData.invokeExact(iGun, gunStack)
                    && (boolean) h.iGunIsOverheatLocked.invokeExact(iGun, gunStack);

            int rpm = h.iGunGetRpm != null ? (int) h.iGunGetRpm.invokeExact(iGun, gunStack) : 300;
            GunStaticSpec spec = GunStaticSpec.DEFAULT;
            if (gunIdObj instanceof Identifier ident && h.timelessGetCommonGunIndex != null) {
                Object optIdx = h.timelessGetCommonGunIndex.invokeExact(ident);
                if (optIdx instanceof Optional<?> opt && opt.isPresent()) {
                    spec = resolveOrExtractGunSpec(h, gunId, opt.get());
                }
            }
            if (maxAmmo < 0 && spec.maxAmmo() >= 0) {
                maxAmmo = spec.maxAmmo();
            }
            if (rpm <= 0) {
                rpm = spec.defaultRpm();
            }

            int invAmmo = companion != null ? countCompatibleAmmo(companion.getInventory(), gunStack) : 0;
            boolean useInvAmmo = h.iGunUseInventoryAmmo != null
                    && (boolean) h.iGunUseInventoryAmmo.invokeExact(iGun, gunStack);
            boolean hasCompatAmmo = invAmmo > 0;
            if (useInvAmmo && hasCompatAmmo && ammoInMag <= 0) {
                ammoInMag = invAmmo;
            }

            CompanionGunState st = companion != null ? STATES.get(companion.getUUID()) : null;
            boolean reloading = st != null && st.reloadingActive;
            boolean bolting = st != null && st.boltingActive;

            return new TaczGunInfo(
                    true,
                    gunId,
                    spec.gunType(),
                    Math.max(0, ammoInMag),
                    maxAmmo,
                    barrel,
                    invAmmo,
                    hasCompatAmmo,
                    reloading,
                    bolting,
                    overheatLocked,
                    spec.bulletSpeedBlocksPerTick(),
                    spec.bulletGravityPerTickSq(),
                    Math.max(30, rpm),
                    spec.drawTimeSec(),
                    spec.bulletPierce(),
                    spec.explosive(),
                    spec.explosionRadius()
            );
        } catch (Throwable t) {
            LOG.debug("[oalgomind] TaczCompanionBridge.inspectGun failed: {}", t.toString());
            return TaczGunInfo.invalid();
        }
    }

    private static GunStaticSpec resolveOrExtractGunSpec(TaczApiHandles h, String gunId, Object commonGunIndex) {
        if (commonGunIndex == null) {
            return GunStaticSpec.DEFAULT;
        }
        String cacheKey = (gunId != null && !gunId.isEmpty()) ? gunId : commonGunIndex.getClass().getName();
        CachedGunSpec cached = GUN_SPEC_CACHE.get(cacheKey);
        if (cached != null && cached.indexRef().get() == commonGunIndex) {
            GUN_SPEC_CACHE_HITS.incrementAndGet();
            return cached.spec();
        }
        GUN_SPEC_CACHE_MISSES.incrementAndGet();
        GunStaticSpec extracted = extractGunStaticSpec(h, commonGunIndex);
        if (GUN_SPEC_CACHE.size() >= MAX_GUN_SPEC_CACHE_ENTRIES) {
            GUN_SPEC_CACHE.clear();
        }
        GUN_SPEC_CACHE.put(cacheKey, new CachedGunSpec(new WeakReference<>(commonGunIndex), extracted));
        return extracted;
    }

    private static GunStaticSpec extractGunStaticSpec(TaczApiHandles h, Object commonGunIndex) {
        String gunType = "";
        int maxAmmo = -1;
        int defaultRpm = 300;
        float drawTimeSec = 0.5F;
        float aimTimeSec = -1.0F;
        boolean forceAimExitOnReload = false;
        double speed = DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK;
        double gravity = DEFAULT_BULLET_GRAVITY_PER_TICK_SQ;
        int bulletPierce = 0;
        boolean explosive = false;
        float explosionRadius = 0.0F;

        try {
            GunIndexHandles idxH = (h != null && h.commonGunIndexClass == commonGunIndex.getClass())
                    ? h.gunIndex
                    : GUN_INDEX_CACHE.get(commonGunIndex.getClass());
            if (idxH.getType != null) {
                Object t = idxH.getType.invokeExact(commonGunIndex);
                if (t != null) {
                    gunType = t.toString();
                }
            }
            Object gunData = idxH.getGunData != null ? idxH.getGunData.invokeExact(commonGunIndex) : null;
            if (gunData != null) {
                GunDataHandles gdH = (h != null && h.gunDataClass == gunData.getClass())
                        ? h.gunData
                        : GUN_DATA_CACHE.get(gunData.getClass());
                if (gdH.getAmmoAmount != null) {
                    maxAmmo = (int) gdH.getAmmoAmount.invokeExact(gunData);
                }
                if (gdH.getRoundsPerMinute != null) {
                    int r = (int) gdH.getRoundsPerMinute.invokeExact(gunData);
                    if (r > 0) {
                        defaultRpm = r;
                    }
                }
                if (gdH.getDrawTime != null) {
                    float dt = (float) gdH.getDrawTime.invokeExact(gunData);
                    if (Float.isFinite(dt) && dt >= 0.0F) {
                        drawTimeSec = dt;
                    }
                }
                if (gdH.getAimTime != null) {
                    float at = (float) gdH.getAimTime.invokeExact(gunData);
                    if (Float.isFinite(at) && at > 0.0F) {
                        aimTimeSec = at;
                    }
                }
                if (gdH.isForceAimExitOnReload != null) {
                    forceAimExitOnReload = (boolean) gdH.isForceAimExitOnReload.invokeExact(gunData);
                }
                Object bulletData = gdH.getBulletData != null ? gdH.getBulletData.invokeExact(gunData) : null;
                if (bulletData != null) {
                    BulletDataHandles bdH = (h != null && h.bulletDataClass == bulletData.getClass())
                            ? h.bulletData
                            : BULLET_DATA_CACHE.get(bulletData.getClass());
                    if (bdH.getSpeed != null) {
                        double spMps = (double) bdH.getSpeed.invokeExact(bulletData);
                        if (Double.isFinite(spMps) && spMps > 1.0) {
                            // TaCZ bullet speed is expressed in blocks/sec -> convert to blocks/tick.
                            speed = Math.max(2.0, spMps / 20.0);
                        }
                    }
                    if (bdH.getGravity != null) {
                        double gv = (double) bdH.getGravity.invokeExact(bulletData);
                        if (Double.isFinite(gv) && gv >= 0.0) {
                            gravity = Math.min(0.25, gv);
                        }
                    }
                    if (bdH.getPierce != null) {
                        bulletPierce = Math.max(0, (int) bdH.getPierce.invokeExact(bulletData));
                    }
                    if (bdH.getExplosionData != null) {
                        Object expData = bdH.getExplosionData.invokeExact(bulletData);
                        if (expData != null) {
                            ExplosionDataHandles edH = (h != null && h.explosionDataClass == expData.getClass())
                                    ? h.explosionData
                                    : EXPLOSION_DATA_CACHE.get(expData.getClass());
                            boolean isExp = edH.isExplode != null && (boolean) edH.isExplode.invokeExact(expData);
                            float expRad = edH.getRadius != null ? (float) edH.getRadius.invokeExact(expData) : 0.0F;
                            if (isExp) {
                                explosive = true;
                                explosionRadius = Float.isFinite(expRad) && expRad > 0.0F ? expRad : 4.0F;
                            }
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
        }

        if (!explosive && "rpg".equalsIgnoreCase(gunType)) {
            explosive = true;
            explosionRadius = Math.max(explosionRadius, 4.5F);
        }
        if (aimTimeSec <= 0.0F) {
            aimTimeSec = isPistolCategory(gunType) ? DEFAULT_PISTOL_AIM_TIME_SEC : DEFAULT_RIFLE_AIM_TIME_SEC;
        }
        return new GunStaticSpec(
                gunType, maxAmmo, defaultRpm, drawTimeSec, aimTimeSec, forceAimExitOnReload,
                speed, gravity, bulletPierce, explosive, explosionRadius
        );
    }

    // -------------------------------------------------------------------------
    // Server-Side Aim, Draw, Tick, Reload, Bolt & Fire via FakePlayer
    // -------------------------------------------------------------------------

    /**
     * Aims, ticks ongoing bolt/reload state, triggers reload when empty, and fires a real TaCZ
     * bullet via {@link CompanionFakePlayerBridge}'s {@link FakePlayer} and cached
     * {@code IGunOperator.fromLivingEntity(fakePlayer)} handles.
     *
     * <p>Always syncs ammo/magazine mutations back to {@code companion}'s {@link CompanionInventory}.
     * Gracefully returns {@link FireStatus#NOT_LOADED} if TaCZ is absent.</p>
     */
    public static FireOutcome aimReloadAndFire(
            OalgoCompanionEntity companion,
            ServerLevel level,
            float aimYawDeg,
            float aimPitchDeg,
            boolean allowReload
    ) {
        return aimReloadAndFire(companion, level, aimYawDeg, aimPitchDeg, allowReload, false);
    }

    /**
     * Same as {@link #aimReloadAndFire(OalgoCompanionEntity, ServerLevel, float, float, boolean)},
     * with {@code immediateDrawReady} allowing single-shot RPC calls ({@code companion.shoot})
     * to fire immediately on first equip without stalling on the initial draw animation timer.
     */
    public static FireOutcome aimReloadAndFire(
            OalgoCompanionEntity companion,
            ServerLevel level,
            float aimYawDeg,
            float aimPitchDeg,
            boolean allowReload,
            boolean immediateDrawReady
    ) {
        return aimReloadAndFire(companion, level, aimYawDeg, aimPitchDeg, allowReload, immediateDrawReady, null);
    }

    /**
     * Zero-redundant-scan overload accepting an already-inspected {@link TaczGunInfo} from the
     * current tick (falling back to {@link #inspectGun} when {@code preInspectedInfo} is null).
     */
    public static FireOutcome aimReloadAndFire(
            OalgoCompanionEntity companion,
            ServerLevel level,
            float aimYawDeg,
            float aimPitchDeg,
            boolean allowReload,
            boolean immediateDrawReady,
            TaczGunInfo preInspectedInfo
    ) {
        if (companion == null || level == null) {
            return new FireOutcome(FireStatus.FAILED, "", "", "", "", 0, "Missing companion or server level");
        }
        TaczApiHandles h = handles();
        if (!h.available) {
            return new FireOutcome(FireStatus.NOT_LOADED, "", "", "", "", 0, "TaCZ mod is not loaded");
        }

        ItemStack held = companion.getInventory().getMainHand();
        if (held.isEmpty() || !isTaczGun(held)) {
            return new FireOutcome(FireStatus.NOT_A_GUN, "", "", "", "", 0, "Mainhand item is not a TaCZ firearm");
        }

        TaczGunInfo beforeInfo = (preInspectedInfo != null && preInspectedInfo.valid())
                ? preInspectedInfo
                : inspectGun(companion, held);
        if (!beforeInfo.valid()) {
            return new FireOutcome(FireStatus.NOT_A_GUN, "", "", "", "", 0, "Could not inspect TaCZ gun data");
        }

        String animCategory = (beforeInfo.gunType() != null && !beforeInfo.gunType().isBlank())
                ? beforeInfo.gunType() : beforeInfo.gunId();
        float cachedAimTime = resolveCachedAimTimeSec(beforeInfo.gunId(), animCategory);
        long nowMs = currentGunTimeMs(h);

        CompanionGunState state = STATES.computeIfAbsent(companion.getUUID(), k -> new CompanionGunState());

        if (beforeInfo.overheatLocked()) {
            synchronized (state) {
                GunAnimationCue cue = resolveSmoothAnimationState(
                        state, FireStatus.OVERHEATED, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                return new FireOutcome(FireStatus.OVERHEATED, "OVERHEATED", beforeInfo.gunId(), beforeInfo.gunType(),
                        cue.animationId(), beforeInfo.ammoInMag(), "Firearm is overheated");
            }
        }

        float safeYaw = Float.isFinite(aimYawDeg) ? aimYawDeg : companion.getYRot();
        float safePitch = Float.isFinite(aimPitchDeg) ? Math.max(-89.0F, Math.min(89.0F, aimPitchDeg)) : companion.getXRot();

        CompanionFakePlayerBridge bridge = companion.getFakePlayerBridge();
        FakePlayer fp = bridge.getOrCreate(level);
        if (fp == null) {
            return new FireOutcome(FireStatus.FAILED, "", beforeInfo.gunId(), beforeInfo.gunType(),
                    "", beforeInfo.ammoInMag(), "Failed to acquire FakePlayer");
        }

        synchronized (state) {
            boolean mutated = false;
            boolean syncedBack = false;
            try {
                bridge.syncFrom(companion, fp);
                applyFakePlayerMuzzleAim(level, companion, fp, safeYaw, safePitch, state.muzzleScratch);

                LivingEntity shooter = fp;
                Object op = h.iGunOpFromLiving.invokeExact(shooter);
                if (op == null) {
                    return new FireOutcome(FireStatus.FAILED, "", beforeInfo.gunId(), beforeInfo.gunType(),
                            "", beforeInfo.ammoInMag(), "IGunOperator unavailable on FakePlayer");
                }

                OperatorHandles oph = resolveOperatorHandles(h, op);
                Object data = oph.getDataHolder != null ? oph.getDataHolder.invokeExact(op) : null;
                ShooterDataHandles sdh = resolveShooterDataHandles(h, data);
                ItemStack fpGun = fp.getMainHandItem();
                Supplier<ItemStack> gunSupplier = state.gunSupplierFor(fp);

                // Initialize & draw only when gun changed or operator hasn't drawn yet (never reset draw timer every tick!).
                mutated = true;
                boolean needsDraw = ensureGunDrawn(h, op, oph, data, sdh, state, beforeInfo.gunId(), gunSupplier, nowMs);
                if (needsDraw && immediateDrawReady && sdh != null && sdh.drawTimestamp != null) {
                    long skipMs = Math.max(1_500L, (long) (beforeInfo.drawTimeSec() * 1000.0F) + 500L);
                    sdh.drawTimestamp.set(data, nowMs - skipMs);
                    needsDraw = false;
                }

                // Advance TaCZ reload/bolt/heat state on the FakePlayer (FakePlayer.tick() is a no-op in NeoForge!).
                tickFakePlayerGunState(h, fp, data, sdh, fpGun, state);

                // If we just drew a new gun and its draw cooldown hasn't elapsed yet, smoothly ramp ADS.
                if (needsDraw && isDrawOnCooldown(op, oph, data, sdh, beforeInfo.drawTimeSec(), nowMs)) {
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.DRAWING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    clearSprintAndSyncAim(oph, op, data, sdh, fp, true, cue.adsProgress(), nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.DRAWING, "IS_DRAWING", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), beforeInfo.ammoInMag(), "Drawing " + beforeInfo.gunId());
                }

                if (state.boltingActive) {
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.BOLTING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    clearSprintAndSyncAim(oph, op, data, sdh, fp, true, cue.adsProgress(), nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.BOLTING, "IS_BOLTING", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), readAmmoCount(h, fpGun), "Cycling bolt on " + beforeInfo.gunId());
                }

                if (state.reloadingActive) {
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.RELOADING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    clearSprintAndSyncAim(oph, op, data, sdh, fp, false, cue.adsProgress(), nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.RELOADING, "IS_RELOADING", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), readAmmoCount(h, fpGun), "Reloading " + beforeInfo.gunId());
                }

                // Ready to engage: full ADS accuracy on the TaCZ FakePlayer shooter & zero sprint penalty.
                clearSprintAndSyncAim(oph, op, data, sdh, fp, true, 1.0F, nowMs);

                // Re-check live ammo in FakePlayer's gun after any completed reload tick.
                int liveAmmo = readAmmoCount(h, fpGun);
                boolean liveBarrel = readBulletInBarrel(h, fpGun);
                boolean useInvAmmo = readUseInventoryAmmo(h, fpGun);
                boolean hasInvAmmo = hasFakePlayerInventoryAmmo(h, fp, fpGun, companion);

                if (!useInvAmmo && liveAmmo <= 0 && !liveBarrel) {
                    if (allowReload && canStartReload(h, fp, fpGun, companion)) {
                        startReloadOnOperator(h, op, oph, fp, data, sdh, fpGun, state, nowMs);
                        GunAnimationCue cue = resolveSmoothAnimationState(
                                state, FireStatus.RELOAD_STARTED, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                        bridge.syncBackTo(fp, companion);
                        syncedBack = true;
                        return new FireOutcome(FireStatus.RELOAD_STARTED, "RELOAD_STARTED", beforeInfo.gunId(),
                                beforeInfo.gunType(), cue.animationId(), 0, "Started reloading " + beforeInfo.gunId());
                    }
                    resolveSmoothAnimationState(
                            state, FireStatus.OUT_OF_AMMO, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OUT_OF_AMMO, "NO_AMMO", beforeInfo.gunId(),
                            beforeInfo.gunType(), "", 0, "Out of compatible TaCZ ammo for " + beforeInfo.gunId());
                }
                if (useInvAmmo && !hasInvAmmo && !liveBarrel) {
                    resolveSmoothAnimationState(
                            state, FireStatus.OUT_OF_AMMO, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OUT_OF_AMMO, "NO_AMMO", beforeInfo.gunId(),
                            beforeInfo.gunType(), "", 0, "Out of compatible TaCZ ammo for " + beforeInfo.gunId());
                }

                // Verified via javap on ModernKineticGunItem.shoot: pitchSupplier is 1st arg, yawSupplier is 2nd arg!
                state.aimPitch = safePitch;
                state.aimYaw = safeYaw;
                Object shootResObj = oph.shoot.invokeExact(op, state.pitchSupplier, state.yawSupplier);

                // If TaCZ still thought sprint was active, clear sprintTimeS and retry once cleanly.
                if (isShootResult(shootResObj, h.srIsSprinting, "IS_SPRINTING")) {
                    clearSprintAndSyncAim(oph, op, data, sdh, fp, true, 1.0F, nowMs);
                    shootResObj = oph.shoot.invokeExact(op, state.pitchSupplier, state.yawSupplier);
                }

                int afterAmmo = readAmmoCount(h, fp.getMainHandItem());

                if (isShootResult(shootResObj, h.srSuccess, "SUCCESS")) {
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.FIRED, animCategory, beforeInfo.rpm(), cachedAimTime,
                            immediateDrawReady, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.FIRED, "SUCCESS", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), afterAmmo, "Fired " + beforeInfo.gunId());
                }
                if (isShootResult(shootResObj, h.srNeedBolt, "NEED_BOLT")) {
                    if (oph.bolt != null) {
                        oph.bolt.invokeExact(op);
                        state.boltingActive = true;
                    }
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.BOLTING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.BOLTING, "NEED_BOLT", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), afterAmmo, "Cycling bolt on " + beforeInfo.gunId());
                }
                if (isShootResult(shootResObj, h.srIsBolting, "IS_BOLTING")) {
                    state.boltingActive = true;
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.BOLTING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.BOLTING, "IS_BOLTING", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), afterAmmo, "Bolting " + beforeInfo.gunId());
                }
                if (isShootResult(shootResObj, h.srIsReloading, "IS_RELOADING")) {
                    state.reloadingActive = true;
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.RELOADING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.RELOADING, "IS_RELOADING", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), afterAmmo, "Reloading " + beforeInfo.gunId());
                }
                if (isShootResult(shootResObj, h.srIsDrawing, "IS_DRAWING")
                        || isShootResult(shootResObj, h.srNotDraw, "NOT_DRAW")) {
                    boolean notDraw = isShootResult(shootResObj, h.srNotDraw, "NOT_DRAW");
                    if (notDraw && oph.draw != null) {
                        oph.draw.invokeExact(op, gunSupplier);
                        state.lastDrawnGunId = beforeInfo.gunId();
                    }
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.DRAWING, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.DRAWING, notDraw ? "NOT_DRAW" : "IS_DRAWING",
                            beforeInfo.gunId(), beforeInfo.gunType(), cue.animationId(), afterAmmo,
                            "Drawing " + beforeInfo.gunId());
                }
                if (isShootResult(shootResObj, h.srCoolDown, "COOL_DOWN")) {
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.COOLDOWN, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.COOLDOWN, "COOL_DOWN", beforeInfo.gunId(), beforeInfo.gunType(),
                            cue.animationId(), afterAmmo, "Shot cooldown on " + beforeInfo.gunId());
                }
                if (isShootResult(shootResObj, h.srNoAmmo, "NO_AMMO")) {
                    if (allowReload && canStartReload(h, fp, fp.getMainHandItem(), companion)) {
                        startReloadOnOperator(h, op, oph, fp, data, sdh, fp.getMainHandItem(), state, nowMs);
                        GunAnimationCue cue = resolveSmoothAnimationState(
                                state, FireStatus.RELOAD_STARTED, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                        bridge.syncBackTo(fp, companion);
                        syncedBack = true;
                        return new FireOutcome(FireStatus.RELOAD_STARTED, "NO_AMMO", beforeInfo.gunId(),
                                beforeInfo.gunType(), cue.animationId(), afterAmmo, "Reloading " + beforeInfo.gunId());
                    }
                    resolveSmoothAnimationState(
                            state, FireStatus.OUT_OF_AMMO, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OUT_OF_AMMO, "NO_AMMO", beforeInfo.gunId(),
                            beforeInfo.gunType(), "", afterAmmo, "Out of TaCZ ammo");
                }
                if (isShootResult(shootResObj, h.srOverheated, "OVERHEATED")) {
                    GunAnimationCue cue = resolveSmoothAnimationState(
                            state, FireStatus.OVERHEATED, animCategory, beforeInfo.rpm(), cachedAimTime, false, nowMs);
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OVERHEATED, "OVERHEATED", beforeInfo.gunId(),
                            beforeInfo.gunType(), cue.animationId(), afterAmmo, "Firearm overheated");
                }

                String resName = shootResultName(shootResObj);
                bridge.syncBackTo(fp, companion);
                syncedBack = true;
                return new FireOutcome(FireStatus.FAILED, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                        beforeInfo.adsAnimation(), afterAmmo, "TaCZ shoot returned " + resName);
            } catch (Throwable t) {
                LOG.warn("[oalgomind] TaczCompanionBridge.aimReloadAndFire failed for {}: {}",
                        companion.getCompanionName(), t.toString());
                return new FireOutcome(FireStatus.FAILED, t.getClass().getSimpleName(), beforeInfo.gunId(),
                        beforeInfo.gunType(), "", beforeInfo.ammoInMag(), "TaCZ bridge exception: " + t.getMessage());
            } finally {
                if (mutated && !syncedBack) {
                    try {
                        bridge.syncBackTo(fp, companion);
                    } catch (Throwable ignored) {
                    }
                }
            }
        }
    }

    /**
     * Triggers a reload on the companion's currently held TaCZ firearm if compatible ammo exists,
     * and smoothly triggers {@code combat_gun_reload} on the upper-body animation layer.
     */
    public static boolean triggerReload(OalgoCompanionEntity companion, ServerLevel level) {
        if (companion == null || level == null || !isTaczLoaded()) {
            return false;
        }
        ItemStack held = companion.getInventory().getMainHand();
        if (held.isEmpty() || !isTaczGun(held)) {
            return false;
        }
        TaczApiHandles h = handles();
        CompanionFakePlayerBridge bridge = companion.getFakePlayerBridge();
        FakePlayer fp = bridge.getOrCreate(level);
        if (fp == null) {
            return false;
        }
        CompanionGunState state = STATES.computeIfAbsent(companion.getUUID(), k -> new CompanionGunState());
        synchronized (state) {
            boolean mutated = false;
            boolean syncedBack = false;
            try {
                long nowMs = currentGunTimeMs(h);
                bridge.syncFrom(companion, fp);
                applyFakePlayerAim(companion, fp, companion.getYRot(), companion.getXRot());
                LivingEntity shooter = fp;
                Object op = h.iGunOpFromLiving.invokeExact(shooter);
                if (op == null) {
                    return false;
                }
                OperatorHandles oph = resolveOperatorHandles(h, op);
                Object data = oph.getDataHolder != null ? oph.getDataHolder.invokeExact(op) : null;
                ShooterDataHandles sdh = resolveShooterDataHandles(h, data);
                TaczGunInfo info = inspectGun(companion, held);
                String animCategory = (info.gunType() != null && !info.gunType().isBlank())
                        ? info.gunType() : info.gunId();
                mutated = true;
                ensureGunDrawn(h, op, oph, data, sdh, state, info.gunId(), state.gunSupplierFor(fp), nowMs);
                if (!canStartReload(h, fp, fp.getMainHandItem(), companion)) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return false;
                }
                startReloadOnOperator(h, op, oph, fp, data, sdh, fp.getMainHandItem(), state, nowMs);
                resolveSmoothAnimationState(state, FireStatus.RELOAD_STARTED, animCategory, info.rpm(),
                        resolveCachedAimTimeSec(info.gunId(), animCategory), false, nowMs);
                syncUpperBodyAnimSafe(companion, ANIM_GUN_RELOAD, RELOAD_BLEND_SEC, false, 0.0F);
                bridge.syncBackTo(fp, companion);
                syncedBack = true;
                return true;
            } catch (Throwable t) {
                LOG.debug("[oalgomind] TaczCompanionBridge.triggerReload failed: {}", t.toString());
                return false;
            } finally {
                if (mutated && !syncedBack) {
                    try {
                        bridge.syncBackTo(fp, companion);
                    } catch (Throwable ignored) {
                    }
                }
            }
        }
    }

    /**
     * Lightweight per-tick progression for an active TaCZ reload or bolt-cycle. Does ZERO work when
     * the companion is not currently reloading or bolting a TaCZ firearm. When a reload or bolt cycle
     * finishes while ADS combat stance is still active, smoothly transitions back into the matching
     * {@code combat_rifle_ads} / {@code combat_pistol_ads} stance.
     */
    public static void tickActiveGunState(OalgoCompanionEntity companion, ServerLevel level) {
        if (companion == null || level == null) {
            return;
        }
        CompanionGunState state = STATES.get(companion.getUUID());
        if (state == null || (!state.reloadingActive && !state.boltingActive)) {
            return;
        }
        TaczApiHandles h = handles();
        if (!h.available) {
            state.reloadingActive = false;
            state.boltingActive = false;
            return;
        }
        ItemStack held = companion.getInventory().getMainHand();
        if (held.isEmpty() || !isTaczGun(held)) {
            state.reloadingActive = false;
            state.boltingActive = false;
            return;
        }
        CompanionFakePlayerBridge bridge = companion.getFakePlayerBridge();
        FakePlayer fp = bridge.getOrCreate(level);
        if (fp == null) {
            return;
        }
        synchronized (state) {
            if (!state.reloadingActive && !state.boltingActive) {
                return;
            }
            boolean wasReloading = state.reloadingActive;
            boolean wasBolting = state.boltingActive;
            boolean mutated = false;
            boolean syncedBack = false;
            try {
                bridge.syncFrom(companion, fp);
                LivingEntity shooter = fp;
                Object op = h.iGunOpFromLiving.invokeExact(shooter);
                if (op == null) {
                    return;
                }
                OperatorHandles oph = resolveOperatorHandles(h, op);
                Object data = oph.getDataHolder != null ? oph.getDataHolder.invokeExact(op) : null;
                ShooterDataHandles sdh = resolveShooterDataHandles(h, data);
                if (sdh != null && sdh.currentGunItem != null) {
                    sdh.currentGunItem.set(data, state.gunSupplierFor(fp));
                }
                mutated = true;
                tickFakePlayerGunState(h, fp, data, sdh, fp.getMainHandItem(), state);
                bridge.syncBackTo(fp, companion);
                syncedBack = true;

                // Smoothly restore ADS clip when reload/bolt completes mid-combat.
                if ((wasReloading && !state.reloadingActive) || (wasBolting && !state.boltingActive)) {
                    state.resetRecoilWindow();
                    if (state.adsActive) {
                        String adsAnim = adsAnimationFor(state.lastGunTypeOrId);
                        state.lastEmittedAnimId = adsAnim;
                        syncUpperBodyAnimSafe(companion, adsAnim, ADS_BLEND_SEC, true, LOOPING_ADS_TTL_SEC);
                    }
                }
            } catch (Throwable t) {
                state.reloadingActive = false;
                state.boltingActive = false;
            } finally {
                if (mutated && !syncedBack) {
                    try {
                        bridge.syncBackTo(fp, companion);
                    } catch (Throwable ignored) {
                    }
                }
            }
        }
    }

    /**
     * Lowers ADS cleanly on both the companion's TaCZ {@code IGunOperator}/{@code ShooterDataHolder}
     * and animation pacing state when combat ends.
     */
    public static void stopAiming(OalgoCompanionEntity companion, ServerLevel level) {
        if (companion == null) {
            return;
        }
        CompanionGunState state = STATES.get(companion.getUUID());
        if (state == null) {
            return;
        }
        synchronized (state) {
            state.adsActive = false;
            state.adsProgress = 0.0F;
            state.resetRecoilWindow();
            state.lastEmittedAnimId = "";
            if (level == null || !isTaczLoaded()) {
                return;
            }
            TaczApiHandles h = handles();
            try {
                FakePlayer fp = companion.getFakePlayerBridge().getOrCreate(level);
                if (fp == null) {
                    return;
                }
                LivingEntity shooter = fp;
                Object op = h.iGunOpFromLiving.invokeExact(shooter);
                if (op != null) {
                    OperatorHandles oph = resolveOperatorHandles(h, op);
                    if (oph.aim != null) {
                        oph.aim.invokeExact(op, false);
                    }
                    Object data = oph.getDataHolder != null ? oph.getDataHolder.invokeExact(op) : null;
                    ShooterDataHandles sdh = resolveShooterDataHandles(h, data);
                    if (sdh != null) {
                        if (sdh.isAiming != null) {
                            sdh.isAiming.set(data, false);
                        }
                        if (sdh.aimingProgress != null) {
                            sdh.aimingProgress.set(data, 0.0F);
                        }
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    /**
     * Clears cached TaCZ state for {@code companionId} (e.g. on entity removal or stop).
     */
    public static void clearState(UUID companionId) {
        if (companionId != null) {
            STATES.remove(companionId);
        }
    }

    /** Clears all per-companion TaCZ weapon states on server stop. */
    public static void clearAllStates() {
        STATES.clear();
    }

    // -------------------------------------------------------------------------
    // Internal Reflection, VarHandle & Muzzle Helpers
    // -------------------------------------------------------------------------

    /**
     * Pure-Java muzzle positioning helper computing a {@link FakePlayer} position {@code [fpX, fpY, fpZ]}
     * shifted forward along the aim vector so TaCZ's {@code EntityKineticBullet} spawn point
     * {@code (fpX, fpY + fpEyeHeight - 0.1, fpZ)} ALWAYS clears the companion's {@code 0.6x1.8x0.6}
     * AABB at every yaw/pitch angle (preventing self-headshot at distance 0.0!).
     *
     * @return 6-element array {@code {fpX, fpY, fpZ, muzzleX, muzzleY, muzzleZ}}
     */
    public static double[] computeMuzzleFakePlayerPos(
            double companionX,
            double companionFeetY,
            double companionEyeY,
            double companionZ,
            double fpEyeHeight,
            float yawDeg,
            float pitchDeg,
            double baseForwardOffset
    ) {
        double[] out = new double[6];
        computeMuzzleFakePlayerPosInto(
                companionX, companionFeetY, companionEyeY, companionZ,
                fpEyeHeight, yawDeg, pitchDeg, baseForwardOffset, out);
        return out;
    }

    private static void computeMuzzleFakePlayerPosInto(
            double companionX,
            double companionFeetY,
            double companionEyeY,
            double companionZ,
            double fpEyeHeight,
            float yawDeg,
            float pitchDeg,
            double baseForwardOffset,
            double[] out
    ) {
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double cosPitch = Math.cos(pitchRad);
        double dirX = -Math.sin(yawRad) * cosPitch;
        double dirY = -Math.sin(pitchRad);
        double dirZ = Math.cos(yawRad) * cosPitch;

        // Safe inflated AABB around companion (0.30 half-width -> 0.48 margin; height 1.80 -> 1.92 top).
        double halfMargin = 0.48;
        double bulletOriginY = companionEyeY - 0.10;
        double exitS = Double.POSITIVE_INFINITY;
        if (Math.abs(dirX) > 1.0e-6) {
            exitS = Math.min(exitS, halfMargin / Math.abs(dirX));
        }
        if (Math.abs(dirZ) > 1.0e-6) {
            exitS = Math.min(exitS, halfMargin / Math.abs(dirZ));
        }
        if (dirY > 1.0e-6) {
            exitS = Math.min(exitS, Math.max(0.10, (companionFeetY + 1.92) - bulletOriginY) / dirY);
        } else if (dirY < -1.0e-6) {
            exitS = Math.min(exitS, Math.max(0.10, bulletOriginY - (companionFeetY - 0.05)) / (-dirY));
        }

        double offset = Math.max(baseForwardOffset, Double.isFinite(exitS) ? exitS + 0.08 : baseForwardOffset);
        offset = Math.min(MUZZLE_MAX_OFFSET, offset);

        double muzzleX = companionX + dirX * offset;
        double muzzleY = bulletOriginY + dirY * offset;
        double muzzleZ = companionZ + dirZ * offset;

        // Steep downward shots can still place the muzzle inside the companion's torso cylinder;
        // nudge horizontally along facing yaw so the spawn point is strictly outside the AABB.
        boolean insideHoriz = Math.abs(muzzleX - companionX) < 0.46 && Math.abs(muzzleZ - companionZ) < 0.46;
        boolean insideVert = muzzleY >= companionFeetY - 0.05 && muzzleY <= companionFeetY + 1.90;
        if (insideHoriz && insideVert) {
            double hDirX = -Math.sin(yawRad);
            double hDirZ = Math.cos(yawRad);
            muzzleX = companionX + hDirX * 0.58;
            muzzleZ = companionZ + hDirZ * 0.58;
        }

        out[0] = muzzleX;
        out[1] = (muzzleY + 0.10) - fpEyeHeight;
        out[2] = muzzleZ;
        out[3] = muzzleX;
        out[4] = muzzleY;
        out[5] = muzzleZ;
    }

    private static void applyFakePlayerAim(OalgoCompanionEntity companion, FakePlayer fp, float yaw, float pitch) {
        fp.snapTo(companion.getX(), companion.getY(), companion.getZ(), yaw, pitch);
        fp.setYRot(yaw);
        fp.setXRot(pitch);
        fp.setYHeadRot(yaw);
        fp.setYBodyRot(yaw);
        fp.setSprinting(false);
    }

    private static void applyFakePlayerMuzzleAim(
            ServerLevel level,
            OalgoCompanionEntity companion,
            FakePlayer fp,
            float yaw,
            float pitch,
            double[] coords
    ) {
        double eyeY = companion.getEyeY();
        double fpEyeH = fp.getEyeHeight();
        computeMuzzleFakePlayerPosInto(
                companion.getX(), companion.getY(), eyeY, companion.getZ(),
                fpEyeH, yaw, pitch, MUZZLE_FORWARD_OFFSET, coords);
        double fpX = coords[0];
        double fpY = coords[1];
        double fpZ = coords[2];
        double muzzleX = coords[3];
        double muzzleY = coords[4];
        double muzzleZ = coords[5];

        // Clamp forward offset if a solid block sits closer than the muzzle so bullets never spawn inside walls.
        Vec3 start = new Vec3(companion.getX(), eyeY - 0.10, companion.getZ());
        Vec3 end = new Vec3(muzzleX, muzzleY, muzzleZ);
        double totalDist = start.distanceTo(end);
        if (totalDist > 1.0e-4) {
            BlockHitResult hit = level.clip(new ClipContext(
                    start, end, ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, companion));
            if (hit.getType() != HitResult.Type.MISS) {
                double hitDist = hit.getLocation().distanceTo(start);
                double safeFrac = Math.max(0.0, Math.min(1.0, (hitDist - MUZZLE_WALL_BACKOFF) / totalDist));
                double clampedMuzzleX = start.x + (end.x - start.x) * safeFrac;
                double clampedMuzzleY = start.y + (end.y - start.y) * safeFrac;
                double clampedMuzzleZ = start.z + (end.z - start.z) * safeFrac;
                fpX = clampedMuzzleX;
                fpY = (clampedMuzzleY + 0.10) - fpEyeH;
                fpZ = clampedMuzzleZ;
            }
        }

        fp.snapTo(fpX, fpY, fpZ, yaw, pitch);
        fp.setYRot(yaw);
        fp.setXRot(pitch);
        fp.setYHeadRot(yaw);
        fp.setYBodyRot(yaw);
        fp.setSprinting(false);
    }

    private static boolean ensureGunDrawn(
            TaczApiHandles h,
            Object op,
            OperatorHandles oph,
            Object data,
            ShooterDataHandles sdh,
            CompanionGunState state,
            String gunId,
            Supplier<ItemStack> gunSupplier,
            long nowMs
    ) throws Throwable {
        if (sdh != null && sdh.baseTimestamp != null) {
            long baseTs = (long) sdh.baseTimestamp.get(data);
            long shootTs = sdh.shootTimestamp != null ? (long) sdh.shootTimestamp.get(data) : -1L;
            // Ensure initialData() + a warm baseTimestamp so the first shot never hits a false cooldown.
            if (baseTs <= 0L || (shootTs < 0L && nowMs - baseTs < 2_000L)) {
                sdh.baseTimestamp.set(data, nowMs - BASE_TIMESTAMP_WARMUP_MS);
            }
        }
        Object existingSupplier = (sdh != null && sdh.currentGunItem != null)
                ? sdh.currentGunItem.get(data) : null;
        Object existingGunId = (sdh != null && sdh.currentGunId != null)
                ? sdh.currentGunId.get(data) : null;
        boolean sameGun = existingSupplier != null
                && existingGunId != null
                && Objects.equals(existingGunId.toString(), gunId)
                && Objects.equals(state.lastDrawnGunId, gunId);

        if (!sameGun) {
            if (existingSupplier == null && oph.initialData != null) {
                oph.initialData.invokeExact(op);
                if (sdh != null && sdh.baseTimestamp != null) {
                    sdh.baseTimestamp.set(data, nowMs - BASE_TIMESTAMP_WARMUP_MS);
                }
            }
            if (oph.draw != null) {
                oph.draw.invokeExact(op, gunSupplier);
            }
            state.lastDrawnGunId = gunId == null ? "" : gunId;
            state.reloadingActive = false;
            state.boltingActive = false;
            state.resetRecoilWindow();
            state.adsProgress = 0.0F;
            return true;
        }
        // Rebind supplier to the fresh synced FakePlayer hand stack without resetting drawTimestamp!
        if (sdh != null && sdh.currentGunItem != null) {
            sdh.currentGunItem.set(data, gunSupplier);
        }
        return false;
    }

    private static void clearSprintAndSyncAim(
            OperatorHandles oph,
            Object op,
            Object data,
            ShooterDataHandles sdh,
            FakePlayer fp,
            boolean aiming,
            float adsProgress,
            long nowMs
    ) {
        try {
            fp.setSprinting(false);
            if (oph.aim != null) {
                oph.aim.invokeExact(op, aiming);
            }
            if (sdh != null) {
                if (sdh.sprintTimeS != null) {
                    sdh.sprintTimeS.set(data, 0.0F);
                }
                if (sdh.sprintTimestamp != null) {
                    sdh.sprintTimestamp.set(data, nowMs);
                }
                if (sdh.isCrawling != null) {
                    sdh.isCrawling.set(data, false);
                }
                if (sdh.isAiming != null) {
                    sdh.isAiming.set(data, aiming);
                }
                if (sdh.aimingProgress != null) {
                    sdh.aimingProgress.set(data, clampUnit(adsProgress));
                }
                if (sdh.aimingTimestamp != null) {
                    sdh.aimingTimestamp.set(data, nowMs);
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static boolean isDrawOnCooldown(
            Object op,
            OperatorHandles oph,
            Object data,
            ShooterDataHandles sdh,
            float drawTimeSec,
            long nowMs
    ) {
        try {
            if (sdh != null && sdh.drawTimestamp != null) {
                long drawTs = (long) sdh.drawTimestamp.get(data);
                if (drawTs > 0L) {
                    long elapsed = nowMs - drawTs;
                    long requiredMs = Math.max(0L, (long) (drawTimeSec * 1000.0F));
                    return elapsed < requiredMs;
                }
            }
            if (op != null && oph != null && oph.getSynDrawCoolDown != null) {
                return (long) oph.getSynDrawCoolDown.invokeExact(op) > 0L;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    private static void tickFakePlayerGunState(
            TaczApiHandles h,
            FakePlayer fp,
            Object data,
            ShooterDataHandles sdh,
            ItemStack gunStack,
            CompanionGunState state
    ) {
        if (data == null || sdh == null || gunStack == null || gunStack.isEmpty()) {
            state.reloadingActive = false;
            state.boltingActive = false;
            return;
        }
        Item item = gunStack.getItem();
        ItemRoleHandles role = h.itemRoleCache.get(item.getClass());
        if (!role.isAbstractGun) {
            state.reloadingActive = false;
            state.boltingActive = false;
            return;
        }
        Object gunItem = item;
        LivingEntity shooter = fp;

        // 1. Tick heat dissipation.
        if (h.abstractGunTickHeat != null) {
            try {
                h.abstractGunTickHeat.invokeExact(gunItem, data, gunStack, shooter);
            } catch (Throwable ignored) {
            }
        }

        // 2. Tick bolt-action cycle if active.
        try {
            boolean isBolting = sdh.isBolting != null && (boolean) sdh.isBolting.get(data);
            if (isBolting && h.abstractGunTickBolt != null) {
                boolean stillBolting = (boolean) h.abstractGunTickBolt.invokeExact(gunItem, data, gunStack, shooter);
                sdh.isBolting.set(data, stillBolting);
                if (!stillBolting && sdh.boltTimestamp != null) {
                    sdh.boltTimestamp.set(data, -1L);
                }
                state.boltingActive = stillBolting;
            } else {
                state.boltingActive = isBolting;
            }
        } catch (Throwable ignored) {
            state.boltingActive = false;
        }

        // 3. Tick reload state machine (feeds ammo from FakePlayer inventory once feed time elapses!).
        try {
            Object reloadType = sdh.reloadStateType != null ? sdh.reloadStateType.get(data) : null;
            boolean isReloading = isReloadStateTypeReloading(h, reloadType);
            if (isReloading && h.abstractGunTickReload != null) {
                Object nextState = h.abstractGunTickReload.invokeExact(gunItem, data, gunStack, shooter);
                Object nextType = extractReloadStateType(h, nextState);
                boolean stillReloading = isReloadStateTypeReloading(h, nextType);
                if (nextType != null) {
                    sdh.reloadStateType.set(data, nextType);
                } else {
                    Object notReloading = resolveNotReloadingConstant(h, reloadType);
                    if (notReloading != null) {
                        sdh.reloadStateType.set(data, notReloading);
                    }
                }
                if (!stillReloading && sdh.reloadTimestamp != null) {
                    sdh.reloadTimestamp.set(data, -1L);
                }
                state.reloadingActive = stillReloading;
            } else {
                state.reloadingActive = isReloading;
            }
        } catch (Throwable ignored) {
            state.reloadingActive = false;
        }
    }

    private static void startReloadOnOperator(
            TaczApiHandles h,
            Object op,
            OperatorHandles oph,
            FakePlayer fp,
            Object data,
            ShooterDataHandles sdh,
            ItemStack fpGun,
            CompanionGunState state,
            long nowMs
    ) throws Throwable {
        // Exit ADS smoothly before starting reload so TaCZ reload-aim rules stay aligned.
        clearSprintAndSyncAim(oph, op, data, sdh, fp, false, 0.0F, nowMs);
        if (oph.reload != null) {
            oph.reload.invokeExact(op);
        }
        if (sdh != null && sdh.reloadStateType != null) {
            Object rt = sdh.reloadStateType.get(data);
            boolean reloading = isReloadStateTypeReloading(h, rt);
            state.reloadingActive = reloading;
            if (reloading) {
                tickFakePlayerGunState(h, fp, data, sdh, fpGun, state);
            }
        } else {
            state.reloadingActive = true;
        }
    }

    private static boolean canStartReload(
            TaczApiHandles h,
            FakePlayer fp,
            ItemStack fpGun,
            OalgoCompanionEntity companion
    ) {
        try {
            if (fpGun != null && !fpGun.isEmpty() && h.abstractGunCanReload != null) {
                Item item = fpGun.getItem();
                if (h.itemRoleCache.get(item.getClass()).isAbstractGun) {
                    Object gunItem = item;
                    LivingEntity shooter = fp;
                    if ((boolean) h.abstractGunCanReload.invokeExact(gunItem, shooter, fpGun)) {
                        return true;
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return countCompatibleAmmo(companion.getInventory(), fpGun) > 0;
    }

    private static Object resolveIGun(TaczApiHandles h, ItemStack gunStack) throws Throwable {
        Item item = gunStack.getItem();
        if (h.itemRoleCache.get(item.getClass()).isGun) {
            return item;
        }
        return h.iGunGetOrNull != null ? h.iGunGetOrNull.invokeExact(gunStack) : null;
    }

    private static int readAmmoCount(TaczApiHandles h, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty()) {
            return 0;
        }
        try {
            Object iGun = resolveIGun(h, gunStack);
            if (iGun == null) {
                return 0;
            }
            int mag = h.iGunGetCurrentAmmoCount != null
                    ? (int) h.iGunGetCurrentAmmoCount.invokeExact(iGun, gunStack) : 0;
            if (mag <= 0 && h.iGunUseDummyAmmo != null
                    && (boolean) h.iGunUseDummyAmmo.invokeExact(iGun, gunStack)
                    && h.iGunGetDummyAmmoAmount != null) {
                mag = (int) h.iGunGetDummyAmmoAmount.invokeExact(iGun, gunStack);
            }
            return Math.max(0, mag);
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static boolean readBulletInBarrel(TaczApiHandles h, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty() || h.iGunHasBulletInBarrel == null) {
            return false;
        }
        try {
            Object iGun = resolveIGun(h, gunStack);
            return iGun != null && (boolean) h.iGunHasBulletInBarrel.invokeExact(iGun, gunStack);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean readUseInventoryAmmo(TaczApiHandles h, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty() || h.iGunUseInventoryAmmo == null) {
            return false;
        }
        try {
            Object iGun = resolveIGun(h, gunStack);
            return iGun != null && (boolean) h.iGunUseInventoryAmmo.invokeExact(iGun, gunStack);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean hasFakePlayerInventoryAmmo(
            TaczApiHandles h,
            FakePlayer fp,
            ItemStack gunStack,
            OalgoCompanionEntity companion
    ) {
        try {
            Object iGun = resolveIGun(h, gunStack);
            if (iGun != null && h.iGunHasInventoryAmmo != null) {
                LivingEntity shooter = fp;
                if ((boolean) h.iGunHasInventoryAmmo.invokeExact(iGun, shooter, gunStack, true)) {
                    return true;
                }
            }
        } catch (Throwable ignored) {
        }
        return countCompatibleAmmo(companion.getInventory(), gunStack) > 0;
    }

    private static long currentGunTimeMs(TaczApiHandles h) {
        if (h.gunTimeNowMillis != null) {
            try {
                return (long) h.gunTimeNowMillis.invokeExact();
            } catch (Throwable ignored) {
            }
        }
        return System.currentTimeMillis();
    }

    private static float resolveCachedAimTimeSec(String gunId, String animCategory) {
        if (gunId != null && !gunId.isEmpty()) {
            CachedGunSpec cached = GUN_SPEC_CACHE.get(gunId);
            if (cached != null) {
                return cached.spec().aimTimeSec();
            }
        }
        return isPistolCategory(animCategory) ? DEFAULT_PISTOL_AIM_TIME_SEC : DEFAULT_RIFLE_AIM_TIME_SEC;
    }

    private static void syncUpperBodyAnimSafe(
            OalgoCompanionEntity companion,
            String animId,
            float blendSec,
            boolean loop,
            float durationSec
    ) {
        if (companion == null || animId == null || animId.isEmpty()) {
            return;
        }
        try {
            if (companion.level() != null && !companion.level().isClientSide() && companion.isAlive()) {
                CompanionAnimationController.triggerActionAnimation(
                        companion, animId, 1.0F, blendSec, loop,
                        CompanionAnimationController.LAYER_UPPER_BODY, durationSec);
            }
        } catch (Throwable ignored) {
        }
    }

    private static OperatorHandles resolveOperatorHandles(TaczApiHandles h, Object op) {
        if (h != null && h.iGunOperatorClass != null && h.iGunOperatorClass.isInstance(op) && h.opHandles != null) {
            return h.opHandles;
        }
        return OPERATOR_CACHE.get(op.getClass());
    }

    private static ShooterDataHandles resolveShooterDataHandles(TaczApiHandles h, Object data) {
        if (data == null) {
            return null;
        }
        if (h != null && h.shooterDataHolderClass == data.getClass() && h.sdhHandles != null) {
            return h.sdhHandles;
        }
        return SHOOTER_DATA_CACHE.get(data.getClass());
    }

    private static Object extractReloadStateType(TaczApiHandles h, Object reloadState) throws Throwable {
        if (reloadState == null) {
            return null;
        }
        ReloadStateHandles rsh = (h != null && h.reloadStateClass == reloadState.getClass() && h.reloadState != null)
                ? h.reloadState
                : RELOAD_STATE_CACHE.get(reloadState.getClass());
        return rsh.getStateType != null ? rsh.getStateType.invokeExact(reloadState) : null;
    }

    private static boolean isReloadStateTypeReloading(TaczApiHandles h, Object stateType) throws Throwable {
        if (stateType == null) {
            return false;
        }
        ReloadStateTypeHandles rsth = (h != null && h.reloadStateTypeClass == stateType.getClass()
                && h.reloadStateType != null)
                ? h.reloadStateType
                : RELOAD_STATE_TYPE_CACHE.get(stateType.getClass());
        return rsth.isReloading != null && (boolean) rsth.isReloading.invokeExact(stateType);
    }

    private static Object resolveNotReloadingConstant(TaczApiHandles h, Object stateType) {
        if (h != null && h.reloadStateType != null && h.reloadStateType.notReloading != null) {
            return h.reloadStateType.notReloading;
        }
        if (stateType != null) {
            return RELOAD_STATE_TYPE_CACHE.get(stateType.getClass()).notReloading;
        }
        return null;
    }

    private static boolean isShootResult(Object shootResObj, Object cachedConstant, String fallbackName) {
        if (shootResObj == null) {
            return false;
        }
        if (cachedConstant != null) {
            return shootResObj == cachedConstant;
        }
        return fallbackName.equals(shootResultName(shootResObj));
    }

    private static String shootResultName(Object shootResObj) {
        if (shootResObj == null) {
            return "UNKNOWN_FAIL";
        }
        return (shootResObj instanceof Enum<?> e) ? e.name() : shootResObj.toString();
    }

    // -------------------------------------------------------------------------
    // Zero-Allocation ASCII String Helpers
    // -------------------------------------------------------------------------

    private static float clampUnit(float v) {
        if (!Float.isFinite(v) || v <= 0.0F) {
            return 0.0F;
        }
        return Math.min(1.0F, v);
    }

    private static boolean equalsIgnoreCaseRange(String s, int offset, int len, String lowerTarget) {
        return len == lowerTarget.length() && s.regionMatches(true, offset, lowerTarget, 0, len);
    }

    private static boolean endsWithIgnoreCaseRange(String s, int offset, int len, String lowerSuffix) {
        int sLen = lowerSuffix.length();
        return len >= sLen && s.regionMatches(true, offset + len - sLen, lowerSuffix, 0, sLen);
    }

    private static boolean containsIgnoreCaseRange(String s, int offset, int len, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        if (len < nLen) {
            return false;
        }
        char firstLower = lowerNeedle.charAt(0);
        char firstUpper = (firstLower >= 'a' && firstLower <= 'z') ? (char) (firstLower - 32) : firstLower;
        int limit = offset + len - nLen;
        for (int i = offset; i <= limit; i++) {
            char c = s.charAt(i);
            if ((c == firstLower || c == firstUpper) && s.regionMatches(true, i, lowerNeedle, 0, nLen)) {
                return true;
            }
        }
        return false;
    }

    private static boolean containsPistolM9Token(String s, int start, int end) {
        for (int i = start; i + 1 < end; i++) {
            char c0 = s.charAt(i);
            if ((c0 == 'm' || c0 == 'M') && s.charAt(i + 1) == '9') {
                // Reject Barrett M95 / M98B sniper rifles (digit immediately following "m9").
                if (i + 2 < end) {
                    char next = s.charAt(i + 2);
                    if (next >= '0' && next <= '9') {
                        continue;
                    }
                }
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Cached MethodHandle & VarHandle Containers (Zero Compile-Time TaCZ Deps)
    // -------------------------------------------------------------------------

    private static TaczApiHandles handles() {
        TaczApiHandles h = cachedHandles;
        if (h == null) {
            synchronized (TaczCompanionBridge.class) {
                h = cachedHandles;
                if (h == null) {
                    h = new TaczApiHandles();
                    cachedHandles = h;
                }
            }
        }
        return h;
    }

    private static Class<?> loadClass(String fqcn) {
        try {
            return Class.forName(fqcn, false, TaczCompanionBridge.class.getClassLoader());
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static MethodHandle lookupStatic(
            Class<?> owner,
            String name,
            MethodType exactTargetType,
            Class<?> rawReturnType,
            Class<?>... rawParamTypes
    ) {
        if (owner == null) {
            return null;
        }
        if (rawReturnType != null) {
            try {
                MethodHandle mh = PUBLIC_LOOKUP.findStatic(
                        owner, name, MethodType.methodType(rawReturnType, rawParamTypes));
                return mh.asType(exactTargetType);
            } catch (Throwable ignored) {
            }
        }
        try {
            Method m = owner.getMethod(name, rawParamTypes);
            return PUBLIC_LOOKUP.unreflect(m).asType(exactTargetType);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static MethodHandle lookupVirtual(
            Class<?> owner,
            String name,
            MethodType exactTargetType,
            Class<?> rawReturnType,
            Class<?>... rawParamTypes
    ) {
        if (owner == null) {
            return null;
        }
        if (rawReturnType != null) {
            try {
                MethodHandle mh = PUBLIC_LOOKUP.findVirtual(
                        owner, name, MethodType.methodType(rawReturnType, rawParamTypes));
                return mh.asType(exactTargetType);
            } catch (Throwable ignored) {
            }
        }
        try {
            Method m = owner.getMethod(name, rawParamTypes);
            return PUBLIC_LOOKUP.unreflect(m).asType(exactTargetType);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static VarHandle lookupTypedVarHandle(Class<?> owner, String fieldName, Class<?> exactFieldType) {
        if (owner == null || exactFieldType == null) {
            return null;
        }
        try {
            return PUBLIC_LOOKUP.findVarHandle(owner, fieldName, exactFieldType);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static VarHandle lookupDynamicVarHandle(Class<?> owner, String fieldName, Class<?> preferredType) {
        if (owner == null) {
            return null;
        }
        if (preferredType != null) {
            try {
                return PUBLIC_LOOKUP.findVarHandle(owner, fieldName, preferredType);
            } catch (Throwable ignored) {
            }
        }
        try {
            Field f = owner.getField(fieldName);
            return PUBLIC_LOOKUP.unreflectVarHandle(f);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Object findEnumConstant(Class<?> enumClass, String name) {
        if (enumClass == null || !enumClass.isEnum()) {
            return null;
        }
        Object[] constants = enumClass.getEnumConstants();
        if (constants == null) {
            return null;
        }
        for (Object c : constants) {
            if (c instanceof Enum<?> e && name.equals(e.name())) {
                return c;
            }
        }
        return null;
    }

    /** Per-class cached {@link VarHandle}s for {@code ShooterDataHolder} (0 {@link Field} objects retained). */
    static final class ShooterDataHandles {
        final VarHandle baseTimestamp;
        final VarHandle shootTimestamp;
        final VarHandle drawTimestamp;
        final VarHandle boltTimestamp;
        final VarHandle isBolting;
        final VarHandle aimingProgress;
        final VarHandle aimingTimestamp;
        final VarHandle isAiming;
        final VarHandle reloadTimestamp;
        final VarHandle reloadStateType;
        final VarHandle currentGunItem;
        final VarHandle currentGunId;
        final VarHandle sprintTimeS;
        final VarHandle sprintTimestamp;
        final VarHandle isCrawling;

        ShooterDataHandles(Class<?> owner, Class<?> reloadStateTypeClass) {
            this.baseTimestamp = lookupTypedVarHandle(owner, "baseTimestamp", long.class);
            this.shootTimestamp = lookupTypedVarHandle(owner, "shootTimestamp", long.class);
            this.drawTimestamp = lookupTypedVarHandle(owner, "drawTimestamp", long.class);
            this.boltTimestamp = lookupTypedVarHandle(owner, "boltTimestamp", long.class);
            this.isBolting = lookupTypedVarHandle(owner, "isBolting", boolean.class);
            this.aimingProgress = lookupTypedVarHandle(owner, "aimingProgress", float.class);
            this.aimingTimestamp = lookupTypedVarHandle(owner, "aimingTimestamp", long.class);
            this.isAiming = lookupTypedVarHandle(owner, "isAiming", boolean.class);
            this.reloadTimestamp = lookupTypedVarHandle(owner, "reloadTimestamp", long.class);
            this.reloadStateType = lookupDynamicVarHandle(owner, "reloadStateType", reloadStateTypeClass);
            this.currentGunItem = lookupTypedVarHandle(owner, "currentGunItem", Supplier.class);
            this.currentGunId = lookupDynamicVarHandle(owner, "currentGunId", Identifier.class);
            this.sprintTimeS = lookupTypedVarHandle(owner, "sprintTimeS", float.class);
            this.sprintTimestamp = lookupTypedVarHandle(owner, "sprintTimestamp", long.class);
            this.isCrawling = lookupTypedVarHandle(owner, "isCrawling", boolean.class);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code IGunOperator}. */
    static final class OperatorHandles {
        final MethodHandle initialData;
        final MethodHandle draw;
        final MethodHandle aim;
        final MethodHandle reload;
        final MethodHandle bolt;
        final MethodHandle shoot;
        final MethodHandle getSynDrawCoolDown;
        final MethodHandle getDataHolder;

        OperatorHandles(Class<?> owner, Class<?> shootResultClass, Class<?> shooterDataHolderClass) {
            this.initialData = lookupVirtual(owner, "initialData", MT_VOID_OBJ, void.class);
            this.draw = lookupVirtual(owner, "draw", MT_VOID_OBJ_SUP, void.class, Supplier.class);
            this.aim = lookupVirtual(owner, "aim", MT_VOID_OBJ_BOOL, void.class, boolean.class);
            this.reload = lookupVirtual(owner, "reload", MT_VOID_OBJ, void.class);
            this.bolt = lookupVirtual(owner, "bolt", MT_VOID_OBJ, void.class);
            this.shoot = lookupVirtual(owner, "shoot", MT_OBJ_OBJ_SUP_SUP, shootResultClass,
                    Supplier.class, Supplier.class);
            this.getSynDrawCoolDown = lookupVirtual(owner, "getSynDrawCoolDown", MT_LONG_OBJ, long.class);
            this.getDataHolder = lookupVirtual(owner, "getDataHolder", MT_OBJ_OBJ, shooterDataHolderClass);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code CommonGunIndex}. */
    static final class GunIndexHandles {
        final MethodHandle getType;
        final MethodHandle getGunData;

        GunIndexHandles(Class<?> owner, Class<?> gunDataClass) {
            this.getType = lookupVirtual(owner, "getType", MT_OBJ_OBJ, String.class);
            this.getGunData = lookupVirtual(owner, "getGunData", MT_OBJ_OBJ, gunDataClass);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code GunData}. */
    static final class GunDataHandles {
        final MethodHandle getAmmoAmount;
        final MethodHandle getRoundsPerMinute;
        final MethodHandle getDrawTime;
        final MethodHandle getAimTime;
        final MethodHandle isForceAimExitOnReload;
        final MethodHandle getBulletData;

        GunDataHandles(Class<?> owner, Class<?> bulletDataClass) {
            this.getAmmoAmount = lookupVirtual(owner, "getAmmoAmount", MT_INT_OBJ, int.class);
            this.getRoundsPerMinute = lookupVirtual(owner, "getRoundsPerMinute", MT_INT_OBJ, int.class);
            this.getDrawTime = lookupVirtual(owner, "getDrawTime", MT_FLOAT_OBJ, float.class);
            this.getAimTime = lookupVirtual(owner, "getAimTime", MT_FLOAT_OBJ, float.class);
            this.isForceAimExitOnReload = lookupVirtual(owner, "isForceAimExitOnReload", MT_BOOL_OBJ, boolean.class);
            this.getBulletData = lookupVirtual(owner, "getBulletData", MT_OBJ_OBJ, bulletDataClass);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code BulletData}. */
    static final class BulletDataHandles {
        final MethodHandle getSpeed;
        final MethodHandle getGravity;
        final MethodHandle getPierce;
        final MethodHandle getExplosionData;

        BulletDataHandles(Class<?> owner, Class<?> explosionDataClass) {
            this.getSpeed = lookupVirtual(owner, "getSpeed", MT_DOUBLE_OBJ, float.class);
            this.getGravity = lookupVirtual(owner, "getGravity", MT_DOUBLE_OBJ, float.class);
            this.getPierce = lookupVirtual(owner, "getPierce", MT_INT_OBJ, int.class);
            this.getExplosionData = lookupVirtual(owner, "getExplosionData", MT_OBJ_OBJ, explosionDataClass);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code ExplosionData}. */
    static final class ExplosionDataHandles {
        final MethodHandle isExplode;
        final MethodHandle getRadius;

        ExplosionDataHandles(Class<?> owner) {
            this.isExplode = lookupVirtual(owner, "isExplode", MT_BOOL_OBJ, boolean.class);
            this.getRadius = lookupVirtual(owner, "getRadius", MT_FLOAT_OBJ, float.class);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code ReloadState}. */
    static final class ReloadStateHandles {
        final MethodHandle getStateType;
        final MethodHandle getCountDown;

        ReloadStateHandles(Class<?> owner, Class<?> reloadStateTypeClass) {
            this.getStateType = lookupVirtual(owner, "getStateType", MT_OBJ_OBJ, reloadStateTypeClass);
            this.getCountDown = lookupVirtual(owner, "getCountDown", MT_LONG_OBJ, long.class);
        }
    }

    /** Per-class cached exact-typed {@link MethodHandle}s for {@code ReloadState$StateType}. */
    static final class ReloadStateTypeHandles {
        final MethodHandle isReloading;
        final MethodHandle isReloadFinishing;
        final Object notReloading;

        ReloadStateTypeHandles(Class<?> owner) {
            this.isReloading = lookupVirtual(owner, "isReloading", MT_BOOL_OBJ, boolean.class);
            this.isReloadFinishing = lookupVirtual(owner, "isReloadFinishing", MT_BOOL_OBJ, boolean.class);
            this.notReloading = findEnumConstant(owner, "NOT_RELOADING");
        }
    }

    /** Per-{@link Item}-class classification cached once via {@link ClassValue}. */
    private static final class ItemRoleHandles {
        static final ItemRoleHandles NONE = new ItemRoleHandles(false, false, false, false);

        final boolean isGun;
        final boolean isAbstractGun;
        final boolean isAmmo;
        final boolean isAmmoBox;

        ItemRoleHandles(boolean isGun, boolean isAbstractGun, boolean isAmmo, boolean isAmmoBox) {
            this.isGun = isGun;
            this.isAbstractGun = isAbstractGun;
            this.isAmmo = isAmmo;
            this.isAmmoBox = isAmmoBox;
        }
    }

    private static final class TaczClassRefs {
        final Class<?> iGunClass;
        final Class<?> iAmmoClass;
        final Class<?> iAmmoBoxClass;
        final Class<?> iGunOperatorClass;
        final Class<?> abstractGunItemClass;
        final Class<?> shooterDataHolderClass;
        final Class<?> reloadStateClass;
        final Class<?> reloadStateTypeClass;
        final Class<?> shootResultClass;
        final Class<?> timelessApiClass;
        final Class<?> commonGunIndexClass;
        final Class<?> gunDataClass;
        final Class<?> bulletDataClass;
        final Class<?> explosionDataClass;
        final Class<?> gunTimeClass;

        TaczClassRefs() {
            this.iGunClass = loadClass("com.tacz.guns.api.item.IGun");
            this.iAmmoClass = loadClass("com.tacz.guns.api.item.IAmmo");
            this.iAmmoBoxClass = loadClass("com.tacz.guns.api.item.IAmmoBox");
            this.iGunOperatorClass = loadClass("com.tacz.guns.api.entity.IGunOperator");
            this.abstractGunItemClass = loadClass("com.tacz.guns.api.item.gun.AbstractGunItem");
            this.shooterDataHolderClass = loadClass("com.tacz.guns.entity.shooter.ShooterDataHolder");
            this.reloadStateClass = loadClass("com.tacz.guns.api.entity.ReloadState");
            this.reloadStateTypeClass = loadClass("com.tacz.guns.api.entity.ReloadState$StateType");
            this.shootResultClass = loadClass("com.tacz.guns.api.entity.ShootResult");
            this.timelessApiClass = loadClass("com.tacz.guns.api.TimelessAPI");
            this.commonGunIndexClass = loadClass("com.tacz.guns.resource.index.CommonGunIndex");
            this.gunDataClass = loadClass("com.tacz.guns.resource.pojo.data.gun.GunData");
            this.bulletDataClass = loadClass("com.tacz.guns.resource.pojo.data.gun.BulletData");
            this.explosionDataClass = loadClass("com.tacz.guns.resource.pojo.data.gun.ExplosionData");
            this.gunTimeClass = loadClass("com.tacz.guns.util.time.GunTime");
        }
    }

    private static final class TaczApiHandles {
        final boolean available;

        final Class<?> iGunClass;
        final Class<?> iAmmoClass;
        final Class<?> iAmmoBoxClass;
        final Class<?> iGunOperatorClass;
        final Class<?> abstractGunItemClass;
        final Class<?> shooterDataHolderClass;
        final Class<?> reloadStateClass;
        final Class<?> reloadStateTypeClass;
        final Class<?> shootResultClass;
        final Class<?> timelessApiClass;
        final Class<?> commonGunIndexClass;
        final Class<?> gunDataClass;
        final Class<?> bulletDataClass;
        final Class<?> explosionDataClass;
        final Class<?> gunTimeClass;

        final MethodHandle iGunGetOrNull;
        final MethodHandle iGunGetGunId;
        final MethodHandle iGunGetCurrentAmmoCount;
        final MethodHandle iGunHasBulletInBarrel;
        final MethodHandle iGunUseDummyAmmo;
        final MethodHandle iGunGetDummyAmmoAmount;
        final MethodHandle iGunGetMaxDummyAmmoAmount;
        final MethodHandle iGunUseInventoryAmmo;
        final MethodHandle iGunHasInventoryAmmo;
        final MethodHandle iGunGetRpm;
        final MethodHandle iGunHasHeatData;
        final MethodHandle iGunIsOverheatLocked;

        final MethodHandle iAmmoIsAmmoOfGun;

        final MethodHandle iAmmoBoxIsAmmoBoxOfGun;
        final MethodHandle iAmmoBoxGetAmmoCount;
        final MethodHandle iAmmoBoxIsCreative;
        final MethodHandle iAmmoBoxIsAllTypeCreative;

        final MethodHandle iGunOpFromLiving;

        final MethodHandle abstractGunCanReload;
        final MethodHandle abstractGunTickReload;
        final MethodHandle abstractGunTickBolt;
        final MethodHandle abstractGunTickHeat;

        final MethodHandle timelessGetCommonGunIndex;
        final MethodHandle gunTimeNowMillis;

        // Pre-warmed ClassValue-backed handle containers for standard TaCZ classes.
        final OperatorHandles opHandles;
        final ShooterDataHandles sdhHandles;
        final GunIndexHandles gunIndex;
        final GunDataHandles gunData;
        final BulletDataHandles bulletData;
        final ExplosionDataHandles explosionData;
        final ReloadStateHandles reloadState;
        final ReloadStateTypeHandles reloadStateType;

        // Pre-resolved ShootResult enum constants for 1-cycle identity dispatch.
        final Object srSuccess;
        final Object srCoolDown;
        final Object srNoAmmo;
        final Object srNotDraw;
        final Object srNeedBolt;
        final Object srIsReloading;
        final Object srIsDrawing;
        final Object srIsBolting;
        final Object srIsSprinting;
        final Object srOverheated;

        final ClassValue<ItemRoleHandles> itemRoleCache;

        TaczApiHandles() {
            this.iGunClass = TACZ_CLASSES.iGunClass;
            this.iAmmoClass = TACZ_CLASSES.iAmmoClass;
            this.iAmmoBoxClass = TACZ_CLASSES.iAmmoBoxClass;
            this.iGunOperatorClass = TACZ_CLASSES.iGunOperatorClass;
            this.abstractGunItemClass = TACZ_CLASSES.abstractGunItemClass;
            this.shooterDataHolderClass = TACZ_CLASSES.shooterDataHolderClass;
            this.reloadStateClass = TACZ_CLASSES.reloadStateClass;
            this.reloadStateTypeClass = TACZ_CLASSES.reloadStateTypeClass;
            this.shootResultClass = TACZ_CLASSES.shootResultClass;
            this.timelessApiClass = TACZ_CLASSES.timelessApiClass;
            this.commonGunIndexClass = TACZ_CLASSES.commonGunIndexClass;
            this.gunDataClass = TACZ_CLASSES.gunDataClass;
            this.bulletDataClass = TACZ_CLASSES.bulletDataClass;
            this.explosionDataClass = TACZ_CLASSES.explosionDataClass;
            this.gunTimeClass = TACZ_CLASSES.gunTimeClass;

            this.iGunGetOrNull = lookupStatic(iGunClass, "getIGunOrNull", MT_OBJ_STACK, iGunClass, ItemStack.class);
            this.iGunGetGunId = lookupVirtual(iGunClass, "getGunId", MT_OBJ_OBJ_STACK, Identifier.class, ItemStack.class);
            this.iGunGetCurrentAmmoCount =
                    lookupVirtual(iGunClass, "getCurrentAmmoCount", MT_INT_OBJ_STACK, int.class, ItemStack.class);
            this.iGunHasBulletInBarrel =
                    lookupVirtual(iGunClass, "hasBulletInBarrel", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);
            this.iGunUseDummyAmmo =
                    lookupVirtual(iGunClass, "useDummyAmmo", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);
            this.iGunGetDummyAmmoAmount =
                    lookupVirtual(iGunClass, "getDummyAmmoAmount", MT_INT_OBJ_STACK, int.class, ItemStack.class);
            this.iGunGetMaxDummyAmmoAmount =
                    lookupVirtual(iGunClass, "getMaxDummyAmmoAmount", MT_INT_OBJ_STACK, int.class, ItemStack.class);
            this.iGunUseInventoryAmmo =
                    lookupVirtual(iGunClass, "useInventoryAmmo", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);
            this.iGunHasInventoryAmmo = lookupVirtual(iGunClass, "hasInventoryAmmo", MT_BOOL_OBJ_LIVING_STACK_BOOL,
                    boolean.class, LivingEntity.class, ItemStack.class, boolean.class);
            this.iGunGetRpm = lookupVirtual(iGunClass, "getRPM", MT_INT_OBJ_STACK, int.class, ItemStack.class);
            this.iGunHasHeatData =
                    lookupVirtual(iGunClass, "hasHeatData", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);
            this.iGunIsOverheatLocked =
                    lookupVirtual(iGunClass, "isOverheatLocked", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);

            this.iAmmoIsAmmoOfGun = lookupVirtual(iAmmoClass, "isAmmoOfGun", MT_BOOL_OBJ_STACK_STACK,
                    boolean.class, ItemStack.class, ItemStack.class);

            this.iAmmoBoxIsAmmoBoxOfGun = lookupVirtual(iAmmoBoxClass, "isAmmoBoxOfGun", MT_BOOL_OBJ_STACK_STACK,
                    boolean.class, ItemStack.class, ItemStack.class);
            this.iAmmoBoxGetAmmoCount =
                    lookupVirtual(iAmmoBoxClass, "getAmmoCount", MT_INT_OBJ_STACK, int.class, ItemStack.class);
            this.iAmmoBoxIsCreative =
                    lookupVirtual(iAmmoBoxClass, "isCreative", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);
            this.iAmmoBoxIsAllTypeCreative =
                    lookupVirtual(iAmmoBoxClass, "isAllTypeCreative", MT_BOOL_OBJ_STACK, boolean.class, ItemStack.class);

            this.iGunOpFromLiving = lookupStatic(iGunOperatorClass, "fromLivingEntity", MT_OBJ_LIVING,
                    iGunOperatorClass, LivingEntity.class);

            this.abstractGunCanReload = lookupVirtual(abstractGunItemClass, "canReload", MT_BOOL_OBJ_LIVING_STACK,
                    boolean.class, LivingEntity.class, ItemStack.class);
            this.abstractGunTickReload = shooterDataHolderClass != null
                    ? lookupVirtual(abstractGunItemClass, "tickReload", MT_OBJ_OBJ_OBJ_STACK_LIVING, reloadStateClass,
                            shooterDataHolderClass, ItemStack.class, LivingEntity.class)
                    : null;
            this.abstractGunTickBolt = shooterDataHolderClass != null
                    ? lookupVirtual(abstractGunItemClass, "tickBolt", MT_BOOL_OBJ_OBJ_STACK_LIVING, boolean.class,
                            shooterDataHolderClass, ItemStack.class, LivingEntity.class)
                    : null;
            this.abstractGunTickHeat = shooterDataHolderClass != null
                    ? lookupVirtual(abstractGunItemClass, "tickHeat", MT_VOID_OBJ_OBJ_STACK_LIVING, void.class,
                            shooterDataHolderClass, ItemStack.class, LivingEntity.class)
                    : null;

            this.timelessGetCommonGunIndex = lookupStatic(timelessApiClass, "getCommonGunIndex", MT_OBJ_IDENT,
                    Optional.class, Identifier.class);
            this.gunTimeNowMillis = lookupStatic(gunTimeClass, "nowMillis", MT_LONG_NOARG, long.class);

            this.opHandles = iGunOperatorClass != null ? OPERATOR_CACHE.get(iGunOperatorClass) : null;
            this.sdhHandles = shooterDataHolderClass != null ? SHOOTER_DATA_CACHE.get(shooterDataHolderClass) : null;
            this.gunIndex = commonGunIndexClass != null ? GUN_INDEX_CACHE.get(commonGunIndexClass) : null;
            this.gunData = gunDataClass != null ? GUN_DATA_CACHE.get(gunDataClass) : null;
            this.bulletData = bulletDataClass != null ? BULLET_DATA_CACHE.get(bulletDataClass) : null;
            this.explosionData = explosionDataClass != null ? EXPLOSION_DATA_CACHE.get(explosionDataClass) : null;
            this.reloadState = reloadStateClass != null ? RELOAD_STATE_CACHE.get(reloadStateClass) : null;
            this.reloadStateType = reloadStateTypeClass != null ? RELOAD_STATE_TYPE_CACHE.get(reloadStateTypeClass) : null;

            this.srSuccess = findEnumConstant(shootResultClass, "SUCCESS");
            this.srCoolDown = findEnumConstant(shootResultClass, "COOL_DOWN");
            this.srNoAmmo = findEnumConstant(shootResultClass, "NO_AMMO");
            this.srNotDraw = findEnumConstant(shootResultClass, "NOT_DRAW");
            this.srNeedBolt = findEnumConstant(shootResultClass, "NEED_BOLT");
            this.srIsReloading = findEnumConstant(shootResultClass, "IS_RELOADING");
            this.srIsDrawing = findEnumConstant(shootResultClass, "IS_DRAWING");
            this.srIsBolting = findEnumConstant(shootResultClass, "IS_BOLTING");
            this.srIsSprinting = findEnumConstant(shootResultClass, "IS_SPRINTING");
            this.srOverheated = findEnumConstant(shootResultClass, "OVERHEATED");

            final Class<?> gunCls = this.iGunClass;
            final Class<?> absGunCls = this.abstractGunItemClass;
            final Class<?> ammoCls = this.iAmmoClass;
            final Class<?> ammoBoxCls = this.iAmmoBoxClass;
            this.itemRoleCache = new ClassValue<>() {
                @Override
                protected ItemRoleHandles computeValue(Class<?> itemCls) {
                    boolean isGun = gunCls != null && gunCls.isAssignableFrom(itemCls);
                    boolean isAbs = absGunCls != null && absGunCls.isAssignableFrom(itemCls);
                    boolean isAmmo = ammoCls != null && ammoCls.isAssignableFrom(itemCls);
                    boolean isBox = ammoBoxCls != null && ammoBoxCls.isAssignableFrom(itemCls);
                    if (!isGun && !isAbs && !isAmmo && !isBox) {
                        return ItemRoleHandles.NONE;
                    }
                    return new ItemRoleHandles(isGun, isAbs, isAmmo, isBox);
                }
            };

            this.available = iGunClass != null
                    && iGunOperatorClass != null
                    && iGunGetOrNull != null
                    && iGunOpFromLiving != null
                    && opHandles != null
                    && opHandles.shoot != null;
        }
    }

    // -------------------------------------------------------------------------
    // Package-Private Pure-Java Test Probes (Unit-Test ClassValue/VarHandle/MH)
    // -------------------------------------------------------------------------

    record CacheStats(
            long shooterDataComputes,
            long operatorComputes,
            long gunIndexComputes,
            long gunDataComputes,
            long bulletDataComputes,
            long explosionDataComputes,
            long reloadStateComputes,
            long reloadStateTypeComputes,
            long gunSpecCacheHits,
            long gunSpecCacheMisses
    ) {
    }

    record ShooterDataSnapshot(
            long baseTimestamp,
            long shootTimestamp,
            long drawTimestamp,
            long boltTimestamp,
            boolean isBolting,
            float aimingProgress,
            long aimingTimestamp,
            boolean isAiming,
            long reloadTimestamp,
            Object reloadStateType,
            Object currentGunItem,
            Object currentGunId,
            float sprintTimeS,
            long sprintTimestamp,
            boolean isCrawling
    ) {
    }

    record OperatorInvocationResult(
            Object shootResult,
            String shootResultName,
            long drawCoolDown,
            Object dataHolder
    ) {
    }

    static CacheStats cacheStatsForTest() {
        return new CacheStats(
                SHOOTER_DATA_COMPUTES.get(),
                OPERATOR_COMPUTES.get(),
                GUN_INDEX_COMPUTES.get(),
                GUN_DATA_COMPUTES.get(),
                BULLET_DATA_COMPUTES.get(),
                EXPLOSION_DATA_COMPUTES.get(),
                RELOAD_STATE_COMPUTES.get(),
                RELOAD_STATE_TYPE_COMPUTES.get(),
                GUN_SPEC_CACHE_HITS.get(),
                GUN_SPEC_CACHE_MISSES.get()
        );
    }

    static void clearGunSpecCacheForTest() {
        GUN_SPEC_CACHE.clear();
    }

    static ShooterDataSnapshot readShooterDataForTest(Object data) {
        if (data == null) {
            return null;
        }
        ShooterDataHandles sdh = SHOOTER_DATA_CACHE.get(data.getClass());
        return new ShooterDataSnapshot(
                sdh.baseTimestamp != null ? (long) sdh.baseTimestamp.get(data) : 0L,
                sdh.shootTimestamp != null ? (long) sdh.shootTimestamp.get(data) : 0L,
                sdh.drawTimestamp != null ? (long) sdh.drawTimestamp.get(data) : 0L,
                sdh.boltTimestamp != null ? (long) sdh.boltTimestamp.get(data) : 0L,
                sdh.isBolting != null && (boolean) sdh.isBolting.get(data),
                sdh.aimingProgress != null ? (float) sdh.aimingProgress.get(data) : 0.0F,
                sdh.aimingTimestamp != null ? (long) sdh.aimingTimestamp.get(data) : 0L,
                sdh.isAiming != null && (boolean) sdh.isAiming.get(data),
                sdh.reloadTimestamp != null ? (long) sdh.reloadTimestamp.get(data) : 0L,
                sdh.reloadStateType != null ? sdh.reloadStateType.get(data) : null,
                sdh.currentGunItem != null ? sdh.currentGunItem.get(data) : null,
                sdh.currentGunId != null ? sdh.currentGunId.get(data) : null,
                sdh.sprintTimeS != null ? (float) sdh.sprintTimeS.get(data) : 0.0F,
                sdh.sprintTimestamp != null ? (long) sdh.sprintTimestamp.get(data) : 0L,
                sdh.isCrawling != null && (boolean) sdh.isCrawling.get(data)
        );
    }

    static void writeShooterDataForTest(
            Object data,
            long baseTs,
            long shootTs,
            long drawTs,
            long boltTs,
            boolean bolting,
            float aimingProgress,
            long aimingTs,
            boolean aiming,
            long reloadTs,
            Object reloadStateType,
            Supplier<?> gunSupplier,
            Object gunId,
            float sprintTimeS,
            long sprintTs,
            boolean crawling
    ) {
        ShooterDataHandles sdh = SHOOTER_DATA_CACHE.get(data.getClass());
        if (sdh.baseTimestamp != null) {
            sdh.baseTimestamp.set(data, baseTs);
        }
        if (sdh.shootTimestamp != null) {
            sdh.shootTimestamp.set(data, shootTs);
        }
        if (sdh.drawTimestamp != null) {
            sdh.drawTimestamp.set(data, drawTs);
        }
        if (sdh.boltTimestamp != null) {
            sdh.boltTimestamp.set(data, boltTs);
        }
        if (sdh.isBolting != null) {
            sdh.isBolting.set(data, bolting);
        }
        if (sdh.aimingProgress != null) {
            sdh.aimingProgress.set(data, aimingProgress);
        }
        if (sdh.aimingTimestamp != null) {
            sdh.aimingTimestamp.set(data, aimingTs);
        }
        if (sdh.isAiming != null) {
            sdh.isAiming.set(data, aiming);
        }
        if (sdh.reloadTimestamp != null) {
            sdh.reloadTimestamp.set(data, reloadTs);
        }
        if (sdh.reloadStateType != null) {
            sdh.reloadStateType.set(data, reloadStateType);
        }
        if (sdh.currentGunItem != null) {
            sdh.currentGunItem.set(data, gunSupplier);
        }
        if (sdh.currentGunId != null) {
            sdh.currentGunId.set(data, gunId);
        }
        if (sdh.sprintTimeS != null) {
            sdh.sprintTimeS.set(data, sprintTimeS);
        }
        if (sdh.sprintTimestamp != null) {
            sdh.sprintTimestamp.set(data, sprintTs);
        }
        if (sdh.isCrawling != null) {
            sdh.isCrawling.set(data, crawling);
        }
    }

    static GunStaticSpec extractGunSpecForTest(String gunId, Object commonGunIndex) {
        return resolveOrExtractGunSpec(null, gunId, commonGunIndex);
    }

    static OperatorInvocationResult invokeOperatorForTest(
            Object op,
            Supplier<Float> pitchSup,
            Supplier<Float> yawSup,
            boolean aiming,
            boolean triggerInitial,
            boolean triggerReload,
            boolean triggerBolt
    ) throws Throwable {
        OperatorHandles oph = OPERATOR_CACHE.get(op.getClass());
        if (triggerInitial && oph.initialData != null) {
            oph.initialData.invokeExact(op);
        }
        if (oph.aim != null) {
            oph.aim.invokeExact(op, aiming);
        }
        if (triggerReload && oph.reload != null) {
            oph.reload.invokeExact(op);
        }
        if (triggerBolt && oph.bolt != null) {
            oph.bolt.invokeExact(op);
        }
        Object shootRes = oph.shoot != null ? oph.shoot.invokeExact(op, pitchSup, yawSup) : null;
        long cd = oph.getSynDrawCoolDown != null ? (long) oph.getSynDrawCoolDown.invokeExact(op) : -1L;
        Object dh = oph.getDataHolder != null ? oph.getDataHolder.invokeExact(op) : null;
        return new OperatorInvocationResult(shootRes, shootResultName(shootRes), cd, dh);
    }

    static Object extractReloadStateTypeForTest(Object reloadState) throws Throwable {
        return extractReloadStateType(null, reloadState);
    }

    static boolean isReloadingStateTypeForTest(Object stateType) throws Throwable {
        return isReloadStateTypeReloading(null, stateType);
    }

    static Object notReloadingConstantForTest(Object stateType) {
        return resolveNotReloadingConstant(null, stateType);
    }
}
