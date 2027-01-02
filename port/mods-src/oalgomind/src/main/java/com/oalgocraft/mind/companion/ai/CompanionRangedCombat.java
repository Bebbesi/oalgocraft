package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.effect.MobEffectCategory;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityReference;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.OwnableEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.animal.allay.Allay;
import net.minecraft.world.entity.animal.equine.AbstractHorse;
import net.minecraft.world.entity.animal.golem.IronGolem;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.Projectile;
import net.minecraft.world.entity.projectile.arrow.AbstractArrow;
import net.minecraft.world.entity.projectile.arrow.Arrow;
import net.minecraft.world.entity.projectile.arrow.ThrownTrident;
import net.minecraft.world.entity.projectile.throwableitemprojectile.Snowball;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrownEgg;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrownSplashPotion;
import net.minecraft.world.item.ArrowItem;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.CrossbowItem;
import net.minecraft.world.item.EggItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.SnowballItem;
import net.minecraft.world.item.SplashPotionItem;
import net.minecraft.world.item.TridentItem;
import net.minecraft.world.item.alchemy.PotionContents;
import net.minecraft.world.item.component.ChargedProjectiles;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure server-safe **Ranged &amp; Firearm Combat Engine** for {@link OalgoCompanionEntity}.
 *
 * <p>Zero compile-time client, FBX, or TaCZ dependencies. Provides:</p>
 * <ul>
 *   <li>Gravity-compensated, target-velocity-leading ballistic aiming ({@link #computeBallisticAim}).</li>
 *   <li>Block raycast ({@link ClipContext}) + strict friendly-fire corridor guard so the companion
 *       never shoots into walls or harms her owner ({@code Kaira666}), players, allies, or owner pets.</li>
 *   <li>Authentic vanilla ranged weapons: {@link BowItem} (draw -> hold -> release animations, full
 *       power {@link AbstractArrow}, Power/Flame/Punch/Infinity), {@link CrossbowItem} (load ->
 *       aim-fire animations, Quick Charge, Piercing, Multishot), {@link TridentItem} (Loyalty-safe),
 *       harmful {@link SplashPotionItem}, {@link SnowballItem}, and {@link EggItem} fallbacks.</li>
 *   <li>Reflection-safe TaCZ firearm delegation via {@link TaczCompanionBridge} with ADS, recoil,
 *       and reload animation sync and clean fallback when TaCZ is absent or out of ammo.</li>
 *   <li>Auto combat mode selector ({@link #decideCombatMode}) smoothly switching between ranged
 *       ({@code >= 5.5} blocks) and melee ({@code < 4.5} blocks) with anti-oscillation hysteresis.</li>
 * </ul>
 */
public final class CompanionRangedCombat {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    // Auto combat selector distance thresholds (blocks)
    public static final double RANGED_ENGAGE_MIN_DISTANCE = 5.5;
    public static final double MELEE_SWITCH_DISTANCE = 4.5;
    public static final double MAX_RANGED_DISTANCE = 42.0;
    public static final double RANGED_KITE_DISTANCE = 4.8;

    // Vanilla projectile ballistic constants (blocks/tick & blocks/tick^2)
    public static final double BOW_PROJECTILE_SPEED = 3.0;
    public static final double CROSSBOW_PROJECTILE_SPEED = 3.15;
    public static final double TRIDENT_PROJECTILE_SPEED = 2.5;
    public static final double SNOWBALL_PROJECTILE_SPEED = 1.5;
    public static final double SPLASH_POTION_PROJECTILE_SPEED = 0.85;

    public static final double ARROW_GRAVITY = 0.05;
    public static final double TRIDENT_GRAVITY = 0.05;
    public static final double THROWABLE_GRAVITY = 0.03;
    public static final double POTION_GRAVITY = 0.05;

    // Vanilla & firearm per-tick drag factors (exact MC discrete tick multipliers)
    public static final double ARROW_DRAG = 0.99;
    public static final double WATER_ARROW_DRAG = 0.60;
    public static final double TRIDENT_DRAG = 0.99;
    public static final double THROWABLE_DRAG = 0.99;
    public static final double FIREARM_DRAG = 0.995;

    // Friendly-fire safety corridor & AoE margins (blocks)
    public static final double FRIENDLY_FIRE_MARGIN_XZ = 0.55;
    public static final double FRIENDLY_FIRE_MARGIN_Y = 0.30;
    public static final double SPLASH_POTION_FRIENDLY_SAFE_RADIUS = 4.5;
    public static final double PIERCING_OVERPENETRATION_BLOCKS = 10.0;
    public static final double OVERSHOOT_SAFETY_BLOCKS = 2.5;
    public static final double MAX_FRIENDLY_LEAD_TICKS = 10.0;
    public static final float MULTISHOT_SPREAD_DEG = 10.0F;
    private static final float LOOPING_ANIM_TTL_SEC = 2.5F;

    // Smart ammo conservation & tactical reload thresholds
    public static final int IFRAME_DAMAGE_THRESHOLD = 10;
    public static final double TACTICAL_RELOAD_COVER_RATIO = 0.30;
    public static final double TACTICAL_RELOAD_IDLE_RATIO = 0.60;
    public static final double SPLASH_POTION_MAX_EFFECTIVE_RANGE = 12.5;
    public static final double THROWABLE_MAX_EFFECTIVE_RANGE = 24.0;
    public static final double TRIDENT_MAX_EFFECTIVE_RANGE = 32.0;
    private static final long LOADOUT_CACHE_TTL_TICKS = 5L;
    private static final long PHASE_STALE_TICKS = 25L;
    private static final long IDLE_TACTICAL_RELOAD_DELAY_TICKS = 20L;
    private static final double MIN_SOLVE_TICKS = 0.01;
    private static final double GROUNDED_GRAVITY_EPS = -0.10;

    // Multi-tick timing constants (ticks)
    public static final int BOW_DRAW_TO_HOLD_TICKS = 12;
    public static final int BOW_FULL_DRAW_TICKS = 20;
    public static final int BOW_POST_SHOT_COOLDOWN_TICKS = 8;
    public static final int CROSSBOW_BASE_LOAD_TICKS = 25;
    public static final int CROSSBOW_POST_SHOT_COOLDOWN_TICKS = 10;
    public static final int TRIDENT_CHARGE_TICKS = 8;
    public static final int TRIDENT_LOYALTY_COOLDOWN_TICKS = 24;
    public static final int THROWABLE_COOLDOWN_TICKS = 12;

    // Animation IDs aligned with fbxcraft VanillaCombatRangedPack
    public static final String ANIM_BOW_DRAW = "combat_bow_draw";
    public static final String ANIM_BOW_HOLD_AIM = "combat_bow_hold_aim";
    public static final String ANIM_BOW_RELEASE = "combat_bow_release";
    public static final String ANIM_CROSSBOW_LOAD = "combat_crossbow_load";
    public static final String ANIM_CROSSBOW_AIM_FIRE = "combat_crossbow_aim_fire";
    public static final String ANIM_TRIDENT_THROW = "combat_trident_throw";

    private static final String LAYER_UPPER_BODY = "UPPER_BODY";
    private static final double MAX_LEAD_TICKS = 50.0;
    private static final double MAX_TARGET_SPEED_PER_TICK = 1.5;

    private static final ConcurrentHashMap<UUID, RangedState> STATES = new ConcurrentHashMap<>();

    private CompanionRangedCombat() {
    }

    /**
     * Supported ranged weapon categories in priority order.
     */
    public enum RangedWeaponKind {
        NONE(0.0, 0.0, 1.0),
        TACZ_GUN(TaczCompanionBridge.DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK,
                TaczCompanionBridge.DEFAULT_BULLET_GRAVITY_PER_TICK_SQ, FIREARM_DRAG),
        CROSSBOW(CROSSBOW_PROJECTILE_SPEED, ARROW_GRAVITY, ARROW_DRAG),
        BOW(BOW_PROJECTILE_SPEED, ARROW_GRAVITY, ARROW_DRAG),
        TRIDENT(TRIDENT_PROJECTILE_SPEED, TRIDENT_GRAVITY, TRIDENT_DRAG),
        SPLASH_POTION(SPLASH_POTION_PROJECTILE_SPEED, POTION_GRAVITY, THROWABLE_DRAG),
        SNOWBALL(SNOWBALL_PROJECTILE_SPEED, THROWABLE_GRAVITY, THROWABLE_DRAG),
        EGG(SNOWBALL_PROJECTILE_SPEED, THROWABLE_GRAVITY, THROWABLE_DRAG);

        private final double defaultSpeed;
        private final double defaultGravity;
        private final double defaultDrag;

        RangedWeaponKind(double defaultSpeed, double defaultGravity, double defaultDrag) {
            this.defaultSpeed = defaultSpeed;
            this.defaultGravity = defaultGravity;
            this.defaultDrag = defaultDrag;
        }

        public double defaultSpeed() {
            return defaultSpeed;
        }

        public double defaultGravity() {
            return defaultGravity;
        }

        public double defaultDrag() {
            return defaultDrag;
        }
    }

    /**
     * High-level tactical decision emitted by {@link #decideCombatMode}.
     */
    public enum CombatDecision {
        RANGED,
        MELEE,
        HOLD_FIRE,
        NONE
    }

    /**
     * Fine-grained status returned by {@link #executeRangedStep} and {@link #fireSingleShot}.
     */
    public enum StepStatus {
        FIRED,
        DRAWING,
        AIMING,
        LOADING,
        RELOADING,
        BOLTING,
        COOLDOWN,
        HOLD_FIRE_FRIENDLY,
        BLOCKED_BY_WALL,
        OUT_OF_RANGE,
        NO_WEAPON_OR_AMMO,
        PROTECTED_TARGET,
        PASSIVE_MODE,
        FAILED
    }

    /**
     * Gravity-compensated and target-velocity-leading aiming solution.
     */
    public record BallisticAim(
            float yawDeg,
            float pitchDeg,
            double distance,
            double flightTicks,
            double predictedX,
            double predictedY,
            double predictedZ,
            boolean valid
    ) {
        public static BallisticAim invalid(double tx, double ty, double tz) {
            return new BallisticAim(0.0F, 0.0F, 0.0, 0.0, tx, ty, tz, false);
        }

        public Vec3 directionVector() {
            return directionFromYawPitch(yawDeg, pitchDeg);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("yaw", yawDeg);
            o.addProperty("pitch", pitchDeg);
            o.addProperty("distance", distance);
            o.addProperty("flightTicks", flightTicks);
            o.addProperty("valid", valid);
            return o;
        }
    }

    /**
     * Result of checking both block obstructions and friendly-fire corridors.
     */
    public record LineOfSightResult(
            boolean clear,
            boolean blockedByBlock,
            boolean blockedByFriendly,
            String blockerName
    ) {
        public static final LineOfSightResult CLEAR = new LineOfSightResult(true, false, false, "");
        private static final LineOfSightResult WALL_GENERIC = new LineOfSightResult(false, true, false, "wall");
        private static final LineOfSightResult WALL_CEILING = new LineOfSightResult(false, true, false, "ceiling");
        private static final LineOfSightResult WALL_INVALID = new LineOfSightResult(false, true, false, "invalid_target");

        public static LineOfSightResult clearLine() {
            return CLEAR;
        }

        public static LineOfSightResult wall(String blockName) {
            if ("wall".equals(blockName)) {
                return WALL_GENERIC;
            }
            if ("ceiling".equals(blockName)) {
                return WALL_CEILING;
            }
            if ("invalid_target".equals(blockName)) {
                return WALL_INVALID;
            }
            return new LineOfSightResult(false, true, false, blockName == null ? "block" : blockName);
        }

        public static LineOfSightResult friendly(String entityName) {
            return new LineOfSightResult(false, false, true, entityName == null ? "ally" : entityName);
        }
    }

    /**
     * Snapshot of the best usable ranged weapon + ammo located in {@link CompanionInventory}.
     */
    public record RangedLoadout(
            RangedWeaponKind kind,
            int weaponSlot,
            int ammoSlot,
            boolean infiniteAmmo,
            int ammoCount,
            String weaponId,
            String detail
    ) {
        public static final RangedLoadout NONE =
                new RangedLoadout(RangedWeaponKind.NONE, -1, -1, false, 0, "", "No ranged weapon/ammo");

        public static RangedLoadout none() {
            return NONE;
        }

        public boolean isUsable() {
            return kind != RangedWeaponKind.NONE && weaponSlot >= 0;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("usable", isUsable());
            o.addProperty("kind", kind.name());
            o.addProperty("weaponSlot", weaponSlot);
            o.addProperty("ammoSlot", ammoSlot);
            o.addProperty("infiniteAmmo", infiniteAmmo);
            o.addProperty("ammoCount", ammoCount);
            o.addProperty("weaponId", weaponId);
            o.addProperty("detail", detail);
            return o;
        }
    }

    /**
     * Structured outcome of one ranged combat tick or single-shot RPC invocation.
     */
    public record RangedStepResult(
            boolean ok,
            StepStatus status,
            RangedWeaponKind weaponKind,
            String weaponId,
            String animationId,
            int projectilesSpawned,
            int ammoRemaining,
            BallisticAim aim,
            String message
    ) {
        public RangedStepResult {
            status = status == null ? StepStatus.FAILED : status;
            weaponKind = weaponKind == null ? RangedWeaponKind.NONE : weaponKind;
            weaponId = weaponId == null ? "" : weaponId;
            animationId = animationId == null ? "" : animationId;
            message = message == null ? "" : message;
        }

        public boolean fired() {
            return status == StepStatus.FIRED;
        }

        public boolean shouldFallbackToMelee() {
            return status == StepStatus.NO_WEAPON_OR_AMMO || status == StepStatus.BLOCKED_BY_WALL;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("ok", ok);
            o.addProperty("fired", fired());
            o.addProperty("status", status.name());
            o.addProperty("weaponKind", weaponKind.name());
            o.addProperty("weaponId", weaponId);
            o.addProperty("animationId", animationId);
            o.addProperty("projectilesSpawned", projectilesSpawned);
            o.addProperty("ammoRemaining", ammoRemaining);
            o.addProperty("message", message);
            if (aim != null && aim.valid()) {
                o.add("aim", aim.toJson());
            }
            return o;
        }
    }

    private enum ActionPhase {
        IDLE,
        BOW_DRAWING,
        CROSSBOW_LOADING,
        TRIDENT_CHARGING
    }

    private static final class RangedState {
        ActionPhase phase = ActionPhase.IDLE;
        RangedWeaponKind phaseWeaponKind = RangedWeaponKind.NONE;
        int phaseTicks = 0;
        int cooldownTicks = 0;
        int strafeFlipTicks = 0;
        boolean strafeRight = true;
        boolean usingRanged = false;
        String lastSyncedAnim = "";
        long lastAnimTick = -100L;
        long lastStepTick = -100L;
        long lastFireTick = -100L;
        boolean needsTacticalReload = false;

        // Zero-alloc per-tick loadout cache (invalidated on ammo use, hotbar/item change, or TTL expiry)
        long loadoutCacheTick = -100L;
        String loadoutCachePref = "";
        boolean loadoutCacheHighValue = false;
        int loadoutCacheSelectedHotbar = -1;
        Item loadoutCacheMainItem = null;
        int loadoutCacheMainCount = -1;
        RangedLoadout cachedLoadout = RangedLoadout.NONE;
        TaczCompanionBridge.TaczGunInfo cachedTaczInfo = null;

        // Zero-alloc smoothed target velocity tracker (removes grounded gravity bias & stale deltaMovement)
        int trackedTargetId = -1;
        long trackedTick = -100L;
        double lastTx = 0.0;
        double lastTy = 0.0;
        double lastTz = 0.0;
        double emaVx = 0.0;
        double emaVy = 0.0;
        double emaVz = 0.0;
        boolean hasVelSample = false;

        // Reusable zero-alloc scratch buffers for hot-path math & safe-spot probing
        final double[] velScratch = new double[3];
        final double[] arcScratch = new double[3];
        final BlockPos.MutableBlockPos scratchPos = new BlockPos.MutableBlockPos();

        void invalidateLoadoutCache() {
            loadoutCacheTick = -100L;
            cachedLoadout = RangedLoadout.NONE;
            cachedTaczInfo = null;
        }
    }

    // -------------------------------------------------------------------------
    // 1. Ballistic Aiming Math (Pure Static & Unit-Testable, Zero-Alloc Core)
    // -------------------------------------------------------------------------

    /**
     * Computes gravity-compensated Minecraft pitch and target-velocity-leading yaw for any
     * projectile speed and per-tick gravity acceleration using exact discrete MC drag physics.
     *
     * <p>Conventions match vanilla Minecraft:
     * {@code yaw = 0°} faces {@code +Z}, {@code yaw = -90°} faces {@code +X};
     * {@code pitch < 0°} aims UP, {@code pitch > 0°} aims DOWN.
     * Always returns finite, clamped angles (never {@code NaN} or {@code Infinity}).</p>
     */
    public static BallisticAim computeBallisticAim(
            double shooterX, double shooterY, double shooterZ,
            double targetX, double targetY, double targetZ,
            double targetVx, double targetVy, double targetVz,
            double projectileSpeed, double gravityPerTickSq
    ) {
        double defaultDrag = (Double.isFinite(projectileSpeed) && projectileSpeed >= 6.0)
                ? FIREARM_DRAG
                : ARROW_DRAG;
        return computeBallisticAim(
                shooterX, shooterY, shooterZ,
                targetX, targetY, targetZ,
                targetVx, targetVy, targetVz,
                projectileSpeed, gravityPerTickSq, defaultDrag
        );
    }

    /**
     * Drag-explicit overload of {@link #computeBallisticAim} supporting exact per-weapon and
     * per-medium drag factors ({@link #ARROW_DRAG}, {@link #TRIDENT_DRAG}, {@link #FIREARM_DRAG},
     * {@link #WATER_ARROW_DRAG}, or {@code 1.0} for dragless projectiles).
     */
    public static BallisticAim computeBallisticAim(
            double shooterX, double shooterY, double shooterZ,
            double targetX, double targetY, double targetZ,
            double targetVx, double targetVy, double targetVz,
            double projectileSpeed, double gravityPerTickSq, double dragPerTick
    ) {
        if (!Double.isFinite(shooterX) || !Double.isFinite(shooterY) || !Double.isFinite(shooterZ)
                || !Double.isFinite(targetX) || !Double.isFinite(targetY) || !Double.isFinite(targetZ)) {
            return BallisticAim.invalid(0.0, 0.0, 0.0);
        }
        double speed = Double.isFinite(projectileSpeed) ? Math.max(0.25, projectileSpeed) : BOW_PROJECTILE_SPEED;
        double g = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : ARROW_GRAVITY;
        double drag = Double.isFinite(dragPerTick) ? clamp(dragPerTick, 0.20, 1.0) : ARROW_DRAG;

        double vx = Double.isFinite(targetVx) ? clamp(targetVx, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double vy = Double.isFinite(targetVy) ? clamp(targetVy, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double vz = Double.isFinite(targetVz) ? clamp(targetVz, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;

        double rawDx = targetX - shooterX;
        double rawDy = targetY - shooterY;
        double rawDz = targetZ - shooterZ;
        double rawDist = Math.sqrt(rawDx * rawDx + rawDy * rawDy + rawDz * rawDz);
        if (rawDist < 1.0e-4) {
            return BallisticAim.invalid(targetX, targetY, targetZ);
        }

        // Damp vertical velocity lead so jumping/knocked-back targets are not overshot.
        double vyEff = vy * 0.45;
        double flightTicks = solveBallisticFlightTicks(rawDx, rawDy, rawDz, vx, vyEff, vz, speed, g, drag);
        boolean unreachable = !Double.isFinite(flightTicks);

        double solvedT = unreachable ? clamp(rawDist / speed, MIN_SOLVE_TICKS, MAX_LEAD_TICKS) : flightTicks;
        double predX = targetX + vx * solvedT;
        double predY = targetY + vyEff * solvedT;
        double predZ = targetZ + vz * solvedT;
        double dx = predX - shooterX;
        double dy = predY - shooterY;
        double dz = predZ - shooterZ;

        double thetaRad;
        if (unreachable) {
            // Target beyond theoretical max range for this velocity -> optimal 45-degree launch.
            double horiz = Math.hypot(dx, dz);
            thetaRad = horiz < 1.0e-4
                    ? (dy >= 0.0 ? Math.toRadians(89.0) : Math.toRadians(-89.0))
                    : Math.PI * 0.25;
        } else {
            double s = discreteDragSum(solvedT, drag);
            double gravDrop = discreteGravityDrop(solvedT, g, drag, s);
            double invS = 1.0 / Math.max(1.0e-6, s);
            double vx0 = dx * invS;
            double vy0 = (dy + gravDrop) * invS;
            double vz0 = dz * invS;
            double horizVel = Math.hypot(vx0, vz0);
            thetaRad = horizVel < 1.0e-6
                    ? (vy0 >= 0.0 ? Math.toRadians(89.0) : Math.toRadians(-89.0))
                    : Math.atan2(vy0, horizVel);
        }

        float yawDeg = wrapDegrees((float) Math.toDegrees(Math.atan2(-dx, dz)));
        float pitchDeg = (float) clamp(-Math.toDegrees(thetaRad), -89.0, 89.0);
        if (!Float.isFinite(yawDeg) || !Float.isFinite(pitchDeg)) {
            return BallisticAim.invalid(targetX, targetY, targetZ);
        }
        return new BallisticAim(yawDeg, pitchDeg, rawDist, solvedT, predX, predY, predZ, true);
    }

    /**
     * Exact zero-allocation safeguarded Newton-Raphson + bracketed bisection solver for the
     * earliest (low-arc) discrete Minecraft projectile intercept time {@code t in [0.01, MAX_LEAD_TICKS]}.
     *
     * <p>Solves {@code h(t) = ||deltaPos(t) + (0, G(t), 0)|| - speed * S(t) = 0} where
     * {@code S(t) = (1 - d^t) / (1 - d)} and {@code G(t) = (g / (1 - d)) * (t - S(t))} match
     * Minecraft's discrete per-tick {@code pos += vel; vel *= d; vel.y -= g} update identically.
     * Returns {@link Double#NaN} if the moving target is physically out of ballistic range.</p>
     */
    private static double solveBallisticFlightTicks(
            double dx0, double dy0, double dz0,
            double vx, double vyEff, double vz,
            double speed, double g, double drag
    ) {
        double oneMinusDrag = 1.0 - drag;
        boolean hasDrag = oneMinusDrag > 1.0e-7;
        double lnDrag = hasDrag ? Math.log(drag) : 0.0;
        double invOneMinusDrag = hasDrag ? (1.0 / oneMinusDrag) : 0.0;
        double gOverOneMinusDrag = hasDrag ? (g * invOneMinusDrag) : 0.0;

        double rawDist = Math.sqrt(dx0 * dx0 + dy0 * dy0 + dz0 * dz0);
        double t = clamp(rawDist / speed, MIN_SOLVE_TICKS, MAX_LEAD_TICKS);

        double tPos = 0.0;
        double tNeg = Double.NaN;

        for (int iter = 0; iter < 12; iter++) {
            double s;
            double dS;
            double gravDrop;
            double dGrav;
            if (hasDrag) {
                double p = Math.exp(t * lnDrag);
                s = (1.0 - p) * invOneMinusDrag;
                dS = (-p * lnDrag) * invOneMinusDrag;
                if (g > 1.0e-9 && t > 1.0) {
                    gravDrop = gOverOneMinusDrag * (t - s);
                    if (gravDrop < 0.0) {
                        gravDrop = 0.0;
                        dGrav = 0.0;
                    } else {
                        dGrav = gOverOneMinusDrag * (1.0 - dS);
                    }
                } else {
                    gravDrop = 0.0;
                    dGrav = 0.0;
                }
            } else {
                s = t;
                dS = 1.0;
                if (g > 1.0e-9 && t > 1.0) {
                    gravDrop = 0.5 * g * t * (t - 1.0);
                    dGrav = g * (t - 0.5);
                } else {
                    gravDrop = 0.0;
                    dGrav = 0.0;
                }
            }

            double rx = dx0 + vx * t;
            double ry = dy0 + vyEff * t + gravDrop;
            double rz = dz0 + vz * t;
            double reqDist = Math.sqrt(rx * rx + ry * ry + rz * rz);
            double h = reqDist - speed * s;

            if (Math.abs(h) < 1.0e-5) {
                return t;
            }

            double dReq = reqDist > 1.0e-9
                    ? (rx * vx + ry * (vyEff + dGrav) + rz * vz) / reqDist
                    : 0.0;
            double dh = dReq - speed * dS;

            if (h <= 0.0) {
                // Inside negative trough -> earliest low-arc root is guaranteed in (tPos, t].
                tNeg = t;
            } else if (dh < -1.0e-7 && (Double.isNaN(tNeg) || t < tNeg)) {
                // Still descending toward the low-arc root.
                tPos = Math.max(tPos, t);
            }

            double nextT;
            if (!Double.isNaN(tNeg)) {
                if (tNeg - tPos < 1.0e-5) {
                    return 0.5 * (tPos + tNeg);
                }
                double newton = Math.abs(dh) > 1.0e-8 ? (t - h / dh) : Double.NaN;
                if (Double.isFinite(newton) && newton > tPos + 1.0e-7 && newton < tNeg - 1.0e-7) {
                    nextT = newton;
                } else {
                    nextT = 0.5 * (tPos + tNeg);
                }
            } else if (dh < -1.0e-7) {
                double step = -h / dh;
                double maxStep = Math.max(1.5, t * 1.5);
                nextT = clamp(t + clamp(step, 0.02, maxStep), MIN_SOLVE_TICKS, MAX_LEAD_TICKS);
                if (Math.abs(nextT - t) < 1.0e-6) {
                    break;
                }
            } else {
                // Past the trough minimum without crossing zero -> search left if we jumped past a narrow trough.
                double probe = 0.5 * (tPos + t);
                if (probe <= tPos + 1.0e-4 || iter >= 8) {
                    break;
                }
                nextT = probe;
            }
            t = nextT;
        }

        // Coarse fallback scan when Newton missed a narrow negative trough near max ballistic range.
        if (Double.isNaN(tNeg)) {
            double bestNegT = Double.NaN;
            double bestPosT = 0.0;
            for (int i = 1; i <= 10; i++) {
                double probeT = (MAX_LEAD_TICKS * i) / 10.0;
                double s = discreteDragSum(probeT, drag);
                double gravDrop = discreteGravityDrop(probeT, g, drag, s);
                double rx = dx0 + vx * probeT;
                double ry = dy0 + vyEff * probeT + gravDrop;
                double rz = dz0 + vz * probeT;
                double h = Math.sqrt(rx * rx + ry * ry + rz * rz) - speed * s;
                if (h <= 0.0) {
                    bestNegT = probeT;
                    break;
                }
                bestPosT = probeT;
            }
            if (Double.isNaN(bestNegT)) {
                return Double.NaN;
            }
            // Refine the bracket [bestPosT, bestNegT] via bisection to sub-millitick precision.
            double lo = bestPosT;
            double hi = bestNegT;
            for (int b = 0; b < 18; b++) {
                double mid = 0.5 * (lo + hi);
                double s = discreteDragSum(mid, drag);
                double gravDrop = discreteGravityDrop(mid, g, drag, s);
                double rx = dx0 + vx * mid;
                double ry = dy0 + vyEff * mid + gravDrop;
                double rz = dz0 + vz * mid;
                double h = Math.sqrt(rx * rx + ry * ry + rz * rz) - speed * s;
                if (Math.abs(h) < 1.0e-5) {
                    return mid;
                }
                if (h > 0.0) {
                    lo = mid;
                } else {
                    hi = mid;
                }
            }
            return 0.5 * (lo + hi);
        }

        return 0.5 * (tPos + tNeg);
    }

    private static double discreteDragSum(double t, double drag) {
        double oneMinusDrag = 1.0 - drag;
        if (oneMinusDrag <= 1.0e-7) {
            return t;
        }
        return (1.0 - Math.exp(t * Math.log(drag))) / oneMinusDrag;
    }

    private static double discreteGravityDrop(double t, double g, double drag, double s) {
        if (g <= 1.0e-9 || t <= 1.0) {
            return 0.0;
        }
        double oneMinusDrag = 1.0 - drag;
        if (oneMinusDrag <= 1.0e-7) {
            return 0.5 * g * t * (t - 1.0);
        }
        return Math.max(0.0, (g / oneMinusDrag) * (t - s));
    }

    /**
     * Pure-Java check verifying whether a moving target is physically reachable by a projectile
     * with the given speed, gravity, and drag (used for smart ammo conservation).
     */
    public static boolean isTargetWithinBallisticRange(
            double shooterX, double shooterY, double shooterZ,
            double targetX, double targetY, double targetZ,
            double targetVx, double targetVy, double targetVz,
            double projectileSpeed, double gravityPerTickSq, double dragPerTick
    ) {
        if (!Double.isFinite(shooterX) || !Double.isFinite(shooterY) || !Double.isFinite(shooterZ)
                || !Double.isFinite(targetX) || !Double.isFinite(targetY) || !Double.isFinite(targetZ)
                || !Double.isFinite(projectileSpeed) || projectileSpeed < 0.25) {
            return false;
        }
        double g = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : ARROW_GRAVITY;
        double drag = Double.isFinite(dragPerTick) ? clamp(dragPerTick, 0.20, 1.0) : ARROW_DRAG;
        double vx = Double.isFinite(targetVx) ? clamp(targetVx, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double vy = Double.isFinite(targetVy) ? clamp(targetVy, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double vz = Double.isFinite(targetVz) ? clamp(targetVz, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double dx = targetX - shooterX;
        double dy = targetY - shooterY;
        double dz = targetZ - shooterZ;
        if (dx * dx + dy * dy + dz * dz < 1.0e-8) {
            return false;
        }
        return Double.isFinite(solveBallisticFlightTicks(dx, dy, dz, vx, vy * 0.45, vz, projectileSpeed, g, drag));
    }

    /**
     * Zero-allocation exact discrete trajectory sampler: writes the projectile's world position
     * at flight tick {@code t} into {@code outXYZ[0..2]} for multi-segment arc LOS &amp; friendly-fire
     * verification.
     */
    public static void sampleBallisticPoint(
            double sx, double sy, double sz,
            float yawDeg, float pitchDeg,
            double speed, double gravityPerTickSq, double dragPerTick,
            double t,
            double[] outXYZ
    ) {
        if (outXYZ == null || outXYZ.length < 3) {
            return;
        }
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double cosPitch = Math.cos(pitchRad);
        double vx0 = -Math.sin(yawRad) * cosPitch * speed;
        double vy0 = -Math.sin(pitchRad) * speed;
        double vz0 = Math.cos(yawRad) * cosPitch * speed;

        double safeT = Math.max(0.0, t);
        double safeDrag = Double.isFinite(dragPerTick) ? clamp(dragPerTick, 0.20, 1.0) : ARROW_DRAG;
        double safeG = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : 0.0;
        double s = discreteDragSum(safeT, safeDrag);
        double drop = discreteGravityDrop(safeT, safeG, safeDrag, s);
        outXYZ[0] = sx + vx0 * s;
        outXYZ[1] = sy + vy0 * s - drop;
        outXYZ[2] = sz + vz0 * s;
    }

    /**
     * Zero-allocation smoothed target velocity estimator combining live {@code deltaMovement}
     * with finite-difference position tracking while stripping Minecraft's grounded
     * {@code -0.0784} gravity bias so standing/walking mobs are never aimed low.
     *
     * <p>Writes {@code {vx, vy, vz}} into {@code outVel[0..2]}.</p>
     */
    public static void estimateTargetVelocity(
            boolean onGround,
            double dmX, double dmY, double dmZ,
            boolean hasPosDelta,
            double posVx, double posVy, double posVz,
            boolean hasPrevEma,
            double prevEmaVx, double prevEmaVy, double prevEmaVz,
            double[] outVel
    ) {
        if (outVel == null || outVel.length < 3) {
            return;
        }
        double cleanDmX = Double.isFinite(dmX) ? dmX : 0.0;
        double cleanDmY = Double.isFinite(dmY) ? dmY : 0.0;
        double cleanDmZ = Double.isFinite(dmZ) ? dmZ : 0.0;
        if (onGround && cleanDmY < 0.0 && cleanDmY >= GROUNDED_GRAVITY_EPS) {
            cleanDmY = 0.0;
        }

        double rawVx;
        double rawVy;
        double rawVz;
        if (hasPosDelta && Double.isFinite(posVx) && Double.isFinite(posVy) && Double.isFinite(posVz)) {
            double posHorizSq = posVx * posVx + posVz * posVz;
            double dmHorizSq = cleanDmX * cleanDmX + cleanDmZ * cleanDmZ;
            // Teleport / knockback spike guard (> 1.8 blocks/tick) -> trust deltaMovement only.
            if (posHorizSq > 3.24 || Math.abs(posVy) > 1.8) {
                rawVx = cleanDmX;
                rawVy = cleanDmY;
                rawVz = cleanDmZ;
            } else if (dmHorizSq < 1.0e-5 && posHorizSq > 1.0e-5) {
                // Server-side Players / some mobs report zero deltaMovement while walking -> trust position delta!
                rawVx = posVx;
                rawVy = onGround ? 0.0 : posVy;
                rawVz = posVz;
            } else {
                // Blend position delta (65%) with instantaneous deltaMovement (35%) for low-lag accuracy.
                rawVx = posVx * 0.65 + cleanDmX * 0.35;
                rawVy = onGround ? 0.0 : (posVy * 0.50 + cleanDmY * 0.50);
                rawVz = posVz * 0.65 + cleanDmZ * 0.35;
            }
        } else {
            rawVx = cleanDmX;
            rawVy = cleanDmY;
            rawVz = cleanDmZ;
        }

        double vx;
        double vy;
        double vz;
        if (hasPrevEma && Double.isFinite(prevEmaVx) && Double.isFinite(prevEmaVy) && Double.isFinite(prevEmaVz)) {
            // Fast-response EMA (alpha=0.60) filters tick jitter without lagging strafing direction flips.
            vx = prevEmaVx * 0.40 + rawVx * 0.60;
            vy = prevEmaVy * 0.40 + rawVy * 0.60;
            vz = prevEmaVz * 0.40 + rawVz * 0.60;
        } else {
            vx = rawVx;
            vy = rawVy;
            vz = rawVz;
        }
        outVel[0] = clamp(vx, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK);
        outVel[1] = clamp(vy, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK);
        outVel[2] = clamp(vz, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK);
    }

    /**
     * {@link Vec3} overload for {@link #computeBallisticAim}.
     */
    public static BallisticAim computeBallisticAim(
            Vec3 shooterEye,
            Vec3 targetPoint,
            Vec3 targetVelocity,
            double projectileSpeed,
            double gravityPerTickSq
    ) {
        if (shooterEye == null || targetPoint == null) {
            return BallisticAim.invalid(0.0, 0.0, 0.0);
        }
        Vec3 vel = targetVelocity != null ? targetVelocity : Vec3.ZERO;
        return computeBallisticAim(
                shooterEye.x, shooterEye.y, shooterEye.z,
                targetPoint.x, targetPoint.y, targetPoint.z,
                vel.x, vel.y, vel.z,
                projectileSpeed, gravityPerTickSq
        );
    }

    /**
     * Entity convenience overload aiming from {@code companion}'s eye to {@code target}'s upper-torso
     * center (~65% height) using target's smoothed velocity (with grounded gravity artifact stripped)
     * and exact weapon/medium drag.
     */
    public static BallisticAim computeBallisticAim(
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedWeaponKind weaponKind,
            double projectileSpeed,
            double gravityPerTickSq
    ) {
        if (companion == null || target == null) {
            return BallisticAim.invalid(0.0, 0.0, 0.0);
        }
        RangedState state = STATES.get(companion.getUUID());
        return computeBallisticAimInternal(companion, target, weaponKind, projectileSpeed, gravityPerTickSq, state);
    }

    private static BallisticAim computeBallisticAimInternal(
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedWeaponKind weaponKind,
            double projectileSpeed,
            double gravityPerTickSq,
            RangedState state
    ) {
        double eyeX = companion.getX();
        double eyeY = companion.getEyeY();
        double eyeZ = companion.getZ();
        double tx = target.getX();
        double ty = target.getY() + target.getBbHeight() * 0.65;
        double tz = target.getZ();

        double speed = projectileSpeed > 0.0 ? projectileSpeed
                : (weaponKind != null ? weaponKind.defaultSpeed() : BOW_PROJECTILE_SPEED);
        double gravity = gravityPerTickSq >= 0.0 ? gravityPerTickSq
                : (weaponKind != null ? weaponKind.defaultGravity() : ARROW_GRAVITY);
        double drag = resolveEffectiveDrag(companion, weaponKind, speed);

        Vec3 dm = target.getDeltaMovement();
        boolean onGround = target.onGround();
        double vx;
        double vy;
        double vz;
        if (state != null) {
            long nowTick = companion.level() != null ? companion.level().getGameTime() : companion.tickCount;
            int targetId = target.getId();
            boolean hasPosDelta = false;
            double posVx = 0.0;
            double posVy = 0.0;
            double posVz = 0.0;
            if (state.trackedTargetId == targetId) {
                long dt = nowTick - state.trackedTick;
                if (dt >= 1L && dt <= 4L) {
                    double invDt = 1.0 / dt;
                    posVx = (tx - state.lastTx) * invDt;
                    posVy = (ty - state.lastTy) * invDt;
                    posVz = (tz - state.lastTz) * invDt;
                    hasPosDelta = true;
                } else if (dt == 0L && state.hasVelSample) {
                    // Same tick re-query -> reuse smoothed sample without distorting EMA.
                    return computeBallisticAim(
                            eyeX, eyeY, eyeZ, tx, ty, tz,
                            state.emaVx, state.emaVy, state.emaVz,
                            speed, gravity, drag);
                }
            } else {
                state.hasVelSample = false;
            }
            estimateTargetVelocity(
                    onGround, dm.x, dm.y, dm.z,
                    hasPosDelta, posVx, posVy, posVz,
                    state.hasVelSample, state.emaVx, state.emaVy, state.emaVz,
                    state.velScratch);
            vx = state.velScratch[0];
            vy = state.velScratch[1];
            vz = state.velScratch[2];
            state.trackedTargetId = targetId;
            state.trackedTick = nowTick;
            state.lastTx = tx;
            state.lastTy = ty;
            state.lastTz = tz;
            state.emaVx = vx;
            state.emaVy = vy;
            state.emaVz = vz;
            state.hasVelSample = true;
        } else {
            vx = dm.x;
            vy = (onGround && dm.y < 0.0 && dm.y >= GROUNDED_GRAVITY_EPS) ? 0.0 : dm.y;
            vz = dm.z;
        }

        return computeBallisticAim(eyeX, eyeY, eyeZ, tx, ty, tz, vx, vy, vz, speed, gravity, drag);
    }

    private static double resolveEffectiveDrag(
            OalgoCompanionEntity companion,
            RangedWeaponKind weaponKind,
            double speed
    ) {
        if (weaponKind == RangedWeaponKind.TRIDENT) {
            return TRIDENT_DRAG;
        }
        if (weaponKind == RangedWeaponKind.TACZ_GUN || speed >= 6.0) {
            return FIREARM_DRAG;
        }
        if ((weaponKind == RangedWeaponKind.BOW || weaponKind == RangedWeaponKind.CROSSBOW)
                && companion != null && companion.isUnderWater()) {
            return WATER_ARROW_DRAG;
        }
        return weaponKind != null ? weaponKind.defaultDrag() : ARROW_DRAG;
    }

    /**
     * Converts Minecraft yaw/pitch angles (degrees) into a normalized 3D unit direction vector.
     */
    public static Vec3 directionFromYawPitch(float yawDeg, float pitchDeg) {
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double cosPitch = Math.cos(pitchRad);
        double x = -Math.sin(yawRad) * cosPitch;
        double y = -Math.sin(pitchRad);
        double z = Math.cos(yawRad) * cosPitch;
        Vec3 v = new Vec3(x, y, z);
        double len = v.length();
        return len > 1.0e-6 ? v.scale(1.0 / len) : new Vec3(0.0, 0.0, 1.0);
    }

    /**
     * Pure-Java straight-line {@code {yawDeg, pitchDeg}} from a delta vector.
     */
    public static float[] yawPitchFromDelta(double dx, double dy, double dz) {
        double horiz = Math.hypot(dx, dz);
        float yaw = wrapDegrees((float) Math.toDegrees(Math.atan2(-dx, dz)));
        float pitch = (float) clamp(-Math.toDegrees(Math.atan2(dy, Math.max(1.0e-6, horiz))), -89.0, 89.0);
        return new float[]{yaw, pitch};
    }

    // -------------------------------------------------------------------------
    // 2. Line-of-Sight & Strict Friendly-Fire Guard (Pure Geometry + Server Raycast)
    // -------------------------------------------------------------------------

    /**
     * Exact 3D slab-method intersection test between line segment {@code P0 -> P1} ({@code t in [0, 1]})
     * and axis-aligned bounding box {@code [min, max]}. Zero-allocation scalar implementation,
     * pure-Java unit-testable.
     */
    public static boolean segmentIntersectsBox(
            double x0, double y0, double z0,
            double x1, double y1, double z1,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ
    ) {
        double tMin = 0.0;
        double tMax = 1.0;

        // X slab
        double dx = x1 - x0;
        if (Math.abs(dx) < 1.0e-9) {
            if (x0 < minX || x0 > maxX) {
                return false;
            }
        } else {
            double invX = 1.0 / dx;
            double tx1 = (minX - x0) * invX;
            double tx2 = (maxX - x0) * invX;
            if (tx1 > tx2) {
                double tmp = tx1;
                tx1 = tx2;
                tx2 = tmp;
            }
            if (tx1 > tMin) tMin = tx1;
            if (tx2 < tMax) tMax = tx2;
            if (tMin > tMax) {
                return false;
            }
        }

        // Y slab
        double dy = y1 - y0;
        if (Math.abs(dy) < 1.0e-9) {
            if (y0 < minY || y0 > maxY) {
                return false;
            }
        } else {
            double invY = 1.0 / dy;
            double ty1 = (minY - y0) * invY;
            double ty2 = (maxY - y0) * invY;
            if (ty1 > ty2) {
                double tmp = ty1;
                ty1 = ty2;
                ty2 = tmp;
            }
            if (ty1 > tMin) tMin = ty1;
            if (ty2 < tMax) tMax = ty2;
            if (tMin > tMax) {
                return false;
            }
        }

        // Z slab
        double dz = z1 - z0;
        if (Math.abs(dz) < 1.0e-9) {
            if (z0 < minZ || z0 > maxZ) {
                return false;
            }
        } else {
            double invZ = 1.0 / dz;
            double tz1 = (minZ - z0) * invZ;
            double tz2 = (maxZ - z0) * invZ;
            if (tz1 > tz2) {
                double tmp = tz1;
                tz1 = tz2;
                tz2 = tmp;
            }
            if (tz1 > tMin) tMin = tz1;
            if (tz2 < tMax) tMax = tz2;
            if (tMin > tMax) {
                return false;
            }
        }

        return tMax >= 0.0 && tMin <= 1.0;
    }

    /**
     * Squared Euclidean distance from point {@code P} to finite segment {@code A -> B}.
     */
    public static double pointToSegmentDistanceSq(
            double px, double py, double pz,
            double ax, double ay, double az,
            double bx, double by, double bz
    ) {
        double abx = bx - ax;
        double aby = by - ay;
        double abz = bz - az;
        double lenSq = abx * abx + aby * aby + abz * abz;
        if (lenSq < 1.0e-9) {
            double dx = px - ax;
            double dy = py - ay;
            double dz = pz - az;
            return dx * dx + dy * dy + dz * dz;
        }
        double t = clamp(((px - ax) * abx + (py - ay) * aby + (pz - az) * abz) / lenSq, 0.0, 1.0);
        double cx = ax + abx * t;
        double cy = ay + aby * t;
        double cz = az + abz * t;
        double dx = px - cx;
        double dy = py - cy;
        double dz = pz - cz;
        return dx * dx + dy * dy + dz * dz;
    }

    /**
     * Pure-Java friendly-fire corridor check: returns {@code true} if a friendly entity standing at
     * {@code (friendlyX, friendlyFeetY, friendlyZ)} with half-width {@code friendlyHalfWidth} and
     * {@code friendlyHeight} intersects the safety-inflated firing line from shooter eye to target.
     */
    public static boolean isFriendlyInLineOfFire(
            double shooterX, double shooterY, double shooterZ,
            double targetX, double targetY, double targetZ,
            double friendlyX, double friendlyFeetY, double friendlyZ,
            double friendlyHalfWidth, double friendlyHeight
    ) {
        double r = Math.max(0.3, friendlyHalfWidth) + FRIENDLY_FIRE_MARGIN_XZ;
        double h = Math.max(0.5, friendlyHeight);
        return segmentIntersectsBox(
                shooterX, shooterY, shooterZ,
                targetX, targetY, targetZ,
                friendlyX - r, friendlyFeetY - FRIENDLY_FIRE_MARGIN_Y, friendlyZ - r,
                friendlyX + r, friendlyFeetY + h + FRIENDLY_FIRE_MARGIN_Y, friendlyZ + r
        );
    }

    /**
     * Pure-Java moving-friendly corridor check: protects allies who are currently clear of the
     * firing line but moving into the projectile's path during its flight time (swept AABB union
     * from {@code t = 0} to the projectile's crossing time, capped at {@link #MAX_FRIENDLY_LEAD_TICKS}).
     */
    public static boolean isMovingFriendlyInLineOfFire(
            double shooterX, double shooterY, double shooterZ,
            double targetX, double targetY, double targetZ,
            double friendlyX, double friendlyFeetY, double friendlyZ,
            double friendlyVx, double friendlyVy, double friendlyVz,
            double friendlyHalfWidth, double friendlyHeight,
            double projectileSpeed
    ) {
        double r = Math.max(0.3, friendlyHalfWidth) + FRIENDLY_FIRE_MARGIN_XZ;
        double h = Math.max(0.5, friendlyHeight);
        double minX = friendlyX - r;
        double minY = friendlyFeetY - FRIENDLY_FIRE_MARGIN_Y;
        double minZ = friendlyZ - r;
        double maxX = friendlyX + r;
        double maxY = friendlyFeetY + h + FRIENDLY_FIRE_MARGIN_Y;
        double maxZ = friendlyZ + r;

        if (segmentIntersectsBox(shooterX, shooterY, shooterZ, targetX, targetY, targetZ,
                minX, minY, minZ, maxX, maxY, maxZ)) {
            return true;
        }
        double fvx = Double.isFinite(friendlyVx) ? clamp(friendlyVx, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double fvy = Double.isFinite(friendlyVy) ? clamp(friendlyVy, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double fvz = Double.isFinite(friendlyVz) ? clamp(friendlyVz, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        if (fvx * fvx + fvy * fvy + fvz * fvz < 1.0e-5) {
            return false;
        }
        double safeSpeed = Double.isFinite(projectileSpeed) ? Math.max(0.5, projectileSpeed) : BOW_PROJECTILE_SPEED;
        double distToAlly = Math.sqrt(
                (friendlyX - shooterX) * (friendlyX - shooterX)
                        + (friendlyFeetY + h * 0.5 - shooterY) * (friendlyFeetY + h * 0.5 - shooterY)
                        + (friendlyZ - shooterZ) * (friendlyZ - shooterZ));
        double tCross = clamp(distToAlly / safeSpeed, 0.5, MAX_FRIENDLY_LEAD_TICKS);
        double predDx = fvx * tCross;
        double predDy = fvy * 0.5 * tCross;
        double predDz = fvz * tCross;
        double sMinX = Math.min(minX, minX + predDx);
        double sMinY = Math.min(minY, minY + predDy);
        double sMinZ = Math.min(minZ, minZ + predDz);
        double sMaxX = Math.max(maxX, maxX + predDx);
        double sMaxY = Math.max(maxY, maxY + predDy);
        double sMaxZ = Math.max(maxZ, maxZ + predDz);
        return segmentIntersectsBox(shooterX, shooterY, shooterZ, targetX, targetY, targetZ,
                sMinX, sMinY, sMinZ, sMaxX, sMaxY, sMaxZ);
    }

    /**
     * Pure-Java multi-segment curved ballistic arc friendly-fire check (samples 4 exact chords
     * along {@code [0, flightTicks]} against the ally's velocity-swept safety-inflated bounding box).
     */
    public static boolean isFriendlyOnBallisticArc(
            double shooterX, double shooterY, double shooterZ,
            float yawDeg, float pitchDeg,
            double projectileSpeed, double gravityPerTickSq, double dragPerTick,
            double flightTicks,
            double friendlyX, double friendlyFeetY, double friendlyZ,
            double friendlyVx, double friendlyVy, double friendlyVz,
            double friendlyHalfWidth, double friendlyHeight
    ) {
        if (!Double.isFinite(flightTicks) || flightTicks <= 0.0 || !Float.isFinite(yawDeg) || !Float.isFinite(pitchDeg)) {
            return false;
        }
        double safeSpeed = Double.isFinite(projectileSpeed) ? Math.max(0.25, projectileSpeed) : BOW_PROJECTILE_SPEED;
        double r = Math.max(0.3, friendlyHalfWidth) + FRIENDLY_FIRE_MARGIN_XZ;
        double h = Math.max(0.5, friendlyHeight);
        double fvx = Double.isFinite(friendlyVx) ? clamp(friendlyVx, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double fvy = Double.isFinite(friendlyVy) ? clamp(friendlyVy, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;
        double fvz = Double.isFinite(friendlyVz) ? clamp(friendlyVz, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) : 0.0;

        double distToAlly = Math.sqrt(
                (friendlyX - shooterX) * (friendlyX - shooterX)
                        + (friendlyFeetY + h * 0.5 - shooterY) * (friendlyFeetY + h * 0.5 - shooterY)
                        + (friendlyZ - shooterZ) * (friendlyZ - shooterZ));
        double tCross = clamp(distToAlly / safeSpeed, 0.0, Math.min(flightTicks, MAX_FRIENDLY_LEAD_TICKS));

        double minX = Math.min(friendlyX - r, friendlyX + fvx * tCross - r);
        double minY = Math.min(friendlyFeetY - FRIENDLY_FIRE_MARGIN_Y, friendlyFeetY + fvy * 0.5 * tCross - FRIENDLY_FIRE_MARGIN_Y);
        double minZ = Math.min(friendlyZ - r, friendlyZ + fvz * tCross - r);
        double maxX = Math.max(friendlyX + r, friendlyX + fvx * tCross + r);
        double maxY = Math.max(friendlyFeetY + h + FRIENDLY_FIRE_MARGIN_Y, friendlyFeetY + h + fvy * 0.5 * tCross + FRIENDLY_FIRE_MARGIN_Y);
        double maxZ = Math.max(friendlyZ + r, friendlyZ + fvz * tCross + r);

        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double cosPitch = Math.cos(pitchRad);
        double vx0 = -Math.sin(yawRad) * cosPitch * safeSpeed;
        double vy0 = -Math.sin(pitchRad) * safeSpeed;
        double vz0 = Math.cos(yawRad) * cosPitch * safeSpeed;
        double safeDrag = Double.isFinite(dragPerTick) ? clamp(dragPerTick, 0.20, 1.0) : ARROW_DRAG;
        double safeG = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : 0.0;

        double prevX = shooterX;
        double prevY = shooterY;
        double prevZ = shooterZ;
        final int steps = 4;
        for (int i = 1; i <= steps; i++) {
            double ti = (flightTicks * i) / steps;
            double s = discreteDragSum(ti, safeDrag);
            double drop = discreteGravityDrop(ti, safeG, safeDrag, s);
            double nx = shooterX + vx0 * s;
            double ny = shooterY + vy0 * s - drop;
            double nz = shooterZ + vz0 * s;
            if (segmentIntersectsBox(prevX, prevY, prevZ, nx, ny, nz, minX, minY, minZ, maxX, maxY, maxZ)) {
                return true;
            }
            prevX = nx;
            prevY = ny;
            prevZ = nz;
        }
        return false;
    }

    /**
     * Pure-Java behind-target overshoot corridor check: protects allies standing directly behind
     * a hostile target (e.g. owner in melee combat with the target) within {@code overshootBlocks}
     * along the shot ray so a missed or lethal-pass-through shot never hits them.
     */
    public static boolean isFriendlyInOvershootCorridor(
            double shooterX, double shooterY, double shooterZ,
            double targetX, double targetY, double targetZ,
            double overshootBlocks,
            double friendlyX, double friendlyFeetY, double friendlyZ,
            double friendlyHalfWidth, double friendlyHeight
    ) {
        if (overshootBlocks <= 0.0) {
            return false;
        }
        double dx = targetX - shooterX;
        double dy = targetY - shooterY;
        double dz = targetZ - shooterZ;
        double len = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (len < 1.0e-4) {
            return false;
        }
        double inv = overshootBlocks / len;
        return isFriendlyInLineOfFire(
                targetX, targetY, targetZ,
                targetX + dx * inv, targetY + dy * inv, targetZ + dz * inv,
                friendlyX, friendlyFeetY, friendlyZ,
                friendlyHalfWidth, friendlyHeight);
    }

    /**
     * Pure-Java protected-entity classification policy (unit-testable without MC entity bootstrap).
     */
    public static boolean isProtectedEntityFlags(
            boolean isSelf,
            boolean isOwner,
            boolean isPlayer,
            boolean isCompanion,
            boolean isTamedPet,
            boolean isOwnedByPlayerOrCompanion,
            boolean isPlayerCreatedGolem,
            boolean isAllay,
            boolean isSameTeamAlly
    ) {
        return isSelf
                || isOwner
                || isPlayer
                || isCompanion
                || isTamedPet
                || isOwnedByPlayerOrCompanion
                || isPlayerCreatedGolem
                || isAllay
                || isSameTeamAlly;
    }

    /**
     * Strict friendly-fire target guard: returns {@code true} if {@code candidate} MUST NEVER be
     * shot (self, companion's owner, any {@link Player}, any {@link OalgoCompanionEntity},
     * any tamed {@link TamableAnimal}, any tamed {@link AbstractHorse}, any {@link OwnableEntity}
     * owned by a player/companion, player-created {@link IronGolem}, {@link Allay}, or same-team ally).
     */
    public static boolean isProtectedTarget(OalgoCompanionEntity companion, Entity candidate) {
        if (companion == null || candidate == null) {
            return true;
        }
        if (candidate == companion
                || companion.isOwner(candidate)
                || candidate instanceof Player
                || candidate instanceof OalgoCompanionEntity
                || candidate instanceof Allay) {
            return true;
        }
        if (candidate instanceof TamableAnimal tamable && tamable.isTame()) {
            return true;
        }
        if (candidate instanceof AbstractHorse horse && horse.isTamed()) {
            return true;
        }
        if (candidate instanceof IronGolem golem && golem.isPlayerCreated()) {
            return true;
        }
        if (candidate instanceof OwnableEntity ownable) {
            EntityReference<LivingEntity> ownerRef = ownable.getOwnerReference();
            if (ownerRef != null) {
                UUID ownerId = ownerRef.getUUID();
                if (ownerId != null && (companion.isOwner(ownerId) || ownerId.equals(companion.getUUID()))) {
                    return true;
                }
            }
            LivingEntity rootOwner = ownable.getRootOwner();
            if (rootOwner != null && (rootOwner instanceof Player
                    || rootOwner instanceof OalgoCompanionEntity
                    || companion.isOwner(rootOwner))) {
                return true;
            }
        }
        return companion.getTeam() != null && companion.isAlliedTo(candidate);
    }

    /**
     * Pure-Java splash potion effect suitability check: rejects beneficial potions and rejects
     * {@code instant_damage} (which HEALS undead!) and {@code poison} (undead are immune) when
     * targeting undead mobs ({@code targetInvertedHealAndHarm == true}).
     */
    public static boolean isEffectUsefulAgainstTarget(
            String effectId,
            boolean isHarmfulCategory,
            boolean targetInvertedHealAndHarm
    ) {
        if (!isHarmfulCategory) {
            return false;
        }
        if (!targetInvertedHealAndHarm) {
            return true;
        }
        String norm = effectId == null ? "" : effectId.trim().toLowerCase(Locale.ROOT);
        if (norm.equals("minecraft:instant_damage") || norm.endsWith(":instant_damage") || norm.equals("instant_damage")) {
            return false;
        }
        if (norm.equals("minecraft:poison") || norm.endsWith(":poison") || norm.equals("poison")) {
            return false;
        }
        return true;
    }

    /**
     * Full server-side line-of-sight and strict friendly-fire verification using {@link ClipContext}
     * plus zero-alloc inflated &amp; velocity-swept bounding-box checks along the direct line,
     * multi-segment ballistic arc, and behind-target overshoot corridor.
     */
    public static LineOfSightResult checkLineOfSight(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            BallisticAim aim
    ) {
        return checkLineOfSight(level, companion, target, aim, BOW_PROJECTILE_SPEED, ARROW_GRAVITY, ARROW_DRAG);
    }

    /**
     * Weapon-accurate overload checking the true curved trajectory for the equipped projectile's
     * speed, gravity, and drag, plus moving-ally swept AABBs and behind-target overshoot safety.
     */
    public static LineOfSightResult checkLineOfSight(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            BallisticAim aim,
            double projectileSpeed,
            double gravityPerTickSq,
            double dragPerTick
    ) {
        if (level == null || companion == null || target == null || !target.isAlive()) {
            return LineOfSightResult.wall("invalid_target");
        }
        if (isProtectedTarget(companion, target)) {
            return LineOfSightResult.friendly(target.getName().getString());
        }

        double eyeX = companion.getX();
        double eyeY = companion.getEyeY();
        double eyeZ = companion.getZ();
        Vec3 eye = new Vec3(eyeX, eyeY, eyeZ);

        double tx;
        double ty;
        double tz;
        if (aim != null && aim.valid()) {
            tx = aim.predictedX();
            ty = aim.predictedY();
            tz = aim.predictedZ();
        } else {
            tx = target.getX();
            ty = target.getY() + target.getBbHeight() * 0.65;
            tz = target.getZ();
        }
        Vec3 targetPos = new Vec3(tx, ty, tz);

        double dx = tx - eyeX;
        double dy = ty - eyeY;
        double dz = tz - eyeZ;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);

        // Compute true multi-point curved trajectory waypoints for lobbed arcs so low ceilings,
        // doorways, and elevated allies are caught accurately.
        boolean checkCurvedArc = false;
        double arc1X = 0.0, arc1Y = 0.0, arc1Z = 0.0;
        double arc2X = 0.0, arc2Y = 0.0, arc2Z = 0.0;
        double arc3X = 0.0, arc3Y = 0.0, arc3Z = 0.0;
        double safeSpeed = Double.isFinite(projectileSpeed) ? Math.max(0.25, projectileSpeed) : BOW_PROJECTILE_SPEED;
        double safeGravity = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : ARROW_GRAVITY;
        double safeDrag = Double.isFinite(dragPerTick) ? clamp(dragPerTick, 0.20, 1.0) : ARROW_DRAG;

        if (aim != null && aim.valid() && dist > 4.5 && aim.flightTicks() > 1.5 && safeGravity > 1.0e-5) {
            RangedState st = STATES.get(companion.getUUID());
            double[] tmp = st != null ? st.arcScratch : new double[3];
            sampleBallisticPoint(eyeX, eyeY, eyeZ, aim.yawDeg(), aim.pitchDeg(),
                    safeSpeed, safeGravity, safeDrag, aim.flightTicks() * 0.50, tmp);
            arc2X = tmp[0];
            arc2Y = tmp[1];
            arc2Z = tmp[2];
            double straightMidY = (eyeY + ty) * 0.5;
            if (arc2Y - straightMidY > 0.30) {
                checkCurvedArc = true;
                sampleBallisticPoint(eyeX, eyeY, eyeZ, aim.yawDeg(), aim.pitchDeg(),
                        safeSpeed, safeGravity, safeDrag, aim.flightTicks() * 0.25, tmp);
                arc1X = tmp[0];
                arc1Y = tmp[1];
                arc1Z = tmp[2];
                sampleBallisticPoint(eyeX, eyeY, eyeZ, aim.yawDeg(), aim.pitchDeg(),
                        safeSpeed, safeGravity, safeDrag, aim.flightTicks() * 0.75, tmp);
                arc3X = tmp[0];
                arc3Y = tmp[1];
                arc3Z = tmp[2];
            }
        }

        // 1. Block obstruction check via ClipContext.Block.COLLIDER.
        if (isSegmentBlockedByWall(level, companion, eye, targetPos, dist)) {
            return LineOfSightResult.wall("wall");
        }
        if (checkCurvedArc) {
            Vec3 p1 = new Vec3(arc1X, arc1Y, arc1Z);
            Vec3 p2 = new Vec3(arc2X, arc2Y, arc2Z);
            Vec3 p3 = new Vec3(arc3X, arc3Y, arc3Z);
            if (isSegmentBlockedByWall(level, companion, eye, p1, eye.distanceTo(p1) + 0.20)
                    || isSegmentBlockedByWall(level, companion, p1, p2, p1.distanceTo(p2) + 0.20)
                    || isSegmentBlockedByWall(level, companion, p2, p3, p2.distanceTo(p3) + 0.20)
                    || isSegmentBlockedByWall(level, companion, p3, targetPos, p3.distanceTo(targetPos))) {
                return LineOfSightResult.wall("ceiling");
            }
        }

        // Compute behind-target overshoot ray endpoint (clamped at first solid wall behind target)
        // so an owner/ally standing right behind a hostile target is never hit by a miss/pass-through.
        double overX = tx;
        double overY = ty;
        double overZ = tz;
        boolean hasOvershoot = dist > 0.5;
        if (hasOvershoot) {
            double inv = OVERSHOOT_SAFETY_BLOCKS / dist;
            Vec3 rawOver = new Vec3(tx + dx * inv, ty + dy * inv, tz + dz * inv);
            BlockHitResult backWall = level.clip(new ClipContext(
                    targetPos, rawOver, ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, companion));
            if (backWall.getType() != HitResult.Type.MISS) {
                Vec3 hitLoc = backWall.getLocation();
                overX = hitLoc.x;
                overY = hitLoc.y;
                overZ = hitLoc.z;
            } else {
                overX = rawOver.x;
                overY = rawOver.y;
                overZ = rawOver.z;
            }
        }

        // 2. Strict friendly-fire entity corridor guard (zero AABB.inflate per ally, includes moving-ally sweep).
        double cMinX = Math.min(Math.min(eyeX, tx), overX);
        double cMinY = Math.min(Math.min(eyeY, ty), overY);
        double cMinZ = Math.min(Math.min(eyeZ, tz), overZ);
        double cMaxX = Math.max(Math.max(eyeX, tx), overX);
        double cMaxY = Math.max(Math.max(eyeY, ty), overY);
        double cMaxZ = Math.max(Math.max(eyeZ, tz), overZ);
        if (checkCurvedArc) {
            cMaxY = Math.max(cMaxY, Math.max(arc1Y, Math.max(arc2Y, arc3Y)));
            cMinY = Math.min(cMinY, Math.min(arc1Y, Math.min(arc2Y, arc3Y)));
        }
        AABB corridor = new AABB(
                cMinX - 2.0, cMinY - 1.5, cMinZ - 2.0,
                cMaxX + 2.0, cMaxY + 1.5, cMaxZ + 2.0);
        List<Entity> protectedEntities = level.getEntities(companion, corridor,
                e -> e.isAlive() && e != target && isProtectedTarget(companion, e));
        for (int i = 0, n = protectedEntities.size(); i < n; i++) {
            Entity ally = protectedEntities.get(i);
            AABB rawBox = ally.getBoundingBox();
            double bMinX = rawBox.minX - FRIENDLY_FIRE_MARGIN_XZ;
            double bMinY = rawBox.minY - FRIENDLY_FIRE_MARGIN_Y;
            double bMinZ = rawBox.minZ - FRIENDLY_FIRE_MARGIN_XZ;
            double bMaxX = rawBox.maxX + FRIENDLY_FIRE_MARGIN_XZ;
            double bMaxY = rawBox.maxY + FRIENDLY_FIRE_MARGIN_Y;
            double bMaxZ = rawBox.maxZ + FRIENDLY_FIRE_MARGIN_XZ;

            // Expand box along ally's movement vector up to projectile crossing time so moving allies
            // cannot walk directly into an arrow/bullet in flight.
            Vec3 allyVel = ally.getDeltaMovement();
            double avx = allyVel.x;
            double avy = (ally.onGround() && allyVel.y < 0.0 && allyVel.y >= GROUNDED_GRAVITY_EPS) ? 0.0 : allyVel.y;
            double avz = allyVel.z;
            if (avx * avx + avy * avy + avz * avz > 1.0e-5) {
                double adx = ally.getX() - eyeX;
                double ady = ally.getY() + ally.getBbHeight() * 0.5 - eyeY;
                double adz = ally.getZ() - eyeZ;
                double tCross = clamp(Math.sqrt(adx * adx + ady * ady + adz * adz) / safeSpeed, 0.5, MAX_FRIENDLY_LEAD_TICKS);
                double sx = clamp(avx, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) * tCross;
                double sy = clamp(avy, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) * 0.5 * tCross;
                double sz = clamp(avz, -MAX_TARGET_SPEED_PER_TICK, MAX_TARGET_SPEED_PER_TICK) * tCross;
                if (sx < 0.0) bMinX += sx; else bMaxX += sx;
                if (sy < 0.0) bMinY += sy; else bMaxY += sy;
                if (sz < 0.0) bMinZ += sz; else bMaxZ += sz;
            }

            if (segmentIntersectsBox(eyeX, eyeY, eyeZ, tx, ty, tz, bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)) {
                return LineOfSightResult.friendly(ally.getName().getString());
            }
            if (hasOvershoot && segmentIntersectsBox(tx, ty, tz, overX, overY, overZ,
                    bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)) {
                return LineOfSightResult.friendly(ally.getName().getString());
            }
            if (checkCurvedArc) {
                if (segmentIntersectsBox(eyeX, eyeY, eyeZ, arc1X, arc1Y, arc1Z, bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)
                        || segmentIntersectsBox(arc1X, arc1Y, arc1Z, arc2X, arc2Y, arc2Z, bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)
                        || segmentIntersectsBox(arc2X, arc2Y, arc2Z, arc3X, arc3Y, arc3Z, bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)
                        || segmentIntersectsBox(arc3X, arc3Y, arc3Z, tx, ty, tz, bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)) {
                    return LineOfSightResult.friendly(ally.getName().getString());
                }
            }
        }

        return LineOfSightResult.CLEAR;
    }

    public static boolean hasClearLineOfSight(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            BallisticAim aim
    ) {
        return checkLineOfSight(level, companion, target, aim).clear();
    }

    /**
     * Checks whether any protected entity (and optionally the companion herself for self-harming
     * AoE such as splash potions or explosive RPG rounds) stands within {@code radius} blocks of
     * {@code center}. Returns the blocker's display name, or {@code ""} when clear.
     */
    private static String findProtectedEntityInRadius(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            Vec3 center,
            double radius,
            boolean includeSelf
    ) {
        if (level == null || companion == null || center == null || radius <= 0.0) {
            return "";
        }
        double radiusSq = radius * radius;
        if (includeSelf && companion.position().distanceToSqr(center) <= radiusSq) {
            return companion.getCompanionName();
        }
        AABB box = new AABB(center, center).inflate(radius, radius, radius);
        List<Entity> allies = level.getEntities(companion, box,
                e -> e.isAlive() && e != target && isProtectedTarget(companion, e));
        for (Entity ally : allies) {
            if (ally.position().distanceToSqr(center) <= radiusSq
                    || ally.getBoundingBox().distanceToSqr(center) <= radiusSq) {
                return ally.getName().getString();
            }
        }
        return "";
    }

    /**
     * Checks a ray from {@code origin} to {@code desiredEnd} (clamped at the first solid wall)
     * against all protected entities. Returns the first blocking ally's name, or {@code ""} if clear.
     */
    private static String findFriendlyAlongRay(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            Vec3 origin,
            Vec3 desiredEnd
    ) {
        if (level == null || companion == null || origin == null || desiredEnd == null) {
            return "";
        }
        Vec3 rayEnd = desiredEnd;
        BlockHitResult wallHit = level.clip(new ClipContext(
                origin, desiredEnd, ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, companion));
        if (wallHit.getType() != HitResult.Type.MISS) {
            rayEnd = wallHit.getLocation();
        }
        AABB corridor = new AABB(origin, rayEnd).inflate(1.25, 1.25, 1.25);
        List<Entity> allies = level.getEntities(companion, corridor,
                e -> e.isAlive() && e != target && isProtectedTarget(companion, e));
        for (int i = 0, n = allies.size(); i < n; i++) {
            Entity ally = allies.get(i);
            AABB allyBox = ally.getBoundingBox();
            if (segmentIntersectsBox(origin.x, origin.y, origin.z, rayEnd.x, rayEnd.y, rayEnd.z,
                    allyBox.minX - FRIENDLY_FIRE_MARGIN_XZ,
                    allyBox.minY - FRIENDLY_FIRE_MARGIN_Y,
                    allyBox.minZ - FRIENDLY_FIRE_MARGIN_XZ,
                    allyBox.maxX + FRIENDLY_FIRE_MARGIN_XZ,
                    allyBox.maxY + FRIENDLY_FIRE_MARGIN_Y,
                    allyBox.maxZ + FRIENDLY_FIRE_MARGIN_XZ)) {
                return ally.getName().getString();
            }
        }
        return "";
    }

    /**
     * Checks extended friendly-fire hazards for Multishot {@code ±10°} outer bolts and Piercing
     * pass-through corridors extending {@code extraBehindBlocks} beyond {@code target}.
     */
    private static String checkSpreadAndOverpenetrationFriendlyFire(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            BallisticAim aim,
            boolean checkMultishotFan,
            double overpenetrationBlocks
    ) {
        if (level == null || companion == null || target == null || aim == null || !aim.valid()) {
            return "";
        }
        Vec3 eye = companion.getEyePosition();
        Vec3 targetPos = new Vec3(aim.predictedX(), aim.predictedY(), aim.predictedZ());

        if (checkMultishotFan) {
            double fanRange = Math.min(MAX_RANGED_DISTANCE, aim.distance() + 4.0);
            Vec3 leftDir = directionFromYawPitch(aim.yawDeg() - MULTISHOT_SPREAD_DEG, aim.pitchDeg());
            String leftBlocker = findFriendlyAlongRay(level, companion, target, eye, eye.add(leftDir.scale(fanRange)));
            if (!leftBlocker.isEmpty()) {
                return leftBlocker;
            }
            Vec3 rightDir = directionFromYawPitch(aim.yawDeg() + MULTISHOT_SPREAD_DEG, aim.pitchDeg());
            String rightBlocker = findFriendlyAlongRay(level, companion, target, eye, eye.add(rightDir.scale(fanRange)));
            if (!rightBlocker.isEmpty()) {
                return rightBlocker;
            }
        }

        if (overpenetrationBlocks > 0.0) {
            Vec3 delta = targetPos.subtract(eye);
            double len = delta.length();
            if (len > 1.0e-4) {
                Vec3 dir = delta.scale(1.0 / len);
                Vec3 behindEnd = targetPos.add(dir.scale(overpenetrationBlocks));
                String behindBlocker = findFriendlyAlongRay(level, companion, target, targetPos, behindEnd);
                if (!behindBlocker.isEmpty()) {
                    return behindBlocker;
                }
            }
        }
        return "";
    }

    private static boolean isSegmentBlockedByWall(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Vec3 from,
            Vec3 to,
            double expectedDist
    ) {
        BlockHitResult hit = level.clip(new ClipContext(
                from, to, ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, companion));
        if (hit.getType() == HitResult.Type.MISS) {
            return false;
        }
        double hitDist = hit.getLocation().distanceTo(from);
        return hitDist < Math.max(0.5, expectedDist - 0.85);
    }

    // -------------------------------------------------------------------------
    // 3. Auto Combat Selector (Pure Static + Entity Convenience)
    // -------------------------------------------------------------------------

    /**
     * Pure-Java combat mode selector implementing Wave 2 rules:
     * <ul>
     *   <li>{@code "passive"} -> {@link CombatDecision#NONE}</li>
     *   <li>{@code "melee"} -> {@link CombatDecision#MELEE}</li>
     *   <li>{@code "ranged"} -> {@link CombatDecision#RANGED} whenever weapon+ammo exist (holds fire
     *       if LOS is temporarily blocked, falls back to {@link CombatDecision#MELEE} if out of ammo)</li>
     *   <li>{@code "auto"} / {@code "defensive"} -> chooses {@link CombatDecision#RANGED} when
     *       {@code distance >= 5.5} blocks with weapon+ammo+LOS, switches cleanly to
     *       {@link CombatDecision#MELEE} when close ({@code < 4.5} blocks) or out of ammo, with
     *       hysteresis in {@code [4.5, 5.5)} to prevent weapon flicker!</li>
     * </ul>
     */
    public static CombatDecision decideCombatMode(
            String combatStyle,
            double distanceToTarget,
            boolean hasRangedWeaponWithAmmo,
            boolean hasClearLos,
            boolean currentlyUsingRanged
    ) {
        String style = normalizeCombatStylePure(combatStyle);
        if ("passive".equals(style)) {
            return CombatDecision.NONE;
        }
        if ("melee".equals(style)) {
            return CombatDecision.MELEE;
        }
        if (!Double.isFinite(distanceToTarget) || distanceToTarget < 0.0) {
            return CombatDecision.NONE;
        }
        if ("ranged".equals(style)) {
            if (!hasRangedWeaponWithAmmo) {
                return CombatDecision.MELEE;
            }
            return hasClearLos ? CombatDecision.RANGED : CombatDecision.HOLD_FIRE;
        }
        // "auto" or "defensive"
        if (!hasRangedWeaponWithAmmo) {
            return CombatDecision.MELEE;
        }
        if (distanceToTarget > MAX_RANGED_DISTANCE) {
            return CombatDecision.MELEE;
        }
        if (distanceToTarget >= RANGED_ENGAGE_MIN_DISTANCE) {
            return hasClearLos ? CombatDecision.RANGED : CombatDecision.MELEE;
        }
        if (distanceToTarget < MELEE_SWITCH_DISTANCE) {
            return CombatDecision.MELEE;
        }
        // Hysteresis zone [4.5, 5.5): remain ranged if already aiming/shooting with clear LOS.
        return (currentlyUsingRanged && hasClearLos) ? CombatDecision.RANGED : CombatDecision.MELEE;
    }

    /**
     * Pure-Java combat style normalizer (never triggers {@link OalgoCompanionEntity} static init,
     * safe in standalone JUnit tests without FML bootstrap).
     */
    public static String normalizeCombatStylePure(String raw) {
        if (raw == null || raw.isBlank()) {
            return "auto";
        }
        String low = raw.trim().toLowerCase(Locale.ROOT);
        return switch (low) {
            case "melee", "ranged", "defensive", "passive", "auto" -> low;
            default -> "auto";
        };
    }

    /**
     * Convenience selector reading {@code companion.getCombatStyle()}, inventory loadout, and
     * distance/LOS to {@code target}.
     */
    public static boolean shouldUseRanged(OalgoCompanionEntity companion, LivingEntity target) {
        if (companion == null || target == null || !(companion.level() instanceof ServerLevel level)) {
            return false;
        }
        return shouldUseRanged(level, companion, target);
    }

    public static boolean shouldUseRanged(ServerLevel level, OalgoCompanionEntity companion, LivingEntity target) {
        if (level == null || companion == null || target == null || !target.isAlive()
                || isProtectedTarget(companion, target)) {
            return false;
        }
        String style = companion.getCombatStyle();
        if (OalgoCompanionEntity.COMBAT_STYLE_PASSIVE.equals(style)
                || OalgoCompanionEntity.COMBAT_STYLE_MELEE.equals(style)) {
            return false;
        }
        double dist = companion.distanceTo(target);
        boolean isForcedRanged = OalgoCompanionEntity.COMBAT_STYLE_RANGED.equals(style);
        RangedState st = STATES.get(companion.getUUID());
        // Fast-path reject before scanning inventory or raycasting when out of auto-ranged distance band.
        if (!isForcedRanged) {
            if (dist > MAX_RANGED_DISTANCE || dist < MELEE_SWITCH_DISTANCE) {
                return false;
            }
            if (dist < RANGED_ENGAGE_MIN_DISTANCE && (st == null || !st.usingRanged)) {
                return false;
            }
        }
        RangedState state = st != null ? st : STATES.computeIfAbsent(companion.getUUID(), k -> new RangedState());
        RangedLoadout loadout = resolveCachedLoadout(level, companion, "auto", target, state);
        if (!loadout.isUsable()) {
            return false;
        }
        // Conserve short-range/fragile fallback weapons when target is outside effective range.
        double dy = target.getY() - companion.getY();
        if (!isForcedRanged && !isWithinWeaponEffectiveRange(loadout.kind(), dist, dy)) {
            return false;
        }
        boolean los = hasClearLineOfSight(level, companion, target, null);
        boolean wasRanged = state.usingRanged;
        CombatDecision dec = decideCombatMode(style, dist, true, los, wasRanged);
        return dec == CombatDecision.RANGED
                || (dec == CombatDecision.HOLD_FIRE && isForcedRanged);
    }

    // -------------------------------------------------------------------------
    // 3b. Smart Ammo Conservation & Reload Timing Policies (Pure Static)
    // -------------------------------------------------------------------------

    /**
     * Pure-Java arrow priority scorer conserving rare tipped/spectral arrows for high-value
     * targets and ALWAYS preferring plain {@code minecraft:arrow} for Infinity bows (because
     * firing tipped/spectral arrows from an Infinity bow consumes them!).
     */
    public static int scoreArrowCandidate(String arrowItemId, boolean bowHasInfinity, boolean targetIsHighValue) {
        if (arrowItemId == null || arrowItemId.isBlank()) {
            return 0;
        }
        boolean isPlainArrow = equalsAsciiIgnoreCase(arrowItemId, "minecraft:arrow")
                || equalsAsciiIgnoreCase(arrowItemId, "arrow");
        boolean isTipped = containsAsciiIgnoreCase(arrowItemId, "tipped_arrow");
        boolean isSpectral = containsAsciiIgnoreCase(arrowItemId, "spectral_arrow");
        if (bowHasInfinity) {
            if (isPlainArrow) {
                return 1000;
            }
            return isSpectral ? 40 : (isTipped ? 20 : 60);
        }
        if (targetIsHighValue) {
            if (isTipped) {
                return 120;
            }
            if (isSpectral) {
                return 90;
            }
            return isPlainArrow ? 70 : 80;
        }
        // Standard target: conserve special arrows and fire plain arrows first.
        if (isPlainArrow) {
            return 100;
        }
        if (isSpectral) {
            return 45;
        }
        return isTipped ? 25 : 65;
    }

    /**
     * Pure-Java i-frame ammo conservation guard: returns {@code true} when releasing a high-value
     * single-shot projectile now would arrive while the target is still in damage-immunity frames
     * ({@code invulnerableTime > 10}), wasting the arrow/bolt/trident/potion.
     */
    public static boolean shouldHoldShotForIframes(
            int targetInvulnerableTime,
            double flightTicks,
            boolean immediateShot,
            RangedWeaponKind kind
    ) {
        if (immediateShot || kind == null) {
            return false;
        }
        boolean conserveKind = kind == RangedWeaponKind.BOW
                || kind == RangedWeaponKind.CROSSBOW
                || kind == RangedWeaponKind.TRIDENT
                || kind == RangedWeaponKind.SPLASH_POTION;
        if (!conserveKind) {
            return false;
        }
        int remainingIframes = targetInvulnerableTime - IFRAME_DAMAGE_THRESHOLD;
        if (remainingIframes <= 1) {
            return false;
        }
        double safeFlight = Double.isFinite(flightTicks) ? Math.max(0.0, flightTicks) : 0.0;
        return remainingIframes > Math.ceil(safeFlight) + 1.0;
    }

    /**
     * Pure-Java trident conservation guard: prevents permanently throwing away a non-Loyalty
     * trident at a grounded nearby mob unless the caller explicitly requested {@code "trident"}.
     */
    public static boolean shouldConserveTrident(
            boolean hasLoyalty,
            boolean explicitTridentPreference,
            double distanceToTarget,
            boolean targetAirborne
    ) {
        if (hasLoyalty || explicitTridentPreference) {
            return false;
        }
        return !targetAirborne && Double.isFinite(distanceToTarget) && distanceToTarget < 12.0;
    }

    /**
     * Pure-Java smart tactical reload timing policy:
     * <ul>
     *   <li>Always reloads when completely empty ({@code ammoInMag == 0 && !bulletInBarrel}) with reserve ammo.</li>
     *   <li>Opportunistically reloads behind cover / LOS-blocked pauses when mag is {@code <= 30%}.</li>
     *   <li>Opportunistically tops off during idle post-combat lulls when mag is {@code < 60%}.</li>
     *   <li>Never interrupts an active clear-LOS duel to reload early when rounds remain (especially vs low-HP targets).</li>
     * </ul>
     */
    public static boolean shouldTriggerTacticalReload(
            int ammoInMag,
            int maxAmmo,
            boolean bulletInBarrel,
            int reserveAmmo,
            boolean losBlockedOrCover,
            boolean combatIdle,
            boolean targetLowHp
    ) {
        if (reserveAmmo <= 0) {
            return false;
        }
        if (ammoInMag <= 0 && !bulletInBarrel) {
            return true;
        }
        if (maxAmmo <= 1 || ammoInMag >= maxAmmo) {
            return false;
        }
        if (combatIdle) {
            int idleThreshold = Math.max(1, (int) Math.ceil(maxAmmo * TACTICAL_RELOAD_IDLE_RATIO));
            return ammoInMag < idleThreshold;
        }
        if (losBlockedOrCover && !targetLowHp) {
            int coverThreshold = Math.max(1, (int) Math.floor(maxAmmo * TACTICAL_RELOAD_COVER_RATIO));
            return ammoInMag <= coverThreshold;
        }
        return false;
    }

    /**
     * Pure-Java weapon effective range guard preventing futile ammo waste (e.g. throwing splash
     * potions at 25m where projectile speed 0.85 cannot physically reach).
     */
    public static boolean isWithinWeaponEffectiveRange(
            RangedWeaponKind kind,
            double distance,
            double heightDelta
    ) {
        if (kind == null || kind == RangedWeaponKind.NONE || !Double.isFinite(distance) || distance < 0.0) {
            return false;
        }
        double effectiveDist = distance + (Double.isFinite(heightDelta) && heightDelta > 0.0 ? heightDelta * 0.65 : 0.0);
        return switch (kind) {
            case SPLASH_POTION -> effectiveDist <= SPLASH_POTION_MAX_EFFECTIVE_RANGE;
            case SNOWBALL, EGG -> effectiveDist <= THROWABLE_MAX_EFFECTIVE_RANGE;
            case TRIDENT -> effectiveDist <= TRIDENT_MAX_EFFECTIVE_RANGE;
            default -> distance <= MAX_RANGED_DISTANCE;
        };
    }

    /**
     * Pure-Java durability conservation score penalty discouraging snapping a 1-3 durability
     * enchanted bow/crossbow/trident when a healthy backup exists.
     */
    public static double durabilityScorePenalty(int damageValue, int maxDamage) {
        if (maxDamage <= 0) {
            return 0.0;
        }
        int remaining = maxDamage - damageValue;
        if (remaining <= 1) {
            return 35.0;
        }
        if (remaining <= 5) {
            return 18.0;
        }
        double ratio = (double) remaining / maxDamage;
        return ratio < 0.15 ? 8.0 : 0.0;
    }

    // -------------------------------------------------------------------------
    // 4. Ranged Weapon & Ammo Inventory Scanner
    // -------------------------------------------------------------------------

    public static RangedLoadout inspectRangedLoadout(OalgoCompanionEntity companion) {
        return inspectRangedLoadout(companion, "auto");
    }

    /**
     * Scans {@code companion}'s inventory for the best usable ranged weapon + ammo matching
     * {@code preferredWeapon} ({@code "auto"}, {@code "tacz"}/{@code "gun"}, {@code "crossbow"},
     * {@code "bow"}, {@code "trident"}, {@code "potion"}, {@code "snowball"}, {@code "egg"}).
     */
    public static RangedLoadout inspectRangedLoadout(OalgoCompanionEntity companion, String preferredWeapon) {
        return inspectRangedLoadoutInternal(companion, preferredWeapon, null, null);
    }

    private static RangedLoadout resolveCachedLoadout(
            ServerLevel level,
            OalgoCompanionEntity companion,
            String preferredWeapon,
            LivingEntity target,
            RangedState state
    ) {
        String pref = normalizeWeaponPref(preferredWeapon);
        boolean highValue = isHighValueTarget(target);
        long nowTick = level != null ? level.getGameTime() : companion.tickCount;
        CompanionInventory inv = companion.getInventory();
        int selectedHotbar = inv.getSelectedHotbar();
        ItemStack mainHand = inv.getMainHand();
        Item mainItem = mainHand.isEmpty() ? null : mainHand.getItem();
        int mainCount = mainHand.getCount();

        if (state != null
                && nowTick - state.loadoutCacheTick <= LOADOUT_CACHE_TTL_TICKS
                && nowTick >= state.loadoutCacheTick
                && pref.equals(state.loadoutCachePref)
                && highValue == state.loadoutCacheHighValue
                && selectedHotbar == state.loadoutCacheSelectedHotbar
                && mainItem == state.loadoutCacheMainItem
                && mainCount == state.loadoutCacheMainCount
                && isCachedLoadoutStillValid(inv, state.cachedLoadout, state.cachedTaczInfo)) {
            return state.cachedLoadout;
        }

        RangedLoadout fresh = inspectRangedLoadoutInternal(companion, pref, null, target, state);
        if (state != null) {
            state.loadoutCacheTick = nowTick;
            state.loadoutCachePref = pref;
            state.loadoutCacheHighValue = highValue;
            state.loadoutCacheSelectedHotbar = selectedHotbar;
            state.loadoutCacheMainItem = mainItem;
            state.loadoutCacheMainCount = mainCount;
            state.cachedLoadout = fresh;
            if (fresh.kind() != RangedWeaponKind.TACZ_GUN) {
                state.cachedTaczInfo = null;
            }
        }
        return fresh;
    }

    private static boolean isCachedLoadoutStillValid(
            CompanionInventory inv,
            RangedLoadout loadout,
            TaczCompanionBridge.TaczGunInfo cachedTacz
    ) {
        if (loadout == null) {
            return false;
        }
        if (!loadout.isUsable()) {
            return true;
        }
        int wSlot = loadout.weaponSlot();
        if (wSlot < 0 || wSlot >= CompanionInventory.MAIN_SIZE) {
            return false;
        }
        ItemStack weaponStack = inv.getItem(wSlot);
        if (weaponStack.isEmpty()) {
            return false;
        }
        return switch (loadout.kind()) {
            case TACZ_GUN -> cachedTacz != null && cachedTacz.valid() && TaczCompanionBridge.isTaczGun(weaponStack);
            case CROSSBOW -> weaponStack.getItem() instanceof CrossbowItem
                    && (CrossbowItem.isCharged(weaponStack) || isValidArrowSlot(inv, loadout.ammoSlot()));
            case BOW -> weaponStack.getItem() instanceof BowItem
                    && (loadout.infiniteAmmo() || isValidArrowSlot(inv, loadout.ammoSlot()));
            case TRIDENT -> weaponStack.getItem() instanceof TridentItem;
            case SPLASH_POTION -> weaponStack.getItem() instanceof SplashPotionItem;
            case SNOWBALL -> weaponStack.getItem() instanceof SnowballItem;
            case EGG -> weaponStack.getItem() instanceof EggItem;
            default -> false;
        };
    }

    private static boolean isValidArrowSlot(CompanionInventory inv, int ammoSlot) {
        if (ammoSlot == -2) {
            ItemStack off = inv.getOffHand();
            return !off.isEmpty() && off.getItem() instanceof ArrowItem;
        }
        if (ammoSlot >= 0 && ammoSlot < CompanionInventory.MAIN_SIZE) {
            ItemStack st = inv.getItem(ammoSlot);
            return !st.isEmpty() && st.getItem() instanceof ArrowItem;
        }
        return false;
    }

    private static boolean isHighValueTarget(LivingEntity target) {
        if (target == null) {
            return false;
        }
        return target.getMaxHealth() >= 40.0F || target.getArmorValue() >= 10;
    }

    private static RangedLoadout inspectRangedLoadoutInternal(
            OalgoCompanionEntity companion,
            String preferredWeapon,
            TaczCompanionBridge.TaczGunInfo[] taczInfoOut,
            LivingEntity target
    ) {
        return inspectRangedLoadoutInternal(companion, preferredWeapon, taczInfoOut, target, null);
    }

    private static RangedLoadout inspectRangedLoadoutInternal(
            OalgoCompanionEntity companion,
            String preferredWeapon,
            TaczCompanionBridge.TaczGunInfo[] taczInfoOut,
            LivingEntity target,
            RangedState stateOut
    ) {
        if (companion == null) {
            return RangedLoadout.NONE;
        }
        String pref = normalizeWeaponPref(preferredWeapon);
        CompanionInventory inv = companion.getInventory();
        boolean highValue = isHighValueTarget(target);

        // 1. TaCZ Firearms (single-pass findBestTaczGun avoids redundant 37-slot ammo scans)
        if ("auto".equals(pref) || "tacz".equals(pref)) {
            TaczCompanionBridge.TaczGunSlot bestTacz = TaczCompanionBridge.findBestTaczGun(companion);
            if (bestTacz.found()) {
                TaczCompanionBridge.TaczGunInfo info = bestTacz.info();
                if (info.canFireOrReload()) {
                    if (taczInfoOut != null && taczInfoOut.length > 0) {
                        taczInfoOut[0] = info;
                    }
                    if (stateOut != null) {
                        stateOut.cachedTaczInfo = info;
                    }
                    ItemStack gunStack = inv.getItem(bestTacz.slot());
                    int totalAmmo = info.ammoInMag() + (info.bulletInBarrel() ? 1 : 0) + info.inventoryAmmo();
                    return new RangedLoadout(RangedWeaponKind.TACZ_GUN, bestTacz.slot(), -1, false, totalAmmo,
                            info.gunId().isEmpty() ? itemIdOf(gunStack) : info.gunId(),
                            "TaCZ " + info.gunType() + " (mag=" + info.ammoInMag() + ", reserve=" + info.inventoryAmmo() + ")");
                }
            }
            if ("tacz".equals(pref)) {
                return RangedLoadout.NONE;
            }
        }

        // 2. Crossbow (charged OR arrows available)
        if ("auto".equals(pref) || "crossbow".equals(pref)) {
            RangedLoadout cb = findCrossbowLoadout(inv, highValue);
            if (cb.isUsable()) {
                return cb;
            }
            if ("crossbow".equals(pref)) {
                return RangedLoadout.NONE;
            }
        }

        // 3. Bow (arrows available OR Infinity enchantment)
        if ("auto".equals(pref) || "bow".equals(pref)) {
            RangedLoadout bow = findBowLoadout(inv, highValue);
            if (bow.isUsable()) {
                return bow;
            }
            if ("bow".equals(pref)) {
                return RangedLoadout.NONE;
            }
        }

        // 4. Trident (prefers Loyalty; conserves non-Loyalty tridents against nearby grounded mobs in auto mode)
        if ("auto".equals(pref) || "trident".equals(pref)) {
            boolean explicitTrident = "trident".equals(pref);
            RangedLoadout trident = findTridentLoadout(inv, explicitTrident, companion, target);
            if (trident.isUsable()) {
                return trident;
            }
            if (explicitTrident) {
                return RangedLoadout.NONE;
            }
        }

        // 5. Harmful Splash Potion fallback (skips Harming/Poison against undead targets!)
        if ("auto".equals(pref) || "potion".equals(pref)) {
            RangedLoadout pot = findHarmfulSplashPotionLoadout(inv, target);
            if (pot.isUsable()) {
                return pot;
            }
            if ("potion".equals(pref)) {
                return RangedLoadout.NONE;
            }
        }

        // 6. Snowball / Egg fallback
        if ("auto".equals(pref) || "snowball".equals(pref)) {
            RangedLoadout sb = findSimpleThrowableLoadout(inv, RangedWeaponKind.SNOWBALL);
            if (sb.isUsable()) {
                return sb;
            }
            if ("snowball".equals(pref)) {
                return RangedLoadout.NONE;
            }
        }
        if ("auto".equals(pref) || "egg".equals(pref)) {
            RangedLoadout egg = findSimpleThrowableLoadout(inv, RangedWeaponKind.EGG);
            if (egg.isUsable()) {
                return egg;
            }
        }

        return RangedLoadout.NONE;
    }

    public static boolean hasRangedWeaponWithAmmo(OalgoCompanionEntity companion, String preferredWeapon) {
        return inspectRangedLoadout(companion, preferredWeapon).isUsable();
    }

    /**
     * Selects and equips the best usable ranged weapon into {@code companion}'s active mainhand slot.
     */
    public static RangedLoadout equipBestRangedWeapon(OalgoCompanionEntity companion, String preferredWeapon) {
        return equipBestRangedWeaponInternal(companion, preferredWeapon, null, null);
    }

    private static RangedLoadout equipBestRangedWeaponInternal(
            OalgoCompanionEntity companion,
            String preferredWeapon,
            TaczCompanionBridge.TaczGunInfo[] taczInfoOut,
            LivingEntity target
    ) {
        RangedLoadout loadout = inspectRangedLoadoutInternal(companion, preferredWeapon, taczInfoOut, target, null);
        if (!loadout.isUsable()) {
            return loadout;
        }
        int hotbarSlot = bringSlotToMainHand(companion, loadout.weaponSlot());
        if (hotbarSlot == loadout.weaponSlot()) {
            return loadout;
        }
        return new RangedLoadout(
                loadout.kind(), hotbarSlot, loadout.ammoSlot(),
                loadout.infiniteAmmo(), loadout.ammoCount(), loadout.weaponId(), loadout.detail()
        );
    }

    private static RangedLoadout equipCachedRangedWeapon(
            ServerLevel level,
            OalgoCompanionEntity companion,
            String preferredWeapon,
            LivingEntity target,
            RangedState state
    ) {
        RangedLoadout loadout = resolveCachedLoadout(level, companion, preferredWeapon, target, state);
        if (!loadout.isUsable()) {
            return loadout;
        }
        int hotbarSlot = bringSlotToMainHand(companion, loadout.weaponSlot());
        if (hotbarSlot == loadout.weaponSlot()) {
            return loadout;
        }
        RangedLoadout updated = new RangedLoadout(
                loadout.kind(), hotbarSlot, loadout.ammoSlot(),
                loadout.infiniteAmmo(), loadout.ammoCount(), loadout.weaponId(), loadout.detail()
        );
        if (state != null) {
            CompanionInventory inv = companion.getInventory();
            ItemStack main = inv.getMainHand();
            state.cachedLoadout = updated;
            state.loadoutCacheSelectedHotbar = hotbarSlot;
            state.loadoutCacheMainItem = main.isEmpty() ? null : main.getItem();
            state.loadoutCacheMainCount = main.getCount();
        }
        return updated;
    }

    /**
     * Reads an enchantment level from {@link DataComponents#ENCHANTMENTS} by case-insensitive key
     * suffix (e.g. {@code "power"}, {@code "flame"}, {@code "punch"}, {@code "infinity"},
     * {@code "piercing"}, {@code "multishot"}, {@code "quick_charge"}, {@code "loyalty"}).
     * Zero-allocation ASCII matching avoids per-tick String/Locale churn.
     */
    public static int getEnchantmentLevel(ItemStack stack, String enchantmentToken) {
        if (stack == null || stack.isEmpty() || enchantmentToken == null) {
            return 0;
        }
        int tokStart = 0;
        int tokEnd = enchantmentToken.length();
        while (tokStart < tokEnd && enchantmentToken.charAt(tokStart) <= ' ') {
            tokStart++;
        }
        while (tokEnd > tokStart && enchantmentToken.charAt(tokEnd - 1) <= ' ') {
            tokEnd--;
        }
        if (tokStart >= tokEnd) {
            return 0;
        }
        ItemEnchantments ench = stack.get(DataComponents.ENCHANTMENTS);
        if (ench == null || ench.isEmpty()) {
            return 0;
        }
        int tokLen = tokEnd - tokStart;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            String key = entry.getKey().getRegisteredName();
            if (matchesRegisteredSuffixAscii(key, enchantmentToken, tokStart, tokLen)) {
                return entry.getIntValue();
            }
        }
        return 0;
    }

    private static boolean matchesRegisteredSuffixAscii(String key, String token, int tokStart, int tokLen) {
        if (key == null) {
            return false;
        }
        int keyLen = key.length();
        if (keyLen < tokLen) {
            return false;
        }
        if (keyLen > tokLen && key.charAt(keyLen - tokLen - 1) != ':') {
            return false;
        }
        int keyOff = keyLen - tokLen;
        for (int i = 0; i < tokLen; i++) {
            char a = key.charAt(keyOff + i);
            char b = token.charAt(tokStart + i);
            if (a != b && toLowerAscii(a) != toLowerAscii(b)) {
                return false;
            }
        }
        return true;
    }

    private static char toLowerAscii(char c) {
        return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
    }

    private static boolean equalsAsciiIgnoreCase(String a, String b) {
        if (a == null || b == null || a.length() != b.length()) {
            return false;
        }
        for (int i = 0, n = a.length(); i < n; i++) {
            char ca = a.charAt(i);
            char cb = b.charAt(i);
            if (ca != cb && toLowerAscii(ca) != toLowerAscii(cb)) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsAsciiIgnoreCase(String haystack, String needle) {
        if (haystack == null || needle == null) {
            return false;
        }
        int nLen = needle.length();
        int max = haystack.length() - nLen;
        if (nLen == 0) {
            return true;
        }
        for (int i = 0; i <= max; i++) {
            boolean match = true;
            for (int j = 0; j < nLen; j++) {
                char ca = haystack.charAt(i + j);
                char cb = needle.charAt(j);
                if (ca != cb && toLowerAscii(ca) != toLowerAscii(cb)) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 5. Multi-Tick Ranged Combat Execution & Single-Shot RPC Entry Points
    // -------------------------------------------------------------------------

    public static RangedStepResult executeRangedStep(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target
    ) {
        return executeRangedStep(level, companion, target, "auto");
    }

    /**
     * Executes one server tick of ranged combat against {@code target}, handling weapon selection,
     * ballistic aiming, line-of-sight &amp; friendly-fire verification, draw/load/reload phases,
     * real projectile/TaCZ firing, animation syncing, and safe kiting/repositioning.
     */
    public static RangedStepResult executeRangedStep(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            String preferredWeapon
    ) {
        if (level == null || companion == null || target == null || !companion.isAlive() || !target.isAlive()) {
            return new RangedStepResult(false, StepStatus.FAILED, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "Missing live companion, server level, or target");
        }
        if (isProtectedTarget(companion, target)) {
            return new RangedStepResult(false, StepStatus.PROTECTED_TARGET, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "Refused to shoot protected target " + target.getName().getString());
        }
        if (OalgoCompanionEntity.COMBAT_STYLE_PASSIVE.equals(companion.getCombatStyle())) {
            return new RangedStepResult(false, StepStatus.PASSIVE_MODE, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "Combat style is passive");
        }
        // Lower any raised shield from melee blocking before switching into ranged combat.
        if (companion.isUsingItem()) {
            companion.stopUsingItem();
        }

        RangedState state = STATES.computeIfAbsent(companion.getUUID(), k -> new RangedState());
        long nowTick = level.getGameTime();
        if (state.cooldownTicks > 0) {
            state.cooldownTicks--;
        }
        if (state.phase != ActionPhase.IDLE && nowTick - state.lastStepTick > PHASE_STALE_TICKS) {
            state.phase = ActionPhase.IDLE;
            state.phaseTicks = 0;
        }
        state.lastStepTick = nowTick;

        RangedLoadout loadout = equipCachedRangedWeapon(level, companion, preferredWeapon, target, state);
        if (!loadout.isUsable()) {
            state.usingRanged = false;
            state.phase = ActionPhase.IDLE;
            state.phaseWeaponKind = RangedWeaponKind.NONE;
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "No ranged weapon with ammo available");
        }
        if (state.phase != ActionPhase.IDLE && state.phaseWeaponKind != loadout.kind()) {
            state.phase = ActionPhase.IDLE;
            state.phaseTicks = 0;
        }
        state.phaseWeaponKind = loadout.kind();

        double dist = companion.distanceTo(target);
        double heightDelta = target.getY() - companion.getY();
        if (dist > MAX_RANGED_DISTANCE || !isWithinWeaponEffectiveRange(loadout.kind(), dist, heightDelta)) {
            CompanionPathNavigator.moveToEntity(companion, target, 1.25);
            return new RangedStepResult(false, StepStatus.OUT_OF_RANGE, loadout.kind(), loadout.weaponId(), "",
                    0, loadout.ammoCount(), null, "Target beyond ranged effective distance");
        }

        // Reuse the already-inspected TaCZ GunInfo (zero redundant reflection/slot scans this tick!).
        double speed = loadout.kind().defaultSpeed();
        double gravity = loadout.kind().defaultGravity();
        double drag = resolveEffectiveDrag(companion, loadout.kind(), speed);
        TaczCompanionBridge.TaczGunInfo taczInfo = loadout.kind() == RangedWeaponKind.TACZ_GUN
                ? state.cachedTaczInfo : null;
        if (loadout.kind() == RangedWeaponKind.TACZ_GUN && taczInfo != null && taczInfo.valid()) {
            speed = taczInfo.bulletSpeedBlocksPerTick();
            gravity = taczInfo.bulletGravityPerTickSq();
            drag = resolveEffectiveDrag(companion, loadout.kind(), speed);
        }

        BallisticAim aim = computeBallisticAimInternal(companion, target, loadout.kind(), speed, gravity, state);
        if (!aim.valid()) {
            return new RangedStepResult(false, StepStatus.FAILED, loadout.kind(), loadout.weaponId(), "",
                    0, loadout.ammoCount(), aim, "Ballistic aim solution invalid");
        }

        applyCompanionLook(companion, aim, target);
        LineOfSightResult los = checkLineOfSight(level, companion, target, aim, speed, gravity, drag);
        if (!los.clear()) {
            // Opportunistic tactical reload while behind cover or waiting for a friendly to clear the lane!
            if (loadout.kind() == RangedWeaponKind.TACZ_GUN && taczInfo != null && taczInfo.valid()
                    && !taczInfo.reloading() && !taczInfo.bolting()
                    && shouldTriggerTacticalReload(taczInfo.ammoInMag(), taczInfo.maxAmmo(),
                            taczInfo.bulletInBarrel(), taczInfo.inventoryAmmo(), true, false,
                            target.getHealth() <= 6.0F)) {
                if (TaczCompanionBridge.triggerReload(companion, level)) {
                    state.invalidateLoadoutCache();
                    state.needsTacticalReload = false;
                    syncRangedAnimation(companion, state, TaczCompanionBridge.reloadAnimation(),
                            1.0F, 0.16F, true, aim);
                }
            }
            // Safe tactical sidestep to clear wall or friendly firing lane without stepping into hazards.
            trySafeSidestep(level, companion, target, state);
            if (los.blockedByFriendly()) {
                return new RangedStepResult(false, StepStatus.HOLD_FIRE_FRIENDLY, loadout.kind(), loadout.weaponId(),
                        "", 0, loadout.ammoCount(), aim,
                        "Held fire: " + los.blockerName() + " in line of fire");
            }
            return new RangedStepResult(false, StepStatus.BLOCKED_BY_WALL, loadout.kind(), loadout.weaponId(),
                    "", 0, loadout.ammoCount(), aim,
                    "Line of sight obstructed by " + los.blockerName());
        }

        // Gentle tactical kiting when strictly in ranged style and target closes too near.
        if (OalgoCompanionEntity.COMBAT_STYLE_RANGED.equals(companion.getCombatStyle()) && dist < RANGED_KITE_DISTANCE) {
            trySafeKiteBack(level, companion, target, state);
        } else {
            CompanionPathNavigator.stop(companion);
        }

        state.usingRanged = true;
        CompanionAutoEmoteController.notifyCombatAction(companion);

        return switch (loadout.kind()) {
            case TACZ_GUN -> stepTaczFirearm(level, companion, target, loadout, aim, state, false, taczInfo);
            case BOW -> stepBow(level, companion, target, loadout, aim, state, false);
            case CROSSBOW -> stepCrossbow(level, companion, target, loadout, aim, state, false);
            case TRIDENT -> stepTrident(level, companion, target, loadout, aim, state, false);
            case SPLASH_POTION -> stepSplashPotion(level, companion, target, loadout, aim, state, false);
            case SNOWBALL, EGG -> stepSimpleThrowable(level, companion, loadout, aim, state, false);
            default -> new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "",
                    0, 0, aim, "No ranged weapon available");
        };
    }

    /**
     * Performs an immediate single ranged shot against {@code target} (ideal for the
     * {@code companion.shoot} RPC!). Enforces the exact same ballistic aiming, block raycast, and
     * strict friendly-fire guard as {@link #executeRangedStep}, then spawns the real server
     * projectile or TaCZ bullet right away and syncs the matching combat animation.
     */
    public static RangedStepResult fireSingleShot(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            String preferredWeapon
    ) {
        if (level == null || companion == null || target == null || !companion.isAlive() || !target.isAlive()) {
            return new RangedStepResult(false, StepStatus.FAILED, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "Missing live companion, server level, or target");
        }
        if (isProtectedTarget(companion, target)) {
            return new RangedStepResult(false, StepStatus.PROTECTED_TARGET, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "Refused to shoot protected target " + target.getName().getString());
        }
        if (OalgoCompanionEntity.COMBAT_STYLE_PASSIVE.equals(companion.getCombatStyle())) {
            return new RangedStepResult(false, StepStatus.PASSIVE_MODE, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "Combat style is passive");
        }
        // Lower any raised shield from melee blocking before taking a ranged shot.
        if (companion.isUsingItem()) {
            companion.stopUsingItem();
        }

        RangedState state = STATES.computeIfAbsent(companion.getUUID(), k -> new RangedState());
        state.invalidateLoadoutCache();
        RangedLoadout loadout = equipCachedRangedWeapon(level, companion, preferredWeapon, target, state);
        if (!loadout.isUsable()) {
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "No ranged weapon with ammo available");
        }

        double speed = loadout.kind().defaultSpeed();
        double gravity = loadout.kind().defaultGravity();
        double drag = resolveEffectiveDrag(companion, loadout.kind(), speed);
        TaczCompanionBridge.TaczGunInfo taczInfo = loadout.kind() == RangedWeaponKind.TACZ_GUN
                ? state.cachedTaczInfo : null;
        if (loadout.kind() == RangedWeaponKind.TACZ_GUN && taczInfo != null && taczInfo.valid()) {
            speed = taczInfo.bulletSpeedBlocksPerTick();
            gravity = taczInfo.bulletGravityPerTickSq();
            drag = resolveEffectiveDrag(companion, loadout.kind(), speed);
        }

        BallisticAim aim = computeBallisticAimInternal(companion, target, loadout.kind(), speed, gravity, state);
        if (!aim.valid()) {
            return new RangedStepResult(false, StepStatus.FAILED, loadout.kind(), loadout.weaponId(), "",
                    0, loadout.ammoCount(), aim, "Ballistic aim solution invalid");
        }

        applyCompanionLook(companion, aim, target);
        LineOfSightResult los = checkLineOfSight(level, companion, target, aim, speed, gravity, drag);
        if (!los.clear()) {
            if (los.blockedByFriendly()) {
                return new RangedStepResult(false, StepStatus.HOLD_FIRE_FRIENDLY, loadout.kind(), loadout.weaponId(),
                        "", 0, loadout.ammoCount(), aim,
                        "Held fire: " + los.blockerName() + " in line of fire");
            }
            return new RangedStepResult(false, StepStatus.BLOCKED_BY_WALL, loadout.kind(), loadout.weaponId(),
                    "", 0, loadout.ammoCount(), aim,
                    "Line of sight obstructed by " + los.blockerName());
        }

        state.usingRanged = true;
        CompanionAutoEmoteController.notifyCombatAction(companion);

        return switch (loadout.kind()) {
            case TACZ_GUN -> stepTaczFirearm(level, companion, target, loadout, aim, state, true, taczInfo);
            case BOW -> stepBow(level, companion, target, loadout, aim, state, true);
            case CROSSBOW -> stepCrossbow(level, companion, target, loadout, aim, state, true);
            case TRIDENT -> stepTrident(level, companion, target, loadout, aim, state, true);
            case SPLASH_POTION -> stepSplashPotion(level, companion, target, loadout, aim, state, true);
            case SNOWBALL, EGG -> stepSimpleThrowable(level, companion, loadout, aim, state, true);
            default -> new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "",
                    0, 0, aim, "No ranged weapon available");
        };
    }

    /**
     * Lightweight tick hook advancing any in-progress TaCZ reload/bolt cycle when idle between shots,
     * and opportunistically topping off partially depleted TaCZ magazines during combat lulls
     * (zero allocations when no reload is pending).
     */
    public static void tickIdleReloads(ServerLevel level, OalgoCompanionEntity companion) {
        if (level == null || companion == null) {
            return;
        }
        TaczCompanionBridge.tickActiveGunState(companion, level);
        RangedState state = STATES.get(companion.getUUID());
        if (state == null || !state.needsTacticalReload) {
            return;
        }
        long nowTick = level.getGameTime();
        if (nowTick - state.lastFireTick < IDLE_TACTICAL_RELOAD_DELAY_TICKS) {
            return;
        }
        state.needsTacticalReload = false;
        ItemStack held = companion.getInventory().getMainHand();
        if (held.isEmpty() || !TaczCompanionBridge.isTaczGun(held)) {
            return;
        }
        TaczCompanionBridge.TaczGunInfo info = TaczCompanionBridge.inspectGun(companion, held);
        if (info.valid() && !info.reloading() && !info.bolting()
                && shouldTriggerTacticalReload(info.ammoInMag(), info.maxAmmo(),
                        info.bulletInBarrel(), info.inventoryAmmo(), false, true, false)) {
            if (TaczCompanionBridge.triggerReload(companion, level)) {
                state.invalidateLoadoutCache();
                syncRangedAnimation(companion, state, TaczCompanionBridge.reloadAnimation(),
                        1.0F, 0.16F, true, null);
            }
        }
    }

    /**
     * Resets ranged combat state, lowers TaCZ ADS, and smoothly fades active looping ranged
     * animations without stomping manual social animations or victory salutes.
     */
    public static void resetCombatState(OalgoCompanionEntity companion) {
        if (companion == null) {
            return;
        }
        RangedState st = STATES.remove(companion.getUUID());
        if (companion.level() instanceof ServerLevel level) {
            TaczCompanionBridge.stopAiming(companion, level);
            if (st != null && st.needsTacticalReload) {
                ItemStack held = companion.getInventory().getMainHand();
                if (!held.isEmpty() && TaczCompanionBridge.isTaczGun(held)) {
                    TaczCompanionBridge.TaczGunInfo info = TaczCompanionBridge.inspectGun(companion, held);
                    if (info.valid() && !info.reloading() && !info.bolting()
                            && shouldTriggerTacticalReload(info.ammoInMag(), info.maxAmmo(),
                                    info.bulletInBarrel(), info.inventoryAmmo(), false, true, false)) {
                        TaczCompanionBridge.triggerReload(companion, level);
                    }
                }
            }
        }
        if (st != null && !st.lastSyncedAnim.isEmpty()) {
            String curJson = companion.getAnimationJson();
            if (curJson != null && curJson.contains("\"" + st.lastSyncedAnim + "\"")) {
                CompanionAnimationController.stopAnimation(companion, 0.25F);
            }
        }
    }

    public static void clearState(UUID companionId) {
        if (companionId != null) {
            STATES.remove(companionId);
            TaczCompanionBridge.clearState(companionId);
        }
    }

    public static void clearAllStates() {
        STATES.clear();
        TaczCompanionBridge.clearAllStates();
    }

    // -------------------------------------------------------------------------
    // Per-Weapon Firing Implementations
    // -------------------------------------------------------------------------

    private static RangedStepResult stepTaczFirearm(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot,
            TaczCompanionBridge.TaczGunInfo preInspectedInfo
    ) {
        // Guard explosive rounds (RPG / ExplosionData) and high-pierce bullets against friendly fire!
        if (preInspectedInfo != null && preInspectedInfo.valid()) {
            if (preInspectedInfo.isExplosiveOrRpg()) {
                double blastClear = preInspectedInfo.safeExplosionClearance();
                Vec3 impact = new Vec3(aim.predictedX(), aim.predictedY(), aim.predictedZ());
                String blastBlocker = findProtectedEntityInRadius(level, companion, target, target.position(), blastClear, true);
                if (blastBlocker.isEmpty()) {
                    blastBlocker = findProtectedEntityInRadius(level, companion, target, impact, blastClear, true);
                }
                if (!blastBlocker.isEmpty()) {
                    return new RangedStepResult(false, StepStatus.HOLD_FIRE_FRIENDLY, RangedWeaponKind.TACZ_GUN,
                            preInspectedInfo.gunId(), "", 0, loadout.ammoCount(), aim,
                            "Held explosive fire: " + blastBlocker + " within "
                                    + String.format(Locale.ROOT, "%.1fm", blastClear) + " blast radius");
                }
            }
            if (preInspectedInfo.bulletPierce() > 1) {
                String behindBlocker = checkSpreadAndOverpenetrationFriendlyFire(
                        level, companion, target, aim, false, PIERCING_OVERPENETRATION_BLOCKS);
                if (!behindBlocker.isEmpty()) {
                    return new RangedStepResult(false, StepStatus.HOLD_FIRE_FRIENDLY, RangedWeaponKind.TACZ_GUN,
                            preInspectedInfo.gunId(), "", 0, loadout.ammoCount(), aim,
                            "Held piercing shot: " + behindBlocker + " behind target");
                }
            }
        }

        TaczCompanionBridge.FireOutcome outcome = TaczCompanionBridge.aimReloadAndFire(
                companion, level, aim.yawDeg(), aim.pitchDeg(), true, immediateShot, preInspectedInfo);
        if (!outcome.animationId().isEmpty()) {
            boolean isLoop = !outcome.fired();
            float blend = outcome.fired() ? 0.08F : 0.16F;
            syncRangedAnimation(companion, state, outcome.animationId(), 1.0F, blend, isLoop, aim);
        }
        if (outcome.fired()) {
            state.lastFireTick = level.getGameTime();
            state.invalidateLoadoutCache();
            if (preInspectedInfo != null && preInspectedInfo.valid()
                    && preInspectedInfo.maxAmmo() > 1
                    && preInspectedInfo.inventoryAmmo() > 0) {
                int remainingAfter = Math.max(0, outcome.ammoRemaining());
                state.needsTacticalReload = remainingAfter < Math.max(1,
                        (int) Math.ceil(preInspectedInfo.maxAmmo() * TACTICAL_RELOAD_IDLE_RATIO));
            }
        } else if (outcome.status() == TaczCompanionBridge.FireStatus.RELOAD_STARTED
                || outcome.status() == TaczCompanionBridge.FireStatus.RELOADING) {
            state.needsTacticalReload = false;
            state.invalidateLoadoutCache();
        } else if (outcome.outOfAmmoOrUnavailable()) {
            state.invalidateLoadoutCache();
        }
        return switch (outcome.status()) {
            case FIRED -> new RangedStepResult(true, StepStatus.FIRED, RangedWeaponKind.TACZ_GUN,
                    outcome.gunId(), outcome.animationId(), 1, outcome.ammoRemaining(), aim, outcome.message());
            case RELOAD_STARTED, RELOADING -> new RangedStepResult(true, StepStatus.RELOADING,
                    RangedWeaponKind.TACZ_GUN, outcome.gunId(), outcome.animationId(), 0,
                    outcome.ammoRemaining(), aim, outcome.message());
            case DRAWING -> new RangedStepResult(true, StepStatus.DRAWING, RangedWeaponKind.TACZ_GUN,
                    outcome.gunId(), outcome.animationId(), 0, outcome.ammoRemaining(), aim, outcome.message());
            case BOLTING -> new RangedStepResult(true, StepStatus.BOLTING, RangedWeaponKind.TACZ_GUN,
                    outcome.gunId(), outcome.animationId(), 0, outcome.ammoRemaining(), aim, outcome.message());
            case COOLDOWN -> new RangedStepResult(true, StepStatus.COOLDOWN, RangedWeaponKind.TACZ_GUN,
                    outcome.gunId(), outcome.animationId(), 0, outcome.ammoRemaining(), aim, outcome.message());
            case OUT_OF_AMMO, NOT_LOADED, NOT_A_GUN, OVERHEATED -> new RangedStepResult(false,
                    StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.TACZ_GUN, outcome.gunId(), "",
                    0, 0, aim, outcome.message());
            default -> new RangedStepResult(false, StepStatus.FAILED, RangedWeaponKind.TACZ_GUN,
                    outcome.gunId(), "", 0, outcome.ammoRemaining(), aim, outcome.message());
        };
    }

    private static RangedStepResult stepBow(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        ItemStack bowStack = companion.getInventory().getMainHand();
        if (bowStack.isEmpty() || !(bowStack.getItem() instanceof BowItem)) {
            state.invalidateLoadoutCache();
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.BOW,
                    loadout.weaponId(), "", 0, 0, aim, "Bow no longer equipped");
        }

        if (!immediateShot) {
            if (state.cooldownTicks > 0) {
                return new RangedStepResult(true, StepStatus.COOLDOWN, RangedWeaponKind.BOW,
                        loadout.weaponId(), ANIM_BOW_RELEASE, 0, loadout.ammoCount(), aim, "Bow draw cooldown");
            }
            if (state.phase != ActionPhase.BOW_DRAWING) {
                state.phase = ActionPhase.BOW_DRAWING;
                state.phaseTicks = 0;
                syncRangedAnimation(companion, state, ANIM_BOW_DRAW, 1.0F, 0.16F, false, aim);
                return new RangedStepResult(true, StepStatus.DRAWING, RangedWeaponKind.BOW,
                        loadout.weaponId(), ANIM_BOW_DRAW, 0, loadout.ammoCount(), aim, "Drawing bow");
            }
            state.phaseTicks++;
            if (state.phaseTicks < BOW_DRAW_TO_HOLD_TICKS) {
                return new RangedStepResult(true, StepStatus.DRAWING, RangedWeaponKind.BOW,
                        loadout.weaponId(), ANIM_BOW_DRAW, 0, loadout.ammoCount(), aim, "Drawing bow");
            }
            if (state.phaseTicks < BOW_FULL_DRAW_TICKS) {
                syncRangedAnimation(companion, state, ANIM_BOW_HOLD_AIM, 1.0F, 0.12F, true, aim);
                return new RangedStepResult(true, StepStatus.AIMING, RangedWeaponKind.BOW,
                        loadout.weaponId(), ANIM_BOW_HOLD_AIM, 0, loadout.ammoCount(), aim, "Aiming bow");
            }
            // Hold full-drawn bow briefly if arrow would bounce off target's active invulnerability frames.
            if (target != null && shouldHoldShotForIframes(
                    target.getInvulnerableTime(), aim.flightTicks(), false, RangedWeaponKind.BOW)) {
                syncRangedAnimation(companion, state, ANIM_BOW_HOLD_AIM, 1.0F, 0.12F, true, aim);
                return new RangedStepResult(true, StepStatus.AIMING, RangedWeaponKind.BOW,
                        loadout.weaponId(), ANIM_BOW_HOLD_AIM, 0, loadout.ammoCount(), aim,
                        "Holding drawn bow for target i-frames");
            }
        }

        // Release full-power arrow (prefers plain arrows for Infinity & standard mobs, conserves tipped arrows!).
        boolean hasInfinity = getEnchantmentLevel(bowStack, "infinity") > 0;
        boolean highValueTarget = isHighValueTarget(target);
        int arrowSlot = findArrowSlot(companion.getInventory(), hasInfinity, highValueTarget);
        ItemStack ammoStack;
        if (arrowSlot >= 0) {
            ammoStack = companion.getInventory().getItem(arrowSlot);
        } else if (arrowSlot == -2) {
            ammoStack = companion.getInventory().getOffHand();
        } else if (hasInfinity) {
            ammoStack = new ItemStack(Items.ARROW);
        } else {
            state.phase = ActionPhase.IDLE;
            state.invalidateLoadoutCache();
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.BOW,
                    loadout.weaponId(), "", 0, 0, aim, "Out of arrows");
        }

        ItemStack singleArrow = ammoStack.copyWithCount(1);
        boolean infiniteNormalArrow = hasInfinity && singleArrow.is(Items.ARROW);
        AbstractArrow arrow = createServerArrow(level, companion, bowStack, singleArrow, true, infiniteNormalArrow);
        Vec3 dir = aim.directionVector();
        Projectile.spawnProjectile(arrow, level, singleArrow, proj -> {
            proj.shoot(dir.x, dir.y, dir.z, (float) BOW_PROJECTILE_SPEED, 0.55F);
            applyExplicitFlameFallback(bowStack, proj);
        });

        if (!infiniteNormalArrow) {
            consumeAmmoSlot(companion.getInventory(), arrowSlot, 1);
            state.invalidateLoadoutCache();
        }
        damageHeldWeapon(companion, bowStack, 1);
        companion.syncEquipmentFromInventory();

        float pitch = 1.0F / (companion.getRandom().nextFloat() * 0.4F + 1.2F) + 0.5F;
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.ARROW_SHOOT, SoundSource.NEUTRAL, 1.0F, pitch);

        state.phase = ActionPhase.IDLE;
        state.phaseTicks = 0;
        state.cooldownTicks = BOW_POST_SHOT_COOLDOWN_TICKS;
        state.lastFireTick = level.getGameTime();
        syncRangedAnimation(companion, state, ANIM_BOW_RELEASE, 1.0F, 0.08F, false, aim);

        int remaining = infiniteNormalArrow ? 999 : countArrows(companion.getInventory());
        return new RangedStepResult(true, StepStatus.FIRED, RangedWeaponKind.BOW,
                loadout.weaponId(), ANIM_BOW_RELEASE, 1, remaining, aim, "Fired full-power bow arrow");
    }

    private static RangedStepResult stepCrossbow(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        ItemStack cbStack = companion.getInventory().getMainHand();
        if (cbStack.isEmpty() || !(cbStack.getItem() instanceof CrossbowItem)) {
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.CROSSBOW,
                    loadout.weaponId(), "", 0, 0, aim, "Crossbow no longer equipped");
        }

        boolean alreadyCharged = CrossbowItem.isCharged(cbStack);
        int multishot = getEnchantmentLevel(cbStack, "multishot");
        int piercing = getEnchantmentLevel(cbStack, "piercing");
        int quickCharge = getEnchantmentLevel(cbStack, "quick_charge");
        int loadTicks = Math.max(6, CROSSBOW_BASE_LOAD_TICKS - quickCharge * 5);

        if (!alreadyCharged) {
            int arrowSlot = findArrowSlot(companion.getInventory(), false, isHighValueTarget(target));
            if (arrowSlot == -1) {
                state.phase = ActionPhase.IDLE;
                state.invalidateLoadoutCache();
                return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.CROSSBOW,
                        loadout.weaponId(), "", 0, 0, aim, "Out of arrows for crossbow");
            }
            if (!immediateShot) {
                if (state.cooldownTicks > 0) {
                    return new RangedStepResult(true, StepStatus.COOLDOWN, RangedWeaponKind.CROSSBOW,
                            loadout.weaponId(), ANIM_CROSSBOW_AIM_FIRE, 0, loadout.ammoCount(), aim, "Crossbow cooldown");
                }
                if (state.phase != ActionPhase.CROSSBOW_LOADING) {
                    state.phase = ActionPhase.CROSSBOW_LOADING;
                    state.phaseTicks = 0;
                    syncRangedAnimation(companion, state, ANIM_CROSSBOW_LOAD, 1.0F, 0.16F, false, aim);
                    level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                            SoundEvents.CROSSBOW_LOADING_START.value(), SoundSource.NEUTRAL, 0.85F, 1.0F);
                    return new RangedStepResult(true, StepStatus.LOADING, RangedWeaponKind.CROSSBOW,
                            loadout.weaponId(), ANIM_CROSSBOW_LOAD, 0, loadout.ammoCount(), aim, "Loading crossbow");
                }
                state.phaseTicks++;
                if (state.phaseTicks < loadTicks) {
                    return new RangedStepResult(true, StepStatus.LOADING, RangedWeaponKind.CROSSBOW,
                            loadout.weaponId(), ANIM_CROSSBOW_LOAD, 0, loadout.ammoCount(), aim, "Loading crossbow");
                }
            }

            // Charge crossbow (1 bolt, or 3 bolts when enchanted with Multishot) consuming 1 arrow.
            ItemStack srcAmmo = arrowSlot == -2
                    ? companion.getInventory().getOffHand()
                    : companion.getInventory().getItem(arrowSlot);
            ItemStack bolt = srcAmmo.copyWithCount(1);
            int boltCount = multishot > 0 ? 3 : 1;
            List<ItemStack> loaded = new ArrayList<>(boltCount);
            for (int i = 0; i < boltCount; i++) {
                loaded.add(bolt.copy());
            }
            cbStack.set(DataComponents.CHARGED_PROJECTILES, ChargedProjectiles.ofNonEmpty(loaded));
            consumeAmmoSlot(companion.getInventory(), arrowSlot, 1);
            state.invalidateLoadoutCache();
            level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                    SoundEvents.CROSSBOW_LOADING_END.value(), SoundSource.NEUTRAL, 0.9F, 1.0F);
            companion.syncEquipmentFromInventory();
            state.phase = ActionPhase.IDLE;
            state.phaseTicks = 0;
            if (!immediateShot) {
                syncRangedAnimation(companion, state, ANIM_CROSSBOW_AIM_FIRE, 1.0F, 0.12F, false, aim);
                return new RangedStepResult(true, StepStatus.AIMING, RangedWeaponKind.CROSSBOW,
                        loadout.weaponId(), ANIM_CROSSBOW_AIM_FIRE, 0, countArrows(companion.getInventory()),
                        aim, "Crossbow loaded and aiming");
            }
        }

        // Hold charged crossbow briefly if bolt would bounce off target's active invulnerability frames.
        if (!immediateShot && target != null && shouldHoldShotForIframes(
                target.getInvulnerableTime(), aim.flightTicks(), false, RangedWeaponKind.CROSSBOW)) {
            syncRangedAnimation(companion, state, ANIM_CROSSBOW_AIM_FIRE, 1.0F, 0.12F, false, aim);
            return new RangedStepResult(true, StepStatus.AIMING, RangedWeaponKind.CROSSBOW,
                    loadout.weaponId(), ANIM_CROSSBOW_AIM_FIRE, 0, countArrows(companion.getInventory()),
                    aim, "Holding charged crossbow for target i-frames");
        }

        // Fire all charged bolts (supports Multishot 3-bolt fan + Piercing via firedFromWeapon!).
        ChargedProjectiles charged = cbStack.getOrDefault(DataComponents.CHARGED_PROJECTILES, ChargedProjectiles.EMPTY);
        List<ItemStack> bolts = charged.itemCopies().toList();
        if (bolts.isEmpty()) {
            bolts = List.of(new ItemStack(Items.ARROW));
        }
        int count = bolts.size();

        // Strict Multishot (±10° fan) & Piercing (+10m pass-through) friendly-fire guard BEFORE release!
        boolean isMultishotVolley = count > 1 || multishot > 0;
        double overpenBlocks = piercing > 0 ? PIERCING_OVERPENETRATION_BLOCKS : 0.0;
        if (isMultishotVolley || overpenBlocks > 0.0) {
            String extBlocker = checkSpreadAndOverpenetrationFriendlyFire(
                    level, companion, target, aim, isMultishotVolley, overpenBlocks);
            if (!extBlocker.isEmpty()) {
                return new RangedStepResult(false, StepStatus.HOLD_FIRE_FRIENDLY, RangedWeaponKind.CROSSBOW,
                        loadout.weaponId(), "", 0, countArrows(companion.getInventory()), aim,
                        "Held crossbow volley: " + extBlocker + " in multishot/piercing path");
            }
        }

        float spreadStepDeg = count > 1 ? MULTISHOT_SPREAD_DEG : 0.0F;
        int spawned = 0;
        for (int i = 0; i < count; i++) {
            float yawOffset = count == 1 ? 0.0F : (i - (count - 1) * 0.5F) * spreadStepDeg;
            boolean creativeOnlyPickup = i > 0; // Prevent arrow duplication on Multishot outer bolts
            ItemStack boltStack = bolts.get(i).copyWithCount(1);
            AbstractArrow bolt = createServerArrow(level, companion, cbStack, boltStack, true, creativeOnlyPickup);
            Vec3 dir = directionFromYawPitch(aim.yawDeg() + yawOffset, aim.pitchDeg());
            Projectile.spawnProjectile(bolt, level, boltStack, proj -> {
                proj.shoot(dir.x, dir.y, dir.z, (float) CROSSBOW_PROJECTILE_SPEED, 0.5F);
                applyExplicitFlameFallback(cbStack, proj);
            });
            spawned++;
        }

        cbStack.set(DataComponents.CHARGED_PROJECTILES, ChargedProjectiles.EMPTY);
        damageHeldWeapon(companion, cbStack, multishot > 0 ? 3 : 1);
        companion.syncEquipmentFromInventory();
        state.invalidateLoadoutCache();

        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.CROSSBOW_SHOOT, SoundSource.NEUTRAL, 1.0F, 1.0F);
        state.phase = ActionPhase.IDLE;
        state.phaseTicks = 0;
        state.cooldownTicks = CROSSBOW_POST_SHOT_COOLDOWN_TICKS;
        state.lastFireTick = level.getGameTime();
        syncRangedAnimation(companion, state, ANIM_CROSSBOW_AIM_FIRE, 1.0F, 0.08F, false, aim);

        return new RangedStepResult(true, StepStatus.FIRED, RangedWeaponKind.CROSSBOW,
                loadout.weaponId(), ANIM_CROSSBOW_AIM_FIRE, spawned, countArrows(companion.getInventory()),
                aim, "Fired " + spawned + " crossbow bolt(s)");
    }

    private static RangedStepResult stepTrident(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        ItemStack tridentStack = companion.getInventory().getMainHand();
        if (tridentStack.isEmpty() || !(tridentStack.getItem() instanceof TridentItem)) {
            state.invalidateLoadoutCache();
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.TRIDENT,
                    loadout.weaponId(), "", 0, 0, aim, "Trident no longer equipped");
        }
        if (!immediateShot) {
            if (state.cooldownTicks > 0) {
                return new RangedStepResult(true, StepStatus.COOLDOWN, RangedWeaponKind.TRIDENT,
                        loadout.weaponId(), ANIM_TRIDENT_THROW, 0, 1, aim, "Trident recovery cooldown");
            }
            if (state.phase != ActionPhase.TRIDENT_CHARGING) {
                state.phase = ActionPhase.TRIDENT_CHARGING;
                state.phaseTicks = 0;
                syncRangedAnimation(companion, state, ANIM_TRIDENT_THROW, 0.85F, 0.14F, false, aim);
                return new RangedStepResult(true, StepStatus.DRAWING, RangedWeaponKind.TRIDENT,
                        loadout.weaponId(), ANIM_TRIDENT_THROW, 0, 1, aim, "Winding up trident throw");
            }
            state.phaseTicks++;
            if (state.phaseTicks < TRIDENT_CHARGE_TICKS) {
                return new RangedStepResult(true, StepStatus.DRAWING, RangedWeaponKind.TRIDENT,
                        loadout.weaponId(), ANIM_TRIDENT_THROW, 0, 1, aim, "Winding up trident throw");
            }
            if (target != null && shouldHoldShotForIframes(
                    target.getInvulnerableTime(), aim.flightTicks(), false, RangedWeaponKind.TRIDENT)) {
                return new RangedStepResult(true, StepStatus.AIMING, RangedWeaponKind.TRIDENT,
                        loadout.weaponId(), ANIM_TRIDENT_THROW, 0, 1, aim, "Holding trident for target i-frames");
            }
        }

        boolean hasLoyalty = getEnchantmentLevel(tridentStack, "loyalty") > 0;
        ItemStack thrownCopy = tridentStack.copyWithCount(1);
        Vec3 dir = aim.directionVector();
        ThrownTrident trident = new ThrownTrident(level, companion, thrownCopy);
        trident.pickup = hasLoyalty ? AbstractArrow.Pickup.DISALLOWED : AbstractArrow.Pickup.ALLOWED;
        Projectile.spawnProjectile(trident, level, thrownCopy,
                proj -> proj.shoot(dir.x, dir.y, dir.z, (float) TRIDENT_PROJECTILE_SPEED, 0.55F));

        if (hasLoyalty) {
            // Retain Loyalty trident in companion inventory (PathfinderMob cannot trigger Player.tryPickup)
            // with normal durability wear and a realistic return cooldown.
            damageHeldWeapon(companion, tridentStack, 1);
            state.cooldownTicks = TRIDENT_LOYALTY_COOLDOWN_TICKS;
        } else {
            companion.getInventory().removeItem(companion.getInventory().getSelectedHotbar(), 1);
            state.cooldownTicks = THROWABLE_COOLDOWN_TICKS;
            state.invalidateLoadoutCache();
        }
        companion.syncEquipmentFromInventory();

        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.TRIDENT_THROW.value(), SoundSource.NEUTRAL, 1.0F, 1.0F);
        state.phase = ActionPhase.IDLE;
        state.phaseTicks = 0;
        state.lastFireTick = level.getGameTime();
        syncRangedAnimation(companion, state, ANIM_TRIDENT_THROW, 1.1F, 0.08F, false, aim);

        return new RangedStepResult(true, StepStatus.FIRED, RangedWeaponKind.TRIDENT,
                loadout.weaponId(), ANIM_TRIDENT_THROW, 1, hasLoyalty ? 1 : 0, aim, "Threw trident");
    }

    private static RangedStepResult stepSplashPotion(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        if (!immediateShot && state.cooldownTicks > 0) {
            return new RangedStepResult(true, StepStatus.COOLDOWN, RangedWeaponKind.SPLASH_POTION,
                    loadout.weaponId(), "", 0, loadout.ammoCount(), aim, "Throw cooldown");
        }
        if (!immediateShot && target != null && shouldHoldShotForIframes(
                target.getInvulnerableTime(), aim.flightTicks(), false, RangedWeaponKind.SPLASH_POTION)) {
            return new RangedStepResult(true, StepStatus.AIMING, RangedWeaponKind.SPLASH_POTION,
                    loadout.weaponId(), "", 0, loadout.ammoCount(), aim, "Holding splash potion for target i-frames");
        }
        ItemStack held = companion.getInventory().getMainHand();
        if (held.isEmpty() || !isHarmfulSplashPotionForTarget(held, target)) {
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.SPLASH_POTION,
                    loadout.weaponId(), "", 0, 0, aim, "No suitable harmful splash potion for target");
        }
        // Strict 4.5m splash AoE friendly-fire & self-splash guard!
        Vec3 impact = new Vec3(aim.predictedX(), aim.predictedY(), aim.predictedZ());
        String splashBlocker = findProtectedEntityInRadius(
                level, companion, target, target.position(), SPLASH_POTION_FRIENDLY_SAFE_RADIUS, true);
        if (splashBlocker.isEmpty()) {
            splashBlocker = findProtectedEntityInRadius(
                    level, companion, target, impact, SPLASH_POTION_FRIENDLY_SAFE_RADIUS, true);
        }
        if (!splashBlocker.isEmpty()) {
            return new RangedStepResult(false, StepStatus.HOLD_FIRE_FRIENDLY, RangedWeaponKind.SPLASH_POTION,
                    loadout.weaponId(), "", 0, loadout.ammoCount(), aim,
                    "Held splash potion: " + splashBlocker + " within 4.5m splash radius");
        }
        ItemStack one = held.copyWithCount(1);
        Vec3 dir = aim.directionVector();
        ThrownSplashPotion potion = new ThrownSplashPotion(level, companion, one);
        Projectile.spawnProjectile(potion, level, one,
                proj -> proj.shoot(dir.x, dir.y, dir.z, (float) SPLASH_POTION_PROJECTILE_SPEED, 1.0F));
        companion.getInventory().removeItem(companion.getInventory().getSelectedHotbar(), 1);
        companion.syncEquipmentFromInventory();
        state.invalidateLoadoutCache();
        companion.swingForAttack(InteractionHand.MAIN_HAND);
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.SPLASH_POTION_THROW, SoundSource.NEUTRAL, 0.65F,
                0.4F / (companion.getRandom().nextFloat() * 0.4F + 0.8F));

        state.cooldownTicks = THROWABLE_COOLDOWN_TICKS;
        state.lastFireTick = level.getGameTime();
        syncRangedAnimation(companion, state, ANIM_TRIDENT_THROW, 1.15F, 0.10F, false, aim);
        int remaining = Math.max(0, loadout.ammoCount() - 1);
        return new RangedStepResult(true, StepStatus.FIRED, RangedWeaponKind.SPLASH_POTION,
                loadout.weaponId(), ANIM_TRIDENT_THROW, 1, remaining, aim, "Threw harmful splash potion");
    }

    private static RangedStepResult stepSimpleThrowable(
            ServerLevel level,
            OalgoCompanionEntity companion,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        if (!immediateShot && state.cooldownTicks > 0) {
            return new RangedStepResult(true, StepStatus.COOLDOWN, loadout.kind(),
                    loadout.weaponId(), "", 0, loadout.ammoCount(), aim, "Throw cooldown");
        }
        ItemStack held = companion.getInventory().getMainHand();
        boolean isSnowball = loadout.kind() == RangedWeaponKind.SNOWBALL;
        if (held.isEmpty() || (isSnowball ? !(held.getItem() instanceof SnowballItem) : !(held.getItem() instanceof EggItem))) {
            state.invalidateLoadoutCache();
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, loadout.kind(),
                    loadout.weaponId(), "", 0, 0, aim, "Throwable no longer equipped");
        }
        ItemStack one = held.copyWithCount(1);
        Vec3 dir = aim.directionVector();
        Projectile proj = isSnowball
                ? new Snowball(level, companion, one)
                : new ThrownEgg(level, companion, one);
        Projectile.spawnProjectile(proj, level, one,
                p -> p.shoot(dir.x, dir.y, dir.z, (float) SNOWBALL_PROJECTILE_SPEED, 1.0F));
        companion.getInventory().removeItem(companion.getInventory().getSelectedHotbar(), 1);
        companion.syncEquipmentFromInventory();
        state.invalidateLoadoutCache();
        companion.swingForAttack(InteractionHand.MAIN_HAND);
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                isSnowball ? SoundEvents.SNOWBALL_THROW : SoundEvents.EGG_THROW,
                SoundSource.NEUTRAL, 0.5F, 0.4F / (companion.getRandom().nextFloat() * 0.4F + 0.8F));

        state.cooldownTicks = THROWABLE_COOLDOWN_TICKS;
        state.lastFireTick = level.getGameTime();
        syncRangedAnimation(companion, state, ANIM_TRIDENT_THROW, 1.2F, 0.10F, false, aim);
        int remaining = Math.max(0, loadout.ammoCount() - 1);
        return new RangedStepResult(true, StepStatus.FIRED, loadout.kind(),
                loadout.weaponId(), ANIM_TRIDENT_THROW, 1, remaining, aim,
                isSnowball ? "Threw snowball" : "Threw egg");
    }

    // -------------------------------------------------------------------------
    // Internal Loadout, Projectile, Animation & Positioning Helpers
    // -------------------------------------------------------------------------

    private static AbstractArrow createServerArrow(
            ServerLevel level,
            OalgoCompanionEntity companion,
            ItemStack weaponStack,
            ItemStack ammoStack,
            boolean crit,
            boolean creativeOnlyPickup
    ) {
        AbstractArrow arrow;
        Item item = ammoStack.getItem();
        if (item instanceof ArrowItem arrowItem) {
            arrow = arrowItem.createArrow(level, ammoStack, companion, weaponStack.copy());
        } else {
            arrow = new Arrow(level, companion, ammoStack.copyWithCount(1), weaponStack.copy());
        }
        arrow.setCritArrow(crit);
        arrow.pickup = creativeOnlyPickup ? AbstractArrow.Pickup.CREATIVE_ONLY : AbstractArrow.Pickup.ALLOWED;
        return arrow;
    }

    private static void applyExplicitFlameFallback(ItemStack weaponStack, AbstractArrow arrow) {
        if (arrow != null && !arrow.isOnFire() && getEnchantmentLevel(weaponStack, "flame") > 0) {
            arrow.igniteForSeconds(100.0F);
        }
    }

    private static RangedLoadout findCrossbowLoadout(CompanionInventory inv, boolean highValueTarget) {
        int bestSlot = -1;
        double bestScore = -1.0;
        int arrowSlot = findArrowSlot(inv, false, highValueTarget);
        int totalArrows = countArrows(inv);

        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !(stack.getItem() instanceof CrossbowItem)) {
                continue;
            }
            boolean charged = CrossbowItem.isCharged(stack);
            if (!charged && arrowSlot == -1) {
                continue;
            }
            double score = 50.0 + (charged ? 25.0 : 0.0)
                    + getEnchantmentLevel(stack, "multishot") * 18.0
                    + getEnchantmentLevel(stack, "piercing") * 7.0
                    + getEnchantmentLevel(stack, "quick_charge") * 6.0
                    - durabilityScorePenalty(stack.getDamageValue(), stack.getMaxDamage());
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        if (bestSlot < 0) {
            return RangedLoadout.NONE;
        }
        ItemStack chosen = inv.getItem(bestSlot);
        boolean charged = CrossbowItem.isCharged(chosen);
        return new RangedLoadout(RangedWeaponKind.CROSSBOW, bestSlot, arrowSlot, false,
                totalArrows + (charged ? 1 : 0), itemIdOf(chosen),
                charged ? "Charged crossbow" : "Crossbow (" + totalArrows + " arrows)");
    }

    private static RangedLoadout findBowLoadout(CompanionInventory inv, boolean highValueTarget) {
        int bestSlot = -1;
        double bestScore = -1.0;
        boolean bestInfinity = false;
        int plainOrNormalSlot = findArrowSlot(inv, true, highValueTarget);
        int standardSlot = findArrowSlot(inv, false, highValueTarget);
        int totalArrows = countArrows(inv);

        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !(stack.getItem() instanceof BowItem)) {
                continue;
            }
            boolean infinity = getEnchantmentLevel(stack, "infinity") > 0;
            if (!infinity && standardSlot == -1) {
                continue;
            }
            double score = 40.0
                    + getEnchantmentLevel(stack, "power") * 10.0
                    + getEnchantmentLevel(stack, "flame") * 8.0
                    + getEnchantmentLevel(stack, "punch") * 5.0
                    + (infinity ? 12.0 : 0.0)
                    - durabilityScorePenalty(stack.getDamageValue(), stack.getMaxDamage());
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
                bestInfinity = infinity;
            }
        }
        if (bestSlot < 0) {
            return RangedLoadout.NONE;
        }
        ItemStack chosen = inv.getItem(bestSlot);
        int chosenArrowSlot = bestInfinity ? plainOrNormalSlot : standardSlot;
        return new RangedLoadout(RangedWeaponKind.BOW, bestSlot, chosenArrowSlot, bestInfinity,
                bestInfinity ? Math.max(999, totalArrows) : totalArrows, itemIdOf(chosen),
                bestInfinity ? "Infinity bow" : "Bow (" + totalArrows + " arrows)");
    }

    private static RangedLoadout findTridentLoadout(
            CompanionInventory inv,
            boolean explicitTridentPref,
            OalgoCompanionEntity companion,
            LivingEntity target
    ) {
        int bestSlot = -1;
        double bestScore = -1.0;
        double dist = (companion != null && target != null) ? companion.distanceTo(target) : 16.0;
        boolean targetAirborne = target != null && !target.onGround();

        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !(stack.getItem() instanceof TridentItem)) {
                continue;
            }
            int loyalty = getEnchantmentLevel(stack, "loyalty");
            int impaling = getEnchantmentLevel(stack, "impaling");
            int riptide = getEnchantmentLevel(stack, "riptide");
            // Skip Riptide-only tridents since they cannot be thrown cleanly.
            if (riptide > 0) {
                continue;
            }
            // Conserve non-Loyalty tridents against nearby grounded mobs in auto mode so they are not lost.
            if (shouldConserveTrident(loyalty > 0, explicitTridentPref, dist, targetAirborne)) {
                continue;
            }
            double score = 30.0 + loyalty * 20.0 + impaling * 6.0
                    - durabilityScorePenalty(stack.getDamageValue(), stack.getMaxDamage());
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        if (bestSlot < 0) {
            return RangedLoadout.NONE;
        }
        ItemStack chosen = inv.getItem(bestSlot);
        boolean loyalty = getEnchantmentLevel(chosen, "loyalty") > 0;
        return new RangedLoadout(RangedWeaponKind.TRIDENT, bestSlot, -1, loyalty,
                loyalty ? 999 : chosen.getCount(), itemIdOf(chosen),
                loyalty ? "Loyalty trident" : "Trident");
    }

    private static RangedLoadout findHarmfulSplashPotionLoadout(CompanionInventory inv, LivingEntity target) {
        int total = 0;
        int firstSlot = -1;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty() && isHarmfulSplashPotionForTarget(stack, target)) {
                if (firstSlot < 0) {
                    firstSlot = i;
                }
                total += stack.getCount();
            }
        }
        if (firstSlot < 0) {
            return RangedLoadout.none();
        }
        return new RangedLoadout(RangedWeaponKind.SPLASH_POTION, firstSlot, firstSlot, false,
                total, itemIdOf(inv.getItem(firstSlot)), "Harmful splash potion (" + total + ")");
    }

    private static RangedLoadout findSimpleThrowableLoadout(CompanionInventory inv, RangedWeaponKind kind) {
        int firstSlot = -1;
        int total = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty()) {
                continue;
            }
            boolean match = (kind == RangedWeaponKind.SNOWBALL && stack.getItem() instanceof SnowballItem)
                    || (kind == RangedWeaponKind.EGG && stack.getItem() instanceof EggItem);
            if (match) {
                if (firstSlot < 0) {
                    firstSlot = i;
                }
                total += stack.getCount();
            }
        }
        if (firstSlot < 0) {
            return RangedLoadout.none();
        }
        return new RangedLoadout(kind, firstSlot, firstSlot, false, total,
                itemIdOf(inv.getItem(firstSlot)), kind.name().toLowerCase(Locale.ROOT) + " (" + total + ")");
    }

    private static boolean isHarmfulSplashPotion(ItemStack stack) {
        return isHarmfulSplashPotionForTarget(stack, null);
    }

    private static boolean isHarmfulSplashPotionForTarget(ItemStack stack, LivingEntity target) {
        if (stack == null || stack.isEmpty() || !(stack.getItem() instanceof SplashPotionItem)) {
            return false;
        }
        PotionContents contents = stack.get(DataComponents.POTION_CONTENTS);
        if (contents == null || !contents.hasEffects()) {
            return false;
        }
        boolean invertedUndead = target != null && target.isInvertedHealAndHarm();
        boolean hasUsefulHarmful = false;
        for (MobEffectInstance inst : contents.getAllEffects()) {
            if (inst == null || inst.getEffect() == null) {
                continue;
            }
            MobEffectCategory cat = inst.getEffect().value().getCategory();
            if (cat == MobEffectCategory.BENEFICIAL) {
                return false;
            }
            if (invertedUndead && (inst.is(MobEffects.INSTANT_DAMAGE) || inst.is(MobEffects.POISON))) {
                // Instant Damage HEALS undead and Poison has no effect on undead -> skip potion!
                return false;
            }
            String regName = inst.getEffect().getRegisteredName();
            if (isEffectUsefulAgainstTarget(regName, cat == MobEffectCategory.HARMFUL, invertedUndead)) {
                hasUsefulHarmful = true;
            }
        }
        return hasUsefulHarmful;
    }

    /**
     * Returns main slot index {@code 0..35}, {@code -2} for offhand, or {@code -1} if no arrow exists.
     * Smartly prioritizes plain {@code minecraft:arrow} for Infinity bows and regular targets,
     * saving tipped/spectral arrows for high-value threats.
     */
    private static int findArrowSlot(CompanionInventory inv, boolean bowHasInfinity, boolean targetIsHighValue) {
        int bestSlot = -1;
        int bestScore = -1;
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty() && off.getItem() instanceof ArrowItem) {
            int score = scoreArrowCandidate(itemIdOf(off), bowHasInfinity, targetIsHighValue) + 5;
            if (score > bestScore) {
                bestScore = score;
                bestSlot = -2;
            }
        }
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty() && stack.getItem() instanceof ArrowItem) {
                int score = scoreArrowCandidate(itemIdOf(stack), bowHasInfinity, targetIsHighValue);
                if (score > bestScore) {
                    bestScore = score;
                    bestSlot = i;
                    if (bestScore >= 1000) {
                        break;
                    }
                }
            }
        }
        return bestSlot;
    }

    private static int countArrows(CompanionInventory inv) {
        int total = 0;
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty() && off.getItem() instanceof ArrowItem) {
            total += off.getCount();
        }
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty() && stack.getItem() instanceof ArrowItem) {
                total += stack.getCount();
            }
        }
        return total;
    }

    private static void consumeAmmoSlot(CompanionInventory inv, int slot, int amount) {
        if (amount <= 0) {
            return;
        }
        if (slot == -2) {
            ItemStack off = inv.getOffHand();
            if (!off.isEmpty()) {
                ItemStack copy = off.copy();
                copy.shrink(amount);
                inv.setOffHand(copy.isEmpty() ? ItemStack.EMPTY : copy);
            }
        } else if (slot >= 0) {
            inv.removeItem(slot, amount);
        }
    }

    private static void damageHeldWeapon(OalgoCompanionEntity companion, ItemStack stack, int amount) {
        if (stack == null || stack.isEmpty() || !stack.isDamageableItem() || amount <= 0) {
            return;
        }
        try {
            stack.hurtAndBreak(amount, companion, EquipmentSlot.MAINHAND);
            if (stack.isEmpty()) {
                companion.getInventory().setMainHand(ItemStack.EMPTY);
            }
        } catch (Throwable ignored) {
        }
    }

    private static int bringSlotToMainHand(OalgoCompanionEntity companion, int slot) {
        CompanionInventory inv = companion.getInventory();
        int currentHotbar = inv.getSelectedHotbar();
        if (slot == currentHotbar) {
            // Already selected in mainhand: avoid 6x ItemStack.copy() + setItemSlot() per combat tick!
            return currentHotbar;
        }
        int hotbar;
        if (slot >= 0 && slot < CompanionInventory.HOTBAR_SIZE) {
            inv.setSelectedHotbar(slot);
            hotbar = slot;
        } else {
            hotbar = currentHotbar;
            ItemStack wanted = inv.getItem(slot);
            ItemStack prev = inv.getItem(hotbar);
            inv.setItem(hotbar, wanted);
            inv.setItem(slot, prev);
        }
        companion.syncEquipmentFromInventory();
        return hotbar;
    }

    private static void applyCompanionLook(OalgoCompanionEntity companion, BallisticAim aim, LivingEntity target) {
        companion.setYRot(aim.yawDeg());
        companion.setYHeadRot(aim.yawDeg());
        companion.setYBodyRot(aim.yawDeg());
        companion.setXRot(aim.pitchDeg());
        companion.getLookControl().setLookAt(aim.predictedX(), aim.predictedY(), aim.predictedZ(), 60.0F, 60.0F);
    }

    private static void syncRangedAnimation(
            OalgoCompanionEntity companion,
            RangedState state,
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            BallisticAim aim
    ) {
        if (companion == null || animId == null || animId.isBlank()) {
            return;
        }
        long nowTick = companion.level() != null ? companion.level().getGameTime() : companion.tickCount;
        // Avoid redundant animation updates for identical looping ADS/draw/reload clips within 15 ticks.
        if (loop && animId.equals(state.lastSyncedAnim) && nowTick - state.lastAnimTick < 15L) {
            return;
        }
        state.lastSyncedAnim = animId;
        state.lastAnimTick = nowTick;
        // Route through CompanionAnimationController so one-shots use clip default duration (auto-fade
        // back to "auto") and looping ADS/draw/reload clips carry a bounded 2.5s TTL (never stuck!).
        float durationSec = loop ? LOOPING_ANIM_TTL_SEC : 0.0F;
        CompanionAnimationController.triggerActionAnimation(
                companion, animId, speed, blendSec, loop, LAYER_UPPER_BODY, durationSec);
    }

    private static void trySafeSidestep(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedState state
    ) {
        state.strafeFlipTicks++;
        if (state.strafeFlipTicks >= 25) {
            state.strafeFlipTicks = 0;
            state.strafeRight = !state.strafeRight;
        }
        double dx = target.getX() - companion.getX();
        double dz = target.getZ() - companion.getZ();
        double len = Math.hypot(dx, dz);
        if (len < 1.0e-4) {
            return;
        }
        double invLen = 1.0 / len;
        double primarySign = state.strafeRight ? 1.0 : -1.0;
        BlockPos.MutableBlockPos scratch = state.scratchPos;
        int baseY = (int) Math.floor(companion.getY());
        for (int attempt = 0; attempt < 2; attempt++) {
            double sideSign = attempt == 0 ? primarySign : -primarySign;
            int destX = (int) Math.floor(companion.getX() + (-dz * invLen) * sideSign * 2.5);
            int destZ = (int) Math.floor(companion.getZ() + (dx * invLen) * sideSign * 2.5);
            if (isSafeDryStandSpot(level, destX, baseY, destZ, scratch)) {
                if (attempt == 1) {
                    state.strafeRight = !state.strafeRight;
                    state.strafeFlipTicks = 0;
                }
                CompanionPathNavigator.moveTo(companion, destX + 0.5, baseY, destZ + 0.5, 1.15, 1.0);
                return;
            }
        }
    }

    private static void trySafeKiteBack(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            RangedState state
    ) {
        double dx = companion.getX() - target.getX();
        double dz = companion.getZ() - target.getZ();
        double len = Math.hypot(dx, dz);
        if (len < 1.0e-4) {
            return;
        }
        double invLen = 1.0 / len;
        int destX = (int) Math.floor(companion.getX() + (dx * invLen) * 3.0);
        int baseY = (int) Math.floor(companion.getY());
        int destZ = (int) Math.floor(companion.getZ() + (dz * invLen) * 3.0);
        if (isSafeDryStandSpot(level, destX, baseY, destZ, state.scratchPos)) {
            CompanionPathNavigator.moveTo(companion, destX + 0.5, baseY, destZ + 0.5, 1.18, 1.0);
        }
    }

    private static boolean isSafeDryStandSpot(
            ServerLevel level,
            int x,
            int y,
            int z,
            BlockPos.MutableBlockPos scratch
    ) {
        if (level == null || y <= level.getMinY() + 2) {
            return false;
        }
        scratch.set(x, y, z);
        if (!level.isLoaded(scratch)) {
            return false;
        }
        if (!level.getFluidState(scratch).isEmpty()) {
            return false;
        }
        if (!level.getBlockState(scratch).getCollisionShape(level, scratch).isEmpty()) {
            return false;
        }
        scratch.set(x, y - 1, z);
        if (!level.getFluidState(scratch).isEmpty()
                || level.getBlockState(scratch).getCollisionShape(level, scratch).isEmpty()) {
            return false;
        }
        scratch.set(x, y + 1, z);
        return level.getBlockState(scratch).getCollisionShape(level, scratch).isEmpty();
    }

    private static Vec3 targetAimPoint(LivingEntity target) {
        return new Vec3(target.getX(), target.getY() + target.getBbHeight() * 0.65, target.getZ());
    }

    private static String normalizeWeaponPref(String raw) {
        if (raw == null || raw.isBlank()) {
            return "auto";
        }
        String low = raw.trim().toLowerCase(Locale.ROOT);
        return switch (low) {
            case "tacz", "gun", "firearm", "rifle", "pistol", "smg", "sniper", "shotgun" -> "tacz";
            case "bow", "arco" -> "bow";
            case "crossbow", "balestra" -> "crossbow";
            case "trident", "tridente" -> "trident";
            case "potion", "splash", "splash_potion", "pozione" -> "potion";
            case "snowball", "palla_di_neve" -> "snowball";
            case "egg", "uovo" -> "egg";
            default -> "auto";
        };
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }

    private static float wrapDegrees(float deg) {
        float d = deg % 360.0F;
        if (d >= 180.0F) {
            d -= 360.0F;
        }
        if (d < -180.0F) {
            d += 360.0F;
        }
        return d;
    }

    private static double clamp(double v, double min, double max) {
        return Math.max(min, Math.min(max, v));
    }
}
