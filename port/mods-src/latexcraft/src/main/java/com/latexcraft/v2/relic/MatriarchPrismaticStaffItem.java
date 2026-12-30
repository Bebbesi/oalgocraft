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
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Boss 8 Signature Weapon: Matriarch's Prismatic Staff ({@code latexcraft:matriarch_prismatic_staff}).
 *
 * <p>Forged from the {@code matriarch_prismatic_crown} of the Prismatic Geode Matriarch, completing
 * the 8/8 Boss Weapon Pantheon:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 10.5} attack damage, {@code 1.5} attack speed, {@code 1600}
 *       durability, {@code +1.25} reach, fireproof {@link Rarity#EPIC} with epic foil glint.</li>
 *   <li><strong>Right-Click — Prismatic Refracted Beam &amp; Crystal-Spike Ring (4.5s CD):</strong>
 *       fires an 18-block solid-clipped piercing prismatic beam ({@code indirectMagic} damage +
 *       Glowing) that detonates a 4.8-block ground Crystal-Spike Ring eruption at its terminus
 *       (radial magic damage + upward spike launch + Slowness II), zero-GC with chunk-loaded ray
 *       probing and custom {@link ModSoundsV2#V6_MATRIARCH_BEAM} /
 *       {@link ModSoundsV2#V6_MATRIARCH_SPIKES} audio.</li>
 * </ul>
 */
public final class MatriarchPrismaticStaffItem extends Item {
    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("matriarch_prismatic_staff_reach");

    private static final ThreadLocal<BlockPos.MutableBlockPos> RAY_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions PRISM_AMETHYST_DUST =
            new DustParticleOptions(MatriarchPrismaticStaffMath.PRISM_AMETHYST_RGB, 1.25F);
    private static final DustParticleOptions PRISM_CYAN_DUST =
            new DustParticleOptions(MatriarchPrismaticStaffMath.PRISM_CYAN_RGB, 1.10F);
    private static final DustParticleOptions PRISM_ROSE_DUST =
            new DustParticleOptions(MatriarchPrismaticStaffMath.PRISM_ROSE_RGB, 1.15F);

    public MatriarchPrismaticStaffItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                MatriarchPrismaticStaffMath.DURABILITY,
                MatriarchPrismaticStaffMath.ATTACK_DAMAGE_MODIFIER,
                MatriarchPrismaticStaffMath.ATTACK_SPEED_MODIFIER,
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
                                MatriarchPrismaticStaffMath.ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                MatriarchPrismaticStaffMath.ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                MatriarchPrismaticStaffMath.REACH_BONUS,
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
                new MobEffectInstance(MobEffects.GLOWING, MatriarchPrismaticStaffMath.MELEE_GLOWING_TICKS, 0),
                attacker
        );
        serverLevel.playSound(
                null,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(),
                SoundSource.PLAYERS,
                0.68F,
                1.24F + serverLevel.getRandom().nextFloat() * 0.16F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(PRISM_AMETHYST_DUST, target.getX(), midY, target.getZ(), 4, 0.24, 0.22, 0.24, 0.04);
        serverLevel.sendParticles(PRISM_CYAN_DUST, target.getX(), midY, target.getZ(), 3, 0.20, 0.18, 0.20, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            firePrismaticBeamAndSpikeRing(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void firePrismaticBeamAndSpikeRing(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle().normalize();
        double ox = eye.x;
        double oy = eye.y - 0.12;
        double oz = eye.z;
        double dx = look.x;
        double dy = look.y;
        double dz = look.z;

        // 1. Chunk-loaded & solid-block-clipped 18-block ray march using ThreadLocal MutableBlockPos
        double beamLength = traceSolidBeamLength(level, ox, oy, oz, dx, dy, dz);
        double endX = ox + dx * beamLength;
        double endY = oy + dy * beamLength;
        double endZ = oz + dz * beamLength;

        // 2. Pierce all hostile entities inside the 18-block beam corridor
        double minX = Math.min(ox, endX) - 2.0;
        double minY = Math.min(oy, endY) - 2.0;
        double minZ = Math.min(oz, endZ) - 2.0;
        double maxX = Math.max(ox, endX) + 2.0;
        double maxY = Math.max(oy, endY) + 2.0;
        double maxZ = Math.max(oz, endZ) + 2.0;
        AABB corridorBox = new AABB(minX, minY, minZ, maxX, maxY, maxZ);

        List<LivingEntity> beamCandidates = level.getEntitiesOfClass(
                LivingEntity.class,
                corridorBox,
                living -> isValidStaffTarget(living, player)
        );

        int pierced = 0;
        double furthestHitProj = -1.0;
        double ringX = endX;
        double ringY = endY;
        double ringZ = endZ;

        for (LivingEntity target : beamCandidates) {
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            if (!MatriarchPrismaticStaffMath.isTargetInBeamCorridor(
                    ox, oy, oz, dx, dy, dz, beamLength, tx, ty, tz, target.getBbWidth() * 0.5)) {
                continue;
            }
            target.hurtServer(
                    level,
                    level.damageSources().indirectMagic(player, player),
                    MatriarchPrismaticStaffMath.BEAM_PIERCE_DAMAGE
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.GLOWING, MatriarchPrismaticStaffMath.BEAM_GLOWING_TICKS, 0),
                    player
            );
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double push = 0.45 * (1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.7);
            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(cur.x * 0.4 + dx * push, Math.max(cur.y, 0.16), cur.z * 0.4 + dz * push);
            target.needsSync = true;
            if (target instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
            double proj = (tx - ox) * dx + (ty - oy) * dy + (tz - oz) * dz;
            if (proj > furthestHitProj) {
                furthestHitProj = proj;
                ringX = tx;
                ringY = target.getY();
                ringZ = tz;
            }
            pierced++;
        }

        // 3. Erupt Ground Crystal-Spike Ring around the beam terminus (or furthest pierced target)
        double spikeRadius = MatriarchPrismaticStaffMath.SPIKE_RING_RADIUS;
        AABB ringBox = new AABB(
                ringX - spikeRadius, ringY - 2.5, ringZ - spikeRadius,
                ringX + spikeRadius, ringY + 3.5, ringZ + spikeRadius
        );
        List<LivingEntity> ringCandidates = level.getEntitiesOfClass(
                LivingEntity.class,
                ringBox,
                living -> isValidStaffTarget(living, player)
        );
        int ringHits = 0;
        for (LivingEntity victim : ringCandidates) {
            double rdx = victim.getX() - ringX;
            double rdz = victim.getZ() - ringZ;
            double dist = Math.hypot(rdx, rdz);
            float spikeDmg = MatriarchPrismaticStaffMath.computeSpikeRingDamage(dist);
            if (spikeDmg <= 0.0F) {
                continue;
            }
            victim.hurtServer(level, level.damageSources().indirectMagic(player, player), spikeDmg);
            victim.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            MatriarchPrismaticStaffMath.SPIKE_SLOWNESS_TICKS,
                            MatriarchPrismaticStaffMath.SPIKE_SLOWNESS_AMPLIFIER,
                            false,
                            true,
                            true
                    ),
                    player
            );
            double kbRes = victim.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            double lift = MatriarchPrismaticStaffMath.computeSpikeVerticalLift(dist, kbRes);
            double hDist = Math.max(0.35, dist);
            double hPush = MatriarchPrismaticStaffMath.SPIKE_RING_PUSH_HORIZ
                    * (1.0 - Math.clamp(kbRes, 0.0, 1.0) * 0.70);
            Vec3 cur = victim.getDeltaMovement();
            victim.setDeltaMovement(
                    cur.x * 0.30 + (rdx / hDist) * hPush,
                    Math.max(cur.y * 0.30, lift),
                    cur.z * 0.30 + (rdz / hDist) * hPush
            );
            victim.needsSync = true;
            if (victim instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }
            ringHits++;
        }

        // 4. OpenAL-safe Boss-8 Prismatic Beam & Crystal Spike SFX (volumes <= 1.0F)
        level.playSound(
                null,
                ox,
                oy,
                oz,
                ModSoundsV2.V6_MATRIARCH_BEAM.get(),
                SoundSource.PLAYERS,
                0.95F,
                1.04F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                ringX,
                ringY,
                ringZ,
                ModSoundsV2.V6_MATRIARCH_SPIKES.get(),
                SoundSource.PLAYERS,
                0.88F,
                1.08F
        );

        // 5. Render Refracted 3-Color Prismatic Beam + 8-Point Crystal-Spike Eruption Ring
        spawnPrismaticBeamAndSpikeParticles(level, ox, oy, oz, dx, dy, dz, beamLength, ringX, ringY, ringZ);

        int wear = (pierced + ringHits) > 0
                ? MatriarchPrismaticStaffMath.STAFF_DURABILITY_COST_HIT
                : MatriarchPrismaticStaffMath.STAFF_DURABILITY_COST_MISS;
        stack.hurtAndBreak(wear, player, slotForHand(hand));
        player.getCooldowns().addCooldown(stack, MatriarchPrismaticStaffMath.STAFF_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static double traceSolidBeamLength(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz
    ) {
        BlockPos.MutableBlockPos probe = RAY_PROBE_POS.get();
        double maxRange = MatriarchPrismaticStaffMath.BEAM_MAX_RANGE;
        double step = MatriarchPrismaticStaffMath.BEAM_STEP_SIZE;
        double dist = 0.75;
        while (dist <= maxRange) {
            int bx = Mth.floor(ox + dx * dist);
            int by = Mth.floor(oy + dy * dist);
            int bz = Mth.floor(oz + dz * dist);
            probe.set(bx, by, bz);
            if (level.isOutsideBuildHeight(by) || !level.isLoaded(probe)) {
                return Math.max(0.75, dist - step);
            }
            if (!level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                return Math.max(0.75, dist - step * 0.5);
            }
            dist += step;
        }
        return maxRange;
    }

    private static void spawnPrismaticBeamAndSpikeParticles(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz,
            double beamLength,
            double ringX,
            double ringY,
            double ringZ
    ) {
        int steps = MatriarchPrismaticStaffMath.computeBeamSampleCount(beamLength);
        for (int i = 1; i <= steps; i++) {
            double dist = (beamLength * i) / steps;
            double px = ox + dx * dist;
            double py = oy + dy * dist;
            double pz = oz + dz * dist;
            DustParticleOptions prismDust = switch (i % 3) {
                case 0 -> PRISM_AMETHYST_DUST;
                case 1 -> PRISM_CYAN_DUST;
                default -> PRISM_ROSE_DUST;
            };
            level.sendParticles(prismDust, px, py, pz, 1, 0.05, 0.05, 0.05, 0.01);
            if ((i % 4) == 0 || i == steps) {
                level.sendParticles(ParticleTypes.END_ROD, px, py, pz, 1, 0.04, 0.04, 0.04, 0.02);
            }
        }

        // 8-point crystalline spike eruption ring around impact terminus
        double visualRingR = 3.2;
        for (int i = 0; i < 8; i++) {
            double ang = (Mth.TWO_PI * i) / 8.0;
            double sx = ringX + Math.cos(ang) * visualRingR;
            double sz = ringZ + Math.sin(ang) * visualRingR;
            DustParticleOptions spikeDust = (i & 1) == 0 ? PRISM_AMETHYST_DUST : PRISM_ROSE_DUST;
            level.sendParticles(spikeDust, sx, ringY + 0.55, sz, 1, 0.08, 0.35, 0.08, 0.04);
            if ((i & 1) == 0) {
                level.sendParticles(PRISM_CYAN_DUST, sx, ringY + 1.15, sz, 1, 0.06, 0.25, 0.06, 0.03);
            }
        }
    }

    private static boolean isValidStaffTarget(LivingEntity living, Player player) {
        if (living == null || living == player || !living.isAlive() || living.isSpectator()) {
            return false;
        }
        if (living.isAlliedTo(player)) {
            return false;
        }
        if (living instanceof Enemy) {
            return true;
        }
        if (living instanceof Mob mob && mob.getTarget() == player) {
            return true;
        }
        return living == player.getLastHurtByMob();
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
                "tooltip.latexcraft.matriarch_prismatic_staff.lore",
                "Crowned with the Matriarch's Prismatic Geode; refracts subterranean light into crystal lances."
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.matriarch_prismatic_staff.ability",
                "Right-Click — Prismatic Beam & Spike Ring (4.5s CD): 18-block piercing crystal beam erupts a 4.8-block spike ring at impact."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.matriarch_prismatic_staff.passive",
                "Extended 4.25-block reach; strikes mark foes with prismatic Glowing refraction."
        ).withStyle(ChatFormatting.GRAY));
    }
}
