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
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.TamableAnimal;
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

    // Friendly-fire safety corridor & AoE margins (blocks)
    public static final double FRIENDLY_FIRE_MARGIN_XZ = 0.55;
    public static final double FRIENDLY_FIRE_MARGIN_Y = 0.30;
    public static final double SPLASH_POTION_FRIENDLY_SAFE_RADIUS = 4.5;
    public static final double PIERCING_OVERPENETRATION_BLOCKS = 10.0;
    public static final float MULTISHOT_SPREAD_DEG = 10.0F;
    private static final float LOOPING_ANIM_TTL_SEC = 2.5F;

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
        NONE(0.0, 0.0),
        TACZ_GUN(TaczCompanionBridge.DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK,
                TaczCompanionBridge.DEFAULT_BULLET_GRAVITY_PER_TICK_SQ),
        CROSSBOW(CROSSBOW_PROJECTILE_SPEED, ARROW_GRAVITY),
        BOW(BOW_PROJECTILE_SPEED, ARROW_GRAVITY),
        TRIDENT(TRIDENT_PROJECTILE_SPEED, TRIDENT_GRAVITY),
        SPLASH_POTION(SPLASH_POTION_PROJECTILE_SPEED, POTION_GRAVITY),
        SNOWBALL(SNOWBALL_PROJECTILE_SPEED, THROWABLE_GRAVITY),
        EGG(SNOWBALL_PROJECTILE_SPEED, THROWABLE_GRAVITY);

        private final double defaultSpeed;
        private final double defaultGravity;

        RangedWeaponKind(double defaultSpeed, double defaultGravity) {
            this.defaultSpeed = defaultSpeed;
            this.defaultGravity = defaultGravity;
        }

        public double defaultSpeed() {
            return defaultSpeed;
        }

        public double defaultGravity() {
            return defaultGravity;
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
        public static LineOfSightResult clearLine() {
            return new LineOfSightResult(true, false, false, "");
        }

        public static LineOfSightResult wall(String blockName) {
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
        public static RangedLoadout none() {
            return new RangedLoadout(RangedWeaponKind.NONE, -1, -1, false, 0, "", "No ranged weapon/ammo");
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
        int phaseTicks = 0;
        int cooldownTicks = 0;
        int strafeFlipTicks = 0;
        boolean strafeRight = true;
        boolean usingRanged = false;
        String lastSyncedAnim = "";
        long lastAnimTick = -100L;
    }

    // -------------------------------------------------------------------------
    // 1. Ballistic Aiming Math (Pure Static & Unit-Testable)
    // -------------------------------------------------------------------------

    /**
     * Computes gravity-compensated Minecraft pitch and target-velocity-leading yaw for any
     * projectile speed and per-tick gravity acceleration.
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
        if (!Double.isFinite(shooterX) || !Double.isFinite(shooterY) || !Double.isFinite(shooterZ)
                || !Double.isFinite(targetX) || !Double.isFinite(targetY) || !Double.isFinite(targetZ)) {
            return BallisticAim.invalid(0.0, 0.0, 0.0);
        }
        double speed = Double.isFinite(projectileSpeed) ? Math.max(0.25, projectileSpeed) : BOW_PROJECTILE_SPEED;
        double g = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : ARROW_GRAVITY;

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

        // Exact discrete Minecraft projectile physics (pos += vel; vel = vel * drag; vel.y -= g):
        //   S(t) = (1 - d^t) / (1 - d)   (when d < 1), or S(t) = t (when d == 1)
        //   X(t) = vx0 * S(t), Z(t) = vz0 * S(t)
        //   Y(t) = vy0 * S(t) - (g / (1 - d)) * (t - S(t))
        // Solving for launch velocity (vx0, vy0, vz0) hitting predicted target at flight time t
        // yields sub-centimeter accuracy across bows, crossbows, tridents, throwables, and firearms.
        double drag = speed >= 6.0 ? 0.995 : 0.99;
        double oneMinusDrag = 1.0 - drag;
        double flightTicks = clamp(rawDist / speed, 0.25, MAX_LEAD_TICKS);

        double predX = targetX;
        double predY = targetY;
        double predZ = targetZ;
        double dx = rawDx;
        double dy = rawDy;
        double dz = rawDz;
        double vx0 = rawDx / rawDist * speed;
        double vy0 = rawDy / rawDist * speed;
        double vz0 = rawDz / rawDist * speed;
        boolean unreachable = false;

        for (int iter = 0; iter < 6; iter++) {
            predX = targetX + vx * flightTicks;
            // Damp vertical velocity lead so jumping/knocked-back targets are not overshot.
            predY = targetY + vy * 0.45 * flightTicks;
            predZ = targetZ + vz * flightTicks;

            dx = predX - shooterX;
            dy = predY - shooterY;
            dz = predZ - shooterZ;

            double t = Math.max(0.1, flightTicks);
            double s = (1.0 - Math.pow(drag, t)) / oneMinusDrag;
            double gravDrop = g > 1.0e-7 ? (g / oneMinusDrag) * (t - s) : 0.0;
            double reqDx = dx;
            double reqDy = dy + gravDrop;
            double reqDz = dz;
            double reqDist = Math.sqrt(reqDx * reqDx + reqDy * reqDy + reqDz * reqDz);

            // Update flight time toward exact root: S(t_next) = reqDist / speed -> t_next = ln(1 - reqDist*(1-d)/speed) / ln(d)
            double arg = 1.0 - (reqDist * oneMinusDrag) / speed;
            if (arg <= 0.05) {
                unreachable = true;
                break;
            }
            double nextT = clamp(Math.log(arg) / Math.log(drag), 0.1, MAX_LEAD_TICKS);
            double sNext = (1.0 - Math.pow(drag, nextT)) / oneMinusDrag;
            double gravDropNext = g > 1.0e-7 ? (g / oneMinusDrag) * (nextT - sNext) : 0.0;
            vx0 = dx / sNext;
            vy0 = (dy + gravDropNext) / sNext;
            vz0 = dz / sNext;
            if (Math.abs(nextT - flightTicks) < 1.0e-4) {
                flightTicks = nextT;
                break;
            }
            flightTicks = nextT;
        }

        double horizVel;
        double thetaRad;
        if (unreachable) {
            // Target beyond theoretical max range for this velocity -> optimal 45-degree launch.
            double horiz = Math.hypot(dx, dz);
            thetaRad = horiz < 1.0e-4 ? (dy >= 0.0 ? Math.toRadians(89.0) : Math.toRadians(-89.0)) : Math.PI * 0.25;
        } else {
            horizVel = Math.hypot(vx0, vz0);
            thetaRad = horizVel < 1.0e-6
                    ? (vy0 >= 0.0 ? Math.toRadians(89.0) : Math.toRadians(-89.0))
                    : Math.atan2(vy0, horizVel);
        }

        float yawDeg = wrapDegrees((float) Math.toDegrees(Math.atan2(-dx, dz)));
        float pitchDeg = (float) clamp(-Math.toDegrees(thetaRad), -89.0, 89.0);
        if (!Float.isFinite(yawDeg) || !Float.isFinite(pitchDeg)) {
            return BallisticAim.invalid(targetX, targetY, targetZ);
        }
        return new BallisticAim(yawDeg, pitchDeg, rawDist, flightTicks, predX, predY, predZ, true);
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
     * center (~65% height) using target's live velocity.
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
        Vec3 eye = companion.getEyePosition();
        Vec3 aimPoint = targetAimPoint(target);
        double speed = projectileSpeed > 0.0 ? projectileSpeed
                : (weaponKind != null ? weaponKind.defaultSpeed() : BOW_PROJECTILE_SPEED);
        double gravity = gravityPerTickSq >= 0.0 ? gravityPerTickSq
                : (weaponKind != null ? weaponKind.defaultGravity() : ARROW_GRAVITY);
        return computeBallisticAim(eye, aimPoint, target.getDeltaMovement(), speed, gravity);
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
     * Strict friendly-fire target guard: returns {@code true} if {@code candidate} MUST NEVER be
     * shot (self, companion's owner / Kaira666, any {@link Player}, any {@link OalgoCompanionEntity},
     * or any tamed pet — aligned with {@link CompanionMeleeCombat#isProtectedTarget}).
     */
    public static boolean isProtectedTarget(OalgoCompanionEntity companion, Entity candidate) {
        if (companion == null || candidate == null) {
            return true;
        }
        if (candidate == companion
                || companion.isOwner(candidate)
                || candidate instanceof Player
                || candidate instanceof OalgoCompanionEntity) {
            return true;
        }
        return candidate instanceof TamableAnimal tamable && tamable.isTame();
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
     * plus inflated bounding-box checks along both the direct line and ballistic arc midpoint.
     */
    public static LineOfSightResult checkLineOfSight(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            BallisticAim aim
    ) {
        if (level == null || companion == null || target == null || !target.isAlive()) {
            return LineOfSightResult.wall("invalid_target");
        }
        if (isProtectedTarget(companion, target)) {
            return LineOfSightResult.friendly(target.getName().getString());
        }

        Vec3 eye = companion.getEyePosition();
        Vec3 targetPos = (aim != null && aim.valid())
                ? new Vec3(aim.predictedX(), aim.predictedY(), aim.predictedZ())
                : targetAimPoint(target);

        // Compute parabolic arc midpoint for lobbed projectiles so low ceilings/arches are detected.
        double dist = eye.distanceTo(targetPos);
        Vec3 arcMid = null;
        if (aim != null && aim.valid() && dist > 6.0) {
            Vec3 launchDir = aim.directionVector();
            double halfDist = dist * 0.5;
            double midPitchY = eye.y + launchDir.y * halfDist;
            double straightMidY = (eye.y + targetPos.y) * 0.5;
            double apexY = Math.max(straightMidY, (midPitchY + straightMidY) * 0.5);
            if (apexY - straightMidY > 0.45) {
                arcMid = new Vec3((eye.x + targetPos.x) * 0.5, apexY, (eye.z + targetPos.z) * 0.5);
            }
        }

        // 1. Block obstruction check via ClipContext.Block.COLLIDER.
        if (isSegmentBlockedByWall(level, companion, eye, targetPos, dist)) {
            return LineOfSightResult.wall("wall");
        }
        if (arcMid != null) {
            double seg1Dist = eye.distanceTo(arcMid);
            if (isSegmentBlockedByWall(level, companion, eye, arcMid, seg1Dist + 0.25)) {
                return LineOfSightResult.wall("ceiling");
            }
        }

        // 2. Strict friendly-fire entity corridor guard (owner Kaira666, players, companions, owner pets).
        AABB corridor = new AABB(eye, targetPos).inflate(1.4, 1.4, 1.4);
        if (arcMid != null) {
            corridor = corridor.minmax(new AABB(arcMid, arcMid).inflate(1.4));
        }
        List<Entity> protectedEntities = level.getEntities(companion, corridor,
                e -> e.isAlive() && e != target && isProtectedTarget(companion, e));
        for (Entity ally : protectedEntities) {
            AABB box = ally.getBoundingBox().inflate(FRIENDLY_FIRE_MARGIN_XZ, FRIENDLY_FIRE_MARGIN_Y, FRIENDLY_FIRE_MARGIN_XZ);
            if (segmentIntersectsBox(eye.x, eye.y, eye.z, targetPos.x, targetPos.y, targetPos.z,
                    box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ)) {
                return LineOfSightResult.friendly(ally.getName().getString());
            }
            if (arcMid != null) {
                if (segmentIntersectsBox(eye.x, eye.y, eye.z, arcMid.x, arcMid.y, arcMid.z,
                        box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ)
                        || segmentIntersectsBox(arcMid.x, arcMid.y, arcMid.z, targetPos.x, targetPos.y, targetPos.z,
                        box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ)) {
                    return LineOfSightResult.friendly(ally.getName().getString());
                }
            }
        }

        return LineOfSightResult.clearLine();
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
        for (Entity ally : allies) {
            AABB allyBox = ally.getBoundingBox().inflate(
                    FRIENDLY_FIRE_MARGIN_XZ, FRIENDLY_FIRE_MARGIN_Y, FRIENDLY_FIRE_MARGIN_XZ);
            if (segmentIntersectsBox(origin.x, origin.y, origin.z, rayEnd.x, rayEnd.y, rayEnd.z,
                    allyBox.minX, allyBox.minY, allyBox.minZ, allyBox.maxX, allyBox.maxY, allyBox.maxZ)) {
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
        // Fast-path reject before scanning inventory or raycasting when out of auto-ranged distance band.
        if (!isForcedRanged) {
            if (dist > MAX_RANGED_DISTANCE || dist < MELEE_SWITCH_DISTANCE) {
                return false;
            }
            RangedState st = STATES.get(companion.getUUID());
            if (dist < RANGED_ENGAGE_MIN_DISTANCE && (st == null || !st.usingRanged)) {
                return false;
            }
        }
        RangedLoadout loadout = inspectRangedLoadout(companion, "auto");
        if (!loadout.isUsable()) {
            return false;
        }
        boolean los = hasClearLineOfSight(level, companion, target, null);
        RangedState st = STATES.get(companion.getUUID());
        boolean wasRanged = st != null && st.usingRanged;
        CombatDecision dec = decideCombatMode(style, dist, true, los, wasRanged);
        return dec == CombatDecision.RANGED
                || (dec == CombatDecision.HOLD_FIRE && isForcedRanged);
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

    private static RangedLoadout inspectRangedLoadoutInternal(
            OalgoCompanionEntity companion,
            String preferredWeapon,
            TaczCompanionBridge.TaczGunInfo[] taczInfoOut,
            LivingEntity target
    ) {
        if (companion == null) {
            return RangedLoadout.none();
        }
        String pref = normalizeWeaponPref(preferredWeapon);
        CompanionInventory inv = companion.getInventory();

        // 1. TaCZ Firearms (single-pass findBestTaczGun avoids redundant 37-slot ammo scans)
        if ("auto".equals(pref) || "tacz".equals(pref)) {
            TaczCompanionBridge.TaczGunSlot bestTacz = TaczCompanionBridge.findBestTaczGun(companion);
            if (bestTacz.found()) {
                TaczCompanionBridge.TaczGunInfo info = bestTacz.info();
                if (info.canFireOrReload()) {
                    if (taczInfoOut != null && taczInfoOut.length > 0) {
                        taczInfoOut[0] = info;
                    }
                    ItemStack gunStack = inv.getItem(bestTacz.slot());
                    int totalAmmo = info.ammoInMag() + (info.bulletInBarrel() ? 1 : 0) + info.inventoryAmmo();
                    return new RangedLoadout(RangedWeaponKind.TACZ_GUN, bestTacz.slot(), -1, false, totalAmmo,
                            info.gunId().isEmpty() ? itemIdOf(gunStack) : info.gunId(),
                            "TaCZ " + info.gunType() + " (mag=" + info.ammoInMag() + ", reserve=" + info.inventoryAmmo() + ")");
                }
            }
            if ("tacz".equals(pref)) {
                return RangedLoadout.none();
            }
        }

        // 2. Crossbow (charged OR arrows available)
        if ("auto".equals(pref) || "crossbow".equals(pref)) {
            RangedLoadout cb = findCrossbowLoadout(inv);
            if (cb.isUsable()) {
                return cb;
            }
            if ("crossbow".equals(pref)) {
                return RangedLoadout.none();
            }
        }

        // 3. Bow (arrows available OR Infinity enchantment)
        if ("auto".equals(pref) || "bow".equals(pref)) {
            RangedLoadout bow = findBowLoadout(inv);
            if (bow.isUsable()) {
                return bow;
            }
            if ("bow".equals(pref)) {
                return RangedLoadout.none();
            }
        }

        // 4. Trident (prefers Loyalty)
        if ("auto".equals(pref) || "trident".equals(pref)) {
            RangedLoadout trident = findTridentLoadout(inv);
            if (trident.isUsable()) {
                return trident;
            }
            if ("trident".equals(pref)) {
                return RangedLoadout.none();
            }
        }

        // 5. Harmful Splash Potion fallback (skips Harming/Poison against undead targets!)
        if ("auto".equals(pref) || "potion".equals(pref)) {
            RangedLoadout pot = findHarmfulSplashPotionLoadout(inv, target);
            if (pot.isUsable()) {
                return pot;
            }
            if ("potion".equals(pref)) {
                return RangedLoadout.none();
            }
        }

        // 6. Snowball / Egg fallback
        if ("auto".equals(pref) || "snowball".equals(pref)) {
            RangedLoadout sb = findSimpleThrowableLoadout(inv, RangedWeaponKind.SNOWBALL);
            if (sb.isUsable()) {
                return sb;
            }
            if ("snowball".equals(pref)) {
                return RangedLoadout.none();
            }
        }
        if ("auto".equals(pref) || "egg".equals(pref)) {
            RangedLoadout egg = findSimpleThrowableLoadout(inv, RangedWeaponKind.EGG);
            if (egg.isUsable()) {
                return egg;
            }
        }

        return RangedLoadout.none();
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
        RangedLoadout loadout = inspectRangedLoadoutInternal(companion, preferredWeapon, taczInfoOut, target);
        if (!loadout.isUsable()) {
            return loadout;
        }
        int hotbarSlot = bringSlotToMainHand(companion, loadout.weaponSlot());
        return new RangedLoadout(
                loadout.kind(), hotbarSlot, loadout.ammoSlot(),
                loadout.infiniteAmmo(), loadout.ammoCount(), loadout.weaponId(), loadout.detail()
        );
    }

    /**
     * Reads an enchantment level from {@link DataComponents#ENCHANTMENTS} by case-insensitive key
     * suffix (e.g. {@code "power"}, {@code "flame"}, {@code "punch"}, {@code "infinity"},
     * {@code "piercing"}, {@code "multishot"}, {@code "quick_charge"}, {@code "loyalty"}).
     */
    public static int getEnchantmentLevel(ItemStack stack, String enchantmentToken) {
        if (stack == null || stack.isEmpty() || enchantmentToken == null || enchantmentToken.isBlank()) {
            return 0;
        }
        ItemEnchantments ench = stack.get(DataComponents.ENCHANTMENTS);
        if (ench == null || ench.isEmpty()) {
            return 0;
        }
        String target = enchantmentToken.trim().toLowerCase(Locale.ROOT);
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            String key = entry.getKey().getRegisteredName().toLowerCase(Locale.ROOT);
            if (key.equals(target) || key.endsWith(":" + target)) {
                return entry.getIntValue();
            }
        }
        return 0;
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
        if (state.cooldownTicks > 0) {
            state.cooldownTicks--;
        }

        TaczCompanionBridge.TaczGunInfo[] taczInfoBox = new TaczCompanionBridge.TaczGunInfo[1];
        RangedLoadout loadout = equipBestRangedWeaponInternal(companion, preferredWeapon, taczInfoBox, target);
        if (!loadout.isUsable()) {
            state.usingRanged = false;
            state.phase = ActionPhase.IDLE;
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "No ranged weapon with ammo available");
        }

        double dist = companion.distanceTo(target);
        if (dist > MAX_RANGED_DISTANCE) {
            CompanionPathNavigator.moveToEntity(companion, target, 1.25);
            return new RangedStepResult(false, StepStatus.OUT_OF_RANGE, loadout.kind(), loadout.weaponId(), "",
                    0, loadout.ammoCount(), null, "Target beyond ranged max distance");
        }

        // Reuse the already-inspected TaCZ GunInfo (zero redundant reflection/slot scans this tick!).
        double speed = loadout.kind().defaultSpeed();
        double gravity = loadout.kind().defaultGravity();
        TaczCompanionBridge.TaczGunInfo taczInfo = taczInfoBox[0];
        if (loadout.kind() == RangedWeaponKind.TACZ_GUN && taczInfo != null && taczInfo.valid()) {
            speed = taczInfo.bulletSpeedBlocksPerTick();
            gravity = taczInfo.bulletGravityPerTickSq();
        }

        BallisticAim aim = computeBallisticAim(companion, target, loadout.kind(), speed, gravity);
        if (!aim.valid()) {
            return new RangedStepResult(false, StepStatus.FAILED, loadout.kind(), loadout.weaponId(), "",
                    0, loadout.ammoCount(), aim, "Ballistic aim solution invalid");
        }

        applyCompanionLook(companion, aim, target);
        LineOfSightResult los = checkLineOfSight(level, companion, target, aim);
        if (!los.clear()) {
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
            trySafeKiteBack(level, companion, target);
        } else {
            CompanionPathNavigator.stop(companion);
        }

        state.usingRanged = true;
        CompanionAutoEmoteController.notifyCombatAction(companion);

        return switch (loadout.kind()) {
            case TACZ_GUN -> stepTaczFirearm(level, companion, target, loadout, aim, state, false, taczInfo);
            case BOW -> stepBow(level, companion, loadout, aim, state, false);
            case CROSSBOW -> stepCrossbow(level, companion, target, loadout, aim, state, false);
            case TRIDENT -> stepTrident(level, companion, loadout, aim, state, false);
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

        TaczCompanionBridge.TaczGunInfo[] taczInfoBox = new TaczCompanionBridge.TaczGunInfo[1];
        RangedLoadout loadout = equipBestRangedWeaponInternal(companion, preferredWeapon, taczInfoBox, target);
        if (!loadout.isUsable()) {
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "", 0, 0, null,
                    "No ranged weapon with ammo available");
        }

        double speed = loadout.kind().defaultSpeed();
        double gravity = loadout.kind().defaultGravity();
        TaczCompanionBridge.TaczGunInfo taczInfo = taczInfoBox[0];
        if (loadout.kind() == RangedWeaponKind.TACZ_GUN && taczInfo != null && taczInfo.valid()) {
            speed = taczInfo.bulletSpeedBlocksPerTick();
            gravity = taczInfo.bulletGravityPerTickSq();
        }

        BallisticAim aim = computeBallisticAim(companion, target, loadout.kind(), speed, gravity);
        if (!aim.valid()) {
            return new RangedStepResult(false, StepStatus.FAILED, loadout.kind(), loadout.weaponId(), "",
                    0, loadout.ammoCount(), aim, "Ballistic aim solution invalid");
        }

        applyCompanionLook(companion, aim, target);
        LineOfSightResult los = checkLineOfSight(level, companion, target, aim);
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

        RangedState state = STATES.computeIfAbsent(companion.getUUID(), k -> new RangedState());
        state.usingRanged = true;
        CompanionAutoEmoteController.notifyCombatAction(companion);

        return switch (loadout.kind()) {
            case TACZ_GUN -> stepTaczFirearm(level, companion, target, loadout, aim, state, true, taczInfo);
            case BOW -> stepBow(level, companion, loadout, aim, state, true);
            case CROSSBOW -> stepCrossbow(level, companion, target, loadout, aim, state, true);
            case TRIDENT -> stepTrident(level, companion, loadout, aim, state, true);
            case SPLASH_POTION -> stepSplashPotion(level, companion, target, loadout, aim, state, true);
            case SNOWBALL, EGG -> stepSimpleThrowable(level, companion, loadout, aim, state, true);
            default -> new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.NONE, "", "",
                    0, 0, aim, "No ranged weapon available");
        };
    }

    /**
     * Lightweight tick hook advancing any in-progress TaCZ reload/bolt cycle when idle between shots.
     */
    public static void tickIdleReloads(ServerLevel level, OalgoCompanionEntity companion) {
        if (level != null && companion != null) {
            TaczCompanionBridge.tickActiveGunState(companion, level);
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
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        ItemStack bowStack = companion.getInventory().getMainHand();
        if (bowStack.isEmpty() || !(bowStack.getItem() instanceof BowItem)) {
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
        }

        // Release full-power arrow!
        boolean hasInfinity = getEnchantmentLevel(bowStack, "infinity") > 0;
        int arrowSlot = findArrowSlot(companion.getInventory());
        ItemStack ammoStack;
        if (arrowSlot >= 0) {
            ammoStack = companion.getInventory().getItem(arrowSlot);
        } else if (arrowSlot == -2) {
            ammoStack = companion.getInventory().getOffHand();
        } else if (hasInfinity) {
            ammoStack = new ItemStack(Items.ARROW);
        } else {
            state.phase = ActionPhase.IDLE;
            return new RangedStepResult(false, StepStatus.NO_WEAPON_OR_AMMO, RangedWeaponKind.BOW,
                    loadout.weaponId(), "", 0, 0, aim, "Out of arrows");
        }

        ItemStack singleArrow = ammoStack.copyWithCount(1);
        boolean infiniteNormalArrow = hasInfinity && singleArrow.is(Items.ARROW);
        AbstractArrow arrow = createServerArrow(level, companion, bowStack, singleArrow, true, infiniteNormalArrow);
        Vec3 dir = aim.directionVector();
        Projectile.spawnProjectile(arrow, level, singleArrow, proj -> {
            proj.shoot(dir.x, dir.y, dir.z, (float) BOW_PROJECTILE_SPEED, 0.65F);
            applyExplicitFlameFallback(bowStack, proj);
        });

        if (!infiniteNormalArrow) {
            consumeAmmoSlot(companion.getInventory(), arrowSlot, 1);
        }
        damageHeldWeapon(companion, bowStack, 1);
        companion.syncEquipmentFromInventory();

        float pitch = 1.0F / (companion.getRandom().nextFloat() * 0.4F + 1.2F) + 0.5F;
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.ARROW_SHOOT, SoundSource.NEUTRAL, 1.0F, pitch);

        state.phase = ActionPhase.IDLE;
        state.phaseTicks = 0;
        state.cooldownTicks = BOW_POST_SHOT_COOLDOWN_TICKS;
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
            int arrowSlot = findArrowSlot(companion.getInventory());
            if (arrowSlot == -1) {
                state.phase = ActionPhase.IDLE;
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

        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.CROSSBOW_SHOOT, SoundSource.NEUTRAL, 1.0F, 1.0F);
        state.phase = ActionPhase.IDLE;
        state.phaseTicks = 0;
        state.cooldownTicks = CROSSBOW_POST_SHOT_COOLDOWN_TICKS;
        syncRangedAnimation(companion, state, ANIM_CROSSBOW_AIM_FIRE, 1.0F, 0.08F, false, aim);

        return new RangedStepResult(true, StepStatus.FIRED, RangedWeaponKind.CROSSBOW,
                loadout.weaponId(), ANIM_CROSSBOW_AIM_FIRE, spawned, countArrows(companion.getInventory()),
                aim, "Fired " + spawned + " crossbow bolt(s)");
    }

    private static RangedStepResult stepTrident(
            ServerLevel level,
            OalgoCompanionEntity companion,
            RangedLoadout loadout,
            BallisticAim aim,
            RangedState state,
            boolean immediateShot
    ) {
        ItemStack tridentStack = companion.getInventory().getMainHand();
        if (tridentStack.isEmpty() || !(tridentStack.getItem() instanceof TridentItem)) {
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
        }

        boolean hasLoyalty = getEnchantmentLevel(tridentStack, "loyalty") > 0;
        ItemStack thrownCopy = tridentStack.copyWithCount(1);
        Vec3 dir = aim.directionVector();
        ThrownTrident trident = new ThrownTrident(level, companion, thrownCopy);
        trident.pickup = hasLoyalty ? AbstractArrow.Pickup.DISALLOWED : AbstractArrow.Pickup.ALLOWED;
        Projectile.spawnProjectile(trident, level, thrownCopy,
                proj -> proj.shoot(dir.x, dir.y, dir.z, (float) TRIDENT_PROJECTILE_SPEED, 0.7F));

        if (hasLoyalty) {
            // Retain Loyalty trident in companion inventory (PathfinderMob cannot trigger Player.tryPickup)
            // with normal durability wear and a realistic return cooldown.
            damageHeldWeapon(companion, tridentStack, 1);
            state.cooldownTicks = TRIDENT_LOYALTY_COOLDOWN_TICKS;
        } else {
            companion.getInventory().removeItem(companion.getInventory().getSelectedHotbar(), 1);
            state.cooldownTicks = THROWABLE_COOLDOWN_TICKS;
        }
        companion.syncEquipmentFromInventory();

        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.TRIDENT_THROW.value(), SoundSource.NEUTRAL, 1.0F, 1.0F);
        state.phase = ActionPhase.IDLE;
        state.phaseTicks = 0;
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
        companion.swingForAttack(InteractionHand.MAIN_HAND);
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.SPLASH_POTION_THROW, SoundSource.NEUTRAL, 0.65F,
                0.4F / (companion.getRandom().nextFloat() * 0.4F + 0.8F));

        state.cooldownTicks = THROWABLE_COOLDOWN_TICKS;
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
        companion.swingForAttack(InteractionHand.MAIN_HAND);
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                isSnowball ? SoundEvents.SNOWBALL_THROW : SoundEvents.EGG_THROW,
                SoundSource.NEUTRAL, 0.5F, 0.4F / (companion.getRandom().nextFloat() * 0.4F + 0.8F));

        state.cooldownTicks = THROWABLE_COOLDOWN_TICKS;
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

    private static RangedLoadout findCrossbowLoadout(CompanionInventory inv) {
        int bestSlot = -1;
        double bestScore = 0.0;
        int arrowSlot = findArrowSlot(inv);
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
                    + getEnchantmentLevel(stack, "quick_charge") * 6.0;
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        if (bestSlot < 0) {
            return RangedLoadout.none();
        }
        ItemStack chosen = inv.getItem(bestSlot);
        boolean charged = CrossbowItem.isCharged(chosen);
        return new RangedLoadout(RangedWeaponKind.CROSSBOW, bestSlot, arrowSlot, false,
                totalArrows + (charged ? 1 : 0), itemIdOf(chosen),
                charged ? "Charged crossbow" : "Crossbow (" + totalArrows + " arrows)");
    }

    private static RangedLoadout findBowLoadout(CompanionInventory inv) {
        int bestSlot = -1;
        double bestScore = 0.0;
        boolean bestInfinity = false;
        int arrowSlot = findArrowSlot(inv);
        int totalArrows = countArrows(inv);

        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !(stack.getItem() instanceof BowItem)) {
                continue;
            }
            boolean infinity = getEnchantmentLevel(stack, "infinity") > 0;
            if (!infinity && arrowSlot == -1) {
                continue;
            }
            double score = 40.0
                    + getEnchantmentLevel(stack, "power") * 10.0
                    + getEnchantmentLevel(stack, "flame") * 8.0
                    + getEnchantmentLevel(stack, "punch") * 5.0
                    + (infinity ? 12.0 : 0.0);
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
                bestInfinity = infinity;
            }
        }
        if (bestSlot < 0) {
            return RangedLoadout.none();
        }
        ItemStack chosen = inv.getItem(bestSlot);
        return new RangedLoadout(RangedWeaponKind.BOW, bestSlot, arrowSlot, bestInfinity,
                bestInfinity ? Math.max(999, totalArrows) : totalArrows, itemIdOf(chosen),
                bestInfinity ? "Infinity bow" : "Bow (" + totalArrows + " arrows)");
    }

    private static RangedLoadout findTridentLoadout(CompanionInventory inv) {
        int bestSlot = -1;
        double bestScore = 0.0;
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
            double score = 30.0 + loyalty * 20.0 + impaling * 6.0;
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        if (bestSlot < 0) {
            return RangedLoadout.none();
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
     */
    private static int findArrowSlot(CompanionInventory inv) {
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty() && off.getItem() instanceof ArrowItem) {
            return -2;
        }
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (!stack.isEmpty() && stack.getItem() instanceof ArrowItem) {
                return i;
            }
        }
        return -1;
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
        double sideSign = state.strafeRight ? 1.0 : -1.0;
        double sx = (-dz / len) * sideSign * 2.5;
        double sz = (dx / len) * sideSign * 2.5;
        BlockPos dest = BlockPos.containing(companion.getX() + sx, companion.getY(), companion.getZ() + sz);
        if (isSafeDryStandSpot(level, dest)) {
            CompanionPathNavigator.moveTo(companion, dest.getX() + 0.5, dest.getY(), dest.getZ() + 0.5, 1.15, 1.0);
        }
    }

    private static void trySafeKiteBack(ServerLevel level, OalgoCompanionEntity companion, LivingEntity target) {
        double dx = companion.getX() - target.getX();
        double dz = companion.getZ() - target.getZ();
        double len = Math.hypot(dx, dz);
        if (len < 1.0e-4) {
            return;
        }
        double kx = companion.getX() + (dx / len) * 3.0;
        double kz = companion.getZ() + (dz / len) * 3.0;
        BlockPos dest = BlockPos.containing(kx, companion.getY(), kz);
        if (isSafeDryStandSpot(level, dest)) {
            CompanionPathNavigator.moveTo(companion, dest.getX() + 0.5, dest.getY(), dest.getZ() + 0.5, 1.18, 1.0);
        }
    }

    private static boolean isSafeDryStandSpot(ServerLevel level, BlockPos pos) {
        if (level == null || pos == null || !level.isLoaded(pos) || pos.getY() <= level.getMinY() + 2) {
            return false;
        }
        if (!level.getFluidState(pos).isEmpty() || !level.getFluidState(pos.below()).isEmpty()) {
            return false;
        }
        return !level.getBlockState(pos.below()).getCollisionShape(level, pos.below()).isEmpty()
                && level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()
                && level.getBlockState(pos.above()).getCollisionShape(level, pos.above()).isEmpty();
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
