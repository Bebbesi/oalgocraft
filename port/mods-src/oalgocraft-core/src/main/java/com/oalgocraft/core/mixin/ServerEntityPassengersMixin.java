package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.oalgocraft.core.safety.UnknownEntityPacketWarnGuard;
import net.minecraft.server.level.ServerEntity;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Prevents {@link ServerEntity#sendPairingData} from emitting a premature
 * {@code ClientboundSetPassengersPacket(vehicle)} when the vehicle is removed or not yet tracked by
 * the target player. Once the vehicle itself pairs with the player, its own {@code sendPairingData}
 * emits the authoritative passenger list.
 */
@Mixin(ServerEntity.class)
public abstract class ServerEntityPassengersMixin {
    @WrapOperation(
            method = "sendPairingData(Lnet/minecraft/server/level/ServerPlayer;Ljava/util/function/Consumer;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/entity/Entity;isPassenger()Z"
            )
    )
    private boolean oalgocraft$guardUnpairedVehiclePassengers(
            Entity entity,
            Operation<Boolean> original,
            @Local(argsOnly = true) ServerPlayer player
    ) {
        if (!original.call(entity)) {
            return false;
        }
        Entity vehicle = entity.getVehicle();
        boolean vehicleExists = vehicle != null;
        boolean vehicleRemoved = vehicleExists && vehicle.isRemoved();
        boolean vehicleIsTargetPlayer = vehicleExists && vehicle == player;
        boolean vehicleWatched = false;
        if (vehicleExists && !vehicleRemoved && !vehicleIsTargetPlayer
                && player != null && player.level() instanceof ServerLevel serverLevel) {
            vehicleWatched = serverLevel.getChunkSource().chunkMap
                    .getPlayersWatching(vehicle)
                    .contains(player);
        }
        return UnknownEntityPacketWarnGuard.shouldEmitPairingPassengers(
                true,
                vehicleExists,
                vehicleRemoved,
                vehicleIsTargetPlayer,
                vehicleWatched
        );
    }
}
