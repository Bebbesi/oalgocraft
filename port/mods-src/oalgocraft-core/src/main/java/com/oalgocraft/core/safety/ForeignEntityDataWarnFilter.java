package com.oalgocraft.core.safety;

import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.FallingBlockEntity;

/**
 * Policy filter for {@link com.oalgocraft.core.mixin.CommonHooksForeignEntityMixin}.
 *
 * <p>Downgrades the two known legacy-port foreign {@code EntityDataAccessor} registration warnings
 * ({@link LivingEntity} from Citadel/Galosphere and {@link FallingBlockEntity} from Alex's Caves)
 * from {@code WARN} to {@code DEBUG}, while keeping all other entity classes at {@code WARN} so
 * unexpected regressions remain visible.
 */
public final class ForeignEntityDataWarnFilter {
    private ForeignEntityDataWarnFilter() {
    }

    public static boolean shouldDowngradeToDebug(Class<?> entityClass) {
        return entityClass == LivingEntity.class || entityClass == FallingBlockEntity.class;
    }
}
