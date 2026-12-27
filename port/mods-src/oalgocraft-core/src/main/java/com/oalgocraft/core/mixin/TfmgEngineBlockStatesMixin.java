package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * TFMG Community Edition 1.3.3a: a small engine's block entity keeps ticking on the client for a moment after its
 * chunk is gone (the world then reads void_air at its position). Its {@code connect()} calls
 * {@code setBlockStates(engine, pos)}, which sets {@code engine_state} on that void_air and throws "Cannot set property
 * ... as it does not exist in Block{minecraft:void_air}": a client that teleported away from TFMG engines crashed
 * (drake test 2026-12-13 22:03, tfmg:turbine_engine). The update is skipped when the block at the engine's position
 * or at the target position is no longer this engine's block. {@link Pseudo}: without TFMG it does nothing.
 */
@Pseudo
@Mixin(targets = {
        "com.drmangotea.tfmg.content.engines.types.AbstractSmallEngineBlockEntity",
        "com.drmangotea.tfmg.content.engines.types.turbine_engine.TurbineEngineBlockEntity"})
public abstract class TfmgEngineBlockStatesMixin {
    @Inject(method = "setBlockStates", at = @At("HEAD"), cancellable = true, require = 0, remap = false)
    private void oalgocraft$skipWhenBlockGone(CallbackInfo ci) {
        if (!(((Object) this) instanceof BlockEntity be)) return;
        if (be.isRemoved()) {
            ci.cancel();
            return;
        }
        Level level = be.getLevel();
        if (level == null) return;
        BlockPos own = be.getBlockPos();
        if (!level.isLoaded(own) || level.getBlockState(own).getBlock() != be.getBlockState().getBlock()) {
            ci.cancel();
        }
    }
}
