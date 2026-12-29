package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Demotes MC 26.4's noisy {@code Player {} standing on air - force-sending blocks below} INFO log
 * (240+ lines/hr in live logs) to DEBUG while preserving the anti-desync support-block packet send.
 *
 * <p>Kill-switch: {@code -Doalgocraft.log.quietStandingOnAir=false}.
 */
@Mixin(ServerGamePacketListenerImpl.class)
public abstract class ServerGamePacketListenerSupportLogMixin {
    @Unique
    private static final boolean OALGO$QUIET =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.log.quietStandingOnAir", "true"));

    @WrapOperation(
            method = "forceSendPlayerSupportBlocks()V",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;info(Ljava/lang/String;Ljava/lang/Object;)V",
                    remap = false
            )
    )
    private void oalgo$demoteStandingOnAirLog(
            Logger logger,
            String format,
            Object playerName,
            Operation<Void> original) {
        if (OALGO$QUIET) {
            logger.debug(format, playerName);
            return;
        }
        original.call(logger, format, playerName);
    }
}
