package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.UnknownEntityPacketWarnGuard;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.neoforged.neoforge.attachment.AttachmentSync;
import net.neoforged.neoforge.attachment.AttachmentType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Skips {@link AttachmentSync#syncEntityUpdate} for removed entities and disconnected or
 * unconnected players so stale attachment payloads are not sent during death, respawn, and
 * dimension teardown.
 */
@Mixin(value = AttachmentSync.class, remap = false)
public abstract class AttachmentSyncRemovedGuardMixin {
    @Inject(
            method = "syncEntityUpdate(Lnet/minecraft/world/entity/Entity;Lnet/neoforged/neoforge/attachment/AttachmentType;)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false
    )
    private static void oalgocraft$skipRemovedEntityAttachmentSync(
            Entity entity,
            AttachmentType<?> type,
            CallbackInfo ci
    ) {
        boolean isPlayer = entity instanceof ServerPlayer;
        boolean disconnected = false;
        boolean hasConnection = true;
        if (isPlayer) {
            ServerPlayer sp = (ServerPlayer) entity;
            disconnected = sp.hasDisconnected();
            hasConnection = sp.connection != null;
        }
        if (UnknownEntityPacketWarnGuard.shouldSkipEntityAttachmentSync(
                entity != null,
                entity != null && entity.isRemoved(),
                isPlayer,
                disconnected,
                hasConnection
        )) {
            ci.cancel();
        }
    }
}
