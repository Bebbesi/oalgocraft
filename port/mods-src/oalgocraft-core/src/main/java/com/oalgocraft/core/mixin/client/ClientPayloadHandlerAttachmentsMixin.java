package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.oalgocraft.core.safety.UnknownEntityPacketWarnGuard;
import net.minecraft.world.entity.player.Player;
import net.neoforged.neoforge.network.handling.IPayloadContext;
import net.neoforged.neoforge.network.payload.SyncAttachmentsPayload;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Logs one-shot stale/transition unknown-entity attachment sync payloads at {@code DEBUG} with
 * entity ID and attachment types while keeping {@code WARN} active if the same unknown entity ID
 * repeats. Unknown block-entity and chunk warnings remain untouched.
 */
@Mixin(targets = "net.neoforged.neoforge.client.network.ClientPayloadHandler", remap = false)
public abstract class ClientPayloadHandlerAttachmentsMixin {
    @WrapOperation(
            method = "handle(Lnet/neoforged/neoforge/network/payload/SyncAttachmentsPayload;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;warn(Ljava/lang/String;)V",
                    remap = false
            ),
            remap = false
    )
    private static void oalgocraft$guardUnknownEntityAttachmentsWarn(
            Logger logger,
            String message,
            Operation<Void> original,
            @Local(argsOnly = true) SyncAttachmentsPayload payload,
            @Local(argsOnly = true) IPayloadContext context
    ) {
        if (!UnknownEntityPacketWarnGuard.UNKNOWN_ATTACHMENTS_MSG.equals(message)
                || payload == null
                || !(payload.target() instanceof SyncAttachmentsPayload.EntityTarget entityTarget)) {
            original.call(logger, message);
            return;
        }
        Player player = context != null ? context.player() : null;
        int levelHash = player != null ? System.identityHashCode(player.level()) : 0;
        int playerTick = player != null ? player.tickCount : 0;
        boolean playerAlive = player != null && player.isAlive();
        int entityId = entityTarget.entity();
        if (UnknownEntityPacketWarnGuard.shouldWarnUnknownAttachments(
                entityId, playerTick, playerAlive, levelHash, System.nanoTime())) {
            logger.warn("{} (entityId={}, types={})", message, entityId, payload.types());
        } else if (logger.isDebugEnabled()) {
            logger.debug("{} (entityId={}, types={})", message, entityId, payload.types());
        }
    }
}
