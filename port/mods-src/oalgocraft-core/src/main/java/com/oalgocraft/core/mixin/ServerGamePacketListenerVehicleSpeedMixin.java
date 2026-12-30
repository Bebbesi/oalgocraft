package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.VehicleMovementThresholdHelper;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.Constant;
import org.spongepowered.asm.mixin.injection.ModifyConstant;

/**
 * Relaxes vanilla's hardcoded vehicle movement speed ({@code 100.0}) and position-delta
 * ({@code 0.0625}) thresholds inside {@link ServerGamePacketListenerImpl#handleMoveVehicle} ONLY
 * for allowlisted fast flight vehicles ({@code immersive_aircraft:*}), preventing Biplane
 * {@code moved too quickly!} / {@code moved wrongly!} log storms and rubberbanding without
 * weakening anti-cheat for players on foot or standard vehicles.
 */
@Mixin(ServerGamePacketListenerImpl.class)
public abstract class ServerGamePacketListenerVehicleSpeedMixin {
    @Shadow
    public ServerPlayer player;

    @ModifyConstant(
            method = "handleMoveVehicle(Lnet/minecraft/network/protocol/game/ServerboundMoveVehiclePacket;)V",
            constant = @Constant(doubleValue = 100.0D)
    )
    private double oalgo$aircraftMovedTooQuicklyThreshold(double original) {
        if (this.player == null) {
            return original;
        }
        return VehicleMovementThresholdHelper.movedTooQuicklyThreshold(
                this.player.getRootVehicle(),
                original
        );
    }

    @ModifyConstant(
            method = "handleMoveVehicle(Lnet/minecraft/network/protocol/game/ServerboundMoveVehiclePacket;)V",
            constant = @Constant(doubleValue = 0.0625D)
    )
    private double oalgo$aircraftMovedWronglyThreshold(double original) {
        if (this.player == null) {
            return original;
        }
        return VehicleMovementThresholdHelper.movedWronglyThreshold(
                this.player.getRootVehicle(),
                original
        );
    }
}
