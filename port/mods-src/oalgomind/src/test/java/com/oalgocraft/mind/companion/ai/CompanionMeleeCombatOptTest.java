package com.oalgocraft.mind.companion.ai;

import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.MeleeWeaponClass;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.ShieldDecision;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.SprintCritAction;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.ThreatFactors;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Wave 15 Track 2 verification suite for {@link CompanionMeleeCombat}:
 * <ol>
 *   <li>Zero-allocation threat scoring ({@link CompanionMeleeCombat#scoreThreatPrimitive}) and
 *       single-pass batch filtering ({@link CompanionMeleeCombat#selectBestThreatIndex}) with
 *       100% mathematical parity vs {@link CompanionMeleeCombat#scoreThreat(ThreatFactors)}.</li>
 *   <li>100% regex parity and {@code 0 B/op} allocation verification for ASCII token weapon,
 *       shield, and firearm classifiers.</li>
 *   <li>Smarter W-tap sprint-reset &amp; falling-crit coordination
 *       ({@link CompanionMeleeCombat#evaluateSprintCritAction}).</li>
 *   <li>Precision shield-raise timing against Creepers, Skeletons/Crossbows, and Axe
 *       shield-breakers ({@link CompanionMeleeCombat#evaluateShieldTiming}).</li>
 *   <li>Archetype- &amp; cooldown-synced strafe spacing with radial deadband anti-oscillation
 *       ({@link CompanionMeleeCombat#computeDesiredStrafeSpacing},
 *       {@link CompanionMeleeCombat#computeOptimalStrafePointInto}).</li>
 *   <li>FBXCraft v5/v6 melee mocap animation hooks, combat blend speeds, layer selection, and
 *       strict server-side bytecode isolation (zero {@code dev/fbxskins}, {@code com/tacz},
 *       or {@code net/minecraft/client}).</li>
 * </ol>
 */
class CompanionMeleeCombatOptTest {

    // Original Wave 2 regex references for 100% parity verification against zero-alloc ASCII scanners.
    private static final Pattern REF_NON_WEAPON_ID = Pattern.compile(
            "(^|_)(ammo|bullet|round|shell|cartridge|magazine|mag|casing|clip|box|crate|case|"
                    + "workbench|bench|table|printer|blueprint|pattern|cast|mold|template|shard|"
                    + "ingot|nugget|ore|raw_|block|attachment|scope|optic|muzzle|silencer|suppressor|"
                    + "stock|grip|barrel|laser|flashlight|skin|paint|dye|core|scrap|generator|"
                    + "part|repair|kit|armor|helmet|chestplate|leggings|boots|vest|backpack|storage|"
                    + "arrow|bolt|quiver|string|bowl|rainbow)(_|$)");
    private static final Pattern REF_FIREARM_ID = Pattern.compile(
            "(^|_)(gun|rifle|pistol|revolver|shotgun|sniper|smg|lmg|carbine|blaster|minigun|"
                    + "bazooka|rocket_launcher|machine_gun|assault_rifle|handgun|firearm|dmr|pdw|"
                    + "modern_kinetic_gun|crossbow|longbow|shortbow|recurve_bow|compound_bow)(_|$)");
    private static final Pattern REF_SWORD_ID = Pattern.compile(
            "(^|_)(sword|katana|greatsword|broadsword|longsword|claymore|rapier|saber|sabre|"
                    + "scimitar|dagger|knife|machete|blade|swasher|kama|bayonet|cutlass|estoc|"
                    + "incinerator|void_forge|soul_render|tidal_claws)(_|$)");
    private static final Pattern REF_AXE_ID = Pattern.compile(
            "(^|_)(axe|battleaxe|battle_axe|greataxe|broad_axe|hand_axe|cleaver|halberd|tomahawk|"
                    + "hatchet|executioner)(_|$)");
    private static final Pattern REF_HAMMER_ID = Pattern.compile(
            "(^|_)(mace|hammer|warhammer|war_hammer|sledge_hammer|sledgehammer|vein_hammer|"
                    + "club|flail|maul|morningstar|morning_star|infernal_forge|annihilator)(_|$)");
    private static final Pattern REF_TRIDENT_ID = Pattern.compile(
            "(^|_)(trident|spear|glaive|lance|pike|javelin|harpoon|naginata|partisan|ceraunus|"
                    + "astrape|tidalseeker)(_|$)");
    private static final Pattern REF_SHIELD_ID = Pattern.compile(
            "(^|_)(shield|buckler|aegis|bulwark_shield|kite_shield|tower_shield|round_shield)(_|$)");
    private static final Pattern REF_MINING_UTILITY_ID = Pattern.compile(
            "(^|_)(pickaxe|shovel|spade|hoe|shears|wrench|paxel|drill)(_|$)");

    @AfterEach
    void cleanup() {
        CompanionMeleeCombat.clearAllStates();
    }

    // =========================================================================
    // 1. Zero-Alloc Threat Scoring Parity & Batch Filtering
    // =========================================================================

    @Test
    void primitiveThreatScoringMatchesRecordExactAndBatchSelectorPicksOptimalTarget() {
        ThreatFactors[] cases = {
                new ThreatFactors("minecraft:creeper", true, true, false, false, true, true, false, false, false, 3.0, 4.5, 1.0, true),
                new ThreatFactors("minecraft:creeper", true, false, false, false, true, true, false, false, false, 8.0, 3.5, 0.8, false),
                new ThreatFactors("minecraft:zombie", true, true, true, false, false, false, false, false, false, 4.0, 6.0, 1.0, true),
                new ThreatFactors("minecraft:zombie", true, false, false, true, false, false, false, false, false, 18.0, 2.5, 0.35, true),
                new ThreatFactors("minecraft:witch", true, false, false, false, false, false, true, true, false, 9.0, 7.0, 0.9, true),
                new ThreatFactors("minecraft:skeleton", true, false, false, false, false, false, true, false, false, 11.0, 12.0, 1.0, true),
                new ThreatFactors("minecraft:warden", true, false, false, true, false, false, false, false, true, 12.0, 5.0, 0.75, false),
                new ThreatFactors("minecraft:cow", false, false, false, false, false, false, false, false, false, 1.5, 1.5, 1.0, true),
                new ThreatFactors("minecraft:wolf", false, true, false, false, false, false, false, false, false, 2.0, 3.0, 0.5, false),
                new ThreatFactors("minecraft:slime", true, false, false, false, false, false, false, false, false, Double.NaN, Double.POSITIVE_INFINITY, Double.NaN, false)
        };

        for (ThreatFactors tf : cases) {
            double fromRecord = CompanionMeleeCombat.scoreThreat(tf);
            double fromPrimitive = CompanionMeleeCombat.scoreThreatPrimitive(
                    tf.isEnemy(),
                    tf.attackingOwner(),
                    tf.recentlyHurtOwner(),
                    tf.attackingCompanion(),
                    tf.isCreeper(),
                    tf.creeperSwelling(),
                    tf.isRangedHostile(),
                    tf.isWitch(),
                    tf.isBossOrElite(),
                    tf.distToOwner(),
                    tf.distToCompanion(),
                    tf.healthRatio(),
                    tf.hasLineOfSight()
            );
            Assertions.assertEquals(fromRecord, fromPrimitive, 0.0,
                    "Primitive scorer must be bit-identical to ThreatFactors scorer for " + tf.entityTypeId());
        }

        // Axe shield-breaker bonus elevates close Vindicator/Piglin Brute over equivalent generic mob.
        double plainZombie = CompanionMeleeCombat.scoreThreatPrimitive(
                true, false, false, false, false, false, false, false, false, false, 6.0, 5.0, 1.0, true);
        double axeVindicator = CompanionMeleeCombat.scoreThreatPrimitive(
                true, false, false, false, false, false, false, false, false, true, 6.0, 5.0, 1.0, true);
        Assertions.assertTrue(axeVindicator > plainZombie + 10.0,
                "Close axe shield-breaker must outscore equivalent zombie");

        // Batch zero-alloc selector skips protected targets (slot 0) and non-hostiles (slot 1),
        // picking the swelling Creeper near owner (slot 4) over zombie/skeleton/witch.
        int n = 6;
        boolean[] isProt = {true, false, false, false, false, false};
        boolean[] isEnemy = {true, false, true, true, true, true};
        boolean[] atkOwn = {true, false, false, false, true, true};
        boolean[] hurtOwn = {true, false, false, false, false, false};
        boolean[] atkComp = {false, false, false, true, false, false};
        boolean[] isCreep = {true, false, false, false, true, false};
        boolean[] creepSwell = {true, false, false, false, true, false};
        boolean[] isRanged = {false, false, true, false, false, false};
        boolean[] isWitch = {false, false, true, false, false, false};
        boolean[] isBoss = {false, false, false, false, false, false};
        double[] dOwn = {1.0, 2.0, 8.0, 10.0, 4.0, 6.0};
        double[] dComp = {1.0, 2.0, 7.0, 3.0, 5.0, 5.0};
        double[] hp = {1.0, 1.0, 1.0, 0.8, 1.0, 1.0};
        boolean[] los = {true, true, true, true, true, true};

        Assertions.assertEquals(4, CompanionMeleeCombat.selectBestThreatIndex(
                n, isProt, isEnemy, atkOwn, hurtOwn, atkComp,
                isCreep, creepSwell, isRanged, isWitch, isBoss, dOwn, dComp, hp, los));

        // All protected or non-hostile -> returns -1.
        Assertions.assertEquals(-1, CompanionMeleeCombat.selectBestThreatIndex(
                2, new boolean[]{true, false}, new boolean[]{true, false},
                new boolean[]{true, false}, new boolean[]{true, false}, new boolean[]{false, false},
                new boolean[]{false, false}, new boolean[]{false, false},
                new boolean[]{false, false}, new boolean[]{false, false}, new boolean[]{false, false},
                new double[]{2.0, 2.0}, new double[]{2.0, 2.0}, new double[]{1.0, 1.0}, new boolean[]{true, true}));

        // Zero-alloc verification on hot primitive threat scoring & batch entity filtering.
        long scoreBytes = measureMinBytesPerOp(400, 200, () -> Double.doubleToRawLongBits(
                CompanionMeleeCombat.scoreThreatPrimitive(
                        true, true, false, false, true, true, false, false, false, true,
                        4.2, 5.1, 0.75, true)));
        long batchBytes = measureMinBytesPerOp(400, 200, () -> CompanionMeleeCombat.selectBestThreatIndex(
                n, isProt, isEnemy, atkOwn, hurtOwn, atkComp,
                isCreep, creepSwell, isRanged, isWitch, isBoss, dOwn, dComp, hp, los));
        if (scoreBytes >= 0L) {
            Assertions.assertEquals(0L, scoreBytes, "scoreThreatPrimitive must allocate 0 B/op");
        }
        if (batchBytes >= 0L) {
            Assertions.assertEquals(0L, batchBytes, "selectBestThreatIndex must allocate 0 B/op");
        }
    }

    // =========================================================================
    // 2. Zero-Alloc ASCII Token Scanners: 100% Regex Parity & 0 B/op
    // =========================================================================

    @Test
    void asciiTokenClassifiersMatchOriginalRegex100PercentWithZeroAllocations() {
        List<String> testIds = List.of(
                "", "   ", "minecraft:", "minecraft:diamond_sword", "  MINECRAFT:NETHERITE_SWORD  ",
                "minecraft:iron_axe", "minecraft:netherite_axe", "minecraft:mace", "minecraft:trident",
                "minecraft:bow", "minecraft:crossbow", "minecraft:bowl", "minecraft:rainbow_bow",
                "minecraft:elbow_pad", "minecraft:shield", "minecraft:iron_pickaxe", "minecraft:diamond_shovel",
                "minecraft:stone_hoe", "minecraft:shears", "minecraft:oak_planks", "minecraft:arrow",
                "minecraft:totem_of_undying", "tacz:modern_kinetic_gun", "tacz:ammo", "tacz:ammo_box",
                "tacz:gun_smith_table", "tacz:combat_knife", "tacz:bayonet_blade", "tacz:sledge_hammer",
                "pointblank:assault_rifle", "pointblank:tactical_knife", "jeg:revolver", "nukateam:minigun",
                "tconstruct:broad_axe", "tconstruct:broad_axe_head", "tconstruct:sword_blade",
                "tconstruct:tool_handle", "tconstruct:tough_binding", "tconstruct:hand_guard", "tconstruct:tough_rod",
                "tconstruct:vein_hammer", "tconstruct:cleaver", "tconstruct:kama", "tconstruct:swasher",
                "tconstruct:melting_pan", "cataclysm:the_incinerator", "cataclysm:void_forge",
                "cataclysm:soul_render", "cataclysm:tidal_claws", "cataclysm:infernal_forge",
                "cataclysm:ceraunus", "cataclysm:astrape", "cataclysm:tidalseeker", "cataclysm:bulwark_shield",
                "mod:katana", "mod:greatsword", "mod:broadsword", "mod:longsword", "mod:claymore",
                "mod:rapier", "mod:saber", "mod:sabre", "mod:scimitar", "mod:dagger", "mod:machete",
                "mod:cutlass", "mod:estoc", "mod:battleaxe", "mod:battle_axe", "mod:greataxe",
                "mod:hand_axe", "mod:halberd", "mod:tomahawk", "mod:hatchet", "mod:executioner",
                "mod:warhammer", "mod:war_hammer", "mod:sledgehammer", "mod:club", "mod:flail",
                "mod:maul", "mod:morningstar", "mod:morning_star", "mod:annihilator",
                "mod:spear", "mod:glaive", "mod:lance", "mod:pike", "mod:javelin", "mod:harpoon",
                "mod:naginata", "mod:partisan", "mod:war_pick", "mod:iron_war_pick", "mod:reaper_scythe",
                "mod:power_gauntlet", "mod:dragon_claw", "mod:leather_whip",
                "mod:buckler", "mod:aegis", "mod:kite_shield", "mod:tower_shield", "mod:round_shield",
                "mod:shield_generator", "mod:shield_projector", "mod:shield_core", "mod:shield_module",
                "mod:shield_upgrade", "mod:shield_plate", "mod:shield_emitter", "mod:shield_block",
                "mod:longbow", "mod:shortbow", "mod:recurve_bow", "mod:compound_bow", "mod:rocket_launcher",
                "mod:machine_gun", "mod:laser_rifle", "mod:plasma_blaster", "mod:sword_blueprint",
                "mod:sword_mold", "mod:sword_template", "mod:netherite_ingot", "mod:raw_iron_ore",
                "mod:raw__sword", "mod:cobalt_paxel", "mod:steel_drill", "mod:wrench",
                "xenoflux:xenoflux_katana", "mekanism:meka_sword", "mod:manyullyn_greataxe",
                "mod:hepatizon_war_hammer", "mod:osmium_spear", "mod:bronze_dagger", "mod:amethyst_bronze_axe"
        );

        for (String id : testIds) {
            Assertions.assertEquals(refIsShieldItemId(id), CompanionMeleeCombat.isShieldItemId(id),
                    "isShieldItemId parity mismatch for '" + id + "'");
            Assertions.assertEquals(refIsRangedOrFirearmId(id), CompanionMeleeCombat.isRangedOrFirearmId(id),
                    "isRangedOrFirearmId parity mismatch for '" + id + "'");
            Assertions.assertEquals(refClassifyMeleeWeaponId(id), CompanionMeleeCombat.classifyMeleeWeaponId(id),
                    "classifyMeleeWeaponId parity mismatch for '" + id + "'");
            Assertions.assertEquals(refComputeHeuristicMeleeDps(id), CompanionMeleeCombat.computeHeuristicMeleeDps(id),
                    1e-9, "computeHeuristicMeleeDps parity mismatch for '" + id + "'");
        }

        Assertions.assertTrue(CompanionMeleeCombat.isAxeShieldBreakerId("minecraft:iron_axe"));
        Assertions.assertTrue(CompanionMeleeCombat.isAxeShieldBreakerId("mod:battle_axe"));
        Assertions.assertFalse(CompanionMeleeCombat.isAxeShieldBreakerId("minecraft:netherite_sword"));
        Assertions.assertFalse(CompanionMeleeCombat.isAxeShieldBreakerId("minecraft:shield"));

        // Zero-alloc verification across hot classification & selection helpers.
        List<String> loadoutIds = List.of(
                "minecraft:bow", "tacz:modern_kinetic_gun", "minecraft:shield",
                "minecraft:iron_sword", "minecraft:netherite_sword", "mod:tower_shield");
        double[] dmgs = {0.0, 25.0, 0.0, 6.0, 8.0, 0.0};
        double[] spds = {1.0, 4.0, 1.0, 1.6, 1.6, 1.0};
        double[] durs = {1.0, 1.0, 0.5, 1.0, 0.95, 0.95};
        int[] maxDurs = {384, 1, 336, 250, 2031, 700};

        long classifyBytes = measureMinBytesPerOp(400, 200, () -> {
            long acc = 0L;
            acc += CompanionMeleeCombat.classifyMeleeWeaponId("  MINECRAFT:NETHERITE_SWORD ").ordinal();
            acc += CompanionMeleeCombat.isShieldItemId("mod:tower_shield") ? 1 : 0;
            acc += CompanionMeleeCombat.isRangedOrFirearmId("tacz:modern_kinetic_gun") ? 1 : 0;
            acc += Double.doubleToRawLongBits(CompanionMeleeCombat.computeHeuristicMeleeDps("xenoflux:xenoflux_katana"));
            acc += CompanionMeleeCombat.selectBestMeleeWeaponIndex(loadoutIds, dmgs, spds, durs);
            acc += CompanionMeleeCombat.selectBestShieldIndex(loadoutIds, maxDurs, durs);
            return acc;
        });
        if (classifyBytes >= 0L) {
            Assertions.assertEquals(0L, classifyBytes, "ASCII classifiers and loadout selectors must allocate 0 B/op");
        }
    }

    // =========================================================================
    // 3. Precision Shield-Raise Timing vs Creepers / Skeletons / Axes
    // =========================================================================

    @Test
    void shieldRaiseTimingHandlesCreepersSkeletonsCrossbowsAndAxeBreakers() {
        // No shield -> LOWER.
        Assertions.assertEquals(ShieldDecision.LOWER, CompanionMeleeCombat.evaluateShieldTiming(
                false, 0, true, 0.80F, 3.0, true, 18, true, 8.0, false, true, 10, 3.0));

        // Disabled shield -> SHIELD_DISABLED.
        Assertions.assertEquals(ShieldDecision.SHIELD_DISABLED, CompanionMeleeCombat.evaluateShieldTiming(
                true, 60, true, 0.80F, 3.0, true, 18, true, 8.0, false, true, 10, 3.0));

        // Creeper early twitch at 5.2m (< 0.35F) -> LOWER so companion can kite/shove freely.
        Assertions.assertEquals(ShieldDecision.LOWER, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, true, 0.20F, 5.2, false, 0, false, 999.0, false, false, 0, 5.2));

        // Creeper swell >= 0.35F at 5.2m -> RAISE_CREEPER (well ahead of 5-tick block warm-up).
        Assertions.assertEquals(ShieldDecision.RAISE_CREEPER, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, true, 0.38F, 5.2, false, 0, false, 999.0, false, false, 0, 5.2));

        // Point-blank swelling Creeper (<= 4.0m) raises immediately even at low swell.
        Assertions.assertEquals(ShieldDecision.RAISE_CREEPER, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, true, 0.15F, 3.5, false, 0, false, 999.0, false, false, 0, 3.5));

        // Imminent Creeper overrides axe avoidance (surviving blast > keeping shield off cooldown).
        Assertions.assertEquals(ShieldDecision.RAISE_CREEPER, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, true, 0.50F, 4.5, false, 0, false, 999.0, true, false, 0, 3.0));

        // Axe shield-breaker in melee range -> AVOID_AXE_DISABLE (even if skeleton aiming or defensive style!).
        Assertions.assertEquals(ShieldDecision.AVOID_AXE_DISABLE, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, true, 14, true, 10.0, true, true, 10, 3.0));

        // Skeleton between shots / early draw (drawTicks < 6 at 12m) -> LOWER to sprint-close fast!
        Assertions.assertEquals(ShieldDecision.LOWER, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, true, 3, false, 12.0, false, false, 0, 12.0));

        // Skeleton draw >= 6 ticks at 12m -> RAISE_RANGED to snap-block release!
        Assertions.assertEquals(ShieldDecision.RAISE_RANGED, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, true, 6, false, 12.0, false, false, 0, 12.0));

        // Close-range archer (<= 6.5m) raises earlier at drawTicks >= 2.
        Assertions.assertEquals(ShieldDecision.RAISE_RANGED, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, true, 2, false, 5.5, false, false, 0, 5.5));

        // Charged Crossbow (Pillager/Piglin) raises immediately regardless of drawTicks!
        Assertions.assertEquals(ShieldDecision.RAISE_RANGED, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, true, 0, true, 11.0, false, false, 0, 11.0));

        // Non-draw aggressive ranged mob (drawTicks == -1) raises outside melee reach.
        Assertions.assertEquals(ShieldDecision.RAISE_RANGED, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, true, -1, false, 10.0, false, false, 0, 10.0));

        // Defensive style between melee swings -> RAISE_DEFENSIVE.
        Assertions.assertEquals(ShieldDecision.RAISE_DEFENSIVE, CompanionMeleeCombat.evaluateShieldTiming(
                true, 0, false, 0.0F, 999.0, false, 0, false, 999.0, false, true, 8, 3.2));
    }

    // =========================================================================
    // 4. Smarter Sprint-Reset Crits & W-Tap Coordination
    // =========================================================================

    @Test
    void sprintResetAndFallingCritCoordinatorProducesCrispSequences() {
        // Closing from 8m -> SPRINT_APPROACH.
        Assertions.assertEquals(SprintCritAction.SPRINT_APPROACH, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, false, false, false, false, 0, 0, 0, 0,
                8.0, 3.5, 0.0, 0.0, false, 0, 0.9, true));

        // Entering reach while sprinting -> EXECUTE_SPRINT_STRIKE (W-tap opener).
        // (With critJumpCooldown > 0 or against Creeper so sprint-shove takes priority!)
        Assertions.assertEquals(SprintCritAction.EXECUTE_SPRINT_STRIKE, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, false, true, false, true, 0, 0, 0, 0,
                3.0, 3.5, 0.0, 0.0, false, 0, 0.9, true),
                "Grounded sprint-shove vs non-swelling Creeper should execute W-tap sprint strike, not crit-jump");

        // Immediately after sprint strike (sprintResetTicks > 0) -> SPRINT_RESET_HOLD.
        Assertions.assertEquals(SprintCritAction.SPRINT_RESET_HOLD, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, false, false, false, false, 2, 20, 12, 8,
                5.0, 3.5, 0.0, 0.0, false, 0, 0.9, true));

        // Ready for crit jump against Zombie (cooldown <= 4, targetHurtTime <= 5) -> INITIATE_CRIT_JUMP.
        Assertions.assertEquals(SprintCritAction.INITIATE_CRIT_JUMP, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, false, false, false, false, 0, 0, 3, 2,
                2.5, 3.5, 0.1, 0.0, false, 0, 0.85, true));

        // Don't waste crit jump while target is deep in i-frames (targetHurtTime > 5).
        Assertions.assertNotEquals(SprintCritAction.INITIATE_CRIT_JUMP, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, false, false, false, false, 0, 0, 3, 8,
                2.5, 3.5, 0.1, 0.0, false, 0, 0.85, true));

        // Rising after jump (pendingCritTicks < 4) -> WAIT_CRIT_APEX.
        Assertions.assertEquals(SprintCritAction.WAIT_CRIT_APEX, CompanionMeleeCombat.evaluateSprintCritAction(
                false, false, false, false, false, false, 0, 24, 0, 0,
                2.5, 3.5, 0.4, 0.22, true, 1, 0.85, true));

        // Levitation / bounded cap at pendingCritTicks == 4 -> does NOT wait forever!
        Assertions.assertNotEquals(SprintCritAction.WAIT_CRIT_APEX, CompanionMeleeCombat.evaluateSprintCritAction(
                false, false, false, false, false, false, 0, 24, 0, 0,
                2.5, 3.5, 0.4, 0.22, true, CompanionMeleeCombat.MAX_PENDING_CRIT_WAIT_TICKS, 0.85, true));

        // Crossing apex descending (vy < -0.05) -> EXECUTE_FALLING_CRIT!
        Assertions.assertEquals(SprintCritAction.EXECUTE_FALLING_CRIT, CompanionMeleeCombat.evaluateSprintCritAction(
                false, false, false, false, false, false, 0, 20, 0, 0,
                2.6, 3.5, 0.3, -0.14, true, 3, 0.85, true));

        // Blocking or swelling Creeper suppresses sprint/crit actions cleanly.
        Assertions.assertEquals(SprintCritAction.NONE, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, true, false, false, false, 0, 0, 0, 0,
                2.5, 3.5, 0.0, 0.0, false, 0, 0.9, true));
        Assertions.assertEquals(SprintCritAction.NONE, CompanionMeleeCombat.evaluateSprintCritAction(
                true, false, false, true, true, false, 0, 0, 0, 0,
                3.0, 3.5, 0.0, 0.0, false, 0, 0.9, true));
    }

    // =========================================================================
    // 5. Archetype & Cooldown-Synced Strafe Spacing (Zero-Alloc)
    // =========================================================================

    @Test
    void strafeSpacingAdaptsByArchetypeAndCooldownWithZeroAllocDeadband() {
        double swellingCreeper = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, true, true, false, false, 8, 13);
        double calmCreeperCd = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, true, false, false, false, 8, 13);
        double calmCreeperReady = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, true, false, false, false, 1, 13);
        double axeBreakerCd = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, false, false, true, false, 10, 13);
        double axeBreakerReady = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, false, false, true, false, 2, 13);
        double meleeEarlyCd = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, false, false, false, false, 11, 13);
        double meleeLateCd = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, false, false, false, false, 2, 13);
        double rangedClose = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, false, false, false, true, 8, 13);

        Assertions.assertEquals(CompanionMeleeCombat.CREEPER_SAFE_SPACING, swellingCreeper, 1e-6);
        Assertions.assertEquals(CompanionMeleeCombat.CREEPER_STRIKE_SPACING, calmCreeperCd, 1e-6);
        Assertions.assertTrue(calmCreeperReady < calmCreeperCd, "Creeper spacing should step in right before strike");
        Assertions.assertTrue(axeBreakerCd >= CompanionMeleeCombat.AXE_SAFE_SPACING,
                "Axe shield-breaker cooldown spacing must hold outside axe arc");
        Assertions.assertTrue(axeBreakerReady < axeBreakerCd, "Axe spacing should step in right before strike");
        Assertions.assertTrue(meleeEarlyCd > meleeLateCd,
                "Standard melee should weave outward early in cooldown and glide inward when ready");
        Assertions.assertEquals(CompanionMeleeCombat.RANGED_PRESSURE_SPACING, rangedClose, 1e-6);
        Assertions.assertTrue(swellingCreeper > calmCreeperCd && axeBreakerCd > meleeLateCd && meleeLateCd > rangedClose);

        // Zero-alloc computeTacticalStrafePointInto matches computeTacticalStrafePoint bit-for-bit.
        double[] legacy = CompanionMeleeCombat.computeTacticalStrafePoint(1.0, 64.0, 2.0, 4.0, 64.0, 2.0, 2.8, 1, 1.8);
        double[] buf = new double[3];
        CompanionMeleeCombat.computeTacticalStrafePointInto(1.0, 64.0, 2.0, 4.0, 64.0, 2.0, 2.8, 1, 1.8, buf);
        Assertions.assertArrayEquals(legacy, buf, 0.0);

        // Radial deadband produces pure lateral tangent motion when already within desiredDist +/- 0.25.
        CompanionMeleeCombat.computeOptimalStrafePointInto(0.0, 64.0, 0.0, 2.9, 64.0, 0.0, 2.8, 1, 1.5, 0.25, buf);
        Assertions.assertEquals(0.0, buf[0], 1e-9, "Within radial deadband, x should not oscillate toward/away from target");
        Assertions.assertEquals(1.5, buf[2], 1e-9, "Within radial deadband, motion should be pure tangent orbit");

        long strafeBytes = measureMinBytesPerOp(400, 200, () -> {
            double sp = CompanionMeleeCombat.computeDesiredStrafeSpacing(3.5, false, false, true, false, 8, 13);
            CompanionMeleeCombat.computeOptimalStrafePointInto(0.0, 64.0, 0.0, 3.2, 64.0, 1.0, sp, 1, 1.8, 0.25, buf);
            return Double.doubleToRawLongBits(buf[0] + buf[2]);
        });
        if (strafeBytes >= 0L) {
            Assertions.assertEquals(0L, strafeBytes, "Strafe spacing & point math must allocate 0 B/op");
        }
    }

    // =========================================================================
    // 6. FBXCraft v5/v6 Melee Animation Hooks & Blend Speed Sync
    // =========================================================================

    @Test
    void meleeAnimationHooksSyncWithFbxV5CatalogAndCombatBlendSpeeds() {
        // Every combat clip referenced by CompanionMeleeCombat must exist in the 192-clip catalog!
        List<String> allCombatClips = List.of(
                CompanionMeleeCombat.ANIM_SWORD_SLASH_1,
                CompanionMeleeCombat.ANIM_SWORD_SLASH_2,
                CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3,
                CompanionMeleeCombat.ANIM_SWORD_LUNGE,
                CompanionMeleeCombat.ANIM_AXE_SLAM,
                CompanionMeleeCombat.ANIM_SHIELD_BLOCK,
                CompanionMeleeCombat.ANIM_SHIELD_BASH,
                CompanionMeleeCombat.ANIM_PARRY_DEFLECT,
                CompanionMeleeCombat.ANIM_DODGE_ROLL,
                CompanionMeleeCombat.ANIM_HIT_FLINCH,
                CompanionMeleeCombat.ANIM_VICTORY_SALUTE
        );
        for (String clip : allCombatClips) {
            Assertions.assertTrue(CompanionAnimationController.allAnimations().containsKey(clip),
                    "Melee combat clip missing from CompanionAnimationController catalog: " + clip);
        }

        // Strike animation selection across weapon classes & tactical flavors.
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_SHIELD_BASH,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.SWORD, 0, false, false, true));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_AXE_SLAM,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.AXE, 0, true, true, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_AXE_SLAM,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.HAMMER, 2, false, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_SWORD_LUNGE,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.SWORD, 0, false, true, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_SWORD_LUNGE,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.TRIDENT, 1, true, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_SWORD_SLASH_1,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.SWORD, 0, false, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_SWORD_SLASH_2,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.SWORD, 1, true, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3,
                CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.SWORD, 2, false, false, false));

        // Transition-aware FBXCraft v5/v6 combat blend speeds.
        Assertions.assertEquals(CompanionAnimationController.BLEND_FLINCH_SEC,
                CompanionMeleeCombat.selectCombatAnimationBlendSec(
                        CompanionMeleeCombat.ANIM_SWORD_SLASH_1, CompanionMeleeCombat.ANIM_HIT_FLINCH), 1e-5F);
        Assertions.assertEquals(CompanionAnimationController.BLEND_COMBAT_COMBO_SEC,
                CompanionMeleeCombat.selectCombatAnimationBlendSec(
                        CompanionMeleeCombat.ANIM_SWORD_SLASH_1, CompanionMeleeCombat.ANIM_SWORD_SLASH_2), 1e-5F);
        Assertions.assertEquals(CompanionAnimationController.BLEND_COMBAT_COMBO_SEC,
                CompanionMeleeCombat.selectCombatAnimationBlendSec(
                        CompanionMeleeCombat.ANIM_SHIELD_BLOCK, CompanionMeleeCombat.ANIM_SHIELD_BASH), 1e-5F);
        Assertions.assertEquals(CompanionAnimationController.BLEND_COMBAT_ENTER_SEC,
                CompanionMeleeCombat.selectCombatAnimationBlendSec(
                        "", CompanionMeleeCombat.ANIM_SWORD_SLASH_1), 1e-5F);
        Assertions.assertEquals(CompanionAnimationController.BLEND_COMBAT_EXIT_SEC,
                CompanionMeleeCombat.selectCombatAnimationBlendSec(
                        CompanionMeleeCombat.ANIM_SHIELD_BLOCK, CompanionAnimationController.ANIM_AUTO), 1e-5F);

        // Layer selection: planted heavy/finisher uses FULL_BODY; moving/airborne/slashes use UPPER_BODY.
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_FULL,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_UPPER,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3, true, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_UPPER,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_AXE_SLAM, false, true));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_FULL,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_DODGE_ROLL, true, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_FULL,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_VICTORY_SALUTE, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_UPPER,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_SWORD_SLASH_1, false, false));
        Assertions.assertEquals(CompanionMeleeCombat.ANIM_LAYER_UPPER,
                CompanionMeleeCombat.selectCombatAnimationLayer(CompanionMeleeCombat.ANIM_SHIELD_BLOCK, false, false));

        // Playback speed pacing: fast sword > heavy axe, crit >= normal, all strictly finite & bounded.
        float fastSword = CompanionMeleeCombat.selectCombatAnimationSpeed(
                MeleeWeaponClass.SWORD, CompanionMeleeCombat.ANIM_SWORD_SLASH_1, false, 12);
        float critSword = CompanionMeleeCombat.selectCombatAnimationSpeed(
                MeleeWeaponClass.SWORD, CompanionMeleeCombat.ANIM_SWORD_SLASH_2, true, 12);
        float heavyAxe = CompanionMeleeCombat.selectCombatAnimationSpeed(
                MeleeWeaponClass.AXE, CompanionMeleeCombat.ANIM_AXE_SLAM, false, 20);
        Assertions.assertTrue(critSword > fastSword && fastSword > heavyAxe && heavyAxe >= 1.0F);
        Assertions.assertTrue(critSword <= 1.35F);

        // Clearable combat clips include all transient melee clips, NEVER victory salute or social emotes.
        for (String clip : allCombatClips) {
            boolean expected = !CompanionMeleeCombat.ANIM_VICTORY_SALUTE.equals(clip);
            Assertions.assertEquals(expected, CompanionMeleeCombat.isClearableCombatAnimation(clip),
                    "isClearableCombatAnimation mismatch for " + clip);
        }
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation("hug_warm"));
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation("dance_pop_bounce"));
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation(""));
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation(null));

        // Zero-alloc verification on combat animation hook helpers.
        long animBytes = measureMinBytesPerOp(400, 200, () -> {
            String a = CompanionMeleeCombat.selectMeleeStrikeAnimation(MeleeWeaponClass.SWORD, 2, true, false, false);
            float b = CompanionMeleeCombat.selectCombatAnimationBlendSec(CompanionMeleeCombat.ANIM_SWORD_SLASH_2, a);
            String l = CompanionMeleeCombat.selectCombatAnimationLayer(a, false, false);
            float sp = CompanionMeleeCombat.selectCombatAnimationSpeed(MeleeWeaponClass.SWORD, a, true, 12);
            return Float.floatToRawIntBits(b + sp) + l.length();
        });
        if (animBytes >= 0L) {
            Assertions.assertEquals(0L, animBytes, "Combat animation hooks & blend lookup must allocate 0 B/op");
        }
    }

    // =========================================================================
    // 7. Strict Dedicated-Server Bytecode Hygiene (Zero fbxskins/tacz/client)
    // =========================================================================

    @Test
    void meleeCombatClassHasZeroClientFbxSkinsOrTaczBytecodeLeaks() throws Exception {
        String resource = CompanionMeleeCombat.class.getName().replace('.', '/') + ".class";
        byte[] bytes;
        try (InputStream in = CompanionMeleeCombat.class.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Could not load class bytes for " + resource);
            bytes = in.readAllBytes();
        }
        String raw = new String(bytes, StandardCharsets.ISO_8859_1);
        Assertions.assertFalse(raw.contains("dev/fbxskins"),
                "CompanionMeleeCombat must have ZERO dev/fbxskins bytecode references");
        Assertions.assertFalse(raw.contains("com/tacz"),
                "CompanionMeleeCombat must have ZERO com/tacz bytecode references");
        Assertions.assertFalse(raw.contains("net/minecraft/client"),
                "CompanionMeleeCombat must have ZERO net/minecraft/client bytecode references");
    }

    // =========================================================================
    // Reference Wave 2 Regex Helpers & Allocation Probe
    // =========================================================================

    private static boolean refIsShieldItemId(String itemId) {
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
        return REF_SHIELD_ID.matcher(path).find();
    }

    private static boolean refIsRangedOrFirearmId(String itemId) {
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
        return REF_FIREARM_ID.matcher(path).find();
    }

    private static MeleeWeaponClass refClassifyMeleeWeaponId(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return MeleeWeaponClass.UNARMED;
        }
        String norm = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = norm.indexOf(':');
        String ns = colon >= 0 ? norm.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? norm.substring(colon + 1) : norm;
        if (path.isBlank() || refIsShieldItemId(norm) || refIsRangedOrFirearmId(norm)) {
            return MeleeWeaponClass.UNARMED;
        }
        if (REF_NON_WEAPON_ID.matcher(path).find()) {
            return MeleeWeaponClass.UNARMED;
        }
        if (ns.equals("tconstruct") && (path.endsWith("_head") || path.endsWith("_blade")
                || path.endsWith("_handle") || path.endsWith("_binding") || path.endsWith("_guard")
                || path.endsWith("_rod"))) {
            return MeleeWeaponClass.UNARMED;
        }
        if (REF_MINING_UTILITY_ID.matcher(path).find() && !path.contains("war_pick")) {
            return MeleeWeaponClass.UNARMED;
        }
        if (REF_SWORD_ID.matcher(path).find()) {
            return MeleeWeaponClass.SWORD;
        }
        if (REF_AXE_ID.matcher(path).find()) {
            return MeleeWeaponClass.AXE;
        }
        if (REF_HAMMER_ID.matcher(path).find()) {
            return MeleeWeaponClass.HAMMER;
        }
        if (REF_TRIDENT_ID.matcher(path).find()) {
            return MeleeWeaponClass.TRIDENT;
        }
        if (path.contains("war_pick") || path.contains("scythe") || path.contains("gauntlet")
                || path.contains("claw") || path.contains("whip") || path.contains("melting_pan")) {
            return MeleeWeaponClass.GENERIC_MELEE;
        }
        return MeleeWeaponClass.UNARMED;
    }

    private static double refComputeHeuristicMeleeDps(String itemId) {
        MeleeWeaponClass cls = refClassifyMeleeWeaponId(itemId);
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
            case SWORD -> CompanionMeleeCombat.computeMeleeDps(4.0 + tierBonus, 1.6, 0.0, 1.0);
            case AXE -> CompanionMeleeCombat.computeMeleeDps(6.0 + tierBonus, 1.0, 0.0, 1.0);
            case HAMMER -> CompanionMeleeCombat.computeMeleeDps(7.0 + tierBonus * 1.2, 0.8, 0.0, 1.0);
            case TRIDENT -> CompanionMeleeCombat.computeMeleeDps(8.0 + tierBonus * 0.5, 1.1, 0.0, 1.0);
            case GENERIC_MELEE -> CompanionMeleeCombat.computeMeleeDps(4.5 + tierBonus, 1.3, 0.0, 1.0);
            case UNARMED -> 0.0;
        };
    }

    @FunctionalInterface
    private interface LongOp {
        long run();
    }

    private static long measureMinBytesPerOp(int warmupIters, int measureIters, LongOp op) {
        var mx = ManagementFactory.getThreadMXBean();
        if (!(mx instanceof com.sun.management.ThreadMXBean sunMx)
                || !sunMx.isThreadAllocatedMemorySupported()) {
            return -1L;
        }
        if (!sunMx.isThreadAllocatedMemoryEnabled()) {
            sunMx.setThreadAllocatedMemoryEnabled(true);
        }
        long tid = Thread.currentThread().threadId();
        long sink = 0L;
        for (int i = 0; i < warmupIters; i++) {
            sink ^= op.run();
        }
        long minBytes = Long.MAX_VALUE;
        for (int round = 0; round < 5; round++) {
            long before = sunMx.getThreadAllocatedBytes(tid);
            for (int i = 0; i < measureIters; i++) {
                sink ^= op.run();
            }
            long after = sunMx.getThreadAllocatedBytes(tid);
            long perOp = Math.max(0L, after - before) / measureIters;
            if (perOp < minBytes) {
                minBytes = perOp;
            }
        }
        if (sink == Long.MIN_VALUE) {
            System.out.print("");
        }
        return minBytes;
    }
}
