package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.oalgocraft.core.safety.ForeignEntityDataWarnFilter;
import net.minecraft.network.syncher.SyncedDataHolder;
import net.neoforged.neoforge.common.CommonHooks;
import org.apache.logging.log4j.Logger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Downgrades known legacy-port foreign {@code EntityDataAccessor} registration warnings in
 * {@link CommonHooks#verifyEntityDataAccessorRegistration} from {@code WARN} to {@code DEBUG}
 * without suppressing warnings for other entity classes.
 */
@Mixin(value = CommonHooks.class, remap = false)
public abstract class CommonHooksForeignEntityMixin {
    @WrapOperation(
            method = "verifyEntityDataAccessorRegistration(Ljava/lang/Class;Ljava/lang/Class;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/apache/logging/log4j/Logger;warn(Ljava/lang/CharSequence;)V"
            ),
            remap = false
    )
    private static void oalgocraft$downgradeKnownForeignEntityWarn(
            Logger logger,
            CharSequence message,
            Operation<Void> original,
            @Local(argsOnly = true, ordinal = 1) Class<? extends SyncedDataHolder> entityClass
    ) {
        if (ForeignEntityDataWarnFilter.shouldDowngradeToDebug(entityClass)) {
            logger.debug(message);
            return;
        }
        original.call(logger, message);
    }
}
