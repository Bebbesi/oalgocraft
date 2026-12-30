package com.latexcraft.combat;

import com.latexcraft.ModSounds;
import com.latexcraft.block.GooImmunityHelper;
import com.latexcraft.block.LatexGooTrapBlock;
import com.latexcraft.block.SolidGooBlock;
import com.latexcraft.item.armor.LatexCatsuitItem;
import com.latexcraft.item.armor.RubberSteelArmorItem;
import com.latexcraft.item.armor.WearableHelper;
import com.latexcraft.item.weapon.LatexWhipItem;
import com.latexcraft.v2.relic.SovereignAbyssalArmorItem;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageType;
import net.minecraft.world.damagesource.DamageTypes;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForgeMod;
import net.neoforged.neoforge.common.Tags;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.living.LivingIncomingDamageEvent;
import net.neoforged.neoforge.event.entity.player.CriticalHitEvent;

/**
 * Common/server NeoForge combat synergy handler for LatexCraft wearables, sets, and weapons.
 *
 * <p>Registered on {@code NeoForge.EVENT_BUS} via {@link LatexCombatInit#init()}. Strictly
 * dedicated-server safe: zero client imports, zero direct optional-mod imports, and zero static
 * Minecraft registry initialization in {@code <clinit>}.
 *
 * <p>Implements four combat synergies:
 * <ol>
 *   <li><strong>Whip + Goo Synergy:</strong> striking a Goo-slowed target with {@code latex_whip}
 *       deals {@code +25%} snap crit bonus damage, plays {@link ModSounds#WHIP_CRACK}, and emits
 *       goo splash particles.</li>
 *   <li><strong>Rubber Insulation Set Bonus:</strong> wearing {@code >= 3} distinct latex or
 *       rubber-steel wearable pieces grants {@code -40%} lightning/shock damage and {@code -40%}
 *       poison tick dampening.</li>
 *   <li><strong>Boots Shock-Absorb:</strong> wearing {@code latex_boots} reduces fall damage by
 *       {@code 35%} and plays a subtle heavy rubber landing thump on impactful drops.</li>
 *   <li><strong>Heels Precision Crit:</strong> landing a falling critical hit while wearing
 *       {@code latex_heels} deals a {@code +15%} piercing strike bonus and plays
 *       {@link ModSounds#HEEL_CLICK}.</li>
 * </ol>
 */
public final class LatexCombatSynergyHandler {
    private LatexCombatSynergyHandler() {}

    /**
     * Attaches all synergy listeners to {@code gameEventBus} with deterministic priorities
     * (offensive boosts at {@link EventPriority#HIGH}; defensive mitigations at
     * {@link EventPriority#LOW}).
     */
    static void registerListeners(IEventBus gameEventBus) {
        gameEventBus.addListener(
                EventPriority.HIGH,
                false,
                LivingIncomingDamageEvent.class,
                LatexCombatSynergyHandler::onOffensiveIncomingDamage
        );
        gameEventBus.addListener(
                EventPriority.LOW,
                false,
                LivingIncomingDamageEvent.class,
                LatexCombatSynergyHandler::onDefensiveIncomingDamage
        );
        gameEventBus.addListener(
                EventPriority.LOW,
                false,
                LivingFallEvent.class,
                LatexCombatSynergyHandler::onLivingFall
        );
        gameEventBus.addListener(
                EventPriority.NORMAL,
                false,
                CriticalHitEvent.class,
                LatexCombatSynergyHandler::onCriticalHit
        );
    }

    // -------------------------------------------------------------------------
    // Pure-Java testable helper delegates (safe in JUnit 5 without MC bootstrap)
    // -------------------------------------------------------------------------

    public static boolean isTargetGooSlowed(
            boolean inGooBlock,
            boolean gooImmune,
            boolean hasSlowness,
            int slownessAmplifier,
            boolean hasOozing,
            boolean hasMiningFatigue
    ) {
        return CombatSynergyMath.isTargetGooSlowed(
                inGooBlock,
                gooImmune,
                hasSlowness,
                slownessAmplifier,
                hasOozing,
                hasMiningFatigue
        );
    }

    public static float computeWhipGooSnapBonus(float baseDamage, boolean gooSlowed) {
        return CombatSynergyMath.computeWhipGooSnapBonus(baseDamage, gooSlowed);
    }

    public static float computeWhipGooSynergyDamage(float baseDamage, boolean gooSlowed) {
        return CombatSynergyMath.computeWhipGooSynergyDamage(baseDamage, gooSlowed);
    }

    public static boolean isInsulatingPieceId(String itemId) {
        return CombatSynergyMath.isInsulatingPieceId(itemId);
    }

    public static int countInsulatingPieces(Iterable<String> itemIds) {
        return CombatSynergyMath.countInsulatingPieces(itemIds);
    }

    public static boolean hasRubberInsulationSetBonus(int insulatingPieceCount) {
        return CombatSynergyMath.hasRubberInsulationSetBonus(insulatingPieceCount);
    }

    public static boolean isElectricShockDamagePath(String damageTypePath) {
        return CombatSynergyMath.isElectricShockDamagePath(damageTypePath);
    }

    public static float computeRubberInsulationLightningMultiplier(int insulatingPieceCount) {
        return CombatSynergyMath.computeRubberInsulationLightningMultiplier(insulatingPieceCount);
    }

    public static float computeRubberInsulationLightningDamage(
            float incomingDamage,
            int insulatingPieceCount
    ) {
        return CombatSynergyMath.computeRubberInsulationLightningDamage(
                incomingDamage,
                insulatingPieceCount
        );
    }

    public static float computeClampedInsulatedLightningDamage(
            float currentDamage,
            float originalDamage,
            int insulatingPieceCount
    ) {
        return CombatSynergyMath.computeClampedInsulatedLightningDamage(
                currentDamage,
                originalDamage,
                insulatingPieceCount
        );
    }

    public static float computeRubberInsulationPoisonMultiplier(int insulatingPieceCount) {
        return CombatSynergyMath.computeRubberInsulationPoisonMultiplier(insulatingPieceCount);
    }

    public static float computeRubberInsulationPoisonDamage(
            float incomingPoisonDamage,
            int insulatingPieceCount
    ) {
        return CombatSynergyMath.computeRubberInsulationPoisonDamage(
                incomingPoisonDamage,
                insulatingPieceCount
        );
    }

    public static float computeBootsShockAbsorbMultiplier(
            float currentFallMultiplier,
            boolean wearingLatexBoots
    ) {
        return CombatSynergyMath.computeBootsShockAbsorbMultiplier(
                currentFallMultiplier,
                wearingLatexBoots
        );
    }

    public static float computeBootsShockAbsorbFallDamage(
            float rawFallDamage,
            boolean wearingLatexBoots
    ) {
        return CombatSynergyMath.computeBootsShockAbsorbFallDamage(rawFallDamage, wearingLatexBoots);
    }

    public static boolean shouldPlayBootsLandingThump(
            double fallDistance,
            float currentDamageMultiplier,
            boolean wearingLatexBoots
    ) {
        return CombatSynergyMath.shouldPlayBootsLandingThump(
                fallDistance,
                currentDamageMultiplier,
                wearingLatexBoots
        );
    }

    public static float computeBootsThumpVolume(double fallDistance) {
        return CombatSynergyMath.computeBootsThumpVolume(fallDistance);
    }

    public static boolean isFallingCriticalHit(
            boolean criticalHit,
            boolean vanillaCritical,
            double fallDistance,
            boolean onGround
    ) {
        return CombatSynergyMath.isFallingCriticalHit(
                criticalHit,
                vanillaCritical,
                fallDistance,
                onGround
        );
    }

    public static float computeHeelsPrecisionCritMultiplier(
            float currentCritMultiplier,
            boolean wearingLatexHeels,
            boolean fallingCrit
    ) {
        return CombatSynergyMath.computeHeelsPrecisionCritMultiplier(
                currentCritMultiplier,
                wearingLatexHeels,
                fallingCrit
        );
    }

    public static float computeHeelsPiercingBonusDamage(
            float critDamage,
            boolean wearingLatexHeels,
            boolean fallingCrit
    ) {
        return CombatSynergyMath.computeHeelsPiercingBonusDamage(
                critDamage,
                wearingLatexHeels,
                fallingCrit
        );
    }

    public static float computeHeelsPrecisionTotalDamage(
            float critDamage,
            boolean wearingLatexHeels,
            boolean fallingCrit
    ) {
        return CombatSynergyMath.computeHeelsPrecisionTotalDamage(
                critDamage,
                wearingLatexHeels,
                fallingCrit
        );
    }

    // -------------------------------------------------------------------------
    // Live NeoForge Event Listeners (server-side only, allocation-free hot path)
    // -------------------------------------------------------------------------

    /**
     * Synergy 1: Whip + Goo Synergy (+25% snap crit bonus + {@code ModSounds.WHIP_CRACK} + goo
     * splash particles).
     */
    private static void onOffensiveIncomingDamage(LivingIncomingDamageEvent event) {
        LivingEntity target = event.getEntity();
        if (target.level().isClientSide() || event.getAmount() <= 0.0f) {
            return;
        }
        DamageSource source = event.getSource();
        if (source.is(DamageTypeTags.IS_PROJECTILE)
                || !(source.getDirectEntity() instanceof LivingEntity attacker)
                || attacker == target
                || source.getEntity() != attacker) {
            return;
        }

        ItemStack weapon = attacker.getMainHandItem();
        if (weapon.isEmpty() || !(weapon.getItem() instanceof LatexWhipItem)) {
            return;
        }
        if (!isEntityGooSlowed(target)) {
            return;
        }

        float boosted = computeWhipGooSynergyDamage(event.getAmount(), true);
        event.setAmount(boosted);

        if (target.level() instanceof ServerLevel serverLevel) {
            float pitch = 1.32f + serverLevel.getRandom().nextFloat() * 0.16f;
            serverLevel.playSound(
                    null,
                    target.getX(),
                    target.getY() + target.getBbHeight() * 0.5,
                    target.getZ(),
                    ModSounds.WHIP_CRACK.get(),
                    SoundSource.PLAYERS,
                    0.65f,
                    pitch
            );
            serverLevel.sendParticles(
                    ParticleTypes.ITEM_SLIME,
                    target.getX(),
                    target.getY() + target.getBbHeight() * 0.5,
                    target.getZ(),
                    8,
                    0.32,
                    0.28,
                    0.32,
                    0.10
            );
            serverLevel.sendParticles(
                    ParticleTypes.CRIT,
                    target.getX(),
                    target.getY() + target.getBbHeight() * 0.65,
                    target.getZ(),
                    4,
                    0.22,
                    0.22,
                    0.22,
                    0.14
            );
        }
    }

    /**
     * Synergy 2: Rubber Insulation Set Bonus (&gt;=3 latex/rubber-steel pieces -&gt; -40%
     * lightning/shock damage &amp; -40% poison tick dampening).
     */
    private static void onDefensiveIncomingDamage(LivingIncomingDamageEvent event) {
        LivingEntity defender = event.getEntity();
        if (defender.level().isClientSide() || event.getAmount() <= 0.0f) {
            return;
        }
        DamageSource source = event.getSource();
        boolean electric = isLightningOrShockDamage(source);
        boolean poison = !electric && isPoisonDamage(source, defender);
        if (!electric && !poison) {
            return;
        }

        int pieceCount = countEquippedInsulatingPieces(defender);
        if (!hasRubberInsulationSetBonus(pieceCount)) {
            return;
        }

        if (electric) {
            float mitigated = computeClampedInsulatedLightningDamage(
                    event.getAmount(),
                    event.getOriginalAmount(),
                    pieceCount
            );
            event.setAmount(mitigated);
        } else {
            float dampened = computeRubberInsulationPoisonDamage(event.getAmount(), pieceCount);
            event.setAmount(dampened);
        }
    }

    /**
     * Synergy 3: Boots Shock-Absorb (wearing {@code latex_boots} reduces fall damage by 35% +
     * subtle heavy landing thump sound).
     */
    private static void onLivingFall(LivingFallEvent event) {
        LivingEntity entity = event.getEntity();
        if (entity.level().isClientSide()) {
            return;
        }
        if (!WearableHelper.isWearingLatexBoots(entity)) {
            return;
        }

        float currentMultiplier = event.getDamageMultiplier();
        double fallDistance = event.getDistance();

        if (currentMultiplier > 0.0f) {
            event.setDamageMultiplier(computeBootsShockAbsorbMultiplier(currentMultiplier, true));
        }

        if (shouldPlayBootsLandingThump(fallDistance, currentMultiplier, true)
                && entity.level() instanceof ServerLevel serverLevel) {
            float volume = computeBootsThumpVolume(fallDistance);
            float pitch = 0.68f + serverLevel.getRandom().nextFloat() * 0.10f;
            serverLevel.playSound(
                    null,
                    entity.getX(),
                    entity.getY(),
                    entity.getZ(),
                    SoundEvents.GENERIC_BIG_FALL,
                    SoundSource.PLAYERS,
                    volume,
                    pitch
            );
            serverLevel.playSound(
                    null,
                    entity.getX(),
                    entity.getY(),
                    entity.getZ(),
                    ModSounds.RUBBER_BOUNCE.get(),
                    SoundSource.PLAYERS,
                    volume * 0.35f,
                    0.52f
            );
        }
    }

    /**
     * Synergy 4: Heels Precision Crit (falling critical hit while wearing {@code latex_heels} deals
     * +15% piercing strike bonus + plays {@link ModSounds#HEEL_CLICK}).
     */
    private static void onCriticalHit(CriticalHitEvent event) {
        Player attacker = event.getEntity();
        if (attacker.level().isClientSide()) {
            return;
        }
        boolean fallingCrit = isFallingCriticalHit(
                event.isCriticalHit(),
                event.isVanillaCritical(),
                attacker.fallDistance,
                attacker.onGround()
        );
        if (!fallingCrit || !WearableHelper.isWearingLatexHeels(attacker)) {
            return;
        }

        float boostedMultiplier = computeHeelsPrecisionCritMultiplier(
                event.getDamageMultiplier(),
                true,
                true
        );
        event.setDamageMultiplier(boostedMultiplier);

        if (attacker.level() instanceof ServerLevel serverLevel) {
            double soundX = event.getTarget() != null ? event.getTarget().getX() : attacker.getX();
            double soundY = event.getTarget() != null ? event.getTarget().getY() : attacker.getY();
            double soundZ = event.getTarget() != null ? event.getTarget().getZ() : attacker.getZ();
            float pitch = 1.38f + serverLevel.getRandom().nextFloat() * 0.12f;
            serverLevel.playSound(
                    null,
                    soundX,
                    soundY,
                    soundZ,
                    ModSounds.HEEL_CLICK.get(),
                    SoundSource.PLAYERS,
                    0.50f,
                    pitch
            );
            if (event.getTarget() instanceof LivingEntity target) {
                serverLevel.sendParticles(
                        ParticleTypes.CRIT,
                        target.getX(),
                        target.getY() + target.getBbHeight() * 0.55,
                        target.getZ(),
                        5,
                        0.20,
                        0.20,
                        0.20,
                        0.15
                );
            }
        }
    }

    // -------------------------------------------------------------------------
    // Runtime inspection helpers (allocation-free)
    // -------------------------------------------------------------------------

    /**
     * Checks whether a live {@link LivingEntity} is currently Goo-slowed via a goo block or
     * LatexCraft goo debuff signature.
     */
    public static boolean isEntityGooSlowed(LivingEntity target) {
        if (target == null) {
            return false;
        }
        boolean gooImmune = GooImmunityHelper.hasGooImmunity(target);
        boolean inGooBlock = isInsideGooBlock(target);
        MobEffectInstance slowness = target.getEffect(MobEffects.SLOWNESS);
        boolean hasSlowness = slowness != null;
        int slownessAmp = hasSlowness ? slowness.getAmplifier() : -1;
        boolean hasOozing = target.hasEffect(MobEffects.OOZING);
        boolean hasMiningFatigue = target.hasEffect(MobEffects.MINING_FATIGUE);
        return isTargetGooSlowed(
                inGooBlock,
                gooImmune,
                hasSlowness,
                slownessAmp,
                hasOozing,
                hasMiningFatigue
        );
    }

    /**
     * Counts distinct equipped latex and rubber-steel wearable pieces on {@code entity} across
     * armor slots, optional Curios slots (via {@link WearableHelper}), and offhand fallbacks
     * without allocating collections.
     */
    public static int countEquippedInsulatingPieces(LivingEntity entity) {
        if (entity == null) {
            return 0;
        }
        int mask = 0;

        Item headItem = entity.getItemBySlot(EquipmentSlot.HEAD).getItem();
        if (headItem instanceof RubberSteelArmorItem
                || headItem instanceof SovereignAbyssalArmorItem
                || WearableHelper.isWearingGasMask(entity)) {
            mask |= CombatSynergyMath.SLOT_BIT_HEAD;
        }

        Item chestItem = entity.getItemBySlot(EquipmentSlot.CHEST).getItem();
        if (chestItem instanceof RubberSteelArmorItem
                || chestItem instanceof SovereignAbyssalArmorItem
                || WearableHelper.isWearingCatsuitChest(entity)) {
            mask |= CombatSynergyMath.SLOT_BIT_CHEST;
        }

        if (WearableHelper.isWearingHarness(entity)) {
            mask |= CombatSynergyMath.SLOT_BIT_HARNESS;
        }

        Item legsItem = entity.getItemBySlot(EquipmentSlot.LEGS).getItem();
        if (legsItem instanceof LatexCatsuitItem
                || legsItem instanceof RubberSteelArmorItem
                || legsItem instanceof SovereignAbyssalArmorItem) {
            mask |= CombatSynergyMath.SLOT_BIT_LEGS;
        }

        if (WearableHelper.hasGooImmunity(entity)) {
            mask |= CombatSynergyMath.SLOT_BIT_FEET;
        }

        if (WearableHelper.isWearingGloves(entity)) {
            mask |= CombatSynergyMath.SLOT_BIT_HANDS;
        }

        if (WearableHelper.isWearingCollar(entity)) {
            mask |= CombatSynergyMath.SLOT_BIT_COLLAR;
        }

        return Integer.bitCount(mask);
    }

    private static boolean isInsideGooBlock(LivingEntity entity) {
        Block inBlock = entity.getInBlockState().getBlock();
        if (inBlock instanceof LatexGooTrapBlock || inBlock instanceof SolidGooBlock) {
            return true;
        }
        Level level = entity.level();
        BlockPos pos = entity.blockPosition();
        Block atPos = level.getBlockState(pos).getBlock();
        if (atPos instanceof LatexGooTrapBlock || atPos instanceof SolidGooBlock) {
            return true;
        }
        Block below = level.getBlockState(pos.below()).getBlock();
        return below instanceof LatexGooTrapBlock || below instanceof SolidGooBlock;
    }

    private static boolean isLightningOrShockDamage(DamageSource source) {
        if (source.is(DamageTypeTags.IS_LIGHTNING) || source.is(DamageTypes.LIGHTNING_BOLT)) {
            return true;
        }
        Optional<ResourceKey<DamageType>> key = source.typeHolder().unwrapKey();
        return key.isPresent() && isElectricShockDamagePath(key.get().identifier().getPath());
    }

    private static boolean isPoisonDamage(DamageSource source, LivingEntity defender) {
        if (source.is(Tags.DamageTypes.IS_POISON) || source.is(NeoForgeMod.POISON_DAMAGE)) {
            return true;
        }
        return source.is(DamageTypes.MAGIC) && defender.hasEffect(MobEffects.POISON);
    }
}
