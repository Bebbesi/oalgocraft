package com.latexcraft.item.armor;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.compat.curios.CuriosCompat;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.DamageTypeTags;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.damagesource.DamageTypes;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.AnvilUpdateEvent;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.living.LivingEquipmentChangeEvent;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.living.LivingIncomingDamageEvent;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import net.neoforged.neoforge.event.entity.player.CriticalHitEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

/**
 * Common/server event handler driving active LatexCraft armor & wearable mechanics.
 *
 * <p>Strictly server-safe: contains zero client-only class or client-config references. Wired into
 * {@code NeoForge.EVENT_BUS} via {@link #register(IEventBus)}.
 */
public final class WearableEvents {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final Map<UUID, TickCooldownState> ENTITY_STATE = new ConcurrentHashMap<>();
    /** Tracks entities currently carrying transient catsuit/harness attribute modifiers so unequipping
     *  the last LatexCraft piece strips them cleanly without per-tick attribute lookups on bare entities. */
    private static final Set<UUID> ENTITIES_WITH_MODIFIERS = ConcurrentHashMap.newKeySet();
    /** Tracks non-player living entities known to wear LatexCraft gear (updated on LivingEquipmentChangeEvent)
     *  so bare mobs/animals skip 5 per-tick equipment slot lookups. */
    private static final Set<UUID> NON_PLAYERS_WITH_GEAR = ConcurrentHashMap.newKeySet();
    private static final int NON_PLAYER_FALLBACK_POLL_INTERVAL = 40;

    private WearableEvents() {}

    /**
     * Registers all wearable gameplay event listeners on the NeoForge game event bus. Idempotent.
     */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(WearableEvents::onEntityTick);
        gameEventBus.addListener(WearableEvents::onMobEffectApplicable);
        gameEventBus.addListener(WearableEvents::onLivingFall);
        gameEventBus.addListener(WearableEvents::onLivingIncomingDamage);
        gameEventBus.addListener(WearableEvents::onCriticalHit);
        gameEventBus.addListener(WearableEvents::onAnvilUpdate);
        gameEventBus.addListener(WearableEvents::onEntityLeaveLevel);
        gameEventBus.addListener(WearableEvents::onServerStopped);
        gameEventBus.addListener(WearableEvents::onLivingEquipmentChange);
    }

    /**
     * Clears cached per-entity tick cooldown state (useful in tests or server shutdown).
     */
    public static void clearState() {
        ENTITY_STATE.clear();
        ENTITIES_WITH_MODIFIERS.clear();
        NON_PLAYERS_WITH_GEAR.clear();
    }

    private static void onServerStopped(ServerStoppedEvent event) {
        clearState();
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (!event.getLevel().isClientSide()) {
            UUID uuid = event.getEntity().getUUID();
            ENTITY_STATE.remove(uuid);
            ENTITIES_WITH_MODIFIERS.remove(uuid);
            NON_PLAYERS_WITH_GEAR.remove(uuid);
        }
    }

    private static void onLivingEquipmentChange(LivingEquipmentChangeEvent event) {
        LivingEntity entity = event.getEntity();
        if (entity instanceof Player || entity.level().isClientSide()) {
            return;
        }
        if (WearableHelper.isLatexCraftWearable(event.getTo())
                || WearableHelper.hasAnyLatexCraftArmor(entity)) {
            NON_PLAYERS_WITH_GEAR.add(entity.getUUID());
        } else {
            NON_PLAYERS_WITH_GEAR.remove(entity.getUUID());
            UUID uuid = entity.getUUID();
            if (!ENTITIES_WITH_MODIFIERS.isEmpty() && ENTITIES_WITH_MODIFIERS.remove(uuid)) {
                clearTransientModifiers(entity);
            }
        }
    }

    private static void onEntityTick(EntityTickEvent.Post event) {
        Entity raw = event.getEntity();
        if (!(raw instanceof LivingEntity entity) || !entity.isAlive()) {
            return;
        }
        if (entity.level().isClientSide()) {
            if (entity instanceof Player player && player.isLocalPlayer()) {
                tickBootsWaterSlide(player);
            }
            return;
        }

        Level level = entity.level();
        long gameTime = level.getGameTime();
        boolean isPlayer = entity instanceof Player;

        // Non-player fast path: skip 5 equipment slot lookups on bare mobs/animals between rare safety polls.
        // LivingEquipmentChangeEvent updates NON_PLAYERS_WITH_GEAR immediately on equip/unequip (0-tick latency).
        if (!isPlayer) {
            UUID uuid = entity.getUUID();
            if (!NON_PLAYERS_WITH_GEAR.contains(uuid)
                    && (ENTITIES_WITH_MODIFIERS.isEmpty() || !ENTITIES_WITH_MODIFIERS.contains(uuid))
                    && ((gameTime + entity.getId()) % NON_PLAYER_FALLBACK_POLL_INTERVAL) != 0L) {
                return;
            }
        }

        // Fast-path skip for mobs and players wearing no LatexCraft gear
        boolean hasVanillaGear = WearableHelper.hasAnyLatexCraftArmor(entity);
        if (!hasVanillaGear) {
            boolean hasCurioGear = isPlayer
                    && CuriosCompat.hasAnyCurio(entity, WearableHelper.IS_LATEX_WEARABLE);
            if (!hasCurioGear) {
                UUID uuid = entity.getUUID();
                if (!isPlayer) {
                    NON_PLAYERS_WITH_GEAR.remove(uuid);
                }
                if (!ENTITIES_WITH_MODIFIERS.isEmpty() && ENTITIES_WITH_MODIFIERS.remove(uuid)) {
                    clearTransientModifiers(entity);
                }
                return;
            }
        } else if (!isPlayer) {
            NON_PLAYERS_WITH_GEAR.add(entity.getUUID());
        }

        tickGasMask(entity, level, gameTime);
        tickCatsuitAndSynergies(entity, level, gameTime);
        tickBootsWaterSlide(entity);
        tickHeelsClick(entity, level, gameTime);
    }

    private static void clearTransientModifiers(LivingEntity entity) {
        removeModifierIfPresent(entity, Attributes.MOVEMENT_SPEED, LatexCatsuitItem.PAIR_SPEED_MODIFIER_ID);
        removeModifierIfPresent(entity, Attributes.JUMP_STRENGTH, LatexCatsuitItem.PAIR_JUMP_MODIFIER_ID);
        removeModifierIfPresent(entity, Attributes.KNOCKBACK_RESISTANCE, LatexHarnessItem.COLLAR_SYNERGY_KB_ID);
        removeModifierIfPresent(entity, Attributes.ARMOR_TOUGHNESS, LatexHarnessItem.COLLAR_SYNERGY_TOUGHNESS_ID);
    }

    private static void removeModifierIfPresent(
            LivingEntity entity, Holder<Attribute> attribute, Identifier modifierId) {
        AttributeInstance instance = entity.getAttribute(attribute);
        if (instance != null && instance.hasModifier(modifierId)) {
            instance.removeModifier(modifierId);
        }
    }

    private static void tickGasMask(LivingEntity entity, Level level, long gameTime) {
        ItemStack mask = WearableHelper.getEquippedGasMaskStack(entity);
        if (mask.isEmpty() || !GasMaskItem.hasActiveFilter(mask)) {
            return;
        }

        // Cleanse any pre-existing gas debuffs immediately
        boolean cleansedAny = false;
        cleansedAny |= cleanseIfPresent(entity, MobEffects.POISON);
        cleansedAny |= cleanseIfPresent(entity, MobEffects.WITHER);
        cleansedAny |= cleanseIfPresent(entity, MobEffects.NAUSEA);
        cleansedAny |= cleanseIfPresent(entity, MobEffects.BLINDNESS);
        cleansedAny |= cleanseIfPresent(entity, MobEffects.DARKNESS);
        if (cleansedAny) {
            GasMaskItem.consumeFilterCharge(mask, GasMaskItem.DEBUFF_CLEANSE_DRAIN);
        }

        // Underwater Water Breathing supplied by active canister filter
        if ((entity.isUnderWater() || entity.getAirSupply() < entity.getMaxAirSupply())
                && GasMaskItem.hasActiveFilter(mask)) {
            entity.addEffect(new MobEffectInstance(MobEffects.WATER_BREATHING, 40, 0, true, false, true));
            GasMaskItem.consumeFilterCharge(mask, GasMaskItem.UNDERWATER_DRAIN_PER_TICK);
        }

        // Tactical Gas Mask integrated Night Vision optic
        if (mask.getItem() instanceof TacticalGasMaskItem
                && TacticalGasMaskItem.isNightVisionEnabled(mask)
                && GasMaskItem.hasActiveFilter(mask)) {
            if (gameTime % 20 == 0 || !entity.hasEffect(MobEffects.NIGHT_VISION)) {
                entity.addEffect(new MobEffectInstance(MobEffects.NIGHT_VISION, 260, 0, true, false, true));
            }
            if (gameTime % TacticalGasMaskItem.NIGHT_VISION_DRAIN_INTERVAL_TICKS == 0) {
                GasMaskItem.consumeFilterCharge(mask, 1);
            }
        }

        // Periodic respirator breathing sound cue
        if (GasMaskItem.hasActiveFilter(mask)) {
            TickCooldownState state = getOrCreateState(entity);
            if (gameTime - state.lastBreathTick >= GasMaskItem.BREATH_SOUND_INTERVAL_TICKS) {
                state.lastBreathTick = gameTime;
                float pitch = 0.95f + level.getRandom().nextFloat() * 0.10f;
                level.playSound(
                        null,
                        entity.getX(),
                        entity.getY() + entity.getEyeHeight() * 0.85,
                        entity.getZ(),
                        ModSounds.GAS_MASK_BREATH.get(),
                        SoundSource.PLAYERS,
                        0.18f,
                        pitch
                );
            }
        }
    }

    private static boolean cleanseIfPresent(LivingEntity entity, Holder<MobEffect> effect) {
        if (entity.hasEffect(effect)) {
            return entity.removeEffect(effect);
        }
        return false;
    }

    private static void tickCatsuitAndSynergies(LivingEntity entity, Level level, long gameTime) {
        // Catsuit chest + leggings pair agility bonus
        int catsuitPieces = WearableHelper.countCatsuitPieces(entity);
        boolean hasPair = catsuitPieces >= 2;
        syncTransientModifier(
                entity,
                Attributes.MOVEMENT_SPEED,
                LatexCatsuitItem.PAIR_SPEED_MODIFIER_ID,
                LatexCatsuitItem.PAIR_MOVEMENT_SPEED_BONUS,
                AttributeModifier.Operation.ADD_MULTIPLIED_BASE,
                hasPair
        );
        syncTransientModifier(
                entity,
                Attributes.JUMP_STRENGTH,
                LatexCatsuitItem.PAIR_JUMP_MODIFIER_ID,
                LatexCatsuitItem.PAIR_JUMP_STRENGTH_BONUS,
                AttributeModifier.Operation.ADD_VALUE,
                hasPair
        );

        // Subtle sprint squeak cue on cooldown when wearing catsuit
        if (catsuitPieces > 0 && entity.isSprinting() && entity.onGround()) {
            TickCooldownState state = getOrCreateState(entity);
            if (gameTime - state.lastSqueakTick >= LatexCatsuitItem.SQUEAK_COOLDOWN_TICKS) {
                state.lastSqueakTick = gameTime;
                float pitch = 0.92f + level.getRandom().nextFloat() * 0.16f;
                level.playSound(
                        null,
                        entity.getX(),
                        entity.getY(),
                        entity.getZ(),
                        ModSounds.LATEX_SQUEAK.get(),
                        SoundSource.PLAYERS,
                        0.16f,
                        pitch
                );
            }
        }

        // Harness + Collar attachment stability synergy
        boolean synergy = WearableHelper.hasHarnessCollarSynergy(entity);
        syncTransientModifier(
                entity,
                Attributes.KNOCKBACK_RESISTANCE,
                LatexHarnessItem.COLLAR_SYNERGY_KB_ID,
                LatexHarnessItem.COLLAR_SYNERGY_KNOCKBACK_BONUS,
                AttributeModifier.Operation.ADD_VALUE,
                synergy
        );
        syncTransientModifier(
                entity,
                Attributes.ARMOR_TOUGHNESS,
                LatexHarnessItem.COLLAR_SYNERGY_TOUGHNESS_ID,
                LatexHarnessItem.COLLAR_SYNERGY_TOUGHNESS_BONUS,
                AttributeModifier.Operation.ADD_VALUE,
                synergy
        );

        UUID uuid = entity.getUUID();
        if (hasPair || synergy) {
            if (!ENTITIES_WITH_MODIFIERS.contains(uuid)) {
                ENTITIES_WITH_MODIFIERS.add(uuid);
            }
        } else if (!ENTITIES_WITH_MODIFIERS.isEmpty()) {
            ENTITIES_WITH_MODIFIERS.remove(uuid);
        }
    }

    private static void tickBootsWaterSlide(LivingEntity entity) {
        if (!entity.isInWater() || !entity.isSprinting()) {
            return;
        }
        if (!WearableHelper.isWearingLatexBoots(entity)) {
            return;
        }
        Vec3 look = entity.getLookAngle();
        double horizLen = Math.hypot(look.x, look.z);
        if (horizLen < 1.0e-4) {
            return;
        }
        double nx = look.x / horizLen;
        double nz = look.z / horizLen;
        Vec3 vel = entity.getDeltaMovement();
        double nextX = vel.x + nx * LatexBootsItem.WATER_SLIDE_ACCEL;
        double nextZ = vel.z + nz * LatexBootsItem.WATER_SLIDE_ACCEL;
        double speed = Math.hypot(nextX, nextZ);
        if (speed > LatexBootsItem.WATER_SLIDE_MAX_SPEED) {
            double scale = LatexBootsItem.WATER_SLIDE_MAX_SPEED / speed;
            nextX *= scale;
            nextZ *= scale;
        }
        entity.setDeltaMovement(nextX, vel.y, nextZ);
        if (!entity.level().isClientSide()) {
            entity.syncVelocity = true;
        }
    }

    private static void tickHeelsClick(LivingEntity entity, Level level, long gameTime) {
        if (!entity.onGround() || entity.isShiftKeyDown() || !WearableHelper.isWearingLatexHeels(entity)) {
            return;
        }
        Vec3 vel = entity.getDeltaMovement();
        double horizSpeedSq = vel.x * vel.x + vel.z * vel.z;
        if (horizSpeedSq < LatexHeelsItem.HEEL_CLICK_MIN_HORIZONTAL_SPEED_SQ) {
            return;
        }
        TickCooldownState state = getOrCreateState(entity);
        int interval = LatexHeelsItem.getHeelClickInterval(entity.isSprinting());
        if (gameTime - state.lastHeelClickTick < interval) {
            return;
        }
        BlockPos belowPos = entity.getBlockPosBelowThatAffectsMyMovement();
        BlockState belowState = level.getBlockState(belowPos);
        if (!LatexHeelsItem.isHardBlockForHeelClick(belowState)) {
            return;
        }
        state.lastHeelClickTick = gameTime;
        state.heelAlternate = !state.heelAlternate;
        float pitch = state.heelAlternate ? 1.05f : 0.95f;
        level.playSound(
                null,
                entity.getX(),
                entity.getY(),
                entity.getZ(),
                ModSounds.HEEL_CLICK.get(),
                SoundSource.PLAYERS,
                0.28f,
                pitch
        );
    }

    private static void onMobEffectApplicable(MobEffectEvent.Applicable event) {
        LivingEntity entity = event.getEntity();
        if (entity.level().isClientSide()) {
            return;
        }
        MobEffectInstance instance = event.getEffectInstance();
        if (instance == null || !GasMaskItem.isImmuneEffect(instance.getEffect())) {
            return;
        }
        Optional<ItemStack> maskOpt = WearableHelper.getEquippedGasMask(entity);
        if (maskOpt.isPresent() && GasMaskItem.hasActiveFilter(maskOpt.get())) {
            event.setResult(MobEffectEvent.Applicable.Result.DO_NOT_APPLY);
            GasMaskItem.consumeFilterCharge(maskOpt.get(), GasMaskItem.DEBUFF_CLEANSE_DRAIN);
        }
    }

    /**
     * Composed with {@code LatexCombatSynergyHandler}'s {@code 0.65f} boots shock-absorb so net
     * {@code latex_boots} fall damage is {@code 0.77f * 0.65f = ~0.50f} (-50% total).
     */
    private static final float BOOTS_COMPOSED_FALL_MULTIPLIER = 0.77f;

    private static void onLivingFall(LivingFallEvent event) {
        LivingEntity entity = event.getEntity();
        if (entity.level().isClientSide()) {
            return;
        }
        boolean wearingBoots = WearableHelper.isWearingLatexBoots(entity);
        boolean wearingHeels = !wearingBoots && WearableHelper.isWearingLatexHeels(entity);
        float mult = wearingBoots
                ? BOOTS_COMPOSED_FALL_MULTIPLIER
                : WearableHelper.computeFallDamageMultiplier(false, wearingHeels);
        if (mult < 1.0f) {
            event.setDamageMultiplier(event.getDamageMultiplier() * mult);
        }
    }

    private static void onLivingIncomingDamage(LivingIncomingDamageEvent event) {
        LivingEntity defender = event.getEntity();
        if (defender.level().isClientSide()) {
            return;
        }
        DamageSource source = event.getSource();
        int catsuitPieces = WearableHelper.countCatsuitPieces(defender);
        int rubberSteelPieces = WearableHelper.countRubberSteelPieces(defender);

        // Electrical / lightning shock insulation
        if ((catsuitPieces > 0 || rubberSteelPieces > 0)
                && (source.is(DamageTypeTags.IS_LIGHTNING) || source.is(DamageTypes.LIGHTNING_BOLT))) {
            float mult = WearableHelper.computeLightningDamageMultiplier(catsuitPieces, rubberSteelPieces);
            event.setAmount(event.getAmount() * mult);
        }

        // Rubber-steel melee elastic knockback rebound
        if (rubberSteelPieces >= RubberSteelArmorItem.REBOUND_MIN_PIECES
                && source.getDirectEntity() instanceof LivingEntity attacker
                && attacker != defender
                && !source.is(DamageTypeTags.IS_PROJECTILE)) {
            long gameTime = defender.level().getGameTime();
            TickCooldownState state = getOrCreateState(defender);
            if (gameTime - state.lastReboundTick >= RubberSteelArmorItem.REBOUND_COOLDOWN_TICKS) {
                state.lastReboundTick = gameTime;
                double strength = RubberSteelArmorItem.computeReboundStrength(rubberSteelPieces);
                double dx = attacker.getX() - defender.getX();
                double dz = attacker.getZ() - defender.getZ();
                double dist = Math.hypot(dx, dz);
                if (dist > 1.0e-4) {
                    attacker.push((dx / dist) * strength, 0.24, (dz / dist) * strength);
                    attacker.syncVelocity = true;
                    defender.level().playSound(
                            null,
                            defender.getX(),
                            defender.getY(),
                            defender.getZ(),
                            ModSounds.RUBBER_BOUNCE.get(),
                            SoundSource.PLAYERS,
                            0.35f,
                            1.15f
                    );
                }
            }
        }
    }

    /**
     * Applies stiletto stomp knockback on critical hits while wearing {@code latex_heels}.
     * Piercing crit multiplier (+15%) and {@code HEEL_CLICK} sound/sparks are owned by
     * {@code LatexCombatSynergyHandler} to prevent double-dipping.
     */
    private static void onCriticalHit(CriticalHitEvent event) {
        if (!event.isCriticalHit()) {
            return;
        }
        Player attacker = event.getEntity();
        if (attacker.level().isClientSide() || !WearableHelper.isWearingLatexHeels(attacker)) {
            return;
        }
        if (event.getTarget() instanceof LivingEntity target) {
            double dx = target.getX() - attacker.getX();
            double dz = target.getZ() - attacker.getZ();
            double dist = Math.hypot(dx, dz);
            double nx = dist > 1.0e-4 ? dx / dist : attacker.getLookAngle().x;
            double nz = dist > 1.0e-4 ? dz / dist : attacker.getLookAngle().z;
            target.push(
                    nx * LatexHeelsItem.STOMP_KNOCKBACK_HORIZONTAL,
                    LatexHeelsItem.STOMP_KNOCKBACK_VERTICAL,
                    nz * LatexHeelsItem.STOMP_KNOCKBACK_HORIZONTAL
            );
            target.syncVelocity = true;
        }
    }

    private static void onAnvilUpdate(AnvilUpdateEvent event) {
        ItemStack left = event.getLeft();
        ItemStack right = event.getRight();
        if (left.isEmpty() || right.isEmpty()) {
            return;
        }

        // Anvil filter recharge: gas_mask / tactical_gas_mask + filter_cartridge
        if (left.getItem() instanceof GasMaskItem && GasMaskItem.isFilterCartridge(right)) {
            int current = GasMaskItem.getFilterCharge(left);
            int max = GasMaskItem.getMaxFilterCharge(left);
            if (current < max) {
                ItemStack out = left.copyWithCount(1);
                GasMaskItem.rechargeFilter(out, 1);
                int renameCost = applyAnvilRename(out, event.getName());
                event.setOutput(out);
                event.setXpCost(1 + renameCost);
                event.setMaterialCost(1);
                return;
            }
        }

        // Direct fallback anvil repair by canonical item ID (works even if repair tags are overridden)
        if (left.isDamageableItem() && left.getDamageValue() > 0) {
            Identifier rightId = BuiltInRegistries.ITEM.getKey(right.getItem());
            boolean validRubberSteelRepair = left.getItem() instanceof RubberSteelArmorItem
                    && ModIds.MOD_ID.equals(rightId.getNamespace())
                    && ModIds.RUBBER_STEEL_INGOT.equals(rightId.getPath());
            boolean validLatexRepair = left.getItem() instanceof LatexWearableArmorItem
                    && ModIds.MOD_ID.equals(rightId.getNamespace())
                    && (ModIds.LATEX_SHEET.equals(rightId.getPath())
                            || ModIds.VULCANIZED_RUBBER.equals(rightId.getPath()));
            if (validRubberSteelRepair || validLatexRepair) {
                int repairPerItem = Math.max(1, left.getMaxDamage() / 4);
                int needed = Math.min(right.getCount(), (left.getDamageValue() + repairPerItem - 1) / repairPerItem);
                if (needed > 0) {
                    ItemStack out = left.copyWithCount(1);
                    out.setDamageValue(Math.max(0, left.getDamageValue() - needed * repairPerItem));
                    int renameCost = applyAnvilRename(out, event.getName());
                    event.setOutput(out);
                    event.setXpCost(Math.max(1, needed) + renameCost);
                    event.setMaterialCost(needed);
                }
            }
        }
    }

    private static int applyAnvilRename(ItemStack out, String rawName) {
        if (rawName == null) {
            return 0;
        }
        if (rawName.isBlank()) {
            if (out.has(DataComponents.CUSTOM_NAME)) {
                out.remove(DataComponents.CUSTOM_NAME);
                return 1;
            }
            return 0;
        }
        if (!rawName.equals(out.getHoverName().getString())) {
            out.set(DataComponents.CUSTOM_NAME, Component.literal(rawName));
            return 1;
        }
        return 0;
    }

    private static void syncTransientModifier(
            LivingEntity entity,
            Holder<Attribute> attribute,
            Identifier modifierId,
            double amount,
            AttributeModifier.Operation operation,
            boolean shouldApply
    ) {
        AttributeInstance instance = entity.getAttribute(attribute);
        if (instance == null) {
            return;
        }
        if (shouldApply) {
            if (!instance.hasModifier(modifierId)) {
                instance.addOrUpdateTransientModifier(new AttributeModifier(modifierId, amount, operation));
            }
        } else if (instance.hasModifier(modifierId)) {
            instance.removeModifier(modifierId);
        }
    }

    private static TickCooldownState getOrCreateState(LivingEntity entity) {
        return ENTITY_STATE.computeIfAbsent(entity.getUUID(), id -> new TickCooldownState());
    }

    private static final class TickCooldownState {
        long lastBreathTick = -1000L;
        long lastSqueakTick = -1000L;
        long lastHeelClickTick = -1000L;
        long lastReboundTick = -1000L;
        boolean heelAlternate = false;
    }
}
