package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Boss 10 Signature Weapon: Hydra Queen's Velvet Glaive ({@code latexcraft:hydra_velvet_glaive}),
 * completing the full 10/10 Boss Weapon Pantheon!
 *
 * <p>Forged from {@code hydra_velvet_crown} of the Velvet Abyss Hydra Queen:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 12.0} attack damage, {@code 1.45} attack speed, {@code 1650}
 *       durability, {@code +1.50} reach, fireproof {@link Rarity#EPIC} with epic foil glint.</li>
 *   <li><strong>Right-Click — Tri-Tendril Lash (4.5s CD):</strong> snaps three diverging
 *       bioluminescent velvet tendrils ({@code -24°}, {@code 0°}, {@code +24°}, 10.5m reach,
 *       solid-block-clipped) that lash and snare foes with stacking multi-tendril damage,
 *       Poison II, Slowness II, and inward whip-snare pull. Zero-GC &amp; OpenAL-safe.</li>
 * </ul>
 */
public final class HydraVelvetGlaiveItem extends Item {

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("hydra_velvet_glaive_reach");

    private static final ThreadLocal<BlockPos.MutableBlockPos> RAY_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions VELVET_CRIMSON_DUST =
            new DustParticleOptions(PantheonV8Math.GLAIVE_VELVET_RGB, 1.22F);
    private static final DustParticleOptions ABYSS_CYAN_DUST =
            new DustParticleOptions(PantheonV8Math.GLAIVE_CYAN_RGB, 1.12F);
    private static final DustParticleOptions HYDRA_ORCHID_DUST =
            new DustParticleOptions(PantheonV8Math.GLAIVE_ORCHID_RGB, 1.15F);

    public HydraVelvetGlaiveItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                PantheonV8Math.GLAIVE_DURABILITY,
                PantheonV8Math.GLAIVE_ATTACK_DAMAGE_MODIFIER,
                PantheonV8Math.GLAIVE_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.0F
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                PantheonV8Math.GLAIVE_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                PantheonV8Math.GLAIVE_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                PantheonV8Math.GLAIVE_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        target.addEffect(
                new MobEffectInstance(MobEffects.POISON, PantheonV8Math.GLAIVE_MELEE_POISON_TICKS, 0),
                attacker
        );
        serverLevel.playSound(
                null,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V7_WEAVER_SNARE.get(),
                SoundSource.PLAYERS,
                0.62F,
                1.14F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(VELVET_CRIMSON_DUST, target.getX(), midY, target.getZ(), 4, 0.24, 0.22, 0.24, 0.04);
        serverLevel.sendParticles(ABYSS_CYAN_DUST, target.getX(), midY, target.getZ(), 3, 0.20, 0.18, 0.20, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performTriTendrilLash(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performTriTendrilLash(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle().normalize();
        double ox = eye.x;
        double oy = eye.y - 0.15;
        double oz = eye.z;

        double reach = PantheonV8Math.GLAIVE_LASH_REACH;
        AABB searchBox = new AABB(
                ox - reach, oy - 3.5, oz - reach,
                ox + reach, oy + 3.5, oz + reach
        );
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                searchBox,
                living -> isValidHydraTarget(living, player)
        );

        // Precompute the 3 tendril ray directions & clipped lengths (stack-local primitive arrays, zero box/Vec3 allocs)
        double[] dirX = new double[3];
        double[] dirY = new double[3];
        double[] dirZ = new double[3];
        double[] clippedLen = new double[3];
        for (int t = 0; t < 3; t++) {
            double yawOff = PantheonV8Math.GLAIVE_TENDRIL_ANGLES_RAD[t];
            double cos = Math.cos(yawOff);
            double sin = Math.sin(yawOff);
            double dx = look.x * cos - look.z * sin;
            double dy = look.y;
            double dz = look.x * sin + look.z * cos;
            double invLen = 1.0 / Math.max(1.0e-5, Math.sqrt(dx * dx + dy * dy + dz * dz));
            dirX[t] = dx * invLen;
            dirY[t] = dy * invLen;
            dirZ[t] = dz * invLen;
            clippedLen[t] = traceSolidTendrilLength(level, ox, oy, oz, dirX[t], dirY[t], dirZ[t], reach);
        }

        // Apply lash hits (multi-tendril hits stack cleanly at close/mid range)
        int lashedTargets = 0;
        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            double halfW = target.getBbWidth() * 0.5;
            int hits = 0;
            for (int t = 0; t < 3; t++) {
                if (PantheonV8Math.isTargetInTendrilCorridor(
                        ox, oy, oz, dirX[t], dirY[t], dirZ[t], clippedLen[t], tx, ty, tz, halfW)) {
                    hits++;
                }
            }
            if (hits == 0) {
                continue;
            }
            float dmg = PantheonV8Math.computeHydraLashDamage(hits);
            if (!target.hurtServer(level, level.damageSources().playerAttack(player), dmg)) {
                continue;
            }
            target.addEffect(
                    new MobEffectInstance(MobEffects.POISON, PantheonV8Math.GLAIVE_LASH_POISON_TICKS, 1),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, PantheonV8Math.GLAIVE_LASH_SLOWNESS_TICKS, 1),
                    player
            );
            // Inward velvet-tendril snare pull toward player
            double pullDx = ox - tx;
            double pullDz = oz - tz;
            double pullDist = Math.hypot(pullDx, pullDz);
            if (pullDist > 1.8) {
                double pullSpeed = PantheonV8Math.computeHydraSnarePullSpeed(
                        target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE));
                Vec3 cur = target.getDeltaMovement();
                target.setDeltaMovement(
                        cur.x * 0.35 + (pullDx / pullDist) * pullSpeed,
                        Math.max(cur.y, 0.24),
                        cur.z * 0.35 + (pullDz / pullDist) * pullSpeed
                );
                target.needsSync = true;
                if (target instanceof ServerPlayer serverPlayer) {
                    serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
                }
            }
            lashedTargets++;
        }

        // Zero-GC tri-tendril sinusoidal whip trails
        if (level.hasNearbyAlivePlayer(ox, oy, oz, 64.0)) {
            for (int t = 0; t < 3; t++) {
                DustParticleOptions dust = switch (t) {
                    case 0 -> VELVET_CRIMSON_DUST;
                    case 1 -> ABYSS_CYAN_DUST;
                    default -> HYDRA_ORCHID_DUST;
                };
                double len = clippedLen[t];
                double sideX = -dirZ[t];
                double sideZ = dirX[t];
                int steps = Math.max(4, (int) Math.ceil(len * 1.6));
                for (int s = 1; s <= steps; s++) {
                    double frac = (double) s / steps;
                    double dist = len * frac;
                    double wave = Math.sin(frac * Math.PI * 3.0 + t * 2.1) * 0.26 * (1.0 - frac * 0.35);
                    double px = ox + dirX[t] * dist + sideX * wave;
                    double py = oy + dirY[t] * dist + Math.cos(frac * Math.PI * 2.0 + t) * 0.14;
                    double pz = oz + dirZ[t] * dist + sideZ * wave;
                    level.sendParticles(dust, px, py, pz, 1, 0.04, 0.04, 0.04, 0.01);
                    if (s == steps) {
                        level.sendParticles(ParticleTypes.BUBBLE_POP, px, py, pz, 3, 0.16, 0.16, 0.16, 0.04);
                    }
                }
            }
        }

        // OpenAL-safe audio (<= 1.0F) + cooldown & durability
        level.playSound(
                null,
                ox, oy, oz,
                ModSoundsV2.V7_WEAVER_SNARE.get(),
                SoundSource.PLAYERS,
                0.85F,
                0.96F
        );
        level.playSound(
                null,
                ox, oy, oz,
                ModSoundsV2.V6_BEHEMOTH_WHIRLPOOL.get(),
                SoundSource.PLAYERS,
                0.68F,
                1.24F
        );

        player.getCooldowns().addCooldown(stack, PantheonV8Math.GLAIVE_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        if (!player.getAbilities().instabuild) {
            EquipmentSlot slot = hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
            stack.hurtAndBreak(Math.max(1, Math.min(3, lashedTargets)), player, slot);
        }
    }

    private static double traceSolidTendrilLength(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz,
            double maxReach
    ) {
        BlockPos.MutableBlockPos cursor = RAY_PROBE_POS.get();
        for (double d = 0.75; d <= maxReach; d += 0.65) {
            int bx = Mth.floor(ox + dx * d);
            int by = Mth.floor(oy + dy * d);
            int bz = Mth.floor(oz + dz * d);
            cursor.set(bx, by, bz);
            if (level.isOutsideBuildHeight(cursor) || !level.isLoaded(cursor)) {
                return d;
            }
            if (!level.getBlockState(cursor).getCollisionShape(level, cursor).isEmpty()) {
                return d;
            }
        }
        return maxReach;
    }

    private static boolean isValidHydraTarget(LivingEntity target, Player attacker) {
        if (target == null
                || target == attacker
                || !target.isAlive()
                || target.isSpectator()
                || target.isAlliedTo(attacker)) {
            return false;
        }
        if (target instanceof Player other) {
            return !other.isCreative() && attacker.canHarmPlayer(other);
        }
        if (target instanceof TamableAnimal pet && pet.isOwnedBy(attacker)) {
            return false;
        }
        if (target instanceof Enemy || target.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (target instanceof Mob mob) {
            return mob.getTarget() == attacker || mob.getLastHurtByMob() == attacker;
        }
        return target == attacker.getLastHurtByMob();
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
                "tooltip.latexcraft.hydra_velvet_glaive.lore",
                "Tri-fanged abyssal polearm woven from the Velvet Abyss Hydra Queen's crown."
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.hydra_velvet_glaive.ability",
                "Right-Click — Tri-Tendril Lash (4.5s CD): Snap three 10.5m velvet tendrils inflicting Poison II & inward snare."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.hydra_velvet_glaive.passive",
                "Melee strikes envenom targets with Hydra Poison. Repairable with Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
