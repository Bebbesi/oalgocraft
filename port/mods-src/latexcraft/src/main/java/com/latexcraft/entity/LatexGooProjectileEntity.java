package com.latexcraft.entity;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.block.GooImmunityHelper;
import com.latexcraft.item.weapon.WeaponMechanics;
import com.latexcraft.item.weapon.WeaponRegistry;
import java.util.List;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.event.EventHooks;
import org.jetbrains.annotations.Nullable;

/**
 * Pressurized glossy latex goo projectile ({@code latexcraft:latex_goo_projectile}).
 *
 * <p>On entity hit: deals light impact damage, dampens momentum, and inflicts Slowness III + Oozing
 * (marking the target as goo-snared for {@code latex_whip}'s +50% bonus damage). On block hit:
 * spawns a temporary {@code latex_goo_trap} puddle and schedules its configured decay tick.
 */
public class LatexGooProjectileEntity extends ThrowableItemProjectile {
    private static final String TAG_GOO_COLOR = "GooColor";

    private static final EntityDataAccessor<Integer> DATA_GOO_COLOR =
            SynchedEntityData.defineId(LatexGooProjectileEntity.class, EntityDataSerializers.INT);

    public LatexGooProjectileEntity(
            EntityType<? extends LatexGooProjectileEntity> entityType,
            Level level
    ) {
        super(entityType, level);
    }

    public LatexGooProjectileEntity(Level level, LivingEntity owner, ItemStack stack) {
        super(WeaponRegistry.LATEX_GOO_PROJECTILE.get(), owner, level, stack);
    }

    public LatexGooProjectileEntity(Level level, double x, double y, double z, ItemStack stack) {
        super(WeaponRegistry.LATEX_GOO_PROJECTILE.get(), x, y, z, level, stack);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_GOO_COLOR, ModDataComponents.DEFAULT_LATEX_COLOR);
    }

    public int getGooColorArgb() {
        return this.entityData.get(DATA_GOO_COLOR);
    }

    public void setGooColorArgb(int argb) {
        this.entityData.set(DATA_GOO_COLOR, ModDataComponents.normalizeArgb(argb));
    }

    /**
     * Smooth wobble phase for client-side glossy orb rendering in {@code LatexGooProjectileRenderer}.
     */
    public float getWobblePhase(float partialTick) {
        return (this.tickCount + partialTick) * 0.45f;
    }

    @Override
    protected Item getDefaultItem() {
        return BuiltInRegistries.ITEM.getOptional(ModIds.id(ModIds.LATEX_GOO_BALL))
                .orElse(Items.SLIME_BALL);
    }

    @Override
    protected double getDefaultGravity() {
        return WeaponMechanics.GOO_PROJECTILE_GRAVITY;
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_GOO_COLOR, getGooColorArgb());
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        input.getInt(TAG_GOO_COLOR).ifPresent(this::setGooColorArgb);
    }

    @Override
    public void tick() {
        super.tick();
        if (this.tickCount > WeaponMechanics.GOO_PROJECTILE_MAX_LIFETIME_TICKS) {
            if (!this.level().isClientSide()) {
                this.discard();
            }
            return;
        }
        if (this.level().isClientSide() && (this.tickCount & 1) == 0) {
            this.level().addParticle(
                    ParticleTypes.ITEM_SLIME,
                    this.getX(),
                    this.getY(),
                    this.getZ(),
                    0.0,
                    -0.02,
                    0.0
            );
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
        boolean hurt = target.hurtServer(
                serverLevel,
                serverLevel.damageSources().thrown(this, owner),
                WeaponMechanics.GOO_PROJECTILE_IMPACT_DAMAGE
        );

        if (hurt
                && target instanceof LivingEntity living
                && living.isAlive()
                && !GooImmunityHelper.hasGooImmunity(living)) {
            living.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            WeaponMechanics.GOO_EFFECT_DURATION_TICKS,
                            WeaponMechanics.GOO_SLOWNESS_AMPLIFIER
                    ),
                    owner
            );
            living.addEffect(
                    new MobEffectInstance(
                            MobEffects.OOZING,
                            WeaponMechanics.GOO_EFFECT_DURATION_TICKS,
                            0
                    ),
                    owner
            );
            Vec3 vel = living.getDeltaMovement();
            living.setDeltaMovement(
                    vel.x * WeaponMechanics.GOO_VELOCITY_DAMPING,
                    vel.y,
                    vel.z * WeaponMechanics.GOO_VELOCITY_DAMPING
            );
            living.needsSync = true;
        }

        if (hurt) {
            tryPlaceTemporaryGooPuddle(serverLevel, target.blockPosition(), owner);
        }
    }

    @Override
    protected void onHitBlock(BlockHitResult result) {
        super.onHitBlock(result);
        if (!(this.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Entity owner = this.getOwner();
        BlockPos hitPos = result.getBlockPos();
        BlockPos candidate = result.getDirection() == Direction.UP
                ? hitPos.above()
                : hitPos.relative(result.getDirection());

        if (!tryPlaceTemporaryGooPuddle(serverLevel, candidate, owner) && result.getDirection() != Direction.UP) {
            tryPlaceTemporaryGooPuddle(serverLevel, hitPos.above(), owner);
        }

        Vec3 impact = result.getLocation();
        double splashRadius = WeaponMechanics.GOO_SPLASH_RADIUS;
        AABB splashBox = new AABB(
                impact.x - splashRadius,
                impact.y - splashRadius,
                impact.z - splashRadius,
                impact.x + splashRadius,
                impact.y + splashRadius,
                impact.z + splashRadius
        );
        List<LivingEntity> splashed = serverLevel.getEntitiesOfClass(
                LivingEntity.class,
                splashBox,
                entity -> isValidGooSplashTarget(owner, entity)
        );
        for (LivingEntity living : splashed) {
            if (living.position().distanceTo(impact) <= splashRadius) {
                living.addEffect(
                        new MobEffectInstance(
                                MobEffects.SLOWNESS,
                                WeaponMechanics.GOO_SPLASH_SLOWNESS_TICKS,
                                1
                        ),
                        owner
                );
                living.addEffect(
                        new MobEffectInstance(
                                MobEffects.OOZING,
                                WeaponMechanics.GOO_SPLASH_SLOWNESS_TICKS,
                                0
                        ),
                        owner
                );
            }
        }
    }

    private static boolean isValidGooSplashTarget(@Nullable Entity owner, LivingEntity candidate) {
        if (candidate == null || !candidate.isAlive() || candidate.isSpectator()) {
            return false;
        }
        if (owner != null) {
            if (candidate == owner || candidate.isAlliedTo(owner)) {
                return false;
            }
            if (candidate instanceof TamableAnimal pet
                    && owner instanceof LivingEntity livingOwner
                    && pet.isOwnedBy(livingOwner)) {
                return false;
            }
        }
        if (candidate instanceof Player other) {
            if (other.isCreative()) {
                return false;
            }
            if (owner instanceof Player ownerPlayer && !ownerPlayer.canHarmPlayer(other)) {
                return false;
            }
        }
        return !GooImmunityHelper.hasGooImmunity(candidate);
    }

    @Override
    protected void onHit(HitResult result) {
        super.onHit(result);
        if (this.level() instanceof ServerLevel serverLevel) {
            Vec3 loc = result.getLocation();
            serverLevel.playSound(
                    null,
                    loc.x,
                    loc.y,
                    loc.z,
                    ModSounds.GOO_SQUELCH.get(),
                    SoundSource.NEUTRAL,
                    0.95f,
                    0.85f + serverLevel.getRandom().nextFloat() * 0.3f
            );
            serverLevel.sendParticles(
                    ParticleTypes.ITEM_SLIME,
                    loc.x,
                    loc.y + 0.08,
                    loc.z,
                    14,
                    0.35,
                    0.2,
                    0.35,
                    0.08
            );
            this.discard();
        }
    }

    /**
     * Attempts to place a temporary {@code latexcraft:latex_goo_trap} puddle at {@code placePos},
     * setting its {@code temporary} boolean property when present and scheduling its decay tick.
     * Guards build height, loaded chunks, world border, existing fluids, and non-player mob griefing.
     */
    private static boolean tryPlaceTemporaryGooPuddle(
            ServerLevel level,
            BlockPos placePos,
            @Nullable Entity owner
    ) {
        if (placePos == null
                || level.isOutsideBuildHeight(placePos)
                || !level.isLoaded(placePos)
                || !level.getWorldBorder().isWithinBounds(placePos)) {
            return false;
        }
        if (owner != null && !(owner instanceof Player) && !EventHooks.canEntityGrief(level, owner)) {
            return false;
        }
        BlockPos supportPos = placePos.below();
        if (level.isOutsideBuildHeight(supportPos) || !level.isLoaded(supportPos)) {
            return false;
        }
        Optional<Block> trapOpt = BuiltInRegistries.BLOCK.getOptional(ModIds.id(ModIds.LATEX_GOO_TRAP));
        if (trapOpt.isEmpty()) {
            return false;
        }
        BlockState existing = level.getBlockState(placePos);
        if (!existing.getFluidState().isEmpty()) {
            return false;
        }
        if (!existing.isAir() && !existing.canBeReplaced()) {
            return false;
        }
        BlockState support = level.getBlockState(supportPos);
        if (!support.isFaceSturdy(level, supportPos, Direction.UP)) {
            return false;
        }

        Block trapBlock = trapOpt.get();
        BlockState trapState = trapBlock.defaultBlockState();
        for (Property<?> prop : trapState.getProperties()) {
            if (prop instanceof BooleanProperty boolProp && prop.getName().contains("temp")) {
                trapState = trapState.setValue(boolProp, Boolean.TRUE);
                break;
            }
        }
        if (!trapState.canSurvive(level, placePos)) {
            return false;
        }

        if (level.setBlock(placePos, trapState, Block.UPDATE_ALL)) {
            level.scheduleTick(placePos, trapBlock, ModConfig.gooTemporaryDecayTicks());
            return true;
        }
        return false;
    }
}
