package com.oalgocraft.core.mixin.client;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.mojang.blaze3d.audio.Channel;
import com.mojang.blaze3d.audio.DeviceList;
import com.mojang.blaze3d.audio.Library;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;

/**
 * Serializes {@link Library} lifecycle transitions ({@code init}/{@code cleanup}) against
 * {@code acquireChannel}/{@code releaseChannel} so that off-thread audio teardown (e.g.
 * {@code SoundEngine.emergencyShutdown()} on the render thread racing with RSLS's
 * {@code SoundEngineExecutor}) cannot corrupt {@code CountingChannelPool.activeChannels}, double-free
 * native OpenAL handles, or throw {@code IllegalStateException("Tried to release unknown channel")}
 * after {@code cleanup()} has already destroyed and cleared both channel pools.
 *
 * <p>While the library is active ({@code !oalgocraft$cleanedUp}), unknown-channel releases still
 * delegate to vanilla {@link Library#releaseChannel(Channel)} and throw as expected.
 */
@Mixin(Library.class)
public abstract class LibraryLifecycleMixin {
    @Shadow
    private long currentDevice;

    @Shadow
    private long context;

    @Unique
    private final Object oalgocraft$lifecycleLock = new Object();

    @Unique
    private volatile boolean oalgocraft$cleanedUp;

    @WrapMethod(method = "init(Ljava/lang/String;Lcom/mojang/blaze3d/audio/DeviceList;Z)V")
    private void oalgocraft$syncInit(
            String deviceName, DeviceList deviceList, boolean enableHrtf, Operation<Void> original) {
        synchronized (this.oalgocraft$lifecycleLock) {
            this.oalgocraft$cleanedUp = false;
            original.call(deviceName, deviceList, enableHrtf);
        }
    }

    @WrapMethod(method = "cleanup()V")
    private void oalgocraft$syncCleanup(Operation<Void> original) {
        synchronized (this.oalgocraft$lifecycleLock) {
            if (this.oalgocraft$cleanedUp && this.context == 0L && this.currentDevice == 0L) {
                return;
            }
            this.oalgocraft$cleanedUp = true;
            try {
                original.call();
            } finally {
                this.context = 0L;
                this.currentDevice = 0L;
            }
        }
    }

    @WrapMethod(
            method =
                    "acquireChannel(Lcom/mojang/blaze3d/audio/Library$Pool;)Lcom/mojang/blaze3d/audio/Channel;")
    private Channel oalgocraft$syncAcquireChannel(
            Library.Pool pool, Operation<Channel> original) {
        synchronized (this.oalgocraft$lifecycleLock) {
            if (this.oalgocraft$cleanedUp) {
                return null;
            }
            return original.call(pool);
        }
    }

    @WrapMethod(method = "releaseChannel(Lcom/mojang/blaze3d/audio/Channel;)V")
    private void oalgocraft$syncReleaseChannel(Channel channel, Operation<Void> original) {
        if (channel == null) {
            return;
        }
        synchronized (this.oalgocraft$lifecycleLock) {
            if (this.oalgocraft$cleanedUp) {
                return;
            }
            original.call(channel);
        }
    }
}
