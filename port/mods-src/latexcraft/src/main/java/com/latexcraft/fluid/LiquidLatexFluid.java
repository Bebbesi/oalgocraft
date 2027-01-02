package com.latexcraft.fluid;

import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.MoverType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.fluids.BaseFlowingFluid;
import org.jspecify.annotations.Nullable;

/**
 * Viscous, creamy-white Liquid Latex fluid implemented on MC 26.4 / NeoForge 26.4's
 * {@link BaseFlowingFluid}.
 *
 * <p>In MC 26.4, a single {@link BaseFlowingFluid} natively carries both source and flowing
 * {@link FluidState}s via {@link #SOURCE} and {@link #LEVEL}. {@link Source} is registered as
 * {@code latexcraft:liquid_latex} and drives all in-world buckets, fluid blocks, and vats;
 * {@link Flowing} is registered as {@code latexcraft:liquid_latex_flowing} for canonical
 * {@link com.latexcraft.ModIds#FLUID_IDS} parity and normalizes seamlessly back to {@link Source}.
 */
public abstract class LiquidLatexFluid extends BaseFlowingFluid {
    private static final DustParticleOptions LATEX_BUBBLE_PARTICLE =
            new DustParticleOptions(LiquidLatexFluidType.CREAMY_TINT_RGB, 0.75f);
    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    protected LiquidLatexFluid(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
        super(properties, block);
    }

    @Override
    protected boolean canConvertToSource(ServerLevel level) {
        return false;
    }

    @Override
    protected int getSlopeFindDistance(LevelReader level) {
        return LiquidLatexFluidType.SLOPE_FIND_DISTANCE;
    }

    @Override
    protected int getDropOff(LevelReader level) {
        return LiquidLatexFluidType.DROP_OFF;
    }

    @Override
    public int getTickDelay(LevelReader level) {
        return LiquidLatexFluidType.FLOW_TICK_DELAY;
    }

    @Override
    public double getFlowScale(Level level) {
        return LiquidLatexFluidType.FLOW_PUSH_SCALE;
    }

    @Override
    public boolean move(LivingEntity entity, Vec3 movementVector, double gravity) {
        double oldY = entity.getY();
        float accel = entity.isSprinting()
                ? LiquidLatexFluidType.SWIM_ACCELERATION * LiquidLatexFluidType.SPRINT_SWIM_MULTIPLIER
                : LiquidLatexFluidType.SWIM_ACCELERATION;
        entity.moveRelative(accel, movementVector);
        entity.move(MoverType.SELF, entity.getDeltaMovement());

        Vec3 current = entity.getDeltaMovement();
        double nextVx = FluidMath.computeViscousHorizontal(current.x);
        double nextVy = FluidMath.computeViscousVertical(
                current.y,
                gravity,
                entity.isJumping(),
                entity.isShiftKeyDown()
        );
        double nextVz = FluidMath.computeViscousHorizontal(current.z);
        entity.setDeltaMovement(nextVx, nextVy, nextVz);

        // Allow entities to climb cleanly out onto an adjacent 1-block ledge.
        if (entity.horizontalCollision && entity.isFree(nextVx, nextVy + 0.6 - entity.getY() + oldY, nextVz)) {
            entity.setDeltaMovement(nextVx, 0.30, nextVz);
        }
        return true;
    }

    @Override
    protected void animateTick(Level level, BlockPos pos, FluidState state, RandomSource random) {
        super.animateTick(level, pos, state, random);
        if (random.nextInt(18) == 0) {
            BlockPos.MutableBlockPos above = ANIMATE_ABOVE_CURSOR.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
            if (level.getBlockState(above).isAir()) {
                double x = pos.getX() + 0.15 + random.nextDouble() * 0.7;
                double y = pos.getY() + state.getOwnHeight() + 0.02;
                double z = pos.getZ() + 0.15 + random.nextDouble() * 0.7;
                level.addParticle(LATEX_BUBBLE_PARTICLE, x, y, z, 0.0, 0.01, 0.0);
            }
        }
    }

    /** Primary canonical Liquid Latex fluid ({@code latexcraft:liquid_latex}). */
    public static final class Source extends LiquidLatexFluid {
        public Source(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
            super(properties, block);
        }
    }

    /**
     * Flowing alias fluid ({@code latexcraft:liquid_latex_flowing}) kept registered for canonical
     * ID/tag parity; delegates source and flowing states directly to {@link FluidRegistry#LIQUID_LATEX}.
     */
    public static final class Flowing extends LiquidLatexFluid {
        public Flowing(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
            super(properties, block);
        }

        @Override
        protected FluidState makeDefaultState(FluidState state) {
            return state.setValue(SOURCE, false).setValue(LEVEL, 7);
        }

        @Override
        public FluidState getSource() {
            return FluidRegistry.LIQUID_LATEX.get().getSource();
        }

        @Override
        public FluidState getFlowing(int level) {
            return FluidRegistry.LIQUID_LATEX.get().getFlowing(level);
        }
    }
}
