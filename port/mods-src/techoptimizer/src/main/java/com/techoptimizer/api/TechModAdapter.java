package com.techoptimizer.api;

import net.minecraft.world.level.block.entity.BlockEntity;

/**
 * Read-only client adapter providing mod-specific classification and visual hints.
 * Implementations must never alter server logic, ticks, or simulation state.
 */
public interface TechModAdapter {
    /**
     * @return the mod ID this adapter handles (e.g., "mekanism", "ae2", "create").
     */
    String getModId();

    /**
     * @return true if the target mod is loaded in the current client environment.
     */
    boolean isAvailable();

    /**
     * Classifies a BlockEntity from this mod into a {@link TechMachineCategory}.
     */
    TechMachineCategory classify(BlockEntity blockEntity);

    /**
     * Optional metadata-only classification used when no live {@link BlockEntity} instance is
     * supplied (returns {@code null} to let {@code ModDetectionManager} use its generic fallback).
     */
    default TechMachineCategory classifyById(String normalizedBlockEntityId, Class<?> blockEntityClass) {
        return null;
    }

    /**
     * Returns {@code true} if {@link #hasActiveVisualAnimation(BlockEntity)} inspects live tile
     * state rather than only its static {@link TechMachineCategory}.
     */
    default boolean usesDynamicAnimationState() {
        return false;
    }

    /**
     * Returns {@code true} if {@link #isCriticalVisualBlockEntity(BlockEntity)} inspects live tile
     * state rather than only its static registry ID / {@link TechMachineCategory}.
     */
    default boolean usesDynamicCriticalState() {
        return false;
    }

    /**
     * Static animation eligibility derived from the cached {@link TechMachineCategory}.
     */
    default boolean hasStaticVisualAnimation(TechMachineCategory category) {
        return true;
    }

    /**
     * Static critical-visual flag derived from the cached registry ID and {@link TechMachineCategory}.
     */
    default boolean isCriticalVisualId(String normalizedBlockEntityId, TechMachineCategory category) {
        return false;
    }

    /**
     * Returns {@code true} if this BlockEntity updates dynamic visual payloads without changing its
     * {@code BlockState} (e.g., rotating arms, fluid levels, monitor screens) and should not be
     * served from {@code RenderStateCache}.
     */
    default boolean isCacheUnsafeId(String normalizedBlockEntityId) {
        return false;
    }

    /**
     * @return true if the BlockEntity currently has active visual animations worth rendering.
     */
    default boolean hasActiveVisualAnimation(BlockEntity blockEntity) {
        return true;
    }

    /**
     * @return true if the BlockEntity is visually critical and should resist aggressive culling.
     */
    default boolean isCriticalVisualBlockEntity(BlockEntity blockEntity) {
        return false;
    }
}
