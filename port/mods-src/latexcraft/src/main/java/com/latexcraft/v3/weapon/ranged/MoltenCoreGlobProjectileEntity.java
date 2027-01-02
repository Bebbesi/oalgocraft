package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Explosive molten black-latex glob projectile ({@code latexcraft:v3_wpn_ranged_molten_glob})
 * launched by {@link MoltenCoreStaffItem}.
 *
 * <p>On entity or block impact, triggers a non-griefing {@value RangedWeaponsV3Math#MOLTEN_BLAST_RADIUS}m
 * molten latex detonation that coats every hostile in heavy Black Goo (Tier II), scorches them with
 * volcanic fire ({@value RangedWeaponsV3Math#MOLTEN_SCORCH_SECONDS}s), and inflicts Slowness II.
 */
public class MoltenCoreGlobProjectileEntity extends ThrowableItemProjectile {

    private static final DustParticleOptions MOLTEN_ORANGE_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.MOLTEN_COLOR_ORANGE_RGB, 1.35F);
    private static final DustParticleOptions MOLTEN_EMBER_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.MOLTEN_COLOR_EMBER_RGB, 1.15F);
    private static final DustParticleOptions OBSIDIAN_LATEX_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.MOLTEN_COLOR_OBSIDIAN_RGB, 1.25F);

    private boolean detonated = false;

    public MoltenCoreGlobProjectileEntity(
            EntityType<? extends MoltenCoreGlobProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public MoltenCoreGlobProjectileEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(ModRangedWeaponsV3.MOLTEN_GLOB_PROJECTILE.get(), owner, level, stack);
    }

    public MoltenCoreGlobProjectileEntity(Level level, double x, double y, double z, ItemStack stack) {
        super(ModRangedWeaponsV3.MOLTEN_GLOB_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected Item getDefaultItem() {
        return ModRangedWeaponsV3.MOLTEN_CORE_STAFF.get();
    }

    @Override
    protected double getDefaultGravity() {
        return RangedWeaponsV3Math.MOLTEN_GLOB_GRAVITY;
    }

    /** Smooth boiling pulsation phase for {@code MoltenCoreGlobProjectileRenderer}. */
    public float getBoilPhase(float partialTick) {
        return (this.tickCount + partialTick) * 0.55F;
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > RangedWeaponsV3Math.MOLTEN_GLOB_MAX_FLIGHT_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide()) {
            this.level().addParticle(
                    MOLTEN_ORANGE_DUST,
                    this.getX(), this.getY() + 0.12, this.getZ(),
                    0.0, -0.02, 0.0
            );
            if ((this.tickCount & 1) == 0) {
                this.level().addParticle(
                        ParticleTypes.LAVA,
                        this.getX(), this.getY() + 0.10, this.getZ(),
                        0.0, 0.01, 0.0
                );
            }
        }
    }

    @Override
    protected void onHitEntity(EntityHitResult result) {
        super.onHitEntity(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Entity target = result.getEntity();
        Entity owner = this.getOwner();
        DamageSource dmgSource = serverLevel.damageSources().thrown(this, owner);

        if (target.hurtServer(serverLevel, dmgSource, RangedWeaponsV3Math.MOLTEN_GLOB_DIRECT_DAMAGE)
                && target instanceof LivingEntity living) {
            living.igniteForSeconds(RangedWeaponsV3Math.MOLTEN_SCORCH_SECONDS);
            ModEffectsV2.applyBlackGooCoating(
                    living,
                    RangedWeaponsV3Math.MOLTEN_GOO_COATING_TICKS,
                    RangedWeaponsV3Math.MOLTEN_GOO_AMPLIFIER
            );
            living.addEffect(
                    new MobEffectInstance(MobEffects.SLOWNESS, RangedWeaponsV3Math.MOLTEN_SLOWNESS_TICKS, 1, false, true, true),
                    owner
            );
        }

        Vec3 loc = result.getLocation();
        detonateMoltenGlob(serverLevel, loc.x, loc.y, loc.z, target);
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            Vec3 loc = result.getLocation();
            detonateMoltenGlob(serverLevel, loc.x, loc.y + 0.15, loc.z, null);
        }
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (!this.level().isClientSide()) {
            this.discard();
        }
    }

    private void detonateMoltenGlob(
            ServerLevel level,
            double cx,
            double cy,
            double cz,
            Entity directTarget
    ) {
        if (this.detonated) {
            return;
        }
        this.detonated = true;

        Entity owner = this.getOwner();
        double r = RangedWeaponsV3Math.MOLTEN_BLAST_RADIUS;
        AABB blastBox = new AABB(cx - r, cy - r, cz - r, cx + r, cy + r, cz + r);

        List<LivingEntity> victims = level.getEntitiesOfClass(
                LivingEntity.class,
                blastBox,
                living -> living != directTarget && RangedWeaponsV3Support.isValidHostileAoETarget(owner, living)
        );

        DamageSource blastSource = level.damageSources().indirectMagic(this, owner);
        for (int i = 0; i < victims.size(); i++) {
            LivingEntity victim = victims.get(i);
            double dx = victim.getX() - cx;
            double dy = (victim.getY() + victim.getBbHeight() * 0.5) - cy;
            double dz = victim.getZ() - cz;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            float dmg = RangedWeaponsV3Math.computeMoltenBlastDamage(dist);
            if (dmg <= 0.0F) {
                continue;
            }
            if (victim.hurtServer(level, blastSource, dmg)) {
                victim.igniteForSeconds(RangedWeaponsV3Math.MOLTEN_SCORCH_SECONDS);
                ModEffectsV2.applyBlackGooCoating(
                        victim,
                        RangedWeaponsV3Math.MOLTEN_GOO_COATING_TICKS,
                        RangedWeaponsV3Math.MOLTEN_GOO_AMPLIFIER
                );
                victim.addEffect(
                        new MobEffectInstance(
                                MobEffects.SLOWNESS,
                                RangedWeaponsV3Math.MOLTEN_SLOWNESS_TICKS,
                                1,
                                false,
                                true,
                                true
                        ),
                        owner
                );
            }
        }

        // Rich non-griefing volcanic molten-latex explosion particles
        level.sendParticles(ParticleTypes.EXPLOSION, cx, cy, cz, 1, 0.0, 0.0, 0.0, 0.0);
        level.sendParticles(MOLTEN_ORANGE_DUST, cx, cy, cz, 24, 1.05, 0.65, 1.05, 0.08);
        level.sendParticles(MOLTEN_EMBER_DUST, cx, cy + 0.2, cz, 16, 0.90, 0.70, 0.90, 0.08);
        level.sendParticles(OBSIDIAN_LATEX_DUST, cx, cy + 0.1, cz, 20, 1.15, 0.55, 1.15, 0.06);
        level.sendParticles(ParticleTypes.LAVA, cx, cy + 0.2, cz, 12, 0.75, 0.45, 0.75, 0.12);

        level.playSound(
                null,
                cx, cy, cz,
                ModSoundsV2.V5_COLOSSUS_SLAM.get(),
                SoundSource.PLAYERS,
                0.76F,
                1.24F + level.getRandom().nextFloat() * 0.14F
        );
        level.playSound(
                null,
                cx, cy, cz,
                ModSoundsV2.GOO_VENT_HISS.get(),
                SoundSource.PLAYERS,
                0.72F,
                0.92F + level.getRandom().nextFloat() * 0.16F
        );
    }
}
