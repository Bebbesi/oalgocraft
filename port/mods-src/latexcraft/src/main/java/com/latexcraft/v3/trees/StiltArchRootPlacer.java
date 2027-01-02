package com.latexcraft.v3.trees;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.Optional;
import java.util.function.BiConsumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.util.RandomSource;
import net.minecraft.util.valueproviders.IntProvider;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.feature.TreeFeature;
import net.minecraft.world.level.levelgen.feature.rootplacers.AboveRootPlacement;
import net.minecraft.world.level.levelgen.feature.rootplacers.RootPlacer;
import net.minecraft.world.level.levelgen.feature.rootplacers.RootPlacerType;
import net.minecraft.world.level.levelgen.feature.stateproviders.BlockStateProvider;

/**
 * Custom MC 26.4 {@link RootPlacer} ({@code latexcraft:v3_stilt_arch_root}) constructing arching
 * stilt roots and rainforest buttress legs for {@code tendril_mangrove}, {@code banyan_rubber},
 * {@code biolum_coralwood}, and {@code hollow_root_giant}.
 *
 * <p>Automatically fluid-logs submerged stilt roots in water, liquid latex, and liquid goo via
 * {@link LatexFluidLoggable} (PR #1380 compliant: zero underwater air-pocket boxes!) and extends
 * every stilt strictly down to solid ground (zero floating roots!).
 */
public final class StiltArchRootPlacer extends RootPlacer {

    public static final MapCodec<StiltArchRootPlacer> CODEC = RecordCodecBuilder.mapCodec(inst ->
            rootPlacerParts(inst).and(inst.group(
                    Codec.intRange(2, 8).optionalFieldOf("arm_count", 4).forGetter(p -> p.armCount),
                    Codec.intRange(1, 4).optionalFieldOf("arm_reach", 2).forGetter(p -> p.armReach),
                    Codec.intRange(2, 8).optionalFieldOf("max_drop_depth", 6).forGetter(p -> p.maxDropDepth)
            )).apply(inst, StiltArchRootPlacer::new)
    );

    private final int armCount;
    private final int armReach;
    private final int maxDropDepth;

    public StiltArchRootPlacer(
            IntProvider trunkOffsetY,
            Holder<BlockStateProvider> rootProvider,
            Optional<AboveRootPlacement> aboveRootPlacement,
            int armCount,
            int armReach,
            int maxDropDepth
    ) {
        super(trunkOffsetY, rootProvider, aboveRootPlacement);
        this.armCount = armCount;
        this.armReach = armReach;
        this.maxDropDepth = maxDropDepth;
    }

    public int armCount() { return armCount; }
    public int armReach() { return armReach; }
    public int maxDropDepth() { return maxDropDepth; }

    @Override
    protected RootPlacerType<?> type() {
        return ModTreesV3.STILT_ARCH_ROOT_PLACER.get();
    }

    @Override
    public boolean placeRoots(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> rootSetter,
            RandomSource random,
            BlockPos origin,
            BlockPos trunkOrigin,
            TreeFeature tree
    ) {
        int ox = origin.getX();
        int oz = origin.getZ();

        // Anchor central pillar cleanly between origin and raised trunkOrigin
        int lift = Math.max(0, trunkOrigin.getY() - origin.getY());
        for (int y = 0; y <= lift; y++) {
            placeFluidAwareRoot(level, rootSetter, random, origin.above(y));
        }

        // Arching stilt-root legs fanning outward and dropping straight to verified solid terrain
        double phase = random.nextDouble() * Math.PI * 2.0;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int i = 0; i < this.armCount; i++) {
            double angle = phase + (i * Math.PI * 2.0 / this.armCount) + (random.nextDouble() - 0.5) * 0.35;
            int dx = (int) Math.round(Math.cos(angle) * this.armReach);
            int dz = (int) Math.round(Math.sin(angle) * this.armReach);
            if (dx == 0 && dz == 0) {
                Direction fallback = Direction.Plane.HORIZONTAL.getRandomDirection(random);
                dx = fallback.getStepX();
                dz = fallback.getStepZ();
            }

            int steps = Math.max(1, Math.max(Math.abs(dx), Math.abs(dz)));
            int endX = ox + dx;
            int endZ = oz + dz;
            if (!TreeV3GeometryMath.isWithinSafeReach(ox, oz, endX, endZ)) {
                continue;
            }

            // Anti-floating check: verify solid floor exists under the foot before placing the arch
            int footY = origin.getY();
            boolean grounded = false;
            for (int d = 0; d <= this.maxDropDepth; d++) {
                cursor.set(endX, footY - d, endZ);
                if (level.isOutsideBuildHeight(cursor)) {
                    break;
                }
                BlockState st = level.getBlockState(cursor);
                if (!st.isAir() && !st.canBeReplaced() && st.getFluidState().isEmpty()) {
                    footY = cursor.getY() + 1;
                    grounded = true;
                    break;
                }
            }
            if (!grounded) {
                continue;
            }

            // Place upper arch from trunkOrigin outward to (endX, archY, endZ)
            int archTopY = trunkOrigin.getY();
            for (int s = 1; s <= steps; s++) {
                double frac = (double) s / steps;
                int px = ox + (int) Math.round(dx * frac);
                int pz = oz + (int) Math.round(dz * frac);
                int py = archTopY - (s == steps ? Math.min(1, lift) : 0);
                placeFluidAwareRoot(level, rootSetter, random, new BlockPos(px, py, pz));
            }

            // Drop vertical stilt column straight down onto solid floor
            int legStartY = archTopY - Math.min(1, lift);
            for (int y = legStartY; y >= footY; y--) {
                placeFluidAwareRoot(level, rootSetter, random, new BlockPos(endX, y, endZ));
            }
        }
        return true;
    }

    private void placeFluidAwareRoot(
            WorldGenLevel level,
            BiConsumer<BlockPos, BlockState> rootSetter,
            RandomSource random,
            BlockPos pos
    ) {
        if (level.isOutsideBuildHeight(pos) || !this.canPlaceRoot(level, pos)) {
            return;
        }
        BlockState state = this.rootProvider.value().getState(level, random, pos);
        if (state.getBlock() instanceof LatexFluidLoggable) {
            state = LatexFluidLoggable.applyFluidState(state, level.getFluidState(pos));
        } else {
            state = this.getPotentiallyWaterloggedState(level, pos, state);
        }
        rootSetter.accept(pos, state);
    }
}
