package com.oalgocraft.playtest.mixin.guard.client;

import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import net.minecraft.client.multiplayer.ClientCommonPacketListenerImpl;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.PacketType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Playtest-only catch-all around {@link ClientCommonPacketListenerImpl#onPacketError} so a single
 * failing clientbound packet records a failure instead of disconnecting the singleplayer client
 * and aborting the sweep. Fatal JVM errors (e.g. {@link OutOfMemoryError}) are flushed and left
 * uncancelled.
 */
@Mixin(ClientCommonPacketListenerImpl.class)
public abstract class ClientCommonPacketListenerGuardMixin {
    @Inject(
            method = "onPacketError(Lnet/minecraft/network/protocol/Packet;Ljava/lang/Exception;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgo$guardOnPacketError(Packet<?> packet, Exception cause, CallbackInfo ci) {
        if (!PlaytestState.active) {
            return;
        }
        String phase = PlaytestState.currentPhase;
        String safePhase = phase != null && !phase.isEmpty() ? phase : "unknown";
        String id = PlaytestState.currentEntryId;
        String safeId = id != null && !id.isEmpty() ? id : "unknown";
        String packetId = "unknown";
        if (packet != null) {
            try {
                PacketType<?> type = packet.type();
                if (type != null && type.id() != null) {
                    packetId = type.id().toString();
                } else {
                    packetId = packet.getClass().getSimpleName();
                }
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
                packetId = packet.getClass().getSimpleName();
            }
        }
        String step = "client_packet_error:" + packetId;
        if (PlaytestLogger.isFatalError(cause)) {
            PlaytestLogger.get().recordFatalAndFlush(safePhase, safeId, step, cause);
            return;
        }
        PlaytestLogger.get().recordFailure(safePhase, safeId, step, cause);
        ci.cancel();
    }
}
