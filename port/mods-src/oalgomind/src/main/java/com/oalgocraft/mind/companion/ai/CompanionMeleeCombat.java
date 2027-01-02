package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.ItemTags;
import net.minecraft.util.AbortableIterationConsumer;
import net.minecraft.util.Continuation;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Creeper;
import net.minecraft.world.entity.monster.CrossbowAttackMob;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.monster.RangedAttackMob;
import net.minecraft.world.entity.monster.Witch;
import net.minecraft.world.entity.monster.illager.Vindicator;
import net.minecraft.world.entity.monster.piglin.PiglinBrute;
import net.minecraft.world.entity.monster.skeleton.AbstractSkeleton;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.CrossbowItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.MaceItem;
import net.minecraft.world.item.ShieldItem;
import net.minecraft.world.item.TridentItem;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.Weapon;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.EnchantmentHelper;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.level.entity.EntityTypeTest;
import net.minecraft.world.level.entity.LevelEntityGetter;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.common.Tags;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Pure server-safe tactical Melee Combat Engine for {@link OalgoCompanionEntity}.
 * <p>
 * Responsibilities:
 * <ul>
 *   <li><b>Weapon &amp; Shield Auto-Equipment</b>: scans {@link CompanionInventory} for the
 *       highest-DPS melee weapon (vanilla &amp; modded swords/axes/tridents/hammers) into
 *       {@code MAIN_HAND} and the best shield ({@link ShieldItem}, {@link DataComponents#BLOCKS_ATTACKS},
 *       {@link Tags.Items#TOOLS_SHIELD}) into {@code OFF_HAND}, using zero-allocation ASCII token
 *       matching and a bounded {@link Item} metadata cache.</li>
 *   <li><b>Zero-Alloc Threat Prioritization &amp; Entity Filtering</b>: evaluates nearby hostiles
 *       directly via {@link LevelEntityGetter#get} with reusable {@link AbortableIterationConsumer}s,
 *       primitive scoring ({@link #scoreThreatPrimitive}), upper-bound LOS pruning, and strict
 *       owner/player/companion/pet protection without per-tick lists, streams, comparators, or
 *       temporary record allocations.</li>
 *   <li><b>Elevated Melee Combat Intelligence</b>: W-tap sprint-reset knockback &amp; sprint-released
 *       falling crits, precision shield-raise timing against swelling Creepers (respecting 5-tick
 *       block warm-up), Skeleton/Crossbow shot cycles, and axe shield-breakers (Vindicators, Piglin
 *       Brutes, {@link Weapon#disableBlockingForSeconds()}), archetype- &amp; cooldown-synced
 *       hazard-safe strafe spacing, and crisp melee animation hooks synced with FBXCraft v5/v6
 *       melee mocap clips &amp; {@link CompanionAnimationController#recommendedBlendSec}.</li>
 * </ul>
 * <p>
 * Strictly dedicated-server safe (zero client, {@code dev.fbxskins.*}, or {@code com.tacz.*} imports).
 * All pure scoring, classification, cooldown, shield, crit, strafe, and animation calculations are
 * static and unit-testable without Minecraft registry bootstrap.
 */
public final class CompanionMeleeCombat {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    // ---- Public Constants ----

    public static final double DEFAULT_COMBAT_RADIUS = 14.0;
    public static final double MAX_COMBAT_RADIUS = 48.0;
    public static final double DEFAULT_MELEE_REACH = 3.2;
    public static final double MAX_MELEE_REACH = 4.6;
    public static final double CREEPER_SAFE_SPACING = 5.5;
    public static final double CREEPER_STRIKE_SPACING = 3.8;
    public static final double AXE_SAFE_SPACING = 3.4;
    public static final double RANGED_PRESSURE_SPACING = 2.0;
    public static final int MIN_ATTACK_COOLDOWN_TICKS = 12;
    public static final int MAX_ATTACK_COOLDOWN_TICKS = 20;
    public static final int COMBO_RESET_TICKS = 60;
    public static final int MAX_PENDING_CRIT_WAIT_TICKS = 4;
    public static final int SHIELD_RAISE_DELAY_TICKS = 5;
    public static final int SHIELD_DISABLE_TICKS = 100;
    public static final int SPRINT_RESET_COOLDOWN_TICKS = 2;
    public static final float CREEPER_SHIELD_SWELL_THRESHOLD = 0.35F;
    public static final int SKELETON_SHIELD_DRAW_TICKS = 6;

    public static final String ANIM_SWORD_SLASH_1 = "combat_sword_slash_1";
    public static final String ANIM_SWORD_SLASH_2 = "combat_sword_slash_2";
    public static final String ANIM_SWORD_CLEAVE_3 = "combat_sword_cleave_3";
    public static final String ANIM_SWORD_LUNGE = "combat_sword_lunge";
    public static final String ANIM_AXE_SLAM = "combat_axe_slam";
    public static final String ANIM_SHIELD_BLOCK = "combat_shield_block";
    public static final String ANIM_SHIELD_BASH = "combat_shield_bash";
    public static final String ANIM_PARRY_DEFLECT = "combat_parry_deflect";
    public static final String ANIM_DODGE_ROLL = "combat_dodge_roll";
    public static final String ANIM_HIT_FLINCH = "combat_hit_flinch";
    public static final String ANIM_VICTORY_SALUTE = "combat_victory_salute";
    public static final String ANIM_LAYER_UPPER = "UPPER_BODY";
    public static final String ANIM_LAYER_FULL = "FULL_BODY";

    private static final int[] STRAFE_DY_ORDER = {0, 1, -1, -2};
    private static final double[] RETREAT_ANGLE_OFFSETS = {0.0, 35.0, -35.0, 70.0, -70.0};
    private static final double[] RETREAT_COS = new double[RETREAT_ANGLE_OFFSETS.length];
    private static final double[] RETREAT_SIN = new double[RETREAT_ANGLE_OFFSETS.length];

    static {
        for (int i = 0; i < RETREAT_ANGLE_OFFSETS.length; i++) {
            double rad = Math.toRadians(RETREAT_ANGLE_OFFSETS[i]);
            RETREAT_COS[i] = Math.cos(rad);
            RETREAT_SIN[i] = Math.sin(rad);
        }
    }

    private static final double BASE_UNARMED_DAMAGE = 1.0;
    private static final double BASE_ATTACK_SPEED = 4.0;
    private static final int LOADOUT_REFRESH_INTERVAL_TICKS = 20;
    private static final int SHIELD_SCAN_INTERVAL_TICKS = 4;
    private static final int SHIELD_MIN_HOLD_TICKS = 12;
    private static final int SHIELD_CREEPER_HOLD_TICKS = 16;
    private static final int SHIELD_ANIM_REFRESH_TICKS = 24;
    private static final float SHIELD_ANIM_TTL_SEC = 2.0F;
    private static final int CRIT_JUMP_COOLDOWN_TICKS = 26;
    private static final int OWNER_HURT_RECENT_TICKS = 120;
    private static final double SHIELD_CREEPER_SWELL_RANGE = 6.5;
    private static final double SHIELD_CREEPER_SWELL_RANGE_SQ = SHIELD_CREEPER_SWELL_RANGE * SHIELD_CREEPER_SWELL_RANGE;
    private static final double SHIELD_RANGED_AIM_RANGE = 16.0;
    private static final double SHIELD_RANGED_AIM_RANGE_SQ = SHIELD_RANGED_AIM_RANGE * SHIELD_RANGED_AIM_RANGE;
    private static final double AXE_THREAT_MELEE_RANGE = 4.4;
    private static final double AXE_THREAT_MELEE_RANGE_SQ = AXE_THREAT_MELEE_RANGE * AXE_THREAT_MELEE_RANGE;
    private static final float CRIT_DAMAGE_MULTIPLIER = 1.5F;
    private static final double SWEEP_CLEAVE_RADIUS = 2.2;
    private static final int SWEEP_MAX_EXTRA_TARGETS = 3;
    private static final double STRAFE_RADIAL_DEADBAND = 0.25;
    private static final int STRAFE_FLIP_COOLDOWN_TICKS = 10;
    private static final int DODGE_ROLL_COOLDOWN_TICKS = 44;
    private static final int RIPOSTE_WINDOW_TICKS = 14;
    private static final int TARGET_NAME_REFRESH_TICKS = 40;
    private static final int MAX_ITEM_META_CACHE = 2048;
    private static final int MAX_STATE_ENTRIES_BEFORE_PRUNE = 128;
    private static final long STALE_STATE_EVICT_NANOS = 300_000_000_000L; // 5 minutes

    private static final EntityTypeTest<Entity, LivingEntity> LIVING_ENTITY_TYPE_TEST =
            EntityTypeTest.forClass(LivingEntity.class);

    private static final ConcurrentHashMap<UUID, MeleeCombatState> STATES = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Item, CachedItemIdInfo> ITEM_ID_INFO_CACHE = new ConcurrentHashMap<>();
    private static final ThreadLocal<ScanScratch> SCAN_SCRATCH = ThreadLocal.withInitial(ScanScratch::new);

    // Pre-allocated static no-op / constant-detail results to avoid redundant hot-path allocations.
    private static final MeleeStepResult RESULT_INVALID_COMPANION = new MeleeStepResult(
            StepStatus.NO_TARGET, null, "", 0.0, 0.0F, false, false, 0, "", "Invalid companion");
    private static final MeleeStepResult RESULT_PASSIVE_SKIPPED = new MeleeStepResult(
            StepStatus.PASSIVE_SKIPPED, null, "", 0.0, 0.0F, false, false, 0, "", "Combat style is passive");
    private static final MeleeStepResult RESULT_NO_LIVING_TARGET = new MeleeStepResult(
            StepStatus.NO_TARGET, null, "", 0.0, 0.0F, false, false, 0, "", "No living target");

    // ---- Public Enums & Records ----

    /** Logical melee weapon category driving combo animations and attack pacing. */
    public enum MeleeWeaponClass {
        SWORD,
        AXE,
        HAMMER,
        TRIDENT,
        GENERIC_MELEE,
        UNARMED
    }

    /** Outcome of a single server-tick melee combat step. */
    public enum StepStatus {
        ATTACKED,
        CRIT_ATTACKED,
        APPROACHING,
        STRAFING,
        BLOCKING,
        RETREATING_CREEPER,
        TARGET_DEFEATED,
        NO_TARGET,
        PASSIVE_SKIPPED,
        PROTECTED_TARGET
    }

    /** Tactical shield-raise decision across Creepers, Skeletons/Crossbows, and Axe shield-breakers. */
    public enum ShieldDecision {
        LOWER,
        RAISE_CREEPER,
        RAISE_RANGED,
        RAISE_DEFENSIVE,
        AVOID_AXE_DISABLE,
        SHIELD_DISABLED;

        public boolean shouldRaise() {
            return this == RAISE_CREEPER || this == RAISE_RANGED || this == RAISE_DEFENSIVE;
        }
    }

    /** Tactical sprint-reset &amp; falling-crit state decision for melee strikes and approaches. */
    public enum SprintCritAction {
        NONE,
        SPRINT_APPROACH,
        SPRINT_RESET_HOLD,
        INITIATE_CRIT_JUMP,
        WAIT_CRIT_APEX,
        EXECUTE_FALLING_CRIT,
        EXECUTE_SPRINT_STRIKE
    }

    /** Summary of the equipped melee weapon + offhand shield loadout. */
    public record LoadoutResult(
            boolean weaponEquipped,
            int mainHandSlot,
            String weaponId,
            MeleeWeaponClass weaponClass,
            double estimatedDps,
            int attackCooldownTicks,
            boolean shieldEquipped,
            String shieldId
    ) {
        public static final LoadoutResult UNARMED = new LoadoutResult(
                false, -1, "", MeleeWeaponClass.UNARMED,
                BASE_UNARMED_DAMAGE * BASE_ATTACK_SPEED, MIN_ATTACK_COOLDOWN_TICKS, false, "");

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("weaponEquipped", weaponEquipped);
            o.addProperty("mainHandSlot", mainHandSlot);
            o.addProperty("weaponId", weaponId != null ? weaponId : "");
            o.addProperty("weaponClass", weaponClass != null ? weaponClass.name() : MeleeWeaponClass.UNARMED.name());
            o.addProperty("estimatedDps", round2(estimatedDps));
            o.addProperty("attackCooldownTicks", attackCooldownTicks);
            o.addProperty("shieldEquipped", shieldEquipped);
            o.addProperty("shieldId", shieldId != null ? shieldId : "");
            return o;
        }
    }

    /** Pure-Java snapshot of all threat signals used by {@link #scoreThreat(ThreatFactors)}. */
    public record ThreatFactors(
            String entityTypeId,
            boolean isEnemy,
            boolean attackingOwner,
            boolean recentlyHurtOwner,
            boolean attackingCompanion,
            boolean isCreeper,
            boolean creeperSwelling,
            boolean isRangedHostile,
            boolean isWitch,
            boolean isBossOrElite,
            double distToOwner,
            double distToCompanion,
            double healthRatio,
            boolean hasLineOfSight
    ) {
        public ThreatFactors {
            entityTypeId = entityTypeId == null ? "" : entityTypeId;
            distToOwner = Double.isFinite(distToOwner) ? Math.max(0.0, distToOwner) : 999.0;
            distToCompanion = Double.isFinite(distToCompanion) ? Math.max(0.0, distToCompanion) : 999.0;
            healthRatio = Double.isFinite(healthRatio) ? Math.max(0.0, Math.min(1.0, healthRatio)) : 1.0;
        }
    }

    /** Structured outcome of {@link #executeMeleeStep}. */
    public record MeleeStepResult(
            StepStatus status,
            UUID targetUuid,
            String targetName,
            double distance,
            float damageDealt,
            boolean criticalHit,
            boolean shieldBlocking,
            int comboStep,
            String animationId,
            String detail
    ) {
        public boolean isActionTaken() {
            return status == StepStatus.ATTACKED
                    || status == StepStatus.CRIT_ATTACKED
                    || status == StepStatus.BLOCKING
                    || status == StepStatus.APPROACHING
                    || status == StepStatus.STRAFING
                    || status == StepStatus.RETREATING_CREEPER
                    || status == StepStatus.TARGET_DEFEATED;
        }

        public boolean isTargetDead() {
            return status == StepStatus.TARGET_DEFEATED;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("status", status != null ? status.name() : StepStatus.NO_TARGET.name());
            if (targetUuid != null) {
                o.addProperty("targetUuid", targetUuid.toString());
            }
            o.addProperty("targetName", targetName != null ? targetName : "");
            o.addProperty("distance", round2(distance));
            o.addProperty("damageDealt", round2(damageDealt));
            o.addProperty("criticalHit", criticalHit);
            o.addProperty("shieldBlocking", shieldBlocking);
            o.addProperty("comboStep", comboStep);
            o.addProperty("animationId", animationId != null ? animationId : "");
            o.addProperty("detail", detail != null ? detail : "");
            return o;
        }
    }

    private record CachedItemIdInfo(
            String id,
            MeleeWeaponClass idClass,
            boolean isShieldId,
            boolean isRangedId,
            boolean isMiningUtilityId,
            boolean isAxeId,
            boolean isTotemId,
            double heuristicDps
    ) {
        static final CachedItemIdInfo EMPTY = new CachedItemIdInfo(
                "", MeleeWeaponClass.UNARMED, false, false, false, false, false, 0.0);
    }

    private static final class MeleeCombatState {
        int attackCooldownTicks = 0;
        int comboStep = 0;
        long lastHitGameTick = -1000L;
        int strafeDir = 1;
        int strafeTimerTicks = 30;
        int strafeFlipCooldownTicks = 0;
        int shieldHoldTicks = 0;
        int shieldAnimRefreshTicks = 0;
        int shieldScanCooldown = 0;
        int shieldDisabledTicks = 0;
        boolean shieldBlocking = false;
        boolean cachedSecondaryShieldThreat = false;
        UUID cachedSecondaryThreatUuid = null;
        boolean cachedSecondaryAxeThreat = false;
        int critJumpCooldownTicks = 0;
        boolean pendingCritStrike = false;
        int pendingCritTicks = 0;
        int sprintResetTicks = 0;
        boolean wasSprintApproaching = false;
        int dodgeRollCooldownTicks = 0;
        int riposteWindowTicks = 0;
        int lastFlinchHurtTimestamp = -1;
        long lastFlinchTick = -1000L;
        long lastParryTick = -1000L;
        int loadoutRefreshTicks = 0;
        LoadoutResult cachedLoadout = LoadoutResult.UNARMED;
        String activeCombatAnim = "";
        UUID lastTargetUuid = null;
        String cachedTargetName = "";
        int targetNameRefreshTicks = 0;
        volatile long lastUsedNanos = System.nanoTime();

        // Reusable per-companion scratch storage (0 B/tick for strafe/retreat/crit ground probes).
        final double[] strafeOut = new double[3];
        final double[] safeMoveOut = new double[3];
        final BlockPos.MutableBlockPos probePos = new BlockPos.MutableBlockPos();
        final BlockPos.MutableBlockPos candPos = new BlockPos.MutableBlockPos();
        final BlockPos.MutableBlockPos midPos = new BlockPos.MutableBlockPos();
        final BlockPos.MutableBlockPos checkPos = new BlockPos.MutableBlockPos();
    }

    /**
     * Thread-local zero-alloc entity-scan scratchpad. Every consumer MUST be reset in a
     * {@code finally} block immediately after {@link LevelEntityGetter#get} returns so no
     * {@link Entity} or {@link ServerLevel} references are ever retained across ticks.
     */
    private static final class ScanScratch {
        final TargetSelectorConsumer targetSelector = new TargetSelectorConsumer();
        final ShieldThreatConsumer shieldThreat = new ShieldThreatConsumer();
        final OtherHostileConsumer otherHostile = new OtherHostileConsumer();
        final CleaveCollectorConsumer cleaveCollector = new CleaveCollectorConsumer();
    }

    private static final class TargetSelectorConsumer implements AbortableIterationConsumer<LivingEntity> {
        OalgoCompanionEntity companion;
        LivingEntity owner;
        boolean ownerSameDim;
        UUID companionUuid;
        UUID ownerUuid;
        double compX;
        double compY;
        double compZ;
        double ownerX;
        double ownerY;
        double ownerZ;
        LivingEntity best;
        double bestScore;

        void begin(
                OalgoCompanionEntity companion,
                LivingEntity owner,
                boolean ownerSameDim,
                LivingEntity initialBest,
                double initialBestScore
        ) {
            this.companion = companion;
            this.owner = owner;
            this.ownerSameDim = ownerSameDim;
            this.companionUuid = companion.getUUID();
            this.ownerUuid = ownerSameDim ? owner.getUUID() : null;
            this.compX = companion.getX();
            this.compY = companion.getY();
            this.compZ = companion.getZ();
            if (ownerSameDim) {
                this.ownerX = owner.getX();
                this.ownerY = owner.getY();
                this.ownerZ = owner.getZ();
            }
            this.best = initialBest;
            this.bestScore = initialBestScore;
        }

        @Override
        public Continuation accept(LivingEntity cand) {
            if (!cand.isAlive() || isProtectedTarget(companion, cand)) {
                return Continuation.CONTINUE;
            }
            boolean isEnemy = cand instanceof Enemy;
            LivingEntity mobTarget = cand instanceof Mob mob ? mob.getTarget() : null;
            boolean attackingCompanion = mobTarget == companion
                    || (mobTarget != null && mobTarget.getUUID().equals(companionUuid));
            boolean attackingOwner = ownerSameDim
                    && (mobTarget == owner || (mobTarget != null && mobTarget.getUUID().equals(ownerUuid)));
            if (!isEnemy && !attackingOwner && !attackingCompanion) {
                return Continuation.CONTINUE;
            }

            boolean recentlyHurtOwner = ownerSameDim
                    && owner.getLastHurtByMob() == cand
                    && (owner.tickCount - owner.getLastHurtByMobTimestamp()) <= OWNER_HURT_RECENT_TICKS;
            boolean recentlyHurtCompanion = attackingCompanion
                    || (companion.getLastHurtByMob() == cand
                    && (companion.tickCount - companion.getLastHurtByMobTimestamp()) <= OWNER_HURT_RECENT_TICKS);

            boolean isCreeper = cand instanceof Creeper;
            boolean creeperSwelling = isCreeper && isCreeperSwelling((Creeper) cand);
            boolean isWitch = cand instanceof Witch;
            boolean isRangedHostile = isWitch || isRangedHostileEntity(cand);
            boolean isBossOrElite = cand.getMaxHealth() >= 80.0F;
            boolean isAxeBreaker = isAxeShieldBreaker(cand);

            double distToOwner = 999.0;
            if (ownerSameDim) {
                double odx = cand.getX() - ownerX;
                double ody = cand.getY() - ownerY;
                double odz = cand.getZ() - ownerZ;
                double oSq = odx * odx + ody * ody + odz * odz;
                if (oSq < 256.0) {
                    distToOwner = Math.sqrt(oSq);
                }
            }

            double cdx = cand.getX() - compX;
            double cdy = cand.getY() - compY;
            double cdz = cand.getZ() - compZ;
            double cSq = cdx * cdx + cdy * cdy + cdz * cdz;
            double distToComp = cSq < 576.0 ? Math.sqrt(cSq) : 24.0;

            float maxHp = cand.getMaxHealth();
            double hpRatio = maxHp > 0.0F ? Math.max(0.0, Math.min(1.0, cand.getHealth() / maxHp)) : 1.0;

            // Upper-bound prune: skip expensive 3D block raycast (hasLineOfSight) when even a
            // clear-LOS score cannot beat bestScore.
            double upperBound = scoreThreatPrimitive(
                    isEnemy,
                    attackingOwner,
                    recentlyHurtOwner,
                    recentlyHurtCompanion,
                    isCreeper,
                    creeperSwelling,
                    isRangedHostile,
                    isWitch,
                    isBossOrElite,
                    isAxeBreaker,
                    distToOwner,
                    distToComp,
                    hpRatio,
                    true
            );
            if (upperBound <= bestScore) {
                return Continuation.CONTINUE;
            }

            double finalScore = companion.hasLineOfSight(cand)
                    ? upperBound
                    : Math.max(0.1, upperBound - 15.0);
            if (finalScore > bestScore) {
                bestScore = finalScore;
                best = cand;
            }
            return Continuation.CONTINUE;
        }

        void reset() {
            this.companion = null;
            this.owner = null;
            this.ownerSameDim = false;
            this.companionUuid = null;
            this.ownerUuid = null;
            this.best = null;
            this.bestScore = 0.0;
        }
    }

    private static final class ShieldThreatConsumer implements AbortableIterationConsumer<LivingEntity> {
        OalgoCompanionEntity companion;
        LivingEntity owner;
        LivingEntity primaryTarget;
        double compX;
        double compY;
        double compZ;
        LivingEntity bestCreeper;
        float bestCreeperSwell;
        double bestCreeperDistSq;
        LivingEntity bestRanged;
        int bestRangedDrawTicks;
        boolean bestRangedCharged;
        double bestRangedDistSq;
        boolean axeThreatInMelee;

        void begin(OalgoCompanionEntity companion, LivingEntity owner, LivingEntity primaryTarget) {
            this.companion = companion;
            this.owner = owner;
            this.primaryTarget = primaryTarget;
            this.compX = companion.getX();
            this.compY = companion.getY();
            this.compZ = companion.getZ();
            this.bestCreeper = null;
            this.bestCreeperSwell = 0.0F;
            this.bestCreeperDistSq = Double.MAX_VALUE;
            this.bestRanged = null;
            this.bestRangedDrawTicks = 0;
            this.bestRangedCharged = false;
            this.bestRangedDistSq = Double.MAX_VALUE;
            this.axeThreatInMelee = false;
        }

        @Override
        public Continuation accept(LivingEntity e) {
            if (e == primaryTarget || !e.isAlive() || isProtectedTarget(companion, e)) {
                return Continuation.CONTINUE;
            }
            double dx = e.getX() - compX;
            double dy = e.getY() - compY;
            double dz = e.getZ() - compZ;
            double dSq = dx * dx + dy * dy + dz * dz;

            if (e instanceof Creeper c && dSq <= SHIELD_CREEPER_SWELL_RANGE_SQ && isCreeperSwelling(c)) {
                float swell = getCreeperSwellProgress(c);
                if (bestCreeper == null || swell > bestCreeperSwell || dSq < bestCreeperDistSq) {
                    bestCreeper = c;
                    bestCreeperSwell = swell;
                    bestCreeperDistSq = dSq;
                }
                // Imminent Creeper blast overrides axe avoidance and ranged shields — abort early.
                if (swell >= CREEPER_SHIELD_SWELL_THRESHOLD || dSq <= 16.0) {
                    return Continuation.ABORT;
                }
                return Continuation.CONTINUE;
            }

            if (!axeThreatInMelee && dSq <= AXE_THREAT_MELEE_RANGE_SQ && e instanceof Enemy && isAxeShieldBreaker(e)) {
                axeThreatInMelee = true;
            }

            if (dSq < bestRangedDistSq && dSq <= SHIELD_RANGED_AIM_RANGE_SQ
                    && isRangedMobAimingAt(e, companion, owner)) {
                bestRangedDistSq = dSq;
                bestRanged = e;
                bestRangedDrawTicks = extractRangedDrawTicks(e);
                bestRangedCharged = isCrossbowCharged(e);
            }
            return Continuation.CONTINUE;
        }

        void reset() {
            this.companion = null;
            this.owner = null;
            this.primaryTarget = null;
            this.bestCreeper = null;
            this.bestRanged = null;
            this.bestCreeperSwell = 0.0F;
            this.bestCreeperDistSq = Double.MAX_VALUE;
            this.bestRangedDrawTicks = 0;
            this.bestRangedCharged = false;
            this.bestRangedDistSq = Double.MAX_VALUE;
            this.axeThreatInMelee = false;
        }
    }

    private static final class OtherHostileConsumer implements AbortableIterationConsumer<LivingEntity> {
        OalgoCompanionEntity companion;
        LivingEntity defeatedTarget;
        boolean found;

        void begin(OalgoCompanionEntity companion, LivingEntity defeatedTarget) {
            this.companion = companion;
            this.defeatedTarget = defeatedTarget;
            this.found = false;
        }

        @Override
        public Continuation accept(LivingEntity e) {
            if (e != defeatedTarget && e.isAlive() && e instanceof Enemy && !isProtectedTarget(companion, e)) {
                this.found = true;
                return Continuation.ABORT;
            }
            return Continuation.CONTINUE;
        }

        void reset() {
            this.companion = null;
            this.defeatedTarget = null;
            this.found = false;
        }
    }

    private static final class CleaveCollectorConsumer implements AbortableIterationConsumer<LivingEntity> {
        OalgoCompanionEntity companion;
        LivingEntity primaryTarget;
        final LivingEntity[] targets = new LivingEntity[SWEEP_MAX_EXTRA_TARGETS];
        int count;

        void begin(OalgoCompanionEntity companion, LivingEntity primaryTarget) {
            this.companion = companion;
            this.primaryTarget = primaryTarget;
            this.count = 0;
        }

        @Override
        public Continuation accept(LivingEntity e) {
            if (e != primaryTarget && e.isAlive() && e instanceof Enemy && !isProtectedTarget(companion, e)) {
                targets[count++] = e;
                if (count >= SWEEP_MAX_EXTRA_TARGETS) {
                    return Continuation.ABORT;
                }
            }
            return Continuation.CONTINUE;
        }

        void reset() {
            Arrays.fill(targets, 0, count, null);
            this.count = 0;
            this.companion = null;
            this.primaryTarget = null;
        }
    }

    private CompanionMeleeCombat() {
    }

    // =========================================================================
    // 1. Weapon & Shield Auto-Equipment
    // =========================================================================

    /**
     * Scans {@link CompanionInventory} for the highest-DPS melee weapon (vanilla + modded
     * swords/axes/tridents/hammers) into {@code MAIN_HAND} and the best shield into {@code OFF_HAND},
     * auto-equipping armor upgrades and syncing entity equipment slots.
     */
    public static LoadoutResult equipBestMeleeLoadout(OalgoCompanionEntity companion) {
        if (companion == null) {
            return LoadoutResult.UNARMED;
        }
        CompanionInventory inv = companion.getInventory();
        boolean changed = inv.autoEquipBestArmor() > 0;

        // 1) Scan all 36 main slots for highest-DPS melee weapon.
        int bestWeaponSlot = -1;
        double bestWeaponScore = 0.0;
        double bestWeaponDps = 0.0;
        double bestWeaponSpeed = BASE_ATTACK_SPEED;
        MeleeWeaponClass bestWeaponClass = MeleeWeaponClass.UNARMED;
        String bestWeaponId = "";

        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || isShieldStack(stack) || isRangedOrFirearmStack(stack)) {
                continue;
            }
            CachedItemIdInfo info = itemIdInfoOf(stack);
            MeleeWeaponClass cls = classifyMeleeWeapon(stack, info);
            double dmgMod = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE);
            double speedMod = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_SPEED);
            boolean hasWeaponComp = stack.has(DataComponents.WEAPON)
                    || stack.has(DataComponents.PIERCING_WEAPON)
                    || stack.has(DataComponents.KINETIC_WEAPON);

            if (cls == MeleeWeaponClass.UNARMED && dmgMod <= 0.0 && !hasWeaponComp) {
                continue;
            }
            if (cls == MeleeWeaponClass.UNARMED) {
                cls = MeleeWeaponClass.GENERIC_MELEE;
            }

            double durability = durabilityRatio(stack);
            double enchBonus = estimateEnchantmentDamageBonus(stack);
            double effectiveSpeed = Math.max(0.4, Math.min(4.0, BASE_ATTACK_SPEED + speedMod));
            double dps;
            if (dmgMod > 0.0) {
                dps = computeMeleeDps(BASE_UNARMED_DAMAGE + dmgMod, effectiveSpeed, enchBonus, durability);
            } else {
                dps = info.heuristicDps() + enchBonus * 1.2;
                effectiveSpeed = defaultSpeedForClass(cls);
            }

            // Shield-breaking utility bonus (e.g. axes / heavy weapons).
            Weapon weaponComp = stack.get(DataComponents.WEAPON);
            double score = dps + (weaponComp != null && weaponComp.disableBlockingForSeconds() > 0.0F ? 0.6 : 0.0);

            // Prefer dedicated melee weapons over mining utilities (pickaxes/shovels/hoes) of similar tier.
            if (isMiningUtilityStack(stack, info) && cls == MeleeWeaponClass.GENERIC_MELEE) {
                score *= 0.62;
            }
            // Slight bonus for real swords/axes/hammers/tridents over generic items.
            if (cls == MeleeWeaponClass.SWORD || cls == MeleeWeaponClass.AXE
                    || cls == MeleeWeaponClass.HAMMER || cls == MeleeWeaponClass.TRIDENT) {
                score += 1.0;
            }

            if (score > bestWeaponScore + 1.0e-6) {
                bestWeaponScore = score;
                bestWeaponDps = dps;
                bestWeaponSpeed = effectiveSpeed;
                bestWeaponClass = cls;
                bestWeaponSlot = i;
                bestWeaponId = info.id();
            }
        }

        int equippedHotbarSlot = inv.getSelectedHotbar();
        if (bestWeaponSlot >= 0) {
            if (bestWeaponSlot < CompanionInventory.HOTBAR_SIZE) {
                if (inv.getSelectedHotbar() != bestWeaponSlot) {
                    inv.setSelectedHotbar(bestWeaponSlot);
                    changed = true;
                }
                equippedHotbarSlot = bestWeaponSlot;
            } else {
                int targetHotbar = inv.getSelectedHotbar();
                ItemStack chosen = inv.getItem(bestWeaponSlot).copy();
                ItemStack displaced = inv.getItem(targetHotbar).copy();
                inv.setItem(targetHotbar, chosen);
                inv.setItem(bestWeaponSlot, displaced);
                equippedHotbarSlot = targetHotbar;
                changed = true;
            }
        }

        // 2) Equip best shield into OFF_HAND (preserve Totem of Undying if critically low HP).
        ItemStack currentOff = inv.getOffHand();
        CachedItemIdInfo currentOffInfo = itemIdInfoOf(currentOff);
        boolean keepEmergencyTotem = !currentOff.isEmpty()
                && currentOffInfo.isTotemId()
                && companion.getMaxHealth() > 0.0F
                && (companion.getHealth() / companion.getMaxHealth()) < 0.35F;

        boolean shieldEquipped = isShieldStack(currentOff, currentOffInfo);
        String shieldId = shieldEquipped ? currentOffInfo.id() : "";
        double bestShieldScore = shieldEquipped ? scoreShieldStack(currentOff, currentOffInfo) : 0.0;

        if (!keepEmergencyTotem) {
            int bestShieldSlot = -1;
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                // Never steal the weapon we just placed in the active hotbar slot.
                if (i == equippedHotbarSlot && bestWeaponSlot >= 0) {
                    continue;
                }
                ItemStack candidate = inv.getItem(i);
                if (candidate.isEmpty()) {
                    continue;
                }
                CachedItemIdInfo candInfo = itemIdInfoOf(candidate);
                if (!isShieldStack(candidate, candInfo)) {
                    continue;
                }
                double s = scoreShieldStack(candidate, candInfo);
                if (s > bestShieldScore + 1.0e-6) {
                    bestShieldScore = s;
                    bestShieldSlot = i;
                }
            }
            if (bestShieldSlot >= 0) {
                ItemStack chosenShield = inv.getItem(bestShieldSlot).copy();
                ItemStack displacedOff = currentOff.copy();
                inv.setOffHand(chosenShield);
                inv.setItem(bestShieldSlot, displacedOff);
                shieldEquipped = true;
                shieldId = itemIdInfoOf(chosenShield).id();
                changed = true;
            }
        }

        if (changed) {
            companion.syncEquipmentFromInventory();
        }

        int cooldownTicks = computeAttackCooldownTicks(bestWeaponSpeed, bestWeaponClass);
        boolean weaponEq = bestWeaponSlot >= 0;
        int resolvedSlot = weaponEq ? equippedHotbarSlot : -1;
        double resolvedDps = weaponEq ? bestWeaponDps : BASE_UNARMED_DAMAGE * BASE_ATTACK_SPEED;

        MeleeCombatState state = stateOf(companion.getUUID());
        synchronized (state) {
            LoadoutResult prev = state.cachedLoadout;
            LoadoutResult result;
            if (prev != null
                    && prev.weaponEquipped() == weaponEq
                    && prev.mainHandSlot() == resolvedSlot
                    && prev.weaponClass() == bestWeaponClass
                    && prev.attackCooldownTicks() == cooldownTicks
                    && prev.shieldEquipped() == shieldEquipped
                    && Math.abs(prev.estimatedDps() - resolvedDps) <= 1.0e-4
                    && prev.weaponId().equals(bestWeaponId)
                    && prev.shieldId().equals(shieldId)) {
                result = prev;
            } else {
                result = new LoadoutResult(
                        weaponEq, resolvedSlot, bestWeaponId, bestWeaponClass,
                        resolvedDps, cooldownTicks, shieldEquipped, shieldId);
                state.cachedLoadout = result;
            }
            state.loadoutRefreshTicks = LOADOUT_REFRESH_INTERVAL_TICKS;
            return result;
        }
    }

    /** Returns {@code true} if {@code stack} is a vanilla or modded shield. */
    public static boolean isShieldStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return isShieldStack(stack, itemIdInfoOf(stack));
    }

    private static boolean isShieldStack(ItemStack stack, CachedItemIdInfo info) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.getItem() instanceof ShieldItem) {
            return true;
        }
        if (stack.has(DataComponents.BLOCKS_ATTACKS)) {
            return true;
        }
        if (stack.is(Tags.Items.TOOLS_SHIELD)) {
            return true;
        }
        return info.isShieldId();
    }

    /** Returns {@code true} if {@code stack} is a valid melee weapon (excluding shields &amp; firearms/bows). */
    public static boolean isMeleeWeaponStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        CachedItemIdInfo info = itemIdInfoOf(stack);
        if (isShieldStack(stack, info) || isRangedOrFirearmStack(stack, info)) {
            return false;
        }
        MeleeWeaponClass cls = classifyMeleeWeapon(stack, info);
        if (cls != MeleeWeaponClass.UNARMED) {
            return true;
        }
        return extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE) > 0.0;
    }

    /** Classifies a live {@link ItemStack} into a {@link MeleeWeaponClass}. */
    public static MeleeWeaponClass classifyMeleeWeapon(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return MeleeWeaponClass.UNARMED;
        }
        return classifyMeleeWeapon(stack, itemIdInfoOf(stack));
    }

    private static MeleeWeaponClass classifyMeleeWeapon(ItemStack stack, CachedItemIdInfo info) {
        if (stack == null || stack.isEmpty() || isShieldStack(stack, info) || isRangedOrFirearmStack(stack, info)) {
            return MeleeWeaponClass.UNARMED;
        }
        if (stack.is(ItemTags.SWORDS)) {
            return MeleeWeaponClass.SWORD;
        }
        if (stack.is(ItemTags.AXES)) {
            return MeleeWeaponClass.AXE;
        }
        if (stack.getItem() instanceof MaceItem || stack.is(Tags.Items.TOOLS_MACE) || stack.is(ItemTags.MACE_ENCHANTABLE)) {
            return MeleeWeaponClass.HAMMER;
        }
        if (stack.getItem() instanceof TridentItem || stack.is(Tags.Items.TOOLS_TRIDENT)
                || stack.is(ItemTags.TRIDENT_ENCHANTABLE) || stack.has(DataComponents.PIERCING_WEAPON)
                || stack.has(DataComponents.KINETIC_WEAPON)) {
            return MeleeWeaponClass.TRIDENT;
        }
        if (info.idClass() != MeleeWeaponClass.UNARMED) {
            return info.idClass();
        }
        Weapon weapon = stack.get(DataComponents.WEAPON);
        if (weapon != null) {
            return weapon.disableBlockingForSeconds() > 0.0F ? MeleeWeaponClass.AXE : MeleeWeaponClass.GENERIC_MELEE;
        }
        if (stack.is(Tags.Items.MELEE_WEAPON_TOOLS)
                || stack.is(ItemTags.MELEE_WEAPON_ENCHANTABLE)
                || stack.is(ItemTags.SHARP_WEAPON_ENCHANTABLE)
                || stack.is(ItemTags.WEAPON_ENCHANTABLE)) {
            return MeleeWeaponClass.GENERIC_MELEE;
        }
        return MeleeWeaponClass.UNARMED;
    }

    /** Estimates effective melee DPS for a live {@link ItemStack}. */
    public static double estimateMeleeDps(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return 0.0;
        }
        CachedItemIdInfo info = itemIdInfoOf(stack);
        if (isShieldStack(stack, info) || isRangedOrFirearmStack(stack, info)) {
            return 0.0;
        }
        double dmgMod = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE);
        double speedMod = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_SPEED);
        double enchBonus = estimateEnchantmentDamageBonus(stack);
        if (dmgMod > 0.0) {
            double speed = Math.max(0.4, Math.min(4.0, BASE_ATTACK_SPEED + speedMod));
            return computeMeleeDps(BASE_UNARMED_DAMAGE + dmgMod, speed, enchBonus, durabilityRatio(stack));
        }
        return info.heuristicDps();
    }

    // =========================================================================
    // 2. Zero-Alloc Threat Prioritization & Target Selection
    // =========================================================================

    /**
     * Strictly protects the companion's owner, self, fellow companions, all players, and tamed
     * pets from ever being targeted or hit by melee attacks or cleave AoE.
     */
    public static boolean isProtectedTarget(OalgoCompanionEntity companion, Entity candidate) {
        if (candidate == null || companion == null) {
            return true;
        }
        if (candidate == companion || companion.isOwner(candidate) || candidate instanceof OalgoCompanionEntity) {
            return true;
        }
        if (candidate instanceof Player) {
            return true;
        }
        return candidate instanceof TamableAnimal tame && tame.isTame();
    }

    /**
     * Zero-allocation primitive threat scorer (exact mathematical core of
     * {@link #scoreThreat(ThreatFactors)}). Always puts mobs attacking or hurting the owner first,
     * followed by swelling Creepers, Creepers, Witches, Skeletons/ranged hostiles, and mobs
     * attacking the companion. Returns {@code 0.0} for non-threats.
     */
    public static double scoreThreatPrimitive(
            boolean isEnemy,
            boolean attackingOwner,
            boolean recentlyHurtOwner,
            boolean attackingCompanion,
            boolean isCreeper,
            boolean creeperSwelling,
            boolean isRangedHostile,
            boolean isWitch,
            boolean isBossOrElite,
            double distToOwner,
            double distToCompanion,
            double healthRatio,
            boolean hasLineOfSight
    ) {
        return scoreThreatPrimitive(
                isEnemy, attackingOwner, recentlyHurtOwner, attackingCompanion,
                isCreeper, creeperSwelling, isRangedHostile, isWitch, isBossOrElite, false,
                distToOwner, distToCompanion, healthRatio, hasLineOfSight);
    }

    /**
     * Zero-allocation primitive threat scorer with close-range axe shield-breaker awareness
     * (elevates Vindicators, Piglin Brutes, and axe-wielding hostiles threatening to disable
     * shields).
     */
    public static double scoreThreatPrimitive(
            boolean isEnemy,
            boolean attackingOwner,
            boolean recentlyHurtOwner,
            boolean attackingCompanion,
            boolean isCreeper,
            boolean creeperSwelling,
            boolean isRangedHostile,
            boolean isWitch,
            boolean isBossOrElite,
            boolean isAxeShieldBreaker,
            double distToOwner,
            double distToCompanion,
            double healthRatio,
            boolean hasLineOfSight
    ) {
        boolean activeThreat = isEnemy || attackingOwner || recentlyHurtOwner || attackingCompanion;
        if (!activeThreat) {
            return 0.0;
        }

        double safeOwnerDist = Double.isFinite(distToOwner) ? Math.max(0.0, distToOwner) : 999.0;
        double safeCompDist = Double.isFinite(distToCompanion) ? Math.max(0.0, distToCompanion) : 999.0;
        double safeHp = Double.isFinite(healthRatio) ? Math.max(0.0, Math.min(1.0, healthRatio)) : 1.0;

        double score = isEnemy ? 25.0 : 15.0;

        // Owner protection is ALWAYS highest priority.
        if (recentlyHurtOwner) {
            score += 140.0;
        }
        if (attackingOwner) {
            score += 115.0;
        }
        if (safeOwnerDist < 16.0) {
            score += (16.0 - safeOwnerDist) * 3.5;
        }

        // High-priority lethal mob types.
        if (isCreeper) {
            score += 65.0;
            if (creeperSwelling) {
                score += 45.0;
                if (safeOwnerDist <= 6.5) {
                    score += 35.0;
                }
            }
        }
        if (isWitch) {
            score += 52.0;
        } else if (isRangedHostile) {
            score += 45.0;
        }
        if (isAxeShieldBreaker && (safeCompDist <= 8.0 || safeOwnerDist <= 8.0)) {
            score += 18.0;
        }
        if (isBossOrElite) {
            score += 20.0;
        }

        // Self-defense when targeting companion directly.
        if (attackingCompanion) {
            score += 55.0;
        }

        // Closer targets are faster to engage; finishing low-HP mobs reduces incoming DPS.
        if (safeCompDist < 24.0) {
            score += (24.0 - safeCompDist) * 1.5;
        }
        score += (1.0 - safeHp) * 12.0;

        if (!hasLineOfSight) {
            score -= 15.0;
        }
        return Math.max(0.1, score);
    }

    /**
     * Pure-Java threat scorer: always puts mobs attacking or hurting the owner first, followed by
     * swelling Creepers, Creepers, Witches, Skeletons/ranged hostiles, and mobs attacking the
     * companion. Returns {@code <= 0.0} for non-threats.
     */
    public static double scoreThreat(ThreatFactors factors) {
        if (factors == null) {
            return 0.0;
        }
        return scoreThreatPrimitive(
                factors.isEnemy(),
                factors.attackingOwner(),
                factors.recentlyHurtOwner(),
                factors.attackingCompanion(),
                factors.isCreeper(),
                factors.creeperSwelling(),
                factors.isRangedHostile(),
                factors.isWitch(),
                factors.isBossOrElite(),
                factors.distToOwner(),
                factors.distToCompanion(),
                factors.healthRatio(),
                factors.hasLineOfSight()
        );
    }

    /**
     * Zero-allocation single-pass best-threat selector over parallel primitive arrays (no lists,
     * streams, comparators, or temporary {@link ThreatFactors} allocations). Returns {@code -1}
     * if no eligible hostile exists.
     */
    public static int selectBestThreatIndex(
            int count,
            boolean[] isProtected,
            boolean[] isEnemy,
            boolean[] attackingOwner,
            boolean[] recentlyHurtOwner,
            boolean[] attackingCompanion,
            boolean[] isCreeper,
            boolean[] creeperSwelling,
            boolean[] isRangedHostile,
            boolean[] isWitch,
            boolean[] isBossOrElite,
            double[] distToOwner,
            double[] distToCompanion,
            double[] healthRatio,
            boolean[] hasLineOfSight
    ) {
        if (count <= 0) {
            return -1;
        }
        int bestIdx = -1;
        double bestScore = 0.0;
        for (int i = 0; i < count; i++) {
            if (isProtected != null && i < isProtected.length && isProtected[i]) {
                continue;
            }
            boolean enemy = isEnemy != null && i < isEnemy.length && isEnemy[i];
            boolean atkOwn = attackingOwner != null && i < attackingOwner.length && attackingOwner[i];
            boolean hurtOwn = recentlyHurtOwner != null && i < recentlyHurtOwner.length && recentlyHurtOwner[i];
            boolean atkComp = attackingCompanion != null && i < attackingCompanion.length && attackingCompanion[i];
            if (!enemy && !atkOwn && !hurtOwn && !atkComp) {
                continue;
            }
            double s = scoreThreatPrimitive(
                    enemy,
                    atkOwn,
                    hurtOwn,
                    atkComp,
                    isCreeper != null && i < isCreeper.length && isCreeper[i],
                    creeperSwelling != null && i < creeperSwelling.length && creeperSwelling[i],
                    isRangedHostile != null && i < isRangedHostile.length && isRangedHostile[i],
                    isWitch != null && i < isWitch.length && isWitch[i],
                    isBossOrElite != null && i < isBossOrElite.length && isBossOrElite[i],
                    distToOwner != null && i < distToOwner.length ? distToOwner[i] : 999.0,
                    distToCompanion != null && i < distToCompanion.length ? distToCompanion[i] : 999.0,
                    healthRatio != null && i < healthRatio.length ? healthRatio[i] : 1.0,
                    hasLineOfSight == null || i >= hasLineOfSight.length || hasLineOfSight[i]
            );
            if (s > bestScore) {
                bestScore = s;
                bestIdx = i;
            }
        }
        return bestIdx;
    }

    /**
     * Scores a live candidate entity relative to {@code companion} and optional {@code owner} with
     * zero object allocations (no temporary {@link ThreatFactors} or registry string allocations).
     * Returns {@code 0.0} for dead, protected, or non-hostile entities.
     */
    public static double scoreThreat(
            OalgoCompanionEntity companion,
            LivingEntity candidate,
            LivingEntity owner
    ) {
        if (companion == null || candidate == null || !candidate.isAlive() || isProtectedTarget(companion, candidate)) {
            return 0.0;
        }
        if (!companion.level().dimension().equals(candidate.level().dimension())) {
            return 0.0;
        }

        boolean isEnemy = candidate instanceof Enemy;
        LivingEntity mobTarget = candidate instanceof Mob mob ? mob.getTarget() : null;
        boolean attackingOwner = owner != null && mobTarget != null
                && (mobTarget == owner || mobTarget.getUUID().equals(owner.getUUID()));
        boolean recentlyHurtOwner = owner != null
                && owner.getLastHurtByMob() == candidate
                && (owner.tickCount - owner.getLastHurtByMobTimestamp()) <= OWNER_HURT_RECENT_TICKS;
        boolean attackingCompanion = (mobTarget != null
                && (mobTarget == companion || mobTarget.getUUID().equals(companion.getUUID())))
                || (companion.getLastHurtByMob() == candidate
                && (companion.tickCount - companion.getLastHurtByMobTimestamp()) <= OWNER_HURT_RECENT_TICKS);

        if (!isEnemy && !attackingOwner && !recentlyHurtOwner && !attackingCompanion) {
            return 0.0;
        }

        boolean isCreeper = candidate instanceof Creeper;
        boolean creeperSwelling = isCreeper && isCreeperSwelling((Creeper) candidate);
        boolean isWitch = candidate instanceof Witch;
        boolean isRangedHostile = isWitch || isRangedHostileEntity(candidate);
        boolean isBossOrElite = candidate.getMaxHealth() >= 80.0F;
        boolean isAxeBreaker = isAxeShieldBreaker(candidate);

        double distToOwner = 999.0;
        if (owner != null && owner.isAlive()
                && owner.level().dimension().equals(candidate.level().dimension())) {
            double oSq = owner.distanceToSqr(candidate);
            if (oSq < 256.0) {
                distToOwner = Math.sqrt(oSq);
            }
        }
        double cSq = companion.distanceToSqr(candidate);
        double distToCompanion = cSq < 576.0 ? Math.sqrt(cSq) : 24.0;
        float maxHp = candidate.getMaxHealth();
        double hpRatio = maxHp > 0.0F ? Math.max(0.0, Math.min(1.0, candidate.getHealth() / maxHp)) : 1.0;
        boolean hasLos = companion.hasLineOfSight(candidate);

        return scoreThreatPrimitive(
                isEnemy,
                attackingOwner,
                recentlyHurtOwner,
                attackingCompanion,
                isCreeper,
                creeperSwelling,
                isRangedHostile,
                isWitch,
                isBossOrElite,
                isAxeBreaker,
                distToOwner,
                distToCompanion,
                hpRatio,
                hasLos
        );
    }

    /**
     * Selects the highest-priority hostile target within {@code radius} blocks (auto-resolving
     * the companion's online owner so the owner is always protected first).
     */
    public static LivingEntity selectBestTarget(OalgoCompanionEntity companion, double radius) {
        if (companion == null) {
            return null;
        }
        LivingEntity owner = companion.findOnlineOwner().orElse(null);
        return selectBestTarget(companion, owner, radius);
    }

    /**
     * Selects the highest-priority hostile target within {@code radius} blocks around {@code owner}
     * (if in the same dimension) and {@code companion}, using zero-allocation direct
     * {@link LevelEntityGetter#get} iteration (no {@code ArrayList}, lambda, comparator, or
     * {@link ThreatFactors} allocations) with upper-bound LOS pruning.
     */
    public static LivingEntity selectBestTarget(
            OalgoCompanionEntity companion,
            LivingEntity owner,
            double radius
    ) {
        if (companion == null || !companion.isAlive() || !(companion.level() instanceof ServerLevel level)) {
            return null;
        }
        if ("passive".equalsIgnoreCase(companion.getCombatStyle())) {
            return null;
        }
        double clampedRadius = Math.max(2.0, Math.min(MAX_COMBAT_RADIUS,
                Double.isFinite(radius) && radius > 0.0 ? radius : DEFAULT_COMBAT_RADIUS));
        double maxDistSq = (clampedRadius + 6.0) * (clampedRadius + 6.0);

        LivingEntity best = null;
        double bestScore = 0.0;

        boolean ownerSameDim = owner != null && owner.isAlive()
                && owner.level().dimension().equals(level.dimension());

        // Fast O(1) check: recent direct attacker on owner or companion.
        if (ownerSameDim) {
            LivingEntity ownerAttacker = owner.getLastHurtByMob();
            if (ownerAttacker != null && ownerAttacker.isAlive()
                    && ownerAttacker.level().dimension().equals(level.dimension())
                    && ownerAttacker.distanceToSqr(owner) <= maxDistSq) {
                double s = scoreThreat(companion, ownerAttacker, owner);
                if (s > bestScore) {
                    bestScore = s;
                    best = ownerAttacker;
                }
            }
        }
        LivingEntity selfAttacker = companion.getLastHurtByMob();
        if (selfAttacker != null && selfAttacker.isAlive()
                && selfAttacker.level().dimension().equals(level.dimension())
                && selfAttacker.distanceToSqr(companion) <= maxDistSq) {
            double s = scoreThreat(companion, selfAttacker, ownerSameDim ? owner : null);
            if (s > bestScore) {
                bestScore = s;
                best = selfAttacker;
            }
        }

        LevelEntityGetter<Entity> entityGetter = level.getEntities();
        if (entityGetter == null) {
            return best;
        }

        // Single bounded AABB anchored at owner (if nearby in same dimension) or companion.
        LivingEntity anchor = (ownerSameDim
                && companion.distanceToSqr(owner) <= (clampedRadius * 2.0) * (clampedRadius * 2.0))
                ? owner
                : companion;
        double yInflate = Math.min(12.0, Math.max(6.0, clampedRadius * 0.5));
        AABB scanBox = anchor.getBoundingBox().inflate(clampedRadius, yInflate, clampedRadius);

        TargetSelectorConsumer consumer = SCAN_SCRATCH.get().targetSelector;
        consumer.begin(companion, ownerSameDim ? owner : null, ownerSameDim, best, bestScore);
        try {
            entityGetter.get(LIVING_ENTITY_TYPE_TEST, scanBox, consumer);
            return consumer.best;
        } finally {
            consumer.reset();
        }
    }

    // =========================================================================
    // 3. Tactical Melee Movement, Shield Timing, Sprint-Reset Crits & Combos
    // =========================================================================

    /** Executes one server tick of tactical melee combat against {@code target}. */
    public static MeleeStepResult executeMeleeStep(OalgoCompanionEntity companion, LivingEntity target) {
        LivingEntity owner = companion != null ? companion.findOnlineOwner().orElse(null) : null;
        return executeMeleeStep(companion, target, owner, false);
    }

    /** Executes one server tick of tactical melee combat against {@code target}, protecting {@code owner}. */
    public static MeleeStepResult executeMeleeStep(
            OalgoCompanionEntity companion,
            LivingEntity target,
            LivingEntity owner
    ) {
        return executeMeleeStep(companion, target, owner, false);
    }

    /**
     * Executes one server tick of tactical melee combat:
     * loadout check, precision shield timing vs Creepers/Skeletons/Axes, Creeper blast spacing,
     * hazard-safe sprint-approach with W-tap sprint resets, sprint-released falling critical
     * jump-strikes, weapon-paced attacks ({@code 12}–{@code 20} ticks), real damage +
     * {@link SwingAnimation#DEFAULT}, and FBXCraft v5/v6 synced melee animation hooks.
     */
    public static MeleeStepResult executeMeleeStep(
            OalgoCompanionEntity companion,
            LivingEntity target,
            LivingEntity owner,
            boolean ignorePassiveStyle
    ) {
        if (companion == null || !companion.isAlive() || !(companion.level() instanceof ServerLevel level)) {
            return RESULT_INVALID_COMPANION;
        }
        String combatStyle = companion.getCombatStyle();
        if (!ignorePassiveStyle && "passive".equalsIgnoreCase(combatStyle)) {
            disengage(companion);
            return RESULT_PASSIVE_SKIPPED;
        }
        if (target == null || !target.isAlive() || !target.level().dimension().equals(level.dimension())) {
            releaseCombatHold(companion);
            return RESULT_NO_LIVING_TARGET;
        }
        if (isProtectedTarget(companion, target)) {
            releaseCombatHold(companion);
            return new MeleeStepResult(StepStatus.PROTECTED_TARGET, target.getUUID(), target.getName().getString(),
                    companion.distanceTo(target), 0.0F, false, false, 0, "", "Refused to attack protected entity");
        }

        MeleeCombatState state = stateOf(companion.getUUID());
        long gameTick = level.getGameTime();
        state.lastUsedNanos = System.nanoTime();

        synchronized (state) {
            // Tick timers.
            if (state.attackCooldownTicks > 0) {
                state.attackCooldownTicks--;
            }
            if (state.critJumpCooldownTicks > 0) {
                state.critJumpCooldownTicks--;
            }
            if (state.shieldHoldTicks > 0) {
                state.shieldHoldTicks--;
            }
            if (state.shieldAnimRefreshTicks > 0) {
                state.shieldAnimRefreshTicks--;
            }
            if (state.shieldScanCooldown > 0) {
                state.shieldScanCooldown--;
            }
            if (state.shieldDisabledTicks > 0) {
                state.shieldDisabledTicks--;
            }
            if (state.sprintResetTicks > 0) {
                state.sprintResetTicks--;
            }
            if (state.strafeFlipCooldownTicks > 0) {
                state.strafeFlipCooldownTicks--;
            }
            if (state.dodgeRollCooldownTicks > 0) {
                state.dodgeRollCooldownTicks--;
            }
            if (state.riposteWindowTicks > 0) {
                state.riposteWindowTicks--;
            }
            if (companion.onGround()) {
                state.pendingCritStrike = false;
                state.pendingCritTicks = 0;
            }
            if (gameTick - state.lastHitGameTick > COMBO_RESET_TICKS) {
                state.comboStep = 0;
            }
            if (--state.strafeTimerTicks <= 0) {
                if (state.strafeFlipCooldownTicks <= 0) {
                    state.strafeDir = -state.strafeDir;
                    state.strafeFlipCooldownTicks = STRAFE_FLIP_COOLDOWN_TICKS;
                }
                state.strafeTimerTicks = 26 + companion.getRandom().nextInt(20);
            }

            // Cache target display name across ticks (avoids per-tick Component traversal).
            UUID targetUuid = target.getUUID();
            if (!targetUuid.equals(state.lastTargetUuid) || --state.targetNameRefreshTicks <= 0) {
                state.lastTargetUuid = targetUuid;
                state.cachedTargetName = target.getName().getString();
                state.targetNameRefreshTicks = TARGET_NAME_REFRESH_TICKS;
            }
            String targetName = state.cachedTargetName;

            // Refresh loadout periodically (never every tick) or when mainhand is empty.
            if (--state.loadoutRefreshTicks <= 0 || companion.getMainHandItem().isEmpty()) {
                equipBestMeleeLoadout(companion);
            }
            LoadoutResult loadout = state.cachedLoadout != null ? state.cachedLoadout : LoadoutResult.UNARMED;
            boolean hasUsableShield = loadout.shieldEquipped()
                    && isShieldStack(companion.getOffhandItem())
                    && state.shieldDisabledTicks <= 0;

            companion.setTarget(target);

            // Detect fresh incoming hits: track axe shield-disable or play crisp hit-flinch reaction.
            if (companion.hurtTime >= 9) {
                int hurtTs = companion.getLastHurtByMobTimestamp();
                if (hurtTs != state.lastFlinchHurtTimestamp && (gameTick - state.lastFlinchTick) >= 12L) {
                    state.lastFlinchHurtTimestamp = hurtTs;
                    state.lastFlinchTick = gameTick;
                    LivingEntity attacker = companion.getLastHurtByMob();
                    if (state.shieldBlocking && !companion.isUsingItem() && isAxeShieldBreaker(attacker)) {
                        state.shieldDisabledTicks = SHIELD_DISABLE_TICKS;
                        state.shieldBlocking = false;
                        state.shieldHoldTicks = 0;
                        state.shieldAnimRefreshTicks = 0;
                        hasUsableShield = false;
                    } else if (!state.shieldBlocking && !state.pendingCritStrike && state.attackCooldownTicks > 3) {
                        float flinchBlend = selectCombatAnimationBlendSec(state.activeCombatAnim, ANIM_HIT_FLINCH);
                        playTrackedCombatAnim(companion, state, ANIM_HIT_FLINCH, 1.0F, flinchBlend,
                                false, ANIM_LAYER_UPPER, 0.0F);
                    }
                }
            }

            double dx = target.getX() - companion.getX();
            double dy = target.getY() - companion.getY();
            double dz = target.getZ() - companion.getZ();
            double horizDistSq = dx * dx + dz * dz;
            double horizDist = Math.sqrt(horizDistSq);
            double dist = Math.sqrt(horizDistSq + dy * dy);
            double verticalDiff = Math.abs(dy);
            double meleeReach = computeEffectiveMeleeReach(companion, target);

            boolean targetIsCreeper = target instanceof Creeper;
            float targetCreeperSwell = targetIsCreeper ? getCreeperSwellProgress((Creeper) target) : 0.0F;
            boolean targetCreeperSwelling = targetIsCreeper && isCreeperSwelling((Creeper) target);
            boolean targetIsAxeBreaker = isAxeShieldBreaker(target);
            boolean targetIsRanged = isRangedHostileEntity(target);
            boolean targetRangedAiming = isRangedMobAimingAt(target, companion, owner);

            // Detect crisp shield parry/deflect opportunity when actively blocking a close swing.
            if (state.shieldBlocking && hasUsableShield && companion.hurtTime == 0
                    && dist <= meleeReach + 0.8 && target.isSwinging()
                    && !targetIsAxeBreaker && (gameTick - state.lastParryTick) >= 22L) {
                state.lastParryTick = gameTick;
                state.riposteWindowTicks = RIPOSTE_WINDOW_TICKS;
                float parryBlend = selectCombatAnimationBlendSec(state.activeCombatAnim, ANIM_PARRY_DEFLECT);
                playTrackedCombatAnim(companion, state, ANIM_PARRY_DEFLECT, 1.05F, parryBlend,
                        false, ANIM_LAYER_UPPER, 0.0F);
            }

            // Primary + throttled zero-alloc secondary scan for Creepers, Skeletons, and Axe-breakers.
            LivingEntity shieldThreat = null;
            boolean creeperSwellingNearby = targetCreeperSwelling && dist <= SHIELD_CREEPER_SWELL_RANGE;
            float creeperSwellProgress = creeperSwellingNearby ? targetCreeperSwell : 0.0F;
            double creeperDist = creeperSwellingNearby ? dist : 999.0;

            boolean rangedAimingNearby = targetRangedAiming
                    && dist <= SHIELD_RANGED_AIM_RANGE
                    && dist > meleeReach * 0.9;
            int rangedDrawTicks = rangedAimingNearby ? extractRangedDrawTicks(target) : 0;
            boolean rangedWeaponCharged = rangedAimingNearby && isCrossbowCharged(target);
            double rangedDist = rangedAimingNearby ? dist : 999.0;

            boolean axeThreatInMelee = targetIsAxeBreaker && dist <= AXE_THREAT_MELEE_RANGE;

            if (creeperSwellingNearby || rangedAimingNearby) {
                shieldThreat = target;
            }

            if (hasUsableShield && !creeperSwellingNearby && state.shieldScanCooldown <= 0) {
                state.shieldScanCooldown = SHIELD_SCAN_INTERVAL_TICKS;
                ScanScratch scratch = SCAN_SCRATCH.get();
                ShieldThreatConsumer sc = scratch.shieldThreat;
                LevelEntityGetter<Entity> entityGetter = level.getEntities();
                if (entityGetter != null) {
                    AABB box = companion.getBoundingBox().inflate(10.0, 5.0, 10.0);
                    sc.begin(companion, owner, target);
                    try {
                        entityGetter.get(LIVING_ENTITY_TYPE_TEST, box, sc);
                        if (sc.axeThreatInMelee) {
                            axeThreatInMelee = true;
                        }
                        state.cachedSecondaryAxeThreat = sc.axeThreatInMelee;
                        if (sc.bestCreeper != null) {
                            creeperSwellingNearby = true;
                            creeperSwellProgress = sc.bestCreeperSwell;
                            creeperDist = Math.sqrt(sc.bestCreeperDistSq);
                            shieldThreat = sc.bestCreeper;
                            state.cachedSecondaryShieldThreat = true;
                            state.cachedSecondaryThreatUuid = sc.bestCreeper.getUUID();
                        } else if (!rangedAimingNearby && sc.bestRanged != null) {
                            rangedAimingNearby = true;
                            rangedDrawTicks = sc.bestRangedDrawTicks;
                            rangedWeaponCharged = sc.bestRangedCharged;
                            rangedDist = Math.sqrt(sc.bestRangedDistSq);
                            shieldThreat = sc.bestRanged;
                            state.cachedSecondaryShieldThreat = true;
                            state.cachedSecondaryThreatUuid = sc.bestRanged.getUUID();
                        } else {
                            state.cachedSecondaryShieldThreat = false;
                            state.cachedSecondaryThreatUuid = null;
                        }
                    } finally {
                        sc.reset();
                    }
                }
            } else if (hasUsableShield && !creeperSwellingNearby) {
                if (state.cachedSecondaryAxeThreat) {
                    axeThreatInMelee = true;
                }
                if (shieldThreat == null && state.cachedSecondaryShieldThreat
                        && state.cachedSecondaryThreatUuid != null) {
                    Entity cached = level.getEntity(state.cachedSecondaryThreatUuid);
                    if (cached instanceof LivingEntity le && le.isAlive()) {
                        double cDistSq = companion.distanceToSqr(le);
                        if (le instanceof Creeper c && isCreeperSwelling(c)
                                && cDistSq <= SHIELD_CREEPER_SWELL_RANGE_SQ) {
                            creeperSwellingNearby = true;
                            creeperSwellProgress = getCreeperSwellProgress(c);
                            creeperDist = Math.sqrt(cDistSq);
                            shieldThreat = le;
                        } else if (cDistSq <= SHIELD_RANGED_AIM_RANGE_SQ
                                && isRangedMobAimingAt(le, companion, owner)) {
                            rangedAimingNearby = true;
                            rangedDrawTicks = extractRangedDrawTicks(le);
                            rangedWeaponCharged = isCrossbowCharged(le);
                            rangedDist = Math.sqrt(cDistSq);
                            shieldThreat = le;
                        } else {
                            state.cachedSecondaryShieldThreat = false;
                            state.cachedSecondaryThreatUuid = null;
                        }
                    } else {
                        state.cachedSecondaryShieldThreat = false;
                        state.cachedSecondaryThreatUuid = null;
                    }
                }
            }

            boolean defensiveStyle = "defensive".equalsIgnoreCase(combatStyle);
            ShieldDecision shieldDecision = evaluateShieldTiming(
                    hasUsableShield,
                    state.shieldDisabledTicks,
                    creeperSwellingNearby,
                    creeperSwellProgress,
                    creeperDist,
                    rangedAimingNearby,
                    rangedDrawTicks,
                    rangedWeaponCharged,
                    rangedDist,
                    axeThreatInMelee,
                    defensiveStyle,
                    state.attackCooldownTicks,
                    dist
            );

            if (shieldDecision == ShieldDecision.RAISE_CREEPER) {
                state.shieldHoldTicks = Math.max(state.shieldHoldTicks, SHIELD_CREEPER_HOLD_TICKS);
            } else if (shieldDecision == ShieldDecision.RAISE_RANGED) {
                int arrowFlightTicks = (int) Math.ceil(Math.min(20.0, rangedDist) / 3.0) + 6;
                state.shieldHoldTicks = Math.max(state.shieldHoldTicks,
                        Math.max(SHIELD_MIN_HOLD_TICKS, arrowFlightTicks));
            } else if (shieldDecision == ShieldDecision.RAISE_DEFENSIVE) {
                state.shieldHoldTicks = Math.max(state.shieldHoldTicks, SHIELD_MIN_HOLD_TICKS);
            }

            // Priority A: Precision Shield Blocking (with active anti-axe lower so shield is never disabled).
            boolean keepHeldShield = state.shieldBlocking
                    && state.shieldHoldTicks > 0
                    && state.attackCooldownTicks > 0
                    && shieldDecision != ShieldDecision.AVOID_AXE_DISABLE
                    && shieldDecision != ShieldDecision.SHIELD_DISABLED;

            if (hasUsableShield && (shieldDecision.shouldRaise() || keepHeldShield)) {
                LivingEntity faceEntity = shieldThreat != null ? shieldThreat : target;
                faceTarget(companion, faceEntity);
                companion.setSprinting(false);
                state.wasSprintApproaching = false;
                raiseShield(companion, state);

                if (creeperSwellingNearby && dist < CREEPER_SAFE_SPACING) {
                    moveSafelyAwayFrom(level, companion, faceEntity, state, CREEPER_SAFE_SPACING + 1.0, 1.15);
                } else if (rangedAimingNearby && dist > meleeReach) {
                    CompanionPathNavigator.moveToEntity(companion, target, 0.88);
                }

                return new MeleeStepResult(
                        StepStatus.BLOCKING,
                        targetUuid,
                        targetName,
                        dist,
                        0.0F,
                        false,
                        true,
                        state.comboStep,
                        ANIM_SHIELD_BLOCK,
                        creeperSwellingNearby
                                ? "Blocking swelling Creeper"
                                : (rangedAimingNearby ? "Blocking incoming ranged shot" : "Defensive shield guard")
                );
            } else if (state.shieldBlocking) {
                lowerShield(companion, state);
                if (dist <= meleeReach + 0.5 && !targetIsAxeBreaker) {
                    state.riposteWindowTicks = Math.max(state.riposteWindowTicks, 10);
                }
            }

            // Always face target during active melee combat.
            faceTarget(companion, target);

            // Priority B: Swelling Creeper safe blast spacing (even without shield or during early swell).
            if (targetCreeperSwelling && dist < CREEPER_SAFE_SPACING) {
                companion.setSprinting(false);
                state.wasSprintApproaching = false;
                moveSafelyAwayFrom(level, companion, target, state, CREEPER_SAFE_SPACING + 1.5, 1.35);
                if (targetCreeperSwell >= 0.45F && dist < 4.2 && state.dodgeRollCooldownTicks <= 0) {
                    state.dodgeRollCooldownTicks = DODGE_ROLL_COOLDOWN_TICKS;
                    float rollBlend = selectCombatAnimationBlendSec(state.activeCombatAnim, ANIM_DODGE_ROLL);
                    playTrackedCombatAnim(companion, state, ANIM_DODGE_ROLL, 1.15F, rollBlend,
                            false, ANIM_LAYER_FULL, 0.0F);
                }
                return new MeleeStepResult(
                        StepStatus.RETREATING_CREEPER,
                        targetUuid,
                        targetName,
                        dist,
                        0.0F,
                        false,
                        false,
                        state.comboStep,
                        state.activeCombatAnim,
                        "Creating safe distance from swelling Creeper"
                );
            }

            boolean inFluid = CompanionPathNavigator.isInAnyFluid(companion);
            float maxHp = companion.getMaxHealth();
            double healthRatio = maxHp > 0.0F ? (companion.getHealth() / maxHp) : 1.0;
            boolean inStrikeReach = dist <= meleeReach && verticalDiff <= 2.4 && companion.hasLineOfSight(target);
            double vy = companion.getDeltaMovement().y;

            SprintCritAction sprintCrit = evaluateSprintCritAction(
                    companion.onGround(),
                    inFluid,
                    state.shieldBlocking,
                    targetIsCreeper,
                    targetCreeperSwelling,
                    companion.isSprinting() || state.wasSprintApproaching,
                    state.sprintResetTicks,
                    state.critJumpCooldownTicks,
                    state.attackCooldownTicks,
                    target.hurtTime,
                    horizDist,
                    meleeReach,
                    verticalDiff,
                    vy,
                    state.pendingCritStrike,
                    state.pendingCritTicks,
                    healthRatio,
                    inStrikeReach
            );

            // Priority C: Sprint-released Critical Jump-Strike initiation right before cooldown finishes.
            if (sprintCrit == SprintCritAction.INITIATE_CRIT_JUMP
                    && isGroundSafeForCritJump(level, companion, state)) {
                companion.setSprinting(false);
                state.wasSprintApproaching = false;
                companion.getJumpControl().jump();
                state.pendingCritStrike = true;
                state.pendingCritTicks = 0;
                state.critJumpCooldownTicks = CRIT_JUMP_COOLDOWN_TICKS;
            }

            // Priority D: Execute weapon-paced melee strike when in reach and cooldown ready!
            if (inStrikeReach && state.attackCooldownTicks <= 0) {
                // Wait up to MAX_PENDING_CRIT_WAIT_TICKS (4t) for jump apex; cap prevents Levitation lockup.
                if (sprintCrit == SprintCritAction.WAIT_CRIT_APEX) {
                    companion.setSprinting(false);
                    state.pendingCritTicks++;
                    return new MeleeStepResult(
                            StepStatus.STRAFING,
                            targetUuid,
                            targetName,
                            dist,
                            0.0F,
                            false,
                            false,
                            state.comboStep,
                            state.activeCombatAnim,
                            "Rising for critical jump-strike"
                    );
                }

                state.pendingCritStrike = false;
                state.pendingCritTicks = 0;
                boolean isCrit = sprintCrit == SprintCritAction.EXECUTE_FALLING_CRIT;
                boolean isSprintStrike = sprintCrit == SprintCritAction.EXECUTE_SPRINT_STRIKE;
                boolean isShieldCounter = !isCrit && state.riposteWindowTicks > 0 && hasUsableShield;
                if (isCrit) {
                    // Release sprint before impact for clean falling-crit physics (zero overshoot).
                    companion.setSprinting(false);
                    state.wasSprintApproaching = false;
                }
                if (isShieldCounter) {
                    state.riposteWindowTicks = 0;
                }

                int usedComboStep = state.comboStep;
                String animId = selectMeleeStrikeAnimation(
                        loadout.weaponClass(), usedComboStep, isCrit, isSprintStrike, isShieldCounter);

                float damageDealt = performMeleeAttack(
                        level, companion, target, loadout.weaponClass(), usedComboStep,
                        isCrit, isSprintStrike, isShieldCounter);

                // W-tap sprint reset: drop sprint briefly right after a sprint strike so the next
                // closing strike gets full sprint knockback without overshooting the target hitbox.
                if (isSprintStrike) {
                    companion.setSprinting(false);
                    state.wasSprintApproaching = false;
                    state.sprintResetTicks = SPRINT_RESET_COOLDOWN_TICKS;
                }

                // Sync swing + FBXCraft v5/v6 melee mocap & combat blend speeds.
                companion.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                double horizSpeedSq = companion.getDeltaMovement().horizontalDistanceSqr();
                boolean movingFast = horizSpeedSq > 0.025;
                float blendSec = selectCombatAnimationBlendSec(state.activeCombatAnim, animId);
                String animLayer = selectCombatAnimationLayer(animId, movingFast, !companion.onGround());
                float animSpeed = selectCombatAnimationSpeed(
                        loadout.weaponClass(), animId, isCrit, loadout.attackCooldownTicks());
                playTrackedCombatAnim(companion, state, animId, animSpeed, blendSec, false, animLayer, 0.0F);
                CompanionAutoEmoteController.notifyCombatAction(companion);

                // Advance 3-hit combo and set weapon-paced cooldown (12..20 ticks).
                if (loadout.weaponClass() != MeleeWeaponClass.AXE && loadout.weaponClass() != MeleeWeaponClass.HAMMER) {
                    state.comboStep = (state.comboStep + 1) % 3;
                } else {
                    state.comboStep = 0;
                }
                state.lastHitGameTick = gameTick;
                state.attackCooldownTicks = loadout.attackCooldownTicks();

                // After striking a Creeper, immediately create tactical knockback spacing.
                if (targetIsCreeper && target.isAlive()) {
                    moveSafelyAwayFrom(level, companion, target, state, CREEPER_STRIKE_SPACING + 0.8, 1.25);
                }

                if (!target.isAlive()) {
                    companion.setSprinting(false);
                    state.wasSprintApproaching = false;
                    companion.setTarget(null);
                    if (!hasOtherHostilesNearby(level, companion, target, 10.0)) {
                        CompanionAutoEmoteController.notifyCombatVictory(companion);
                        float saluteBlend = selectCombatAnimationBlendSec(state.activeCombatAnim, ANIM_VICTORY_SALUTE);
                        playTrackedCombatAnim(companion, state, ANIM_VICTORY_SALUTE, 1.0F, saluteBlend, false,
                                ANIM_LAYER_FULL, 0.0F);
                    }
                    return new MeleeStepResult(
                            StepStatus.TARGET_DEFEATED,
                            targetUuid,
                            targetName,
                            dist,
                            damageDealt,
                            isCrit,
                            false,
                            usedComboStep,
                            animId,
                            "Defeated target"
                    );
                }

                return new MeleeStepResult(
                        isCrit ? StepStatus.CRIT_ATTACKED : StepStatus.ATTACKED,
                        targetUuid,
                        targetName,
                        dist,
                        damageDealt,
                        isCrit,
                        false,
                        usedComboStep,
                        animId,
                        isCrit ? "Critical strike"
                                : (isShieldCounter ? "Shield counter strike"
                                : (isSprintStrike ? "Sprint-reset strike" : "Melee strike"))
                );
            }

            // Priority E: Smart Sprint-Approach (respecting W-tap reset & axe-breaker cooldown hold).
            if (dist > meleeReach * 0.92) {
                boolean holdOutsideAxeArc = targetIsAxeBreaker
                        && state.attackCooldownTicks > 4
                        && dist <= AXE_SAFE_SPACING + 0.7;
                if (!holdOutsideAxeArc) {
                    boolean canSprint = !inFluid
                            && companion.getFoodLevel() > 6
                            && sprintCrit == SprintCritAction.SPRINT_APPROACH;
                    companion.setSprinting(canSprint);
                    state.wasSprintApproaching = canSprint;
                    double approachSpeed = dist > 8.0 ? 1.42 : 1.30;
                    CompanionPathNavigator.moveToEntity(companion, target, approachSpeed);
                    return new MeleeStepResult(
                            StepStatus.APPROACHING,
                            targetUuid,
                            targetName,
                            dist,
                            0.0F,
                            false,
                            false,
                            state.comboStep,
                            state.activeCombatAnim,
                            canSprint ? "Sprint-approaching target" : "Approaching target"
                    );
                }
            }

            // Priority F: Archetype- & cooldown-synced hazard-safe tactical strafe spacing.
            companion.setSprinting(false);
            state.wasSprintApproaching = false;

            // Reactive dodge-roll if an axe shield-breaker crowds right inside our guard.
            if (targetIsAxeBreaker && dist < 2.6 && state.dodgeRollCooldownTicks <= 0) {
                state.dodgeRollCooldownTicks = DODGE_ROLL_COOLDOWN_TICKS;
                if (moveSafelyAwayFrom(level, companion, target, state, AXE_SAFE_SPACING + 0.8, 1.32)) {
                    float rollBlend = selectCombatAnimationBlendSec(state.activeCombatAnim, ANIM_DODGE_ROLL);
                    playTrackedCombatAnim(companion, state, ANIM_DODGE_ROLL, 1.15F, rollBlend,
                            false, ANIM_LAYER_FULL, 0.0F);
                    return new MeleeStepResult(
                            StepStatus.STRAFING,
                            targetUuid,
                            targetName,
                            dist,
                            0.0F,
                            false,
                            false,
                            state.comboStep,
                            ANIM_DODGE_ROLL,
                            "Evading axe shield-breaker strike"
                    );
                }
            }

            double desiredDist = computeDesiredStrafeSpacing(
                    meleeReach,
                    targetIsCreeper,
                    targetCreeperSwelling,
                    targetIsAxeBreaker,
                    targetIsRanged,
                    state.attackCooldownTicks,
                    loadout.attackCooldownTicks()
            );
            boolean strafed = executeHazardSafeStrafe(level, companion, target, state, desiredDist);
            if (!strafed && dist > 1.8) {
                CompanionPathNavigator.moveToEntity(companion, target, 1.15);
            }

            return new MeleeStepResult(
                    StepStatus.STRAFING,
                    targetUuid,
                    targetName,
                    dist,
                    0.0F,
                    false,
                    false,
                    state.comboStep,
                    state.activeCombatAnim,
                    targetIsCreeper ? "Kiting Creeper during cooldown"
                            : (targetIsAxeBreaker ? "Spacing outside axe arc" : "Tactical strafe during cooldown")
            );
        }
    }

    /**
     * Cleanly exits melee combat posture (stops sprinting, lowers shield, clears combat-owned
     * animation, resets per-companion melee state).
     */
    public static void disengage(OalgoCompanionEntity companion) {
        if (companion == null) {
            return;
        }
        companion.setSprinting(false);
        MeleeCombatState state = STATES.remove(companion.getUUID());
        if (companion.isUsingItem() && companion.getUsedItemHand() == InteractionHand.OFF_HAND) {
            companion.stopUsingItem();
        }
        if (state != null) {
            synchronized (state) {
                clearTrackedCombatAnim(companion, state);
            }
        }
    }

    public static void clearState(UUID companionId) {
        if (companionId != null) {
            STATES.remove(companionId);
        }
    }

    public static void clearAllStates() {
        STATES.clear();
        ITEM_ID_INFO_CACHE.clear();
    }

    // =========================================================================
    // Pure-Java Unit-Testable Helpers (Zero Minecraft Bootstrap, Zero Alloc)
    // =========================================================================

    /**
     * Zero-allocation ASCII token classifier mapping an item registry ID into a
     * {@link MeleeWeaponClass}. Matches all vanilla and modded melee weapon conventions while
     * strictly excluding shields, firearms/bows, mining utilities, and non-weapon parts.
     */
    public static MeleeWeaponClass classifyMeleeWeaponId(String itemId) {
        if (itemId == null) {
            return MeleeWeaponClass.UNARMED;
        }
        int end = itemId.length();
        int start = 0;
        while (start < end && itemId.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && itemId.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return MeleeWeaponClass.UNARMED;
        }

        int colon = indexOfChar(itemId, start, end, ':');
        int nsStart = start;
        int nsEnd = colon >= 0 ? colon : start;
        int pathStart = colon >= 0 ? colon + 1 : start;
        int pathEnd = end;
        if (pathStart >= pathEnd) {
            return MeleeWeaponClass.UNARMED;
        }

        if (isShieldPath(itemId, pathStart, pathEnd)
                || isRangedOrFirearmRange(itemId, nsStart, nsEnd, colon >= 0, pathStart, pathEnd)) {
            return MeleeWeaponClass.UNARMED;
        }
        if (matchesNonWeaponToken(itemId, pathStart, pathEnd)) {
            return MeleeWeaponClass.UNARMED;
        }
        if (colon >= 0 && equalsAsciiIgnoreCase(itemId, nsStart, nsEnd, "tconstruct")
                && (endsWithAsciiIgnoreCase(itemId, pathStart, pathEnd, "_head")
                || endsWithAsciiIgnoreCase(itemId, pathStart, pathEnd, "_blade")
                || endsWithAsciiIgnoreCase(itemId, pathStart, pathEnd, "_handle")
                || endsWithAsciiIgnoreCase(itemId, pathStart, pathEnd, "_binding")
                || endsWithAsciiIgnoreCase(itemId, pathStart, pathEnd, "_guard")
                || endsWithAsciiIgnoreCase(itemId, pathStart, pathEnd, "_rod"))) {
            return MeleeWeaponClass.UNARMED;
        }
        boolean hasWarPick = containsAsciiIgnoreCase(itemId, pathStart, pathEnd, "war_pick");
        if (matchesMiningUtilityToken(itemId, pathStart, pathEnd) && !hasWarPick) {
            return MeleeWeaponClass.UNARMED;
        }
        if (matchesSwordToken(itemId, pathStart, pathEnd)) {
            return MeleeWeaponClass.SWORD;
        }
        if (matchesAxeToken(itemId, pathStart, pathEnd)) {
            return MeleeWeaponClass.AXE;
        }
        if (matchesHammerToken(itemId, pathStart, pathEnd)) {
            return MeleeWeaponClass.HAMMER;
        }
        if (matchesTridentToken(itemId, pathStart, pathEnd)) {
            return MeleeWeaponClass.TRIDENT;
        }
        if (hasWarPick
                || containsAsciiIgnoreCase(itemId, pathStart, pathEnd, "scythe")
                || containsAsciiIgnoreCase(itemId, pathStart, pathEnd, "gauntlet")
                || containsAsciiIgnoreCase(itemId, pathStart, pathEnd, "claw")
                || containsAsciiIgnoreCase(itemId, pathStart, pathEnd, "whip")
                || containsAsciiIgnoreCase(itemId, pathStart, pathEnd, "melting_pan")) {
            return MeleeWeaponClass.GENERIC_MELEE;
        }
        return MeleeWeaponClass.UNARMED;
    }

    /** Returns {@code true} if {@code itemId} denotes a shield (excluding non-shield blocks/cores). */
    public static boolean isShieldItemId(String itemId) {
        if (itemId == null) {
            return false;
        }
        int end = itemId.length();
        int start = 0;
        while (start < end && itemId.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && itemId.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return false;
        }
        int colon = indexOfChar(itemId, start, end, ':');
        int pathStart = colon >= 0 ? colon + 1 : start;
        return pathStart < end && isShieldPath(itemId, pathStart, end);
    }

    /** Returns {@code true} if {@code itemId} denotes a bow, crossbow, or modded firearm. */
    public static boolean isRangedOrFirearmId(String itemId) {
        if (itemId == null) {
            return false;
        }
        int end = itemId.length();
        int start = 0;
        while (start < end && itemId.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && itemId.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return false;
        }
        int colon = indexOfChar(itemId, start, end, ':');
        int nsStart = start;
        int nsEnd = colon >= 0 ? colon : start;
        int pathStart = colon >= 0 ? colon + 1 : start;
        return pathStart < end && isRangedOrFirearmRange(itemId, nsStart, nsEnd, colon >= 0, pathStart, end);
    }

    /** Returns {@code true} if {@code itemId} denotes a shield-disabling axe weapon. */
    public static boolean isAxeShieldBreakerId(String itemId) {
        return classifyMeleeWeaponId(itemId) == MeleeWeaponClass.AXE;
    }

    /**
     * Returns {@code true} if {@code entity} can disable a raised shield on melee impact
     * (Vindicator, Piglin Brute, or any mob wielding an axe / {@link Weapon#disableBlockingForSeconds()}).
     */
    public static boolean isAxeShieldBreaker(LivingEntity entity) {
        if (entity == null || !entity.isAlive()) {
            return false;
        }
        if (entity.getSecondsToDisableBlocking() > 0.0F) {
            return true;
        }
        ItemStack main = entity.getMainHandItem();
        if (!main.isEmpty()) {
            if (main.is(ItemTags.AXES)) {
                return true;
            }
            Weapon weapon = main.get(DataComponents.WEAPON);
            if (weapon != null && weapon.disableBlockingForSeconds() > 0.0F) {
                return true;
            }
            if (itemIdInfoOf(main).isAxeId()) {
                return true;
            }
        }
        return entity instanceof Vindicator || entity instanceof PiglinBrute;
    }

    /** Computes effective melee DPS with enchantment bonus and slight durability preference. */
    public static double computeMeleeDps(
            double attackDamage,
            double attackSpeed,
            double enchantBonus,
            double durabilityRatio
    ) {
        if (!Double.isFinite(attackDamage) || !Double.isFinite(attackSpeed)) {
            return 0.0;
        }
        double dmg = Math.max(0.0, attackDamage) + (Double.isFinite(enchantBonus) ? Math.max(0.0, enchantBonus) : 0.0);
        double spd = Math.max(0.4, Math.min(4.0, attackSpeed));
        double dur = Double.isFinite(durabilityRatio) ? Math.max(0.0, Math.min(1.0, durabilityRatio)) : 1.0;
        return dmg * spd * (0.90 + 0.10 * dur);
    }

    /** Heuristic melee DPS fallback for modded melee items lacking attribute modifier components. */
    public static double computeHeuristicMeleeDps(String itemId) {
        MeleeWeaponClass cls = classifyMeleeWeaponId(itemId);
        if (cls == MeleeWeaponClass.UNARMED) {
            return 0.0;
        }
        int end = itemId.length();
        double tierBonus = 0.0;
        if (containsAsciiIgnoreCase(itemId, 0, end, "cataclysm:")
                || containsAsciiIgnoreCase(itemId, 0, end, "netherite")
                || containsAsciiIgnoreCase(itemId, 0, end, "manyullyn")
                || containsAsciiIgnoreCase(itemId, 0, end, "hepatizon")
                || containsAsciiIgnoreCase(itemId, 0, end, "xenoflux")
                || containsAsciiIgnoreCase(itemId, 0, end, "meka")) {
            tierBonus = 4.0;
        } else if (containsAsciiIgnoreCase(itemId, 0, end, "diamond")
                || containsAsciiIgnoreCase(itemId, 0, end, "cobalt")
                || containsAsciiIgnoreCase(itemId, 0, end, "steel")
                || containsAsciiIgnoreCase(itemId, 0, end, "osmium")
                || containsAsciiIgnoreCase(itemId, 0, end, "refined_obsidian")) {
            tierBonus = 3.0;
        } else if (containsAsciiIgnoreCase(itemId, 0, end, "iron")
                || containsAsciiIgnoreCase(itemId, 0, end, "amethyst_bronze")
                || containsAsciiIgnoreCase(itemId, 0, end, "slimesteel")) {
            tierBonus = 2.0;
        } else if (containsAsciiIgnoreCase(itemId, 0, end, "stone")
                || containsAsciiIgnoreCase(itemId, 0, end, "copper")
                || containsAsciiIgnoreCase(itemId, 0, end, "bronze")) {
            tierBonus = 1.0;
        }
        return switch (cls) {
            case SWORD -> computeMeleeDps(4.0 + tierBonus, 1.6, 0.0, 1.0);
            case AXE -> computeMeleeDps(6.0 + tierBonus, 1.0, 0.0, 1.0);
            case HAMMER -> computeMeleeDps(7.0 + tierBonus * 1.2, 0.8, 0.0, 1.0);
            case TRIDENT -> computeMeleeDps(8.0 + tierBonus * 0.5, 1.1, 0.0, 1.0);
            case GENERIC_MELEE -> computeMeleeDps(4.5 + tierBonus, 1.3, 0.0, 1.0);
            case UNARMED -> 0.0;
        };
    }

    /**
     * Maps weapon attack speed &amp; class into an authentic cooldown in [{@code 12}, {@code 20}]
     * server ticks (swords ~12–13t, tridents ~18t, axes/hammers 20t).
     */
    public static int computeAttackCooldownTicks(double attackSpeed, MeleeWeaponClass weaponClass) {
        double spd = Double.isFinite(attackSpeed) && attackSpeed > 0.0
                ? attackSpeed
                : defaultSpeedForClass(weaponClass);
        int raw = (int) Math.round(20.0 / Math.max(0.5, Math.min(4.0, spd)));
        if (weaponClass == MeleeWeaponClass.AXE || weaponClass == MeleeWeaponClass.HAMMER) {
            raw = Math.max(raw, 18);
        }
        return Math.max(MIN_ATTACK_COOLDOWN_TICKS, Math.min(MAX_ATTACK_COOLDOWN_TICKS, raw));
    }

    /**
     * Pure-Java best melee weapon selector across parallel arrays of inventory slots (returns
     * {@code -1} when no valid melee weapon exists). Zero allocations.
     */
    public static int selectBestMeleeWeaponIndex(
            List<String> itemIds,
            double[] attackDamages,
            double[] attackSpeeds,
            double[] durabilityRatios
    ) {
        if (itemIds == null || itemIds.isEmpty()) {
            return -1;
        }
        int bestIdx = -1;
        double bestScore = 0.0;
        for (int i = 0, n = itemIds.size(); i < n; i++) {
            String id = itemIds.get(i);
            if (id == null || id.isBlank() || isShieldItemId(id) || isRangedOrFirearmId(id)) {
                continue;
            }
            MeleeWeaponClass cls = classifyMeleeWeaponId(id);
            double dmg = (attackDamages != null && i < attackDamages.length) ? attackDamages[i] : 0.0;
            double spd = (attackSpeeds != null && i < attackSpeeds.length && attackSpeeds[i] > 0.0)
                    ? attackSpeeds[i]
                    : defaultSpeedForClass(cls);
            double dur = (durabilityRatios != null && i < durabilityRatios.length) ? durabilityRatios[i] : 1.0;

            if (cls == MeleeWeaponClass.UNARMED && dmg <= BASE_UNARMED_DAMAGE) {
                continue;
            }
            double dps = dmg > 0.0 ? computeMeleeDps(dmg, spd, 0.0, dur) : computeHeuristicMeleeDps(id);
            double score = dps + (cls != MeleeWeaponClass.UNARMED ? 1.0 : 0.0);
            if (score > bestScore + 1.0e-6) {
                bestScore = score;
                bestIdx = i;
            }
        }
        return bestIdx;
    }

    /** Pure-Java best shield selector across parallel arrays (returns {@code -1} if none). Zero allocations. */
    public static int selectBestShieldIndex(
            List<String> itemIds,
            int[] maxDurabilities,
            double[] durabilityRatios
    ) {
        if (itemIds == null || itemIds.isEmpty()) {
            return -1;
        }
        int bestIdx = -1;
        double bestScore = 0.0;
        for (int i = 0, n = itemIds.size(); i < n; i++) {
            String id = itemIds.get(i);
            if (!isShieldItemId(id)) {
                continue;
            }
            int maxDur = (maxDurabilities != null && i < maxDurabilities.length) ? Math.max(1, maxDurabilities[i]) : 336;
            double dur = (durabilityRatios != null && i < durabilityRatios.length)
                    ? Math.max(0.0, Math.min(1.0, durabilityRatios[i]))
                    : 1.0;
            double score = 100.0 + maxDur * 0.2 * (0.25 + 0.75 * dur);
            if (score > bestScore + 1.0e-6) {
                bestScore = score;
                bestIdx = i;
            }
        }
        return bestIdx;
    }

    /**
     * Cycles the 3-hit sword combo ({@code combat_sword_slash_1} -&gt; {@code combat_sword_slash_2}
     * -&gt; {@code combat_sword_cleave_3}) or returns {@code combat_axe_slam} for axes/hammers.
     */
    public static String selectComboAnimation(MeleeWeaponClass weaponClass, int comboStep) {
        if (weaponClass == MeleeWeaponClass.AXE || weaponClass == MeleeWeaponClass.HAMMER) {
            return ANIM_AXE_SLAM;
        }
        return switch (Math.floorMod(comboStep, 3)) {
            case 0 -> ANIM_SWORD_SLASH_1;
            case 1 -> ANIM_SWORD_SLASH_2;
            default -> ANIM_SWORD_CLEAVE_3;
        };
    }

    /**
     * Selects the crispest FBXCraft v5/v6 melee mocap clip for an individual strike:
     * shield counter -&gt; {@link #ANIM_SHIELD_BASH}, axe/hammer -&gt; {@link #ANIM_AXE_SLAM},
     * closing sprint lunge / trident thrust -&gt; {@link #ANIM_SWORD_LUNGE}, otherwise cycles
     * the 3-hit combo via {@link #selectComboAnimation}.
     */
    public static String selectMeleeStrikeAnimation(
            MeleeWeaponClass weaponClass,
            int comboStep,
            boolean isCrit,
            boolean isSprintLunge,
            boolean isShieldCounter
    ) {
        if (isShieldCounter) {
            return ANIM_SHIELD_BASH;
        }
        if (weaponClass == MeleeWeaponClass.AXE || weaponClass == MeleeWeaponClass.HAMMER) {
            return ANIM_AXE_SLAM;
        }
        if (weaponClass == MeleeWeaponClass.TRIDENT && (isSprintLunge || isCrit)) {
            return ANIM_SWORD_LUNGE;
        }
        if (isSprintLunge && Math.floorMod(comboStep, 3) == 0) {
            return ANIM_SWORD_LUNGE;
        }
        return selectComboAnimation(weaponClass, comboStep);
    }

    /**
     * Computes transition-aware combat crossfade duration synced with
     * {@link CompanionAnimationController#recommendedBlendSec(String, String)} ({@code 0.10s}
     * flinch, {@code 0.12s} combat-to-combat combo, {@code 0.14s} combat enter, {@code 0.16s}
     * combat exit to {@code auto}). Zero allocations on canonical clip IDs.
     */
    public static float selectCombatAnimationBlendSec(String prevAnimId, String nextAnimId) {
        String prev = (prevAnimId == null || prevAnimId.isEmpty())
                ? CompanionAnimationController.ANIM_AUTO
                : prevAnimId;
        String next = (nextAnimId == null || nextAnimId.isEmpty())
                ? CompanionAnimationController.ANIM_AUTO
                : nextAnimId;
        return CompanionAnimationController.recommendedBlendSec(prev, next);
    }

    /**
     * Selects the cleanest skeletal bone mask layer for a combat clip: preserves leg locomotion
     * ({@link #ANIM_LAYER_UPPER}) during slashes, shield blocks, parries, flinches, or mid-air/high-speed
     * movement, while allowing full-body weight transfer ({@link #ANIM_LAYER_FULL}) for planted heavy
     * finishers, lunges, axe slams, dodge rolls, and victory salutes.
     */
    public static String selectCombatAnimationLayer(String animId, boolean movingFast, boolean airborne) {
        if (animId == null || animId.isEmpty()) {
            return ANIM_LAYER_UPPER;
        }
        if (ANIM_VICTORY_SALUTE.equals(animId) || ANIM_DODGE_ROLL.equals(animId)) {
            return ANIM_LAYER_FULL;
        }
        if (ANIM_SWORD_CLEAVE_3.equals(animId)
                || ANIM_AXE_SLAM.equals(animId)
                || ANIM_SWORD_LUNGE.equals(animId)) {
            return (movingFast || airborne) ? ANIM_LAYER_UPPER : ANIM_LAYER_FULL;
        }
        return ANIM_LAYER_UPPER;
    }

    /**
     * Syncs melee mocap playback speed with weapon pacing so fast swords complete cleanly inside
     * their {@code 12–13} tick window, heavy axes/hammers keep weighty momentum, and crits snap
     * crisply at peak swing.
     */
    public static float selectCombatAnimationSpeed(
            MeleeWeaponClass weaponClass,
            String animId,
            boolean isCrit,
            int attackCooldownTicks
    ) {
        if (ANIM_SHIELD_BLOCK.equals(animId) || ANIM_VICTORY_SALUTE.equals(animId) || ANIM_HIT_FLINCH.equals(animId)) {
            return 1.0F;
        }
        if (ANIM_DODGE_ROLL.equals(animId) || ANIM_PARRY_DEFLECT.equals(animId) || ANIM_SHIELD_BASH.equals(animId)) {
            return 1.10F;
        }
        if (weaponClass == MeleeWeaponClass.AXE || weaponClass == MeleeWeaponClass.HAMMER) {
            return isCrit ? 1.08F : 1.0F;
        }
        int cd = Math.max(MIN_ATTACK_COOLDOWN_TICKS, Math.min(MAX_ATTACK_COOLDOWN_TICKS, attackCooldownTicks));
        float paceScale = cd <= 13 ? 1.20F : (cd <= 16 ? 1.12F : 1.05F);
        return isCrit ? Math.min(1.32F, paceScale + 0.08F) : paceScale;
    }

    /** Pure-Java legacy shield blocking decision predicate (preserved for full API compatibility). */
    public static boolean shouldRaiseShield(
            boolean hasShield,
            boolean creeperSwellingNearby,
            boolean rangedAimingNearby,
            boolean defensiveStyle,
            int attackCooldownTicks,
            double targetDist
    ) {
        if (!hasShield) {
            return false;
        }
        if (creeperSwellingNearby) {
            return true;
        }
        if (rangedAimingNearby) {
            return true;
        }
        return defensiveStyle && attackCooldownTicks > 4 && Double.isFinite(targetDist) && targetDist <= 4.2;
    }

    /**
     * Precision shield-raise timing evaluator across Creepers (respecting MC's 5-tick block warm-up
     * delay), Skeleton/Crossbow shot cycles (sprint between shots, snap-block release window), and
     * Axe shield-breakers (actively lower shield in axe melee range to prevent 5s shield disable,
     * unless an imminent Creeper blast overrides).
     */
    public static ShieldDecision evaluateShieldTiming(
            boolean hasShield,
            int shieldDisabledTicks,
            boolean creeperSwellingNearby,
            float creeperSwellProgress,
            double creeperDist,
            boolean rangedThreatNearby,
            int rangedDrawTicks,
            boolean rangedWeaponCharged,
            double rangedDist,
            boolean axeThreatInMeleeRange,
            boolean defensiveStyle,
            int attackCooldownTicks,
            double targetDist
    ) {
        if (!hasShield) {
            return ShieldDecision.LOWER;
        }
        if (shieldDisabledTicks > 0) {
            return ShieldDecision.SHIELD_DISABLED;
        }
        // 1. Imminent Creeper blast is ALWAYS highest priority (overrides axe avoidance).
        if (creeperSwellingNearby && Double.isFinite(creeperDist) && creeperDist <= SHIELD_CREEPER_SWELL_RANGE) {
            float swell = Float.isFinite(creeperSwellProgress) ? creeperSwellProgress : 0.0F;
            if (swell >= CREEPER_SHIELD_SWELL_THRESHOLD || creeperDist <= 4.0) {
                return ShieldDecision.RAISE_CREEPER;
            }
        }
        // 2. Never feed a raised shield to a close axe shield-breaker (Vindicator / Piglin Brute).
        if (axeThreatInMeleeRange) {
            return ShieldDecision.AVOID_AXE_DISABLE;
        }
        // 3. Skeleton / Crossbow timed snap-block (sprint during reload/early draw; block release).
        if (rangedThreatNearby && Double.isFinite(rangedDist) && rangedDist <= SHIELD_RANGED_AIM_RANGE) {
            if (rangedWeaponCharged) {
                return ShieldDecision.RAISE_RANGED;
            }
            if (rangedDrawTicks < 0) {
                // Non-draw ranged hostile (e.g. aggressive ranged mob without bow draw counter).
                if (rangedDist > DEFAULT_MELEE_REACH * 0.9) {
                    return ShieldDecision.RAISE_RANGED;
                }
            } else if (rangedDrawTicks >= SKELETON_SHIELD_DRAW_TICKS
                    || (rangedDist <= 6.5 && rangedDrawTicks >= 2)) {
                return ShieldDecision.RAISE_RANGED;
            }
        }
        // 4. Defensive posture guard between strikes.
        if (defensiveStyle && attackCooldownTicks > 4 && Double.isFinite(targetDist) && targetDist <= 4.2) {
            return ShieldDecision.RAISE_DEFENSIVE;
        }
        return ShieldDecision.LOWER;
    }

    /** Pure-Java safe critical jump-strike predicate. */
    public static boolean shouldAttemptCritJump(
            boolean onGround,
            boolean inAnyFluid,
            boolean shieldBlocking,
            boolean targetSwellingCreeper,
            int critJumpCooldownTicks,
            int attackCooldownTicks,
            double horizDist,
            double verticalDiff,
            double healthRatio
    ) {
        if (!onGround || inAnyFluid || shieldBlocking || targetSwellingCreeper) {
            return false;
        }
        if (critJumpCooldownTicks > 0 || attackCooldownTicks > 4) {
            return false;
        }
        if (!Double.isFinite(horizDist) || !Double.isFinite(verticalDiff) || !Double.isFinite(healthRatio)) {
            return false;
        }
        return healthRatio >= 0.35 && horizDist >= 1.3 && horizDist <= 3.6 && verticalDiff <= 1.2;
    }

    /**
     * Pure-Java sprint-reset &amp; falling-crit coordinator:
     * <ul>
     *   <li>Releases sprint before crit jumps &amp; falling crits (clean {@code 1.5x} hit, zero overshoot).</li>
     *   <li>Avoids wasting crit jumps on Creepers (prefers grounded W-tap knockback shove) or mobs deep
     *       in invulnerability frames ({@code targetHurtTime > 5}).</li>
     *   <li>Enforces W-tap sprint-reset hold ({@link #SPRINT_RESET_COOLDOWN_TICKS}) after sprint hits so
     *       every closing approach refreshes sprint knockback cleanly.</li>
     * </ul>
     */
    public static SprintCritAction evaluateSprintCritAction(
            boolean onGround,
            boolean inAnyFluid,
            boolean shieldBlocking,
            boolean targetIsCreeper,
            boolean targetSwellingCreeper,
            boolean isSprinting,
            int sprintResetTicks,
            int critJumpCooldownTicks,
            int attackCooldownTicks,
            int targetHurtTime,
            double horizDist,
            double meleeReach,
            double verticalDiff,
            double vy,
            boolean pendingCritStrike,
            int pendingCritTicks,
            double healthRatio,
            boolean hasLineOfSight
    ) {
        if (shieldBlocking || targetSwellingCreeper) {
            return SprintCritAction.NONE;
        }
        if (!Double.isFinite(horizDist) || !Double.isFinite(meleeReach)
                || !Double.isFinite(verticalDiff) || !Double.isFinite(vy) || !Double.isFinite(healthRatio)) {
            return SprintCritAction.NONE;
        }
        double reach = Math.max(2.6, Math.min(MAX_MELEE_REACH, meleeReach));

        // 1. Bounded rising wait after launching a crit jump (capped at MAX_PENDING_CRIT_WAIT_TICKS).
        if (shouldWaitForCritApex(pendingCritStrike, onGround, vy, pendingCritTicks)) {
            return SprintCritAction.WAIT_CRIT_APEX;
        }

        // 2. Airborne falling crit ready right now.
        if (!onGround && vy < -0.05 && !inAnyFluid
                && attackCooldownTicks <= 0 && horizDist <= reach && verticalDiff <= 2.4 && hasLineOfSight) {
            return SprintCritAction.EXECUTE_FALLING_CRIT;
        }

        // 3. Initiate sprint-released crit jump right before weapon cooldown finishes (never vs Creepers
        //    or targets deep in i-frames).
        if (!targetIsCreeper && targetHurtTime <= 5
                && shouldAttemptCritJump(onGround, inAnyFluid, shieldBlocking, targetSwellingCreeper,
                critJumpCooldownTicks, attackCooldownTicks, horizDist, verticalDiff, healthRatio)) {
            return SprintCritAction.INITIATE_CRIT_JUMP;
        }

        // 4. Grounded W-tap sprint strike when closing into reach while sprinting.
        if (attackCooldownTicks <= 0 && horizDist <= reach && verticalDiff <= 2.4 && hasLineOfSight
                && isSprinting && sprintResetTicks <= 0) {
            return SprintCritAction.EXECUTE_SPRINT_STRIKE;
        }

        // 5. Brief W-tap sprint-reset hold after a sprint strike.
        if (sprintResetTicks > 0) {
            return SprintCritAction.SPRINT_RESET_HOLD;
        }

        // 6. Sprint approach when outside melee reach.
        if (!inAnyFluid && horizDist > reach + 0.65) {
            return SprintCritAction.SPRINT_APPROACH;
        }

        return SprintCritAction.NONE;
    }

    /**
     * Pure-Java bounded apex-wait guard for critical jump-strikes. Caps airborne rising wait at
     * {@link #MAX_PENDING_CRIT_WAIT_TICKS} ticks so Shulker Levitation or upward knockback can
     * never lock melee attacks indefinitely.
     */
    public static boolean shouldWaitForCritApex(
            boolean pendingCritStrike,
            boolean onGround,
            double vy,
            int pendingCritTicks
    ) {
        return pendingCritStrike
                && !onGround
                && Double.isFinite(vy)
                && vy >= -0.02
                && pendingCritTicks < MAX_PENDING_CRIT_WAIT_TICKS;
    }

    /**
     * Returns {@code true} only for transient active combat clips (shield block / mid-swing /
     * lunge / bash / parry / dodge / flinch) that should be cleared on {@link #disengage}.
     * Returns {@code false} for {@link #ANIM_VICTORY_SALUTE} (which expires naturally via
     * {@link CompanionAnimationController}) and non-combat animations.
     */
    public static boolean isClearableCombatAnimation(String animId) {
        if (animId == null || animId.isEmpty()) {
            return false;
        }
        return ANIM_SHIELD_BLOCK.equals(animId)
                || ANIM_SWORD_SLASH_1.equals(animId)
                || ANIM_SWORD_SLASH_2.equals(animId)
                || ANIM_SWORD_CLEAVE_3.equals(animId)
                || ANIM_SWORD_LUNGE.equals(animId)
                || ANIM_AXE_SLAM.equals(animId)
                || ANIM_SHIELD_BASH.equals(animId)
                || ANIM_PARRY_DEFLECT.equals(animId)
                || ANIM_DODGE_ROLL.equals(animId)
                || ANIM_HIT_FLINCH.equals(animId);
    }

    /**
     * Computes archetype- &amp; cooldown-synced ideal combat spacing:
     * <ul>
     *   <li>Swelling Creeper: {@link #CREEPER_SAFE_SPACING} ({@code 5.5} blocks).</li>
     *   <li>Non-swelling Creeper: {@link #CREEPER_STRIKE_SPACING} ({@code 3.8} blocks), weaving in slightly
     *       just before strike ready.</li>
     *   <li>Axe shield-breaker: {@link #AXE_SAFE_SPACING} ({@code 3.4} blocks) during cooldown to avoid
     *       close chop arc, stepping in right before swing.</li>
     *   <li>Ranged hostile (Skeleton/Witch): tight {@link #RANGED_PRESSURE_SPACING} ({@code 2.0} blocks)
     *       to break aim tracking.</li>
     *   <li>Standard melee: outer sweet spot of reach during cooldown, gliding inward as cooldown finishes.</li>
     * </ul>
     */
    public static double computeDesiredStrafeSpacing(
            double meleeReach,
            boolean targetIsCreeper,
            boolean targetSwellingCreeper,
            boolean targetIsAxeBreaker,
            boolean targetIsRanged,
            int attackCooldownTicks,
            int maxAttackCooldownTicks
    ) {
        double reach = Double.isFinite(meleeReach) ? Math.max(2.6, Math.min(MAX_MELEE_REACH, meleeReach)) : DEFAULT_MELEE_REACH;
        if (targetSwellingCreeper) {
            return CREEPER_SAFE_SPACING;
        }
        int cd = Math.max(0, attackCooldownTicks);
        int maxCd = Math.max(MIN_ATTACK_COOLDOWN_TICKS, maxAttackCooldownTicks);
        double cdFrac = Math.min(1.0, (double) cd / maxCd);

        if (targetIsCreeper) {
            return cd <= 2 ? Math.max(2.8, reach - 0.25) : CREEPER_STRIKE_SPACING;
        }
        if (targetIsAxeBreaker) {
            return cd <= 3 ? Math.max(2.55, reach - 0.35) : Math.max(AXE_SAFE_SPACING, reach + 0.15);
        }
        if (targetIsRanged) {
            return RANGED_PRESSURE_SPACING;
        }
        // Standard melee rhythm: weave slightly outward early in cooldown, glide inward as strike readies.
        double baseSpacing = Math.max(2.15, reach - 0.55);
        double weaveOffset = cd <= 3 ? -0.30 : (cdFrac * 0.45);
        return Math.max(1.85, Math.min(reach + 0.25, baseSpacing + weaveOffset));
    }

    /**
     * Computes a lateral tactical strafe/spacing destination around {@code (tx, ty, tz)} that
     * circles in {@code strafeDir} ({@code +1} or {@code -1}) while nudging radial distance toward
     * {@code desiredDist}.
     */
    public static double[] computeTacticalStrafePoint(
            double cx, double cy, double cz,
            double tx, double ty, double tz,
            double desiredDist,
            int strafeDir,
            double stepDist
    ) {
        double[] out = new double[3];
        computeTacticalStrafePointInto(cx, cy, cz, tx, ty, tz, desiredDist, strafeDir, stepDist, out);
        return out;
    }

    /**
     * Zero-allocation variant of {@link #computeTacticalStrafePoint} writing {@code [x, y, z]} into
     * caller-provided {@code out} (length {@code >= 3}).
     */
    public static void computeTacticalStrafePointInto(
            double cx, double cy, double cz,
            double tx, double ty, double tz,
            double desiredDist,
            int strafeDir,
            double stepDist,
            double[] out
    ) {
        computeOptimalStrafePointInto(cx, cy, cz, tx, ty, tz, desiredDist, strafeDir, stepDist, 0.0, out);
    }

    /**
     * Zero-allocation smooth strafe destination calculator with configurable radial deadband
     * (prevents forward/backward jitter when already inside the ideal spacing band).
     */
    public static void computeOptimalStrafePointInto(
            double cx, double cy, double cz,
            double tx, double ty, double tz,
            double desiredDist,
            int strafeDir,
            double stepDist,
            double radialDeadband,
            double[] out
    ) {
        double dx = tx - cx;
        double dz = tz - cz;
        double horiz = Math.hypot(dx, dz);
        double step = Math.max(0.8, Math.min(3.0, Double.isFinite(stepDist) ? stepDist : 1.6));
        int sign = strafeDir >= 0 ? 1 : -1;
        if (horiz < 1.0e-4) {
            out[0] = cx + sign * step;
            out[1] = cy;
            out[2] = cz;
            return;
        }
        double ux = dx / horiz;
        double uz = dz / horiz;
        // Lateral tangent vector perpendicular to target vector.
        double latX = -uz * sign;
        double latZ = ux * sign;
        // Radial adjustment to hold ideal spacing with optional anti-oscillation deadband.
        double radialErr = horiz - Math.max(1.5, desiredDist);
        double deadband = Double.isFinite(radialDeadband) ? Math.max(0.0, radialDeadband) : 0.0;
        double effectiveErr;
        if (Math.abs(radialErr) <= deadband) {
            effectiveErr = 0.0;
        } else {
            effectiveErr = radialErr > 0.0 ? (radialErr - deadband) : (radialErr + deadband);
        }
        double radWeight = Math.max(-0.85, Math.min(0.65, effectiveErr * 0.45));
        double mx = latX * 0.85 + ux * radWeight;
        double mz = latZ * 0.85 + uz * radWeight;
        double mLen = Math.hypot(mx, mz);
        if (mLen < 1.0e-4) {
            out[0] = cx + latX * step;
            out[1] = cy;
            out[2] = cz + latZ * step;
            return;
        }
        double invLen = step / mLen;
        out[0] = cx + mx * invLen;
        out[1] = cy;
        out[2] = cz + mz * invLen;
    }

    // =========================================================================
    // Internal Tactical & Combat Execution Helpers (Zero-Alloc Hot Loops)
    // =========================================================================

    private static float performMeleeAttack(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            MeleeWeaponClass weaponClass,
            int comboStep,
            boolean isCrit,
            boolean isSprintStrike,
            boolean isShieldCounter
    ) {
        float hpBefore = target.getHealth();
        ItemStack weapon = companion.getMainHandItem();
        DamageSource primarySource = weapon.getDamageSource(companion);
        boolean hurt = false;

        try {
            if (isCrit) {
                float baseDmg = (float) companion.getAttributeValue(Attributes.ATTACK_DAMAGE);
                float modDmg = EnchantmentHelper.modifyDamage(level, weapon, target, primarySource, baseDmg);
                modDmg += weapon.getItem().getAttackDamageBonus(target, modDmg, primarySource);
                float critDmg = Math.max(1.5F, modDmg * CRIT_DAMAGE_MULTIPLIER);

                hurt = target.hurtServer(level, primarySource, critDmg);
                if (hurt) {
                    applyKnockback(level, companion, target, weapon, primarySource, 0.55F, critDmg);
                    if (!weapon.isEmpty() && weapon.hurtEnemy(target, companion)) {
                        weapon.postHurtEnemy(target, companion);
                    }
                    EnchantmentHelper.doPostAttackEffectsWithItemSource(level, target, primarySource, weapon);
                    level.sendParticles(ParticleTypes.CRIT,
                            target.getX(), target.getY() + target.getBbHeight() * 0.55, target.getZ(),
                            10, 0.3, 0.3, 0.3, 0.15);
                    level.playSound(null, target.getX(), target.getY(), target.getZ(),
                            SoundEvents.PLAYER_ATTACK_CRIT, SoundSource.NEUTRAL, 0.9F, 1.0F);
                }
            }

            if (!hurt && target.isAlive()) {
                hurt = companion.doHurtTarget(level, target);
                if (hurt) {
                    level.playSound(null, target.getX(), target.getY(), target.getZ(),
                            isSprintStrike ? SoundEvents.PLAYER_ATTACK_KNOCKBACK : SoundEvents.PLAYER_ATTACK_STRONG,
                            SoundSource.NEUTRAL, 0.78F, 1.0F);
                    if (isSprintStrike && target.isAlive()) {
                        float dealt = Math.max(1.0F, hpBefore - target.getHealth());
                        applyKnockback(level, companion, target, weapon, primarySource, 0.45F, dealt);
                    } else if (isShieldCounter && target.isAlive()) {
                        float dealt = Math.max(1.0F, hpBefore - target.getHealth());
                        applyKnockback(level, companion, target, weapon, primarySource, 0.42F, dealt);
                    }
                }
            }

            // Modded weapon fallback via FakePlayer if direct entity attack did not connect.
            if (!hurt && target.isAlive()) {
                CompanionFakePlayerBridge.ActionResult fpRes =
                        companion.getFakePlayerBridge().attackEntity(companion, target);
                hurt = fpRes.ok() && (target.getHealth() < hpBefore || !target.isAlive());
            }

            // Extra knockback on Creepers so they are shoved out of blast radius.
            if (hurt && target instanceof Creeper && target.isAlive()) {
                double dx = companion.getX() - target.getX();
                double dz = companion.getZ() - target.getZ();
                float dealt = Math.max(1.0F, hpBefore - target.getHealth());
                double kb = isSprintStrike ? 0.70 : 0.55;
                target.knockback(kb, dx, dz, primarySource, dealt);
            }

            // 3rd sword combo finisher: sweeping cleave against up to 3 nearby hostiles (zero-alloc).
            if (hurt && comboStep == 2
                    && (weaponClass == MeleeWeaponClass.SWORD || weaponClass == MeleeWeaponClass.GENERIC_MELEE)) {
                applySwordCleave(level, companion, target, weapon);
            }
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] Melee strike error against {}: {}", target.getName().getString(), t.toString());
        }

        return Math.max(0.0F, hpBefore - Math.max(0.0F, target.getHealth()));
    }

    private static void applySwordCleave(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity primaryTarget,
            ItemStack weapon
    ) {
        level.sendParticles(ParticleTypes.SWEEP_ATTACK,
                primaryTarget.getX(), primaryTarget.getY() + primaryTarget.getBbHeight() * 0.5, primaryTarget.getZ(),
                1, 0.0, 0.0, 0.0, 0.0);
        level.playSound(null, companion.getX(), companion.getY(), companion.getZ(),
                SoundEvents.PLAYER_ATTACK_SWEEP, SoundSource.NEUTRAL, 0.8F, 1.0F);

        LevelEntityGetter<Entity> entityGetter = level.getEntities();
        if (entityGetter == null) {
            return;
        }

        float baseDmg = (float) companion.getAttributeValue(Attributes.ATTACK_DAMAGE);
        float cleaveDmg = Math.max(2.0F, baseDmg * 0.35F);
        DamageSource source = weapon.getDamageSource(companion);
        AABB sweepBox = primaryTarget.getBoundingBox().inflate(SWEEP_CLEAVE_RADIUS, 0.75, SWEEP_CLEAVE_RADIUS);

        CleaveCollectorConsumer collector = SCAN_SCRATCH.get().cleaveCollector;
        collector.begin(companion, primaryTarget);
        try {
            entityGetter.get(LIVING_ENTITY_TYPE_TEST, sweepBox, collector);
            for (int i = 0; i < collector.count; i++) {
                LivingEntity extra = collector.targets[i];
                if (extra != null && extra.isAlive() && extra.hurtServer(level, source, cleaveDmg)) {
                    double dx = companion.getX() - extra.getX();
                    double dz = companion.getZ() - extra.getZ();
                    extra.knockback(0.35, dx, dz, source, cleaveDmg);
                }
            }
        } finally {
            collector.reset();
        }
    }

    private static void applyKnockback(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            ItemStack weapon,
            DamageSource source,
            float baseStrength,
            float damage
    ) {
        float kb = EnchantmentHelper.modifyKnockback(level, weapon, target, source, baseStrength);
        if (kb > 0.0F) {
            double dx = companion.getX() - target.getX();
            double dz = companion.getZ() - target.getZ();
            target.knockback(kb * 0.5F, dx, dz, source, damage);
        }
    }

    private static boolean executeHazardSafeStrafe(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            MeleeCombatState state,
            double desiredDist
    ) {
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();
        double tx = target.getX();
        double ty = target.getY();
        double tz = target.getZ();
        double[] raw = state.strafeOut;
        double[] safe = state.safeMoveOut;

        // Try current direction (1.8m then tight 1.2m step), then opposite direction if blocked.
        for (int attempt = 0; attempt < 3; attempt++) {
            int dir = attempt < 2 ? state.strafeDir : -state.strafeDir;
            double stepDist = attempt == 1 ? 1.2 : 1.8;
            computeOptimalStrafePointInto(cx, cy, cz, tx, ty, tz, desiredDist, dir, stepDist, STRAFE_RADIAL_DEADBAND, raw);
            if (findSafeTacticalMovePos(level, companion, state, raw[0], raw[1], raw[2], safe)) {
                if (dir != state.strafeDir && state.strafeFlipCooldownTicks <= 0) {
                    state.strafeDir = dir;
                    state.strafeFlipCooldownTicks = STRAFE_FLIP_COOLDOWN_TICKS;
                }
                CompanionPathNavigator.moveTo(companion, safe[0], safe[1], safe[2], 1.18, 0.8);
                return true;
            }
        }
        return false;
    }

    private static boolean moveSafelyAwayFrom(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity threat,
            MeleeCombatState state,
            double targetDist,
            double speed
    ) {
        double cx = companion.getX();
        double cy = companion.getY();
        double cz = companion.getZ();
        double dx = cx - threat.getX();
        double dz = cz - threat.getZ();
        double horiz = Math.hypot(dx, dz);
        double ux = horiz > 1.0e-4 ? dx / horiz : 1.0;
        double uz = horiz > 1.0e-4 ? dz / horiz : 0.0;
        double step = Math.max(2.0, Math.min(4.5, targetDist - horiz + 1.5));
        double[] safe = state.safeMoveOut;

        for (int i = 0; i < RETREAT_COS.length; i++) {
            double cos = RETREAT_COS[i];
            double sin = RETREAT_SIN[i];
            double rx = ux * cos - uz * sin;
            double rz = ux * sin + uz * cos;
            if (findSafeTacticalMovePos(level, companion, state, cx + rx * step, cy, cz + rz * step, safe)) {
                CompanionPathNavigator.moveTo(companion, safe[0], safe[1], safe[2], speed, 0.9);
                return true;
            }
        }
        return false;
    }

    /**
     * Zero-allocation tactical step validation against lava, fire, cactus, deep fluid, and
     * void/cliff drops via {@link CompanionPathNavigator#isSafeStandPos}.
     */
    private static boolean findSafeTacticalMovePos(
            ServerLevel level,
            OalgoCompanionEntity companion,
            MeleeCombatState state,
            double desiredX,
            double desiredY,
            double desiredZ,
            double[] out
    ) {
        int px = (int) Math.floor(desiredX);
        int py = (int) Math.floor(desiredY);
        int pz = (int) Math.floor(desiredZ);
        BlockPos.MutableBlockPos probe = state.probePos.set(px, py, pz);
        if (!level.isLoaded(probe)) {
            return false;
        }
        BlockPos.MutableBlockPos cand = state.candPos;
        BlockPos.MutableBlockPos mid = state.midPos;
        double compX = companion.getX();
        double compY = companion.getY();
        double compZ = companion.getZ();

        for (int dy : STRAFE_DY_ORDER) {
            cand.set(px, py + dy, pz);
            if (!CompanionPathNavigator.isSafeStandPos(level, cand)) {
                continue;
            }
            int midX = (int) Math.floor((compX + px + 0.5) * 0.5);
            int midY = (int) Math.floor(Math.min(compY, py + dy));
            int midZ = (int) Math.floor((compZ + pz + 0.5) * 0.5);
            mid.set(midX, midY, midZ);
            if (isCellSafeToCross(level, mid, state.checkPos)) {
                out[0] = px + 0.5;
                out[1] = py + dy;
                out[2] = pz + 0.5;
                return true;
            }
        }
        return false;
    }

    private static boolean isCellSafeToCross(
            ServerLevel level,
            BlockPos.MutableBlockPos pos,
            BlockPos.MutableBlockPos scratch
    ) {
        if (!level.isLoaded(pos)) {
            return false;
        }
        if (!level.getFluidState(pos).isEmpty()) {
            return false;
        }
        int x = pos.getX();
        int y = pos.getY();
        int z = pos.getZ();
        int minY = level.getMinY();

        scratch.set(x, y - 1, z);
        if (!level.getFluidState(scratch).isEmpty()) {
            return false;
        }
        // Check for deep cliff/void drop (> 3 blocks of air underneath).
        for (int dy = 1; dy <= 3; dy++) {
            int by = y - dy;
            if (by < minY) {
                return false;
            }
            scratch.set(x, by, z);
            if (!level.getFluidState(scratch).isEmpty()) {
                return false;
            }
            if (!level.getBlockState(scratch).getCollisionShape(level, scratch).isEmpty()) {
                return true;
            }
        }
        return false;
    }

    private static boolean isGroundSafeForCritJump(
            ServerLevel level,
            OalgoCompanionEntity companion,
            MeleeCombatState state
    ) {
        int bx = companion.getBlockX();
        int by = companion.getBlockY();
        int bz = companion.getBlockZ();
        state.probePos.set(bx, by, bz);
        state.checkPos.set(bx, by + 2, bz);
        return CompanionPathNavigator.isSafeStandPos(level, state.probePos)
                && level.getBlockState(state.checkPos).getCollisionShape(level, state.checkPos).isEmpty();
    }

    private static boolean hasOtherHostilesNearby(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity defeatedTarget,
            double radius
    ) {
        LevelEntityGetter<Entity> entityGetter = level.getEntities();
        if (entityGetter == null) {
            return false;
        }
        AABB box = companion.getBoundingBox().inflate(radius, 6.0, radius);
        OtherHostileConsumer consumer = SCAN_SCRATCH.get().otherHostile;
        consumer.begin(companion, defeatedTarget);
        try {
            entityGetter.get(LIVING_ENTITY_TYPE_TEST, box, consumer);
            return consumer.found;
        } finally {
            consumer.reset();
        }
    }

    private static float getCreeperSwellProgress(Creeper creeper) {
        if (creeper == null) {
            return 0.0F;
        }
        if (creeper.isIgnited()) {
            return 1.0F;
        }
        return Math.max(0.0F, Math.min(1.0F, creeper.getSwelling(0.0F)));
    }

    private static boolean isCreeperSwelling(Creeper creeper) {
        return creeper != null && (creeper.getSwellDir() > 0 || creeper.getSwelling(0.0F) > 0.12F || creeper.isIgnited());
    }

    private static boolean isRangedHostileEntity(LivingEntity candidate) {
        return candidate instanceof AbstractSkeleton
                || candidate instanceof RangedAttackMob
                || candidate instanceof CrossbowAttackMob;
    }

    private static boolean isCrossbowCharged(LivingEntity mob) {
        if (mob == null) {
            return false;
        }
        ItemStack main = mob.getMainHandItem();
        if (main.getItem() instanceof CrossbowItem && CrossbowItem.isCharged(main)) {
            return true;
        }
        ItemStack off = mob.getOffhandItem();
        return off.getItem() instanceof CrossbowItem && CrossbowItem.isCharged(off);
    }

    private static int extractRangedDrawTicks(LivingEntity mob) {
        if (mob == null) {
            return 0;
        }
        if (mob.isUsingItem()) {
            return mob.getTicksUsingItem();
        }
        // Aggressive ranged mobs without bow/crossbow item-use (e.g. Blaze/modded casters) signal -1.
        if (mob instanceof AbstractSkeleton || mob instanceof CrossbowAttackMob) {
            return 0;
        }
        return -1;
    }

    private static boolean isRangedMobAimingAt(
            LivingEntity mob,
            OalgoCompanionEntity companion,
            LivingEntity owner
    ) {
        if (mob == null || !mob.isAlive()) {
            return false;
        }
        if (!isRangedHostileEntity(mob) || mob instanceof Witch) {
            return false;
        }
        LivingEntity mobTarget = mob instanceof Mob m ? m.getTarget() : null;
        boolean targetingUs = mobTarget == null
                || mobTarget == companion
                || mobTarget.getUUID().equals(companion.getUUID())
                || (owner != null && (mobTarget == owner || mobTarget.getUUID().equals(owner.getUUID())));
        if (!targetingUs) {
            return false;
        }
        boolean drawing = mob.isUsingItem()
                || isCrossbowCharged(mob)
                || (mob instanceof Mob m && m.isAggressive());
        return drawing && companion.hasLineOfSight(mob);
    }

    private static void faceTarget(OalgoCompanionEntity companion, LivingEntity target) {
        companion.getLookControl().setLookAt(target, 45.0F, 45.0F);
        double dx = target.getX() - companion.getX();
        double dz = target.getZ() - companion.getZ();
        if (dx * dx + dz * dz > 1.0e-6) {
            float yaw = (float) (Math.toDegrees(Math.atan2(dz, dx)) - 90.0);
            companion.setYRot(yaw);
            companion.setYHeadRot(yaw);
            companion.setYBodyRot(yaw);
        }
    }

    private static void raiseShield(OalgoCompanionEntity companion, MeleeCombatState state) {
        if (!companion.isUsingItem() || companion.getUsedItemHand() != InteractionHand.OFF_HAND) {
            companion.startUsingItem(InteractionHand.OFF_HAND);
        }
        if (!state.shieldBlocking || !ANIM_SHIELD_BLOCK.equals(state.activeCombatAnim)
                || state.shieldAnimRefreshTicks <= 0) {
            state.shieldBlocking = true;
            state.shieldAnimRefreshTicks = SHIELD_ANIM_REFRESH_TICKS;
            float blockBlend = selectCombatAnimationBlendSec(state.activeCombatAnim, ANIM_SHIELD_BLOCK);
            playTrackedCombatAnim(companion, state, ANIM_SHIELD_BLOCK, 1.0F, blockBlend, true,
                    ANIM_LAYER_UPPER, SHIELD_ANIM_TTL_SEC);
        }
    }

    private static void lowerShield(OalgoCompanionEntity companion, MeleeCombatState state) {
        if (companion.isUsingItem() && companion.getUsedItemHand() == InteractionHand.OFF_HAND) {
            companion.stopUsingItem();
        }
        state.shieldBlocking = false;
        state.shieldHoldTicks = 0;
        state.shieldAnimRefreshTicks = 0;
        if (ANIM_SHIELD_BLOCK.equals(state.activeCombatAnim)) {
            clearTrackedCombatAnim(companion, state);
        }
    }

    private static void releaseCombatHold(OalgoCompanionEntity companion) {
        companion.setSprinting(false);
        MeleeCombatState state = STATES.get(companion.getUUID());
        if (state == null) {
            return;
        }
        synchronized (state) {
            state.pendingCritStrike = false;
            state.pendingCritTicks = 0;
            state.wasSprintApproaching = false;
            if (state.shieldBlocking) {
                lowerShield(companion, state);
            }
        }
    }

    private static void playTrackedCombatAnim(
            OalgoCompanionEntity companion,
            MeleeCombatState state,
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            float durationSec
    ) {
        boolean triggered = CompanionAnimationController.triggerActionAnimation(
                companion, animId, speed, blendSec, loop, layer, durationSec);
        if (triggered) {
            state.activeCombatAnim = animId;
        }
    }

    private static void clearTrackedCombatAnim(OalgoCompanionEntity companion, MeleeCombatState state) {
        String tracked = state.activeCombatAnim;
        state.activeCombatAnim = "";
        if (!isClearableCombatAnimation(tracked)) {
            // Never wipe ANIM_VICTORY_SALUTE (let it play & auto-expire) or unrelated/manual animations.
            return;
        }
        if (CompanionAnimationController.hasActiveManualAnimation(companion.getUUID())) {
            return;
        }
        CompanionAnimationController.AnimationState active =
                CompanionAnimationController.getActiveState(companion.getUUID());
        if (active != null && active.isActive() && tracked.equals(active.animId())) {
            float exitBlend = selectCombatAnimationBlendSec(tracked, CompanionAnimationController.ANIM_AUTO);
            CompanionAnimationController.stopAnimation(companion, exitBlend);
        }
    }

    private static double computeEffectiveMeleeReach(OalgoCompanionEntity companion, LivingEntity target) {
        double reach = DEFAULT_MELEE_REACH + target.getBbWidth() * 0.5;
        return Math.max(2.6, Math.min(MAX_MELEE_REACH, reach));
    }

    private static boolean isRangedOrFirearmStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return isRangedOrFirearmStack(stack, itemIdInfoOf(stack));
    }

    private static boolean isRangedOrFirearmStack(ItemStack stack, CachedItemIdInfo info) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.getItem() instanceof BowItem || stack.getItem() instanceof CrossbowItem
                || stack.is(Tags.Items.TOOLS_BOW) || stack.is(Tags.Items.TOOLS_CROSSBOW)
                || stack.is(Tags.Items.RANGED_WEAPON_TOOLS)) {
            return true;
        }
        return info.isRangedId();
    }

    private static boolean isMiningUtilityStack(ItemStack stack, CachedItemIdInfo info) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.is(ItemTags.PICKAXES) || stack.is(ItemTags.SHOVELS) || stack.is(ItemTags.HOES)) {
            return true;
        }
        return info.isMiningUtilityId();
    }

    private static double scoreShieldStack(ItemStack stack, CachedItemIdInfo info) {
        if (!isShieldStack(stack, info)) {
            return 0.0;
        }
        int maxDur = stack.isDamageableItem() ? Math.max(1, stack.getMaxDamage()) : 336;
        double dur = durabilityRatio(stack);
        double bonus = stack.has(DataComponents.BLOCKS_ATTACKS) ? 25.0 : 0.0;
        if (stack.getItem() instanceof ShieldItem) {
            bonus += 10.0;
        }
        return 100.0 + bonus + maxDur * 0.2 * (0.25 + 0.75 * dur);
    }

    private static double estimateEnchantmentDamageBonus(ItemStack stack) {
        ItemEnchantments enchs = stack.getEnchantments();
        if (enchs == null || enchs.isEmpty()) {
            return 0.0;
        }
        double bonus = 0.0;
        for (var entry : enchs.entrySet()) {
            int lvl = entry.getIntValue();
            if (lvl <= 0) {
                continue;
            }
            Holder<Enchantment> holder = entry.getKey();
            Optional<ResourceKey<Enchantment>> keyOpt = holder.unwrapKey();
            if (keyOpt.isEmpty()) {
                continue;
            }
            String path = keyOpt.get().identifier().getPath();
            int len = path.length();
            if (equalsAsciiIgnoreCase(path, 0, len, "sharpness")) {
                bonus += 0.5 * lvl + 0.5;
            } else if (equalsAsciiIgnoreCase(path, 0, len, "smite")
                    || equalsAsciiIgnoreCase(path, 0, len, "bane_of_arthropods")) {
                bonus += 0.6 * lvl;
            } else if (equalsAsciiIgnoreCase(path, 0, len, "fire_aspect")) {
                bonus += 1.2 * lvl;
            } else if (equalsAsciiIgnoreCase(path, 0, len, "sweeping_edge")) {
                bonus += 0.6 * lvl;
            } else if (equalsAsciiIgnoreCase(path, 0, len, "knockback")) {
                bonus += 0.3 * lvl;
            } else if (equalsAsciiIgnoreCase(path, 0, len, "density")
                    || equalsAsciiIgnoreCase(path, 0, len, "breach")) {
                bonus += 0.8 * lvl;
            } else if (equalsAsciiIgnoreCase(path, 0, len, "impaling")) {
                bonus += 0.5 * lvl;
            } else if (containsAsciiIgnoreCase(path, 0, len, "sharp")
                    || containsAsciiIgnoreCase(path, 0, len, "damage")
                    || containsAsciiIgnoreCase(path, 0, len, "vorpal")) {
                bonus += 0.5 * lvl;
            }
        }
        return bonus;
    }

    private static double extractAttributeSum(
            ItemStack stack,
            EquipmentSlot slot,
            Holder<Attribute> attribute
    ) {
        ItemAttributeModifiers mods = stack.get(DataComponents.ATTRIBUTE_MODIFIERS);
        if (mods == null) {
            return 0.0;
        }
        double add = 0.0;
        double multBase = 0.0;
        List<ItemAttributeModifiers.Entry> entries = mods.modifiers();
        for (int i = 0, n = entries.size(); i < n; i++) {
            ItemAttributeModifiers.Entry entry = entries.get(i);
            if (entry.slot().test(slot) && entry.attribute().equals(attribute)) {
                AttributeModifier mod = entry.modifier();
                if (mod.operation() == AttributeModifier.Operation.ADD_VALUE) {
                    add += mod.amount();
                } else if (mod.operation() == AttributeModifier.Operation.ADD_MULTIPLIED_BASE) {
                    multBase += mod.amount();
                }
            }
        }
        return add * (1.0 + multBase);
    }

    private static double durabilityRatio(ItemStack stack) {
        if (stack == null || !stack.isDamageableItem()) {
            return 1.0;
        }
        int max = stack.getMaxDamage();
        if (max <= 0) {
            return 1.0;
        }
        return Math.max(0.0, Math.min(1.0, (double) (max - stack.getDamageValue()) / max));
    }

    private static double defaultSpeedForClass(MeleeWeaponClass cls) {
        if (cls == null) {
            return 1.6;
        }
        return switch (cls) {
            case SWORD -> 1.6;
            case AXE -> 1.0;
            case HAMMER -> 0.8;
            case TRIDENT -> 1.1;
            case GENERIC_MELEE -> 1.3;
            case UNARMED -> 2.0;
        };
    }

    private static CachedItemIdInfo itemIdInfoOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return CachedItemIdInfo.EMPTY;
        }
        Item item = stack.getItem();
        CachedItemIdInfo cached = ITEM_ID_INFO_CACHE.get(item);
        if (cached != null) {
            return cached;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        String id = key != null ? key.toString() : "";
        if (id.isEmpty()) {
            return CachedItemIdInfo.EMPTY;
        }
        int colon = id.indexOf(':');
        int pathStart = colon >= 0 ? colon + 1 : 0;
        int pathEnd = id.length();
        MeleeWeaponClass idClass = classifyMeleeWeaponId(id);
        boolean isShield = isShieldItemId(id);
        boolean isRanged = isRangedOrFirearmId(id);
        boolean isMining = pathStart < pathEnd && matchesMiningUtilityToken(id, pathStart, pathEnd);
        boolean isAxe = idClass == MeleeWeaponClass.AXE;
        boolean isTotem = containsAsciiIgnoreCase(id, 0, pathEnd, "totem_of_undying");
        double heuristicDps = computeHeuristicMeleeDps(id);
        CachedItemIdInfo computed = new CachedItemIdInfo(
                id, idClass, isShield, isRanged, isMining, isAxe, isTotem, heuristicDps);
        if (ITEM_ID_INFO_CACHE.size() >= MAX_ITEM_META_CACHE) {
            ITEM_ID_INFO_CACHE.clear();
        }
        ITEM_ID_INFO_CACHE.putIfAbsent(item, computed);
        return computed;
    }

    private static MeleeCombatState stateOf(UUID companionId) {
        MeleeCombatState existing = STATES.get(companionId);
        if (existing != null) {
            return existing;
        }
        if (STATES.size() >= MAX_STATE_ENTRIES_BEFORE_PRUNE) {
            long cutoff = System.nanoTime() - STALE_STATE_EVICT_NANOS;
            STATES.entrySet().removeIf(e -> e.getValue().lastUsedNanos < cutoff);
        }
        return STATES.computeIfAbsent(companionId, id -> new MeleeCombatState());
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.round(v * 100.0) / 100.0 : 0.0;
    }

    // =========================================================================
    // Zero-Allocation ASCII Token & Substring Scanners (100% Regex Parity)
    // =========================================================================

    private static char toLowerAscii(char c) {
        return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
    }

    private static int indexOfChar(String s, int start, int end, char ch) {
        for (int i = start; i < end; i++) {
            if (s.charAt(i) == ch) {
                return i;
            }
        }
        return -1;
    }

    private static boolean equalsAsciiIgnoreCase(String s, int start, int end, String lowerLit) {
        int len = lowerLit.length();
        if (end - start != len) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (toLowerAscii(s.charAt(start + i)) != lowerLit.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean endsWithAsciiIgnoreCase(String s, int start, int end, String lowerSuffix) {
        int len = lowerSuffix.length();
        if (end - start < len) {
            return false;
        }
        int base = end - len;
        for (int i = 0; i < len; i++) {
            if (toLowerAscii(s.charAt(base + i)) != lowerSuffix.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsAsciiIgnoreCase(String s, int start, int end, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        int limit = end - nLen;
        if (limit < start) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        for (int i = start; i <= limit; i++) {
            if (toLowerAscii(s.charAt(i)) == first) {
                int j = 1;
                while (j < nLen && toLowerAscii(s.charAt(i + j)) == lowerNeedle.charAt(j)) {
                    j++;
                }
                if (j == nLen) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean matchesBoundedAt(String s, int pos, int end, String lowerLit) {
        int len = lowerLit.length();
        int after = pos + len;
        if (after > end) {
            return false;
        }
        if (after < end && s.charAt(after) != '_') {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (toLowerAscii(s.charAt(pos + i)) != lowerLit.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean isShieldPath(String s, int pathStart, int pathEnd) {
        if (containsAsciiIgnoreCase(s, pathStart, pathEnd, "generator")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "projector")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "core")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "block")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "module")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "upgrade")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "plate")
                || containsAsciiIgnoreCase(s, pathStart, pathEnd, "emitter")) {
            return false;
        }
        return matchesShieldToken(s, pathStart, pathEnd);
    }

    private static boolean isRangedOrFirearmRange(
            String s,
            int nsStart,
            int nsEnd,
            boolean hasColon,
            int pathStart,
            int pathEnd
    ) {
        if (hasColon && (equalsAsciiIgnoreCase(s, nsStart, nsEnd, "tacz")
                || equalsAsciiIgnoreCase(s, nsStart, nsEnd, "pointblank")
                || equalsAsciiIgnoreCase(s, nsStart, nsEnd, "jeg")
                || equalsAsciiIgnoreCase(s, nsStart, nsEnd, "jegn")
                || equalsAsciiIgnoreCase(s, nsStart, nsEnd, "ntgl")
                || equalsAsciiIgnoreCase(s, nsStart, nsEnd, "nukateam"))) {
            if (!containsAsciiIgnoreCase(s, pathStart, pathEnd, "knife")
                    && !containsAsciiIgnoreCase(s, pathStart, pathEnd, "melee")
                    && !containsAsciiIgnoreCase(s, pathStart, pathEnd, "bayonet")
                    && !containsAsciiIgnoreCase(s, pathStart, pathEnd, "sledge")) {
                return true;
            }
        }
        if (equalsAsciiIgnoreCase(s, pathStart, pathEnd, "bow")
                || endsWithAsciiIgnoreCase(s, pathStart, pathEnd, "_bow")) {
            return !containsAsciiIgnoreCase(s, pathStart, pathEnd, "bowl")
                    && !containsAsciiIgnoreCase(s, pathStart, pathEnd, "rainbow")
                    && !containsAsciiIgnoreCase(s, pathStart, pathEnd, "elbow");
        }
        return matchesFirearmToken(s, pathStart, pathEnd);
    }

    private static boolean matchesNonWeaponToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'a' -> matchesBoundedAt(s, pos, pathEnd, "ammo")
                        || matchesBoundedAt(s, pos, pathEnd, "attachment")
                        || matchesBoundedAt(s, pos, pathEnd, "armor")
                        || matchesBoundedAt(s, pos, pathEnd, "arrow");
                case 'b' -> matchesBoundedAt(s, pos, pathEnd, "bullet")
                        || matchesBoundedAt(s, pos, pathEnd, "box")
                        || matchesBoundedAt(s, pos, pathEnd, "bench")
                        || matchesBoundedAt(s, pos, pathEnd, "blueprint")
                        || matchesBoundedAt(s, pos, pathEnd, "block")
                        || matchesBoundedAt(s, pos, pathEnd, "barrel")
                        || matchesBoundedAt(s, pos, pathEnd, "boots")
                        || matchesBoundedAt(s, pos, pathEnd, "backpack")
                        || matchesBoundedAt(s, pos, pathEnd, "bolt")
                        || matchesBoundedAt(s, pos, pathEnd, "bowl");
                case 'c' -> matchesBoundedAt(s, pos, pathEnd, "cartridge")
                        || matchesBoundedAt(s, pos, pathEnd, "casing")
                        || matchesBoundedAt(s, pos, pathEnd, "clip")
                        || matchesBoundedAt(s, pos, pathEnd, "crate")
                        || matchesBoundedAt(s, pos, pathEnd, "case")
                        || matchesBoundedAt(s, pos, pathEnd, "cast")
                        || matchesBoundedAt(s, pos, pathEnd, "core")
                        || matchesBoundedAt(s, pos, pathEnd, "chestplate");
                case 'd' -> matchesBoundedAt(s, pos, pathEnd, "dye");
                case 'f' -> matchesBoundedAt(s, pos, pathEnd, "flashlight");
                case 'g' -> matchesBoundedAt(s, pos, pathEnd, "grip")
                        || matchesBoundedAt(s, pos, pathEnd, "generator");
                case 'h' -> matchesBoundedAt(s, pos, pathEnd, "helmet");
                case 'i' -> matchesBoundedAt(s, pos, pathEnd, "ingot");
                case 'k' -> matchesBoundedAt(s, pos, pathEnd, "kit");
                case 'l' -> matchesBoundedAt(s, pos, pathEnd, "laser")
                        || matchesBoundedAt(s, pos, pathEnd, "leggings");
                case 'm' -> matchesBoundedAt(s, pos, pathEnd, "magazine")
                        || matchesBoundedAt(s, pos, pathEnd, "mag")
                        || matchesBoundedAt(s, pos, pathEnd, "mold")
                        || matchesBoundedAt(s, pos, pathEnd, "muzzle");
                case 'n' -> matchesBoundedAt(s, pos, pathEnd, "nugget");
                case 'o' -> matchesBoundedAt(s, pos, pathEnd, "optic")
                        || matchesBoundedAt(s, pos, pathEnd, "ore");
                case 'p' -> matchesBoundedAt(s, pos, pathEnd, "printer")
                        || matchesBoundedAt(s, pos, pathEnd, "pattern")
                        || matchesBoundedAt(s, pos, pathEnd, "paint")
                        || matchesBoundedAt(s, pos, pathEnd, "part");
                case 'q' -> matchesBoundedAt(s, pos, pathEnd, "quiver");
                case 'r' -> matchesBoundedAt(s, pos, pathEnd, "round")
                        || matchesBoundedAt(s, pos, pathEnd, "raw_")
                        || matchesBoundedAt(s, pos, pathEnd, "repair")
                        || matchesBoundedAt(s, pos, pathEnd, "rainbow");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "shell")
                        || matchesBoundedAt(s, pos, pathEnd, "shard")
                        || matchesBoundedAt(s, pos, pathEnd, "scope")
                        || matchesBoundedAt(s, pos, pathEnd, "silencer")
                        || matchesBoundedAt(s, pos, pathEnd, "suppressor")
                        || matchesBoundedAt(s, pos, pathEnd, "stock")
                        || matchesBoundedAt(s, pos, pathEnd, "skin")
                        || matchesBoundedAt(s, pos, pathEnd, "scrap")
                        || matchesBoundedAt(s, pos, pathEnd, "storage")
                        || matchesBoundedAt(s, pos, pathEnd, "string");
                case 't' -> matchesBoundedAt(s, pos, pathEnd, "table")
                        || matchesBoundedAt(s, pos, pathEnd, "template");
                case 'v' -> matchesBoundedAt(s, pos, pathEnd, "vest");
                case 'w' -> matchesBoundedAt(s, pos, pathEnd, "workbench");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesFirearmToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'a' -> matchesBoundedAt(s, pos, pathEnd, "assault_rifle");
                case 'b' -> matchesBoundedAt(s, pos, pathEnd, "blaster")
                        || matchesBoundedAt(s, pos, pathEnd, "bazooka");
                case 'c' -> matchesBoundedAt(s, pos, pathEnd, "carbine")
                        || matchesBoundedAt(s, pos, pathEnd, "crossbow")
                        || matchesBoundedAt(s, pos, pathEnd, "compound_bow");
                case 'd' -> matchesBoundedAt(s, pos, pathEnd, "dmr");
                case 'f' -> matchesBoundedAt(s, pos, pathEnd, "firearm");
                case 'g' -> matchesBoundedAt(s, pos, pathEnd, "gun");
                case 'h' -> matchesBoundedAt(s, pos, pathEnd, "handgun");
                case 'l' -> matchesBoundedAt(s, pos, pathEnd, "lmg")
                        || matchesBoundedAt(s, pos, pathEnd, "longbow");
                case 'm' -> matchesBoundedAt(s, pos, pathEnd, "minigun")
                        || matchesBoundedAt(s, pos, pathEnd, "machine_gun")
                        || matchesBoundedAt(s, pos, pathEnd, "modern_kinetic_gun");
                case 'p' -> matchesBoundedAt(s, pos, pathEnd, "pistol")
                        || matchesBoundedAt(s, pos, pathEnd, "pdw");
                case 'r' -> matchesBoundedAt(s, pos, pathEnd, "rifle")
                        || matchesBoundedAt(s, pos, pathEnd, "revolver")
                        || matchesBoundedAt(s, pos, pathEnd, "rocket_launcher")
                        || matchesBoundedAt(s, pos, pathEnd, "recurve_bow");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "shotgun")
                        || matchesBoundedAt(s, pos, pathEnd, "sniper")
                        || matchesBoundedAt(s, pos, pathEnd, "smg")
                        || matchesBoundedAt(s, pos, pathEnd, "shortbow");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesSwordToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'b' -> matchesBoundedAt(s, pos, pathEnd, "broadsword")
                        || matchesBoundedAt(s, pos, pathEnd, "blade")
                        || matchesBoundedAt(s, pos, pathEnd, "bayonet");
                case 'c' -> matchesBoundedAt(s, pos, pathEnd, "claymore")
                        || matchesBoundedAt(s, pos, pathEnd, "cutlass");
                case 'd' -> matchesBoundedAt(s, pos, pathEnd, "dagger");
                case 'e' -> matchesBoundedAt(s, pos, pathEnd, "estoc");
                case 'g' -> matchesBoundedAt(s, pos, pathEnd, "greatsword");
                case 'i' -> matchesBoundedAt(s, pos, pathEnd, "incinerator");
                case 'k' -> matchesBoundedAt(s, pos, pathEnd, "katana")
                        || matchesBoundedAt(s, pos, pathEnd, "knife")
                        || matchesBoundedAt(s, pos, pathEnd, "kama");
                case 'l' -> matchesBoundedAt(s, pos, pathEnd, "longsword");
                case 'm' -> matchesBoundedAt(s, pos, pathEnd, "machete");
                case 'r' -> matchesBoundedAt(s, pos, pathEnd, "rapier");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "sword")
                        || matchesBoundedAt(s, pos, pathEnd, "saber")
                        || matchesBoundedAt(s, pos, pathEnd, "sabre")
                        || matchesBoundedAt(s, pos, pathEnd, "scimitar")
                        || matchesBoundedAt(s, pos, pathEnd, "swasher")
                        || matchesBoundedAt(s, pos, pathEnd, "soul_render");
                case 't' -> matchesBoundedAt(s, pos, pathEnd, "tidal_claws");
                case 'v' -> matchesBoundedAt(s, pos, pathEnd, "void_forge");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesAxeToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'a' -> matchesBoundedAt(s, pos, pathEnd, "axe");
                case 'b' -> matchesBoundedAt(s, pos, pathEnd, "battleaxe")
                        || matchesBoundedAt(s, pos, pathEnd, "battle_axe")
                        || matchesBoundedAt(s, pos, pathEnd, "broad_axe");
                case 'c' -> matchesBoundedAt(s, pos, pathEnd, "cleaver");
                case 'e' -> matchesBoundedAt(s, pos, pathEnd, "executioner");
                case 'g' -> matchesBoundedAt(s, pos, pathEnd, "greataxe");
                case 'h' -> matchesBoundedAt(s, pos, pathEnd, "hand_axe")
                        || matchesBoundedAt(s, pos, pathEnd, "halberd")
                        || matchesBoundedAt(s, pos, pathEnd, "hatchet");
                case 't' -> matchesBoundedAt(s, pos, pathEnd, "tomahawk");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesHammerToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'a' -> matchesBoundedAt(s, pos, pathEnd, "annihilator");
                case 'c' -> matchesBoundedAt(s, pos, pathEnd, "club");
                case 'f' -> matchesBoundedAt(s, pos, pathEnd, "flail");
                case 'h' -> matchesBoundedAt(s, pos, pathEnd, "hammer");
                case 'i' -> matchesBoundedAt(s, pos, pathEnd, "infernal_forge");
                case 'm' -> matchesBoundedAt(s, pos, pathEnd, "mace")
                        || matchesBoundedAt(s, pos, pathEnd, "maul")
                        || matchesBoundedAt(s, pos, pathEnd, "morningstar")
                        || matchesBoundedAt(s, pos, pathEnd, "morning_star");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "sledge_hammer")
                        || matchesBoundedAt(s, pos, pathEnd, "sledgehammer");
                case 'v' -> matchesBoundedAt(s, pos, pathEnd, "vein_hammer");
                case 'w' -> matchesBoundedAt(s, pos, pathEnd, "warhammer")
                        || matchesBoundedAt(s, pos, pathEnd, "war_hammer");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesTridentToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'a' -> matchesBoundedAt(s, pos, pathEnd, "astrape");
                case 'c' -> matchesBoundedAt(s, pos, pathEnd, "ceraunus");
                case 'g' -> matchesBoundedAt(s, pos, pathEnd, "glaive");
                case 'h' -> matchesBoundedAt(s, pos, pathEnd, "harpoon");
                case 'j' -> matchesBoundedAt(s, pos, pathEnd, "javelin");
                case 'l' -> matchesBoundedAt(s, pos, pathEnd, "lance");
                case 'n' -> matchesBoundedAt(s, pos, pathEnd, "naginata");
                case 'p' -> matchesBoundedAt(s, pos, pathEnd, "pike")
                        || matchesBoundedAt(s, pos, pathEnd, "partisan");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "spear");
                case 't' -> matchesBoundedAt(s, pos, pathEnd, "trident")
                        || matchesBoundedAt(s, pos, pathEnd, "tidalseeker");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesShieldToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'a' -> matchesBoundedAt(s, pos, pathEnd, "aegis");
                case 'b' -> matchesBoundedAt(s, pos, pathEnd, "buckler")
                        || matchesBoundedAt(s, pos, pathEnd, "bulwark_shield");
                case 'k' -> matchesBoundedAt(s, pos, pathEnd, "kite_shield");
                case 'r' -> matchesBoundedAt(s, pos, pathEnd, "round_shield");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "shield");
                case 't' -> matchesBoundedAt(s, pos, pathEnd, "tower_shield");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }

    private static boolean matchesMiningUtilityToken(String s, int pathStart, int pathEnd) {
        for (int pos = pathStart; pos < pathEnd; ) {
            boolean hit = switch (toLowerAscii(s.charAt(pos))) {
                case 'd' -> matchesBoundedAt(s, pos, pathEnd, "drill");
                case 'h' -> matchesBoundedAt(s, pos, pathEnd, "hoe");
                case 'p' -> matchesBoundedAt(s, pos, pathEnd, "pickaxe")
                        || matchesBoundedAt(s, pos, pathEnd, "paxel");
                case 's' -> matchesBoundedAt(s, pos, pathEnd, "shovel")
                        || matchesBoundedAt(s, pos, pathEnd, "spade")
                        || matchesBoundedAt(s, pos, pathEnd, "shears");
                case 'w' -> matchesBoundedAt(s, pos, pathEnd, "wrench");
                default -> false;
            };
            if (hit) {
                return true;
            }
            int next = s.indexOf('_', pos);
            if (next < 0 || next >= pathEnd) {
                break;
            }
            pos = next + 1;
        }
        return false;
    }
}
