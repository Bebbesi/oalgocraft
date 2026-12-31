package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.audio.Channel;
import net.minecraft.client.sounds.ChannelAccess;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Guards {@link ChannelAccess}'s tick lambda against {@link ChannelAccess.ChannelHandle} entries
 * whose {@code channel} has already been cleared by a concurrent release, letting the tick loop
 * cleanly remove the dead handle instead of throwing {@link NullPointerException}.
 */
@Mixin(ChannelAccess.class)
public abstract class ChannelAccessLifecycleMixin {
    @WrapOperation(
            method = "lambda$scheduleTick$0()V",
            at =
                    @At(
                            value = "INVOKE",
                            target = "Lcom/mojang/blaze3d/audio/Channel;updateStream()V"))
    private void oalgocraft$nullSafeUpdateStream(Channel instance, Operation<Void> original) {
        if (instance != null) {
            original.call(instance);
        }
    }

    @WrapOperation(
            method = "lambda$scheduleTick$0()V",
            at =
                    @At(
                            value = "INVOKE",
                            target = "Lcom/mojang/blaze3d/audio/Channel;stopped()Z"))
    private boolean oalgocraft$nullSafeStopped(Channel instance, Operation<Boolean> original) {
        if (instance == null) {
            return true;
        }
        return original.call(instance);
    }
}
