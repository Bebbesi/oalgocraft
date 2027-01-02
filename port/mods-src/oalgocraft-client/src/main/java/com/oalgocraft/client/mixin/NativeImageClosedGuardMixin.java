package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.client.render.NativeImageClosedGuardHelper;
import java.nio.ByteBuffer;
import java.nio.channels.WritableByteChannel;
import org.lwjgl.system.MemoryUtil;
import org.lwjgl.util.freetype.FT_Face;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Eliminates JVM {@code EXCEPTION_ACCESS_VIOLATION} crashes (such as {@code hs_err_pid18096.log}
 * reading {@code 0x0 + 0x3}) in vanilla MC 26.4 {@link NativeImage} methods that access
 * {@code this.pixels} without checking {@code pixels == 0L}.
 *
 * <p>Uses allocation-free {@link Redirect} guards on hot pixel readers
 * ({@code getLuminanceOrAlpha}, {@code getPixelBytes}) and head guards on the remaining unguarded
 * native-memory entry points ({@code copyFromFont}, {@code writeToChannel}, and destination
 * validation on {@code resizeSubRectTo}).
 */
@Mixin(NativeImage.class)
public abstract class NativeImageClosedGuardMixin {
    @Shadow
    private long pixels;

    @Redirect(
            method = "getLuminanceOrAlpha(II)B",
            at = @At(value = "INVOKE", target = "Lorg/lwjgl/system/MemoryUtil;memGetByte(J)B"))
    private byte oalgocraft$guardClosedLuminanceOrAlpha(long ptr) {
        if (NativeImageClosedGuardHelper.isUnallocatedPointer(this.pixels) || ptr == 0L) {
            return 0;
        }
        return MemoryUtil.memGetByte(ptr);
    }

    @Redirect(
            method = "getPixelBytes()Ljava/nio/ByteBuffer;",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/lwjgl/system/MemoryUtil;memByteBuffer(JI)Ljava/nio/ByteBuffer;"))
    private ByteBuffer oalgocraft$guardClosedPixelBytes(long address, int capacity) {
        if (NativeImageClosedGuardHelper.isUnallocatedPointer(this.pixels) || address == 0L) {
            return NativeImageClosedGuardHelper.emptyPixelBytes();
        }
        return MemoryUtil.memByteBuffer(address, capacity);
    }

    @Inject(
            method = "copyFromFont(Lorg/lwjgl/util/freetype/FT_Face;I)Z",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$guardClosedCopyFromFont(
            FT_Face face, int glyphIndex, CallbackInfoReturnable<Boolean> cir) {
        if (NativeImageClosedGuardHelper.isUnallocatedPointer(this.pixels)) {
            cir.setReturnValue(false);
        }
    }

    @Inject(
            method = "writeToChannel(Ljava/nio/channels/WritableByteChannel;)Z",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$guardClosedWriteToChannel(
            WritableByteChannel channel, CallbackInfoReturnable<Boolean> cir) {
        if (NativeImageClosedGuardHelper.isUnallocatedPointer(this.pixels)) {
            cir.setReturnValue(false);
        }
    }

    @Inject(
            method = "resizeSubRectTo(IIIILcom/mojang/blaze3d/platform/NativeImage;)V",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$guardClosedResizeDestination(
            int x, int y, int width, int height, NativeImage destination, CallbackInfo ci) {
        if (destination == null || destination.isClosed()) {
            ci.cancel();
        }
    }
}
