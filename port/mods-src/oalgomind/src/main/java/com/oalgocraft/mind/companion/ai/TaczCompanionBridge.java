package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Locale;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.util.FakePlayer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure server-safe, 100% reflection/MethodHandle-backed bridge allowing {@link OalgoCompanionEntity}
 * to detect, inspect, aim, reload, bolt-cycle, and fire real TaCZ firearms
 * ({@code tacz:modern_kinetic_gun} / {@code com.tacz.guns.api.item.IGun}) using the companion's
 * {@link FakePlayer} without ANY compile-time TaCZ dependency.
 *
 * <p>All reflection handles are lazily resolved once and cached. When TaCZ is absent (including
 * standalone JUnit runs or servers without TaCZ installed), every method degrades gracefully
 * without ever throwing {@link NoClassDefFoundError} or {@link LinkageError}.</p>
 */
public final class TaczCompanionBridge {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    public static final String ANIM_RIFLE_ADS = "combat_rifle_ads";
    public static final String ANIM_RIFLE_RECOIL = "combat_rifle_recoil";
    public static final String ANIM_PISTOL_ADS = "combat_pistol_ads";
    public static final String ANIM_PISTOL_RECOIL = "combat_pistol_recoil";
    public static final String ANIM_GUN_RELOAD = "combat_gun_reload";

    public static final double DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK = 12.0;
    public static final double DEFAULT_BULLET_GRAVITY_PER_TICK_SQ = 0.025;
    /** Forward muzzle offset placing FakePlayer bullet spawn outside the companion's 0.6x1.8x0.6 AABB. */
    public static final double MUZZLE_FORWARD_OFFSET = 0.68;
    public static final double MUZZLE_MAX_OFFSET = 1.10;
    private static final double MUZZLE_WALL_BACKOFF = 0.12;
    private static final long BASE_TIMESTAMP_WARMUP_MS = 5_000L;

    private static final Set<String> NON_GUN_TACZ_PATHS = Set.of(
            "ammo", "ammo_box", "attachment", "gun_smith_table", "ammo_workbench",
            "workbench_a", "workbench_b", "workbench_c", "target", "statue",
            "target_minecart", "ammo_storage", "ammo_storage_gold", "ammo_storage_diamond"
    );

    private static final ConcurrentHashMap<UUID, CompanionGunState> STATES = new ConcurrentHashMap<>();
    private static volatile TaczHandles cachedHandles;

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

    private static final class CompanionGunState {
        volatile String lastDrawnGunId = "";
        volatile boolean reloadingActive = false;
        volatile boolean boltingActive = false;
        volatile long lastFireMs = 0L;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Static Classifiers & Animation Mappers (Unit-Testable, No MC)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} iff TaCZ runtime API classes ({@code IGun} &amp; {@code IGunOperator})
     * are present on the classpath and resolved cleanly. Never throws when TaCZ is absent.
     */
    public static boolean isTaczLoaded() {
        return handles().available;
    }

    /**
     * Pure-Java item ID detector recognizing TaCZ firearms such as {@code tacz:modern_kinetic_gun}
     * while rejecting TaCZ ammo, ammo boxes, attachments, and workbenches.
     */
    public static boolean isTaczGunId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        String norm = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = norm.indexOf(':');
        if (colon <= 0) {
            return false;
        }
        String ns = norm.substring(0, colon);
        String path = norm.substring(colon + 1);
        if (!"tacz".equals(ns)) {
            return false;
        }
        if (NON_GUN_TACZ_PATHS.contains(path)) {
            return false;
        }
        return path.equals("modern_kinetic_gun")
                || path.endsWith("_gun")
                || path.contains("kinetic_gun");
    }

    /**
     * Pure-Java classifier deciding whether a TaCZ gun type (e.g. {@code "pistol"}, {@code "rifle"},
     * {@code "smg"}, {@code "shotgun"}, {@code "sniper"}, {@code "mg"}) or gun ID should use
     * pistol ADS/recoil animations instead of rifle animations.
     */
    public static boolean isPistolCategory(String gunTypeOrId) {
        if (gunTypeOrId == null || gunTypeOrId.isBlank()) {
            return false;
        }
        String low = gunTypeOrId.trim().toLowerCase(Locale.ROOT);
        return low.equals("pistol")
                || low.contains("pistol")
                || low.contains("handgun")
                || low.contains("revolver")
                || low.contains("glock")
                || low.contains("deagle")
                || low.contains("m1911")
                || low.contains("beretta")
                || low.contains("m9")
                || low.contains("p320")
                || low.contains("cz75")
                || low.contains("usp")
                || low.contains("makarov")
                || low.contains("tt33");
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
     * Pure-Java priority score for selecting the best TaCZ firearm in inventory.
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
        String type = gunType == null ? "" : gunType.trim().toLowerCase(Locale.ROOT);
        score += switch (type) {
            case "rifle", "mg" -> 22.0;
            case "smg" -> 18.0;
            case "sniper" -> 16.0;
            case "shotgun" -> 14.0;
            case "pistol" -> 10.0;
            case "rpg" -> 6.0;
            default -> 12.0;
        };
        return score;
    }

    // -------------------------------------------------------------------------
    // Runtime Detection, Inspection & Inventory Scanning (100% Reflection-Safe)
    // -------------------------------------------------------------------------

    /**
     * Returns {@code true} if {@code stack} is a TaCZ firearm (checked via reflected
     * {@code IGun.getIGunOrNull(stack)} when TaCZ is loaded, falling back to registry ID check).
     */
    public static boolean isTaczGun(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        TaczHandles h = handles();
        if (h.available && h.iGunGetOrNull != null) {
            try {
                if (h.iGunGetOrNull.invoke(stack) != null) {
                    return true;
                }
            } catch (Throwable ignored) {
            }
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null && isTaczGunId(key.toString());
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
        if (companion == null || !isTaczLoaded()) {
            return TaczGunSlot.none();
        }
        CompanionInventory inv = companion.getInventory();
        int bestSlot = -1;
        TaczGunInfo bestInfo = TaczGunInfo.invalid();
        double bestScore = 0.0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !isTaczGun(stack)) {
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
        TaczHandles h = handles();
        if (!h.available) {
            return 0;
        }
        int total = 0;
        try {
            Object iGun = h.iGunGetOrNull != null ? h.iGunGetOrNull.invoke(gunStack) : null;
            if (iGun == null) {
                return 0;
            }
            if (h.iGunUseDummyAmmo != null && asBool(h.iGunUseDummyAmmo.invoke(iGun, gunStack))) {
                int dummy = h.iGunGetDummyAmmoAmount != null
                        ? asInt(h.iGunGetDummyAmmoAmount.invoke(iGun, gunStack), 0) : 0;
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

    private static int countAmmoInStack(TaczHandles h, ItemStack gunStack, ItemStack candidate) {
        if (candidate == null || candidate.isEmpty()) {
            return 0;
        }
        try {
            if (h.iAmmoGetOrNull != null && h.iAmmoIsAmmoOfGun != null) {
                Object iAmmo = h.iAmmoGetOrNull.invoke(candidate);
                if (iAmmo != null && asBool(h.iAmmoIsAmmoOfGun.invoke(iAmmo, gunStack, candidate))) {
                    return candidate.getCount();
                }
            }
            if (h.iAmmoBoxClass != null && h.iAmmoBoxClass.isInstance(candidate.getItem())) {
                Object box = candidate.getItem();
                if (h.iAmmoBoxIsCreative != null && asBool(h.iAmmoBoxIsCreative.invoke(box, candidate))) {
                    if (h.iAmmoBoxIsAllTypeCreative != null
                            && asBool(h.iAmmoBoxIsAllTypeCreative.invoke(box, candidate))) {
                        return 999;
                    }
                    if (h.iAmmoBoxIsAmmoBoxOfGun != null
                            && asBool(h.iAmmoBoxIsAmmoBoxOfGun.invoke(box, gunStack, candidate))) {
                        return 999;
                    }
                }
                if (h.iAmmoBoxIsAmmoBoxOfGun != null
                        && asBool(h.iAmmoBoxIsAmmoBoxOfGun.invoke(box, gunStack, candidate))) {
                    int count = h.iAmmoBoxGetAmmoCount != null
                            ? asInt(h.iAmmoBoxGetAmmoCount.invoke(box, candidate), 0) : 0;
                    return Math.max(0, count);
                }
            }
        } catch (Throwable ignored) {
        }
        return 0;
    }

    /**
     * Inspects a TaCZ firearm {@link ItemStack} using pure server-safe reflection
     * ({@code IGun} + {@code TimelessAPI.getCommonGunIndex}). Never touches client classes.
     */
    public static TaczGunInfo inspectGun(OalgoCompanionEntity companion, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty()) {
            return TaczGunInfo.invalid();
        }
        TaczHandles h = handles();
        if (!h.available || h.iGunGetOrNull == null) {
            return TaczGunInfo.invalid();
        }
        try {
            Object iGun = h.iGunGetOrNull.invoke(gunStack);
            if (iGun == null) {
                return TaczGunInfo.invalid();
            }
            Object gunIdObj = h.iGunGetGunId != null ? h.iGunGetGunId.invoke(iGun, gunStack) : null;
            String gunId = gunIdObj != null ? gunIdObj.toString() : "";
            int ammoInMag = h.iGunGetCurrentAmmoCount != null
                    ? asInt(h.iGunGetCurrentAmmoCount.invoke(iGun, gunStack), 0) : 0;
            boolean barrel = h.iGunHasBulletInBarrel != null
                    && asBool(h.iGunHasBulletInBarrel.invoke(iGun, gunStack));
            boolean useDummy = h.iGunUseDummyAmmo != null
                    && asBool(h.iGunUseDummyAmmo.invoke(iGun, gunStack));
            int maxAmmo = -1;
            if (useDummy && h.iGunGetDummyAmmoAmount != null) {
                int dummyAmt = asInt(h.iGunGetDummyAmmoAmount.invoke(iGun, gunStack), 0);
                if (ammoInMag <= 0 && dummyAmt > 0) {
                    ammoInMag = dummyAmt;
                }
                if (h.iGunGetMaxDummyAmmoAmount != null) {
                    maxAmmo = asInt(h.iGunGetMaxDummyAmmoAmount.invoke(iGun, gunStack), maxAmmo);
                }
            }
            boolean overheatLocked = h.iGunHasHeatData != null && h.iGunIsOverheatLocked != null
                    && asBool(h.iGunHasHeatData.invoke(iGun, gunStack))
                    && asBool(h.iGunIsOverheatLocked.invoke(iGun, gunStack));

            String gunType = "";
            int rpm = h.iGunGetRpm != null ? asInt(h.iGunGetRpm.invoke(iGun, gunStack), 300) : 300;
            float drawTimeSec = 0.5F;
            double speed = DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK;
            double gravity = DEFAULT_BULLET_GRAVITY_PER_TICK_SQ;
            int bulletPierce = 0;
            boolean explosive = false;
            float explosionRadius = 0.0F;

            if (gunIdObj instanceof Identifier ident && h.timelessGetCommonGunIndex != null) {
                Object optIdx = h.timelessGetCommonGunIndex.invoke(ident);
                if (optIdx instanceof Optional<?> opt && opt.isPresent()) {
                    Object idx = opt.get();
                    if (h.commonGunIndexGetType != null) {
                        Object t = h.commonGunIndexGetType.invoke(idx);
                        if (t != null) {
                            gunType = t.toString();
                        }
                    }
                    Object gunData = h.commonGunIndexGetGunData != null
                            ? h.commonGunIndexGetGunData.invoke(idx) : null;
                    if (gunData != null) {
                        if (maxAmmo < 0 && h.gunDataGetAmmoAmount != null) {
                            maxAmmo = asInt(h.gunDataGetAmmoAmount.invoke(gunData), -1);
                        }
                        if (rpm <= 0 && h.gunDataGetRoundsPerMinute != null) {
                            rpm = asInt(h.gunDataGetRoundsPerMinute.invoke(gunData), 300);
                        }
                        if (h.gunDataGetDrawTime != null) {
                            float dt = asFloat(h.gunDataGetDrawTime.invoke(gunData), 0.5F);
                            if (Float.isFinite(dt) && dt >= 0.0F) {
                                drawTimeSec = dt;
                            }
                        }
                        Object bulletData = h.gunDataGetBulletData != null
                                ? h.gunDataGetBulletData.invoke(gunData) : null;
                        if (bulletData != null) {
                            if (h.bulletDataGetSpeed != null) {
                                double spMps = asDouble(h.bulletDataGetSpeed.invoke(bulletData), 0.0);
                                if (Double.isFinite(spMps) && spMps > 1.0) {
                                    // TaCZ bullet speed is expressed in blocks/sec -> convert to blocks/tick.
                                    speed = Math.max(2.0, spMps / 20.0);
                                }
                            }
                            if (h.bulletDataGetGravity != null) {
                                double gv = asDouble(h.bulletDataGetGravity.invoke(bulletData), -1.0);
                                if (Double.isFinite(gv) && gv >= 0.0) {
                                    gravity = Math.min(0.25, gv);
                                }
                            }
                            if (h.bulletDataGetPierce != null) {
                                bulletPierce = Math.max(0, asInt(h.bulletDataGetPierce.invoke(bulletData), 0));
                            }
                            if (h.bulletDataGetExplosionData != null) {
                                Object expData = h.bulletDataGetExplosionData.invoke(bulletData);
                                if (expData != null) {
                                    boolean isExp = h.explosionDataIsExplode != null
                                            && asBool(h.explosionDataIsExplode.invoke(expData));
                                    float expRad = h.explosionDataGetRadius != null
                                            ? asFloat(h.explosionDataGetRadius.invoke(expData), 0.0F) : 0.0F;
                                    if (isExp) {
                                        explosive = true;
                                        explosionRadius = Float.isFinite(expRad) && expRad > 0.0F ? expRad : 4.0F;
                                    }
                                }
                            }
                        }
                    }
                }
            }
            if (!explosive && "rpg".equalsIgnoreCase(gunType)) {
                explosive = true;
                explosionRadius = Math.max(explosionRadius, 4.5F);
            }

            int invAmmo = companion != null ? countCompatibleAmmo(companion.getInventory(), gunStack) : 0;
            boolean useInvAmmo = h.iGunUseInventoryAmmo != null
                    && asBool(h.iGunUseInventoryAmmo.invoke(iGun, gunStack));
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
                    gunType,
                    Math.max(0, ammoInMag),
                    maxAmmo,
                    barrel,
                    invAmmo,
                    hasCompatAmmo,
                    reloading,
                    bolting,
                    overheatLocked,
                    speed,
                    gravity,
                    Math.max(30, rpm),
                    drawTimeSec,
                    bulletPierce,
                    explosive,
                    explosionRadius
            );
        } catch (Throwable t) {
            LOG.debug("[oalgomind] TaczCompanionBridge.inspectGun failed: {}", t.toString());
            return TaczGunInfo.invalid();
        }
    }

    // -------------------------------------------------------------------------
    // Server-Side Aim, Draw, Tick, Reload, Bolt & Fire via FakePlayer
    // -------------------------------------------------------------------------

    /**
     * Aims, ticks ongoing bolt/reload state, triggers reload when empty, and fires a real TaCZ
     * bullet via {@link CompanionFakePlayerBridge}'s {@link FakePlayer} and reflected
     * {@code IGunOperator.fromLivingEntity(fakePlayer)}.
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
        TaczHandles h = handles();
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
        if (beforeInfo.overheatLocked()) {
            return new FireOutcome(FireStatus.OVERHEATED, "OVERHEATED", beforeInfo.gunId(), beforeInfo.gunType(),
                    beforeInfo.adsAnimation(), beforeInfo.ammoInMag(), "Firearm is overheated");
        }

        float safeYaw = Float.isFinite(aimYawDeg) ? aimYawDeg : companion.getYRot();
        float safePitch = Float.isFinite(aimPitchDeg) ? Math.max(-89.0F, Math.min(89.0F, aimPitchDeg)) : companion.getXRot();

        CompanionFakePlayerBridge bridge = companion.getFakePlayerBridge();
        FakePlayer fp = bridge.getOrCreate(level);
        if (fp == null) {
            return new FireOutcome(FireStatus.FAILED, "", beforeInfo.gunId(), beforeInfo.gunType(),
                    "", beforeInfo.ammoInMag(), "Failed to acquire FakePlayer");
        }

        CompanionGunState state = STATES.computeIfAbsent(companion.getUUID(), k -> new CompanionGunState());

        synchronized (state) {
            boolean mutated = false;
            boolean syncedBack = false;
            try {
                bridge.syncFrom(companion, fp);
                applyFakePlayerMuzzleAim(level, companion, fp, safeYaw, safePitch);

                Object op = h.iGunOpFromLiving.invoke(fp);
                if (op == null) {
                    return new FireOutcome(FireStatus.FAILED, "", beforeInfo.gunId(), beforeInfo.gunType(),
                            "", beforeInfo.ammoInMag(), "IGunOperator unavailable on FakePlayer");
                }

                Object data = h.iGunOpGetDataHolder != null ? h.iGunOpGetDataHolder.invoke(op) : null;
                ItemStack fpGun = fp.getMainHandItem();
                Supplier<ItemStack> gunSupplier = fp::getMainHandItem;

                // Initialize & draw only when gun changed or operator hasn't drawn yet (never reset draw timer every tick!).
                mutated = true;
                boolean needsDraw = ensureGunDrawn(h, op, data, state, beforeInfo.gunId(), gunSupplier);
                if (needsDraw && immediateDrawReady && data != null && h.sdhDrawTimestamp != null) {
                    long skipMs = Math.max(1_500L, (long) (beforeInfo.drawTimeSec() * 1000.0F) + 500L);
                    h.sdhDrawTimestamp.setLong(data, currentGunTimeMs(h) - skipMs);
                    needsDraw = false;
                }

                // Always suppress sprint penalty and raise ADS on the FakePlayer shooter.
                clearSprintAndEnableAim(h, op, data, fp);

                // Advance TaCZ reload/bolt/heat state on the FakePlayer (FakePlayer.tick() is a no-op in NeoForge!).
                tickFakePlayerGunState(h, fp, data, fpGun, state);

                // If we just drew a new gun and its draw cooldown hasn't elapsed yet, hold ADS briefly.
                if (needsDraw && isDrawOnCooldown(h, op, data, beforeInfo.drawTimeSec())) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.DRAWING, "IS_DRAWING", beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.adsAnimation(), beforeInfo.ammoInMag(), "Drawing " + beforeInfo.gunId());
                }

                if (state.boltingActive) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.BOLTING, "IS_BOLTING", beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.adsAnimation(), readAmmoCount(h, fpGun), "Cycling bolt on " + beforeInfo.gunId());
                }

                if (state.reloadingActive) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.RELOADING, "IS_RELOADING", beforeInfo.gunId(), beforeInfo.gunType(),
                            ANIM_GUN_RELOAD, readAmmoCount(h, fpGun), "Reloading " + beforeInfo.gunId());
                }

                // Re-check live ammo in FakePlayer's gun after any completed reload tick.
                int liveAmmo = readAmmoCount(h, fpGun);
                boolean liveBarrel = readBulletInBarrel(h, fpGun);
                boolean useInvAmmo = readUseInventoryAmmo(h, fpGun);
                boolean hasInvAmmo = hasFakePlayerInventoryAmmo(h, fp, fpGun, companion);

                if (!useInvAmmo && liveAmmo <= 0 && !liveBarrel) {
                    if (allowReload && canStartReload(h, fp, fpGun, companion)) {
                        startReloadOnOperator(h, op, fp, data, fpGun, state);
                        bridge.syncBackTo(fp, companion);
                        syncedBack = true;
                        return new FireOutcome(FireStatus.RELOAD_STARTED, "RELOAD_STARTED", beforeInfo.gunId(),
                                beforeInfo.gunType(), ANIM_GUN_RELOAD, 0, "Started reloading " + beforeInfo.gunId());
                    }
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OUT_OF_AMMO, "NO_AMMO", beforeInfo.gunId(),
                            beforeInfo.gunType(), "", 0, "Out of compatible TaCZ ammo for " + beforeInfo.gunId());
                }
                if (useInvAmmo && !hasInvAmmo && !liveBarrel) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OUT_OF_AMMO, "NO_AMMO", beforeInfo.gunId(),
                            beforeInfo.gunType(), "", 0, "Out of compatible TaCZ ammo for " + beforeInfo.gunId());
                }

                // Verified via javap on ModernKineticGunItem.shoot: pitchSupplier is 1st arg, yawSupplier is 2nd arg!
                Supplier<Float> pitchSup = () -> safePitch;
                Supplier<Float> yawSup = () -> safeYaw;
                Object shootResObj = h.iGunOpShoot.invoke(op, pitchSup, yawSup);
                String resName = shootResObj != null ? shootResObj.toString() : "UNKNOWN_FAIL";

                // If TaCZ still thought sprint was active, clear sprintTimeS and retry once cleanly.
                if ("IS_SPRINTING".equals(resName)) {
                    clearSprintAndEnableAim(h, op, data, fp);
                    shootResObj = h.iGunOpShoot.invoke(op, pitchSup, yawSup);
                    resName = shootResObj != null ? shootResObj.toString() : "UNKNOWN_FAIL";
                }

                int afterAmmo = readAmmoCount(h, fp.getMainHandItem());

                if ("SUCCESS".equals(resName)) {
                    state.lastFireMs = System.currentTimeMillis();
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.FIRED, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.recoilAnimation(), afterAmmo, "Fired " + beforeInfo.gunId());
                }
                if ("NEED_BOLT".equals(resName)) {
                    if (h.iGunOpBolt != null) {
                        h.iGunOpBolt.invoke(op);
                        state.boltingActive = true;
                    }
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.BOLTING, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.adsAnimation(), afterAmmo, "Cycling bolt on " + beforeInfo.gunId());
                }
                if ("IS_BOLTING".equals(resName)) {
                    state.boltingActive = true;
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.BOLTING, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.adsAnimation(), afterAmmo, "Bolting " + beforeInfo.gunId());
                }
                if ("IS_RELOADING".equals(resName)) {
                    state.reloadingActive = true;
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.RELOADING, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                            ANIM_GUN_RELOAD, afterAmmo, "Reloading " + beforeInfo.gunId());
                }
                if ("IS_DRAWING".equals(resName) || "NOT_DRAW".equals(resName)) {
                    if ("NOT_DRAW".equals(resName) && h.iGunOpDraw != null) {
                        h.iGunOpDraw.invoke(op, gunSupplier);
                        state.lastDrawnGunId = beforeInfo.gunId();
                    }
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.DRAWING, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.adsAnimation(), afterAmmo, "Drawing " + beforeInfo.gunId());
                }
                if ("COOL_DOWN".equals(resName)) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.COOLDOWN, resName, beforeInfo.gunId(), beforeInfo.gunType(),
                            beforeInfo.adsAnimation(), afterAmmo, "Shot cooldown on " + beforeInfo.gunId());
                }
                if ("NO_AMMO".equals(resName)) {
                    if (allowReload && canStartReload(h, fp, fp.getMainHandItem(), companion)) {
                        startReloadOnOperator(h, op, fp, data, fp.getMainHandItem(), state);
                        bridge.syncBackTo(fp, companion);
                        syncedBack = true;
                        return new FireOutcome(FireStatus.RELOAD_STARTED, resName, beforeInfo.gunId(),
                                beforeInfo.gunType(), ANIM_GUN_RELOAD, afterAmmo, "Reloading " + beforeInfo.gunId());
                    }
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OUT_OF_AMMO, resName, beforeInfo.gunId(),
                            beforeInfo.gunType(), "", afterAmmo, "Out of TaCZ ammo");
                }
                if ("OVERHEATED".equals(resName)) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return new FireOutcome(FireStatus.OVERHEATED, resName, beforeInfo.gunId(),
                            beforeInfo.gunType(), beforeInfo.adsAnimation(), afterAmmo, "Firearm overheated");
                }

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
     * Triggers a reload on the companion's currently held TaCZ firearm if compatible ammo exists.
     */
    public static boolean triggerReload(OalgoCompanionEntity companion, ServerLevel level) {
        if (companion == null || level == null || !isTaczLoaded()) {
            return false;
        }
        ItemStack held = companion.getInventory().getMainHand();
        if (held.isEmpty() || !isTaczGun(held)) {
            return false;
        }
        TaczHandles h = handles();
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
                bridge.syncFrom(companion, fp);
                applyFakePlayerAim(companion, fp, companion.getYRot(), companion.getXRot());
                Object op = h.iGunOpFromLiving.invoke(fp);
                if (op == null) {
                    return false;
                }
                Object data = h.iGunOpGetDataHolder != null ? h.iGunOpGetDataHolder.invoke(op) : null;
                TaczGunInfo info = inspectGun(companion, held);
                mutated = true;
                ensureGunDrawn(h, op, data, state, info.gunId(), fp::getMainHandItem);
                if (!canStartReload(h, fp, fp.getMainHandItem(), companion)) {
                    bridge.syncBackTo(fp, companion);
                    syncedBack = true;
                    return false;
                }
                startReloadOnOperator(h, op, fp, data, fp.getMainHandItem(), state);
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
     * the companion is not currently reloading or bolting a TaCZ firearm.
     */
    public static void tickActiveGunState(OalgoCompanionEntity companion, ServerLevel level) {
        if (companion == null || level == null) {
            return;
        }
        CompanionGunState state = STATES.get(companion.getUUID());
        if (state == null || (!state.reloadingActive && !state.boltingActive)) {
            return;
        }
        TaczHandles h = handles();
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
            boolean mutated = false;
            boolean syncedBack = false;
            try {
                bridge.syncFrom(companion, fp);
                Object op = h.iGunOpFromLiving.invoke(fp);
                if (op == null) {
                    return;
                }
                Object data = h.iGunOpGetDataHolder != null ? h.iGunOpGetDataHolder.invoke(op) : null;
                if (data != null && h.sdhCurrentGunItem != null) {
                    h.sdhCurrentGunItem.set(data, (Supplier<ItemStack>) fp::getMainHandItem);
                }
                mutated = true;
                tickFakePlayerGunState(h, fp, data, fp.getMainHandItem(), state);
                bridge.syncBackTo(fp, companion);
                syncedBack = true;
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
     * Lowers ADS on the companion's TaCZ operator when combat ends.
     */
    public static void stopAiming(OalgoCompanionEntity companion, ServerLevel level) {
        if (companion == null || level == null || !isTaczLoaded()) {
            return;
        }
        if (!STATES.containsKey(companion.getUUID())) {
            return;
        }
        TaczHandles h = handles();
        try {
            FakePlayer fp = companion.getFakePlayerBridge().getOrCreate(level);
            if (fp == null) {
                return;
            }
            Object op = h.iGunOpFromLiving.invoke(fp);
            if (op != null && h.iGunOpAim != null) {
                h.iGunOpAim.invoke(op, false);
            }
        } catch (Throwable ignored) {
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

    // -------------------------------------------------------------------------
    // Internal Reflection Helpers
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

        double fpX = muzzleX;
        double fpY = (muzzleY + 0.10) - fpEyeHeight;
        double fpZ = muzzleZ;
        return new double[]{fpX, fpY, fpZ, muzzleX, muzzleY, muzzleZ};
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
            float pitch
    ) {
        double eyeY = companion.getEyeY();
        double fpEyeH = fp.getEyeHeight();
        double[] coords = computeMuzzleFakePlayerPos(
                companion.getX(), companion.getY(), eyeY, companion.getZ(),
                fpEyeH, yaw, pitch, MUZZLE_FORWARD_OFFSET);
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
            TaczHandles h,
            Object op,
            Object data,
            CompanionGunState state,
            String gunId,
            Supplier<ItemStack> gunSupplier
    ) throws Throwable {
        if (data != null && h.sdhBaseTimestamp != null) {
            long nowMs = currentGunTimeMs(h);
            long baseTs = h.sdhBaseTimestamp.getLong(data);
            long shootTs = h.sdhShootTimestamp != null ? h.sdhShootTimestamp.getLong(data) : -1L;
            // Ensure initialData() + a warm baseTimestamp so the first shot never hits a false cooldown.
            if (baseTs <= 0L || (shootTs < 0L && nowMs - baseTs < 2_000L)) {
                h.sdhBaseTimestamp.setLong(data, nowMs - BASE_TIMESTAMP_WARMUP_MS);
            }
        }
        Object existingSupplier = (data != null && h.sdhCurrentGunItem != null)
                ? h.sdhCurrentGunItem.get(data) : null;
        Object existingGunId = (data != null && h.sdhCurrentGunId != null)
                ? h.sdhCurrentGunId.get(data) : null;
        boolean sameGun = existingSupplier != null
                && existingGunId != null
                && Objects.equals(existingGunId.toString(), gunId)
                && Objects.equals(state.lastDrawnGunId, gunId);

        if (!sameGun) {
            if (existingSupplier == null && h.iGunOpInitialData != null) {
                h.iGunOpInitialData.invoke(op);
                if (data != null && h.sdhBaseTimestamp != null) {
                    h.sdhBaseTimestamp.setLong(data, currentGunTimeMs(h) - BASE_TIMESTAMP_WARMUP_MS);
                }
            }
            if (h.iGunOpDraw != null) {
                h.iGunOpDraw.invoke(op, gunSupplier);
            }
            state.lastDrawnGunId = gunId == null ? "" : gunId;
            state.reloadingActive = false;
            state.boltingActive = false;
            return true;
        }
        // Rebind supplier to the fresh synced FakePlayer hand stack without resetting drawTimestamp!
        if (data != null && h.sdhCurrentGunItem != null) {
            h.sdhCurrentGunItem.set(data, gunSupplier);
        }
        return false;
    }

    private static void clearSprintAndEnableAim(TaczHandles h, Object op, Object data, FakePlayer fp) {
        try {
            fp.setSprinting(false);
            if (h.iGunOpAim != null) {
                h.iGunOpAim.invoke(op, true);
            }
            if (data != null) {
                if (h.sdhSprintTimeS != null) {
                    h.sdhSprintTimeS.setFloat(data, 0.0F);
                }
                if (h.sdhIsCrawling != null) {
                    h.sdhIsCrawling.setBoolean(data, false);
                }
                if (h.sdhIsAiming != null) {
                    h.sdhIsAiming.setBoolean(data, true);
                }
                if (h.sdhAimingProgress != null) {
                    h.sdhAimingProgress.setFloat(data, 1.0F);
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static boolean isDrawOnCooldown(TaczHandles h, Object op, Object data, float drawTimeSec) {
        try {
            if (data != null && h.sdhDrawTimestamp != null) {
                long drawTs = h.sdhDrawTimestamp.getLong(data);
                if (drawTs > 0L) {
                    long elapsed = currentGunTimeMs(h) - drawTs;
                    long requiredMs = Math.max(0L, (long) (drawTimeSec * 1000.0F));
                    return elapsed < requiredMs;
                }
            }
            if (h.iGunOpGetSynDrawCoolDown != null) {
                return asLong(h.iGunOpGetSynDrawCoolDown.invoke(op), 0L) > 0L;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    private static void tickFakePlayerGunState(
            TaczHandles h,
            FakePlayer fp,
            Object data,
            ItemStack gunStack,
            CompanionGunState state
    ) {
        if (data == null || gunStack == null || gunStack.isEmpty()) {
            state.reloadingActive = false;
            state.boltingActive = false;
            return;
        }
        if (h.abstractGunItemClass == null || !h.abstractGunItemClass.isInstance(gunStack.getItem())) {
            state.reloadingActive = false;
            state.boltingActive = false;
            return;
        }
        Object gunItem = gunStack.getItem();

        // 1. Tick heat dissipation.
        if (h.abstractGunTickHeat != null) {
            try {
                h.abstractGunTickHeat.invoke(gunItem, data, gunStack, fp);
            } catch (Throwable ignored) {
            }
        }

        // 2. Tick bolt-action cycle if active.
        try {
            boolean isBolting = h.sdhIsBolting != null && h.sdhIsBolting.getBoolean(data);
            if (isBolting && h.abstractGunTickBolt != null) {
                boolean stillBolting = asBool(h.abstractGunTickBolt.invoke(gunItem, data, gunStack, fp));
                h.sdhIsBolting.setBoolean(data, stillBolting);
                if (!stillBolting && h.sdhBoltTimestamp != null) {
                    h.sdhBoltTimestamp.setLong(data, -1L);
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
            Object reloadType = h.sdhReloadStateType != null ? h.sdhReloadStateType.get(data) : null;
            boolean isReloading = reloadType != null && h.reloadStateTypeIsReloading != null
                    && asBool(h.reloadStateTypeIsReloading.invoke(reloadType));
            if (isReloading && h.abstractGunTickReload != null) {
                Object nextState = h.abstractGunTickReload.invoke(gunItem, data, gunStack, fp);
                Object nextType = (nextState != null && h.reloadStateGetStateType != null)
                        ? h.reloadStateGetStateType.invoke(nextState) : null;
                boolean stillReloading = nextType != null && h.reloadStateTypeIsReloading != null
                        && asBool(h.reloadStateTypeIsReloading.invoke(nextType));
                if (nextType != null) {
                    h.sdhReloadStateType.set(data, nextType);
                } else if (h.reloadStateNotReloading != null) {
                    h.sdhReloadStateType.set(data, h.reloadStateNotReloading);
                }
                if (!stillReloading && h.sdhReloadTimestamp != null) {
                    h.sdhReloadTimestamp.setLong(data, -1L);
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
            TaczHandles h,
            Object op,
            FakePlayer fp,
            Object data,
            ItemStack fpGun,
            CompanionGunState state
    ) throws Throwable {
        if (h.iGunOpReload != null) {
            h.iGunOpReload.invoke(op);
        }
        if (data != null && h.sdhReloadStateType != null) {
            Object rt = h.sdhReloadStateType.get(data);
            boolean reloading = rt != null && h.reloadStateTypeIsReloading != null
                    && asBool(h.reloadStateTypeIsReloading.invoke(rt));
            state.reloadingActive = reloading;
            if (reloading) {
                tickFakePlayerGunState(h, fp, data, fpGun, state);
            }
        } else {
            state.reloadingActive = true;
        }
    }

    private static boolean canStartReload(
            TaczHandles h,
            FakePlayer fp,
            ItemStack fpGun,
            OalgoCompanionEntity companion
    ) {
        try {
            if (h.abstractGunItemClass != null && h.abstractGunItemClass.isInstance(fpGun.getItem())
                    && h.abstractGunCanReload != null) {
                if (asBool(h.abstractGunCanReload.invoke(fpGun.getItem(), fp, fpGun))) {
                    return true;
                }
            }
        } catch (Throwable ignored) {
        }
        return countCompatibleAmmo(companion.getInventory(), fpGun) > 0;
    }

    private static int readAmmoCount(TaczHandles h, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty() || h.iGunGetOrNull == null) {
            return 0;
        }
        try {
            Object iGun = h.iGunGetOrNull.invoke(gunStack);
            if (iGun == null) {
                return 0;
            }
            int mag = h.iGunGetCurrentAmmoCount != null
                    ? asInt(h.iGunGetCurrentAmmoCount.invoke(iGun, gunStack), 0) : 0;
            if (mag <= 0 && h.iGunUseDummyAmmo != null && asBool(h.iGunUseDummyAmmo.invoke(iGun, gunStack))
                    && h.iGunGetDummyAmmoAmount != null) {
                mag = asInt(h.iGunGetDummyAmmoAmount.invoke(iGun, gunStack), 0);
            }
            return Math.max(0, mag);
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static boolean readBulletInBarrel(TaczHandles h, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty() || h.iGunGetOrNull == null || h.iGunHasBulletInBarrel == null) {
            return false;
        }
        try {
            Object iGun = h.iGunGetOrNull.invoke(gunStack);
            return iGun != null && asBool(h.iGunHasBulletInBarrel.invoke(iGun, gunStack));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean readUseInventoryAmmo(TaczHandles h, ItemStack gunStack) {
        if (gunStack == null || gunStack.isEmpty() || h.iGunGetOrNull == null || h.iGunUseInventoryAmmo == null) {
            return false;
        }
        try {
            Object iGun = h.iGunGetOrNull.invoke(gunStack);
            return iGun != null && asBool(h.iGunUseInventoryAmmo.invoke(iGun, gunStack));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean hasFakePlayerInventoryAmmo(
            TaczHandles h,
            FakePlayer fp,
            ItemStack gunStack,
            OalgoCompanionEntity companion
    ) {
        try {
            Object iGun = h.iGunGetOrNull != null ? h.iGunGetOrNull.invoke(gunStack) : null;
            if (iGun != null && h.iGunHasInventoryAmmo != null) {
                if (asBool(h.iGunHasInventoryAmmo.invoke(iGun, fp, gunStack, true))) {
                    return true;
                }
            }
        } catch (Throwable ignored) {
        }
        return countCompatibleAmmo(companion.getInventory(), gunStack) > 0;
    }

    private static long currentGunTimeMs(TaczHandles h) {
        if (h.gunTimeNowMillis != null) {
            try {
                return asLong(h.gunTimeNowMillis.invoke(), System.currentTimeMillis());
            } catch (Throwable ignored) {
            }
        }
        return System.currentTimeMillis();
    }

    private static int asInt(Object o, int fallback) {
        return o instanceof Number n ? n.intValue() : fallback;
    }

    private static long asLong(Object o, long fallback) {
        return o instanceof Number n ? n.longValue() : fallback;
    }

    private static float asFloat(Object o, float fallback) {
        return o instanceof Number n ? n.floatValue() : fallback;
    }

    private static double asDouble(Object o, double fallback) {
        return o instanceof Number n ? n.doubleValue() : fallback;
    }

    private static boolean asBool(Object o) {
        return o instanceof Boolean b && b;
    }

    // -------------------------------------------------------------------------
    // Cached Reflection & MethodHandle Container (Zero Compile-Time TaCZ Deps)
    // -------------------------------------------------------------------------

    private static TaczHandles handles() {
        TaczHandles h = cachedHandles;
        if (h == null) {
            synchronized (TaczCompanionBridge.class) {
                h = cachedHandles;
                if (h == null) {
                    h = new TaczHandles();
                    cachedHandles = h;
                }
            }
        }
        return h;
    }

    private static final class TaczHandles {
        final boolean available;

        final Class<?> iGunClass;
        final Class<?> iAmmoClass;
        final Class<?> iAmmoBoxClass;
        final Class<?> iGunOperatorClass;
        final Class<?> abstractGunItemClass;
        final Class<?> shooterDataHolderClass;
        final Class<?> reloadStateClass;
        final Class<?> reloadStateTypeClass;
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

        final MethodHandle iAmmoGetOrNull;
        final MethodHandle iAmmoIsAmmoOfGun;

        final MethodHandle iAmmoBoxIsAmmoBoxOfGun;
        final MethodHandle iAmmoBoxGetAmmoCount;
        final MethodHandle iAmmoBoxIsCreative;
        final MethodHandle iAmmoBoxIsAllTypeCreative;

        final MethodHandle iGunOpFromLiving;
        final MethodHandle iGunOpInitialData;
        final MethodHandle iGunOpDraw;
        final MethodHandle iGunOpAim;
        final MethodHandle iGunOpReload;
        final MethodHandle iGunOpBolt;
        final MethodHandle iGunOpShoot;
        final MethodHandle iGunOpGetSynDrawCoolDown;
        final MethodHandle iGunOpGetDataHolder;

        final MethodHandle abstractGunCanReload;
        final MethodHandle abstractGunTickReload;
        final MethodHandle abstractGunTickBolt;
        final MethodHandle abstractGunTickHeat;

        final MethodHandle reloadStateGetStateType;
        final MethodHandle reloadStateTypeIsReloading;
        final Object reloadStateNotReloading;

        final MethodHandle timelessGetCommonGunIndex;
        final MethodHandle commonGunIndexGetType;
        final MethodHandle commonGunIndexGetGunData;
        final MethodHandle gunDataGetAmmoAmount;
        final MethodHandle gunDataGetRoundsPerMinute;
        final MethodHandle gunDataGetDrawTime;
        final MethodHandle gunDataGetBulletData;
        final MethodHandle bulletDataGetSpeed;
        final MethodHandle bulletDataGetGravity;
        final MethodHandle bulletDataGetPierce;
        final MethodHandle bulletDataGetExplosionData;
        final MethodHandle explosionDataIsExplode;
        final MethodHandle explosionDataGetRadius;
        final MethodHandle gunTimeNowMillis;

        final Field sdhBaseTimestamp;
        final Field sdhShootTimestamp;
        final Field sdhDrawTimestamp;
        final Field sdhBoltTimestamp;
        final Field sdhIsBolting;
        final Field sdhAimingProgress;
        final Field sdhIsAiming;
        final Field sdhReloadTimestamp;
        final Field sdhReloadStateType;
        final Field sdhCurrentGunItem;
        final Field sdhCurrentGunId;
        final Field sdhSprintTimeS;
        final Field sdhIsCrawling;

        TaczHandles() {
            this.iGunClass = loadClass("com.tacz.guns.api.item.IGun");
            this.iAmmoClass = loadClass("com.tacz.guns.api.item.IAmmo");
            this.iAmmoBoxClass = loadClass("com.tacz.guns.api.item.IAmmoBox");
            this.iGunOperatorClass = loadClass("com.tacz.guns.api.entity.IGunOperator");
            this.abstractGunItemClass = loadClass("com.tacz.guns.api.item.gun.AbstractGunItem");
            this.shooterDataHolderClass = loadClass("com.tacz.guns.entity.shooter.ShooterDataHolder");
            this.reloadStateClass = loadClass("com.tacz.guns.api.entity.ReloadState");
            this.reloadStateTypeClass = loadClass("com.tacz.guns.api.entity.ReloadState$StateType");
            this.timelessApiClass = loadClass("com.tacz.guns.api.TimelessAPI");
            this.commonGunIndexClass = loadClass("com.tacz.guns.resource.index.CommonGunIndex");
            this.gunDataClass = loadClass("com.tacz.guns.resource.pojo.data.gun.GunData");
            this.bulletDataClass = loadClass("com.tacz.guns.resource.pojo.data.gun.BulletData");
            this.explosionDataClass = loadClass("com.tacz.guns.resource.pojo.data.gun.ExplosionData");
            this.gunTimeClass = loadClass("com.tacz.guns.util.time.GunTime");

            this.iGunGetOrNull = unreflect(iGunClass, "getIGunOrNull", ItemStack.class);
            this.iGunGetGunId = unreflect(iGunClass, "getGunId", ItemStack.class);
            this.iGunGetCurrentAmmoCount = unreflect(iGunClass, "getCurrentAmmoCount", ItemStack.class);
            this.iGunHasBulletInBarrel = unreflect(iGunClass, "hasBulletInBarrel", ItemStack.class);
            this.iGunUseDummyAmmo = unreflect(iGunClass, "useDummyAmmo", ItemStack.class);
            this.iGunGetDummyAmmoAmount = unreflect(iGunClass, "getDummyAmmoAmount", ItemStack.class);
            this.iGunGetMaxDummyAmmoAmount = unreflect(iGunClass, "getMaxDummyAmmoAmount", ItemStack.class);
            this.iGunUseInventoryAmmo = unreflect(iGunClass, "useInventoryAmmo", ItemStack.class);
            this.iGunHasInventoryAmmo = unreflect(iGunClass, "hasInventoryAmmo",
                    LivingEntity.class, ItemStack.class, boolean.class);
            this.iGunGetRpm = unreflect(iGunClass, "getRPM", ItemStack.class);
            this.iGunHasHeatData = unreflect(iGunClass, "hasHeatData", ItemStack.class);
            this.iGunIsOverheatLocked = unreflect(iGunClass, "isOverheatLocked", ItemStack.class);

            this.iAmmoGetOrNull = unreflect(iAmmoClass, "getIAmmoOrNull", ItemStack.class);
            this.iAmmoIsAmmoOfGun = unreflect(iAmmoClass, "isAmmoOfGun", ItemStack.class, ItemStack.class);

            this.iAmmoBoxIsAmmoBoxOfGun = unreflect(iAmmoBoxClass, "isAmmoBoxOfGun", ItemStack.class, ItemStack.class);
            this.iAmmoBoxGetAmmoCount = unreflect(iAmmoBoxClass, "getAmmoCount", ItemStack.class);
            this.iAmmoBoxIsCreative = unreflect(iAmmoBoxClass, "isCreative", ItemStack.class);
            this.iAmmoBoxIsAllTypeCreative = unreflect(iAmmoBoxClass, "isAllTypeCreative", ItemStack.class);

            this.iGunOpFromLiving = unreflect(iGunOperatorClass, "fromLivingEntity", LivingEntity.class);
            this.iGunOpInitialData = unreflect(iGunOperatorClass, "initialData");
            this.iGunOpDraw = unreflect(iGunOperatorClass, "draw", Supplier.class);
            this.iGunOpAim = unreflect(iGunOperatorClass, "aim", boolean.class);
            this.iGunOpReload = unreflect(iGunOperatorClass, "reload");
            this.iGunOpBolt = unreflect(iGunOperatorClass, "bolt");
            this.iGunOpShoot = unreflect(iGunOperatorClass, "shoot", Supplier.class, Supplier.class);
            this.iGunOpGetSynDrawCoolDown = unreflect(iGunOperatorClass, "getSynDrawCoolDown");
            this.iGunOpGetDataHolder = unreflect(iGunOperatorClass, "getDataHolder");

            this.abstractGunCanReload = unreflect(abstractGunItemClass, "canReload",
                    LivingEntity.class, ItemStack.class);
            this.abstractGunTickReload = shooterDataHolderClass != null
                    ? unreflect(abstractGunItemClass, "tickReload",
                            shooterDataHolderClass, ItemStack.class, LivingEntity.class)
                    : null;
            this.abstractGunTickBolt = shooterDataHolderClass != null
                    ? unreflect(abstractGunItemClass, "tickBolt",
                            shooterDataHolderClass, ItemStack.class, LivingEntity.class)
                    : null;
            this.abstractGunTickHeat = shooterDataHolderClass != null
                    ? unreflect(abstractGunItemClass, "tickHeat",
                            shooterDataHolderClass, ItemStack.class, LivingEntity.class)
                    : null;

            this.reloadStateGetStateType = unreflect(reloadStateClass, "getStateType");
            this.reloadStateTypeIsReloading = unreflect(reloadStateTypeClass, "isReloading");
            this.reloadStateNotReloading = staticField(reloadStateTypeClass, "NOT_RELOADING");

            this.timelessGetCommonGunIndex = unreflect(timelessApiClass, "getCommonGunIndex", Identifier.class);
            this.commonGunIndexGetType = unreflect(commonGunIndexClass, "getType");
            this.commonGunIndexGetGunData = unreflect(commonGunIndexClass, "getGunData");
            this.gunDataGetAmmoAmount = unreflect(gunDataClass, "getAmmoAmount");
            this.gunDataGetRoundsPerMinute = unreflect(gunDataClass, "getRoundsPerMinute");
            this.gunDataGetDrawTime = unreflect(gunDataClass, "getDrawTime");
            this.gunDataGetBulletData = unreflect(gunDataClass, "getBulletData");
            this.bulletDataGetSpeed = unreflect(bulletDataClass, "getSpeed");
            this.bulletDataGetGravity = unreflect(bulletDataClass, "getGravity");
            this.bulletDataGetPierce = unreflect(bulletDataClass, "getPierce");
            this.bulletDataGetExplosionData = unreflect(bulletDataClass, "getExplosionData");
            this.explosionDataIsExplode = unreflect(explosionDataClass, "isExplode");
            this.explosionDataGetRadius = unreflect(explosionDataClass, "getRadius");
            this.gunTimeNowMillis = unreflect(gunTimeClass, "nowMillis");

            this.sdhBaseTimestamp = publicField(shooterDataHolderClass, "baseTimestamp");
            this.sdhShootTimestamp = publicField(shooterDataHolderClass, "shootTimestamp");
            this.sdhDrawTimestamp = publicField(shooterDataHolderClass, "drawTimestamp");
            this.sdhBoltTimestamp = publicField(shooterDataHolderClass, "boltTimestamp");
            this.sdhIsBolting = publicField(shooterDataHolderClass, "isBolting");
            this.sdhAimingProgress = publicField(shooterDataHolderClass, "aimingProgress");
            this.sdhIsAiming = publicField(shooterDataHolderClass, "isAiming");
            this.sdhReloadTimestamp = publicField(shooterDataHolderClass, "reloadTimestamp");
            this.sdhReloadStateType = publicField(shooterDataHolderClass, "reloadStateType");
            this.sdhCurrentGunItem = publicField(shooterDataHolderClass, "currentGunItem");
            this.sdhCurrentGunId = publicField(shooterDataHolderClass, "currentGunId");
            this.sdhSprintTimeS = publicField(shooterDataHolderClass, "sprintTimeS");
            this.sdhIsCrawling = publicField(shooterDataHolderClass, "isCrawling");

            this.available = iGunClass != null
                    && iGunOperatorClass != null
                    && iGunGetOrNull != null
                    && iGunOpFromLiving != null
                    && iGunOpShoot != null;
        }

        private static Class<?> loadClass(String fqcn) {
            try {
                return Class.forName(fqcn, false, TaczCompanionBridge.class.getClassLoader());
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodHandle unreflect(Class<?> owner, String name, Class<?>... params) {
            if (owner == null) {
                return null;
            }
            try {
                Method m = owner.getMethod(name, params);
                return MethodHandles.publicLookup().unreflect(m);
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static Field publicField(Class<?> owner, String name) {
            if (owner == null) {
                return null;
            }
            try {
                return owner.getField(name);
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static Object staticField(Class<?> owner, String name) {
            Field f = publicField(owner, name);
            if (f == null) {
                return null;
            }
            try {
                return f.get(null);
            } catch (Throwable ignored) {
                return null;
            }
        }
    }
}
