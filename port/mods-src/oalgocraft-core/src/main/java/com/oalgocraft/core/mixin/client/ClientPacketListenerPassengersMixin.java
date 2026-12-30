package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.oalgocraft.core.safety.UnknownEntityPacketWarnGuard;
import java.util.Arrays;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.protocol.game.ClientboundSetPassengersPacket;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Logs one-shot stale/transition unknown-vehicle passenger packets at {@code DEBUG} with vehicle
 * and passenger IDs while keeping {@code WARN} active if the same unknown vehicle ID repeats.
 */
@Mixin(ClientPacketListener.class)
public abstract class ClientPacketListenerPassengersMixin {
    @WrapOperation(
            method = "handleSetEntityPassengersPacket(Lnet/minecraft/network/protocol/game/ClientboundSetPassengersPacket;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;warn(Ljava/lang/String;)V",
                    remap = false
            )
    )
    private void oalgocraft$guardUnknownPassengersWarn(
            Logger logger,
            String message,
            Operation<Void> original,
            @Local(argsOnly = true) ClientboundSetPassengersPacket packet
    ) {
        if (!UnknownEntityPacketWarnGuard.UNKNOWN_PASSENGERS_MSG.equals(message) || packet == null) {
            original.call(logger, message);
            return;
        }
        LocalPlayer player = Minecraft.getInstance().player;
        int levelHash = System.identityHashCode(((ClientPacketListener) (Object) this).getLevel());
        int playerTick = player != null ? player.tickCount : 0;
        boolean playerAlive = player != null && player.isAlive();
        int vehicleId = packet.getVehicle();
        if (UnknownEntityPacketWarnGuard.shouldWarnUnknownPassengers(
                vehicleId, playerTick, playerAlive, levelHash, System.nanoTime())) {
            logger.warn("{} (vehicleId={}, passengers={})",
                    message, vehicleId, Arrays.toString(packet.getPassengers()));
        } else if (logger.isDebugEnabled()) {
            logger.debug("{} (vehicleId={}, passengers={})",
                    message, vehicleId, Arrays.toString(packet.getPassengers()));
        }
    }
}
