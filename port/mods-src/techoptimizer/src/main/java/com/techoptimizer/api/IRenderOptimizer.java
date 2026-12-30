package com.techoptimizer.api;

import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import org.jspecify.annotations.Nullable;

/**
 * Client-side visual optimization coordinator for BlockEntity extraction, animations, and particles.
 */
public interface IRenderOptimizer {
    enum ExtractionAction {
        EXTRACT,
        USE_CACHED,
        CULL
    }

    record ExtractionDecision(ExtractionAction action, @Nullable BlockEntityRenderState cachedState) {
        public static final ExtractionDecision EXTRACT = new ExtractionDecision(ExtractionAction.EXTRACT, null);
        public static final ExtractionDecision CULL = new ExtractionDecision(ExtractionAction.CULL, null);

        public static ExtractionDecision useCached(BlockEntityRenderState state) {
            return new ExtractionDecision(ExtractionAction.USE_CACHED, state);
        }
    }

    default boolean shouldBypassBeforeBounds(BlockEntity blockEntity) {
        return false;
    }

    default ExtractionDecision evaluateRenderExtraction(
        BlockEntity blockEntity,
        @Nullable Frustum frustum,
        @Nullable AABB renderBounds,
        boolean hasBreakProgress
    ) {
        return shouldExtractBlockEntity(blockEntity, frustum)
            ? ExtractionDecision.EXTRACT
            : ExtractionDecision.CULL;
    }

    default void onRenderStateExtracted(
        BlockEntity blockEntity,
        @Nullable BlockEntityRenderState state,
        boolean hasBreakProgress
    ) {
    }

    /**
     * Notifies the optimizer that a client block changed so cached render states and occlusion
     * entries can be invalidated immediately.
     */
    default void onBlockUpdated(BlockPos pos, @Nullable BlockState oldState, @Nullable BlockState newState) {
    }

    /**
     * Discards any per-extraction skipped-return marker if vanilla exited early without invoking
     * {@link #onRenderStateExtracted}.
     */
    default void onExtractionAborted() {
    }

    default float adjustAnimationPartialTick(BlockEntity blockEntity, float rawPartialTick) {
        return shouldAnimateBlockEntity(blockEntity) ? rawPartialTick : 0.0f;
    }

    boolean shouldExtractBlockEntity(BlockEntity blockEntity, @Nullable Frustum frustum);

    boolean shouldAnimateBlockEntity(BlockEntity blockEntity);

    boolean shouldSpawnParticle(double x, double y, double z);

    PerformanceSnapshot getSnapshot();

    void resetFrameCounters();
}
