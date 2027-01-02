package com.latexcraft.v2.fluid;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.MoverType;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.FogType;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.SoundActions;
import net.neoforged.neoforge.fluids.BaseFlowingFluid;
import org.jspecify.annotations.Nullable;

/**
 * Sinister iridescent dark-violet viscous goo fluid ({@code latexcraft:liquid_goo}) built on
 * MC 26.4 / NeoForge 26.4's {@link BaseFlowingFluid}. Applies heavy drag/trap feel and spawns
 * bubbling iridescent surface particles.
 */
public abstract class LiquidGooFluid extends BaseFlowingFluid {
    public static final float VISCOSITY_DRAG = 0.74f;
    public static final double HORIZONTAL_DAMPING = 0.74;
    public static final double VERTICAL_DAMPING = 0.76;
    public static final double BUOYANCY_UPWARD_ACCEL = 0.012;
    public static final double SWIM_UP_ACCEL = 0.042;
    public static final float SWIM_ACCELERATION = 0.042f;
    public static final float SPRINT_SWIM_MULTIPLIER = 1.20f;
    public static final double ITEM_MOVEMENT_MULTIPLIER = 0.86;
    public static final int FLOW_TICK_DELAY = 24;
    public static final int SLOPE_FIND_DISTANCE = 2;
    public static final int DROP_OFF = 2;
    public static final double FLOW_PUSH_SCALE = 0.005;

    private static final DustParticleOptions GOO_VIOLET_BUBBLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 0.95f);
    private static final DustParticleOptions GOO_DARK_BUBBLE =
            new DustParticleOptions(LatexV2Contracts.COLOR_BLACK_LATEX_RGB, 0.85f);
    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    protected LiquidGooFluid(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
        super(properties, block);
    }

    /** Creates the MC 26.4 {@link Fluid.Properties} for Liquid Goo. */
    public static Fluid.Properties createFluidProperties() {
        return Fluid.Properties.of()
                .bucketItem(ResourceKey.create(Registries.ITEM, ModIdsV2.id(ModIdsV2.LIQUID_GOO_BUCKET)))
                .soundEvent(SoundEvents.BUCKET_FILL)
                .sound(SoundActions.BUCKET_EMPTY, SoundEvents.BUCKET_EMPTY)
                .dripParticle(new DustParticleOptions(LatexV2Contracts.COLOR_LIQUID_GOO_RGB, 0.95f))
                .explosionResistance(100.0f)
                .drag(VISCOSITY_DRAG)
                .fogType(FogType.WATER)
                .useCameraPositionForFogDetection()
                .fallDistanceMultiplier(0.0f)
                .canPushEntity(true)
                .canDrown(true)
                .canExtinguish(true)
                .supportsBoating(false)
                .itemMovementMultiplier(ITEM_MOVEMENT_MULTIPLIER)
                .pathType(PathType.WATER)
                .adjacentPathType(PathType.WATER_BORDER)
                .canHydrate(false)
                .lightEmission(2)
                .rarity(Rarity.UNCOMMON);
    }

    @Override
    protected boolean canConvertToSource(ServerLevel level) {
        return false;
    }

    @Override
    protected int getSlopeFindDistance(LevelReader level) {
        return SLOPE_FIND_DISTANCE;
    }

    @Override
    protected int getDropOff(LevelReader level) {
        return DROP_OFF;
    }

    @Override
    public int getTickDelay(LevelReader level) {
        return FLOW_TICK_DELAY;
    }

    @Override
    public double getFlowScale(Level level) {
        return FLOW_PUSH_SCALE;
    }

    @Override
    public boolean move(LivingEntity entity, Vec3 movementVector, double gravity) {
        double oldY = entity.getY();
        float accel = entity.isSprinting()
                ? SWIM_ACCELERATION * SPRINT_SWIM_MULTIPLIER
                : SWIM_ACCELERATION;
        entity.moveRelative(accel, movementVector);
        entity.move(MoverType.SELF, entity.getDeltaMovement());

        Vec3 current = entity.getDeltaMovement();
        double nextVx = V2LiquidBlock.computeViscousHorizontal(current.x, HORIZONTAL_DAMPING);
        double nextVy = V2LiquidBlock.computeViscousVertical(
                current.y,
                gravity,
                VERTICAL_DAMPING,
                BUOYANCY_UPWARD_ACCEL,
                SWIM_UP_ACCEL,
                entity.isJumping(),
                entity.isShiftKeyDown()
        );
        double nextVz = V2LiquidBlock.computeViscousHorizontal(current.z, HORIZONTAL_DAMPING);
        entity.setDeltaMovement(nextVx, nextVy, nextVz);

        // Allow climbing cleanly out onto an adjacent 1-block ledge with zero soft-lock.
        if (entity.horizontalCollision && entity.isFree(nextVx, nextVy + 0.6 - entity.getY() + oldY, nextVz)) {
            entity.setDeltaMovement(nextVx, 0.30, nextVz);
        }
        return true;
    }

    @Override
    protected void animateTick(Level level, BlockPos pos, FluidState state, RandomSource random) {
        super.animateTick(level, pos, state, random);
        boolean emitBubble = random.nextInt(7) == 0;
        boolean emitPop = random.nextInt(22) == 0;
        if (!emitBubble && !emitPop) {
            return;
        }
        BlockPos.MutableBlockPos above = ANIMATE_ABOVE_CURSOR.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.getBlockState(above).isAir()) {
            if (emitBubble) {
                double x = pos.getX() + 0.1 + random.nextDouble() * 0.8;
                double y = pos.getY() + state.getOwnHeight() + 0.03;
                double z = pos.getZ() + 0.1 + random.nextDouble() * 0.8;
                DustParticleOptions dust = random.nextBoolean() ? GOO_VIOLET_BUBBLE : GOO_DARK_BUBBLE;
                level.addParticle(dust, x, y, z, 0.0, 0.025, 0.0);
            }
            if (emitPop) {
                double x = pos.getX() + 0.2 + random.nextDouble() * 0.6;
                double y = pos.getY() + state.getOwnHeight() + 0.04;
                double z = pos.getZ() + 0.2 + random.nextDouble() * 0.6;
                level.addParticle(ParticleTypes.BUBBLE_POP, x, y, z, 0.0, 0.04, 0.0);
            }
        }
    }

    /** Primary canonical Liquid Goo fluid ({@code latexcraft:liquid_goo}). */
    public static final class Source extends LiquidGooFluid {
        public Source(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
            super(properties, block);
        }
    }

    /** Flowing alias fluid ({@code latexcraft:liquid_goo_flowing}). */
    public static final class Flowing extends LiquidGooFluid {
        public Flowing(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
            super(properties, block);
        }

        @Override
        protected FluidState makeDefaultState(FluidState state) {
            return state.setValue(SOURCE, false).setValue(LEVEL, 7);
        }

        @Override
        public FluidState getSource() {
            return ModFluidsV2.LIQUID_GOO.get().getSource();
        }

        @Override
        public FluidState getFlowing(int level) {
            return ModFluidsV2.LIQUID_GOO.get().getFlowing(level);
        }
    }
}
