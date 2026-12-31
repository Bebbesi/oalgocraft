package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.audio.Channel;
import com.mojang.blaze3d.audio.Library;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.sounds.ChannelAccess;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Makes {@link ChannelAccess.ChannelHandle#release()} strictly idempotent and thread-safe and
 * clears {@link #channel} before invoking {@link Library#releaseChannel(Channel)} so a failed or
 * concurrent release can never leave a dangling channel handle to be released again on subsequent
 * {@code ChannelAccess.scheduleTick()} or {@code ChannelAccess.clear()} passes.
 */
@Mixin(ChannelAccess.ChannelHandle.class)
public abstract class ChannelHandleReleaseMixin {
    @Shadow
    private Channel channel;

    @Shadow
    private boolean stopped;

    @Unique
    private final AtomicBoolean oalgocraft$released = new AtomicBoolean(false);

    @Inject(method = "release()V", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardDoubleRelease(CallbackInfo ci) {
        if (!this.oalgocraft$released.compareAndSet(false, true)) {
            this.stopped = true;
            this.channel = null;
            ci.cancel();
            return;
        }
        if (this.channel == null) {
            this.stopped = true;
            ci.cancel();
        }
    }

    @WrapOperation(
            method = "release()V",
            at =
                    @At(
                            value = "INVOKE",
                            target =
                                    "Lcom/mojang/blaze3d/audio/Library;releaseChannel(Lcom/mojang/blaze3d/audio/Channel;)V"))
    private void oalgocraft$clearBeforeRelease(
            Library library, Channel ch, Operation<Void> original) {
        this.channel = null;
        if (ch != null) {
            original.call(library, ch);
        }
    }
}
