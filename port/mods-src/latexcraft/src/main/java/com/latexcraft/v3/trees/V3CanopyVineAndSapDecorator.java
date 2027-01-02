package com.latexcraft.v3.trees;

import com.latexcraft.v2.nature.VerticalPart;
import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.feature.stateproviders.BlockStateProvider;
import net.minecraft.world.level.levelgen.feature.treedecorators.TreeDecorator;
import net.minecraft.world.level.levelgen.feature.treedecorators.TreeDecoratorType;

/**
 * Custom MC 26.4 {@link TreeDecorator} ({@code latexcraft:v3_canopy_vine_sap_decorator}) adding
 * cascading hanging aerial roots / weeping white latex vines, embedded glowing-sap or mossy trunk
 * seams, and grounded root accents without ever overwriting solid terrain or fluids.
 */
public final class V3CanopyVineAndSapDecorator extends TreeDecorator {

    public static final MapCodec<V3CanopyVineAndSapDecorator> CODEC = RecordCodecBuilder.mapCodec(inst -> inst.group(
            BlockStateProvider.CODEC.optionalFieldOf("vine_provider").forGetter(d -> d.vineProvider),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("vine_probability", 0.28F).forGetter(d -> d.vineProbability),
            Codec.intRange(1, 8).optionalFieldOf("max_vine_length", 5).forGetter(d -> d.maxVineLength),
            BlockStateProvider.CODEC.optionalFieldOf("sap_log_provider").forGetter(d -> d.sapLogProvider),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("sap_probability", 0.0F).forGetter(d -> d.sapProbability),
            BlockStateProvider.CODEC.optionalFieldOf("ground_accent_provider").forGetter(d -> d.groundAccentProvider),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("ground_probability", 0.0F).forGetter(d -> d.groundProbability)
    ).apply(inst, V3CanopyVineAndSapDecorator::new));

    private final Optional<Holder<BlockStateProvider>> vineProvider;
    private final float vineProbability;
    private final int maxVineLength;
    private final Optional<Holder<BlockStateProvider>> sapLogProvider;
    private final float sapProbability;
    private final Optional<Holder<BlockStateProvider>> groundAccentProvider;
    private final float groundProbability;

    public V3CanopyVineAndSapDecorator(
            Optional<Holder<BlockStateProvider>> vineProvider,
            float vineProbability,
            int maxVineLength,
            Optional<Holder<BlockStateProvider>> sapLogProvider,
            float sapProbability,
            Optional<Holder<BlockStateProvider>> groundAccentProvider,
            float groundProbability
    ) {
        this.vineProvider = vineProvider;
        this.vineProbability = vineProbability;
        this.maxVineLength = maxVineLength;
        this.sapLogProvider = sapLogProvider;
        this.sapProbability = sapProbability;
        this.groundAccentProvider = groundAccentProvider;
        this.groundProbability = groundProbability;
    }

    @Override
    protected TreeDecoratorType<?> type() {
        return ModTreesV3.CANOPY_VINE_SAP_DECORATOR.get();
    }

    @Override
    public void place(TreeDecorator.Context context) {
        WorldGenLevel level = context.level();
        RandomSource random = context.random();

        // 1. Cascading hanging canopy vines / aerial roots from open leaf undersides
        if (this.vineProvider.isPresent() && this.vineProbability > 0.0F) {
            BlockStateProvider provider = this.vineProvider.get().value();
            for (BlockPos leafPos : context.leaves()) {
                if (random.nextFloat() >= this.vineProbability) {
                    continue;
                }
                BlockPos start = leafPos.below();
                if (!context.isAir(start)) {
                    continue;
                }
                int desired = 1 + random.nextInt(this.maxVineLength);
                int available = 0;
                boolean hitObstacle = false;
                for (int i = 0; i <= desired; i++) {
                    BlockPos probe = start.below(i);
                    if (level.isOutsideBuildHeight(probe)) {
                        hitObstacle = true;
                        break;
                    }
                    BlockState st = level.getBlockState(probe);
                    if (!st.isAir() || !st.getFluidState().isEmpty()) {
                        hitObstacle = true;
                        break;
                    }
                    available++;
                }
                int actual = TreeV3GeometryMath.computeSafeHangingVineLength(available, hitObstacle, desired);
                for (int i = 0; i < actual; i++) {
                    BlockPos p = start.below(i);
                    BlockState vState = provider.getState(level, random, p);
                    if (vState.hasProperty(V3TreeVineBlock.PART)) {
                        VerticalPart part = (actual == 1)
                                ? VerticalPart.SINGLE
                                : (i == 0 ? VerticalPart.TOP : (i == actual - 1 ? VerticalPart.BOTTOM : VerticalPart.MIDDLE));
                        vState = vState.setValue(V3TreeVineBlock.PART, part);
                    }
                    context.setBlock(p, vState);
                }
            }
        }

        // 2. Embedded stripped / glowing-sap / mossy accent seams on trunk logs
        if (this.sapLogProvider.isPresent() && this.sapProbability > 0.0F) {
            BlockStateProvider provider = this.sapLogProvider.get().value();
            for (BlockPos logPos : context.logs()) {
                if (random.nextFloat() < this.sapProbability) {
                    BlockState existing = level.getBlockState(logPos);
                    Direction.Axis axis = existing.hasProperty(RotatedPillarBlock.AXIS)
                            ? existing.getValue(RotatedPillarBlock.AXIS)
                            : Direction.Axis.Y;
                    BlockState replacement = provider.getState(level, random, logPos)
                            .trySetValue(RotatedPillarBlock.AXIS, axis);
                    context.setBlock(logPos, replacement);
                }
            }
        }

        // 3. Grounded mossy / crystal root accents nestled around the lowest trunk logs
        if (this.groundAccentProvider.isPresent() && this.groundProbability > 0.0F && !context.logs().isEmpty()) {
            BlockStateProvider provider = this.groundAccentProvider.get().value();
            int minY = context.logs().getFirst().getY();
            for (BlockPos logPos : context.logs()) {
                if (logPos.getY() > minY + 1) {
                    continue;
                }
                for (Direction dir : Direction.Plane.HORIZONTAL) {
                    if (random.nextFloat() >= this.groundProbability) {
                        continue;
                    }
                    BlockPos adj = logPos.relative(dir);
                    BlockPos below = adj.below();
                    if (context.isAir(adj) && !level.isOutsideBuildHeight(below)) {
                        BlockState belowState = level.getBlockState(below);
                        if (!belowState.isAir()
                                && belowState.getFluidState().isEmpty()
                                && belowState.isFaceSturdy(level, below, Direction.UP)) {
                            context.setBlock(adj, provider.getState(level, random, adj));
                        }
                    }
                }
            }
        }
    }
}
