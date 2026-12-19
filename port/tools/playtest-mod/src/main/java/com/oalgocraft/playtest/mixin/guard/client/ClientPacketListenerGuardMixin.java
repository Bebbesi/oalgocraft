package com.oalgocraft.playtest.mixin.guard.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import java.util.Optional;
import java.util.function.Consumer;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Playtest-only guard around {@link ClientPacketListener#handleBlockEntityData} so a single
 * malformed client block-entity update packet records a failure instead of triggering a
 * {@code PacketUtils} disconnect during the sweep.
 */
@Mixin(ClientPacketListener.class)
public abstract class ClientPacketListenerGuardMixin {
    @WrapOperation(
            method = "handleBlockEntityData(Lnet/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/util/Optional;ifPresent(Ljava/util/function/Consumer;)V"
            )
    )
    private void oalgo$guardBlockEntityData(
            Optional<BlockEntity> blockEntityOpt,
            Consumer<BlockEntity> consumer,
            Operation<Void> original
    ) {
        if (!PlaytestState.active) {
            original.call(blockEntityOpt, consumer);
            return;
        }
        try {
            original.call(blockEntityOpt, consumer);
        } catch (Throwable t) {
            if (PlaytestLogger.isFatalError(t)) {
                String fallback = PlaytestState.currentEntryId;
                PlaytestLogger.get().recordFatalAndFlush(
                        "blocks",
                        fallback != null && !fallback.isEmpty() ? fallback : "unknown",
                        "client_be_packet",
                        t
                );
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure(
                    "blocks",
                    oalgo$describeBlockEntity(blockEntityOpt),
                    "client_be_packet",
                    t
            );
        }
    }

    @Unique
    private static String oalgo$describeBlockEntity(Optional<BlockEntity> blockEntityOpt) {
        if (blockEntityOpt != null && blockEntityOpt.isPresent()) {
            try {
                BlockEntity be = blockEntityOpt.get();
                BlockPos pos = be.getBlockPos();
                if (pos != null && PlaytestState.isArenaPos(pos)) {
                    String arenaId = PlaytestState.arenaBlockId(pos);
                    if (arenaId != null && !arenaId.isEmpty()) {
                        return arenaId;
                    }
                }
                BlockEntityType<?> type = be.getType();
                Identifier key = type != null ? BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(type) : null;
                String base = key != null ? key.toString() : be.getClass().getName();
                return pos != null ? base + "@" + pos.toShortString() : base;
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
            }
        }
        String fallback = PlaytestState.currentEntryId;
        return fallback != null && !fallback.isEmpty() ? fallback : "unknown";
    }
}
