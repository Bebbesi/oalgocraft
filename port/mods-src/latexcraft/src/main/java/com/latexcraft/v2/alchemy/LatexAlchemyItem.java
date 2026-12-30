package com.latexcraft.v2.alchemy;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.EnumMap;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUseAnimation;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.Consumable;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

/**
 * Consumable MC 26.4 Dimension Elixir / Delicacy item ({@link ModLatexAlchemyV5}).
 *
 * <p>Uses native MC 26.4 {@link DataComponents#CONSUMABLE} and {@link FoodProperties} for authentic
 * drink/fast-eat animations, bottle return ({@link Items#GLASS_BOTTLE}), and advancement tracking,
 * while applying buffs, healing, debuff cleansing, zero-GC pre-allocated shimmer particles, and
 * sound feedback cleanly on the server inside {@link #finishUsingItem}.
 */
public class LatexAlchemyItem extends Item {

    private static final Identifier V5_ELIXIR_DRINK_ID = ModIdsV2.id("v5_elixir_drink");

    // Pre-allocated static DustParticleOptions per alchemy type (zero per-consume GC allocations)
    private static final EnumMap<LatexAlchemyType, DustParticleOptions> PRIMARY_DUST =
            new EnumMap<>(LatexAlchemyType.class);
    private static final EnumMap<LatexAlchemyType, DustParticleOptions> SECONDARY_DUST =
            new EnumMap<>(LatexAlchemyType.class);

    // Cached vanilla debuff holders cured by luminous_lotus_tea
    private static final List<Holder<MobEffect>> VANILLA_CURED_EFFECTS = List.of(
            MobEffects.SLOWNESS,
            MobEffects.POISON,
            MobEffects.OOZING,
            MobEffects.MINING_FATIGUE,
            MobEffects.WEAKNESS,
            MobEffects.WITHER,
            MobEffects.BLINDNESS,
            MobEffects.DARKNESS
    );

    // Cached LatexCraft debuff identifiers cured by luminous_lotus_tea
    private static final List<Identifier> LATEX_CURED_EFFECT_IDS = List.of(
            ModIdsV2.id(ModIdsV2.GOO_COATED_BLACK),
            ModIdsV2.id(ModIdsV2.GOO_COATED_WHITE),
            ModIdsV2.id(ModIdsV2.RUBBERSCREEN),
            ModIdsV2.id(ModIdsV2.RUBBER_BOUND),
            ModIdsV2.id(ModIdsV2.RUBBER_CAGED)
    );

    static {
        for (LatexAlchemyType t : LatexAlchemyType.values()) {
            PRIMARY_DUST.put(t, new DustParticleOptions(t.primaryRgb(), 0.78F));
            SECONDARY_DUST.put(t, new DustParticleOptions(t.secondaryRgb(), 0.66F));
        }
    }

    private final LatexAlchemyType alchemyType;

    public LatexAlchemyItem(Item.Properties properties, LatexAlchemyType alchemyType) {
        super(properties);
        this.alchemyType = Objects.requireNonNull(alchemyType, "alchemyType must not be null");
    }

    /** Configures MC 26.4 stack size, rarity, food/consumable components, and glass bottle return. */
    public static Item.Properties applyProperties(Item.Properties properties, LatexAlchemyType type) {
        Objects.requireNonNull(type, "type must not be null");
        Item.Properties props = properties
                .stacksTo(type.maxStackSize())
                .rarity(type.rarity());

        Consumable consumable = Consumable.builder()
                .consumeSeconds(type.consumeSeconds())
                .animation(type.isDrinkable() ? ItemUseAnimation.DRINK : ItemUseAnimation.EAT)
                .sound(type.isDrinkable() ? SoundEvents.GENERIC_DRINK : SoundEvents.GENERIC_EAT)
                .hasConsumeParticles(!type.isDrinkable())
                .build();

        if (type.nutrition() > 0) {
            FoodProperties food = new FoodProperties.Builder()
                    .nutrition(type.nutrition())
                    .saturationModifier(type.saturationModifier())
                    .alwaysEdible()
                    .build();
            props = props.food(food, consumable);
        } else {
            props = props.component(DataComponents.CONSUMABLE, consumable);
        }

        if (type.isDrinkable()) {
            props = props.usingConvertsTo(Items.GLASS_BOTTLE);
        }
        return props;
    }

    public LatexAlchemyType getAlchemyType() {
        return alchemyType;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return alchemyType.hasFoil() || super.isFoil(stack);
    }

    @Override
    public ItemStack finishUsingItem(ItemStack stack, Level level, LivingEntity entity) {
        ItemStack result = super.finishUsingItem(stack, level, entity);
        if (!level.isClientSide() && level instanceof ServerLevel serverLevel && entity.isAlive()) {
            applyConsumptionEffects(serverLevel, entity, alchemyType);
        }
        return result;
    }

    /** Applies buffs, healing, debuff cleansing, particles, and elixir SFX on the server. */
    public static void applyConsumptionEffects(
            ServerLevel level,
            LivingEntity entity,
            LatexAlchemyType type
    ) {
        switch (type) {
            case ELIXIR_VELVET_SWIFTNESS -> {
                applyOrUpgrade(entity, MobEffects.SPEED, 3 * 60 * 20, 1);
                applyOrUpgrade(entity, MobEffects.JUMP_BOOST, 3 * 60 * 20, 1);
            }
            case ELIXIR_ABYSSAL_DEPTHS -> {
                applyOrUpgrade(entity, MobEffects.WATER_BREATHING, 4 * 60 * 20, 0);
                applyOrUpgrade(entity, MobEffects.NIGHT_VISION, 4 * 60 * 20, 0);
            }
            case ELIXIR_OBSIDIAN_AEGIS -> {
                applyOrUpgrade(entity, MobEffects.RESISTANCE, 2 * 60 * 20, 1);
                applyOrUpgrade(entity, MobEffects.ABSORPTION, 2 * 60 * 20, 1);
            }
            case ELIXIR_SERAPH_LEVITATION -> {
                applyOrUpgrade(entity, MobEffects.SLOW_FALLING, 2 * 60 * 20, 0);
                applyOrUpgrade(entity, MobEffects.REGENERATION, 2 * 60 * 20, 1);
            }
            case CANDIED_RESIN_AMBER -> applyOrUpgrade(entity, MobEffects.HASTE, 60 * 20, 0);
            case LUMINOUS_LOTUS_TEA -> {
                cureNegativeEffects(entity);
                float heal = LatexAlchemyMath.computeEffectiveHeal(
                        entity.getHealth(), entity.getMaxHealth(), type.healAmount());
                if (heal > 0.0F) {
                    entity.heal(heal);
                }
            }
        }

        spawnConsumeShimmer(level, entity, type);
        playConsumeSfx(level, entity, type);
    }

    private static void applyOrUpgrade(
            LivingEntity entity,
            Holder<MobEffect> effect,
            int durationTicks,
            int amplifier
    ) {
        MobEffectInstance existing = entity.getEffect(effect);
        int curAmp = existing != null ? existing.getAmplifier() : -1;
        int curDur = existing != null ? existing.getDuration() : -1;
        if (LatexAlchemyMath.shouldApplyOrUpgradeEffect(curAmp, curDur, amplifier, durationTicks)) {
            entity.addEffect(new MobEffectInstance(effect, durationTicks, amplifier, false, true, true));
        }
    }

    private static void cureNegativeEffects(LivingEntity entity) {
        for (Holder<MobEffect> vanillaDebuff : VANILLA_CURED_EFFECTS) {
            if (entity.hasEffect(vanillaDebuff)) {
                entity.removeEffect(vanillaDebuff);
            }
        }
        for (Identifier latexDebuffId : LATEX_CURED_EFFECT_IDS) {
            Optional<Holder.Reference<MobEffect>> holder = BuiltInRegistries.MOB_EFFECT.get(latexDebuffId);
            if (holder.isPresent() && entity.hasEffect(holder.get())) {
                entity.removeEffect(holder.get());
            }
        }
    }

    private static void spawnConsumeShimmer(ServerLevel level, LivingEntity entity, LatexAlchemyType type) {
        double cx = entity.getX();
        double cy = entity.getY() + entity.getBbHeight() * 0.55;
        double cz = entity.getZ();
        DustParticleOptions p1 = PRIMARY_DUST.get(type);
        DustParticleOptions p2 = SECONDARY_DUST.get(type);
        if (p1 != null) {
            level.sendParticles(p1, cx, cy, cz, 10, 0.32, 0.38, 0.32, 0.02);
        }
        if (p2 != null) {
            level.sendParticles(p2, cx, cy + 0.12, cz, 8, 0.28, 0.34, 0.28, 0.02);
        }
        if (type == LatexAlchemyType.LUMINOUS_LOTUS_TEA) {
            level.sendParticles(ParticleTypes.HEART, cx, cy + 0.35, cz, 4, 0.30, 0.22, 0.30, 0.02);
        } else {
            level.sendParticles(ParticleTypes.END_ROD, cx, cy + 0.20, cz, 5, 0.24, 0.28, 0.24, 0.02);
        }
    }

    private static void playConsumeSfx(ServerLevel level, LivingEntity entity, LatexAlchemyType type) {
        if (!type.isDrinkable()) {
            level.playSound(null, entity.getX(), entity.getY(), entity.getZ(),
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.PLAYERS, 0.45F, 1.32F);
            return;
        }
        SoundEvent elixirSound = BuiltInRegistries.SOUND_EVENT.getOptional(V5_ELIXIR_DRINK_ID)
                .orElseGet(ModSoundsV2.GOO_HEAL_PULSE);
        float pitch = type == LatexAlchemyType.LUMINOUS_LOTUS_TEA ? 1.18F : 1.02F;
        level.playSound(null, entity.getX(), entity.getY(), entity.getZ(),
                elixirSound, SoundSource.PLAYERS, 0.72F, pitch);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        tooltipAdder.accept(Component.translatableWithFallback(
                alchemyType.loreKey(),
                alchemyType.fallbackLore()
        ).withStyle(alchemyType.loreColor(), ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                alchemyType.effectKey(),
                alchemyType.fallbackEffect()
        ).withStyle(alchemyType.effectColor()));
    }
}
