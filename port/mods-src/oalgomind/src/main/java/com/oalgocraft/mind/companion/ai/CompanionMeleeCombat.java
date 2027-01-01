package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.ItemTags;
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
import net.minecraft.world.entity.monster.skeleton.AbstractSkeleton;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.CrossbowItem;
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
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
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
 *       {@link Tags.Items#TOOLS_SHIELD}) into {@code OFF_HAND}.</li>
 *   <li><b>Threat Prioritization</b>: scores nearby hostiles while strictly protecting the owner
 *       (and fellow companions/players/tamed pets) first, elevating Creepers, Skeletons, Witches,
 *       and anything actively attacking the owner.</li>
 *   <li><b>Tactical Melee Movement &amp; Attacks</b>: smart sprint-approach, hazard-safe strafing
 *       validated via {@link CompanionPathNavigator#isSafeStandPos}, Creeper blast-spacing kiting,
 *       safe critical jump-strikes, weapon-paced cooldowns ({@code 12}–{@code 20} ticks), real damage
 *       via {@link OalgoCompanionEntity#doHurtTarget} / {@link CompanionFakePlayerBridge} +
 *       {@link SwingAnimation#DEFAULT}, 3-hit sword combo animation cycling
 *       ({@code combat_sword_slash_1} -&gt; {@code combat_sword_slash_2} -&gt;
 *       {@code combat_sword_cleave_3}) or {@code combat_axe_slam} for axes/hammers, and proactive
 *       shield blocking ({@code combat_shield_block}) against swelling Creepers and aiming
 *       Skeletons/ranged mobs.</li>
 * </ul>
 * <p>
 * Strictly dedicated-server safe (zero client, {@code dev.fbxskins.*}, or {@code com.tacz.*} imports).
 * All pure scoring, classification, cooldown, shield, crit, and strafe calculations are static and
 * unit-testable without Minecraft registry bootstrap.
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
    public static final int MIN_ATTACK_COOLDOWN_TICKS = 12;
    public static final int MAX_ATTACK_COOLDOWN_TICKS = 20;
    public static final int COMBO_RESET_TICKS = 60;
    public static final int MAX_PENDING_CRIT_WAIT_TICKS = 4;

    public static final String ANIM_SWORD_SLASH_1 = "combat_sword_slash_1";
    public static final String ANIM_SWORD_SLASH_2 = "combat_sword_slash_2";
    public static final String ANIM_SWORD_CLEAVE_3 = "combat_sword_cleave_3";
    public static final String ANIM_AXE_SLAM = "combat_axe_slam";
    public static final String ANIM_SHIELD_BLOCK = "combat_shield_block";
    public static final String ANIM_VICTORY_SALUTE = "combat_victory_salute";
    public static final String ANIM_LAYER_UPPER = "UPPER_BODY";
    public static final String ANIM_LAYER_FULL = "FULL_BODY";

    private static final int[] STRAFE_DY_ORDER = {0, 1, -1, -2};
    private static final double[] RETREAT_ANGLE_OFFSETS = {0.0, 35.0, -35.0, 70.0, -70.0};

    private static final double BASE_UNARMED_DAMAGE = 1.0;
    private static final double BASE_ATTACK_SPEED = 4.0;
    private static final int LOADOUT_REFRESH_INTERVAL_TICKS = 20;
    private static final int SHIELD_SCAN_INTERVAL_TICKS = 4;
    private static final int SHIELD_MIN_HOLD_TICKS = 12;
    private static final int SHIELD_ANIM_REFRESH_TICKS = 24;
    private static final float SHIELD_ANIM_TTL_SEC = 2.0F;
    private static final int CRIT_JUMP_COOLDOWN_TICKS = 28;
    private static final int OWNER_HURT_RECENT_TICKS = 120;
    private static final double SHIELD_CREEPER_SWELL_RANGE = 6.5;
    private static final double SHIELD_RANGED_AIM_RANGE = 16.0;
    private static final float CRIT_DAMAGE_MULTIPLIER = 1.5F;
    private static final double SWEEP_CLEAVE_RADIUS = 2.2;
    private static final int SWEEP_MAX_EXTRA_TARGETS = 3;

    // ---- Pure-Java Classification Patterns ----

    private static final Pattern NON_WEAPON_ID = Pattern.compile(
            "(^|_)(ammo|bullet|round|shell|cartridge|magazine|mag|casing|clip|box|crate|case|"
                    + "workbench|bench|table|printer|blueprint|pattern|cast|mold|template|shard|"
                    + "ingot|nugget|ore|raw_|block|attachment|scope|optic|muzzle|silencer|suppressor|"
                    + "stock|grip|barrel|laser|flashlight|skin|paint|dye|core|scrap|generator|"
                    + "part|repair|kit|armor|helmet|chestplate|leggings|boots|vest|backpack|storage|"
                    + "arrow|bolt|quiver|string|bowl|rainbow)(_|$)");

    private static final Pattern FIREARM_ID = Pattern.compile(
            "(^|_)(gun|rifle|pistol|revolver|shotgun|sniper|smg|lmg|carbine|blaster|minigun|"
                    + "bazooka|rocket_launcher|machine_gun|assault_rifle|handgun|firearm|dmr|pdw|"
                    + "modern_kinetic_gun|crossbow|longbow|shortbow|recurve_bow|compound_bow)(_|$)");

    private static final Pattern SWORD_ID = Pattern.compile(
            "(^|_)(sword|katana|greatsword|broadsword|longsword|claymore|rapier|saber|sabre|"
                    + "scimitar|dagger|knife|machete|blade|swasher|kama|bayonet|cutlass|estoc|"
                    + "incinerator|void_forge|soul_render|tidal_claws)(_|$)");

    private static final Pattern AXE_ID = Pattern.compile(
            "(^|_)(axe|battleaxe|battle_axe|greataxe|broad_axe|hand_axe|cleaver|halberd|tomahawk|"
                    + "hatchet|executioner)(_|$)");

    private static final Pattern HAMMER_ID = Pattern.compile(
            "(^|_)(mace|hammer|warhammer|war_hammer|sledge_hammer|sledgehammer|vein_hammer|"
                    + "club|flail|maul|morningstar|morning_star|infernal_forge|annihilator)(_|$)");

    private static final Pattern TRIDENT_ID = Pattern.compile(
            "(^|_)(trident|spear|glaive|lance|pike|javelin|harpoon|naginata|partisan|ceraunus|"
                    + "astrape|tidalseeker)(_|$)");

    private static final Pattern SHIELD_ID = Pattern.compile(
            "(^|_)(shield|buckler|aegis|bulwark_shield|kite_shield|tower_shield|round_shield)(_|$)");

    private static final Pattern MINING_UTILITY_ID = Pattern.compile(
            "(^|_)(pickaxe|shovel|spade|hoe|shears|wrench|paxel|drill)(_|$)");

    private static final ConcurrentHashMap<UUID, MeleeCombatState> STATES = new ConcurrentHashMap<>();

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

    private static final class MeleeCombatState {
        int attackCooldownTicks = 0;
        int comboStep = 0;
        long lastHitGameTick = -1000L;
        int strafeDir = 1;
        int strafeTimerTicks = 30;
        int shieldHoldTicks = 0;
        int shieldAnimRefreshTicks = 0;
        int shieldScanCooldown = 0;
        boolean shieldBlocking = false;
        boolean cachedSecondaryShieldThreat = false;
        UUID cachedSecondaryThreatUuid = null;
        int critJumpCooldownTicks = 0;
        boolean pendingCritStrike = false;
        int pendingCritTicks = 0;
        int loadoutRefreshTicks = 0;
        LoadoutResult cachedLoadout = LoadoutResult.UNARMED;
        String activeCombatAnim = "";
        UUID lastTargetUuid = null;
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
            MeleeWeaponClass cls = classifyMeleeWeapon(stack);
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
            String id = itemIdOf(stack);
            double effectiveSpeed = Math.max(0.4, Math.min(4.0, BASE_ATTACK_SPEED + speedMod));
            double dps;
            if (dmgMod > 0.0) {
                dps = computeMeleeDps(BASE_UNARMED_DAMAGE + dmgMod, effectiveSpeed, enchBonus, durability);
            } else {
                dps = computeHeuristicMeleeDps(id) + enchBonus * 1.2;
                effectiveSpeed = defaultSpeedForClass(cls);
            }

            // Shield-breaking utility bonus (e.g. axes / heavy weapons).
            Weapon weaponComp = stack.get(DataComponents.WEAPON);
            double score = dps + (weaponComp != null && weaponComp.disableBlockingForSeconds() > 0.0F ? 0.6 : 0.0);

            // Prefer dedicated melee weapons over mining utilities (pickaxes/shovels/hoes) of similar tier.
            if (isMiningUtilityStack(stack) && cls == MeleeWeaponClass.GENERIC_MELEE) {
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
                bestWeaponId = id;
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
        boolean keepEmergencyTotem = !currentOff.isEmpty()
                && itemIdOf(currentOff).contains("totem_of_undying")
                && companion.getMaxHealth() > 0.0F
                && (companion.getHealth() / companion.getMaxHealth()) < 0.35F;

        boolean shieldEquipped = isShieldStack(currentOff);
        String shieldId = shieldEquipped ? itemIdOf(currentOff) : "";
        double bestShieldScore = shieldEquipped ? scoreShieldStack(currentOff) : 0.0;

        if (!keepEmergencyTotem) {
            int bestShieldSlot = -1;
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                // Never steal the weapon we just placed in the active hotbar slot.
                if (i == equippedHotbarSlot && bestWeaponSlot >= 0) {
                    continue;
                }
                ItemStack candidate = inv.getItem(i);
                if (!isShieldStack(candidate)) {
                    continue;
                }
                double s = scoreShieldStack(candidate);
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
                shieldId = itemIdOf(chosenShield);
                changed = true;
            }
        }

        if (changed) {
            companion.syncEquipmentFromInventory();
        }

        int cooldownTicks = computeAttackCooldownTicks(bestWeaponSpeed, bestWeaponClass);
        LoadoutResult result = new LoadoutResult(
                bestWeaponSlot >= 0,
                bestWeaponSlot >= 0 ? equippedHotbarSlot : -1,
                bestWeaponId,
                bestWeaponClass,
                bestWeaponSlot >= 0 ? bestWeaponDps : BASE_UNARMED_DAMAGE * BASE_ATTACK_SPEED,
                cooldownTicks,
                shieldEquipped,
                shieldId
        );

        MeleeCombatState state = stateOf(companion.getUUID());
        synchronized (state) {
            state.cachedLoadout = result;
            state.loadoutRefreshTicks = LOADOUT_REFRESH_INTERVAL_TICKS;
        }
        return result;
    }

    /** Returns {@code true} if {@code stack} is a vanilla or modded shield. */
    public static boolean isShieldStack(ItemStack stack) {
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
        return isShieldItemId(itemIdOf(stack));
    }

    /** Returns {@code true} if {@code stack} is a valid melee weapon (excluding shields &amp; firearms/bows). */
    public static boolean isMeleeWeaponStack(ItemStack stack) {
        if (stack == null || stack.isEmpty() || isShieldStack(stack) || isRangedOrFirearmStack(stack)) {
            return false;
        }
        MeleeWeaponClass cls = classifyMeleeWeapon(stack);
        if (cls != MeleeWeaponClass.UNARMED) {
            return true;
        }
        return extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE) > 0.0;
    }

    /** Classifies a live {@link ItemStack} into a {@link MeleeWeaponClass}. */
    public static MeleeWeaponClass classifyMeleeWeapon(ItemStack stack) {
        if (stack == null || stack.isEmpty() || isShieldStack(stack) || isRangedOrFirearmStack(stack)) {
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
        String id = itemIdOf(stack);
        MeleeWeaponClass byId = classifyMeleeWeaponId(id);
        if (byId != MeleeWeaponClass.UNARMED) {
            return byId;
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
        if (stack == null || stack.isEmpty() || isShieldStack(stack) || isRangedOrFirearmStack(stack)) {
            return 0.0;
        }
        double dmgMod = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_DAMAGE);
        double speedMod = extractAttributeSum(stack, EquipmentSlot.MAINHAND, Attributes.ATTACK_SPEED);
        double enchBonus = estimateEnchantmentDamageBonus(stack);
        if (dmgMod > 0.0) {
            double speed = Math.max(0.4, Math.min(4.0, BASE_ATTACK_SPEED + speedMod));
            return computeMeleeDps(BASE_UNARMED_DAMAGE + dmgMod, speed, enchBonus, durabilityRatio(stack));
        }
        return computeHeuristicMeleeDps(itemIdOf(stack));
    }

    // =========================================================================
    // 2. Threat Prioritization & Target Selection
    // =========================================================================

    /**
     * Strictly protects the companion's owner (Kaira666), self, fellow companions, all players,
     * and tamed pets from ever being targeted or hit by melee attacks or cleave AoE.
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
     * Pure-Java threat scorer: always puts mobs attacking or hurting the owner first, followed by
     * swelling Creepers, Creepers, Witches, Skeletons/ranged hostiles, and mobs attacking the
     * companion. Returns {@code <= 0.0} for non-threats.
     */
    public static double scoreThreat(ThreatFactors factors) {
        if (factors == null) {
            return 0.0;
        }
        boolean activeThreat = factors.isEnemy()
                || factors.attackingOwner()
                || factors.recentlyHurtOwner()
                || factors.attackingCompanion();
        if (!activeThreat) {
            return 0.0;
        }

        double score = factors.isEnemy() ? 25.0 : 15.0;

        // Owner protection is ALWAYS highest priority (Kaira666 first!).
        if (factors.recentlyHurtOwner()) {
            score += 140.0;
        }
        if (factors.attackingOwner()) {
            score += 115.0;
        }
        if (factors.distToOwner() < 16.0) {
            score += (16.0 - factors.distToOwner()) * 3.5;
        }

        // High-priority lethal mob types.
        if (factors.isCreeper()) {
            score += 65.0;
            if (factors.creeperSwelling()) {
                score += 45.0;
                if (factors.distToOwner() <= 6.5) {
                    score += 35.0;
                }
            }
        }
        if (factors.isWitch()) {
            score += 52.0;
        } else if (factors.isRangedHostile()) {
            score += 45.0;
        }
        if (factors.isBossOrElite()) {
            score += 20.0;
        }

        // Self-defense when targeting companion directly.
        if (factors.attackingCompanion()) {
            score += 55.0;
        }

        // Closer targets are faster to engage; finishing low-HP mobs reduces incoming DPS.
        if (factors.distToCompanion() < 24.0) {
            score += (24.0 - factors.distToCompanion()) * 1.5;
        }
        score += (1.0 - factors.healthRatio()) * 12.0;

        if (!factors.hasLineOfSight()) {
            score -= 15.0;
        }
        return Math.max(0.1, score);
    }

    /**
     * Scores a live candidate entity relative to {@code companion} and optional {@code owner}.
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
        boolean attackingOwner = owner != null && mobTarget != null && mobTarget.getUUID().equals(owner.getUUID());
        boolean recentlyHurtOwner = owner != null
                && owner.getLastHurtByMob() == candidate
                && (owner.tickCount - owner.getLastHurtByMobTimestamp()) <= OWNER_HURT_RECENT_TICKS;
        boolean attackingCompanion = (mobTarget != null && mobTarget.getUUID().equals(companion.getUUID()))
                || (companion.getLastHurtByMob() == candidate
                && (companion.tickCount - companion.getLastHurtByMobTimestamp()) <= OWNER_HURT_RECENT_TICKS);

        if (!isEnemy && !attackingOwner && !recentlyHurtOwner && !attackingCompanion) {
            return 0.0;
        }

        boolean isCreeper = candidate instanceof Creeper;
        boolean creeperSwelling = isCreeper && isCreeperSwelling((Creeper) candidate);
        boolean isWitch = candidate instanceof Witch;
        boolean isRangedHostile = isWitch
                || candidate instanceof AbstractSkeleton
                || candidate instanceof RangedAttackMob
                || candidate instanceof CrossbowAttackMob;
        boolean isBossOrElite = candidate.getMaxHealth() >= 80.0F;

        double distToOwner = (owner != null && owner.isAlive()
                && owner.level().dimension().equals(candidate.level().dimension()))
                ? owner.distanceTo(candidate)
                : 999.0;
        double distToCompanion = companion.distanceTo(candidate);
        double hpRatio = candidate.getMaxHealth() > 0.0F
                ? Math.max(0.0, Math.min(1.0, candidate.getHealth() / candidate.getMaxHealth()))
                : 1.0;
        boolean hasLos = companion.hasLineOfSight(candidate);

        Identifier typeKey = BuiltInRegistries.ENTITY_TYPE.getKey(candidate.getType());
        String typeId = typeKey != null ? typeKey.toString() : "";

        return scoreThreat(new ThreatFactors(
                typeId,
                isEnemy,
                attackingOwner,
                recentlyHurtOwner,
                attackingCompanion,
                isCreeper,
                creeperSwelling,
                isRangedHostile,
                isWitch,
                isBossOrElite,
                distToOwner,
                distToCompanion,
                hpRatio,
                hasLos
        ));
    }

    /**
     * Selects the highest-priority hostile target within {@code radius} blocks (auto-resolving
     * the companion's online owner so Kaira666 is always protected first).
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
     * (if in the same dimension) and {@code companion}, using a single bounded AABB scan.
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

        // Single bounded AABB anchored at owner (if nearby in same dimension) or companion.
        LivingEntity anchor = (ownerSameDim && companion.distanceToSqr(owner) <= (clampedRadius * 2.0) * (clampedRadius * 2.0))
                ? owner
                : companion;
        double yInflate = Math.min(12.0, Math.max(6.0, clampedRadius * 0.5));
        AABB scanBox = anchor.getBoundingBox().inflate(clampedRadius, yInflate, clampedRadius);

        List<LivingEntity> candidates = level.getEntitiesOfClass(LivingEntity.class, scanBox, e ->
                e.isAlive() && !isProtectedTarget(companion, e)
                        && (e instanceof Enemy
                        || (e instanceof Mob m && m.getTarget() != null
                        && (m.getTarget() == companion || (ownerSameDim && m.getTarget() == owner)))));

        for (int i = 0, n = candidates.size(); i < n; i++) {
            LivingEntity cand = candidates.get(i);
            double s = scoreThreat(companion, cand, ownerSameDim ? owner : null);
            if (s > bestScore) {
                bestScore = s;
                best = cand;
            }
        }
        return best;
    }

    // =========================================================================
    // 3. Tactical Melee Movement, Shield Blocking & Combo Execution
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
     * loadout check, shield blocking against swelling Creepers/aiming Skeletons, Creeper safe
     * spacing, hazard-safe sprint approach &amp; strafing, safe critical jump-strikes, weapon-paced
     * attacks ({@code 12}–{@code 20} ticks), real damage + {@link SwingAnimation#DEFAULT}, and
     * 3-hit sword combo / axe slam animation cycling.
     */
    public static MeleeStepResult executeMeleeStep(
            OalgoCompanionEntity companion,
            LivingEntity target,
            LivingEntity owner,
            boolean ignorePassiveStyle
    ) {
        if (companion == null || !companion.isAlive() || !(companion.level() instanceof ServerLevel level)) {
            return new MeleeStepResult(StepStatus.NO_TARGET, null, "", 0.0, 0.0F, false, false, 0, "", "Invalid companion");
        }
        if (!ignorePassiveStyle && "passive".equalsIgnoreCase(companion.getCombatStyle())) {
            disengage(companion);
            return new MeleeStepResult(StepStatus.PASSIVE_SKIPPED, null, "", 0.0, 0.0F, false, false, 0, "", "Combat style is passive");
        }
        if (target == null || !target.isAlive() || !target.level().dimension().equals(level.dimension())) {
            releaseCombatHold(companion);
            return new MeleeStepResult(StepStatus.NO_TARGET, null, "", 0.0, 0.0F, false, false, 0, "", "No living target");
        }
        if (isProtectedTarget(companion, target)) {
            releaseCombatHold(companion);
            return new MeleeStepResult(StepStatus.PROTECTED_TARGET, target.getUUID(), target.getName().getString(),
                    companion.distanceTo(target), 0.0F, false, false, 0, "", "Refused to attack protected entity");
        }

        MeleeCombatState state = stateOf(companion.getUUID());
        long gameTick = level.getGameTime();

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
            if (companion.onGround()) {
                state.pendingCritStrike = false;
                state.pendingCritTicks = 0;
            }
            if (gameTick - state.lastHitGameTick > COMBO_RESET_TICKS) {
                state.comboStep = 0;
            }
            if (--state.strafeTimerTicks <= 0) {
                state.strafeDir = -state.strafeDir;
                state.strafeTimerTicks = 26 + companion.getRandom().nextInt(20);
            }

            // Refresh loadout periodically (never every tick) or when mainhand is empty.
            if (--state.loadoutRefreshTicks <= 0 || companion.getMainHandItem().isEmpty()) {
                equipBestMeleeLoadout(companion);
            }
            LoadoutResult loadout = state.cachedLoadout != null ? state.cachedLoadout : LoadoutResult.UNARMED;
            boolean hasShield = loadout.shieldEquipped() && isShieldStack(companion.getOffhandItem());

            companion.setTarget(target);
            state.lastTargetUuid = target.getUUID();

            double dist = companion.distanceTo(target);
            double horizDist = Math.hypot(target.getX() - companion.getX(), target.getZ() - companion.getZ());
            double verticalDiff = Math.abs(target.getY() - companion.getY());
            double meleeReach = computeEffectiveMeleeReach(companion, target);
            boolean targetIsCreeper = target instanceof Creeper;
            boolean targetCreeperSwelling = targetIsCreeper && isCreeperSwelling((Creeper) target);
            boolean targetRangedAiming = isRangedMobAimingAt(target, companion, owner);

            // Throttled secondary scan for swelling Creepers or aiming Skeletons nearby.
            LivingEntity shieldThreat = null;
            boolean creeperSwellingNearby = targetCreeperSwelling && dist <= SHIELD_CREEPER_SWELL_RANGE;
            boolean rangedAimingNearby = targetRangedAiming && dist <= SHIELD_RANGED_AIM_RANGE && dist > meleeReach * 0.9;
            if (creeperSwellingNearby || rangedAimingNearby) {
                shieldThreat = target;
            }
            if (hasShield && shieldThreat == null && state.shieldScanCooldown <= 0) {
                state.shieldScanCooldown = SHIELD_SCAN_INTERVAL_TICKS;
                LivingEntity nearbyThreat = findNearbyShieldThreat(level, companion, owner, target);
                state.cachedSecondaryShieldThreat = nearbyThreat != null;
                state.cachedSecondaryThreatUuid = nearbyThreat != null ? nearbyThreat.getUUID() : null;
                if (nearbyThreat != null) {
                    shieldThreat = nearbyThreat;
                    if (nearbyThreat instanceof Creeper) {
                        creeperSwellingNearby = true;
                    } else {
                        rangedAimingNearby = true;
                    }
                }
            } else if (hasShield && shieldThreat == null && state.cachedSecondaryShieldThreat
                    && state.cachedSecondaryThreatUuid != null) {
                Entity cached = level.getEntity(state.cachedSecondaryThreatUuid);
                if (cached instanceof LivingEntity le && le.isAlive()) {
                    if (le instanceof Creeper c && isCreeperSwelling(c) && companion.distanceTo(c) <= SHIELD_CREEPER_SWELL_RANGE) {
                        creeperSwellingNearby = true;
                        shieldThreat = le;
                    } else if (isRangedMobAimingAt(le, companion, owner) && companion.distanceTo(le) <= SHIELD_RANGED_AIM_RANGE) {
                        rangedAimingNearby = true;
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

            boolean defensiveStyle = "defensive".equalsIgnoreCase(companion.getCombatStyle());
            boolean wantShield = shouldRaiseShield(
                    hasShield,
                    creeperSwellingNearby,
                    rangedAimingNearby,
                    defensiveStyle,
                    state.attackCooldownTicks,
                    dist
            );
            if (wantShield) {
                state.shieldHoldTicks = Math.max(state.shieldHoldTicks, SHIELD_MIN_HOLD_TICKS);
            }

            // Priority A: Active Shield Blocking (and safe backstep if Creeper is swelling right in our face).
            if (hasShield && (wantShield || (state.shieldBlocking && state.shieldHoldTicks > 0 && state.attackCooldownTicks > 0))) {
                LivingEntity faceEntity = shieldThreat != null ? shieldThreat : target;
                faceTarget(companion, faceEntity);
                companion.setSprinting(false);
                raiseShield(companion, state);

                if (creeperSwellingNearby && dist < CREEPER_SAFE_SPACING) {
                    moveSafelyAwayFrom(level, companion, faceEntity, CREEPER_SAFE_SPACING + 1.0, 1.15);
                } else if (rangedAimingNearby && dist > meleeReach) {
                    // Advance slowly behind raised shield toward aiming Skeleton.
                    CompanionPathNavigator.moveToEntity(companion, target, 0.85);
                }

                return new MeleeStepResult(
                        StepStatus.BLOCKING,
                        target.getUUID(),
                        target.getName().getString(),
                        dist,
                        0.0F,
                        false,
                        true,
                        state.comboStep,
                        ANIM_SHIELD_BLOCK,
                        creeperSwellingNearby ? "Blocking swelling Creeper" : "Blocking incoming ranged attack"
                );
            } else if (state.shieldBlocking) {
                lowerShield(companion, state);
            }

            // Always face target during active melee combat.
            faceTarget(companion, target);

            // Priority B: Swelling Creeper safe blast spacing (even without shield).
            if (targetCreeperSwelling && dist < CREEPER_SAFE_SPACING) {
                companion.setSprinting(false);
                moveSafelyAwayFrom(level, companion, target, CREEPER_SAFE_SPACING + 1.5, 1.35);
                return new MeleeStepResult(
                        StepStatus.RETREATING_CREEPER,
                        target.getUUID(),
                        target.getName().getString(),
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
            double healthRatio = companion.getMaxHealth() > 0.0F
                    ? (companion.getHealth() / companion.getMaxHealth())
                    : 1.0;

            // Priority C: Safe Critical Jump-Strike initiation right before weapon cooldown finishes.
            if (shouldAttemptCritJump(
                    companion.onGround(),
                    inFluid,
                    state.shieldBlocking,
                    targetCreeperSwelling,
                    state.critJumpCooldownTicks,
                    state.attackCooldownTicks,
                    horizDist,
                    verticalDiff,
                    healthRatio
            ) && isGroundSafeForCritJump(level, companion)) {
                companion.getJumpControl().jump();
                state.pendingCritStrike = true;
                state.pendingCritTicks = 0;
                state.critJumpCooldownTicks = CRIT_JUMP_COOLDOWN_TICKS;
            }

            // Priority D: Execute weapon-paced melee strike when in reach and cooldown ready!
            boolean inStrikeReach = dist <= meleeReach && verticalDiff <= 2.4 && companion.hasLineOfSight(target);
            if (inStrikeReach && state.attackCooldownTicks <= 0) {
                boolean isFallingCrit = !companion.onGround()
                        && companion.getDeltaMovement().y < -0.05
                        && !inFluid
                        && !targetCreeperSwelling;
                // Wait up to MAX_PENDING_CRIT_WAIT_TICKS (4t) for jump apex; cap prevents Levitation lockup.
                if (shouldWaitForCritApex(state.pendingCritStrike, companion.onGround(),
                        companion.getDeltaMovement().y, state.pendingCritTicks)) {
                    state.pendingCritTicks++;
                    return new MeleeStepResult(
                            StepStatus.STRAFING,
                            target.getUUID(),
                            target.getName().getString(),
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
                boolean isCrit = isFallingCrit;
                int usedComboStep = state.comboStep;
                String animId = selectComboAnimation(loadout.weaponClass(), usedComboStep);

                float damageDealt = performMeleeAttack(
                        level, companion, target, loadout.weaponClass(), usedComboStep, isCrit);

                // Sync swing + timed combo animation via CompanionAnimationController (auto-fades to "auto").
                companion.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                float animSpeed = (loadout.weaponClass() == MeleeWeaponClass.AXE
                        || loadout.weaponClass() == MeleeWeaponClass.HAMMER) ? 1.0F : 1.15F;
                playTrackedCombatAnim(companion, state, animId, animSpeed, 0.08F, false, ANIM_LAYER_UPPER, 0.0F);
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
                    moveSafelyAwayFrom(level, companion, target, CREEPER_STRIKE_SPACING + 0.8, 1.25);
                }

                if (!target.isAlive()) {
                    companion.setSprinting(false);
                    companion.setTarget(null);
                    if (!hasOtherHostilesNearby(level, companion, target, 10.0)) {
                        CompanionAutoEmoteController.notifyCombatVictory(companion);
                        playTrackedCombatAnim(companion, state, ANIM_VICTORY_SALUTE, 1.0F, 0.25F, false,
                                ANIM_LAYER_FULL, 0.0F);
                    }
                    return new MeleeStepResult(
                            StepStatus.TARGET_DEFEATED,
                            target.getUUID(),
                            target.getName().getString(),
                            dist,
                            damageDealt,
                            isCrit,
                            false,
                            usedComboStep,
                            animId,
                            "Defeated " + target.getName().getString()
                    );
                }

                return new MeleeStepResult(
                        isCrit ? StepStatus.CRIT_ATTACKED : StepStatus.ATTACKED,
                        target.getUUID(),
                        target.getName().getString(),
                        dist,
                        damageDealt,
                        isCrit,
                        false,
                        usedComboStep,
                        animId,
                        (isCrit ? "Critical strike" : "Melee strike") + " (" + animId + ")"
                );
            }

            // Priority E: Smart Sprint-Approach when outside melee reach.
            if (dist > meleeReach * 0.92) {
                boolean canSprint = !inFluid && companion.getFoodLevel() > 6 && dist > meleeReach + 0.8;
                companion.setSprinting(canSprint);
                double approachSpeed = dist > 8.0 ? 1.42 : 1.30;
                CompanionPathNavigator.moveToEntity(companion, target, approachSpeed);
                return new MeleeStepResult(
                        StepStatus.APPROACHING,
                        target.getUUID(),
                        target.getName().getString(),
                        dist,
                        0.0F,
                        false,
                        false,
                        state.comboStep,
                        state.activeCombatAnim,
                        canSprint ? "Sprint-approaching target" : "Approaching target"
                );
            }

            // Priority F: Hazard-safe tactical strafing (or Creeper spacing) during weapon cooldown.
            companion.setSprinting(false);
            double desiredDist = targetIsCreeper ? CREEPER_STRIKE_SPACING : Math.max(2.1, meleeReach - 0.7);
            boolean strafed = executeHazardSafeStrafe(level, companion, target, state, desiredDist);
            if (!strafed && dist > 1.8) {
                CompanionPathNavigator.moveToEntity(companion, target, 1.15);
            }

            return new MeleeStepResult(
                    StepStatus.STRAFING,
                    target.getUUID(),
                    target.getName().getString(),
                    dist,
                    0.0F,
                    false,
                    false,
                    state.comboStep,
                    state.activeCombatAnim,
                    targetIsCreeper ? "Kiting Creeper during cooldown" : "Tactical strafe during cooldown"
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
    }

    // =========================================================================
    // Pure-Java Unit-Testable Helpers (Zero Minecraft Bootstrap Required)
    // =========================================================================

    /** Classifies an item registry ID into a {@link MeleeWeaponClass}. */
    public static MeleeWeaponClass classifyMeleeWeaponId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return MeleeWeaponClass.UNARMED;
        }
        String norm = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = norm.indexOf(':');
        String ns = colon >= 0 ? norm.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? norm.substring(colon + 1) : norm;
        if (path.isBlank() || isShieldItemId(norm) || isRangedOrFirearmId(norm)) {
            return MeleeWeaponClass.UNARMED;
        }
        if (NON_WEAPON_ID.matcher(path).find()) {
            return MeleeWeaponClass.UNARMED;
        }
        if (ns.equals("tconstruct") && (path.endsWith("_head") || path.endsWith("_blade")
                || path.endsWith("_handle") || path.endsWith("_binding") || path.endsWith("_guard")
                || path.endsWith("_rod"))) {
            return MeleeWeaponClass.UNARMED;
        }
        if (MINING_UTILITY_ID.matcher(path).find() && !path.contains("war_pick")) {
            return MeleeWeaponClass.UNARMED;
        }
        if (SWORD_ID.matcher(path).find()) {
            return MeleeWeaponClass.SWORD;
        }
        if (AXE_ID.matcher(path).find()) {
            return MeleeWeaponClass.AXE;
        }
        if (HAMMER_ID.matcher(path).find()) {
            return MeleeWeaponClass.HAMMER;
        }
        if (TRIDENT_ID.matcher(path).find()) {
            return MeleeWeaponClass.TRIDENT;
        }
        if (path.contains("war_pick") || path.contains("scythe") || path.contains("gauntlet")
                || path.contains("claw") || path.contains("whip") || path.contains("melting_pan")) {
            return MeleeWeaponClass.GENERIC_MELEE;
        }
        return MeleeWeaponClass.UNARMED;
    }

    /** Returns {@code true} if {@code itemId} denotes a shield (excluding non-shield blocks/cores). */
    public static boolean isShieldItemId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        String norm = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = norm.indexOf(':');
        String path = colon >= 0 ? norm.substring(colon + 1) : norm;
        if (path.contains("generator") || path.contains("projector") || path.contains("core")
                || path.contains("block") || path.contains("module") || path.contains("upgrade")
                || path.contains("plate") || path.contains("emitter")) {
            return false;
        }
        return SHIELD_ID.matcher(path).find();
    }

    /** Returns {@code true} if {@code itemId} denotes a bow, crossbow, or modded firearm. */
    public static boolean isRangedOrFirearmId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        String norm = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = norm.indexOf(':');
        String ns = colon >= 0 ? norm.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? norm.substring(colon + 1) : norm;

        if ((ns.equals("tacz") || ns.equals("pointblank") || ns.equals("jeg")
                || ns.equals("jegn") || ns.equals("ntgl") || ns.equals("nukateam"))
                && !path.contains("knife") && !path.contains("melee")
                && !path.contains("bayonet") && !path.contains("sledge")) {
            return true;
        }
        if (path.equals("bow") || path.endsWith("_bow")) {
            return !path.contains("bowl") && !path.contains("rainbow") && !path.contains("elbow");
        }
        return FIREARM_ID.matcher(path).find();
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
        String lower = itemId.toLowerCase(Locale.ROOT);
        double tierBonus = 0.0;
        if (lower.contains("cataclysm:") || lower.contains("netherite") || lower.contains("manyullyn")
                || lower.contains("hepatizon") || lower.contains("xenoflux") || lower.contains("meka")) {
            tierBonus = 4.0;
        } else if (lower.contains("diamond") || lower.contains("cobalt") || lower.contains("steel")
                || lower.contains("osmium") || lower.contains("refined_obsidian")) {
            tierBonus = 3.0;
        } else if (lower.contains("iron") || lower.contains("amethyst_bronze") || lower.contains("slimesteel")) {
            tierBonus = 2.0;
        } else if (lower.contains("stone") || lower.contains("copper") || lower.contains("bronze")) {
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
     * {@code -1} when no valid melee weapon exists).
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
        for (int i = 0; i < itemIds.size(); i++) {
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

    /** Pure-Java best shield selector across parallel arrays (returns {@code -1} if none). */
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
        for (int i = 0; i < itemIds.size(); i++) {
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

    /** Pure-Java shield blocking decision predicate. */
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
     * Returns {@code true} only for active combat clips (shield block / mid-swing) that should be
     * cleared on {@link #disengage}. Returns {@code false} for {@link #ANIM_VICTORY_SALUTE} (which
     * expires naturally via {@link CompanionAnimationController}) and non-combat animations.
     */
    public static boolean isClearableCombatAnimation(String animId) {
        if (animId == null || animId.isEmpty()) {
            return false;
        }
        return ANIM_SHIELD_BLOCK.equals(animId)
                || ANIM_SWORD_SLASH_1.equals(animId)
                || ANIM_SWORD_SLASH_2.equals(animId)
                || ANIM_SWORD_CLEAVE_3.equals(animId)
                || ANIM_AXE_SLAM.equals(animId);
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
        double dx = tx - cx;
        double dz = tz - cz;
        double horiz = Math.hypot(dx, dz);
        double step = Math.max(0.8, Math.min(3.0, Double.isFinite(stepDist) ? stepDist : 1.6));
        int sign = strafeDir >= 0 ? 1 : -1;
        if (horiz < 1.0e-4) {
            return new double[]{cx + sign * step, cy, cz};
        }
        double ux = dx / horiz;
        double uz = dz / horiz;
        // Lateral tangent vector perpendicular to target vector.
        double latX = -uz * sign;
        double latZ = ux * sign;
        // Radial adjustment to hold ideal spacing (back off if too close, step in if too far).
        double radialErr = horiz - Math.max(1.5, desiredDist);
        double radWeight = Math.max(-0.85, Math.min(0.65, radialErr * 0.45));
        double mx = latX * 0.85 + ux * radWeight;
        double mz = latZ * 0.85 + uz * radWeight;
        double mLen = Math.hypot(mx, mz);
        if (mLen < 1.0e-4) {
            return new double[]{cx + latX * step, cy, cz + latZ * step};
        }
        return new double[]{cx + (mx / mLen) * step, cy, cz + (mz / mLen) * step};
    }

    // =========================================================================
    // Internal Tactical & Combat Execution Helpers
    // =========================================================================

    private static float performMeleeAttack(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity target,
            MeleeWeaponClass weaponClass,
            int comboStep,
            boolean isCrit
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
                            SoundEvents.PLAYER_ATTACK_STRONG, SoundSource.NEUTRAL, 0.75F, 1.0F);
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
                target.knockback(0.55, dx, dz, primarySource, dealt);
            }

            // 3rd sword combo finisher: sweeping cleave against up to 3 nearby hostiles (strict friendly-fire guard!).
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

        float baseDmg = (float) companion.getAttributeValue(Attributes.ATTACK_DAMAGE);
        float cleaveDmg = Math.max(2.0F, baseDmg * 0.35F);
        DamageSource source = weapon.getDamageSource(companion);
        AABB sweepBox = primaryTarget.getBoundingBox().inflate(SWEEP_CLEAVE_RADIUS, 0.75, SWEEP_CLEAVE_RADIUS);
        List<LivingEntity> nearby = level.getEntitiesOfClass(LivingEntity.class, sweepBox, e ->
                e != primaryTarget && e.isAlive() && e instanceof Enemy && !isProtectedTarget(companion, e));

        int hits = 0;
        for (int i = 0; i < nearby.size() && hits < SWEEP_MAX_EXTRA_TARGETS; i++) {
            LivingEntity extra = nearby.get(i);
            if (extra.hurtServer(level, source, cleaveDmg)) {
                double dx = companion.getX() - extra.getX();
                double dz = companion.getZ() - extra.getZ();
                extra.knockback(0.35, dx, dz, source, cleaveDmg);
                hits++;
            }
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
        for (int attempt = 0; attempt < 2; attempt++) {
            int dir = attempt == 0 ? state.strafeDir : -state.strafeDir;
            double[] raw = computeTacticalStrafePoint(
                    companion.getX(), companion.getY(), companion.getZ(),
                    target.getX(), target.getY(), target.getZ(),
                    desiredDist, dir, 1.8);
            Vec3 safe = findSafeTacticalMovePos(level, companion, raw[0], raw[1], raw[2]);
            if (safe != null) {
                state.strafeDir = dir;
                CompanionPathNavigator.moveTo(companion, safe.x, safe.y, safe.z, 1.18, 0.8);
                return true;
            }
        }
        return false;
    }

    private static boolean moveSafelyAwayFrom(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity threat,
            double targetDist,
            double speed
    ) {
        double dx = companion.getX() - threat.getX();
        double dz = companion.getZ() - threat.getZ();
        double horiz = Math.hypot(dx, dz);
        double ux = horiz > 1.0e-4 ? dx / horiz : 1.0;
        double uz = horiz > 1.0e-4 ? dz / horiz : 0.0;
        double step = Math.max(2.0, Math.min(4.5, targetDist - horiz + 1.5));

        for (double deg : RETREAT_ANGLE_OFFSETS) {
            double rad = Math.toRadians(deg);
            double cos = Math.cos(rad);
            double sin = Math.sin(rad);
            double rx = ux * cos - uz * sin;
            double rz = ux * sin + uz * cos;
            Vec3 safe = findSafeTacticalMovePos(
                    level, companion,
                    companion.getX() + rx * step, companion.getY(), companion.getZ() + rz * step);
            if (safe != null) {
                CompanionPathNavigator.moveTo(companion, safe.x, safe.y, safe.z, speed, 0.9);
                return true;
            }
        }
        return false;
    }

    /**
     * Validates a tactical step destination against lava, fire, cactus, deep fluid, and void/cliff
     * drops via {@link CompanionPathNavigator#isSafeStandPos}.
     */
    private static Vec3 findSafeTacticalMovePos(
            ServerLevel level,
            OalgoCompanionEntity companion,
            double desiredX,
            double desiredY,
            double desiredZ
    ) {
        BlockPos probe = BlockPos.containing(desiredX, desiredY, desiredZ);
        if (!level.isLoaded(probe)) {
            return null;
        }
        for (int dy : STRAFE_DY_ORDER) {
            BlockPos cand = probe.offset(0, dy, 0);
            if (!CompanionPathNavigator.isSafeStandPos(level, cand)) {
                continue;
            }
            // Verify midpoint also doesn't cross lava/fire/deep pit.
            double midX = (companion.getX() + cand.getX() + 0.5) * 0.5;
            double midZ = (companion.getZ() + cand.getZ() + 0.5) * 0.5;
            BlockPos midPos = BlockPos.containing(midX, Math.min(companion.getY(), cand.getY()), midZ);
            if (isCellSafeToCross(level, midPos)) {
                return new Vec3(cand.getX() + 0.5, cand.getY(), cand.getZ() + 0.5);
            }
        }
        return null;
    }

    private static boolean isCellSafeToCross(ServerLevel level, BlockPos pos) {
        if (!level.isLoaded(pos)) {
            return false;
        }
        if (!level.getFluidState(pos).isEmpty() || !level.getFluidState(pos.below()).isEmpty()) {
            return false;
        }
        // Check for deep cliff/void drop (> 3 blocks of air underneath).
        for (int dy = 1; dy <= 3; dy++) {
            BlockPos below = pos.below(dy);
            if (below.getY() < level.getMinY()) {
                return false;
            }
            if (!level.getFluidState(below).isEmpty()) {
                return false;
            }
            if (!level.getBlockState(below).getCollisionShape(level, below).isEmpty()) {
                return true;
            }
        }
        return false;
    }

    private static boolean isGroundSafeForCritJump(ServerLevel level, OalgoCompanionEntity companion) {
        BlockPos feet = companion.blockPosition();
        return CompanionPathNavigator.isSafeStandPos(level, feet)
                && level.getBlockState(feet.above(2)).getCollisionShape(level, feet.above(2)).isEmpty();
    }

    private static LivingEntity findNearbyShieldThreat(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity owner,
            LivingEntity primaryTarget
    ) {
        AABB box = companion.getBoundingBox().inflate(10.0, 5.0, 10.0);
        List<LivingEntity> nearby = level.getEntitiesOfClass(LivingEntity.class, box, e ->
                e != primaryTarget && e.isAlive() && !isProtectedTarget(companion, e)
                        && (e instanceof Creeper || e instanceof AbstractSkeleton
                        || e instanceof CrossbowAttackMob || e instanceof RangedAttackMob));
        LivingEntity best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int i = 0, n = nearby.size(); i < n; i++) {
            LivingEntity e = nearby.get(i);
            double dSq = companion.distanceToSqr(e);
            if (e instanceof Creeper c && isCreeperSwelling(c)
                    && dSq <= SHIELD_CREEPER_SWELL_RANGE * SHIELD_CREEPER_SWELL_RANGE) {
                return c;
            }
            if (dSq < bestDistSq && dSq <= SHIELD_RANGED_AIM_RANGE * SHIELD_RANGED_AIM_RANGE
                    && isRangedMobAimingAt(e, companion, owner)) {
                bestDistSq = dSq;
                best = e;
            }
        }
        return best;
    }

    private static boolean hasOtherHostilesNearby(
            ServerLevel level,
            OalgoCompanionEntity companion,
            LivingEntity defeatedTarget,
            double radius
    ) {
        AABB box = companion.getBoundingBox().inflate(radius, 6.0, radius);
        List<LivingEntity> others = level.getEntitiesOfClass(LivingEntity.class, box, e ->
                e != defeatedTarget && e.isAlive() && e instanceof Enemy && !isProtectedTarget(companion, e));
        return !others.isEmpty();
    }

    private static boolean isCreeperSwelling(Creeper creeper) {
        return creeper != null && (creeper.getSwellDir() > 0 || creeper.getSwelling(0.0F) > 0.12F || creeper.isIgnited());
    }

    private static boolean isRangedMobAimingAt(
            LivingEntity mob,
            OalgoCompanionEntity companion,
            LivingEntity owner
    ) {
        if (mob == null || !mob.isAlive()) {
            return false;
        }
        boolean rangedType = mob instanceof AbstractSkeleton
                || mob instanceof CrossbowAttackMob
                || mob instanceof RangedAttackMob;
        if (!rangedType || mob instanceof Witch) {
            return false;
        }
        LivingEntity mobTarget = mob instanceof Mob m ? m.getTarget() : null;
        boolean targetingUs = mobTarget == null
                || mobTarget.getUUID().equals(companion.getUUID())
                || (owner != null && mobTarget.getUUID().equals(owner.getUUID()));
        if (!targetingUs) {
            return false;
        }
        boolean drawing = mob.isUsingItem()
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
            playTrackedCombatAnim(companion, state, ANIM_SHIELD_BLOCK, 1.0F, 0.12F, true,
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
            CompanionAnimationController.stopAnimation(companion, 0.20F);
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
        if (stack.getItem() instanceof BowItem || stack.getItem() instanceof CrossbowItem
                || stack.is(Tags.Items.TOOLS_BOW) || stack.is(Tags.Items.TOOLS_CROSSBOW)
                || stack.is(Tags.Items.RANGED_WEAPON_TOOLS)) {
            return true;
        }
        return isRangedOrFirearmId(itemIdOf(stack));
    }

    private static boolean isMiningUtilityStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.is(ItemTags.PICKAXES) || stack.is(ItemTags.SHOVELS) || stack.is(ItemTags.HOES)) {
            return true;
        }
        return MINING_UTILITY_ID.matcher(itemIdPath(itemIdOf(stack))).find();
    }

    private static double scoreShieldStack(ItemStack stack) {
        if (!isShieldStack(stack)) {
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
            String path = holder.unwrapKey()
                    .map(k -> k.identifier().getPath().toLowerCase(Locale.ROOT))
                    .orElse("");
            switch (path) {
                case "sharpness" -> bonus += 0.5 * lvl + 0.5;
                case "smite", "bane_of_arthropods" -> bonus += 0.6 * lvl;
                case "fire_aspect" -> bonus += 1.2 * lvl;
                case "sweeping_edge" -> bonus += 0.6 * lvl;
                case "knockback" -> bonus += 0.3 * lvl;
                case "density", "breach" -> bonus += 0.8 * lvl;
                case "impaling" -> bonus += 0.5 * lvl;
                default -> {
                    if (path.contains("sharp") || path.contains("damage") || path.contains("vorpal")) {
                        bonus += 0.5 * lvl;
                    }
                }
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
        for (ItemAttributeModifiers.Entry entry : mods.modifiers()) {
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

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }

    private static String itemIdPath(String fullId) {
        if (fullId == null) {
            return "";
        }
        int colon = fullId.indexOf(':');
        return (colon >= 0 ? fullId.substring(colon + 1) : fullId).toLowerCase(Locale.ROOT);
    }

    private static MeleeCombatState stateOf(UUID companionId) {
        return STATES.computeIfAbsent(companionId, id -> new MeleeCombatState());
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.round(v * 100.0) / 100.0 : 0.0;
    }
}
