package com.oalgocraft.playtest.mixin.guard;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.TickingBlockEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(Level.class)
public abstract class LevelGuardMixin {
    @WrapOperation(
            method = "tickBlockEntities",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/block/entity/TickingBlockEntity;tick()V"
            )
    )
    private void oalgo$guardBlockEntityTick(TickingBlockEntity ticker, Operation<Void> original) {
        if (!PlaytestState.active || ticker == null) {
            original.call(ticker);
            return;
        }
        BlockPos pos = ticker.getPos();
        if (!PlaytestState.isArenaPos(pos)) {
            original.call(ticker);
            return;
        }
        try {
            original.call(ticker);
        } catch (Throwable t) {
            String id = PlaytestState.arenaBlockId(pos);
            Level self = (Level) (Object) this;
            String side = self.isClientSide() ? "be_tick_client" : "be_tick_server";
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("blocks", id, side, t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", id, side, t);
            if (!self.isClientSide()) {
                try {
                    self.removeBlockEntity(pos);
                    self.setBlock(pos, Blocks.AIR.defaultBlockState(), Block.UPDATE_SKIP_ALL_SIDEEFFECTS | Block.UPDATE_CLIENTS, 0);
                } catch (Throwable ignored) {
                    PlaytestLogger.rethrowIfFatal(ignored);
                }
            }
        }
    }

    @WrapOperation(
            method = "guardEntityTick",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/util/function/Consumer;accept(Ljava/lang/Object;)V"
            )
    )
    private <T> void oalgo$guardEntityTickAccept(Consumer<T> consumer, T value, Operation<Void> original) {
        if (!PlaytestState.active || !(value instanceof Entity entity)) {
            original.call(consumer, value);
            return;
        }
        int eid;
        try {
            eid = entity.getId();
        } catch (Throwable ignored) {
            PlaytestLogger.rethrowIfFatal(ignored);
            original.call(consumer, value);
            return;
        }
        if (!PlaytestState.isTrackedEntity(eid)) {
            original.call(consumer, value);
            return;
        }
        try {
            original.call(consumer, value);
        } catch (Throwable t) {
            String key = PlaytestState.trackedEntityKey(eid);
            String side = entity.level().isClientSide() ? "entity_tick_client" : "entity_tick_server";
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("entities", key, side, t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("entities", key, side, t);
            try {
                entity.discard();
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
            }
        }
    }
}
