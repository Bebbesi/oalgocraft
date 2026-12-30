package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.safety.PlayerAdvancementsLogGuard;
import net.minecraft.server.PlayerAdvancements;
import net.minecraft.server.ServerAdvancementManager;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Coerce;

/**
 * Downgrades {@link PlayerAdvancements} missing-advancement {@code WARN} spam for unloaded
 * non-{@code minecraft} namespaces to {@code DEBUG} with a single {@code INFO} summary per batch.
 */
@Mixin(PlayerAdvancements.class)
public abstract class PlayerAdvancementsLogMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @WrapMethod(
            method = "applyFrom(Lnet/minecraft/server/ServerAdvancementManager;Lnet/minecraft/server/PlayerAdvancements$Data;)V"
    )
    private void oalgocraft$batchMissingAdvancementWarnings(
            ServerAdvancementManager manager,
            @Coerce Object data,
            Operation<Void> original
    ) {
        PlayerAdvancementsLogGuard.begin();
        try {
            original.call(manager, data);
        } finally {
            PlayerAdvancementsLogGuard.end(LOGGER);
        }
    }

    @WrapOperation(
            method = "lambda$applyFrom$0(Lnet/minecraft/server/ServerAdvancementManager;Lnet/minecraft/resources/Identifier;Lnet/minecraft/advancements/AdvancementProgress;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;warn(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V",
                    remap = false
            )
    )
    private void oalgocraft$downgradeUnloadedModAdvancementWarn(
            Logger logger,
            String message,
            Object advancementIdArg,
            Object pathArg,
            Operation<Void> original
    ) {
        if (PlayerAdvancementsLogGuard.tryRecordAndDowngrade(message, advancementIdArg)) {
            logger.debug(message, advancementIdArg, pathArg);
            return;
        }
        original.call(logger, message, advancementIdArg, pathArg);
    }
}
