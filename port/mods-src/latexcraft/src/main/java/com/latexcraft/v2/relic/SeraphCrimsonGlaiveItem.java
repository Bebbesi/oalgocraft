package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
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
 * Signature Boss Weapon 4: Seraph Crimson Glaive ({@code latexcraft:seraph_crimson_glaive}).
 *
 * <p>Forged from the {@code crimson_seraph_halo} trophy dropped by the Crimson Seraph Hydra:
 * <ul>
 *   <li>Melee stats: {@code 10.5} total attack damage ({@code 1.0} base + {@code 9.5} weapon
 *       modifier), {@code 1.6} attack speed ({@code 4.0 - 2.4}), {@code 1400} durability,
 *       {@code +0.75} polearm reach, fireproof {@link Rarity#EPIC}.</li>
 *   <li>Right-click <b>Seraphic Gale Dash</b> ({@code 4s} / {@code 80}-tick cooldown): graceful
 *       forward aerial dash with crimson wing-gust AoE damage &amp; knockback, {@code 3s} Slow
 *       Falling, and swept crimson feather/ember bursts.</li>
 * </ul>
 */
public class SeraphCrimsonGlaiveItem extends Item {

    public static final String ITEM_ID = "seraph_crimson_glaive";

    /** Total attack damage = 1.0 player base + 9.5 weapon modifier = 10.5. */
    public static final float TOTAL_ATTACK_DAMAGE = 10.5F;
    public static final float ATTACK_DAMAGE_MODIFIER = 9.5F;

    /** Total attack speed = 4.0 player base - 2.4 weapon modifier = 1.6. */
    public static final float TOTAL_ATTACK_SPEED = 1.6F;
    public static final float ATTACK_SPEED_MODIFIER = -2.4F;

    public static final int DURABILITY = 1_400;
    public static final double POLEARM_REACH_BONUS = 0.75;
    public static final double SWEEPING_RATIO_BONUS = 0.35;

    /** Right-click Seraphic Gale Dash tuning. */
    public static final int GALE_DASH_COOLDOWN_TICKS = 80; // 4 seconds
    public static final int SLOW_FALLING_DURATION_TICKS = 60; // 3 seconds
    public static final double DASH_HORIZONTAL_SPEED = 1.42;
    public static final double DASH_VERTICAL_MIN = 0.28;
    public static final double DASH_VERTICAL_MAX = 0.76;
    public static final double WING_GUST_RADIUS = 5.2;
    public static final float WING_GUST_DAMAGE = 7.5F;
    public static final double WING_GUST_KNOCKBACK = 1.05;
    public static final float WING_GUST_IGNITE_SECONDS = 2.0F;

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("seraph_crimson_glaive_reach");
    public static final Identifier SWEEPING_MODIFIER_ID = ModIdsV2.id("seraph_crimson_glaive_sweeping");

    private static final DustParticleOptions CRIMSON_FEATHER_DUST =
            new DustParticleOptions(0xE82452, 1.20F);
    private static final DustParticleOptions GOLD_HALO_DUST =
            new DustParticleOptions(0xFFB84D, 1.00F);

    public SeraphCrimsonGlaiveItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                DURABILITY,
                ATTACK_DAMAGE_MODIFIER,
                ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.5F
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                POLEARM_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.SWEEPING_DAMAGE_RATIO,
                        new AttributeModifier(
                                SWEEPING_MODIFIER_ID,
                                SWEEPING_RATIO_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    /** Pure-Java 3D vector record for unit-testable dash and knockback kinematics. */
    public record MotionVector(double x, double y, double z) {
        public double horizontalLength() {
            return Math.hypot(x, z);
        }

        public boolean isFinite() {
            return Double.isFinite(x) && Double.isFinite(y) && Double.isFinite(z);
        }
    }

    /**
     * Computes the graceful aerial dash velocity from a player's look direction, clamping vertical
     * lift into {@code [DASH_VERTICAL_MIN, DASH_VERTICAL_MAX]} and sanitizing degenerate/NaN inputs.
     */
    public static MotionVector computeDashVelocity(double lookX, double lookY, double lookZ) {
        double lx = Double.isFinite(lookX) ? lookX : 0.0;
        double ly = Double.isFinite(lookY) ? lookY : 0.0;
        double lz = Double.isFinite(lookZ) ? lookZ : 1.0;

        double horizLen = Math.hypot(lx, lz);
        double dirX;
        double dirZ;
        if (horizLen < 1.0e-5) {
            dirX = 0.0;
            dirZ = 1.0;
        } else {
            dirX = lx / horizLen;
            dirZ = lz / horizLen;
        }

        double vx = dirX * DASH_HORIZONTAL_SPEED;
        double vz = dirZ * DASH_HORIZONTAL_SPEED;
        double vy = Math.clamp(ly * 0.65 + 0.42, DASH_VERTICAL_MIN, DASH_VERTICAL_MAX);
        return new MotionVector(vx, vy, vz);
    }

    /**
     * Computes radial outward wing-gust knockback impulse scaled cleanly by the victim's
     * {@code knockbackResistance} in {@code [0..1]}.
     */
    public static MotionVector computeWingGustKnockback(double dx, double dz, double knockbackResistance) {
        double rx = Double.isFinite(dx) ? dx : 0.0;
        double rz = Double.isFinite(dz) ? dz : 0.0;
        double kbResist = Math.clamp(Double.isFinite(knockbackResistance) ? knockbackResistance : 0.0, 0.0, 1.0);
        double scale = Math.max(0.15, 1.0 - kbResist);

        double dist = Math.hypot(rx, rz);
        double nx = dist > 1.0e-4 ? rx / dist : 0.0;
        double nz = dist > 1.0e-4 ? rz / dist : 1.0;

        return new MotionVector(
                nx * WING_GUST_KNOCKBACK * scale,
                0.38 * scale,
                nz * WING_GUST_KNOCKBACK * scale
        );
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }

        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(
                ParticleTypes.SWEEP_ATTACK,
                target.getX(),
                midY,
                target.getZ(),
                1,
                0.0,
                0.0,
                0.0,
                0.0
        );
        serverLevel.sendParticles(
                CRIMSON_FEATHER_DUST,
                target.getX(),
                midY,
                target.getZ(),
                6,
                0.32,
                0.24,
                0.32,
                0.04
        );
        serverLevel.sendParticles(
                GOLD_HALO_DUST,
                target.getX(),
                midY + 0.15,
                target.getZ(),
                4,
                0.26,
                0.20,
                0.26,
                0.03
        );
        serverLevel.sendParticles(
                ParticleTypes.FLAME,
                target.getX(),
                midY,
                target.getZ(),
                3,
                0.22,
                0.18,
                0.22,
                0.03
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            performSeraphicGaleDash(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performSeraphicGaleDash(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 origin = player.position();
        Vec3 look = player.getLookAngle();
        MotionVector dash = computeDashVelocity(look.x, look.y, look.z);

        // Apply aerial seraphic dash impulse & sync immediately to dedicated-server clients
        player.setDeltaMovement(dash.x(), dash.y(), dash.z());
        player.resetFallDistance();
        player.needsSync = true;
        if (player instanceof ServerPlayer serverPlayer) {
            serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
        }

        // Grant 3s graceful Slow Falling glide
        player.addEffect(new MobEffectInstance(
                MobEffects.SLOW_FALLING,
                SLOW_FALLING_DURATION_TICKS,
                0,
                false,
                true,
                true
        ));

        // Swept crimson wing-gust AoE knockback & damage around launch & forward dash path
        Vec3 forwardCenter = origin.add(dash.x() * 1.6, 0.5, dash.z() * 1.6);
        AABB gustBox = new AABB(origin, forwardCenter).inflate(WING_GUST_RADIUS, 2.5, WING_GUST_RADIUS);
        List<LivingEntity> victims = level.getEntitiesOfClass(
                LivingEntity.class,
                gustBox,
                entity -> isValidGaleTarget(player, entity)
        );

        for (LivingEntity victim : victims) {
            double distSq = victim.position().distanceToSqr(origin);
            double fwdDistSq = victim.position().distanceToSqr(forwardCenter);
            double maxSq = WING_GUST_RADIUS * WING_GUST_RADIUS;
            if (distSq > maxSq && fwdDistSq > maxSq) {
                continue;
            }
            if (victim.hurtServer(level, level.damageSources().playerAttack(player), WING_GUST_DAMAGE)) {
                victim.igniteForSeconds(WING_GUST_IGNITE_SECONDS);
                double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                MotionVector push = computeWingGustKnockback(
                        victim.getX() - origin.x,
                        victim.getZ() - origin.z,
                        kbRes
                );
                Vec3 cur = victim.getDeltaMovement();
                victim.setDeltaMovement(
                        cur.x * 0.35 + push.x(),
                        Math.max(cur.y, push.y()),
                        cur.z * 0.35 + push.z()
                );
                victim.needsSync = true;
                if (victim instanceof ServerPlayer spVictim) {
                    spVictim.connection.send(new ClientboundSetEntityMotionPacket(spVictim));
                }
            }
        }

        // Signature wing-gust & seraphic chime audio
        level.playSound(
                null,
                origin.x,
                origin.y + 1.0,
                origin.z,
                ModSoundsV2.SWOOPER_SWOOP.get(),
                SoundSource.PLAYERS,
                1.05F,
                1.18F + level.getRandom().nextFloat() * 0.14F
        );
        level.playSound(
                null,
                origin.x,
                origin.y + 1.0,
                origin.z,
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                SoundSource.PLAYERS,
                0.78F,
                1.26F
        );

        // Twin swept crimson seraph wing-arc & ember particle burst
        spawnWingGustParticles(level, origin, dash);

        stack.hurtAndBreak(2, player, slotForHand(hand));
        player.awardStat(Stats.ITEM_USED.get(this));
        player.getCooldowns().addCooldown(stack, GALE_DASH_COOLDOWN_TICKS);
    }

    private static boolean isValidGaleTarget(Player wielder, LivingEntity candidate) {
        if (candidate == null
                || candidate == wielder
                || !candidate.isAlive()
                || candidate.isSpectator()
                || candidate.isAlliedTo(wielder)) {
            return false;
        }
        if (candidate instanceof Player otherPlayer) {
            return !otherPlayer.isCreative() && wielder.canHarmPlayer(otherPlayer);
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
            return false;
        }
        if (candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (candidate instanceof Mob mob
                && (mob.getTarget() == wielder || mob.getLastHurtByMob() == wielder)) {
            return true;
        }
        return candidate == wielder.getLastHurtByMob();
    }

    private static void spawnWingGustParticles(ServerLevel level, Vec3 origin, MotionVector dash) {
        double hLen = Math.max(1.0e-4, dash.horizontalLength());
        double fwdX = dash.x() / hLen;
        double fwdZ = dash.z() / hLen;
        double rightX = -fwdZ;
        double rightZ = fwdX;
        double baseY = origin.y + 1.05;

        level.sendParticles(ParticleTypes.GUST, origin.x, baseY, origin.z, 1, 0.0, 0.0, 0.0, 0.0);

        // Twin sweeping seraphic wing arcs fanning outward left and right
        for (int side : new int[]{-1, 1}) {
            for (int step = 1; step <= 6; step++) {
                double frac = step / 6.0;
                double span = 0.65 + frac * 2.25;
                double back = -0.35 - frac * 1.15;
                double lift = Math.sin(frac * Math.PI) * 0.95;

                double px = origin.x + rightX * side * span + fwdX * back;
                double py = baseY + lift;
                double pz = origin.z + rightZ * side * span + fwdZ * back;

                level.sendParticles(
                        (step % 2 == 0) ? GOLD_HALO_DUST : CRIMSON_FEATHER_DUST,
                        px,
                        py,
                        pz,
                        2,
                        0.08,
                        0.08,
                        0.08,
                        0.03
                );
                if (step % 2 == 1) {
                    level.sendParticles(ParticleTypes.FLAME, px, py, pz, 1, 0.06, 0.06, 0.06, 0.02);
                }
            }
        }

        level.sendParticles(
                ParticleTypes.CRIMSON_SPORE,
                origin.x,
                baseY + 0.2,
                origin.z,
                10,
                0.85,
                0.45,
                0.85,
                0.04
        );
    }

    private static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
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
                "tooltip.latexcraft.seraph_crimson_glaive.lore",
                "Forged from the Crimson Seraph Hydra's blazing halo and rose-crystal steel."
        ).withStyle(ChatFormatting.RED, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.seraph_crimson_glaive.ability",
                "Right-click — Seraphic Gale Dash: aerial wing-gust dash, AoE knockback & 3s Slow Falling (4s cooldown)."
        ).withStyle(ChatFormatting.GOLD));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.seraph_crimson_glaive.passive",
                "Extended polearm reach (+0.75) with blazing crimson ember slashes."
        ).withStyle(ChatFormatting.GRAY));
    }
}
