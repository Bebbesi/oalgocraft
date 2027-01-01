package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.bridge.CommandRegistry;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationEntry;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationState;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.MicroLifeSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.MicroLifeTrigger;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.ProximityAlignment;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionGoals;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.MeleeWeaponClass;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.ThreatFactors;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.BallisticAim;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat.CombatDecision;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio.BlockPlacementKind;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio.CapturedBlock;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio.OrientedBlockSpec;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler.PermissionDecision;
import com.oalgocraft.mind.companion.client.CompanionRenderState;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.AnimationRenderParams;
import com.oalgocraft.mind.companion.client.FbxCompanionBridge.LookTargetAngles;
import com.oalgocraft.mind.companion.client.OalgoCompanionRenderer;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity.PassiveRegenDecision;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.companion.net.CompanionPayloads;
import com.oalgocraft.mind.schematic.SchematicBuilderTask;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Pure-Java JUnit 5 verification suite for the Azy Wave 2 Ultimate Overhaul:
 * <ul>
 *   <li>Tank base attributes ({@code MAX_HEALTH >= 200.0}, {@code ARMOR >= 20.0},
 *       {@code ARMOR_TOUGHNESS >= 12.0}, {@code KNOCKBACK_RESISTANCE >= 0.6}), proportional legacy
 *       upgrade, passive regeneration, combat style &amp; animation JSON normalization.</li>
 *   <li>{@link CompanionMeleeCombat}: threat scoring (Creeper &amp; owner-attacker priority),
 *       highest-DPS melee weapon &amp; shield selection (excluding ranged/TaCZ), combo animations,
 *       shield raise &amp; crit jump predicates.</li>
 *   <li>{@link CompanionRangedCombat} &amp; {@link TaczCompanionBridge}: gravity-compensated
 *       velocity-leading ballistic aiming ({@code computeBallisticAim}), discrete projectile
 *       accuracy, friendly-fire corridor safety, auto ranged/melee selector, and zero-TaCZ
 *       reflection safety ({@code 0 NoClassDefFoundError}).</li>
 *   <li>{@link CompanionSchematicStudio}: dual-format JSON schematic round-trip, survival BOM
 *       calculation, strict bottom-up outside-in layer ordering, oriented stairs/slabs/doors/beds
 *       parsing, and palette override orientation preservation.</li>
 *   <li>{@link CompanionAnimationController}: bilingual IT/EN fuzzy alias resolution
 *       ({@code abbraccio -> hug_*}, {@code carezza -> caress_*}, {@code danza -> dance_*}),
 *       proximity alignment math ({@code 0.72m}/{@code 0.95m}), timed expiry back to {@code auto}
 *       with {@code blendSec=0.30}, and autonomous micro-life non-override guards.</li>
 *   <li>{@link FbxCompanionBridge}: v4 optional {@code MethodHandle} null-safety on absent &amp;
 *       legacy v1 builds, full v4 stub binding, look-target clamping/smoothing, and zero
 *       {@code dev/fbxskins}, {@code com/tacz}, or server-side {@code net/minecraft/client}
 *       bytecode leaks.</li>
 *   <li>All 9 new Wave 2 RPCs registered in {@link CompanionRpcHandler#ALL_METHODS} (74 total)
 *       and {@link CommandRegistry}, properly classified (read-only vs mutating), and strictly
 *       OP-only gated ({@code OP_REQUIRED}).</li>
 * </ul>
 */
class CompanionWave2OverhaulTest {

    // -------------------------------------------------------------------------
    // Minimal v1-only & full v4 FbxEntityApi test stubs (zero dev.fbxskins.*)
    // -------------------------------------------------------------------------

    /** Simulates an older fbxskins v1 build lacking all v4 animation/look-target methods. */
    public static final class LegacyV1OnlyFbxApi {
        public static boolean isAvailable() {
            return true;
        }

        public static boolean attach(
                LivingEntity entity,
                AvatarRenderState state,
                String modelKey,
                float mouthOpenness,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            return true;
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }
    }

    /** Full v4 stub matching FBXCraft v4 FbxEntityApi exact MethodType descriptors. */
    public static final class FakeV4FbxApi {
        static volatile boolean available = true;
        static final Map<UUID, String> ACTIVE_ANIM = new ConcurrentHashMap<>();
        static final Map<UUID, String> ACTIVE_LAYER = new ConcurrentHashMap<>();
        static final Map<UUID, float[]> LOOK_TARGETS = new ConcurrentHashMap<>();
        static volatile int setAnimCalls = 0;
        static volatile int clearAnimCalls = 0;
        static volatile int setLookCalls = 0;
        static volatile String lastClearedLayer = null;
        static volatile boolean rejectAllSetAnim = false;

        static void reset() {
            available = true;
            ACTIVE_ANIM.clear();
            ACTIVE_LAYER.clear();
            LOOK_TARGETS.clear();
            setAnimCalls = 0;
            clearAnimCalls = 0;
            setLookCalls = 0;
            lastClearedLayer = null;
            rejectAllSetAnim = false;
        }

        public static boolean isAvailable() {
            return available;
        }

        public static boolean attach(
                LivingEntity entity,
                AvatarRenderState state,
                String modelKey,
                float mouthOpenness,
                String poseName,
                Map<String, Float> menuOverrides
        ) {
            return available;
        }

        public static RenderLayer<AvatarRenderState, PlayerModel> createLayer(
                RenderLayerParent<AvatarRenderState, PlayerModel> parent
        ) {
            return null;
        }

        public static void clearEntityState(UUID entityId) {
            if (entityId != null) {
                ACTIVE_ANIM.remove(entityId);
                ACTIVE_LAYER.remove(entityId);
                LOOK_TARGETS.remove(entityId);
            }
        }

        public static boolean setEntityAnimation(
                UUID entityId,
                String animId,
                float speed,
                float blendSec,
                boolean loop,
                String layer
        ) {
            setAnimCalls++;
            if (rejectAllSetAnim || !available || entityId == null || animId == null || animId.isBlank()
                    || !Float.isFinite(speed) || !Float.isFinite(blendSec)) {
                return false;
            }
            String low = animId.trim().toLowerCase(Locale.ROOT);
            if ("auto".equals(low) || "off".equals(low) || "none".equals(low) || "clear".equals(low) || "stop".equals(low)) {
                ACTIVE_ANIM.remove(entityId);
                ACTIVE_LAYER.remove(entityId);
                return true;
            }
            ACTIVE_ANIM.put(entityId, low);
            ACTIVE_LAYER.put(entityId, layer == null ? "FULL_BODY" : layer.trim().toUpperCase(Locale.ROOT));
            return true;
        }

        public static boolean clearEntityAnimation(UUID entityId, String layer, float blendSec) {
            clearAnimCalls++;
            lastClearedLayer = layer;
            if (!available || entityId == null || !Float.isFinite(blendSec)) {
                return false;
            }
            boolean had = ACTIVE_ANIM.remove(entityId) != null;
            ACTIVE_LAYER.remove(entityId);
            return had;
        }

        public static String listAnimationsJson() {
            return "{\"count\":192,\"totalCount\":192,\"packCount\":16,\"categories\":[\"affection\",\"dance_pop\"],\"clips\":[{\"id\":\"hug_warm\"}]}";
        }

        public static String getEntityAnimationStateJson(UUID entityId) {
            if (entityId == null) {
                return FbxCompanionBridge.DEFAULT_ENTITY_ANIMATION_STATE_JSON;
            }
            String anim = ACTIVE_ANIM.get(entityId);
            String layer = ACTIVE_LAYER.getOrDefault(entityId, "FULL_BODY");
            JsonObject o = new JsonObject();
            o.addProperty("active", anim != null);
            o.addProperty("explicitBase", anim != null && !"UPPER_BODY".equals(layer));
            o.addProperty("explicitOverlay", anim != null && "UPPER_BODY".equals(layer));
            o.addProperty("blending", false);
            o.addProperty("baseWeight", anim != null ? 1.0 : 0.0);
            o.addProperty("overlayWeight", anim != null && "UPPER_BODY".equals(layer) ? 1.0 : 0.0);
            if (anim != null) {
                JsonObject b = new JsonObject();
                b.addProperty("id", anim);
                b.addProperty("layer", layer);
                o.add("base", b);
            }
            float[] look = LOOK_TARGETS.get(entityId);
            if (look != null) {
                JsonObject lt = new JsonObject();
                lt.addProperty("relYaw", look[0]);
                lt.addProperty("relPitch", look[1]);
                o.add("lookTarget", lt);
            }
            return o.toString();
        }

        public static boolean setEntityLookTarget(UUID entityId, float relYaw, float relPitch) {
            setLookCalls++;
            if (!available || entityId == null || !Float.isFinite(relYaw) || !Float.isFinite(relPitch)) {
                return false;
            }
            LOOK_TARGETS.put(entityId, new float[]{relYaw, relPitch});
            return true;
        }
    }

    @BeforeEach
    void setUp() {
        FbxCompanionBridge.resetForTest();
        FakeV4FbxApi.reset();
        CompanionAnimationController.clearAllStates();
        CompanionMeleeCombat.clearAllStates();
    }

    @AfterEach
    void tearDown() {
        FbxCompanionBridge.resetForTest();
        FakeV4FbxApi.reset();
        CompanionAnimationController.clearAllStates();
        CompanionMeleeCombat.clearAllStates();
    }

    // =========================================================================
    // 1. Tank Base Attributes, Legacy Auto-Upgrade & Survival Mechanics
    // =========================================================================

    @Test
    void tankBaseAttributesLegacyUpgradeRegenAndSyncedFieldHelpers() {
        // Constants satisfy all Wave 2 tank baselines.
        Assertions.assertTrue(OalgoCompanionEntity.BASE_MAX_HEALTH >= 200.0,
                "MAX_HEALTH must be >= 200.0");
        Assertions.assertTrue(OalgoCompanionEntity.BASE_ARMOR >= 20.0,
                "ARMOR must be >= 20.0");
        Assertions.assertTrue(OalgoCompanionEntity.BASE_ARMOR_TOUGHNESS >= 12.0,
                "ARMOR_TOUGHNESS must be >= 12.0");
        Assertions.assertTrue(OalgoCompanionEntity.BASE_KNOCKBACK_RESISTANCE >= 0.6,
                "KNOCKBACK_RESISTANCE must be >= 0.6");
        Assertions.assertTrue(OalgoCompanionEntity.BASE_ATTACK_DAMAGE >= 10.0);
        Assertions.assertTrue(OalgoCompanionEntity.BASE_MOVEMENT_SPEED >= 0.36);
        Assertions.assertTrue(OalgoCompanionEntity.BASE_STEP_HEIGHT >= 1.05);

        // Actual AttributeSupplier built by createAttributes() enforces all tank values.
        AttributeSupplier supplier = OalgoCompanionEntity.createAttributes().build();
        Assertions.assertTrue(supplier.getBaseValue(Attributes.MAX_HEALTH) >= 200.0);
        Assertions.assertTrue(supplier.getBaseValue(Attributes.ARMOR) >= 20.0);
        Assertions.assertTrue(supplier.getBaseValue(Attributes.ARMOR_TOUGHNESS) >= 12.0);
        Assertions.assertTrue(supplier.getBaseValue(Attributes.KNOCKBACK_RESISTANCE) >= 0.6);
        Assertions.assertTrue(supplier.getBaseValue(Attributes.ATTACK_DAMAGE) >= 10.0);
        Assertions.assertTrue(supplier.getBaseValue(Attributes.MOVEMENT_SPEED) >= 0.36);
        Assertions.assertTrue(supplier.getBaseValue(Attributes.STEP_HEIGHT) >= 1.05);

        // Proportional legacy HP upgrade (20 HP -> 200 HP) preserves ratios & dead state.
        Assertions.assertEquals(200.0F,
                OalgoCompanionEntity.computeProportionalUpgradedHealth(20.0F, 20.0, 200.0), 1e-4F);
        Assertions.assertEquals(100.0F,
                OalgoCompanionEntity.computeProportionalUpgradedHealth(10.0F, 20.0, 200.0), 1e-4F);
        Assertions.assertEquals(0.0F,
                OalgoCompanionEntity.computeProportionalUpgradedHealth(0.0F, 20.0, 200.0), 1e-4F);
        Assertions.assertEquals(180.0F,
                OalgoCompanionEntity.computeProportionalUpgradedHealth(180.0F, 200.0, 200.0), 1e-4F);

        // Passive regeneration schedule: +1.0 HP / 20t when fed & calm; +0.5 HP / 40t in tough fight.
        PassiveRegenDecision calmFed = OalgoCompanionEntity.computePassiveRegen(150.0F, 200.0F, 18, false, 0);
        Assertions.assertEquals(1.0F, calmFed.healAmount(), 1e-4F);
        Assertions.assertEquals(20, calmFed.cooldownTicks());

        PassiveRegenDecision inFight = OalgoCompanionEntity.computePassiveRegen(120.0F, 200.0F, 18, true, 0);
        Assertions.assertEquals(0.5F, inFight.healAmount(), 1e-4F);
        Assertions.assertEquals(40, inFight.cooldownTicks());

        Assertions.assertEquals(PassiveRegenDecision.NONE,
                OalgoCompanionEntity.computePassiveRegen(200.0F, 200.0F, 20, false, 0));
        Assertions.assertEquals(PassiveRegenDecision.NONE,
                OalgoCompanionEntity.computePassiveRegen(100.0F, 200.0F, 18, false, 5));

        // Auto-eat & golden apple vitality scaling.
        Assertions.assertTrue(OalgoCompanionEntity.shouldAutoEat(100.0F, 200.0F, 20, true));
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoEat(195.0F, 200.0F, 20, false));
        Assertions.assertTrue(
                OalgoCompanionEntity.computeFoodHealAmount(4, "minecraft:enchanted_golden_apple")
                        > OalgoCompanionEntity.computeFoodHealAmount(4, "minecraft:golden_apple"));
        Assertions.assertTrue(
                OalgoCompanionEntity.computeFoodHealAmount(4, "minecraft:golden_apple")
                        > OalgoCompanionEntity.computeFoodHealAmount(8, "minecraft:cooked_beef"));

        // Combat style & animationJson normalization.
        for (String valid : List.of("auto", "melee", "ranged", "defensive", "passive")) {
            Assertions.assertTrue(OalgoCompanionEntity.isValidCombatStyle(valid));
            Assertions.assertEquals(valid, OalgoCompanionEntity.normalizeCombatStyle("  " + valid.toUpperCase(Locale.ROOT) + " "));
        }
        Assertions.assertFalse(OalgoCompanionEntity.isValidCombatStyle("berserk"));
        Assertions.assertEquals("auto", OalgoCompanionEntity.normalizeCombatStyle("berserk"));

        String builtAnim = OalgoCompanionEntity.buildAnimationJson(
                "hug_warm", 1.0F, 0.35F, true, "FULL_BODY", 420L, 12.5F, -4.0F);
        JsonObject parsedAnim = JsonParser.parseString(builtAnim).getAsJsonObject();
        Assertions.assertEquals("hug_warm", parsedAnim.get("animId").getAsString());
        Assertions.assertEquals(0.35F, parsedAnim.get("blendSec").getAsFloat(), 1e-3F);
        Assertions.assertEquals(12.5F, parsedAnim.get("targetYaw").getAsFloat(), 1e-2F);
        Assertions.assertEquals("", OalgoCompanionEntity.normalizeAnimationJson("{broken"));
        Assertions.assertEquals("", OalgoCompanionEntity.normalizeAnimationJson("clear"));
    }

    // =========================================================================
    // 2. CompanionMeleeCombat: Threat Prioritization & Weapon Selection
    // =========================================================================

    @Test
    void meleeCombatPrioritizesCreepersAndOwnerAttackersAndSelectsBestLoadout() {
        // Threat scoring: swelling Creeper near owner > owner-attacking Zombie > generic Zombie.
        ThreatFactors swellingCreeperNearOwner = new ThreatFactors(
                "minecraft:creeper", true, true, false, false,
                true, true, false, false, false,
                3.5, 5.0, 1.0, true);
        ThreatFactors ownerAttackerZombie = new ThreatFactors(
                "minecraft:zombie", true, true, true, false,
                false, false, false, false, false,
                4.0, 6.0, 1.0, true);
        ThreatFactors companionAttackerZombie = new ThreatFactors(
                "minecraft:zombie", true, false, false, true,
                false, false, false, false, false,
                10.0, 3.0, 1.0, true);
        ThreatFactors rangedWitch = new ThreatFactors(
                "minecraft:witch", true, false, false, false,
                false, false, true, true, false,
                7.0, 7.0, 1.0, true);
        ThreatFactors idleZombie = new ThreatFactors(
                "minecraft:zombie", true, false, false, false,
                false, false, false, false, false,
                7.0, 7.0, 1.0, true);
        ThreatFactors peacefulCow = new ThreatFactors(
                "minecraft:cow", false, false, false, false,
                false, false, false, false, false,
                2.0, 2.0, 1.0, true);

        double sCreeper = CompanionMeleeCombat.scoreThreat(swellingCreeperNearOwner);
        double sOwnerAttacker = CompanionMeleeCombat.scoreThreat(ownerAttackerZombie);
        double sCompAttacker = CompanionMeleeCombat.scoreThreat(companionAttackerZombie);
        double sWitch = CompanionMeleeCombat.scoreThreat(rangedWitch);
        double sIdleZombie = CompanionMeleeCombat.scoreThreat(idleZombie);
        double sCow = CompanionMeleeCombat.scoreThreat(peacefulCow);

        Assertions.assertTrue(sCreeper > sOwnerAttacker,
                "Swelling Creeper near owner (" + sCreeper + ") must outscore owner-attacking zombie (" + sOwnerAttacker + ")");
        Assertions.assertTrue(sOwnerAttacker > sCompAttacker,
                "Mob attacking owner (" + sOwnerAttacker + ") must outscore mob attacking companion (" + sCompAttacker + ")");
        Assertions.assertTrue(sWitch > sIdleZombie,
                "Witch (" + sWitch + ") must outscore generic zombie (" + sIdleZombie + ")");
        Assertions.assertTrue(sIdleZombie > 0.0);
        Assertions.assertEquals(0.0, sCow, 1e-6, "Non-hostile peaceful mob must score 0.0");

        // Weapon selection: picks highest-DPS melee sword while strictly rejecting bows, shields, and TaCZ guns.
        List<String> invIds = List.of(
                "minecraft:bow",
                "tacz:modern_kinetic_gun",
                "minecraft:shield",
                "minecraft:iron_sword",
                "minecraft:netherite_sword",
                "minecraft:crossbow",
                "minecraft:oak_planks"
        );
        double[] damages = {0.0, 25.0, 0.0, 6.0, 8.0, 0.0, 0.0};
        double[] speeds = {1.0, 4.0, 1.0, 1.6, 1.6, 1.0, 1.0};
        double[] durs = {1.0, 1.0, 1.0, 1.0, 0.95, 1.0, 1.0};
        Assertions.assertEquals(4, CompanionMeleeCombat.selectBestMeleeWeaponIndex(invIds, damages, speeds, durs),
                "Must select minecraft:netherite_sword (slot 4) and ignore TaCZ gun/bow/shield");

        // Only ranged/non-weapons -> returns -1.
        Assertions.assertEquals(-1, CompanionMeleeCombat.selectBestMeleeWeaponIndex(
                List.of("minecraft:bow", "tacz:modern_kinetic_gun", "minecraft:shield", "minecraft:cobblestone"),
                new double[]{0, 20, 0, 0}, new double[]{1, 4, 1, 1}, new double[]{1, 1, 1, 1}));

        // Classification & firearm exclusion edge cases.
        Assertions.assertEquals(MeleeWeaponClass.SWORD, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:diamond_sword"));
        Assertions.assertEquals(MeleeWeaponClass.AXE, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:netherite_axe"));
        Assertions.assertEquals(MeleeWeaponClass.HAMMER, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:mace"));
        Assertions.assertEquals(MeleeWeaponClass.TRIDENT, CompanionMeleeCombat.classifyMeleeWeaponId("minecraft:trident"));
        Assertions.assertTrue(CompanionMeleeCombat.isRangedOrFirearmId("tacz:modern_kinetic_gun"));
        Assertions.assertTrue(CompanionMeleeCombat.isRangedOrFirearmId("minecraft:bow"));
        Assertions.assertFalse(CompanionMeleeCombat.isRangedOrFirearmId("minecraft:bowl"));
        Assertions.assertTrue(CompanionMeleeCombat.isShieldItemId("minecraft:shield"));

        // Shield selection prefers healthier higher-durability shield.
        Assertions.assertEquals(2, CompanionMeleeCombat.selectBestShieldIndex(
                List.of("minecraft:iron_sword", "minecraft:shield", "mod:tower_shield"),
                new int[]{250, 336, 700},
                new double[]{1.0, 0.5, 0.95}));

        // Attack cooldowns strictly inside [12, 20] ticks & 3-hit combo / axe slam animations.
        int swordCd = CompanionMeleeCombat.computeAttackCooldownTicks(1.6, MeleeWeaponClass.SWORD);
        int axeCd = CompanionMeleeCombat.computeAttackCooldownTicks(1.0, MeleeWeaponClass.AXE);
        Assertions.assertTrue(swordCd >= CompanionMeleeCombat.MIN_ATTACK_COOLDOWN_TICKS
                && swordCd <= CompanionMeleeCombat.MAX_ATTACK_COOLDOWN_TICKS);
        Assertions.assertTrue(axeCd >= 18 && axeCd <= CompanionMeleeCombat.MAX_ATTACK_COOLDOWN_TICKS);
        Assertions.assertEquals("combat_sword_slash_1", CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, 0));
        Assertions.assertEquals("combat_sword_slash_2", CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, 1));
        Assertions.assertEquals("combat_sword_cleave_3", CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.SWORD, 2));
        Assertions.assertEquals("combat_axe_slam", CompanionMeleeCombat.selectComboAnimation(MeleeWeaponClass.AXE, 1));

        // Shield blocking & safe crit jump predicates.
        Assertions.assertTrue(CompanionMeleeCombat.shouldRaiseShield(true, true, false, false, 0, 5.0));
        Assertions.assertTrue(CompanionMeleeCombat.shouldRaiseShield(true, false, true, false, 0, 12.0));
        Assertions.assertFalse(CompanionMeleeCombat.shouldRaiseShield(false, true, true, true, 10, 3.0));
        Assertions.assertTrue(CompanionMeleeCombat.shouldAttemptCritJump(true, false, false, false, 0, 2, 2.4, 0.2, 0.85));
        Assertions.assertFalse(CompanionMeleeCombat.shouldAttemptCritJump(true, false, false, true, 0, 2, 2.4, 0.2, 0.85));
    }

    // =========================================================================
    // 3. CompanionRangedCombat Ballistics, Friendly-Fire & TaczCompanionBridge
    // =========================================================================

    @Test
    void rangedCombatBallisticAimFriendlyFireAndNoTaczReflectionSafety() {
        // Stationary target 20 blocks along +Z at same Y -> arrow with gravity=0.05 must aim UP (pitch < 0).
        BallisticAim bowAim = CompanionRangedCombat.computeBallisticAim(
                0.0, 65.62, 0.0,
                0.0, 65.62, 20.0,
                0.0, 0.0, 0.0,
                CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                CompanionRangedCombat.ARROW_GRAVITY
        );
        Assertions.assertTrue(bowAim.valid());
        Assertions.assertTrue(Float.isFinite(bowAim.yawDeg()) && Float.isFinite(bowAim.pitchDeg()));
        Assertions.assertEquals(0.0F, bowAim.yawDeg(), 0.2F, "Target along +Z should have yaw ≈ 0°");
        Assertions.assertTrue(bowAim.pitchDeg() < -1.5F,
                "Gravity-compensated bow aim at 20m must pitch UP (< -1.5°), got " + bowAim.pitchDeg());

        // Verify discrete Minecraft projectile simulation lands accurately on target!
        Vec3 dir = bowAim.directionVector();
        double px = 0.0, py = 65.62, pz = 0.0;
        double vx = dir.x * CompanionRangedCombat.BOW_PROJECTILE_SPEED;
        double vy = dir.y * CompanionRangedCombat.BOW_PROJECTILE_SPEED;
        double vz = dir.z * CompanionRangedCombat.BOW_PROJECTILE_SPEED;
        double closestDist = Double.MAX_VALUE;
        for (int tick = 0; tick < 30; tick++) {
            px += vx;
            py += vy;
            pz += vz;
            vx *= 0.99;
            vy = vy * 0.99 - CompanionRangedCombat.ARROW_GRAVITY;
            vz *= 0.99;
            double d = Math.sqrt(px * px + (py - 65.62) * (py - 65.62) + (pz - 20.0) * (pz - 20.0));
            closestDist = Math.min(closestDist, d);
        }
        Assertions.assertTrue(closestDist < 0.75,
                "Discrete MC arrow trajectory should pass close to 20m target, min miss=" + closestDist);

        // Zero-gravity shot aims straight ahead (pitch ≈ 0°).
        BallisticAim zeroGrav = CompanionRangedCombat.computeBallisticAim(
                0.0, 65.0, 0.0, 0.0, 65.0, 20.0, 0.0, 0.0, 0.0, 3.0, 0.0);
        Assertions.assertTrue(zeroGrav.valid());
        Assertions.assertEquals(0.0F, zeroGrav.pitchDeg(), 0.1F);

        // High-velocity firearm requires strictly less elevation compensation than a bow at 25m.
        BallisticAim rifleAim = CompanionRangedCombat.computeBallisticAim(
                0.0, 65.0, 0.0, 0.0, 65.0, 25.0, 0.0, 0.0, 0.0,
                TaczCompanionBridge.DEFAULT_BULLET_SPEED_BLOCKS_PER_TICK,
                TaczCompanionBridge.DEFAULT_BULLET_GRAVITY_PER_TICK_SQ);
        BallisticAim bowAim25 = CompanionRangedCombat.computeBallisticAim(
                0.0, 65.0, 0.0, 0.0, 65.0, 25.0, 0.0, 0.0, 0.0,
                CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                CompanionRangedCombat.ARROW_GRAVITY);
        Assertions.assertTrue(rifleAim.valid() && bowAim25.valid());
        Assertions.assertTrue(Math.abs(rifleAim.pitchDeg()) < Math.abs(bowAim25.pitchDeg()),
                "High-velocity firearm should require less drop pitch than bow");

        // Moving target lead: target strafing toward +X -> predictedX > targetX and yaw turns toward +X (yaw < 0).
        BallisticAim leadAim = CompanionRangedCombat.computeBallisticAim(
                0.0, 65.0, 0.0,
                0.0, 65.0, 18.0,
                0.25, 0.0, 0.0,
                CompanionRangedCombat.BOW_PROJECTILE_SPEED,
                CompanionRangedCombat.ARROW_GRAVITY);
        Assertions.assertTrue(leadAim.valid());
        Assertions.assertTrue(leadAim.predictedX() > 1.0, "Must lead +X moving target: " + leadAim.predictedX());
        Assertions.assertTrue(leadAim.yawDeg() < -2.0F, "Yaw must turn toward +X (< 0°), got " + leadAim.yawDeg());

        // Non-finite / zero-distance edge inputs return invalid cleanly (never NaN).
        Assertions.assertFalse(CompanionRangedCombat.computeBallisticAim(
                Double.NaN, 0, 0, 10, 0, 0, 0, 0, 0, 3.0, 0.05).valid());
        Assertions.assertFalse(CompanionRangedCombat.computeBallisticAim(
                5, 64, 5, 5, 64, 5, 0, 0, 0, 3.0, 0.05).valid());

        // Friendly-fire safety corridor (Kaira666 directly in line vs safely off to side or behind).
        Assertions.assertTrue(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 16.0,
                0.0, 64.0, 8.0, 0.3, 1.8),
                "Owner standing directly on firing line MUST block shot");
        Assertions.assertTrue(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 16.0,
                0.65, 64.0, 8.0, 0.3, 1.8),
                "Owner within friendly-fire safety margin MUST block shot");
        Assertions.assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 16.0,
                3.5, 64.0, 8.0, 0.3, 1.8),
                "Owner 3.5 blocks off-axis should NOT block shot");
        Assertions.assertFalse(CompanionRangedCombat.isFriendlyInLineOfFire(
                0.0, 65.6, 0.0, 0.0, 65.6, 16.0,
                0.0, 64.0, -4.0, 0.3, 1.8),
                "Owner standing behind shooter should NOT block forward shot");

        // Auto combat mode selector (ranged >= 5.5m, melee < 4.5m, hysteresis, passive, blocked LOS).
        Assertions.assertEquals(CombatDecision.RANGED,
                CompanionRangedCombat.decideCombatMode("auto", 10.0, true, true, false));
        Assertions.assertEquals(CombatDecision.MELEE,
                CompanionRangedCombat.decideCombatMode("auto", 3.5, true, true, true));
        Assertions.assertEquals(CombatDecision.MELEE,
                CompanionRangedCombat.decideCombatMode("auto", 12.0, false, true, false));
        Assertions.assertEquals(CombatDecision.RANGED,
                CompanionRangedCombat.decideCombatMode("auto", 5.0, true, true, true),
                "Hysteresis keeps ranged active between 4.5 and 5.5 blocks");
        Assertions.assertEquals(CombatDecision.HOLD_FIRE,
                CompanionRangedCombat.decideCombatMode("ranged", 10.0, true, false, false));
        Assertions.assertEquals(CombatDecision.NONE,
                CompanionRangedCombat.decideCombatMode("passive", 10.0, true, true, false));

        // TaczCompanionBridge graceful no-TaCZ reflection safety (0 NoClassDefFoundError!).
        Assertions.assertDoesNotThrow(() -> {
            Assertions.assertFalse(TaczCompanionBridge.isTaczLoaded(),
                    "TaCZ is not on unit-test classpath; isTaczLoaded must cleanly return false");
            Assertions.assertFalse(TaczCompanionBridge.isTaczGun(null));
            Assertions.assertFalse(TaczCompanionBridge.inspectGun(null, null).valid());
            Assertions.assertEquals(-1, TaczCompanionBridge.findBestTaczGunSlot(null));
            TaczCompanionBridge.FireOutcome outcome =
                    TaczCompanionBridge.aimReloadAndFire(null, null, 0.0F, 0.0F, true);
            Assertions.assertFalse(outcome.fired());
            Assertions.assertTrue(outcome.outOfAmmoOrUnavailable());
        });

        Assertions.assertTrue(TaczCompanionBridge.isTaczGunId("tacz:modern_kinetic_gun"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:ammo"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:ammo_box"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("tacz:gun_smith_table"));
        Assertions.assertFalse(TaczCompanionBridge.isTaczGunId("minecraft:diamond_sword"));

        Assertions.assertEquals("combat_pistol_ads", TaczCompanionBridge.adsAnimationFor("pistol"));
        Assertions.assertEquals("combat_pistol_recoil", TaczCompanionBridge.recoilAnimationFor("tacz:glock_17"));
        Assertions.assertEquals("combat_rifle_ads", TaczCompanionBridge.adsAnimationFor("rifle"));
        Assertions.assertEquals("combat_rifle_recoil", TaczCompanionBridge.recoilAnimationFor("tacz:ak47"));
        Assertions.assertEquals("combat_gun_reload", TaczCompanionBridge.reloadAnimation());

        double loadedRifle = TaczCompanionBridge.scoreTaczGunCandidate(true, true, false, 30, 60, "rifle");
        double emptyWithReserve = TaczCompanionBridge.scoreTaczGunCandidate(false, true, false, 0, 60, "rifle");
        double overheated = TaczCompanionBridge.scoreTaczGunCandidate(true, true, true, 30, 60, "rifle");
        Assertions.assertTrue(loadedRifle > emptyWithReserve && emptyWithReserve > 0.0);
        Assertions.assertEquals(0.0, overheated, 1e-6);
    }

    // =========================================================================
    // 4. CompanionSchematicStudio: JSON Round-Trip, BOM, Ordering & Oriented Blocks
    // =========================================================================

    @Test
    void schematicStudioJsonRoundTripBomOutsideInOrderingAndOrientedParsing(@TempDir Path tempDir) throws Exception {
        // Build a 5x3x5 test cabin containing solid foundation, perimeter walls, interior floor,
        // oriented stairs (with waterlogged=true to test forced waterlogged=false), double slab,
        // paired 2-block door, paired 2-block bed, and wall torch.
        List<CapturedBlock> captured = new ArrayList<>();
        for (int x = 0; x < 5; x++) {
            for (int z = 0; z < 5; z++) {
                captured.add(new CapturedBlock(x, 0, z, "minecraft:cobblestone", Map.of()));
            }
        }
        // Perimeter walls at y=1 (leave (2,1,4) for doorway).
        for (int x = 0; x < 5; x++) {
            for (int z = 0; z < 5; z++) {
                boolean edge = (x == 0 || x == 4 || z == 0 || z == 4);
                if (edge && !(x == 2 && z == 4)) {
                    captured.add(new CapturedBlock(x, 1, z, "minecraft:oak_planks", Map.of()));
                }
            }
        }
        // Oriented door (lower at y=1, upper at y=2) -> must count as 1 oak_door in survival BOM!
        captured.add(new CapturedBlock(2, 1, 4, "minecraft:oak_door",
                Map.of("facing", "south", "half", "lower", "hinge", "right", "open", "false")));
        captured.add(new CapturedBlock(2, 2, 4, "minecraft:oak_door",
                Map.of("facing", "south", "half", "upper", "hinge", "right", "open", "false")));
        // Oriented bed (foot at (1,1,2), head at (1,1,1) facing=north) -> must count as 1 red_bed in BOM!
        captured.add(new CapturedBlock(1, 1, 2, "minecraft:red_bed",
                Map.of("facing", "north", "part", "foot")));
        captured.add(new CapturedBlock(1, 1, 1, "minecraft:red_bed",
                Map.of("facing", "north", "part", "head")));
        // Oriented stairs with waterlogged=true -> waterlogged MUST be forced to false!
        captured.add(new CapturedBlock(0, 2, 0, "minecraft:oak_stairs",
                Map.of("facing", "east", "half", "top", "waterlogged", "true")));
        // Double slab -> counts as 2 oak_slabs in BOM!
        captured.add(new CapturedBlock(2, 1, 2, "minecraft:oak_slab",
                Map.of("type", "double")));
        // Wall torch -> maps to minecraft:torch in BOM and attachment pass 2!
        captured.add(new CapturedBlock(1, 2, 0, "minecraft:wall_torch",
                Map.of("facing", "south")));

        JsonObject saved = CompanionSchematicStudio.writeCapturedSchematic(
                "Kaira Cozy Hut!", 5, 3, 5, captured, tempDir, null);
        Assertions.assertTrue(saved.get("ok").getAsBoolean(), "writeCapturedSchematic must succeed: " + saved);
        String safeName = saved.get("name").getAsString();
        Path savedFile = Path.of(saved.get("path").getAsString());
        Assertions.assertTrue(Files.isRegularFile(savedFile), "Saved JSON schematic must exist on disk");
        Assertions.assertEquals(5, saved.get("width").getAsInt());
        Assertions.assertEquals(3, saved.get("height").getAsInt());
        Assertions.assertEquals(5, saved.get("length").getAsInt());
        Assertions.assertEquals(captured.size(), saved.get("blockCount").getAsInt());

        // Verify survival-accurate BOM returned on save.
        JsonObject mats = saved.getAsJsonObject("materials");
        Assertions.assertEquals(25, mats.get("minecraft:cobblestone").getAsInt());
        Assertions.assertEquals(15, mats.get("minecraft:oak_planks").getAsInt());
        Assertions.assertEquals(1, mats.get("minecraft:oak_door").getAsInt(), "2-block door = 1 item");
        Assertions.assertEquals(1, mats.get("minecraft:red_bed").getAsInt(), "2-block bed = 1 item");
        Assertions.assertEquals(1, mats.get("minecraft:oak_stairs").getAsInt());
        Assertions.assertEquals(2, mats.get("minecraft:oak_slab").getAsInt(), "Double slab = 2 items");
        Assertions.assertEquals(1, mats.get("minecraft:torch").getAsInt(), "Wall torch = torch item");

        // JSON schematic round-trip via loadSchematic + listSchematics.
        SchematicSpec reloaded = CompanionSchematicStudio.loadSchematic(savedFile);
        Assertions.assertEquals(safeName, reloaded.name());
        Assertions.assertEquals(5, reloaded.sizeX());
        Assertions.assertEquals(3, reloaded.sizeY());
        Assertions.assertEquals(5, reloaded.sizeZ());
        Assertions.assertEquals(captured.size(), reloaded.blocks().size());
        Assertions.assertTrue(reloaded.palette().stream().noneMatch(p -> p.contains("waterlogged=true")),
                "waterlogged=true must be normalized to false on capture");
        Assertions.assertTrue(reloaded.palette().stream()
                .anyMatch(p -> p.startsWith("minecraft:oak_stairs[") && p.contains("facing=east") && p.contains("half=top")));

        JsonObject listed = CompanionSchematicStudio.listSchematics(tempDir);
        Assertions.assertTrue(listed.get("ok").getAsBoolean());
        Assertions.assertEquals(1, listed.get("count").getAsInt());
        JsonObject listItem = listed.getAsJsonArray("schematics").get(0).getAsJsonObject();
        Assertions.assertEquals(safeName, listItem.get("name").getAsString());
        Assertions.assertEquals(captured.size(), listItem.get("blockCount").getAsInt());

        // Strict bottom-up, outside-in, structural->attachment ordering.
        List<BlockEntry> ordered = CompanionSchematicStudio.orderBuildLayersOutsideIn(reloaded);
        Assertions.assertEquals(captured.size(), ordered.size());
        int prevY = Integer.MIN_VALUE;
        int prevDepth = Integer.MIN_VALUE;
        int prevPass = Integer.MIN_VALUE;
        for (BlockEntry entry : ordered) {
            String state = reloaded.palette().get(entry.paletteIndex());
            int depth = CompanionSchematicStudio.computePerimeterDepth(entry.x(), entry.z(), 5, 5);
            int pass = CompanionSchematicStudio.computeAttachmentPass(state);
            Assertions.assertTrue(entry.y() >= prevY, "Must be strictly bottom-up (y ascending)");
            if (entry.y() > prevY) {
                prevY = entry.y();
                prevDepth = depth;
                prevPass = pass;
            } else {
                Assertions.assertTrue(depth >= prevDepth,
                        "Within layer y=" + entry.y() + ", must be strictly outside-in (depth ascending)");
                if (depth > prevDepth) {
                    prevDepth = depth;
                    prevPass = pass;
                } else {
                    Assertions.assertTrue(pass >= prevPass,
                            "Within (y, depth), structural blocks must precede doors/torches");
                    prevPass = pass;
                }
            }
        }

        // Oriented stairs, slabs (half->type), doors, beds, wall torch promotion & palette override preservation.
        OrientedBlockSpec stairSpec = CompanionSchematicStudio.parseOrientedBlock(
                "minecraft:oak_stairs[facing=west,half=top,waterlogged=true]", null);
        Assertions.assertEquals(BlockPlacementKind.STAIR, stairSpec.kind());
        Assertions.assertEquals("west", stairSpec.properties().get("facing"));
        Assertions.assertEquals("top", stairSpec.properties().get("half"));
        Assertions.assertEquals("false", stairSpec.properties().get("waterlogged"));

        OrientedBlockSpec slabSpec = CompanionSchematicStudio.parseOrientedBlock(
                "minecraft:spruce_slab", Map.of("half", "top"));
        Assertions.assertEquals(BlockPlacementKind.SLAB, slabSpec.kind());
        Assertions.assertEquals("top", slabSpec.properties().get("type"));
        Assertions.assertEquals(1, slabSpec.itemCost());

        OrientedBlockSpec doorSpec = CompanionSchematicStudio.parseOrientedBlock(
                "minecraft:spruce_door[facing=east,hinge=right]", null);
        Assertions.assertEquals(BlockPlacementKind.DOOR, doorSpec.kind());
        Assertions.assertEquals("lower", doorSpec.properties().get("half"));
        Assertions.assertArrayEquals(new int[]{0, 1, 0}, CompanionSchematicStudio.computeDoorUpperOffset());

        OrientedBlockSpec bedSpec = CompanionSchematicStudio.parseOrientedBlock(
                "minecraft:purple_bed[facing=south]", null);
        Assertions.assertEquals(BlockPlacementKind.BED, bedSpec.kind());
        Assertions.assertEquals("foot", bedSpec.properties().get("part"));
        Assertions.assertArrayEquals(new int[]{0, 0, 1}, CompanionSchematicStudio.computeBedHeadOffset("south"));
        Assertions.assertArrayEquals(new int[]{0, 0, -1}, CompanionSchematicStudio.computeBedFootOffset("south"));

        OrientedBlockSpec promotedTorch = CompanionSchematicStudio.parseOrientedBlock(
                "minecraft:torch", Map.of("facing", "east"));
        Assertions.assertEquals("minecraft:wall_torch", promotedTorch.blockId());
        Assertions.assertEquals("minecraft:torch", promotedTorch.itemId());

        // Palette override preserves blockstate properties!
        SchematicSpec substituted = CompanionSchematicStudio.applyPaletteOverrides(
                reloaded, Map.of("minecraft:oak_stairs", "minecraft:spruce_stairs"));
        Assertions.assertTrue(substituted.palette().stream()
                .anyMatch(p -> p.startsWith("minecraft:spruce_stairs[") && p.contains("facing=east") && p.contains("half=top")));

        // Capture clamping caps dimensions safely at MAX_CAPTURE_DIM (32).
        int[] clamped = CompanionSchematicStudio.clampCaptureBounds(0, 64, 0, 80, 120, 90);
        Assertions.assertEquals(CompanionSchematicStudio.MAX_CAPTURE_DIM, clamped[3] - clamped[0] + 1);
        Assertions.assertEquals(CompanionSchematicStudio.MAX_CAPTURE_DIM, clamped[4] - clamped[1] + 1);
        Assertions.assertEquals(CompanionSchematicStudio.MAX_CAPTURE_DIM, clamped[5] - clamped[2] + 1);
    }

    // =========================================================================
    // 5. CompanionAnimationController: Bilingual IT/EN, Proximity Alignment & Expiry
    // =========================================================================

    @Test
    void animationControllerBilingualAliasesProximityAlignmentTimedExpiryAndMicroLife() {
        Assertions.assertTrue(CompanionAnimationController.catalogSize() >= 180,
                "Expected >= 180 mirrored FBXCraft v4 animations, got " + CompanionAnimationController.catalogSize());

        // Bilingual IT/EN alias resolution: abbraccio -> hug_*, carezza -> caress_*, danza -> dance_*.
        AnimationEntry hugIt = CompanionAnimationController.resolveAnimation("abbraccio").orElseThrow();
        Assertions.assertTrue(hugIt.id().startsWith("hug_"), "abbraccio must resolve to hug_*, got " + hugIt.id());
        AnimationEntry hugTightIt = CompanionAnimationController.resolveAnimation("abbracciami forte").orElseThrow();
        Assertions.assertTrue(hugTightIt.id().startsWith("hug_"));

        AnimationEntry caressIt = CompanionAnimationController.resolveAnimation("carezza").orElseThrow();
        Assertions.assertTrue(caressIt.id().startsWith("caress_"), "carezza must resolve to caress_*, got " + caressIt.id());
        AnimationEntry caressHairIt = CompanionAnimationController.resolveAnimation("accarezzami i capelli").orElseThrow();
        Assertions.assertEquals("caress_hair", caressHairIt.id());

        AnimationEntry danceIt = CompanionAnimationController.resolveAnimation("danza").orElseThrow();
        Assertions.assertTrue(danceIt.id().startsWith("dance_"), "danza must resolve to dance_*, got " + danceIt.id());
        AnimationEntry danceEn = CompanionAnimationController.resolveAnimation("dance").orElseThrow();
        Assertions.assertTrue(danceEn.id().startsWith("dance_"));

        // Non-repeating random dance variety across all 60 dance clips.
        UUID cid = UUID.randomUUID();
        String prevDance = "";
        for (int i = 0; i < 8; i++) {
            AnimationEntry picked = CompanionAnimationController.pickDance(cid, "danza");
            Assertions.assertTrue(picked.isDance());
            Assertions.assertNotEquals(prevDance, picked.id(), "pickDance should not repeat consecutively");
            prevDance = picked.id();
        }

        // JSON catalog listing supports category & bilingual query filters.
        JsonObject danceList = CompanionAnimationController.listAnimationsJson("dance", null);
        Assertions.assertTrue(danceList.get("ok").getAsBoolean());
        Assertions.assertEquals(60, danceList.get("count").getAsInt());
        JsonObject hugSearch = CompanionAnimationController.listAnimationsJson(null, "abbraccio");
        Assertions.assertTrue(hugSearch.get("count").getAsInt() >= 1);

        // Proximity alignment math: hug at 0.72m, caress at 0.95m, facing target cleanly.
        ProximityAlignment hugAlign = CompanionAnimationController.computeHugAlignment(
                10.0, 64.0, 20.0, 0.0F, 1.62, 1.62, false);
        double hugDist = Math.hypot(hugAlign.standX() - 10.0, hugAlign.standZ() - 20.0);
        Assertions.assertEquals(CompanionAnimationController.HUG_DISTANCE_BLOCKS, hugDist, 1e-4);
        Assertions.assertEquals(10.0, hugAlign.standX(), 1e-4);
        Assertions.assertEquals(20.72, hugAlign.standZ(), 1e-4);
        Assertions.assertEquals(180.0F, Math.abs(hugAlign.bodyYawDeg()), 0.5F,
                "Standing in front of +Z-facing target must face -Z (±180°)");
        Assertions.assertTrue(Float.isFinite(hugAlign.headPitchDeg()));

        ProximityAlignment hugBehind = CompanionAnimationController.computeHugAlignment(
                10.0, 64.0, 20.0, 0.0F, 1.62, 1.62, true);
        Assertions.assertEquals(19.28, hugBehind.standZ(), 1e-4);
        Assertions.assertEquals(0.0F, hugBehind.bodyYawDeg(), 0.5F);

        ProximityAlignment caressAlign = CompanionAnimationController.computeCaressAlignment(
                10.0, 64.0, 20.0, -90.0F, 1.62, 1.62);
        double caressDist = Math.hypot(caressAlign.standX() - 10.0, caressAlign.standZ() - 20.0);
        Assertions.assertEquals(CompanionAnimationController.CARESS_DISTANCE_BLOCKS, caressDist, 1e-4);
        Assertions.assertEquals(10.95, caressAlign.standX(), 1e-4);
        Assertions.assertEquals(90.0F, caressAlign.bodyYawDeg(), 0.5F);

        // Smooth shortest-arc yaw stepping across ±180° seam.
        float stepped = CompanionAnimationController.stepAngleToward(175.0F, -175.0F, 6.0F);
        Assertions.assertEquals(-179.0F, stepped, 1e-3F);

        // Timed animation expiry returns smoothly to animId="auto" with blendSec=0.30!
        AnimationState timedHug = new AnimationState(
                "hug_warm", 1.0F, 0.35F, true, "FULL_BODY", 4.0F, 100L, "Blush", cid.toString(), 5.0F, -2.0F);
        String json = CompanionAnimationController.serializeAnimationState(timedHug);
        AnimationState parsed = CompanionAnimationController.parseAnimationState(json);
        Assertions.assertEquals("hug_warm", parsed.animId());
        Assertions.assertEquals(4.0F, parsed.durationSec(), 1e-3F);
        Assertions.assertEquals(100L, parsed.startedAtTick());
        Assertions.assertEquals("Blush", parsed.expressionHint());

        Assertions.assertFalse(CompanionAnimationController.isExpiredAtTick(timedHug, 179L));
        Assertions.assertTrue(CompanionAnimationController.isExpiredAtTick(timedHug, 180L));
        AnimationState beforeExpiry = CompanionAnimationController.evaluateTransitionAtTick(timedHug, 179L);
        Assertions.assertEquals("hug_warm", beforeExpiry.animId());
        AnimationState afterExpiry = CompanionAnimationController.evaluateTransitionAtTick(timedHug, 180L);
        Assertions.assertEquals("auto", afterExpiry.animId());
        Assertions.assertFalse(afterExpiry.isActive());
        Assertions.assertEquals(0.30F, afterExpiry.blendSec(), 1e-4F);

        // Stateful runtime tick expiry clears manual lock back to auto.
        CompanionAnimationController.recordRuntimeStateForTest(cid, timedHug, true);
        Assertions.assertTrue(CompanionAnimationController.hasActiveManualAnimation(cid));
        Assertions.assertFalse(CompanionAnimationController.tickRuntimeState(cid, 179L, 50_000L));
        Assertions.assertTrue(CompanionAnimationController.tickRuntimeState(cid, 180L, 54_000L));
        Assertions.assertFalse(CompanionAnimationController.hasActiveManualAnimation(cid));
        Assertions.assertEquals("auto", CompanionAnimationController.getActiveState(cid).animId());

        // Autonomous micro-life triggers respect active tasks & manual animations.
        UUID mlId = UUID.randomUUID();
        Optional<MicroLifeTrigger> blockedByTask = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(mlId, true, true, false, false, false, true, false, false, true, true, true, false, 200f, 200f),
                100_000L);
        Assertions.assertTrue(blockedByTask.isEmpty(), "Micro-life MUST NEVER override active tasks");

        Optional<MicroLifeTrigger> blockedByManual = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(mlId, true, false, true, true, false, true, false, false, true, true, true, false, 200f, 200f),
                100_000L);
        Assertions.assertTrue(blockedByManual.isEmpty(), "Micro-life MUST NEVER override manual animations");

        Optional<MicroLifeTrigger> rainShiver = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(mlId, true, false, false, false, false, false, false, false, true, true, true, false, 200f, 200f),
                100_000L);
        Assertions.assertTrue(rainShiver.isPresent());
        Assertions.assertEquals("surv_shiver_cold", rainShiver.get().animId());

        Optional<MicroLifeTrigger> victory = CompanionAnimationController.evaluateMicroLife(
                new MicroLifeSnapshot(mlId, true, false, false, false, false, true, false, false, false, false, true, false, 200f, 200f),
                100_000L);
        Assertions.assertTrue(victory.isPresent());
        Assertions.assertEquals("combat_victory_salute", victory.get().animId());
    }

    // =========================================================================
    // 6. FbxCompanionBridge v4 Optional MethodHandle Null-Safety & Bytecode Audit
    // =========================================================================

    @Test
    void fbxBridgeV4OptionalMethodHandleNullSafetyAndFullV4Binding() {
        UUID entityId = UUID.randomUUID();

        // A. Absent fbxskins -> 100% null-safe fallback, zero exceptions.
        FbxCompanionBridge.setApiClassNameForTest("dev.fbxskins.client.FbxEntityApi");
        Assertions.assertFalse(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityAnimations());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityLookTarget());
        Assertions.assertFalse(FbxCompanionBridge.setEntityAnimation(entityId, "hug_warm", 1.0F, 0.35F, true, "FULL_BODY"));
        Assertions.assertFalse(FbxCompanionBridge.clearEntityAnimation(entityId, "FULL_BODY", 0.30F));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ANIMATIONS_CATALOG_JSON, FbxCompanionBridge.listAnimationsJson());
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ENTITY_ANIMATION_STATE_JSON,
                FbxCompanionBridge.getEntityAnimationStateJson(entityId));
        Assertions.assertFalse(FbxCompanionBridge.setEntityLookTarget(entityId, 15.0F, -5.0F));

        // B. Legacy v1-only fbxskins (missing v4 methods) -> graceful degradation!
        FbxCompanionBridge.resetForTest();
        FbxCompanionBridge.setApiClassNameForTest(LegacyV1OnlyFbxApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityAnimations());
        Assertions.assertFalse(FbxCompanionBridge.supportsEntityLookTarget());
        Assertions.assertFalse(FbxCompanionBridge.setEntityAnimation(entityId, "dance_pop_bounce", 1.0F, 0.30F, true, "FULL_BODY"));
        Assertions.assertFalse(FbxCompanionBridge.clearEntityAnimation(entityId, null, 0.30F));
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ANIMATIONS_CATALOG_JSON, FbxCompanionBridge.listAnimationsJson());
        Assertions.assertEquals(FbxCompanionBridge.DEFAULT_ENTITY_ANIMATION_STATE_JSON,
                FbxCompanionBridge.getEntityAnimationStateJson(entityId));
        Assertions.assertFalse(FbxCompanionBridge.setEntityLookTarget(entityId, 10.0F, 0.0F));

        // C. Full v4 stub -> MethodHandles bind cleanly, dedup, layer switch, clamp & clear!
        FbxCompanionBridge.resetForTest();
        FbxCompanionBridge.setApiClassNameForTest(FakeV4FbxApi.class.getName());
        Assertions.assertTrue(FbxCompanionBridge.isAvailable());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityAnimations());
        Assertions.assertTrue(FbxCompanionBridge.supportsEntityLookTarget());

        JsonObject catalog = JsonParser.parseString(FbxCompanionBridge.listAnimationsJson()).getAsJsonObject();
        Assertions.assertEquals(192, catalog.get("count").getAsInt());

        AnimationRenderParams hugParams = FbxCompanionBridge.parseAnimationJson(
                "{\"animId\":\"hug_warm\",\"speed\":1.0,\"blendSec\":0.35,\"loop\":true,\"layer\":\"FULL_BODY\",\"startedAtTick\":50}");
        Assertions.assertTrue(hugParams.hasActiveAnimation());
        Assertions.assertEquals("hug_warm", hugParams.animId());
        Assertions.assertEquals(0.35F, hugParams.blendSec(), 1e-4F);

        Assertions.assertTrue(FbxCompanionBridge.syncEntityAnimationState(entityId, hugParams));
        int callsAfterFirst = FakeV4FbxApi.setAnimCalls;
        // Identical per-frame sync must deduplicate without re-invoking MethodHandle.
        Assertions.assertTrue(FbxCompanionBridge.syncEntityAnimationState(entityId, hugParams));
        Assertions.assertEquals(callsAfterFirst, FakeV4FbxApi.setAnimCalls, "Per-frame sync must dedup unchanged state");

        // Switching FULL_BODY -> UPPER_BODY auto-clears previous layer cleanly.
        AnimationRenderParams upperParams = FbxCompanionBridge.parseAnimationJson(
                "{\"anim_id\":\"combat_sword_slash_1\",\"blend_sec\":0.15,\"layer\":\"UPPER_BODY\",\"started_at_tick\":60}");
        Assertions.assertTrue(FbxCompanionBridge.syncEntityAnimationState(entityId, upperParams));
        Assertions.assertTrue(FakeV4FbxApi.clearAnimCalls >= 1, "Layer switch must clear prior layer");

        // Returning to "auto" or empty clears playback smoothly.
        AnimationRenderParams autoParams = FbxCompanionBridge.parseAnimationJson(
                "{\"animId\":\"auto\",\"blendSec\":0.30,\"startedAtTick\":90}");
        Assertions.assertTrue(autoParams.isClearToken());
        Assertions.assertTrue(FbxCompanionBridge.syncEntityAnimationState(entityId, autoParams));
        JsonObject clearedState = JsonParser.parseString(
                FbxCompanionBridge.getEntityAnimationStateJson(entityId)).getAsJsonObject();
        Assertions.assertFalse(clearedState.get("active").getAsBoolean());

        // Look-target clamping & non-finite rejection.
        Assertions.assertTrue(FbxCompanionBridge.setEntityLookTarget(entityId, 140.0F, -80.0F));
        float[] sentLook = FakeV4FbxApi.LOOK_TARGETS.get(entityId);
        Assertions.assertNotNull(sentLook);
        Assertions.assertEquals(FbxCompanionBridge.MAX_LOOK_YAW_DEG, sentLook[0], 1e-4F);
        Assertions.assertEquals(-FbxCompanionBridge.MAX_LOOK_PITCH_DEG, sentLook[1], 1e-4F);
        Assertions.assertFalse(FbxCompanionBridge.setEntityLookTarget(entityId, Float.NaN, 0.0F));
        Assertions.assertFalse(FbxCompanionBridge.setEntityLookTarget(null, 10.0F, 0.0F));

        // Relative gaze math & smooth decay without snapping.
        LookTargetAngles gaze = FbxCompanionBridge.computeRelativeLookAngles(
                0.0, 65.62, 0.0, 0.0F, 1.0, 65.62, 3.0, 12.0);
        Assertions.assertTrue(gaze.active());
        Assertions.assertTrue(Math.abs(gaze.relYawDeg()) <= FbxCompanionBridge.MAX_LOOK_YAW_DEG);
        Assertions.assertTrue(Math.abs(gaze.relPitchDeg()) <= FbxCompanionBridge.MAX_LOOK_PITCH_DEG);
        LookTargetAngles smoothed = FbxCompanionBridge.updateEntitySmoothLookTarget(
                entityId, gaze.active(), gaze.relYawDeg(), gaze.relPitchDeg(), 1.0F);
        Assertions.assertTrue(smoothed.active());
        LookTargetAngles decayed = smoothed;
        for (int step = 1; step <= 20; step++) {
            decayed = FbxCompanionBridge.updateEntitySmoothLookTarget(
                    entityId, false, 0.0F, 0.0F, 1.0F + step * 2.0F);
        }
        Assertions.assertFalse(decayed.active(), "Smooth look target must decay to INACTIVE when released");

        // Malformed / blank JSON parses safely to EMPTY.
        Assertions.assertEquals(AnimationRenderParams.EMPTY, FbxCompanionBridge.parseAnimationJson(null));
        Assertions.assertEquals(AnimationRenderParams.EMPTY, FbxCompanionBridge.parseAnimationJson("{broken"));
    }

    @Test
    void zeroFbxSkinsTaczOrServerClientBytecodeLeaksAcrossWave2Classes() throws Exception {
        Class<?>[] clientClasses = {
                FbxCompanionBridge.class,
                OalgoCompanionRenderer.class,
                CompanionRenderState.class,
                SchematicBuilderTask.class
        };
        for (Class<?> cls : clientClasses) {
            String raw = readClassBytesAsLatin1(cls);
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "Hard bytecode ref 'dev/fbxskins' leaked into " + cls.getName());
            Assertions.assertFalse(raw.contains("com/tacz"),
                    "Hard bytecode ref 'com/tacz' leaked into " + cls.getName());
            if (cls != FbxCompanionBridge.class) {
                Assertions.assertFalse(raw.contains("dev.fbxskins"),
                        "String ref 'dev.fbxskins' must be isolated to FbxCompanionBridge, found in " + cls.getName());
            }
        }

        Class<?>[] serverClasses = {
                OalgoCompanionEntity.class,
                CompanionPayloads.class,
                CompanionNetworking.class,
                CompanionMeleeCombat.class,
                CompanionRangedCombat.class,
                TaczCompanionBridge.class,
                CompanionSchematicStudio.class,
                CompanionAnimationController.class,
                CompanionAutoEmoteController.class,
                CompanionActionExecutor.class,
                CompanionGoals.class,
                CompanionRpcHandler.class,
                CommandRegistry.class
        };
        for (Class<?> cls : serverClasses) {
            String raw = readClassBytesAsLatin1(cls);
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "Hard bytecode ref 'dev/fbxskins' leaked into server class " + cls.getName());
            Assertions.assertFalse(raw.contains("com/tacz"),
                    "Hard bytecode ref 'com/tacz' leaked into server class " + cls.getName());
            Assertions.assertFalse(raw.contains("net/minecraft/client"),
                    "Client bytecode ref 'net/minecraft/client' leaked into server class " + cls.getName());
        }
    }

    // =========================================================================
    // 7. All 9 New Wave 2 RPCs: Registration, Classification & OP-Only Gate
    // =========================================================================

    @Test
    void allNineWave2RpcsRegisteredClassifiedDescribedAndOpOnlyGated() {
        Assertions.assertEquals(85, CompanionRpcHandler.ALL_METHODS.size(),
                "Expected 85 total companion/debug RPCs (74 Wave 2 + 8 JEI/storage/crafting/smelting/vision + 2 POV gaze/stream + 1 companion.recover RPC)");

        Set<String> readOnlyNew = Set.of(
                "companion.list_schematics",
                "companion.list_animations"
        );
        Set<String> mutatingNew = Set.of(
                "companion.shoot",
                "companion.combat_style",
                "companion.create_schematic",
                "companion.play_animation",
                "companion.hug",
                "companion.caress",
                "companion.dance"
        );
        List<String> allNine = new ArrayList<>();
        allNine.addAll(readOnlyNew);
        allNine.addAll(mutatingNew);
        Assertions.assertEquals(9, allNine.size());

        CommandRegistry registry = new CommandRegistry(MindContext.get());
        UUID owner = UUID.randomUUID();
        UUID stranger = UUID.randomUUID();

        for (String method : allNine) {
            Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains(method),
                    "Missing Wave 2 RPC in ALL_METHODS: " + method);
            Assertions.assertTrue(registry.getDescriptor(method).isPresent(),
                    "Missing CommandRegistry descriptor for Wave 2 RPC: " + method);
            Assertions.assertFalse(CompanionRpcHandler.requiresOp(method),
                    "Companion RPCs use server-wide opOnlyMode rather than static debug-only OP_ONLY_ACTIONS: " + method);

            boolean expectedMutating = mutatingNew.contains(method);
            Assertions.assertEquals(expectedMutating, CompanionRpcHandler.isMutating(method),
                    "Incorrect read-only vs mutating classification for " + method);

            // Strict OP-only server gate (opOnlyMode=true): non-OP (even owner!) MUST be denied OP_REQUIRED.
            PermissionDecision nonOpOwnerDenied = CompanionRpcHandler.checkPermission(
                    false, false, owner, owner, false, expectedMutating, true);
            Assertions.assertFalse(nonOpOwnerDenied.allowed(),
                    "Non-OP must be denied when opOnlyMode=true on " + method);
            Assertions.assertEquals("OP_REQUIRED", nonOpOwnerDenied.code());

            PermissionDecision nonOpStrangerDenied = CompanionRpcHandler.checkPermission(
                    false, false, stranger, owner, false, expectedMutating, true);
            Assertions.assertFalse(nonOpStrangerDenied.allowed());
            Assertions.assertEquals("OP_REQUIRED", nonOpStrangerDenied.code());

            // OP and singleplayer are allowed under opOnlyMode=true.
            Assertions.assertTrue(CompanionRpcHandler.checkPermission(
                    false, true, stranger, owner, false, expectedMutating, true).allowed());
            Assertions.assertTrue(CompanionRpcHandler.checkPermission(
                    true, false, stranger, owner, false, expectedMutating, true).allowed());

            // Non-OP behavior when opOnlyMode=false respects read-only vs owner-mutating rules.
            PermissionDecision strangerNonOp = CompanionRpcHandler.checkPermission(
                    false, false, stranger, owner, false, expectedMutating, false);
            if (expectedMutating) {
                Assertions.assertFalse(strangerNonOp.allowed());
                Assertions.assertEquals("NOT_OWNER", strangerNonOp.code());
                Assertions.assertTrue(CompanionRpcHandler.checkPermission(
                        false, false, owner, owner, false, true, false).allowed());
            } else {
                Assertions.assertTrue(strangerNonOp.allowed(),
                        "Read-only RPC " + method + " should allow non-OP when opOnlyMode=false");
            }
        }
    }

    // =========================================================================
    // 8. Wave 2 Adversarial Audit Regression Locks (#2073 + #2075)
    // =========================================================================

    @Test
    void auditRegressionVoiceChunksSelfDamageGuardAndSchematicAutoSupplyGate() {
        // #2075/#2081: Voice chunk bounds prevent OOM allocation on hostile totalChunks.
        Assertions.assertEquals(256, CompanionPayloads.MAX_VOICE_CHUNKS);
        Assertions.assertTrue(CompanionPayloads.isValidVoiceChunkRange(0, 1));
        Assertions.assertTrue(CompanionPayloads.isValidVoiceChunkRange(0, 256));
        Assertions.assertTrue(CompanionPayloads.isValidVoiceChunkRange(255, 256));

        for (int badTotal : new int[]{0, -1, -50, 257, 1024, 500_000_000}) {
            Assertions.assertFalse(CompanionPayloads.isValidVoiceChunkRange(0, badTotal),
                    "totalChunks=" + badTotal + " must be rejected");
        }
        Assertions.assertFalse(CompanionPayloads.isValidVoiceChunkRange(-1, 4));
        Assertions.assertFalse(CompanionPayloads.isValidVoiceChunkRange(4, 4));
        Assertions.assertFalse(CompanionPayloads.isValidVoiceChunkRange(256, 256));

        String uid = UUID.randomUUID().toString();
        Assertions.assertThrows(IllegalArgumentException.class, () ->
                new CompanionPayloads.CompanionVoiceChunkC2SPayload(
                        "req-1", uid, 0, 500_000_000, "wav", "test", false, new byte[]{1}));
        Assertions.assertThrows(IllegalArgumentException.class, () ->
                new CompanionPayloads.CompanionVoiceUtteranceS2CPayload(
                        uid, 2, 2, "{}", new byte[]{1}));
        Assertions.assertDoesNotThrow(() ->
                new CompanionPayloads.CompanionVoiceChunkC2SPayload(
                        "req-2", uid, 0, 256, "wav", "test", false, new byte[]{1}));

        // #2075/#2081: Companion self & own-FakePlayer damage/target guard.
        UUID selfUuid = UUID.randomUUID();
        UUID fakeUuid = UUID.randomUUID();
        UUID hostileUuid = UUID.randomUUID();
        Assertions.assertTrue(OalgoCompanionEntity.isSelfOrOwnFakePlayerUuid(selfUuid, fakeUuid, selfUuid));
        Assertions.assertTrue(OalgoCompanionEntity.isSelfOrOwnFakePlayerUuid(selfUuid, fakeUuid, fakeUuid));
        Assertions.assertFalse(OalgoCompanionEntity.isSelfOrOwnFakePlayerUuid(selfUuid, fakeUuid, hostileUuid));
        Assertions.assertFalse(OalgoCompanionEntity.isSelfOrOwnFakePlayerUuid(selfUuid, fakeUuid, null));
        Assertions.assertFalse(OalgoCompanionEntity.isSelfOrOwnFakePlayerUuid(selfUuid, null, hostileUuid));

        // #2073/#2074: Disabling autoSupplyFromInventory (creative placement) strictly requires OP/SP.
        PermissionDecision nonOpFreeBuild =
                CompanionRpcHandler.checkBuildSchematicAutoSupplyPermission(false, false, false);
        Assertions.assertFalse(nonOpFreeBuild.allowed());
        Assertions.assertEquals("OP_REQUIRED", nonOpFreeBuild.code());
        Assertions.assertTrue(CompanionRpcHandler.checkBuildSchematicAutoSupplyPermission(false, false, true).allowed());
        Assertions.assertTrue(CompanionRpcHandler.checkBuildSchematicAutoSupplyPermission(false, true, false).allowed());
        Assertions.assertTrue(CompanionRpcHandler.checkBuildSchematicAutoSupplyPermission(true, false, false).allowed());
    }

    @Test
    void auditRegressionTaczMuzzleClearancePotionUndeadFilterAndMeleeCritGuards() {
        // #2075/#2082: TaCZ muzzle FakePlayer pos MUST strictly clear Azy's 0.6x1.8x0.6 AABB at ALL angles
        // including steep downward (-85° / +85° Minecraft pitch) so she never self-headshots at distance 0.0!
        double cx = 10.0, feetY = 64.0, eyeY = feetY + OalgoCompanionEntity.EYE_HEIGHT, cz = -20.0;
        double fpEyeHeight = 1.62;
        float[] pitches = {-85.0F, -75.0F, -60.0F, -45.0F, -30.0F, -15.0F, 0.0F, 15.0F, 30.0F, 45.0F, 60.0F, 75.0F, 85.0F};
        for (int yaw = -180; yaw < 180; yaw += 15) {
            for (float pitch : pitches) {
                double[] res = TaczCompanionBridge.computeMuzzleFakePlayerPos(
                        cx, feetY, eyeY, cz, fpEyeHeight, (float) yaw, pitch, 0.65);
                Assertions.assertEquals(6, res.length);
                double fpX = res[0], fpY = res[1], fpZ = res[2];
                double muzzleX = res[3], muzzleY = res[4], muzzleZ = res[5];
                Assertions.assertTrue(Double.isFinite(fpX) && Double.isFinite(fpY) && Double.isFinite(fpZ));
                Assertions.assertEquals(muzzleY, fpY + fpEyeHeight - 0.10, 1e-6);

                boolean insideHoriz = Math.abs(muzzleX - cx) < 0.30 && Math.abs(muzzleZ - cz) < 0.30;
                boolean insideVert = muzzleY >= feetY && muzzleY <= feetY + 1.80;
                Assertions.assertFalse(insideHoriz && insideVert,
                        "Muzzle fell inside companion AABB at yaw=" + yaw + ", pitch=" + pitch
                                + " -> (" + muzzleX + "," + muzzleY + "," + muzzleZ + ")");
            }
        }

        // #2075/#2082: Splash potion undead filter skips instant_damage (heals undead!) and poison (immune).
        Assertions.assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:instant_damage", true, true));
        Assertions.assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:poison", true, true));
        Assertions.assertTrue(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:instant_damage", true, false));
        Assertions.assertTrue(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:poison", true, false));
        Assertions.assertTrue(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:slowness", true, true));
        Assertions.assertTrue(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:weakness", true, true));
        Assertions.assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:regeneration", false, false));
        Assertions.assertFalse(CompanionRangedCombat.isEffectUsefulAgainstTarget("minecraft:instant_health", false, true));

        // #2075/#2080: Melee clearable combat animations preserve combat_victory_salute & non-combat clips.
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_VICTORY_SALUTE));
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation("hug_warm"));
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation(""));
        Assertions.assertFalse(CompanionMeleeCombat.isClearableCombatAnimation(null));
        Assertions.assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_SHIELD_BLOCK));
        Assertions.assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_SWORD_SLASH_1));
        Assertions.assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_SWORD_SLASH_2));
        Assertions.assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_SWORD_CLEAVE_3));
        Assertions.assertTrue(CompanionMeleeCombat.isClearableCombatAnimation(CompanionMeleeCombat.ANIM_AXE_SLAM));

        // #2075/#2080: Pending crit apex wait strictly capped at MAX_PENDING_CRIT_WAIT_TICKS = 4 (prevents Levitation lockup).
        Assertions.assertEquals(4, CompanionMeleeCombat.MAX_PENDING_CRIT_WAIT_TICKS);
        Assertions.assertTrue(CompanionMeleeCombat.shouldWaitForCritApex(true, false, 0.25, 0));
        Assertions.assertTrue(CompanionMeleeCombat.shouldWaitForCritApex(true, false, 0.05, 3));
        Assertions.assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(true, false, 0.05, 4),
                "Must stop waiting at MAX_PENDING_CRIT_WAIT_TICKS=4 even while rising under Levitation");
        Assertions.assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(true, false, -0.10, 1),
                "Must strike immediately once falling");
        Assertions.assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(true, true, 0.0, 0),
                "Must not wait while on ground");
        Assertions.assertFalse(CompanionMeleeCombat.shouldWaitForCritApex(false, false, 0.25, 0));
    }

    @Test
    void auditRegressionPersistedAnimReconcileGuardStatusAndOverlayLayerNormalization() {
        // #2073/#2077: reconcilePersistedState expires stale & clock-rewound NBT animations cleanly.
        AnimationState timedPersisted = new AnimationState(
                "hug_warm", 1.0F, 0.35F, true, "FULL_BODY", 4.0F, 500L, "Blush", "", null, null);
        // Active within [500, 580) -> preserved.
        AnimationState stillActive = CompanionAnimationController.reconcilePersistedState(timedPersisted, 540L);
        Assertions.assertTrue(stillActive.isActive());
        Assertions.assertEquals("hug_warm", stillActive.animId());
        // Stale (past expiry tick 580) -> autoFade.
        AnimationState expired = CompanionAnimationController.reconcilePersistedState(timedPersisted, 900L);
        Assertions.assertFalse(expired.isActive());
        Assertions.assertEquals("auto", expired.animId());
        Assertions.assertEquals(0.30F, expired.blendSec(), 1e-4F);
        // Clock-rewound (currentTick < startedAtTick, e.g. world/server time reset) -> autoFade.
        AnimationState rewound = CompanionAnimationController.reconcilePersistedState(timedPersisted, 100L);
        Assertions.assertFalse(rewound.isActive());
        Assertions.assertEquals("auto", rewound.animId());
        // Persisted one-shot (loop=false, durationSec=0) gets catalog fallback duration and expires when stale!
        AnimationState oneShot = new AnimationState(
                "combat_victory_salute", 1.0F, 0.30F, false, "FULL_BODY", 0.0F, 200L, "Happy", "", null, null);
        Assertions.assertFalse(CompanionAnimationController.reconcilePersistedState(oneShot, 600L).isActive());
        Assertions.assertTrue(CompanionAnimationController.reconcilePersistedState(oneShot, 205L).isActive());
        // Indefinite loop (loop=true, durationSec=0) remains active across reload.
        AnimationState indefiniteLoop = new AnimationState(
                "dance_pop_bounce", 1.0F, 0.30F, true, "FULL_BODY", 0.0F, 200L, "Happy", "", null, null);
        Assertions.assertTrue(CompanionAnimationController.reconcilePersistedState(indefiniteLoop, 10_000L).isActive());

        // #2073/#2077: CompanionAutoEmoteController.isGuardCombatStatus covers Defending / Shooting / Blocking.
        Assertions.assertTrue(CompanionAutoEmoteController.isGuardCombatStatus("Defending"));
        Assertions.assertTrue(CompanionAutoEmoteController.isGuardCombatStatus("Defending Kaira666"));
        Assertions.assertTrue(CompanionAutoEmoteController.isGuardCombatStatus("Shooting Skeleton"));
        Assertions.assertTrue(CompanionAutoEmoteController.isGuardCombatStatus("Blocking Creeper"));
        Assertions.assertFalse(CompanionAutoEmoteController.isGuardCombatStatus("Guarding"));
        Assertions.assertFalse(CompanionAutoEmoteController.isGuardCombatStatus("Idle"));
        Assertions.assertFalse(CompanionAutoEmoteController.isGuardCombatStatus(""));
        Assertions.assertFalse(CompanionAutoEmoteController.isGuardCombatStatus(null));

        // #2073/#2076: FbxCompanionBridge overlay-layer clear normalization prevents wiping baseChannel!
        FbxCompanionBridge.setApiClassNameForTest(FakeV4FbxApi.class.getName());
        UUID id = UUID.randomUUID();
        FbxCompanionBridge.clearEntityAnimation(id, "LEFT_ARM_ONLY", 0.25F);
        Assertions.assertEquals("left_arm", FakeV4FbxApi.lastClearedLayer);
        FbxCompanionBridge.clearEntityAnimation(id, "right_arm_only", 0.25F);
        Assertions.assertEquals("right_arm", FakeV4FbxApi.lastClearedLayer);
        FbxCompanionBridge.clearEntityAnimation(id, "TAIL_EARS_ONLY", 0.25F);
        Assertions.assertEquals("tail_ears", FakeV4FbxApi.lastClearedLayer);
        FbxCompanionBridge.clearEntityAnimation(id, "left-arm-only", 0.25F);
        Assertions.assertEquals("left_arm", FakeV4FbxApi.lastClearedLayer);

        // Switching from LEFT_ARM_ONLY overlay -> FULL_BODY normalizes the cleared overlay layer to "left_arm".
        AnimationRenderParams leftArm = FbxCompanionBridge.parseAnimationJson(
                "{\"animId\":\"emote_wave_friendly\",\"blendSec\":0.20,\"layer\":\"LEFT_ARM_ONLY\",\"startedAtTick\":10}");
        Assertions.assertTrue(FbxCompanionBridge.syncEntityAnimationState(id, leftArm));
        AnimationRenderParams fullBody = FbxCompanionBridge.parseAnimationJson(
                "{\"animId\":\"hug_warm\",\"blendSec\":0.30,\"layer\":\"FULL_BODY\",\"startedAtTick\":20}");
        Assertions.assertTrue(FbxCompanionBridge.syncEntityAnimationState(id, fullBody));
        Assertions.assertEquals("left_arm", FakeV4FbxApi.lastClearedLayer);

        // Failed setEntityAnimation attempts are deduplicated (zero per-frame MethodHandle retry thrashing).
        UUID failId = UUID.randomUUID();
        FakeV4FbxApi.rejectAllSetAnim = true;
        int beforeFail = FakeV4FbxApi.setAnimCalls;
        AnimationRenderParams unknownClip = FbxCompanionBridge.parseAnimationJson(
                "{\"animId\":\"nonexistent_clip_xyz\",\"blendSec\":0.20,\"layer\":\"FULL_BODY\",\"startedAtTick\":30}");
        Assertions.assertFalse(FbxCompanionBridge.syncEntityAnimationState(failId, unknownClip));
        Assertions.assertFalse(FbxCompanionBridge.syncEntityAnimationState(failId, unknownClip));
        Assertions.assertEquals(beforeFail + 1, FakeV4FbxApi.setAnimCalls,
                "Failed setEntityAnimation must be deduplicated without per-frame retry thrashing");
    }

    private static String readClassBytesAsLatin1(Class<?> cls) throws Exception {
        String resource = cls.getName().replace('.', '/') + ".class";
        try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing compiled class bytecode: " + resource);
            return new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
    }
}
