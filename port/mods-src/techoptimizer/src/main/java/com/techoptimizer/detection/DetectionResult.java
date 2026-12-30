package com.techoptimizer.detection;

import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TechModAdapter;
import org.jspecify.annotations.Nullable;

/**
 * Cached classification result for a {@link net.minecraft.world.level.block.entity.BlockEntityType}.
 * Computed once per type and reused on every frame with zero per-frame reflection.
 */
public record DetectionResult(
    String blockEntityId,
    String modId,
    boolean techMachine,
    TechMachineCategory category,
    boolean hasCustomRenderer,
    boolean whitelisted,
    boolean blacklisted,
    boolean modExcluded,
    String adapterId,
    String reason,
    @Nullable TechModAdapter adapter,
    boolean hasStaticAnimation,
    boolean criticalVisual,
    boolean dynamicCacheUnsafe
) {
    public DetectionResult(
        String blockEntityId,
        String modId,
        boolean techMachine,
        TechMachineCategory category,
        boolean hasCustomRenderer,
        boolean whitelisted,
        boolean blacklisted,
        boolean modExcluded,
        String adapterId,
        String reason
    ) {
        this(
            blockEntityId,
            modId,
            techMachine,
            category,
            hasCustomRenderer,
            whitelisted,
            blacklisted,
            modExcluded,
            adapterId,
            reason,
            null,
            category != TechMachineCategory.STORAGE,
            category == TechMachineCategory.MULTIBLOCK || category == TechMachineCategory.GENERATOR,
            false
        );
    }

    public DetectionResult(
        String blockEntityId,
        String modId,
        boolean techMachine,
        TechMachineCategory category,
        boolean hasCustomRenderer,
        boolean whitelisted,
        boolean blacklisted,
        boolean modExcluded,
        String adapterId,
        String reason,
        @Nullable TechModAdapter adapter
    ) {
        this(
            blockEntityId,
            modId,
            techMachine,
            category,
            hasCustomRenderer,
            whitelisted,
            blacklisted,
            modExcluded,
            adapterId,
            reason,
            adapter,
            adapter == null ? category != TechMachineCategory.STORAGE : adapter.hasStaticVisualAnimation(category),
            adapter == null
                ? (category == TechMachineCategory.MULTIBLOCK || category == TechMachineCategory.GENERATOR)
                : adapter.isCriticalVisualId(blockEntityId, category),
            adapter != null && adapter.isCacheUnsafeId(blockEntityId)
        );
    }

    public static DetectionResult excluded(String blockEntityId, String modId) {
        return new DetectionResult(
            blockEntityId,
            modId,
            false,
            TechMachineCategory.OTHER,
            false,
            false,
            false,
            true,
            "excluded",
            "mod_excluded",
            null,
            false,
            false,
            false
        );
    }

    public boolean shouldTrack() {
        if (modExcluded) {
            return false;
        }
        return techMachine || whitelisted || blacklisted;
    }
}
