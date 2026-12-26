package com.oalgocraft.client.mixin;

import com.oalgocraft.client.net.DisconnectPayloadGuard;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.PacketProcessor;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Clears queued {@link PacketProcessor} tasks during {@link Minecraft#disconnect} — matching what
 * {@code dropAllTasks()} does for {@code pendingRunnables}. Vanilla only calls {@code dropAllTasks()}
 * before {@code ClientPacketListener.close()} and {@code LevelEvent.Unload}, leaving queued play
 * payloads to drain on the next tick after {@code player} is cleared.
 */
@Mixin(Minecraft.class)
public abstract class MinecraftDisconnectMixin {
    @Shadow
    @Final
    private PacketProcessor packetProcessor;

    @Inject(
            method = "disconnect(Lnet/minecraft/client/gui/screens/Screen;ZZ)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/multiplayer/ClientPacketListener;close()V",
                    shift = At.Shift.AFTER))
    private void oalgocraft$clearQueuedPacketsAfterClose(
            Screen screen, boolean keepResourcePacks, boolean isTransferring, CallbackInfo ci) {
        DisconnectPayloadGuard.clearQueuedPackets(this.packetProcessor);
    }

    @Inject(
            method = "disconnect(Lnet/minecraft/client/gui/screens/Screen;ZZ)V",
            at = @At("RETURN"))
    private void oalgocraft$clearQueuedPacketsOnDisconnectReturn(
            Screen screen, boolean keepResourcePacks, boolean isTransferring, CallbackInfo ci) {
        DisconnectPayloadGuard.clearQueuedPackets(this.packetProcessor);
    }
}
